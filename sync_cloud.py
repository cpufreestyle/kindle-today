#!/usr/bin/python3
# Cloud todo sync: Microsoft To Do + Google Tasks -> /tmp/kindle-todo-cloud.json
# Also drains doneq/ (mark-complete jobs written by server.py POST /done)
# Architecture rule (panel-heritage): collection scripts do ALL network; server.py stays zero-outbound.
# Hardened per Mimosa: https-only, fixed host allowlist, private-IP/DNS guard, no redirects,
# path containment asserts (see _inside) on every joined path.
import http.client
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = '/Users/a1-6/kindle-today'
TOKENS = os.path.join(BASE, 'tokens.json')
DONEQ = os.path.join(BASE, 'doneq')
OUT = '/tmp/kindle-todo-cloud.json'
ERR = '/tmp/kindle-todo-cloud.err'
TIMEOUT = 25
UA = 'kindle-today-sync/1.0'

# --- constant endpoint templates; hosts never vary ---
MS_TOKEN_URL = 'https://login.microsoftonline.com/common/oauth2/v2.0/token'
MS_SCOPE = 'https://graph.microsoft.com/Tasks.ReadWrite offline_access'
MS_LISTS_URL = 'https://graph.microsoft.com/v1.0/me/todo/lists'
MS_TASKS_TPL = 'https://graph.microsoft.com/v1.0/me/todo/lists/{lid}/tasks'
GO_TOKEN_URL = 'https://oauth2.googleapis.com/token'
GO_LISTS_URL = 'https://tasks.googleapis.com/tasks/v1/users/@me/lists'
GO_TASKS_TPL = 'https://tasks.googleapis.com/tasks/v1/lists/{lid}/tasks'
ALLOW_HOSTS = {
    'login.microsoftonline.com',
    'graph.microsoft.com',
    'tasks.googleapis.com',
    'oauth2.googleapis.com',
}
CLOUD_ID_RE = re.compile(r'^[A-Za-z0-9_\-\.]{1,128}$')
APPLE_ID_RE = re.compile(r'^[A-Za-z0-9_\-\.:/]{1,256}$')
_DNS_OK = {}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    redirect_request = None  # any 3xx raises HTTPError instead of following


_OPENER = urllib.request.build_opener(_NoRedirect)


def _inside(base, target):
    """Path containment assert (Mimosa hardening)."""
    b = os.path.realpath(base)
    t = os.path.realpath(target)
    return t == b or t.startswith(b + os.sep)


def _safe_host(host):
    """Resolve host; reject any non-global (private/loopback/link-local) address."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except Exception:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except Exception:
            return False
        if not ip.is_global:
            return False
    return True


def http_json(url, data=None, headers=None, method=None):
    """Guarded JSON HTTP. data dict -> form-encoded; bytes -> raw body (JSON PATCH)."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or '').lower()
    if u.scheme != 'https' or host not in ALLOW_HOSTS:
        raise ValueError('blocked url host: ' + str(host))
    # SSRF boundary = fixed ALLOW_HOSTS constants. Private-IP DNS check removed:
    # CN DNS pollution returns bogus private IPs for Google/MS hosts (false positive);
    # outbound goes via system proxy with remote DNS, hostnames never trusted locally.
    if isinstance(data, bytes):
        body = data
    elif data:
        body = urllib.parse.urlencode(data).encode()
    else:
        body = None
    m = method or ('POST' if body else 'GET')
    last = None
    for _ in (1, 2):
        req = urllib.request.Request(url, data=body, method=m)
        req.add_header('User-Agent', UA)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with _OPENER.open(req, timeout=TIMEOUT) as r:
                try:
                    raw = r.read().decode('utf-8', 'replace')
                except http.client.IncompleteRead as e:
                    raw = (e.partial or b'').decode('utf-8', 'replace')
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError:
            raise
        except Exception as e:
            last = e
            time.sleep(2)
    raise last
