#!/usr/bin/python3
# Kindle Today one-shot health check (panel check.py heritage): end-to-end items.
# Run: /usr/bin/python3 /Users/a1-6/kindle-today/check.py   (exit 0 = all green)
import datetime
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time
import urllib.request

BASE = '/Users/a1-6/kindle-today'
DEV = ('192.168.15.244', 23)

_PASSED = []
_FAILED = []


def item(name, cond, detail=''):
    tag = '[✓]' if cond else '[✗]'
    line = tag + ' ' + name + ((' · ' + detail) if detail else '')
    print(line)
    (_PASSED if cond else _FAILED).append(name)


def _op(path):
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def dev_cmd(cmd, wait=12):
    """Run one command on device via telnet (sleep-first: telnetd needs IAC negotiation time)."""
    payload = 'echo MARKER; ' + cmd + '; echo ENDSTOP'
    sh = ('( sleep 2; printf %s; sleep 5; printf "exit\\n" ) | nc -w %d %s %s'
          % (shlex.quote(payload + '\n'), wait, DEV[0], str(DEV[1])))
    try:
        p = subprocess.run(['/bin/bash', '-c', sh], capture_output=True, timeout=wait + 15)
        return p.stdout.decode('utf-8', 'replace')
    except Exception as e:
        return 'DEV-ERR ' + str(e)[:80]


def main():
    print('== Kindle Today 体检 ==')
    # 1) Mac server
    try:
        op = _op(None)
        r = op.open('http://127.0.0.1:18867/health', timeout=5)
        h = json.loads(r.read().decode())
        item('Mac server :18867', h.get('ok') is True,
             'apple=%d cloud=%d' % (h.get('apple', -1), h.get('cloud', -1)))
    except Exception as e:
        item('Mac server :18867', False, str(e)[:60])
    # 2) LaunchAgents
    try:
        out = subprocess.run(['launchctl', 'list'], capture_output=True, timeout=10).stdout.decode()
        for lbl in ('com.kindle.reminders', 'com.kindle.today-server', 'com.kindle.todo-cloud'):
            item('LaunchAgent ' + lbl, lbl in out)
    except Exception as e:
        item('LaunchAgents', False, str(e)[:60])
    # 3) collector files fresh
    for path, name, lim in (('/tmp/kindle-reminders.tsv', '苹果采集 TSV', 900),
                            ('/tmp/kindle-todo-cloud.json', '云同步 JSON', 900)):
        try:
            age = time.time() - os.path.getmtime(path)
            item(name, age < lim, '%ds 前' % int(age))
        except Exception:
            item(name, False, '文件不存在')
    # 4) source statuses
    try:
        d = json.load(open('/tmp/kindle-todo-cloud.json'))
        gs = d.get('google', {})
        item('谷歌源', gs.get('status') == 'ok', str(gs.get('msg', ''))[:60])
        ms = d.get('ms', {})
        item('微软源', ms.get('status') == 'ok', ms.get('status', ''))
    except Exception as e:
        item('云源状态', False, str(e)[:60])
    # 5) render sanity
    try:
        html = _op(None).open('http://127.0.0.1:18867/todo.html', timeout=5).read().decode('utf-8', 'replace')
        item('todo.html 渲染', 'class="stats"' in html and 'row todo' in html)
    except Exception as e:
        item('todo.html 渲染', False, str(e)[:60])
    # 6) screensaver png
    try:
        png = _op(None).open('http://127.0.0.1:18867/ss-today.png', timeout=8).read()
        item('屏保图 /ss-today.png', len(png) > 10000 and png[:2] == b'\x89P', '%d 字节' % len(png))
    except Exception as e:
        item('屏保图', False, str(e)[:60])
    # 7) device channel
    try:
        s = socket.create_connection(('192.168.15.244', 23), timeout=5)
        s.close()
        item('设备通道 telnet', True)
    except Exception as e:
        item('设备通道 telnet', False, str(e)[:50])
    # 8) fetchloop alive on device (clean markers; echoed command contains no digits)
    out = dev_cmd('pgrep -f fetchloop-today.sh')
    item('fetchloop 存活', 'ENDSTOP' in out and 'DEV-ERR' not in out
         and bool(re.search(r'[0-9]{2,7}', out)))
    # 9) habit-state backflow
    try:
        age = time.time() - os.path.getmtime('/tmp/kindle-today-habits.json')
        item('习惯状态回流', age < 86400, '%ds 前' % int(age))
    except Exception:
        item('习惯状态回流', False, '从未上传')
    # 10) Mac disk (panel lesson: data volume)
    try:
        du = shutil.disk_usage('/System/Volumes/Data')
        free_g = du.free / 1024 ** 3
        item('Mac 磁盘余量', free_g > 20, '%.0fG' % free_g)
    except Exception as e:
        item('Mac 磁盘', False, str(e)[:40])
    print('== %d 项通过，%d 项异常 ==' % (len(_PASSED), len(_FAILED)))
    return 0 if not _FAILED else 1


if __name__ == '__main__':
    import sys
    sys.exit(main())
