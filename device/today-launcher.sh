#!/bin/sh
# Name: 今日毕
# Kindle Today launcher scriptlet: opens the app (install handled by deploy.sh)
nohup lipc-set-prop com.lab126.appmgrd start app://com.kindle.today >/dev/null 2>&1 &
