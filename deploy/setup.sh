#!/bin/sh
# Prepares the server the first time (ADR-0016). Run it once, as root, after
# cloning the repository into /opt/eyeson/repo (see docs/deployment.md). It
# can be run again: it does not overwrite configuration already written.
set -eu

BASE=/opt/eyeson
cd "$BASE"

# Timer schedules and logs in Italian time.
timedatectl set-timezone Europe/Rome

# Docker and its "compose" from the Ubuntu packages, plus automatic security
# updates for the system.
apt-get update -q
apt-get install -y -q docker.io docker-compose-v2 unattended-upgrades
systemctl enable --now docker

# Automatic reboot at 3:30, only when a security update needs it
# (ADR-0016). update.sh then keeps it in line with the repository.
install -m 644 repo/deploy/apt/52eyeson-reboot /etc/apt/apt.conf.d/52eyeson-reboot

# compose.yaml and Caddyfile stay the repository's own: a symlink, so
# update.sh keeps them in line with git pull.
ln -sf repo/deploy/compose.yaml compose.yaml
ln -sf repo/deploy/Caddyfile Caddyfile

# The configuration: created from the template only if missing, with a fresh
# encryption key already written in. Only root can read it.
if [ ! -f .env ]; then
	key=$(python3 -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
	sed "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$key|" repo/deploy/env.production.example > .env
	chmod 600 .env
	echo "Created $BASE/.env: fill it in (DATABASE_URL, domains, keys) before starting."
fi

# The timers: update every 5 minutes, notifications every morning.
cp repo/deploy/systemd/eyeson-*.service repo/deploy/systemd/eyeson-*.timer /etc/systemd/system/
chmod +x repo/deploy/update.sh
systemctl daemon-reload
# --now: the timers start right away, not only from the next reboot. Without
# it, a freshly installed server stayed on its first version while the
# database was being migrated by newer ones.
systemctl enable --now eyeson-update.timer eyeson-notifications.timer

echo "Done. Next steps in docs/deployment.md: ghcr.io access, .env, first start."
