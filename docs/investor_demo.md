# PMN Investor Demo

PMN is a prediction-market media agency. It converts public prediction-market movement into structured, source-backed market-implied news signals.

```mermaid
graph TD
  A["Public prediction-market sources"] --> B["Collectors"]
  B --> C["Snapshot database"]
  C --> D["Delta and trigger engine"]
  D --> E["Curation and clustering"]
  E --> F["Reporter and publisher"]
  F --> G["Website"]
  F --> H["API"]
  F --> I["Social queue"]
  E --> J["Training and evals"]
```

Demo path:

1. Run `python scripts/pmn_demo_cycle.py`.
2. Open the homepage.
3. Open the dashboard.
4. Show `out/api/v1/signals.json`.
5. Show `out/social_queue.jsonl`.

Revenue surfaces:

- API subscriptions
- Pro terminal/dashboard
- Enterprise webhook alerts
- Media/newsletter/social distribution

Current limitation: PMN is local-first and not yet cloud deployed.
