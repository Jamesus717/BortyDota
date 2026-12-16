# Always-on collector on a Raspberry Pi (generic)

A small Linux box (Raspberry Pi 3 or newer) can run the match collector 24/7 on the free OpenDota and STRATZ tiers.
The real host names, addresses and step-by-step notes for the author's own Pi are kept in the private companion repo.

1. Install a 64-bit Linux, a data disk mounted at `/srv/dotawpa`, and clone this repo to `/opt/dotawpa`.
2. Run `sudo bash deploy/pi/setup.sh`. It creates a service user, the venv, an `.env` template (`/opt/dotawpa/.env`), swap on 1 GB boards, a firewall, and installs (does not start) the systemd units in this folder.
3. Put your own keys in `/opt/dotawpa/.env` (`STRATZ_TOKEN=`, optional `NTFY_TOPIC=`). Never commit that file.
4. Start: `sudo systemctl enable --now dotawpa-collector.service dotawpa-health.timer dotawpa-sync.timer`.
5. Check: `cat /srv/dotawpa/data/logs/pull_status.json` and `journalctl -u dotawpa-collector -n 50`.

Copy derived data off the Pi with `rsync`/`git` as you prefer; `pipeline/export_new_hero.py --pull-from $PI_USER@$PI_HOST:/srv/dotawpa/data` shows the pattern (set `PI_USER` and `PI_HOST` in your shell).
