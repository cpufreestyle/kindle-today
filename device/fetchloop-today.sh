#!/bin/bash
# Kindle Today fetchloop v2 (device): page pull + screensaver pull + habit-state
# upload + pending marks upload + daily localStorage backup, every 30s.
# Deploys to /var/local/mesquite/com.kindle.today/fetchloop-today.sh (nohup) + cron watchdog.
MAC=192.168.15.201:18867
APP=/var/local/mesquite/com.kindle.today
LSDB=/mnt/us/.active_content_sandbox/com.kindle/resource/LocalStorage/file__0.localstorage
HASH=/tmp/kindle-today-uphash
SQL=/tmp/kindle-today.sql
UPF=/tmp/kindle-today-up.json
SSHASH=/tmp/kindle-today-sshash
BAKDIR=/mnt/us/today-backup

printf "SELECT value FROM ItemTable WHERE key='today_pending';\n" > "$SQL"
printf "SELECT value FROM ItemTable WHERE key='today_habits';\n" > /tmp/kindle-today-hsql

while true; do
  # 1) page pull (atomic mv; offline page only when nothing good to show)
  if curl -s -m 10 "http://$MAC/todo.html" -o "$APP/index.new" && [ -s "$APP/index.new" ]; then
    mv "$APP/index.new" "$APP/index.html"
    rm -f "$APP/offline.flag"
  else
    if [ ! -s "$APP/index.html" ] || [ -f "$APP/offline.flag" ]; then
      cp "$APP/offline.html" "$APP/index.html" 2>/dev/null
      touch "$APP/offline.flag"
    fi
  fi

  # 2) screensaver pull (md5-guarded -> bg_ss01.png; PNG changes only when data changes)
  if curl -s -m 15 "http://$MAC/ss-today.png" -o /tmp/ss-new.png && [ -s /tmp/ss-new.png ]; then
    SSIG=$(md5sum /tmp/ss-new.png | cut -d' ' -f1)
    SPREV=$(cat "$SSHASH" 2>/dev/null)
    if [ "$SSIG" != "$SPREV" ]; then
      mntroot rw
      cp /tmp/ss-new.png /usr/share/blanket/screensaver/bg_ss01.png
      mntroot ro
      echo "$SSIG" > "$SSHASH"
    fi
  fi

  # 3) habit-state + pending upload (single db copy; both sig-deduped)
  if [ -f "$LSDB" ]; then
    cp "$LSDB" /tmp/ls-copy.db 2>/dev/null
    HUP=$(sqlite3 /tmp/ls-copy.db < /tmp/kindle-today-hsql 2>/dev/null)
    if [ -n "$HUP" ] && [ "$HUP" != "{}" ]; then
      HSIG=$(printf '%s' "$HUP" | md5sum | cut -d' ' -f1)
      HPREV=$(cat /tmp/kindle-today-hhash 2>/dev/null)
      if [ "$HSIG" != "$HPREV" ]; then
        printf '%s' "$HUP" > /tmp/kindle-today-hup.json
        if curl -s -m 10 -X POST "http://$MAC/habitstate" -H "Content-Type: application/json" --data-binary @/tmp/kindle-today-hup.json > /dev/null 2>&1; then
          echo "$HSIG" > /tmp/kindle-today-hhash
        fi
      fi
    fi
    UP=$(sqlite3 /tmp/ls-copy.db < "$SQL" 2>/dev/null)
    if [ -n "$UP" ] && [ "$UP" != "[]" ]; then
      SIG=$(printf '%s' "$UP" | md5sum | cut -d' ' -f1)
      PREV=$(cat "$HASH" 2>/dev/null)
      if [ "$SIG" != "$PREV" ]; then
        printf '%s' "$UP" > "$UPF"
        RESP=$(curl -s -m 10 -X POST "http://$MAC/done" -H "Content-Type: application/json" --data-binary @"$UPF" 2>/dev/null)
        if printf '%s' "$RESP" | grep -q '"ok":true'; then
          # 双向确认：Mac 收妥（queued>=0）才在本地销账，防止死循环重报
          echo "$SIG" > "$HASH"
          CLN=/tmp/kindle-today-cln.sql
          printf "DELETE FROM ItemTable WHERE key='today_pending';\n" > "$CLN"
          cp "$LSDB" /tmp/ls-w.db 2>/dev/null && sqlite3 /tmp/ls-w.db < "$CLN" 2>/dev/null && cp /tmp/ls-w.db "$LSDB" && rm -f /tmp/ls-w.db
        fi
      fi
    fi
    # 4) daily backup of the localStorage db (keep last 3)
    BDAY=$(date +%F)
    if [ "$BDAY" != "$(cat /tmp/kindle-today-bakday 2>/dev/null)" ]; then
      mkdir -p "$BAKDIR"
      cp "$LSDB" "$BAKDIR/ls-$BDAY.db"
      ls -t "$BAKDIR"/ls-*.db 2>/dev/null | tail -n +4 | xargs rm -f 2>/dev/null
      echo "$BDAY" > /tmp/kindle-today-bakday
    fi
    rm -f /tmp/ls-copy.db
  fi

  sleep 30
done
