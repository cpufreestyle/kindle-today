#!/bin/bash
# Push fetchloop v2 (screensaver pull + habit upload + backup) and restart it
set -e
FS=http://192.168.15.201:18868
DOC=/mnt/us/documents/today
APP=/var/local/mesquite/com.kindle.today
curl -s -m 20 $FS/fetchloop-today.sh -o $DOC/fetchloop-today.sh
cp $DOC/fetchloop-today.sh $APP/fetchloop-today.sh
chmod +x $APP/fetchloop-today.sh
pkill -f fetchloop-today.sh
sleep 1
sh $APP/watchdog.sh
sleep 2
pgrep -f fetchloop-today.sh && echo FETCHLOOP-UP
echo PUSH-DONE
