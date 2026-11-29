// CDP real-input clicker for Comet: dispatches genuine mouse events at a point (or at the
// center of the first button whose text matches) via Input.dispatchMouseEvent.
// GCP console ignores synthetic el.click(); it needs mousedown/mouseup sequences.
// Usage: node cdp_click.mjs <tabId> <buttonTextRegex>
import crypto from 'crypto';
import net from 'net';

const [, , tabId, pattern] = process.argv;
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

async function evaluate(expression) {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  return r.result && r.result.result ? r.result.result.value : undefined;
}

async function main() {
  const pt = await evaluate(`(()=>{const re=new RegExp(${JSON.stringify(pattern)});
    const b=[...document.querySelectorAll('button')].find(x=>re.test(x.innerText.trim()));
    if(!b)return null;b.scrollIntoView({block:'center'});
    const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,t:b.innerText.trim(),d:b.disabled}})()`);
  if (!pt) { console.log('NOT_FOUND'); sock.destroy(); process.exit(4); }
  if (pt.d) { console.log('DISABLED: ' + pt.t); sock.destroy(); process.exit(5); }
  await new Promise(r => setTimeout(r, 400));
  const p2 = await evaluate(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()===${JSON.stringify(pt.t)});
    const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) {
    await send('Input.dispatchMouseEvent', { type, x: p2.x, y: p2.y, button: 'left', clickCount: 1 });
    await new Promise(r => setTimeout(r, 80));
  }
  await new Promise(r => setTimeout(r, 3000));
  const after = await evaluate(`(()=>{const d=document.querySelector('mat-dialog-container,[role=dialog]');
    return {dialog:d?d.innerText.replace(/\\n+/g,' | ').slice(0,420):null,
      btns:d?[...d.querySelectorAll('button')].map(b=>b.innerText.trim()).filter(Boolean):[],
      status:(document.body.innerText.match(/发布状态\\s*\\n?\\s*([^\\n]{1,12})/)||[])[1]||''}})()`);
  console.log(JSON.stringify({ clicked: pt.t, ...after }, null, 1));
  sock.destroy();
  process.exit(0);
}
