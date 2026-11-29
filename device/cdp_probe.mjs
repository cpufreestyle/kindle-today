// Raw CDP websocket probe: prints the handshake status line and the first response frames
// byte-by-byte, to verify whether Input/Runtime commands actually get acknowledged.
// Usage: node cdp_probe.mjs <tabId>
import crypto from 'crypto';
import net from 'net';

const [, , tabId] = process.argv;
const tabs = await fetch('http://127.0.0.1:9223/json/list').then(r => r.json());
const tab = tabs.find(t => t.id === tabId);
if (!tab) { console.error('tab not found'); process.exit(3); }
const u = new URL(tab.webSocketDebuggerUrl);
const sock = net.connect({ host: '127.0.0.1', port: Number(u.port) });
const key = crypto.randomBytes(16).toString('base64');
let buf = Buffer.alloc(0), ready = false, id = 0;

function frame(p) {
  const d = Buffer.from(p), m = crypto.randomBytes(4);
  let h;
  if (d.length < 126) h = Buffer.from([0x81, 0x80 | d.length]);
  else { h = Buffer.alloc(4); h[0] = 0x81; h[1] = 0x80 | 126; h.writeUInt16BE(d.length, 2); }
  return Buffer.concat([h, m, Buffer.from(d.map((b, i) => b ^ m[i % 4]))]);
}

const chunks = [];
sock.on('data', d => {
  buf = Buffer.concat([buf, d]);
  if (!ready) {
    const i = buf.indexOf('\r\n\r\n');
    if (i < 0) return;
    console.log('握手状态行:', buf.slice(0, buf.indexOf('\r\n')).toString());
    buf = buf.slice(i + 4);
    ready = true;
    id += 1;
    sock.write(frame(JSON.stringify({ id, method: 'Runtime.evaluate', params: { expression: '1+1', returnByValue: true } })));
    setTimeout(() => {
      console.log('2秒后共收到', chunks.length, '个数据块, 总字节', chunks.reduce((a, b) => a + b.length, 0));
      chunks.slice(0, 4).forEach((b, i) => console.log('  chunk', i, 'len', b.length, '前12字节hex:', b.slice(0, 12).toString('hex'), '| 文本:', b.toString('utf8').replace(/[^\x20-\x7e]/g, '.').slice(0, 90)));
      process.exit(0);
    }, 2000);
    return;
  }
  chunks.push(d);
});
sock.write('GET ' + u.pathname + ' HTTP/1.1\r\nHost: ' + u.host +
  '\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ' + key +
  '\r\nSec-WebSocket-Version: 13\r\n\r\n');
