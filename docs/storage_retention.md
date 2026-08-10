# PMN Storage Retention

## What grows

- SQLite snapshots in `pmn.db`
- raw archives under `out/raw/`
- generated social cards/images
- job logs
- hourly and daily rollups

## VPS-Safe Defaults

- `store_raw_json`: **False** — thin snapshots without giant JSON blobs
- `archive_raw`: **False** — do not archive huge raw collector payloads
- High-frequency snapshots: **7 days**
- Hourly rollups: **45 days**
- Daily rollups: **400 days**
- Raw archive: **7 days** (if enabled) or max **250MB**
- Job logs: **30 days**

## Rollup Tables

Two rollup tables compress history for long-window queries:

- `hourly_rollup` — one row per market per hour with avg probability, max volume/liquidity, sample count
- `daily_rollup` — one row per market per day with the same aggregates

Rollups are kept longer than raw snapshots so 7d/15d/21d/30d windows can still be answered from local data even after aggressive snapshot cleanup.

## Useful commands

```powershell
python -m pmn.orchestrator.cli retention-dry-run
python -m pmn.orchestrator.cli retention-run
```

## Storage Doctor

Estimate disk growth:

```python
from pmn.orchestrator.retention import storage_doctor
print(storage_doctor())
```

Typical thin-snapshot estimate:
- ~200 bytes per snapshot (no raw_json)
- ~36k snapshots/day for 1500 markets
- ~7MB/day, ~50MB/week

Enable `store_raw_json` only for debug/local runs.
