# PMN Runbook

Run one backend cycle:

```powershell
python -m pmn.orchestrator.cli run-once
```

Run continuously:

```powershell
python -m pmn.orchestrator.cli run-forever
```

Check health:

```powershell
python scripts/pmn_doctor.py --json
```

Create backup:

```powershell
python scripts/pmn_backup.py
```

Restore backup:

```powershell
python scripts/pmn_restore.py C:\path\to\backup --yes
```
