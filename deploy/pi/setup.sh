#!/usr/bin/env bash
# One-shot Pi setup for the Dota WPA 24/7 collector. Safe to run again.
#
#   cd /opt/dotawpa && sudo bash deploy/pi/setup.sh
#
# Does: system updates + automatic security updates, a firewall (SSH + Syncthing only),
# a "dotawpa" service user, the data folder (on the SSD or USB drive, or a plain folder), swap on
# 1 GB boards, the Python venv, a .env template,
# and installs (but does not start) the systemd services. See deploy/pi/README.md.
set -euo pipefail

REPO=/opt/dotawpa                  # where the repo was cloned
DATA=${DATA:-/srv/dotawpa/data}    # on the SSD / USB drive mounted at /srv/dotawpa, or a plain folder (Pi 3 with no USB drive)
SVC_USER=dotawpa

if [[ $EUID -ne 0 ]]; then echo "Run with sudo: sudo bash deploy/pi/setup.sh"; exit 1; fi
if [[ ! -f "$REPO/pipeline/pull_until.py" ]]; then echo "Clone the repo to $REPO first (README step 7)."; exit 1; fi
ADMIN=${SUDO_USER:-$(logname 2>/dev/null || echo root)}

# A 1 GB board (Pi 3) gets a 1 GB swap file, so a big apt upgrade or Syncthing's first scan of
# tens of thousands of files can't run it out of memory. Bigger boards are left alone.
mem_mb=$(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
swap_mb=$(awk '/SwapTotal/ {print int($2 / 1024)}' /proc/meminfo)
if (( mem_mb < 1800 && swap_mb < 900 )); then
    echo "  ${mem_mb} MB of memory: adding a 1 GB swap file (/swapfile)"
    if [[ ! -f /swapfile ]]; then
        fallocate -l 1G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=1024
        chmod 600 /swapfile
        mkswap /swapfile
    fi
    swapon /swapfile 2>/dev/null || true
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== 1/7 System updates"
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get upgrade -y
DEBIAN_FRONTEND=noninteractive apt-get install -y git python3-venv python3-pip ufw unattended-upgrades \
    syncthing curl

echo "== 2/7 Automatic security updates"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
systemctl enable --now unattended-upgrades

echo "== 3/7 Firewall: SSH + Syncthing (LAN sync) only"
ufw allow OpenSSH
ufw allow 22000/tcp
ufw allow 22000/udp
ufw allow 21027/udp
ufw --force enable

echo "== 4/7 Service user and data folder ($DATA)"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/dotawpa \
    --shell /usr/sbin/nologin "$SVC_USER"
# README step 6 adds an fstab line for the SSD / USB drive. If that line is there but the drive
# isn't mounted, stop: the data would silently land on the SD card. No line = a plain folder (Pi 3).
if grep -q '^LABEL=dotawpa ' /etc/fstab && ! mountpoint -q "$(dirname "$DATA")"; then
    echo "The data drive isn't mounted at $(dirname "$DATA"). Run 'sudo mount -a', check README step 6, then run setup again."
    exit 1
fi
mountpoint -q "$(dirname "$DATA")" || echo "  No data drive: the data goes in a folder on the boot drive."
mkdir -p "$DATA/logs"
chown -R "$SVC_USER:$SVC_USER" "$(dirname "$DATA")"
if [[ -e "$REPO/data" && ! -L "$REPO/data" ]]; then
    echo "  $REPO/data is a real folder; moving its contents to $DATA"
    cp -an "$REPO/data/." "$DATA/" && rm -rf "$REPO/data"
fi
ln -sfn "$DATA" "$REPO/data"

echo "== 5/7 Python venv (requests + python-dotenv only: the PC does the model)"
if [[ ! -x "$REPO/.venv/bin/python" ]]; then python3 -m venv "$REPO/.venv"; fi
"$REPO/.venv/bin/pip" install --upgrade pip wheel
"$REPO/.venv/bin/pip" install -r "$REPO/requirements-pi.txt"
chown -R "$ADMIN:$ADMIN" "$REPO/.venv"

echo "== 6/7 .env (secrets: only the service user can read it)"
if [[ ! -f "$REPO/.env" ]]; then
    cat > "$REPO/.env" <<'EOF'
# STRATZ token from https://stratz.com/api (log in with Steam). Free, one token, no sharing.
STRATZ_TOKEN=
# Optional: phone alert when the collector is stuck. Pick a long random name, install the
# ntfy app and subscribe to it. Leave empty for no alerts.
NTFY_TOPIC=
# Never put OPENDOTA_API_KEY here: the Pi runs on OpenDota's free tier only.
EOF
fi
chown "$SVC_USER:$SVC_USER" "$REPO/.env"
chmod 600 "$REPO/.env"

echo "== 7/7 systemd services (installed, collector NOT started yet)"
for unit in dotawpa-collector.service dotawpa-health.service dotawpa-health.timer \
            dotawpa-sync.service dotawpa-sync.timer; do
    install -m 644 "$REPO/deploy/pi/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload
# The collector is enabled in README step 11, after the PC hands over (step 10): enabled now, a
# reboot before then would start it with no token and no copy of the PC's match list.
systemctl enable dotawpa-health.timer dotawpa-sync.timer
systemctl enable --now "syncthing@$SVC_USER.service"

echo
echo "Done. Next (README step 9 onwards):"
echo "  1. sudo nano $REPO/.env          # paste STRATZ_TOKEN"
echo "  2. stop the PC pull and copy its three files into $DATA (README step 10)"
echo "  3. sudo systemctl enable --now dotawpa-collector"
echo "  4. journalctl -u dotawpa-collector -f   # watch matches arrive"
