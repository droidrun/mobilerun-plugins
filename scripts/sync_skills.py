"""Sync canonical Mobilerun skills; each provider's skills/ tree is fully generated."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = 'vendor/mobilerun-skills'
PROVIDERS = ('claude', 'cursor', 'openai', 'openclaw', 'test-plugin')
SKILL_SOURCE = 'mcp/skills'
INIT = ('submodule', 'update', '--init', '--', CANONICAL)
DETACH = ('checkout', '--detach', '--no-overwrite-ignore', '--no-recurse-submodules')
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', re.IGNORECASE)
# Apply the publication exclusions to skill path components, not just filenames.
PRIVATE_SKILL_COMPONENT = re.compile(
    r'(?:credentials(?:\.json)?|reports|local-mcp\.json|local-mcp\.mjs|'
    r'setup-local-auth\.mjs|node_modules|local-preflight-.*\.md)', re.IGNORECASE,
)


def safe_path(root: Path, relative: str | Path) -> Path:
    relative = Path(relative)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError(f'Unsafe relative path: {relative}')
    path = root
    if path.is_symlink():
        raise ValueError(f'Refusing symlink root: {path}')
    for part in relative.parts:
        if path.exists() and not path.is_dir():
            raise ValueError(f'Expected directory: {path}')
        path = path / part
        if path.is_symlink():
            raise ValueError(f'Refusing symlink path: {path}')
    return path


def regular_file(root: Path, relative: str) -> Path:
    path = safe_path(root, relative)
    if not path.is_file():
        raise ValueError(f'Expected regular file inside package: {path}')
    return path


def skill_files(root: Path = ROOT) -> tuple[str, ...]:
    """List canonical skill assets as package-relative paths."""
    source = safe_path(root, f'{CANONICAL}/{SKILL_SOURCE}')
    files = []
    pending = [source]
    while pending:
        for path in pending.pop().iterdir():
            if path.name.startswith('.'):
                continue
            if path.is_symlink():
                raise ValueError(f'Refusing symlink path: {path}')
            is_dir = path.is_dir()
            if PRIVATE_SKILL_COMPONENT.fullmatch(path.name):
                raise ValueError(f'Private skill path: {path.relative_to(source)}')
            if is_dir:
                if path.parent == source:
                    definition = regular_file(path, 'SKILL.md')
                    if definition.stat().st_size == 0:
                        raise ValueError(f'Empty skill definition: {definition}')
                pending.append(path)
            elif path.is_file():
                if path.parent != source:
                    files.append(path.relative_to(source).as_posix())
            else:
                raise ValueError(f'Expected regular skill asset: {path}')
    if any('\\' in name for name in files):
        raise ValueError(f'Backslashes are not allowed in skill asset paths: {source}')
    return tuple(f'skills/{name}' for name in sorted(files))


def _unexpected_entries(root: Path, files: set[Path]) -> list[Path]:
    """Report extra files or directories without entering an unexpected subtree."""
    if not root.exists():
        return []
    directories = {parent for file in files for parent in file.parents}
    pending = [root]
    extras = []
    while pending:
        for path in pending.pop().iterdir():
            if path.name.startswith('.'):
                continue
            if path.is_symlink():
                raise ValueError(f'Refusing symlink path: {path}')
            relative = path.relative_to(root)
            if relative in directories:
                pending.append(path)
            elif relative not in files:
                extras.append(path)
    return sorted(extras)


def skill_contents(root: Path, files: tuple[str, ...]) -> dict[str, bytes]:
    source = safe_path(root, f'{CANONICAL}/{SKILL_SOURCE}')
    return {name: regular_file(source, name.removeprefix('skills/')).read_bytes() for name in files}


def skill_drift(package: Path, contents: dict[str, bytes]) -> tuple[dict[Path, bytes], list[Path]]:
    """Return missing or stale files and unexpected entries without changing the package."""
    expected = {Path(name).relative_to('skills') for name in contents}
    extras = _unexpected_entries(safe_path(package, 'skills'), expected)
    updates = {}
    for name, content in contents.items():
        target = safe_path(package, name)
        if target.exists() and not target.is_file():
            raise ValueError(f'Expected regular destination file: {target}')
        if not target.is_file() or target.read_bytes() != content:
            updates[target] = content
    return updates, extras


def synchronize(root: Path = ROOT, check: bool = False, providers=PROVIDERS, *,
                pin: str | None = None, previous: dict[str, bytes] | None = None,
                previous_pin: str | None = None) -> list[str]:
    """Compare or copy skills. Verify against Git only when the CLI supplies a pin."""
    root = Path(root).absolute()
    extras = []
    removals = []
    updates = {}
    checkout = safe_path(root, CANONICAL)
    try:
        if pin is not None and previous_pin is not None:
            _git(checkout, *DETACH, pin)
            _verify_checkout(checkout, pin)
        files = skill_files(root)
        if pin is not None:
            _verify_pinned_assets(checkout, pin, files)
        contents = skill_contents(root, files)
        retired = (previous or {}).keys() - contents.keys()

        for provider in providers:
            package = safe_path(root, f'plugins/{provider}')
            changes, unexpected = skill_drift(package, contents)
            updates.update(changes)
            for path in unexpected:
                name = path.relative_to(package).as_posix()
                if previous is not None and name in retired and path.is_file() and path.read_bytes() == previous[name]:
                    removals.append(path)
                else:
                    extras.append(path)
        if not check and extras:
            raise ValueError('Remove extra provider skill entries explicitly, then rerun sync: '
                             + ', '.join(map(str, extras)))
    except BaseException as error:
        if previous_pin is not None and pin != previous_pin:
            try:
                _git(checkout, *DETACH, previous_pin)
            except (OSError, ValueError) as rollback_error:
                message = (f'Could not restore the prior checkout: {rollback_error}\n'
                           f'Before retrying, run: git -C {CANONICAL} {" ".join(DETACH)} {previous_pin}')
                if isinstance(error, (OSError, ValueError)):
                    raise ValueError(f'{error}\n{message}') from error
                raise error from ValueError(message)
        raise

    if not check:
        for path in removals:
            path.unlink()
        for path, content in updates.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    return [path.relative_to(root).as_posix() for path in (*updates, *removals, *extras)]


def check(root: Path = ROOT, providers=PROVIDERS) -> list[str]:
    """Return drift for provider names, without Git or writes."""
    return synchronize(root, check=True, providers=providers)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(['git', '--no-optional-locks', *args], cwd=root,
                            capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f'Git {args[0]} failed in {root}: {result.stderr.strip()}')
    return result.stdout.strip()


def _gitlink(root: Path) -> str:
    record = _git(root, 'ls-files', '--stage', '--', CANONICAL)
    fields = record.split()
    if (len(fields) != 4 or fields[0] != '160000' or not OID.fullmatch(fields[1])
            or fields[2:] != ['0', CANONICAL]):
        raise ValueError(f'No resolved index gitlink for {CANONICAL}; use a checkout with the submodule registered.')
    return fields[1]


def _verify_checkout(checkout: Path, expected: str) -> None:
    actual_root = Path(_git(checkout, 'rev-parse', '--show-toplevel')).resolve()
    if actual_root != checkout.resolve():
        raise ValueError(f'Wrong Git root for {checkout}: {actual_root}')
    head = _git(checkout, 'rev-parse', '--verify', 'HEAD^{commit}')
    if head != expected:
        raise ValueError(f'{checkout}: HEAD {head} does not match expected gitlink/commit {expected}. '
                         'Review the checkout and index; refusing to reset it.')


def _verify_pinned_assets(checkout: Path, pin: str, files: tuple[str, ...]) -> None:
    paths = [f"{SKILL_SOURCE}/{name.removeprefix('skills/')}" for name in files]
    entries = {}
    for line in _git(checkout, 'ls-tree', '-rz', '--full-tree', pin, '--', SKILL_SOURCE).split('\0'):
        if not line:
            continue
        metadata, path = line.split('\t', 1)
        mode, kind, oid = metadata.split()
        parts = Path(path).relative_to(SKILL_SOURCE).parts
        if any(part.startswith('.') for part in parts) or len(parts) < 2:
            continue
        if kind == 'blob' and mode in ('100644', '100755'):
            entries[path] = oid
        else:
            raise ValueError(f'{checkout}: {path} is not a regular file in pinned commit {pin}.')
    for path in paths:
        if path not in entries:
            raise ValueError(f'{checkout}: {path} is not a regular file in pinned commit {pin}.')
    if missing := entries.keys() - set(paths):
        raise ValueError(f'{checkout}: missing asset from pinned commit {pin}: {min(missing)}.')
    if not paths:
        return
    # Hash raw bytes without applying Git's clean filters. These are the bytes parity reads.
    hashes = _git(checkout, 'hash-object', '--no-filters', '--', *paths).splitlines()
    for path, oid in zip(paths, hashes, strict=True):
        if oid != entries[path]:
            raise ValueError(f'{checkout}: {path} differs from pinned commit {pin}.')


def _prepare_checkout(root: Path, ref: str | None, *, check_only: bool) -> tuple[str, str, dict[str, bytes]]:
    checkout = safe_path(root, CANONICAL)
    pin = _gitlink(root)
    if not safe_path(checkout, '.git').exists():
        if check_only:
            raise ValueError(f'Missing checkout at {checkout}; run git {" ".join(INIT)}.')
        if checkout.exists() and (not checkout.is_dir() or any(checkout.iterdir())):
            raise ValueError(f'{checkout}: existing path is not a submodule checkout.')
        _git(root, *INIT)
    _verify_checkout(safe_path(root, CANONICAL), pin)
    commit = pin
    previous = {}
    if ref is not None:
        files = skill_files(root)
        _verify_pinned_assets(checkout, pin, files)
        previous = skill_contents(root, files)
        if not OID.fullmatch(ref):
            ref = f'refs/heads/{ref}'
            _git(checkout, 'check-ref-format', ref)
        _git(checkout, 'fetch', '--no-tags', '--no-recurse-submodules', '--', 'origin', ref)
        commit = _git(checkout, 'rev-parse', '--verify', 'FETCH_HEAD^{commit}')
        if not OID.fullmatch(commit):
            raise ValueError(f'Invalid commit resolved from {ref}: {commit}')
    return pin, commit, previous


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='fail if any provider copy is out of sync')
    mode.add_argument('--ref', metavar='SHA_OR_BRANCH', help='fetch an explicit full SHA or branch from origin')
    args = parser.parse_args(argv)
    try:
        pin, commit, previous = _prepare_checkout(ROOT, args.ref, check_only=args.check)
        pending = synchronize(ROOT, check=args.check, pin=commit, previous=previous,
                              previous_pin=pin if args.ref is not None else None)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.ref is not None:
        print(f'Resolved {commit}; ' + (f'pending gitlink for {CANONICAL} (not staged).'
                                       if commit != pin else 'gitlink unchanged.'))
    if pending:
        print(('Out of sync: ' if args.check else 'Updated: ') + ', '.join(pending),
              file=sys.stderr if args.check else sys.stdout)
        return int(args.check)
    print('Mobilerun skills are synchronized.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
