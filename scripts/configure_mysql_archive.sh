#!/usr/bin/env bash
# Configure the optional PMN managed-MySQL archive without printing its password.
set -euo pipefail

read -r -s -p "Lightsail MySQL password: " MYSQL_PASSWORD
printf '\n'
if [[ -z "$MYSQL_PASSWORD" ]]; then
  echo "No password entered; no files changed." >&2
  exit 1
fi

sudo install -d -m 700 /etc/pmn
sudo bash -c 'umask 077; cat > /etc/pmn/mysql.env' <<EOF
PMN_MYSQL_ARCHIVE_ENABLED=1
PMN_MYSQL_HOST=ls-b4798a1a5470cd07d89ddabc5071498d144ecca7.c74meqm48oru.ap-south-1.rds.amazonaws.com
PMN_MYSQL_PORT=3306
PMN_MYSQL_USER=dbmasteruser
PMN_MYSQL_PASSWORD=$MYSQL_PASSWORD
PMN_MYSQL_DATABASE=oddsq
PMN_MYSQL_ARCHIVE_BATCH_SIZE=2000
EOF
unset MYSQL_PASSWORD
sudo chmod 600 /etc/pmn/mysql.env

sudo tee /etc/systemd/system/pmn-cycle.service.d/40-mysql-archive.conf >/dev/null <<'EOF'
[Service]
EnvironmentFile=-/etc/pmn/mysql.env
EOF
sudo systemctl daemon-reload
echo "MySQL archive is configured. The next PMN cycle will initialize the database and archive safely."
