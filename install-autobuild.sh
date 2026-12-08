#!/bin/bash
# One-time: bash /opt/videobot/install-autobuild.sh
set -e
cat > /etc/systemd/system/videobot-auto.service <<'U'
[Unit]
Description=Videobot: pull GitHub and run requested builds
[Service]
Type=oneshot
ExecStart=/bin/bash /opt/videobot/autobuild.sh
U
cat > /etc/systemd/system/videobot-auto.timer <<'U'
[Unit]
Description=Videobot auto-build every minute
[Timer]
OnBootSec=1min
OnUnitActiveSec=1min
[Install]
WantedBy=timers.target
U
systemctl daemon-reload
systemctl enable --now videobot-auto.timer
echo "AUTOBUILD ON"
