# PMN API Documentation

## Overview

The PMN API provides curated prediction-market signals, stories, and health metrics. It is not a raw market data feed -- it is PMN's editorial layer of market-implied news.

## Authentication

API keys are required when `PMN_API_REQUIRE_AUTH=1`.

```http
GET /api/v1/signals
Authorization: Bearer pmn_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Or:

```http
X-PMN-API-Key: pmn_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

## Rate Limits

| Tier | Requests/minute | Requests/day |
|---|---|---|
| free | 30 | 1,000 |
| pro | 300 | 50,000 |
| enterprise | 3,000 | 1,000,000 |
| internal | unlimited | unlimited |

Rate limit headers:

```http
X-RateLimit-Minute-Limit: 30
X-RateLimit-Minute-Remaining: 27
X-RateLimit-Day-Limit: 1000
X-RateLimit-Day-Remaining: 823
```

## Endpoints

### GET /api/v1/signals

List all useful edge signals.

**Query params:**
- `status` (optional): candidate, curated, published
- `limit` (optional): default 100, max 500

**Response:**

```json
{
  "signals": [
    {
      "signalId": "sig_2026-06-02_poly_abc",
      "marketId": "polymarket:will-iran-ceasefire-hold",
      "triggerType": "major_repricing",
      "currentProbability": 62,
      "previousProbability": 44,
      "deltaPoints": 18,
      "window": "24h",
      "volume24h": 542000,
      "liquidity": 1200000,
      "detectedAt": "2026-06-02T00:00:00Z",
      "status": "curated"
    }
  ],
  "meta": {"count": 1, "generatedAt": "2026-06-02T00:00:00Z"}
}
```

### GET /api/v1/signals/{signal_id}

Get a single signal with detail.

### GET /api/v1/live-moves

Fresh movement feed. All signals with >=5pt moves.

```json
{
  "liveMoves": [
    {
      "signalId": "sig_1",
      "marketId": "m1",
      "source": "Polymarket",
      "headline": "Iran war risk rises to 55%",
      "category": "WORLD",
      "currentProbability": 55,
      "previousProbability": 45,
      "deltaPoints": 10,
      "window": "1h",
      "volume24h": 500000,
      "liquidity": 1000000,
      "detectedAt": "2026-06-04T08:00:00Z"
    }
  ],
  "meta": {"count": 1, "generatedAt": "2026-06-04T08:00:00Z"}
}
```

### GET /api/v1/intel-feed

Full edge intel for API customers. Includes layered scores, route, suggested usage, and why surfaced.

```json
{
  "signals": [
    {
      "signalId": "sig_1",
      "marketId": "m1",
      "source": "Polymarket",
      "sourceUrl": "https://polymarket.com/...",
      "question": "Will Iran ceasefire hold?",
      "cleanHeadline": "Iran war risk rises to 55%",
      "category": "WORLD",
      "topic": "geo:iran",
      "clusterKey": "geo:iran",
      "currentProbability": 55,
      "previousProbability": 45,
      "deltaPoints": 10,
      "window": "24h",
      "dominantWindow": "24h",
      "supportingWindows": ["1h"],
      "triggerTypes": ["major_repricing"],
      "route": "homepage",
      "storyType": "live_repricing",
      "severity": "high",
      "confidence": 0.85,
      "liquidity": 1000000,
      "volume24h": 500000,
      "freshnessLabel": "fresh",
      "isDuplicateSuppressed": false,
      "relatedMarkets": [],
      "whySurfaced": "10-point move over 24h with meaningful volume.",
      "suggestedUsage": "homepage",
      "caveat": "Market-implied probability is not certainty.",
      "scores": {
        "attention": 80,
        "narrative": 70,
        "conviction": 60,
        "hero_score": 72,
        "homepage_score": 70,
        "api_score": 65
      },
      "detectedAt": "2026-06-04T08:00:00Z"
    }
  ],
  "meta": {"count": 1, "generatedAt": "2026-06-04T08:00:00Z"}
}
```

### GET /api/v1/stories

List published stories.

### GET /api/v1/health

Source health snapshot.

### GET /api/v1/homepage

Homepage payload: lead, hot, sharpMoves, browse.

## Webhooks

Subscribe to real-time events:

```json
{
  "url": "https://your-app.com/webhooks/pmn",
  "event_types": ["signal.created", "story.published"],
  "filters": {
    "min_score": 80,
    "category": "WORLD"
  }
}
```

Webhook payloads are signed with HMAC-SHA256:

```http
X-PMN-Signature: sha256=<hex>
X-PMN-Event: signal.created
```

## Caveat

Every response includes market-implied probabilities. These are not certainties. Conditions can change quickly.

## Errors

```json
{
  "error": "rate_limited",
  "message": "Rate limit exceeded",
  "reset_at": "2026-06-02T00:01:00Z"
}
```
