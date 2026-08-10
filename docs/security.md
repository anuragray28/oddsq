# PMN Security And Trust Notes

- PMN uses public prediction-market data and must not be positioned as insider information.
- Every published signal needs source provenance and a probability caveat.
- API keys are stored as hashes, not raw secrets.
- X posting is disabled unless explicitly enabled with `PMN_ENABLE_X_POSTING=1`.
- Webhooks should be HMAC signed before commercial use.
- Do not commit `.env` files or real API credentials.
- Do not publish photorealistic fake event imagery.
- Raw archives should follow the retention policy to reduce storage and privacy risk.
