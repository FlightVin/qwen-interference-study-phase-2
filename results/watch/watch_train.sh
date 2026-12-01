#!/usr/bin/env bash
# Deterministic watcher for the GRPO runs (read-only). Exits with ONE event line block when:
#   - overall progress crosses the next 5% (rounds done over all planned runs / total rounds),
#   - a run's job ends (COMPLETED, FAILED, CANCELLED, TIMEOUT, OUT_OF_MEMORY, NODE_FAIL, PREEMPTED)
#     or is requeued (restart count rises),
#   - a run's log shows a Python traceback.
# It never decides what to do next. State (watermark) lives in $STATE.
# Usage: watch_train.sh <state file> <run>... (run = setup-sSEED, e.g. related-s0)
STATE=$1; shift
RUNS=("$@")
ROUNDS=${ROUNDS:-128}   # owner 2026-11-16: 128-round protocol
TOTAL=$(( ${#RUNS[@]} * ROUNDS ))
touch "$STATE"
last_pct=$(grep -oP '^pct \K\d+' "$STATE" || echo 0)
while true; do
    out=$(timeout 300 ssh -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o BatchMode=yes babel '
        for r in '"${RUNS[*]}"'; do
            f=~/arnav/drl-results/train-$r/rounds.jsonl
            n=$( [ -f $f ] && grep -c . $f || echo 0 )
            last=$( [ -f $f ] && tail -1 $f | python3 -c "import sys,json; d=json.loads(sys.stdin.read() or \"{}\"); print(d.get(\"hard_success\",\"-\"), d.get(\"comp_success\",\"-\"), d.get(\"time\",{}).get(\"round\",\"-\"))" 2>/dev/null )
            echo "RUN $r $n $last"
        done
        sacct -u vineethb -S now-2days -n -X -P -o JobID,JobName,State,Restart 2>/dev/null | grep "|arnav-drl-" | grep -v "|arnav-drl-smoke"
        for f in $(ls -t ~/arnav/drl-logs/arnav-drl-*-s[0-9]-*.out 2>/dev/null | head -20); do
            grep -q "^Traceback" $f && echo "TRACEBACK $f"
        done; true' 2>/dev/null) || { sleep 60; continue; }
    done_rounds=$(echo "$out" | awk '/^RUN /{s += ($3 > '"$ROUNDS"' ? '"$ROUNDS"' : $3)} END {print s+0}')
    pct=$(( done_rounds * 100 / TOTAL / 5 * 5 ))
    events=""
    while IFS='|' read -r id name st rs; do
        [ -z "$id" ] && continue
        key="job $id $name"
        prev=$(grep -F "$key " "$STATE" | tail -1 | cut -d' ' -f4-)
        now="$st $rs"
        if [ "$prev" != "$now" ]; then
            echo "$key $now" >> "$STATE"
            case "$st" in
                RUNNING|PENDING) [ -n "$prev" ] && [ "${prev#* }" != "$rs" ] && events+="REQUEUED $id $name restart $rs"$'\n' ;;
                *) events+="JOB $id $name $st"$'\n' ;;
            esac
        fi
    done < <(echo "$out" | grep "|arnav-drl-")
    for t in $(echo "$out" | awk '/^TRACEBACK /{print $2}'); do
        grep -qF "tb $t" "$STATE" || { echo "tb $t" >> "$STATE"; events+="TRACEBACK in $t"$'\n'; }
    done
    if [ "$pct" -gt "$last_pct" ] || [ -n "$events" ]; then
        [ "$pct" -gt "$last_pct" ] && { sed -i '/^pct /d' "$STATE"; echo "pct $pct" >> "$STATE"; }
        echo "== $(date +%H:%M) progress ${pct}% ($done_rounds/$TOTAL run-rounds)"
        echo "$out" | grep '^RUN '
        [ -n "$events" ] && printf '%s' "$events"
        exit 0
    fi
    sleep 60
done
