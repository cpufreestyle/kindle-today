#!/bin/bash
# Apple Reminders collector -> /tmp/kindle-reminders.tsv (atomic replace; keep old on failure)
# Row: id \t list \t name \t dueISO | LaunchAgent com.kindle.reminders (120s)
OUT=/tmp/kindle-reminders.tsv
TMP=$OUT.new
ERR=/tmp/kindle-reminders.err

osascript <<'ASEOF' > "$TMP" 2>/dev/null
set output to ""
tell application "Reminders"
  repeat with l in lists
    set lname to name of l
    set theRems to (reminders of l whose completed is false)
    repeat with r in theRems
      set rid to id of r
      set rname to name of r
      set dd to due date of r
      set dline to ""
      try
        if dd is not missing value then set dline to (dd as «class isot» as string)
      end try
      set output to output & rid & tab & lname & tab & rname & tab & dline & linefeed
    end repeat
  end repeat
end tell
return output
ASEOF

rc=$?
if [ $rc -eq 0 ]; then
  mv "$TMP" "$OUT"
  rm -f "$ERR"
else
  echo "$(date '+%F %T') osascript failed rc=$rc" >> "$ERR"
  rm -f "$TMP"
fi
