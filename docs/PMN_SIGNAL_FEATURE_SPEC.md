# PMN Signal Feature Specification

## Feature Version
`features_v2`

## Probability Features

| Feature | Type | Description |
|---------|------|-------------|
| `prob_current` | float | Current implied probability (0-100) |
| `prob_5m_ago` | float | Probability 5 minutes ago |
| `prob_15m_ago` | float | Probability 15 minutes ago |
| `prob_1h_ago` | float | Probability 1 hour ago |
| `prob_3h_ago` | float | Probability 3 hours ago |
| `prob_6h_ago` | float | Probability 6 hours ago |
| `prob_24h_ago` | float | Probability 24 hours ago |
| `prob_3d_ago` | float | Probability 3 days ago |
| `prob_7d_ago` | float | Probability 7 days ago |
| `prob_14d_ago` | float | Probability 14 days ago |
| `prob_30d_ago` | float | Probability 30 days ago |

## Delta Features

| Feature | Type | Description |
|---------|------|-------------|
| `delta_5m` | float | Change over 5 minutes |
| `delta_15m` | float | Change over 15 minutes |
| `delta_1h` | float | Change over 1 hour |
| `delta_3h` | float | Change over 3 hours |
| `delta_6h` | float | Change over 6 hours |
| `delta_24h` | float | Change over 24 hours |
| `delta_3d` | float | Change over 3 days |
| `delta_7d` | float | Change over 7 days |
| `delta_14d` | float | Change over 14 days |
| `delta_30d` | float | Change over 30 days |

## Trend Features

| Feature | Type | Description |
|---------|------|-------------|
| `slope_1h` | float | Linear slope over 1h (pts/hour) |
| `slope_6h` | float | Linear slope over 6h (pts/hour) |
| `slope_24h` | float | Linear slope over 24h (pts/hour) |
| `acceleration_1h_vs_24h` | float | Ratio of short-term to long-term slope |
| `volatility_24h` | float | Std dev of probability over 24h |
| `max_drawdown_24h` | float | Largest drop from peak over 24h |
| `breakout_30d_high` | bool | Current prob is 30-day high |
| `whipsaw_score` | float | 0-1, direction-change frequency |
| `persistence_score` | float | 0-1, 1 - whipsaw_score |
| `market_age_hours` | float | Hours since first snapshot |

## Volume Features

| Feature | Type | Description |
|---------|------|-------------|
| `volume_24h` | float | 24h trading volume |
| `volume_zscore_7d` | float | Volume anomaly vs 7-day baseline |
| `liquidity_zscore_30d` | float | Liquidity anomaly vs 30-day baseline |
| `volume_velocity_1h` | float | Volume change rate per hour |
| `liquidity_velocity_24h` | float | Liquidity change rate per hour |
| `volume_anomaly` | bool | True if volume_zscore >= 3.0 |

## Cluster Features

| Feature | Type | Description |
|---------|------|-------------|
| `cluster_key` | str | Topic cluster identifier |
| `cluster_market_count` | int | Number of markets in cluster |
| `cluster_total_volume_24h` | float | Aggregated cluster volume |
| `cluster_avg_delta_24h` | float | Average 24h delta in cluster |
| `cluster_max_delta_1h` | float | Max 1h delta in cluster |
| `cluster_leader_market_id` | str | Highest-volume market in cluster |
| `cluster_confirmation_score` | float | 0-1, fraction moving same direction |
| `is_duplicate_variant` | bool | True if this is a near-duplicate of leader |

## Meta Features

| Feature | Type | Description |
|---------|------|-------------|
| `source` | str | Data source (polymarket, kalshi, galaxy) |
| `category` | str | Market category |
| `freshness_minutes` | float | Minutes since last update |
| `market_age_hours` | float | Hours since market first seen |
| `snapshot_count_7d` | int | Number of snapshots in last 7 days |