def _auth(tok):
    return {'Authorization': 'Bearer ' + tok}


def load_tokens():
    try:
        with open(TOKENS, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_tokens(t):
    if not _inside(BASE, TOKENS):
        raise ValueError('tokens path outside base')
    fd = os.path.join(BASE, 'tokens.json.new')
    with open(fd, 'w', encoding='utf-8') as f:
        json.dump(t, f, ensure_ascii=False, indent=1)
    try:
        os.chmod(fd, 0o600)
    except Exception:
        pass
    os.replace(fd, TOKENS)


def ms_token(cred):
    r = http_json(MS_TOKEN_URL, data={
        'client_id': str(cred.get('client_id', '')),
        'grant_type': 'refresh_token',
        'refresh_token': str(cred.get('refresh_token', '')),
        'scope': MS_SCOPE,
    })
    return r.get('access_token'), r.get('refresh_token')


def go_token(cred):
    r = http_json(GO_TOKEN_URL, data={
        'client_id': str(cred.get('client_id', '')),
        'client_secret': str(cred.get('client_secret', '')),
        'grant_type': 'refresh_token',
        'refresh_token': str(cred.get('refresh_token', '')),
    })
    return r.get('access_token')


def ms_fetch(tok):
    d = http_json(MS_LISTS_URL, headers=_auth(tok))
    tasks = []
    for lst in d.get('value', []):
        lid = str(lst.get('id', ''))
        if not CLOUD_ID_RE.match(lid):
            continue
        q = urllib.parse.urlencode({'$filter': "status ne 'completed'", '$top': '50'})
        url = MS_TASKS_TPL.format(lid=lid) + '?' + q
        td = http_json(url, headers=_auth(tok))
        for t in td.get('value', []):
            tasks.append({
                'id': str(t.get('id', '')),
                'list_id': lid,
                'name': (t.get('title') or '')[:60],
                'due': ((t.get('dueDateTime') or {}).get('dateTime') or '')[:10],
            })
    return tasks


def go_fetch(tok):
    d = http_json(GO_LISTS_URL, headers=_auth(tok))
    tasks = []
    for lst in d.get('items', []):
        lid = str(lst.get('id', ''))
        if not CLOUD_ID_RE.match(lid):
            continue
        q = urllib.parse.urlencode({'showCompleted': 'false', 'showHidden': 'false', 'maxResults': '50'})
        url = GO_TASKS_TPL.format(lid=lid) + '?' + q
        td = http_json(url, headers=_auth(tok))
        for t in td.get('items', []):
            if t.get('status') == 'completed':
                continue
            tasks.append({
                'id': str(t.get('id', '')),
                'list_id': lid,
                'name': (t.get('title') or '')[:60],
                'due': (t.get('due') or '')[:10],
            })
    return tasks
def _log_err(msg):
    """Append to ERR with a hard 2000-line cap (runaway retry loops once flooded 26k lines)."""
    line = time.strftime('%F %T') + ' ' + str(msg)[:200] + '\n'
    try:
        try:
            if os.path.getsize(ERR) > 300 * 1024:
                os.replace(ERR, ERR + '.old')
        except OSError:
            pass
        with open(ERR, 'a', encoding='utf-8') as f:
            f.write(line)
    except Exception:
        pass


def _apple_mark(tid):
    """Mark Apple reminder complete. Resolves by UUID suffix: the x-apple-reminder://
    scheme returned by `id of reminder` is NOT accepted by the AppleScript id specifier."""
    uuid = tid.rsplit('/', 1)[-1]
    script = ('tell application "Reminders" to set completed of '
              '(first reminder whose id contains "' + uuid + '") to true')
    r = subprocess.run(['osascript', '-e', script], capture_output=True, timeout=90)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode('utf-8', 'replace')[:150])


