#!/bin/bash
# One-time setup (safe to re-run): bash /opt/videobot/install.sh
set -e
cd "$(dirname "$0")"
git pull -q || true
apt-get install -y -q fonts-montserrat python3-venv > /tmp/videobot-apt.log 2>&1
[ -d venv ] || python3 -m venv venv
venv/bin/pip -q install --upgrade requests pyyaml pillow
mkdir -p assets/music work out
[ -f assets/logo.png ] || curl -sSfo assets/logo.png https://cdn.sitephotos.sierrastatic.com/7926_logo_snowshoe-premier-realty-white-header-balanced-20261106041112.png
if [ ! -f .env ]; then
  printf 'ELEVENLABS_API_KEY=PASTE_HERE\nIMAGEKIT_PRIVATE_KEY=PASTE_HERE\n' > .env
fi
chmod 600 .env
echo "VIDEOBOT INSTALLED"
