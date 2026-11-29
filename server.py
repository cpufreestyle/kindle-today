#!/usr/bin/python3
# Kindle "Today" hub: read collector files -> render todo.html; POST /done queues jobs.
# Zero outbound network (Mimosa rule): all API calls live in sync_cloud.py; this process
# only reads /tmp collector files and writes doneq job files.
import html
import io
import json
import os
import random
import re
import secrets
import datetime
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE = '/Users/a1-6/kindle-today'
DONEQ = os.path.join(BASE, 'doneq')
PORT = 18867
MAX_TODO = 12
TSV = '/tmp/kindle-reminders.tsv'
CLOUD = '/tmp/kindle-todo-cloud.json'
HABITS = os.path.join(BASE, 'habits.json')
MANUAL = os.path.join(BASE, 'manual.txt')
LOG = '/tmp/kindle-today-server.log'
HABSTATE = '/tmp/kindle-today-habits.json'
SS_FONT = '/System/Library/Fonts/STHeiti Medium.ttc'
ID_RE = re.compile(r'^[A-Za-z0-9_\-\.:/@]{0,220}$')


def _jload(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def apple_rows():
    rows = []
    try:
        with open(TSV, encoding='utf-8') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue
                cols = line.split('\t')
                if len(cols) != 4:
                    continue
                rid, lst, name, due = cols
                rows.append({'source': 'A', 'id': rid, 'list': lst, 'name': name, 'due': due})
    except FileNotFoundError:
        pass
    return rows


def cloud_rows():
    d = _jload(CLOUD, {})
    rows = []
    for src, key in (('MS', 'ms'), ('G', 'google')):
        sec = d.get(key) or {}
        for t in sec.get('tasks', []):
            rows.append({
                'source': src,
                'id': str(t.get('id', '')),
                'list': str(t.get('list_id', '')),
                'name': str(t.get('name', ''))[:60],
                'due': str(t.get('due', ''))[:10],
            })
    return rows


def manual_rows():
    rows = []
    try:
        with open(MANUAL, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                rows.append({'source': 'S', 'id': 'S' + str(abs(hash(line)))[:12], 'list': 'samsung', 'name': line[:60], 'due': ''})
    except FileNotFoundError:
        pass
    return rows


def human_due(due):
    """Raw YYYY-MM-DD[...] -> 今天/明天/周X/M/D/⚠已过期 (panel '档位化' principle)."""
    if not due:
        return ''
    dstr = str(due)[:10]
    try:
        d = datetime.datetime.strptime(dstr, '%Y-%m-%d').date()
    except Exception:
        return ''
    today = datetime.date.today()
    diff = (d - today).days
    if diff < 0:
        return '⚠过期 ' + str(d.month) + '/' + str(d.day)
    if diff == 0:
        return '今天'
    if diff == 1:
        return '明天'
    if diff <= 6:
        return '周' + WEEK[d.weekday()]
    return str(d.month) + '/' + str(d.day)


def due_key(r):
    """Sort: overdue(0) > dated(1) > undated(2), date asc within group."""
    if not r['due']:
        return (2, '9999-99-99')
    return (0 if str(r['due'])[:10] < datetime.date.today().isoformat() else 1, str(r['due'])[:10])


def habit_rows():
    d = _jload(HABITS, {'habits': []})
    return [str(h.get('name', ''))[:20] for h in d.get('habits', [])]


def sync_time():
    """Newest mtime across collector output files."""
    times = []
    for p in (TSV, CLOUD):
        try:
            times.append(os.path.getmtime(p))
        except Exception:
            pass
    return int(max(times)) if times else 0
_ADD_PAGE = ('<!DOCTYPE html><html><head><meta charset="utf-8">'
             '<meta name="viewport" content="width=device-width,initial-scale=1">'
             '<title>今日 · 手机端</title>'
             '<style>body{font-family:-apple-system,sans-serif;margin:14px;max-width:480px}'
             'h2{font-size:20px;margin:12px 0 6px 0}h3{font-size:17px;margin:12px 0 4px 0}'
             'input{font-size:17px;padding:9px;border:1px solid #999;border-radius:8px}'
             'button{font-size:16px;padding:9px 14px;border-radius:8px;border:1px solid #000;background:#fff}'
             'li{font-size:17px;margin:7px 0;list-style:none}'
             '.x{color:#c00;margin-left:10px;font-weight:bold;cursor:pointer}'
             '.dim{color:#888}</style></head><body>'
             '<h2>记一笔 → Kindle 今日</h2>'
             '<form id="f"><input id="n" placeholder="输入待办" autocomplete="off">'
             '<button>添加</button></form>'
             '<h3>手动待办（点 × 删除）</h3><ul id="list" style="padding-left:0"></ul>'
             '<h3>习惯（≤6 个）</h3><ul id="hlist" style="padding-left:0"></ul>'
             '<form id="hf"><input id="hn" placeholder="新习惯名" autocomplete="off">'
             '<button>加习惯</button></form>'
             '<script>'
             'async function post(u,b){await fetch(u,{method:"POST",'
             'headers:{"Content-Type":"application/json"},body:JSON.stringify(b)})}'
             'async function refresh(){var d=await (await fetch("/debug")).json();'
             'var L=document.getElementById("list");L.innerHTML="";'
             '(d.manual||[]).forEach(function(r){var li=document.createElement("li");'
             'li.textContent=r.name;var a=document.createElement("a");a.className="x";'
             'a.textContent="×";a.dataset.n=r.name;li.appendChild(a);L.appendChild(li)});'
             'if(!(d.manual||[]).length){L.innerHTML="<li class=\\"dim\\">暂无</li>"}'
             'var HL=document.getElementById("hlist");HL.innerHTML="";'
             '(d.habits||[]).forEach(function(n){var li=document.createElement("li");'
             'li.textContent=n;var a=document.createElement("a");a.className="x";'
             'a.textContent="×";a.dataset.h=n;li.appendChild(a);HL.appendChild(li)});}'
             'document.getElementById("f").onsubmit=async function(e){e.preventDefault();'
             'var n=document.getElementById("n").value.trim();if(!n)return;'
             'await post("/add",{name:n});document.getElementById("n").value="";refresh()};'
             'document.getElementById("hf").onsubmit=async function(e){e.preventDefault();'
             'var n=document.getElementById("hn").value.trim();if(!n)return;'
             'await post("/habit",{op:"add",name:n});document.getElementById("hn").value="";refresh()};'
             'document.body.onclick=async function(e){if(e.target.className!=="x")return;'
             'if(e.target.dataset.n){await post("/del",{name:e.target.dataset.n})}'
             'else if(e.target.dataset.h){await post("/habit",{op:"del",name:e.target.dataset.h})}'
             'refresh()};'
             'refresh()'
             '</script></body></html>')

WEEK = '一二三四五六日'
CSS = (
    'body{background:#fff;color:#000;font-family:sans-serif;margin:8px;font-size:21px;-webkit-user-select:none;user-select:none}'
    '.meta{font-size:17px;color:#444;margin:2px 0 6px 0;font-weight:bold}'
    '.stats{overflow:hidden;margin:4px 0 8px 0}'
    '.stat{float:left;width:32%;margin-right:2%;border:2px solid #000;border-radius:12px;padding:7px 2px;text-align:center;box-sizing:border-box}'
    '.stat.last{margin-right:0}'
    '.stat .n{font-size:25px;font-weight:bold}'
    '.stat .t{font-size:14px;color:#444;margin-top:1px}'
    '.pbar{clear:both;border:2px solid #000;border-radius:6px;height:5px;margin:0 0 8px 0;overflow:hidden}'
    '.pfill{height:100%;background:#000;width:0}'
    '.sec{clear:both;font-size:20px;font-weight:bold;margin:9px 0 2px 0;border-top:2px solid #000;padding-top:6px}'
    '.row{clear:both;position:relative;padding:8px 48px 8px 36px;min-height:34px;line-height:1.3;border-bottom:2px solid #000}'
    '#colL .row:last-child,#colR .row:last-child{border-bottom:none}'
    '.tag{position:absolute;left:0;top:50%;margin-top:-11px;border:2px solid #000;border-radius:5px;padding:0 4px;font-size:14px;font-weight:bold;line-height:19px}'
    '.name{font-size:23px;word-break:break-all}'
    '.name.bold{font-weight:bold}'
    '.due{display:inline-block;border:2px solid #000;border-radius:6px;padding:0 6px;margin-left:8px;white-space:nowrap}'
    '.due.hot{font-weight:bold}'
    '.due.warn{background:#000;color:#fff;font-weight:bold}'
    '.streak{display:inline-block;border:none;padding:0;margin-left:10px;font-weight:normal;color:#444}'
    '.chk{position:absolute;right:0;top:50%;margin-top:-16px;width:32px;height:32px;border:2px solid #000;border-radius:50%;font-size:18px;line-height:30px;text-align:center}'
    '.done .chk{background:#000;color:#fff}'
    '.done .name{color:#444;text-decoration:line-through}'
    '.empty{clear:both;font-size:18px;color:#444;padding:12px 2px}'
    '.more{clear:both;font-size:16px;color:#444;padding:5px 2px}'
    'footer{clear:both;border-top:2px solid #000;margin-top:8px;padding-top:6px;text-align:right}'
    '#rf{font-size:17px;padding:6px 16px;background:#fff;color:#000;border:2px solid #000;border-radius:8px}'
    '#cols{overflow:hidden;clear:both}'
    '#colL{float:left;width:29%;border-right:2px solid #000;box-sizing:border-box;padding-right:10px}'
    '#colR{float:left;width:66%;margin-left:3%;padding-left:2px}'
)
def render():
    now = datetime.datetime.now()
    dateline = '%d月%d日 周%s' % (now.month, now.day, WEEK[now.weekday()])
    tstr = datetime.datetime.fromtimestamp(sync_time()).strftime('%H:%M') if sync_time() else '--:--'
    hab = habit_rows()
    rows = apple_rows() + cloud_rows() + manual_rows()
    rows.sort(key=due_key)
    shown = rows[:MAX_TODO]
    extra = len(rows) - len(shown)
    p = []
    p.append('<!DOCTYPE html><html><head><meta charset="utf-8">')
    p.append('<meta http-equiv="X-UA-Compatible" content="IE=edge">')
    p.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    n_max = max(len(hab), len(shown), 1)
    rows_budget = max(300, 1180 - 170)
    row_h = max(44, rows_budget // n_max)
    fs = max(17, min(38, int(row_h / 1.9)))
    pad = min(128, max(6, int((row_h - fs * 1.3) / 2)))
    fs_l = fs
    fs_s = max(11, int(fs * 0.62))
    chk_r = int(fs * 1.45)
    chk_l = max(24, int(fs_l * 1.4))
    ov = ('<style>'
          '.name,#colR .name,#colL .name{font-size:' + str(fs) + 'px}'
          '.sec{font-size:' + str(int(fs * 0.85)) + 'px}'
          '.meta{font-size:' + str(fs_s) + 'px}'
          '.stat .n{font-size:' + str(int(fs * 1.2)) + 'px}'
          '.tag{font-size:' + str(fs_s) + 'px;line-height:' + str(fs_s + 6) + 'px;top:50%;margin-top:-' + str(int((fs_s + 6) / 2) + 1) + 'px}'
          '.due,.streak{font-size:' + str(int(fs * 0.72)) + 'px;line-height:' + str(int(fs * 0.72) + 6) + 'px}'
          '.chk{width:' + str(chk_r) + 'px;height:' + str(chk_r) + 'px;line-height:' + str(chk_r - 4) + 'px;font-size:' + str(int(chk_r * 0.55)) + 'px;top:50%;margin-top:-' + str(int(chk_r / 2) + 1) + 'px}'
          '#colL .chk{width:' + str(chk_l) + 'px;height:' + str(chk_l) + 'px;line-height:' + str(chk_l - 4) + 'px;font-size:' + str(int(chk_l * 0.55)) + 'px;top:50%;margin-top:-' + str(int(chk_l / 2) + 1) + 'px}'
          '.row.todo{padding-right:' + str(chk_r + 14) + 'px}'
          '#colL .row{padding-right:' + str(chk_l + 14) + 'px}'
          '.row{padding-top:' + str(pad) + 'px;padding-bottom:' + str(pad) + 'px}'
          '</style>')
    p.append('<title>今日毕</title><style>' + CSS + ov + '</style></head><body>')
    p.append('<div class="meta">' + dateline + ' · 同步 ' + tstr + '</div>')
    p.append('<div class="stats">')
    p.append('<div class="stat"><div class="n" id="s-todo">' + str(len(rows)) + '</div><div class="t">待办</div></div>')
    p.append('<div class="stat"><div class="n" id="s-hab">…</div><div class="t">习惯</div></div>')
    p.append('<div class="stat last"><div class="n" id="s-done">…</div><div class="t">已完成</div></div>')
    p.append('</div>')
    p.append('<div class="pbar"><div class="pfill" id="pfill"></div></div>')
    p.append('<div id="cols">')
    p.append('<div id="colL"><div class="sec">✎ 习惯</div>')
    for name in hab:
        p.append('<div class="row habit" data-habit="' + html.escape(name) + '">' +
                 '<div class="name">' + html.escape(name) +
                 '<span class="streak">…</span></div>' +
                 '<div class="chk"></div></div>')
    p.append('</div>')
    p.append('<div id="colR"><div class="sec">☑ 待办（' + str(len(rows)) + '）</div>')
    if not shown:
        p.append('<div class="empty">今天没有待办 · 手机端 add.html 可添加</div>')
    for r in shown:
        hd = human_due(r['due'])
        nmcls = 'name bold' if hd.startswith('⚠') else 'name'
        dcls = 'due warn' if hd.startswith('⚠') else ('due hot' if hd == '今天' else 'due')
        due_html = ('<span class="' + dcls + '">' + html.escape(hd) + '</span>') if hd else ''
        p.append('<div class="row todo" data-id="' + html.escape(r['id'], quote=True) +
                 '" data-list="' + html.escape(r['list'], quote=True) +
                 '" data-source="' + r['source'] + '">' +
                 '<div class="tag">' + r['source'] + '</div>' +
                 '<div class="' + nmcls + '">' + html.escape(r['name']) + due_html + '</div>' +
                 '<div class="chk"></div></div>')
    p.append('<div id="arch"></div>')
    if extra > 0:
        p.append('<div class="more">还有 %d 条未显示（去手机端看全部）</div>' % extra)
    p.append('</div></div>')
    p.append('<footer><button id="rf">刷新</button></footer>')
    p.append('<script src="js/polyfill.min.js"></script><script src="js/jquery.js"></script>')
    p.append('<script src="script.js"></script></body></html>')
    return ''.join(p)
def _peak():
    """24h peak (temp, time) from panel alert history; None if unavailable."""
    try:
        with open('/Users/a1-6/kindle-panel/history.json', encoding='utf-8') as f:
            h = json.load(f)
        best = max(h, key=lambda t: t[1])
        return best[1], best[0]
    except Exception:
        return None, ''


def draw_ss():
    """Screensaver 1072x1448: todos + habits (top) + quantized metrics (bottom).
    No timestamps; metrics rounded so the PNG changes only when data truly shifts."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (1072, 1448), '#ffffff')
    dr = ImageDraw.Draw(img)

    def F(size):
        return ImageFont.truetype(SS_FONT, size)

    now = datetime.datetime.now()
    today_iso = datetime.date.today().isoformat()
    dr.text((60, 60), '今日毕', font=F(72), fill='#000000')
    dr.text((60, 170), '%d月%d日 周%s' % (now.month, now.day, WEEK[now.weekday()]), font=F(40), fill='#444444')
    dr.line((60, 245, 1012, 245), fill='#000000', width=3)
    dr.text((60, 285), '待办', font=F(44), fill='#000000')
    rows = apple_rows() + cloud_rows() + manual_rows()
    rows.sort(key=due_key)
    y = 370
    for r in rows[:8]:
        hd = human_due(r['due'])
        dr.text((60, y), hd, font=F(34), fill='#000000' if hd.startswith('⚠') else '#444444')
        dr.text((330, y), (r['name'] or '')[:22], font=F(40), fill='#000000')
        y += 78
    if not rows:
        dr.text((60, y), '今天没有待办', font=F(40), fill='#444444')
    dr.text((60, 975), '习惯', font=F(44), fill='#000000')
    hy = 1040
    hstate = _jload(HABSTATE, {})
    total = 0
    done = 0
    for name in habit_rows()[:4]:
        total += 1
        days = hstate.get(name) or {}
        if days.get(today_iso):
            done += 1
            dr.text((60, hy), '☑ ' + name[:14], font=F(38), fill='#000000')
        else:
            dr.text((60, hy), '□ ' + name[:14], font=F(38), fill='#000000')
        hy += 64
    dr.line((60, 1265, 1012, 1265), fill='#000000', width=2)
    sensors = _jload('/tmp/kindle-sensors.json', {})
    wx = _jload('/tmp/kindle-wx.json', {})
    seg1 = ''
    if wx.get('txt'):
        seg1 = str(wx.get('txt'))[:12] + ' ' + str(wx.get('range', ''))[:10] + '  '
    if sensors.get('cpu_temp'):
        seg1 += '温%d° 风%d GPU%d%%' % (
            int(round(sensors.get('cpu_temp', 0) or 0)),
            int(round((sensors.get('fan', 0) or 0) / 100.0) * 100),
            int(round((sensors.get('gpu', 0) or 0) / 5.0) * 5))
    if seg1:
        dr.text((60, 1295), seg1[:34], font=F(34), fill='#000000')
    pt, ptt = _peak()
    seg2 = ''
    if pt:
        seg2 = '24h 峰温%d°@%s · ' % (int(pt), ptt)
    seg2 += '待办%d · 习惯%d/%d' % (len(rows), done, total)
    dr.text((60, 1350), seg2[:36], font=F(34), fill='#444444')
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        try:
            if self.path == '/health':
                body = json.dumps({'ok': True,
                                   'apple': len(apple_rows()),
                                   'cloud': len(cloud_rows()),
                                   'ts': int(time.time())}).encode()
                self._ok(body, 'application/json')
            elif self.path == '/debug':
                self._ok(json.dumps({'apple': apple_rows(),
                                     'cloud': cloud_rows(),
                                     'manual': manual_rows(),
                                     'habits': habit_rows()}).encode(), 'application/json')
            elif self.path.startswith('/add.html'):
                self._ok(_ADD_PAGE.encode('utf-8'), 'text/html; charset=utf-8')
            elif self.path.startswith('/ss-today.png'):
                self._ok(draw_ss(), 'image/png')
            elif self.path.startswith('/todo.html'):
                self._ok(render().encode('utf-8'), 'text/html; charset=utf-8')
            else:
                self._ok(b'not found', 'text/plain', 404)
        except Exception as e:
            try:
                self._ok(('render error: ' + str(e)[:100]).encode(), 'text/plain', 500)
            except Exception:
                pass

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 4096:
            self._ok(b'too large', 'text/plain', 413)
            return
        raw = self.rfile.read(n) if n else b'{}'
        if self.path.startswith('/add'):
            self._add(raw)
            return
        if self.path.startswith('/habitstate'):
            self._habitstate(raw)
            return
        if self.path.startswith('/habit'):
            self._habit(raw)
            return
        if self.path.startswith('/del'):
            self._del(raw)
            return
        if not self.path.startswith('/done'):
            self._ok(b'not found', 'text/plain', 404)
            return
        try:
            jobs = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            self._ok(b'bad json', 'text/plain', 400)
            return
        if isinstance(jobs, dict):
            jobs = [jobs]
        if not isinstance(jobs, list) or len(jobs) > 100:
            self._ok(b'bad body', 'text/plain', 400)
            return
        n_ok = 0
        for job in jobs:
            src = str(job.get('source', ''))
            tid = str(job.get('id', ''))
            lid = str(job.get('list', ''))
            if src not in ('A', 'MS', 'G', 'S') or not tid or not ID_RE.match(tid) or (src in ('MS', 'G') and not ID_RE.match(lid)):
                continue
            n_ok += 1
            fn = str(int(time.time())) + '-' + secrets.token_hex(4) + '.json'
            fd = os.path.join(DONEQ, fn)
            if not os.path.realpath(fd).startswith(os.path.realpath(DONEQ) + os.sep):
                continue
            if not os.path.isdir(DONEQ):
                os.makedirs(DONEQ, exist_ok=True)
            with open(fd, 'w', encoding='utf-8') as f:
                json.dump({'source': src, 'id': tid, 'list': lid, 't': int(time.time())}, f, ensure_ascii=False)
        self._ok(('{"ok":true,"queued":' + str(n_ok) + '}').encode(), 'application/json')
        fn = str(int(time.time())) + '-' + secrets.token_hex(4) + '.json'
        fd = os.path.join(DONEQ, fn)
        if not os.path.realpath(fd).startswith(os.path.realpath(DONEQ) + os.sep):
            self._ok(b'bad job', 'text/plain', 400)
            return
        if not os.path.isdir(DONEQ):
            os.makedirs(DONEQ, exist_ok=True)
        with open(fd, 'w', encoding='utf-8') as f:
            json.dump({'source': src, 'id': tid, 'list': lid, 't': int(time.time())}, f, ensure_ascii=False)
        self._ok(b'{"ok":true}', 'application/json')

    def _habitstate(self, raw):
        """Device fetchloop uploads raw today_habits object -> /tmp for screensaver."""
        try:
            data = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            self._ok(b'bad json', 'text/plain', 400)
            return
        if not isinstance(data, dict):
            self._ok(b'bad body', 'text/plain', 400)
            return
        try:
            with open(HABSTATE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            self._ok(b'write failed', 'text/plain', 500)
            return
        self._ok(b'{"ok":true}', 'application/json')

    def _del(self, raw):
        """Phone: delete a manual todo line from manual.txt."""
        try:
            data = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            self._ok(b'bad json', 'text/plain', 400)
            return
        name = str(data.get('name', '')).strip()[:80]
        if not name:
            self._ok(b'bad name', 'text/plain', 400)
            return
        kept = []
        try:
            with open(MANUAL, encoding='utf-8') as f:
                kept = [ln.rstrip('\n') for ln in f if not ln.strip() or ln.strip().startswith('#') or ln.strip() != name]
        except Exception:
            pass
        try:
            fd = MANUAL + '.new'
            with open(fd, 'w', encoding='utf-8') as f:
                f.write('\n'.join(kept) + ('\n' if kept else ''))
            os.replace(fd, MANUAL)
        except Exception:
            self._ok(b'write failed', 'text/plain', 500)
            return
        self._ok(b'{"ok":true}', 'application/json')

    def _habit(self, raw):
        """Phone: add/remove a habit in habits.json (max 6)."""
        try:
            data = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            self._ok(b'bad json', 'text/plain', 404)
            return
        op = str(data.get('op', ''))
        name = str(data.get('name', '')).strip().replace('\n', ' ')[:20]
        try:
            with open(HABITS, encoding='utf-8') as f:
                conf = json.load(f)
        except Exception:
            conf = {'habits': []}
        names = [str(h.get('name', '')) for h in conf.get('habits', [])]
        if op == 'add' and name and name not in names and len(names) < 6:
            names.append(name)
        elif op == 'del':
            names = [n for n in names if n != name]
        conf['habits'] = [{'name': n} for n in names]
        try:
            fd = HABITS + '.new'
            with open(fd, 'w', encoding='utf-8') as f:
                json.dump(conf, f, ensure_ascii=False, indent=1)
            os.replace(fd, HABITS)
        except Exception:
            self._ok(b'write failed', 'text/plain', 500)
            return
        self._ok(b'{"ok":true}', 'application/json')

    def _add(self, raw):
        """Phone quick-capture: append a manual (source S) todo line to manual.txt."""
        try:
            data = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            self._ok(b'bad json', 'text/plain', 400)
            return
        name = str(data.get('name', '')).strip().replace('\n', ' ')[:80]
        if not name:
            self._ok(b'bad name', 'text/plain', 400)
            return
        existing = []
        try:
            with open(MANUAL, encoding='utf-8') as f:
                existing = [ln.strip() for ln in f if ln.strip() and not ln.startswith('#')]
        except Exception:
            pass
        if name in existing:
            self._ok(b'{"ok":true,"dup":true}', 'application/json')
            return
        try:
            with open(MANUAL, 'a', encoding='utf-8') as f:
                f.write(name + '\n')
        except Exception:
            self._ok(b'write failed', 'text/plain', 500)
            return
        self._ok(b'{"ok":true}', 'application/json')

    def _ok(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    HTTPServer(('0.0.0.0', PORT), H).serve_forever()


if __name__ == '__main__':
    main()
