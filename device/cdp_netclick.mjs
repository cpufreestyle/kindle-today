// CDP network watcher for Comet: clicks a button (real mouse events) while recording XHR/fetch
// requests + responses. Used to see what GCP console's backend actually returns on save.
// Usage: node cdp_netclick.mjs <tabId> <buttonTextRegex> [filterRegex]
import crypto from 'crypto';
import net from 'net';

const [, , tabId, pattern, filterRe = '.'] = process.argv;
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
const reqs = new Map();
const log = [];
const send = (method, params) => new Promise(res => {
  id += 1; waiters.set(id, res); sock.write(frame(JSON.stringify({ id, method, params })));
});
sock.on('data', d => {
  buf = Buffer.concat([buf, d]);
  if (!ready) { const i = buf.indexOf('\r\n\r\n'); if (i < 0) return; buf = buf.slice(i + 4); ready = true; main(); return; }
  for (const f of parse(buf)) {
    let m; try { m = JSON.parse(f); } catch { continue; }
    if (m.id && waiters.has(m.id)) { waiters.get(m.id)(m); waiters.delete(m.id); continue; }
    if (m.method === 'Network.requestWillBeSent') {
      const u = m.params.request.url;
      if (m.params.type === 'XHR' || m.params.type === 'Fetch') {
        reqs.set(m.params.requestId, { url: u, method: m.params.request.method, post: (m.params.request.postData || '').slice(0, 300) });
      }
    }
    if (m.method === 'Network.responseReceived' && reqs.has(m.params.requestId)) {
      reqs.get(m.params.requestId).status = m.params.response.status;
    }
    if (m.method === 'Network.loadingFinished' && reqs.has(m.params.requestId)) {
      log.push(reqs.get(m.params.requestId));
    }
  }
});
sock.write('GET ' + wsUrl.pathname + ' HTTP/1.1\r\nHost: ' + wsUrl.host +
  '\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ' + key +
  '\r\nSec-WebSocket-Version: 13\r\n\r\n');

const evaluate = async expression => {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  return r.result && r.result.result ? r.result.result.value : undefined;
};

async function main() {
  await send('Network.enable', {});
  const pt = await evaluate(`(()=>{const re=new RegExp(${JSON.stringify(pattern)});
    const b=[...document.querySelectorAll('button')].find(x=>re.test(x.innerText.trim()));
    if(!b)return null;b.scrollIntoView({block:'center'});
    const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,t:b.innerText.trim(),d:b.disabled}})()`);
  if (!pt) { console.log('NOT_FOUND'); sock.destroy(); process.exit(4); }
  await new Promise(r => setTimeout(r, 400));
  for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) {
    await send('Input.dispatchMouseEvent', { type, x: pt.x, y: pt.y, button: 'left', clickCount: 1 });
    await new Promise(r => setTimeout(r, 80));
  }
  await new Promise(r => setTimeout(r, 6000));
  const fre = new RegExp(filterRe);
  console.log('clicked:', pt.t, '| 网络请求总数:', log.length);
  log.filter(r => fre.test(r.url)).slice(-12).forEach(r => {
    const u = r.url.replace('https://clients6.google.com', '').split('?')[0].slice(0, 110);
    console.log(' ', r.status, r.method, u);
    if (r.post) console.log('     body:', r.post.replace(/\s+/g, ' ').slice(0, 260));
  });
  const homeAfter = await evaluate(`document.getElementById('_0rif_mat-input-1') ? document.getElementById('_0rif_mat-input-1').value : '(无此元素)'`);
  console.log('首页输入框当前值:', homeAfter);
  sock.destroy();
  process.exit(0);
}
