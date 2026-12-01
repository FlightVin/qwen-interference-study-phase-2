#!/usr/bin/env bash
# Exit with a report when any listed job that was not yet RUNNING starts (or ends). Read-only.
# Usage: watch_start.sh <state file> <jobid>...
ST=$1; shift
touch "$ST"
while true; do
    out=$(ssh -o ConnectTimeout=20 -o BatchMode=yes babel "sacct -j $(IFS=,; echo "$*") -n -X -P -o JobID,JobName,State,Start,NodeList 2>/dev/null") || { sleep 60; continue; }
    ev=""
    while IFS='|' read -r id name st start node; do
        [ -z "$id" ] && continue
        [ "$st" = PENDING ] && continue
        grep -qF "$id $start $st" "$ST" && continue   # a requeued job has a new start time
        echo "$id $start $st" >> "$ST"
        ev+="$name ($id) $st since ${start#*T} on $node"$'\n'
    done <<< "$out"
    if [ -n "$ev" ]; then
        echo "== $(date +%H:%M)"; printf '%s' "$ev"
        echo "$out" | awk -F'|' '$3=="PENDING"{print "still pending: " $2 " (" $1 ")"}'
        exit 0
    fi
    sleep 60
done
