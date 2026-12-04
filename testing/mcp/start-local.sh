#!/bin/bash
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
build=1
show=0
for arg in "$@"; do
  case "$arg" in
    --no-build) build=0 ;;
    --show-url) show=1 ;;
    *) echo "Usage: $0 [--no-build] [--show-url]" >&2; exit 2 ;;
  esac
done
port="${MOBILERUN_LOCAL_MCP_PORT-18080}"
export MOBILERUN_LOCAL_PROXY_PORT=18081
invalid_port="MOBILERUN_LOCAL_MCP_PORT must be an integer from 1 to 65535, excluding $MOBILERUN_LOCAL_PROXY_PORT."
if [[ ! "$port" =~ ^[0-9]+$ ]]; then echo "$invalid_port" >&2; exit 1; fi
while [[ ${#port} -gt 1 && "$port" = 0* ]]; do port="${port#0}"; done
if [ "${#port}" -gt 5 ] || [ "$port" -lt 1 ] || [ "$port" -gt 65535 ] || [ "$port" -eq "$MOBILERUN_LOCAL_PROXY_PORT" ]; then
  echo "$invalid_port" >&2; exit 1
fi
export MOBILERUN_LOCAL_MCP_PORT="$port"
if [ "$build" = 1 ]; then
  : "${MOBILERUN_MCP_REPO:?Set MOBILERUN_MCP_REPO to the mobilerun-mcp git checkout (not needed with --no-build)}"
  REPO="$MOBILERUN_MCP_REPO"
  if [ "$(git -C "$REPO" rev-parse --is-inside-work-tree 2>/dev/null || true)" != true ]; then
    echo 'MOBILERUN_MCP_REPO must point to an existing git checkout.' >&2; exit 1
  fi
fi
: "${MOBILERUN_API_KEY:?Set MOBILERUN_API_KEY before starting}"
for cmd in docker git node cloudflared curl openssl python3; do
  command -v "$cmd" >/dev/null || { echo "Missing dependency: $cmd" >&2; exit 1; }
done
python3 - <<'PY'
import os, socket, sys
for name in ('MOBILERUN_LOCAL_MCP_PORT', 'MOBILERUN_LOCAL_PROXY_PORT'):
    port = int(os.environ[name])
    with socket.socket() as sock:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
        except OSError as exc:
            print(f'Cannot use 127.0.0.1:{port}: {exc}', file=sys.stderr)
            sys.exit(1)
PY
python3 "$ROOT/scripts/sync_skills.py" --check
export MOBILERUN_CHATGPT_PATH_TOKEN="${MOBILERUN_CHATGPT_PATH_TOKEN:-$(openssl rand -hex 32)}"
if [[ ! "$MOBILERUN_CHATGPT_PATH_TOKEN" =~ ^[0-9a-f]{64,}$ ]]; then
  echo 'Path token must be at least 64 lowercase hexadecimal characters.' >&2; exit 1
fi
if docker container inspect mobilerun-mcp-local >/dev/null 2>&1; then
  echo 'Container mobilerun-mcp-local already exists; refusing to replace it.' >&2; exit 1
fi
log="$(mktemp)"
proxy_pid=''
tunnel_pid=''
container_id=''
cleanup() {
  trap - EXIT INT TERM
  [ -z "$tunnel_pid" ] || kill "$tunnel_pid" 2>/dev/null || true
  [ -z "$proxy_pid" ] || kill "$proxy_pid" 2>/dev/null || true
  [ -z "$tunnel_pid" ] || wait "$tunnel_pid" 2>/dev/null || true
  [ -z "$proxy_pid" ] || wait "$proxy_pid" 2>/dev/null || true
  if [ -n "$container_id" ]; then
    docker rm -f "$container_id" >/dev/null 2>&1 || true
  else
    owned="$(docker ps -aq --filter 'name=^/mobilerun-mcp-local$' --filter "label=mobilerun-local-launcher=$$" 2>/dev/null || true)"
    if [ -n "$owned" ]; then
      while IFS= read -r id; do docker rm -f "$id" >/dev/null 2>&1 || true; done <<< "$owned"
    fi
  fi
  rm -f "$log"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [ "$build" = 1 ]; then
  git -C "$REPO" fetch origin main
  git -C "$REPO" archive origin/main | docker build -t mobilerun-mcp-local-main -
fi
container_id="$(docker create --name mobilerun-mcp-local --label "mobilerun-local-launcher=$$" -p "127.0.0.1:$port:8080" -e MCP_POLICY_PROFILE=no-commerce -e MCP_POLICY_PROFILES=claude,openai -e MCP_DEVICE_STREAM_ENABLED=true -e MCP_DEVICE_STREAM_ORIGINS=wss://api.mobilerun.ai,wss://cloud.mobilerun.ai mobilerun-mcp-local-main)"
docker start "$container_id" >/dev/null
ready=0
for ((i=0; i<60; i++)); do
  if curl --noproxy '*' -fsS "http://127.0.0.1:$port/health" >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
[ "$ready" = 1 ] || { echo 'Container health check failed.' >&2; exit 1; }
node "$ROOT/testing/mcp/local-proxy.cjs" &
proxy_pid=$!
proxy_url="http://127.0.0.1:$MOBILERUN_LOCAL_PROXY_PORT"
ready=0
for ((i=0; i<10; i++)); do
  kill -0 "$proxy_pid" 2>/dev/null || break
  if [ "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$proxy_url/" || true)" = 404 ]; then ready=1; break; fi
  sleep 1
done
[ "$ready" = 1 ] || { echo 'Proxy failed to start.' >&2; exit 1; }
cloudflared tunnel --no-autoupdate --url "$proxy_url" >"$log" 2>&1 &
tunnel_pid=$!
tunnel=''
for ((i=0; i<60; i++)); do
  kill -0 "$tunnel_pid" 2>/dev/null || break
  tunnel="$(grep -Eo 'https://[-a-z0-9]+\.trycloudflare\.com' "$log" | head -1 || true)"
  [ -z "$tunnel" ] || break
  sleep 1
done
[ -n "$tunnel" ] || { echo 'Tunnel failed to start.' >&2; exit 1; }
export LOCAL_MCP_BASE="$tunnel/$MOBILERUN_CHATGPT_PATH_TOKEN"
export LOCAL_MCP_URL="$LOCAL_MCP_BASE/mcp/openai"
export LOCAL_MCP_ROOT="$ROOT"
python3 - <<'PY'
import os, pathlib, sys, time, urllib.request, urllib.error
root = pathlib.Path(os.environ['LOCAL_MCP_ROOT'])
url = os.environ['LOCAL_MCP_URL']
sys.path.insert(0, str(root))
from testing.mcp.setup import initialize_mcp, discover_mcp_tools
# Avoid caching an initial NXDOMAIN before Cloudflare publishes the quick tunnel.
time.sleep(10)
deadline = time.monotonic() + 300
while True:
    try:
        initialize_mcp(url, timeout=30)
        break
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        if time.monotonic() >= deadline:
            detail = f'HTTP {exc.code}' if isinstance(exc, urllib.error.HTTPError) else type(getattr(exc, 'reason', exc)).__name__
            raise RuntimeError(f'Public tunnel did not become ready ({detail})') from None
        time.sleep(2)
discover_mcp_tools(url, timeout=30)
try:
    urllib.request.urlopen(url.split('/', 3)[0] + '//' + url.split('/')[2] + '/mcp', timeout=30)
    raise RuntimeError('Missing-token request was accepted')
except urllib.error.HTTPError as exc:
    if exc.code != 404: raise
print('Public MCP initialize and tools/list passed; missing token returns 404.')
from testing.mcp.package_plugins import build_local_packages, copy_packages_to_downloads
outputs = build_local_packages(os.environ['LOCAL_MCP_BASE'], root / 'testing' / 'mcp' / 'zip')
for output, destination in zip(outputs, copy_packages_to_downloads(outputs)):
    print('ZIP:', output, 'and', destination)
PY
if [ "$show" = 1 ]; then printf 'MCP URL: %s\n' "$LOCAL_MCP_URL"; else printf 'MCP URL: %s/[redacted]/mcp/openai\n' "$tunnel"; fi
printf 'Anyone with the URL can access your account. Ctrl-C to stop.\n'
while kill -0 "$proxy_pid" 2>/dev/null && kill -0 "$tunnel_pid" 2>/dev/null; do sleep 1; done
echo 'A managed process exited.' >&2
exit 1
