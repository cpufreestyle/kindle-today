#!/usr/bin/python3
# One-time OAuth bootstrap: MS To Do (device code) + Google Tasks (loopback).
# Reuses sync_cloud's guarded http_json (allowlist + DNS guard).
# Run interactively: /usr/bin/python3 /Users/a1-6/kindle-today/auth_setup.py
import json
import os
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import sync_cloud as sc

BASE = os.path.dirname(os.path.abspath(__file__))
CB_PORT = 18999
MS_DEVICE_URL = 'https://login.microsoftonline.com/common/oauth2/v2.0/devicecode'
MS_SCOPE = sc.MS_SCOPE
GO_AUTH_TPL = ('https://accounts.google.com/o/oauth2/v2/auth'
               '?client_id={cid}&redirect_uri=http://localhost:{port}&response_type=code'
               '&scope=https://www.googleapis.com/auth/tasks&access_type=offline&prompt=consent')
def _merge_token(kind, payload):
    tokens = sc.load_tokens()
    tokens.setdefault(kind, {})
    for k in ('client_id', 'client_secret', 'refresh_token'):
        if payload.get(k):
            tokens[kind][k] = payload[k]
    sc.save_tokens(tokens)
    print('tokens.json 已更新（' + kind + '）')


def do_ms():
    cid = input('Azure client_id: ').strip()
    if not cid:
        print('取消')
        return
    r = sc.http_json(MS_DEVICE_URL, data={'client_id': cid, 'scope': MS_SCOPE})
    print('浏览器打开: ' + r.get('verification_uri', ''))
    print('输入代码: ' + r.get('user_code', ''))
    dc = r.get('device_code', '')
    interval = int(r.get('interval', 5))
    deadline = time.time() + 900
    while time.time() < deadline:
        time.sleep(interval)
        try:
            t = sc.http_json(sc.MS_TOKEN_URL, data={
                'client_id': cid,
                'grant_type': 'urn:ietf:params:oauth:grant-type:device_code',
                'device_code': dc,
            })
        except Exception as e:
            body = getattr(e, 'read', lambda: b'')() or b''
            t = {}
            try:
                t = json.loads(body.decode('utf-8', 'replace'))
            except Exception:
                t = {}
        err = t.get('error')
        if t.get('access_token'):
            _merge_token('ms', {'client_id': cid,
                                'refresh_token': t.get('refresh_token', '')})
            print('MS 授权成功')
            return
        if err == 'authorization_pending':
            continue
        print('失败: ' + str(err))
        return


def do_google():
    cid = input('GCP client_id: ').strip()
    secret = input('GCP client_secret: ').strip()
    if not cid or not secret:
        print('取消')
        return
    class CB(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            CB.code = (q.get('code') or [''])[0]
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', '20')
            self.end_headers()
            self.wfile.write(b'kindle-today ok')
    CB.code = ''
    srv = HTTPServer(('127.0.0.1', CB_PORT), CB)
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = GO_AUTH_TPL.format(cid=cid, port=CB_PORT)
    print('浏览器打开并登录: ' + url)
    print('等待回调...', flush=True)
    deadline = time.time() + 900
    while time.time() < deadline and not CB.code:
        time.sleep(1)
    srv.shutdown()
    if not CB.code:
        print('超时未收到回调')
        return
    t = sc.http_json(sc.GO_TOKEN_URL, data={
        'client_id': cid,
        'client_secret': secret,
        'code': CB.code,
        'redirect_uri': 'http://localhost:' + str(CB_PORT),
        'grant_type': 'authorization_code',
    })
    if t.get('refresh_token'):
        _merge_token('google', {'client_id': cid, 'client_secret': secret,
                                'refresh_token': t.get('refresh_token', '')})
        print('Google 授权成功')
    else:
        print('未拿到 refresh_token（曾授权过需先在 myaccount.google.com/permissions 移除应用再重来）')


def main():
    print('1) Microsoft To Do  2) Google Tasks')
    c = input('选择: ').strip()
    if c == '1':
        do_ms()
    elif c == '2':
        do_google()
    else:
        print('取消')


if __name__ == '__main__':
    main()
