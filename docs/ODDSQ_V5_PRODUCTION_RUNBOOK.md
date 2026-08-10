# OddsQ V5 Production Runbook

Run from `/home/ubuntu/pmn` as `ubuntu`. Use `sudo` only for systemd state changes. Never print protected environment values.

## Current architecture

```text
pmn-cycle.timer
  -> pmn-cycle.service
  -> scripts/production_cycle.py
  -> Polymarket collection and official movement evidence
  -> exact event packets
  -> GPT-5.6 Luna writer and independent judge through Hermes
  -> candidate release
  -> strict public QA
  -> atomic out/current promotion
  -> exact-edition Telegram queue

oddsq-telegram-dispatch.timer
  -> one due Telegram post every five minutes
```

Heisenberg is retired from production. Kalshi is shadow-only. X and LinkedIn are disabled.

## Inspect health

```bash
systemctl status pmn-cycle.service pmn-cycle.timer --no-pager
systemctl status oddsq-telegram-dispatch.service oddsq-telegram-dispatch.timer --no-pager
systemctl list-timers pmn-cycle.timer oddsq-telegram-dispatch.timer --all --no-pager
journalctl -u pmn-cycle.service -n 200 --no-pager
journalctl -u oddsq-telegram-dispatch.service -n 100 --no-pager
cat out/operator/production_cycle_latest.json
cat out/operator/public_qa_latest.json
cat out/operator/operations_status.json
readlink -f out/current
df -h /home/ubuntu/pmn
```

## Pause safely

Prevent future runs without killing a healthy active cycle:

```bash
sudo systemctl disable --now pmn-cycle.timer
sudo systemctl disable --now oddsq-telegram-dispatch.timer
```

Inspect an active cycle before intervention:

```bash
systemctl show pmn-cycle.service -p ActiveState -p MainPID -p Result
pstree -ap "$(systemctl show -p MainPID --value pmn-cycle.service)"
journalctl -u pmn-cycle.service -f
```

## Restart safely

```bash
sudo systemctl enable --now pmn-cycle.timer
sudo systemctl enable --now oddsq-telegram-dispatch.timer
systemctl list-timers pmn-cycle.timer oddsq-telegram-dispatch.timer --all --no-pager
```

Both timers are enabled systemd units and therefore return after reboot. The production timer is seeded one hour after timer activation and then runs one hour from each production-service activation; Telegram runs five minutes after activation or the previous dispatch becomes inactive. This avoids queued calendar bursts while preserving hourly production starts. The production service also uses the canonical lock.

## Controlled cycle

Pause only the production timer, verify no active cycle, then use the exact production path:

```bash
sudo systemctl disable --now pmn-cycle.timer
systemctl is-active pmn-cycle.service
sudo systemctl start pmn-cycle.service
journalctl -fu pmn-cycle.service
```

Re-enable the timer only after QA and public release verification.

## Roll back an edition

```bash
sudo systemctl disable --now pmn-cycle.timer
python3 scripts/manage_releases.py status
python3 scripts/manage_releases.py rollback <edition_id>
readlink -f out/current
curl -fsSI https://oddsq.com/
sudo systemctl enable --now pmn-cycle.timer
```

Never edit generated JSON manually. `out/current` must point atomically to one immutable directory under `out/releases`.

## Failure behavior

- Incomplete collection, invalid CLOB evidence, provider failure, editorial rejection, broken links, duplicates, or public QA failure prevents promotion.
- A failed cycle retains the last known-good public edition and records the failure in operator JSON and systemd logs.
- GPT-5.6 unavailability must not publish a fallback-only edition.
- The next hourly run retries from fresh Polymarket data.

## Telegram

Dry-run inspection:

```bash
set -a; . /etc/pmn/telegram.env; set +a
python3 -m pmn.social.cli send-due-telegram --db /home/ubuntu/pmn/pmn-live.db --gap 300 --dry-run
```

Normal dispatch is timer-owned. Do not run repeated manual sends. Every post must be exact-edition, exactly two lines, and end with `on Polymarket`.

## Backups

- Base V5 backup: `/home/ubuntu/pmn/backups/v5_pre_20260714T204500Z`
- Final QA backup: `/home/ubuntu/pmn/backups/pre_final_qa_20260718T0955Z`
- Inventory-contract backup: `/home/ubuntu/pmn/backups/pre_final_inventory_contract_20260718T1055Z`
- Timeframe cache backup: `/home/ubuntu/pmn/backups/pre_timeframe_cache_bust_20260718T1145Z`
- Production timer cadence backup: `/home/ubuntu/pmn/backups/pre_timer_cadence_fix_20260718T1238Z`
- Social majority validation backup: `/home/ubuntu/pmn/backups/pre_social_majority_fix_20260718T1305Z`
- Telegram timer cadence backup: `/home/ubuntu/pmn/backups/pre_telegram_timer_cadence_20260718T1325Z`

Preserve the active release, its immediate predecessor, database, protected environment files, and rollback evidence during cleanup.
