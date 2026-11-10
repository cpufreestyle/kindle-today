#!/bin/bash
# Kindle Today device-side deployment (idempotent). Run on device: sh /tmp/deploy.sh
# Files pulled from Mac fileserver :18868; appreg rows cloned from pomodoro template.
set -e
FS=http://192.168.15.201:18868
DOC=/mnt/us/documents/today
APP=/var/local/mesquite/com.kindle.today

mkdir -p $DOC
for f in script.js fetchloop-today.sh offline.html index.html watchdog.sh; do
  curl -s -m 30 $FS/$f -o $DOC/$f
done

cp -r /mnt/us/documents/illusionChess/js $DOC/js
sed -e 's/com.kindle.pomodoro/com.kindle.today/g' \
    -e 's/Pomodoro/Today/g;s/E-ink Pomodoro Timer/Kindle Today/' \
    /var/local/mesquite/com.kindle.pomodoro/config.xml > $DOC/config.xml
grep -q 'com.kindle.today' $DOC/config.xml
echo "config.xml OK"

rm -rf $APP
cp -r $DOC $APP
chmod +x $APP/fetchloop-today.sh $APP/watchdog.sh

sqlite3 /var/local/appreg.db "INSERT OR IGNORE INTO handlerIds VALUES('com.kindle.today');"
sqlite3 /var/local/appreg.db "INSERT OR REPLACE INTO properties VALUES('com.kindle.today','lipcId','com.kindle.today');"
sqlite3 /var/local/appreg.db "INSERT OR REPLACE INTO properties VALUES('com.kindle.today','command','/usr/bin/mesquite -l com.kindle.today -c file:///var/local/mesquite/com.kindle.today/');"
sqlite3 /var/local/appreg.db "INSERT OR REPLACE INTO properties VALUES('com.kindle.today','supportedOrientation','U');"
sqlite3 /var/local/appreg.db "SELECT handlerId FROM handlerIds WHERE handlerId='com.kindle.today';"
sqlite3 /var/local/appreg.db "SELECT name,value FROM properties WHERE handlerId='com.kindle.today';"

sh $APP/watchdog.sh
sleep 1
pgrep -f fetchloop.sh && echo "fetchloop UP"

mntroot rw
grep -q 'com.kindle.today' /etc/crontab/root || echo '* * * * * /var/local/mesquite/com.kindle.today/watchdog.sh' >> /etc/crontab/root
mntroot ro
initctl restart cron

lipc-set-prop com.lab126.appmgrd start app://com.kindle.today
echo DEPLOY-DONE
