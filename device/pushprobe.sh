#!/bin/bash
# Push probe script.js to both dirs and restart app (autonomous diagnosis)
set -e
FS=http://192.168.15.201:18868
DOC=/mnt/us/documents/today
APP=/var/local/mesquite/com.kindle.today
curl -s -m 20 $FS/script.js -o $DOC/script.js
cp $DOC/script.js $APP/script.js
chmod +x $APP/script.js
lipc-set-prop com.lab126.appmgrd stop app://com.kindle.today
sleep 2
lipc-set-prop com.lab126.appmgrd start app://com.kindle.today
echo PROBE-PUSHED