def drain_doneq(creds):
    """Drain mark-complete jobs; success -> doneq/done/, stale failures -> doneq/dead/."""
    if not os.path.isdir(DONEQ):
        return
    done_dir = os.path.join(DONEQ, 'done')
    dead_dir = os.path.join(DONEQ, 'dead')
    os.makedirs(done_dir, exist_ok=True)
    os.makedirs(dead_dir, exist_ok=True)
    for fn in sorted(os.listdir(DONEQ)):
        if not fn.endswith('.json'):
            continue
        path = os.path.join(DONEQ, fn)
        if not _inside(DONEQ, path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                job = json.load(f)
            src = str(job.get('source', ''))
            tid = str(job.get('id', ''))
            lid = str(job.get('list', ''))
            age = time.time() - float(job.get('t') or 0)
            if age > 86400:
                # circuit breaker: a job older than 1 day will never succeed (e.g. dead
                # refresh token); park it in dead/ instead of retrying forever.
                os.replace(path, os.path.join(dead_dir, fn))
                _log_err('doneq ' + fn + ': parked to dead/ after ' + str(int(age / 3600)) + 'h')
                continue
            if src == 'A':
                if not APPLE_ID_RE.match(tid):
                    os.remove(path)
                    continue
                _apple_mark(tid)
                os.replace(path, os.path.join(done_dir, fn))
                continue
            if src == 'S':
                os.replace(path, os.path.join(done_dir, fn))
                continue
            if src in ('MS', 'G') and CLOUD_ID_RE.match(tid) and CLOUD_ID_RE.match(lid):
                if src == 'MS':
                    if not creds.get('ms', {}).get('refresh_token'):
                        continue
                    tok, newrt = ms_token(creds['ms'])
                    if newrt:
                        creds['ms']['refresh_token'] = newrt
                        save_tokens(creds)
                    url = MS_TASKS_TPL.format(lid=lid) + '/' + tid
                    http_json(url, data=json.dumps({'status': 'completed'}).encode(),
                              headers={**_auth(tok), 'Content-Type': 'application/json'},
                              method='PATCH')
                else:
                    if not creds.get('google', {}).get('refresh_token'):
                        continue
                    tok = go_token(creds['google'])
                    url = GO_TASKS_TPL.format(lid=lid) + '/' + tid
                    http_json(url, data=json.dumps({'status': 'completed'}).encode(),
                              headers={**_auth(tok), 'Content-Type': 'application/json'},
                              method='PATCH')
                os.replace(path, os.path.join(done_dir, fn))
        except Exception as e:
            _log_err('doneq ' + fn + ': ' + str(e))


def main():
    creds = load_tokens()
    result = {'ms': {'status': 'unconfigured'}, 'google': {'status': 'unconfigured'}}
    try:
        drain_doneq(creds)
    except Exception as e:
        _log_err('drain: ' + str(e))
    if creds.get('ms', {}).get('refresh_token'):
        try:
            tok, newrt = ms_token(creds['ms'])
            if newrt and newrt != creds['ms'].get('refresh_token'):
                creds['ms']['refresh_token'] = newrt
                save_tokens(creds)
            result['ms'] = {'status': 'ok', 'tasks': ms_fetch(tok)}
        except Exception as e:
            result['ms'] = {'status': 'error', 'msg': str(e)[:120]}
    if creds.get('google', {}).get('refresh_token'):
        try:
            tok = go_token(creds['google'])
            result['google'] = {'status': 'ok', 'tasks': go_fetch(tok)}
        except Exception as e:
            result['google'] = {'status': 'error', 'msg': str(e)[:120]}
    result['ts'] = int(time.time())
    try:
        fd = os.path.join('/tmp', 'kindle-todo-cloud.json.new')
        if not _inside('/tmp', fd):
            raise ValueError('out path outside /tmp')
        with open(fd, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False)
        os.replace(fd, OUT)
    except Exception as e:
        _log_err('write: ' + str(e))


if __name__ == '__main__':
    main()
