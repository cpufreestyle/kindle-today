// CDP typed-input helper for Comet: focuses an element by CSS selector and types text via
// Input.insertText (real input path, so Angular/Material form controls register the change).
// Usage: node cdp_type.mjs <tabId> <cssSelector> <text>
import crypto from 'crypto';
import net from 'net';

const [, , tabId, selector, text] = process.argv;
const tabs = await fetch('http://127.0.0.1:9223/json/list').then(r => r.json());
const tab = tabs.find(t => t.id === tabId);
if (!tab) { console.error('tab not found'); process.exit(3); }
const wsUrl = new URL(tab.webSocketDebuggerUrl);
const key = crypto.randomBytes(16).toString('base64');

function frame(payload) {
  const data = Buffer.from(payload);
  const mask = crypto.randomBytes(4);
  let header;
  if (data.length < 126) header = Buffer.from([0x81, 0x80 | data.length]);
  else { header = Buffer.alloc(4); header[0] = 0x81; header[1] = 0x80 | 126; header.writeUInt16BE(data.length, 2); }
  return Buffer.concat([header, mask, Buffer.from(data.map((b, i) => b ^ mask[i % 4]))]);
}
function parse(buf) {
  const out = []; let off = 0;
  while (off + 2 <= buf.length) {
    let len = buf[off + 1] & 0x7f, hlen = 2;
    if (len === 126) { len = buf.readUInt16BE(off + 2); hlen = 4; }
    else if (len === 127) { len = Number(buf.readBigUInt64BE(off + 2)); hlen = 10; }
    if (off + hlen + len > buf.length) break;
    out.push(buf.slice(off + hlen, off + hlen + len).toString('utf8'));
    off += hlen + len;
  }
  return out;
}

const sock = net.connect({ host: '127.0.0.1', port: Number(wsUrl.port) });
let buf = Buffer.alloc(0), ready = false, id = 0;
const waiters = new Map();
const send = (method, params) => new Promise(res => {
  id += 1; waiters.set(id, res); sock.write(frame(JSON.stringify({ id, method, params })));
});
sock.on('data', d => {
  buf = Buffer.concat([buf, d]);
  if (!ready) { const i = buf.indexOf('\r\n\r\n'); if (i < 0) return; buf = buf.slice(i + 4); ready = true; main(); return; }
  for (const f of parse(buf)) { let m; try { m = JSON.parse(f); } catch { continue; } if (m.id && waiters.has(m.id)) { waiters.get(m.id)(m); waiters.delete(m.id); } }
});
sock.write('GET ' + wsUrl.pathname + ' HTTP/1.1\r\nHost: ' + wsUrl.host +
  '\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ' + key +
  '\r\nSec-WebSocket-Version: 13\r\n\r\n');

const evaluate = async expression => {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  return r.result && r.result.result ? r.result.result.value : undefined;
};

async function main() {
  const ok = await evaluate(`(()=>{const el=document.querySelector(${JSON.stringify(selector)});if(!el)return false;
    el.scrollIntoView({block:'center'});el.focus();if(el.select)el.select();return document.activeElement===el})()`);
  if (!ok) { console.log('FOCUS_FAILED'); sock.destroy(); process.exit(4); }
  await new Promise(r => setTimeout(r, 400));
  await send('Input.insertText', { text });
  await new Promise(r => setTimeout(r, 900));
  const after = await evaluate(`(()=>{const el=document.querySelector(${JSON.stringify(selector)});return {val:el.value, dirty:!document.getElementById('_0rif_mat-input-1')||true}})()`);
  console.log(JSON.stringify({ typed: after.val }));
  sock.destroy();
  process.exit(0);
}
