#!/bin/sh
# cron watchdog: restart Today fetchloop if dead (panel heritage pattern)
pgrep -f fetchloop-today.sh >/dev/null || nohup sh /var/local/mesquite/com.kindle.today/fetchloop-today.sh >/tmp/fetchloop.log 2>&1 &
