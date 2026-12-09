#!/bin/bash
# Runs every minute from a systemd timer (see install-autobuild.sh).
# Pulls GitHub. When request.yaml has a new id, runs: videobot.py <args>
# and posts a status report to ImageKit: /Videos/drafts/status/status.txt
cd /opt/videobot || exit 1
exec 9>/tmp/vb-autobuild.lock
flock -n 9 || exit 0

BEFORE=$(git rev-parse HEAD)
if ! git pull -q --ff-only >/tmp/vb-pull.log 2>&1; then
  # Stray untracked files (never ignored ones like .env, venv, work, out) can block a pull
  git clean -fdq -e .env -e venv -e work -e out -e assets -e .last-request
  git pull -q --ff-only >>/tmp/vb-pull.log 2>&1
fi
# If this pull changed this script, restart once so the new version runs
if [ -z "$VB_REEXEC" ] && ! git diff --quiet "$BEFORE" HEAD -- autobuild.sh 2>/dev/null; then
  VB_REEXEC=1 exec /bin/bash /opt/videobot/autobuild.sh
fi

read -r ID ARGS < <(venv/bin/python - <<'EOF'
import yaml, json
r = yaml.safe_load(open('request.yaml')) or {}
print(r.get('id', 0), json.dumps([str(a) for a in r.get('args') or []]))
EOF
)
LAST=$(cat .last-request 2>/dev/null)
if [ -z "$LAST" ]; then echo "$ID" > .last-request; exit 0; fi
[ "$ID" = "$LAST" ] && exit 0
echo "$ID" > .last-request

status() {  # status <state> [exit code]
  {
    echo "request: $ID"
    echo "state: $1"
    [ -n "$2" ] && echo "exit: $2"
    echo "args: $ARGS"
    echo "commit: $(git log --oneline -1)"
    echo "time: $(date -Is)"
    echo "----- log -----"
    grep -vE '^\+ ' /tmp/vb-build.log 2>/dev/null | tail -n 60
  } > /tmp/status.txt
  venv/bin/python - <<'EOF'
import pathlib, videobot as vb
vb.load_env()
print(vb.ik_upload(pathlib.Path('/tmp/status.txt'), '/Videos/drafts/status'))
EOF
  # Per-request copy with a fresh name, so the CDN can never serve a stale report
  cp /tmp/status.txt "/tmp/status-$ID.txt"
  venv/bin/python - "/tmp/status-$ID.txt" <<'EOF'
import pathlib, sys, videobot as vb
vb.load_env()
print(vb.ik_upload(pathlib.Path(sys.argv[1]), '/Videos/drafts/status'))
EOF
}

: > /tmp/vb-build.log
status RUNNING
venv/bin/python - "$ARGS" > /tmp/vb-build.log 2>&1 <<'EOF'
import json, os, sys
args = json.loads(sys.argv[1])
if not args or args[0] not in ('build', 'patch', 'check', 'upload', 'thumb', 'unlabel', 'avatars', 'banners', 'refresh', 'setthumb', 'retake', 'list', 'getmusic', 'contact', 'ytdelete'):
    sys.exit(f'refused: {args}')
os.execv('venv/bin/python', ['venv/bin/python', 'videobot.py', *args])
EOF
status DONE $?
