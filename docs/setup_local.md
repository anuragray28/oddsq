# PMN Local Setup

Use Python 3.11 or newer.

```powershell
python -m unittest discover
python scripts/pmn_doctor.py
python -m pmn.orchestrator.cli run-once
python -m http.server 8787
```

Open `http://127.0.0.1:8787/` for the public site and `http://127.0.0.1:8787/dashboard/` for the local dashboard.

Important files:

- `pmn.db`: local SQLite database
- `data.json`: public homepage payload
- `stories/`: PMN-owned story pages
- `out/api/v1/`: static API mirror
- `out/social_queue.jsonl`: pending social drafts
- `out/dashboard/state.json`: dashboard payload
