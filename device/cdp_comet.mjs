// CDP driver for Comet (Chrome DevTools Protocol over WebSocket) - minimal walker.
// Usage: node cdp_comet.mjs <tabIdOrUrl> <jsExpression>  → evaluates in page, prints JSON.
// No deps: raw WebSocket framing over TLS socket (Comet tab pages are https → wss).
import http from 'http';
import crypto from 'crypto';
import net from 'net';
import tls from 'tls';

const [, , tabId, expr] = process.argv;
if (!tabId || !expr) {
  console.error('usage: cdp_comet.mjs <tabId> <js>');
  process.exit(2);
}

const tabs = await fetch('http://127.0.0.1:9223/json/list').then(r => r.json());
const tab = tabs.find(t => t.id === tabId) ||
             tabs.find(t => (t.url || '').includes(tabId));
if (!tab) { console.error('tab not found: ' + tabId); process.exit(3); }
const wsUrl = new URL(tab.webSocketDebuggerUrl);
const key = crypto.randomBytes(16).toString('base64');

function wsSend(sock, payload) {
  const data = Buffer.from(payload);
  const mask = crypto.randomBytes(4);
  let header;
  if (data.length < 126) {
    header = Buffer.from([0x81, 0x80 | data.length]);
  } else if (data.length < 65536) {
    header = Buffer.alloc(4);
    header[0] = 0x81; header[1] = 0x80 | 126; header.writeUInt16BE(data.length, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = 0x81; header[1] = 0x80 | 127; header.writeBigUInt64BE(BigInt(data.length), 2);
  }
  const masked = Buffer.from(data.map((b, i) => b ^ mask[i % 4]));
  sock.write(Buffer.concat([header, mask, masked]));
}

function wsFrames(buf) {
  const frames = [];
  let off = 0;
  while (off + 2 <= buf.length) {
    const len0 = buf[off + 1] & 0x7f;
    let len = len0, hlen = 2;
    if (len0 === 126) { len = buf.readUInt16BE(off + 2); hlen = 4; }
    else if (len0 === 127) { len = Number(buf.readBigUInt64BE(off + 2)); hlen = 10; }
    if (off + hlen + len > buf.length) break;
    frames.push(buf.slice(off + hlen, off + hlen + len).toString('utf8'));
    off += hlen + len;
  }
  return { frames, rest: buf.slice(off) };
}

const sock = await new Promise((res, rej) => {
  const isLocal = net.isIP(wsUrl.hostname) || wsUrl.hostname === 'localhost';
  if (isLocal) {
    const s = net.connect({ host: wsUrl.hostname, port: wsUrl.port || 80 }, () => res(s));
    s.on('error', rej);
    s.setTimeout(20000, () => { s.destroy(); rej(new Error('ws timeout')); });
    return s.__never = true;
  }
  const opts = { host: wsUrl.hostname, port: wsUrl.port || 443, rejectUnauthorized: false };
  if (!net.isIP(wsUrl.hostname)) opts.servername = wsUrl.hostname;
  const s = tls.connect(opts, () => res(s));
  s.on('error', rej);
  s.setTimeout(20000, () => { s.destroy(); rej(new Error('ws timeout')); });
});
sock.write('GET ' + wsUrl.pathname + wsUrl.search + ' HTTP/1.1\r\n' +
  'Host: ' + wsUrl.host + '\r\n' +
  'Upgrade: websocket\r\nConnection: Upgrade\r\n' +
  'Sec-WebSocket-Key: ' + key + '\r\nSec-WebSocket-Version: 13\r\n\r\n');

let buf = Buffer.alloc(0);
let handshaken = false;
let msgId = 0;
const pending = new Map();
let result = null;

const evalP = new Promise((resolve, reject) => {
  const deadline = setTimeout(() => reject(new Error('overall 30s timeout')), 30000);
  sock.on('data', d => {
    buf = Buffer.concat([buf, d]);
    if (!handshaken) {
      const idx = buf.indexOf('\r\n\r\n');
      if (idx < 0) return;
      buf = buf.slice(idx + 4);
      handshaken = true;
      msgId += 1;
      pending.set(msgId, resolve);
      wsSend(sock, JSON.stringify({
        id: msgId, method: 'Runtime.evaluate',
        params: { expression: expr, awaitPromise: true, returnByValue: true },
      }));
    }
    const { frames } = wsFrames(buf);
    for (const f of frames) {
      let m; try { m = JSON.parse(f); } catch { continue; }
      if (m.id && pending.has(m.id)) {
        pending.get(m.id)(m);
        pending.delete(m.id);
      }
    }
    setTimeout(() => { clearTimeout(deadline); }, 0);
  });
});

const resp = await evalP;
const v = resp.result && resp.result.result;
console.log(JSON.stringify(v !== undefined ? (v.value !== undefined ? v.value : v) : resp, null, 1).slice(0, 4000));
sock.destroy();
process.exit(0);
