'use strict';
const http = require('node:http');
const crypto = require('node:crypto');
const expected = Buffer.from(process.env.MOBILERUN_CHATGPT_PATH_TOKEN);
const key = process.env.MOBILERUN_API_KEY;
const port = Number(process.env.MOBILERUN_LOCAL_MCP_PORT);
function route(req) {
  const match = /^\/([0-9a-f]+)(\/[^#]*)$/.exec(req.url || '');
  if (!match) return null;
  const candidate = Buffer.from(match[1]);
  return candidate.length === expected.length && crypto.timingSafeEqual(candidate, expected) && ['/mcp/claude', '/mcp/openai'].includes(match[2]) ? match[2] : null;
}
function headers(req) {
  const result = {...req.headers, host:`127.0.0.1:${port}`, 'x-mobilerun-cloud-api-key':key};
  delete result.authorization; delete result['proxy-authorization']; delete result.cookie;
  return result;
}
const server = http.createServer((req, res) => {
  const path = route(req);
  if (!path) { res.writeHead(404, {'content-length':'0'}); return res.end(); }
  const proxy = http.request({host:'127.0.0.1', port, method:req.method, path, headers:headers(req)}, upstream => {
    res.writeHead(upstream.statusCode, upstream.headers); upstream.pipe(res);
  });
  proxy.on('error', () => { if (!res.headersSent) res.writeHead(502); res.end(); });
  req.on('aborted', () => proxy.destroy()); res.on('close', () => proxy.destroy()); req.pipe(proxy);
});
server.on('upgrade', (req, socket, head) => {
  const path = route(req);
  if (!path) return socket.end('HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');
  const proxy = http.request({host:'127.0.0.1', port, method:req.method, path, headers:headers(req)});
  proxy.on('upgrade', (response, target, first) => {
    let output = 'HTTP/1.1 101 Switching Protocols\r\n';
    for (let i=0; i<response.rawHeaders.length; i+=2) output += response.rawHeaders[i]+': '+response.rawHeaders[i+1]+'\r\n';
    socket.write(output+'\r\n'); if (first.length) socket.write(first); if (head.length) target.write(head);
    target.on('error',()=>socket.destroy()); socket.on('error',()=>target.destroy()); target.pipe(socket).pipe(target);
  });
  proxy.on('response', () => socket.end('HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n'));
  proxy.on('error', () => socket.destroy()); proxy.end();
});
module.exports = server.listen(Number(process.env.MOBILERUN_LOCAL_PROXY_PORT), '127.0.0.1');
