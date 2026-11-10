#!/bin/bash
# Fix watchdog filename mismatch (fetchloop.sh -> fetchloop-today.sh) + verify page pull.
set -e
FS=http://192.168.15.201:18868
DOC=/mnt/us/documents/today
APP=/var/local/mesquite/com.kindle.today

curl -s -m 20 $FS/watchdog.sh -o $DOC/watchdog.sh
cp $DOC/watchdog.sh $APP/watchdog.sh
chmod +x $APP/watchdog.sh

sh $APP/watchdog.sh
sleep 2
pgrep -f fetchloop-today.sh && echo FETCHLOOP-UP
sleep 30
ls -la $APP/index.html
head -c 200 $APP/index.html
