// Diagnostic: real CDP mouse click at a fixed point, printing every CDP acknowledgement and
// whether the page received pointer events. Usage: node cdp_clickprobe.mjs <tabId> <x> <y>
import crypto from 'crypto';
import net from 'net';

const [, , tabId, xs, ys] = process.argv;
const tabs = await fetch('http://127.0.0.1:9223/json/list').then(r => r.json());
const tab = tabs.find(t => t.id === tabId);
if (!tab) { console.error('tab not found'); process.exit(3); }
const u = new URL(tab.webSocketDebuggerUrl);
const sock = net.connect({ host: '127.0.0.1', port: Number(u.port) });
const key = crypto.randomBytes(16).toString('base64');
let buf = Buffer.alloc(0), ready = false, id = 0;
const waiters = new Map();

function frame(p) {
  const d = Buffer.from(p), m = crypto.randomBytes(4);
  let h;
  if (d.length < 126) h = Buffer.from([0x81, 0x80 | d.length]);
  else { h = Buffer.alloc(4); h[0] = 0x81; h[1] = 0x80 | 126; h.writeUInt16BE(d.length, 2); }
  return Buffer.concat([h, m, Buffer.from(d.map((b, i) => b ^ m[i % 4]))]);
}
function parse(b) {
  const out = []; let off = 0;
  while (off + 2 <= b.length) {
    let len = b[off + 1] & 0x7f, hlen = 2;
    if (len === 126) { len = b.readUInt16BE(off + 2); hlen = 4; }
    else if (len === 127) { len = Number(b.readBigUInt64BE(off + 2)); hlen = 10; }
    if (off + hlen + len > b.length) break;
    out.push(b.slice(off + hlen, off + hlen + len).toString('utf8'));
    off += hlen + len;
  }
  return out;
}

const send = (method, params) => new Promise(res => {
  id += 1; waiters.set(id, res); sock.write(frame(JSON.stringify({ id, method, params })));
});
const evaluate = async expression => {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  return r.result && r.result.result ? r.result.result.value : JSON.stringify(r).slice(0, 200);
};

function onFrame(f) {
  let m; try { m = JSON.parse(f); } catch { return; }
  if (m.id && waiters.has(m.id)) { waiters.get(m.id)(m); waiters.delete(m.id); }
}
function drain() {
  const { rest } = (() => {
    let off = 0;
    while (off + 2 <= buf.length) {
      let len = buf[off + 1] & 0x7f, hlen = 2;
      if (len === 126) { len = buf.readUInt16BE(off + 2); hlen = 4; }
      else if (len === 127) { len = Number(buf.readBigUInt64BE(off + 2)); hlen = 10; }
      if (off + hlen + len > buf.length) break;
      onFrame(buf.slice(off + hlen, off + hlen + len).toString('utf8'));
      off += hlen + len;
    }
    return { rest: buf.slice(off) };
  })();
  buf = rest;
}

sock.on('data', d => {
  buf = Buffer.concat([buf, d]);
  if (!ready) {
    const i = buf.indexOf('\r\n\r\n');
    if (i < 0) return;
    buf = buf.slice(i + 4);
    ready = true;
    main();
    drain();
    return;
  }
  drain();
});
sock.write('GET ' + u.pathname + ' HTTP/1.1\r\nHost: ' + u.host +
  '\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ' + key +
  '\r\nSec-WebSocket-Version: 13\r\n\r\n');

async function main() {
  const x = Number(xs), y = Number(ys);
  await evaluate("window.__hits=[];['pointerdown','mousedown','mouseup','click'].forEach(t=>document.addEventListener(t,e=>window.__hits.push(t+'@'+e.target.tagName+'@'+e.clientX+','+e.clientY),true)); 'armed'");
  for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) {
    const r = await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
    console.log(type, '→ CDP 应答:', r.error ? 'ERROR ' + JSON.stringify(r.error) : 'ok');
    await new Promise(r => setTimeout(r, 120));
  }
  await new Promise(r => setTimeout(r, 800));
  console.log('页面收到的事件:', await evaluate('JSON.stringify(window.__hits)'));
  sock.destroy();
  process.exit(0);
}
