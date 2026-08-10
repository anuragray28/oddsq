-- PMN SQLite schema
-- Idempotent: tables are created with IF NOT EXISTS.
-- Foreign keys are enforced at runtime via PRAGMA.

-- ---------------------------------------------------------------------------
-- Markets: canonical market registry
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS markets (
    market_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_market_id TEXT,
    slug TEXT,
    question TEXT,
    category TEXT,
    url TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    status TEXT DEFAULT 'active',
    raw_json TEXT,
    event_id TEXT,
    event_slug TEXT,
    event_title TEXT,
    condition_id TEXT,
    question_id TEXT,
    yes_token_id TEXT,
    no_token_id TEXT,
    clob_token_ids_json TEXT,
    related_market_ids_json TEXT,
    canonical_event_url TEXT,
    canonical_market_url TEXT,
    market_created_at TEXT,
    market_start_date TEXT,
    market_end_date TEXT,
    active INTEGER,
    closed INTEGER,
    archived INTEGER,
    accepting_orders INTEGER,
    source_one_week_price_change REAL,
    source_one_month_price_change REAL,
    source_one_hour_price_change REAL,
    source_one_day_price_change REAL,
    source_volume_1wk REAL,
    source_volume_1mo REAL
);

CREATE INDEX IF NOT EXISTS idx_markets_source ON markets(source);
CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status);
CREATE INDEX IF NOT EXISTS idx_markets_last_seen ON markets(last_seen_at);
CREATE INDEX IF NOT EXISTS idx_markets_event_id ON markets(event_id);
CREATE INDEX IF NOT EXISTS idx_markets_event_slug ON markets(event_slug);

-- Compact, durable record retained when an old conclusively closed market is
-- removed from the hot SQLite working set. This is not a replacement for a
-- live market and never participates in editorial selection.
CREATE TABLE IF NOT EXISTS market_tombstones (
    market_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_market_id TEXT,
    event_id TEXT,
    final_status TEXT,
    market_end_date TEXT,
    first_seen_at TEXT,
    last_seen_at TEXT NOT NULL,
    tombstoned_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_market_tombstones_time
    ON market_tombstones(tombstoned_at);

-- ---------------------------------------------------------------------------
-- Events: venue event registry for exact provider-owned grouping
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_event_id TEXT,
    event_slug TEXT,
    title TEXT,
    category TEXT,
    url TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    status TEXT DEFAULT 'active',
    raw_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_source ON events(source);
CREATE INDEX IF NOT EXISTS idx_events_slug ON events(event_slug);

CREATE TABLE IF NOT EXISTS event_markets (
    event_id TEXT NOT NULL,
    market_id TEXT NOT NULL,
    source TEXT NOT NULL,
    relationship_type TEXT DEFAULT 'child',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (event_id, market_id)
);

CREATE INDEX IF NOT EXISTS idx_event_markets_market ON event_markets(market_id);

-- ---------------------------------------------------------------------------
-- Canonical cross-venue event and proposition graph
-- ---------------------------------------------------------------------------
-- These entities are deliberately separate from the venue-owned events above.
-- A venue title or fuzzy match may nominate a candidate, but only an audited
-- mapping can connect a venue proposition to this graph.
CREATE TABLE IF NOT EXISTS canonical_real_world_events (
    canonical_event_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT,
    starts_at TEXT,
    ends_at TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    graph_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_canonical_events_status
    ON canonical_real_world_events(status, updated_at);

CREATE TABLE IF NOT EXISTS canonical_propositions (
    canonical_proposition_id TEXT PRIMARY KEY,
    canonical_event_id TEXT NOT NULL,
    subject TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object_text TEXT,
    outcome_schema_json TEXT NOT NULL,
    close_time TEXT NOT NULL,
    resolution_time TEXT,
    resolution_source TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    rules_sha256 TEXT NOT NULL,
    proposition_key TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    graph_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (canonical_event_id) REFERENCES canonical_real_world_events(canonical_event_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_canonical_proposition_key
    ON canonical_propositions(canonical_event_id, proposition_key);

CREATE TABLE IF NOT EXISTS venue_proposition_mappings (
    mapping_id TEXT PRIMARY KEY,
    canonical_proposition_id TEXT NOT NULL,
    source TEXT NOT NULL,
    source_market_id TEXT NOT NULL,
    source_event_id TEXT,
    market_id TEXT,
    relationship_class TEXT NOT NULL CHECK (relationship_class IN (
        'exact_equivalent', 'related_proposition', 'mutually_exclusive',
        'confirming_context', 'contradicting_context', 'unrelated'
    )),
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    rules_verified INTEGER NOT NULL DEFAULT 0,
    deadlines_verified INTEGER NOT NULL DEFAULT 0,
    outcomes_verified INTEGER NOT NULL DEFAULT 0,
    resolution_source_verified INTEGER NOT NULL DEFAULT 0,
    jurisdiction_verified INTEGER NOT NULL DEFAULT 0,
    mapping_method TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    model_version TEXT,
    prompt_version TEXT,
    human_override INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('candidate', 'accepted', 'rejected', 'revoked')),
    evidence_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (canonical_proposition_id) REFERENCES canonical_propositions(canonical_proposition_id),
    UNIQUE (source, source_market_id, canonical_proposition_id)
);

CREATE INDEX IF NOT EXISTS idx_venue_mapping_market
    ON venue_proposition_mappings(source, source_market_id, status);
CREATE INDEX IF NOT EXISTS idx_venue_mapping_proposition
    ON venue_proposition_mappings(canonical_proposition_id, relationship_class, status);

CREATE TABLE IF NOT EXISTS proposition_relationships (
    relationship_id TEXT PRIMARY KEY,
    left_mapping_id TEXT NOT NULL,
    right_mapping_id TEXT NOT NULL,
    relationship_class TEXT NOT NULL CHECK (relationship_class IN (
        'exact_equivalent', 'related_proposition', 'mutually_exclusive',
        'confirming_context', 'contradicting_context', 'unrelated'
    )),
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    accepted INTEGER NOT NULL DEFAULT 0,
    direct_price_comparison_allowed INTEGER NOT NULL DEFAULT 0,
    arbitrage_claim_allowed INTEGER NOT NULL DEFAULT 0,
    rule_version TEXT NOT NULL,
    model_version TEXT,
    prompt_version TEXT,
    evidence_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (left_mapping_id < right_mapping_id),
    UNIQUE (left_mapping_id, right_mapping_id),
    FOREIGN KEY (left_mapping_id) REFERENCES venue_proposition_mappings(mapping_id),
    FOREIGN KEY (right_mapping_id) REFERENCES venue_proposition_mappings(mapping_id)
);

CREATE INDEX IF NOT EXISTS idx_proposition_relationship_class
    ON proposition_relationships(relationship_class, accepted);

CREATE TABLE IF NOT EXISTS cross_venue_mapping_audit (
    audit_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    reason TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cross_venue_audit_entity
    ON cross_venue_mapping_audit(entity_type, entity_id, created_at);

CREATE TABLE IF NOT EXISTS cross_venue_mapping_candidates (
    candidate_id TEXT PRIMARY KEY,
    left_source TEXT NOT NULL,
    left_source_market_id TEXT NOT NULL,
    right_source TEXT NOT NULL,
    right_source_market_id TEXT NOT NULL,
    title_similarity REAL NOT NULL CHECK (title_similarity >= 0.0 AND title_similarity <= 1.0),
    shared_token_count INTEGER NOT NULL DEFAULT 0,
    same_category INTEGER NOT NULL DEFAULT 0,
    deadline_delta_seconds REAL,
    retrieval_reasons_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('candidate', 'reviewing', 'approved', 'rejected')),
    rejection_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (left_source || ':' || left_source_market_id < right_source || ':' || right_source_market_id),
    UNIQUE (left_source, left_source_market_id, right_source, right_source_market_id)
);

CREATE INDEX IF NOT EXISTS idx_cross_venue_candidates_status
    ON cross_venue_mapping_candidates(status, title_similarity DESC, updated_at);

-- A fresh successful guard scan is required before a Kalshi public candidate
-- can be selected. This records candidate retrieval only, never equivalence.
CREATE TABLE IF NOT EXISTS cross_venue_guard_runs (
    run_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'failed')),
    candidate_count INTEGER NOT NULL DEFAULT 0,
    blocked_market_count INTEGER NOT NULL DEFAULT 0,
    rule_version TEXT NOT NULL,
    error TEXT
);

CREATE INDEX IF NOT EXISTS idx_cross_venue_guard_source_time
    ON cross_venue_guard_runs(source, checked_at DESC);

CREATE TABLE IF NOT EXISTS market_tokens (
    market_id TEXT PRIMARY KEY,
    condition_id TEXT,
    question_id TEXT,
    yes_token_id TEXT,
    no_token_id TEXT,
    clob_token_ids_json TEXT,
    updated_at TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Market Snapshots: every observed state of a market
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    source TEXT NOT NULL,
    probability REAL,
    volume_24h REAL,
    liquidity REAL,
    activity_value REAL,
    activity_unit TEXT,
    top_of_book_depth_dollars REAL,
    liquidity_method TEXT,
    updated_at TEXT,
    observed_at TEXT NOT NULL,
    raw_json TEXT,
    FOREIGN KEY (market_id) REFERENCES markets(market_id)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_market ON market_snapshots(market_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_observed ON market_snapshots(observed_at);
CREATE INDEX IF NOT EXISTS idx_snapshots_source ON market_snapshots(source);
CREATE INDEX IF NOT EXISTS idx_snapshots_market_observed ON market_snapshots(market_id, observed_at DESC);

-- ---------------------------------------------------------------------------
-- Current Market State: one hot row per market
-- ---------------------------------------------------------------------------
-- Snapshot history is an audit trail, not a current-state index. Keeping the
-- latest observation here prevents hourly work from grouping and rereading the
-- multi-gigabyte snapshot archive.
CREATE TABLE IF NOT EXISTS market_current_state (
    market_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    probability REAL,
    volume_24h REAL,
    liquidity REAL,
    activity_value REAL,
    activity_unit TEXT,
    top_of_book_depth_dollars REAL,
    liquidity_method TEXT,
    updated_at TEXT,
    observed_at TEXT NOT NULL,
    raw_json TEXT,
    FOREIGN KEY (market_id) REFERENCES markets(market_id)
);

CREATE INDEX IF NOT EXISTS idx_market_current_source ON market_current_state(source);
CREATE INDEX IF NOT EXISTS idx_market_current_observed ON market_current_state(observed_at);

-- ---------------------------------------------------------------------------
-- Hourly Rollups: compressed history for active markets
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hourly_rollup (
    rollup_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    source TEXT NOT NULL,
    hour TEXT NOT NULL,
    avg_probability REAL,
    max_volume REAL,
    max_liquidity REAL,
    sample_count INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_hourly_rollup_market ON hourly_rollup(market_id, hour);
CREATE INDEX IF NOT EXISTS idx_hourly_rollup_hour ON hourly_rollup(hour);

-- ---------------------------------------------------------------------------
-- Daily Rollups: long-term history
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_rollup (
    rollup_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    source TEXT NOT NULL,
    day TEXT NOT NULL,
    avg_probability REAL,
    max_volume REAL,
    max_liquidity REAL,
    sample_count INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_daily_rollup_market ON daily_rollup(market_id, day);
CREATE INDEX IF NOT EXISTS idx_daily_rollup_day ON daily_rollup(day);

-- ---------------------------------------------------------------------------
-- Source Health: reachability and freshness per data source
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS source_health (
    source TEXT PRIMARY KEY,
    last_success_at TEXT,
    last_failure_at TEXT,
    last_error TEXT,
    last_count INTEGER DEFAULT 0,
    status TEXT DEFAULT 'unknown'
);

-- ---------------------------------------------------------------------------
-- Topic Clusters: editorial topic families
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS topic_clusters (
    cluster_key TEXT PRIMARY KEY,
    label TEXT,
    description TEXT,
    updated_at TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Signals: detected market-movement events
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS signals (
    signal_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    trigger_type TEXT NOT NULL,
    current_probability REAL,
    previous_probability REAL,
    delta_points REAL,
    window TEXT,
    volume_24h REAL,
    liquidity REAL,
    editorial_score REAL,
    cluster_key TEXT,
    detected_at TEXT NOT NULL,
    status TEXT DEFAULT 'candidate',
    decision_json TEXT,
    FOREIGN KEY (market_id) REFERENCES markets(market_id)
);

CREATE INDEX IF NOT EXISTS idx_signals_market ON signals(market_id);
CREATE INDEX IF NOT EXISTS idx_signals_detected ON signals(detected_at);
CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);

-- ---------------------------------------------------------------------------
-- Event Thinking Cache: tiny PMN memory, not a raw market/event warehouse
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS event_thinking_cache (
    cache_key TEXT PRIMARY KEY,
    event_slug TEXT,
    market_id TEXT,
    last_seen_at TEXT NOT NULL,
    last_published_at TEXT,
    last_decision TEXT,
    last_heisenberg_checked_at TEXT,
    last_story_slug TEXT
);

CREATE INDEX IF NOT EXISTS idx_event_thinking_event ON event_thinking_cache(event_slug);
CREATE INDEX IF NOT EXISTS idx_event_thinking_market ON event_thinking_cache(market_id);
CREATE INDEX IF NOT EXISTS idx_event_thinking_heisenberg ON event_thinking_cache(last_heisenberg_checked_at);
CREATE INDEX IF NOT EXISTS idx_event_thinking_last_seen ON event_thinking_cache(last_seen_at);

-- ---------------------------------------------------------------------------
-- Stories: published PMN-owned story pages
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stories (
    story_id TEXT PRIMARY KEY,
    signal_id TEXT,
    market_id TEXT NOT NULL,
    slug TEXT,
    headline TEXT,
    subtitle TEXT,
    body TEXT,
    story_url TEXT,
    source_url TEXT,
    published_at TEXT,
    first_published_at TEXT,
    last_refreshed_at TEXT,
    last_requalified_at TEXT,
    last_rewritten_at TEXT,
    expires_at TEXT,
    next_review_at TEXT,
    status TEXT DEFAULT 'draft',
    story_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_stories_market ON stories(market_id);
CREATE INDEX IF NOT EXISTS idx_stories_status ON stories(status);
CREATE INDEX IF NOT EXISTS idx_stories_signal ON stories(signal_id);

-- ---------------------------------------------------------------------------
-- Social Posts: queued/approved/published social packages
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS social_posts (
    post_id TEXT PRIMARY KEY,
    signal_id TEXT,
    story_id TEXT,
    cluster_key TEXT,
    x_text TEXT,
    image_prompt TEXT,
    image_path TEXT,
    approval_status TEXT DEFAULT 'pending',
    created_at TEXT,
    posted_at TEXT,
    x_url TEXT,
    post_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_social_status ON social_posts(approval_status);
CREATE INDEX IF NOT EXISTS idx_social_signal ON social_posts(signal_id);

-- ---------------------------------------------------------------------------
-- Training Examples: dataset rows for classifier/rewrite evaluation
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS training_examples (
    example_id TEXT PRIMARY KEY,
    market_id TEXT,
    signal_id TEXT,
    input_json TEXT NOT NULL,
    target_json TEXT,
    label_json TEXT,
    split TEXT DEFAULT 'train',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_training_split ON training_examples(split);
CREATE INDEX IF NOT EXISTS idx_training_signal ON training_examples(signal_id);

-- ---------------------------------------------------------------------------
-- Movement Evidence: durable proof object for public movement claims
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS movement_evidence (
    evidence_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    event_id TEXT,
    window TEXT NOT NULL,
    current_probability REAL,
    previous_probability REAL,
    delta_points REAL,
    volume_24h REAL,
    volume_window REAL,
    liquidity REAL,
    provider TEXT,
    coverage_ratio REAL,
    checked_at TEXT NOT NULL,
    raw_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_movement_evidence_market ON movement_evidence(market_id, window, checked_at);
CREATE INDEX IF NOT EXISTS idx_movement_evidence_event ON movement_evidence(event_id);

-- ---------------------------------------------------------------------------
-- Market Intel Lifecycle: checked-or-skipped coverage for every official window
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_scan_state (
    market_id TEXT PRIMARY KEY,
    source TEXT,
    first_seen_at TEXT,
    market_created_at TEXT,
    market_start_date TEXT,
    market_end_date TEXT,
    active INTEGER,
    closed INTEGER,
    archived INTEGER,
    accepting_orders INTEGER,
    first_history_scan_at TEXT,
    first_history_scan_status TEXT,
    first_history_scan_provider TEXT,
    last_checked_1h_at TEXT,
    last_checked_6h_at TEXT,
    last_checked_24h_at TEXT,
    last_checked_7d_at TEXT,
    last_checked_30d_at TEXT,
    next_checked_30d_at TEXT,
    last_skip_reason TEXT,
    scan_priority REAL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_market_scan_state_next_30d ON market_scan_state(next_checked_30d_at, scan_priority);
CREATE INDEX IF NOT EXISTS idx_market_scan_state_updated ON market_scan_state(updated_at);

CREATE TABLE IF NOT EXISTS market_window_scan_ledger (
    scan_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    source TEXT,
    run_type TEXT NOT NULL DEFAULT 'lifecycle',
    window TEXT NOT NULL,
    eligible INTEGER NOT NULL DEFAULT 0,
    eligibility_reason TEXT,
    provider TEXT,
    first_checked_at TEXT,
    checked_at TEXT NOT NULL,
    current_probability REAL,
    previous_probability REAL,
    delta_points REAL,
    volume_window REAL,
    volume_24h REAL,
    liquidity REAL,
    result_status TEXT NOT NULL,
    skip_reason TEXT,
    next_check_at TEXT,
    raw_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_market_window_scan_market ON market_window_scan_ledger(market_id, window, checked_at);
CREATE INDEX IF NOT EXISTS idx_market_window_scan_window ON market_window_scan_ledger(window, checked_at, result_status);
CREATE INDEX IF NOT EXISTS idx_market_window_scan_run ON market_window_scan_ledger(run_type, checked_at);

-- ---------------------------------------------------------------------------
-- Heisenberg Background Injection Engine
-- ---------------------------------------------------------------------------
-- The website must never wait on Heisenberg. These tables separate candle
-- acquisition from local variation computation:
--   retained rollback candle cache; active production uses Polymarket CLOB for 6h
--   fetch_long_candles:   agent 568, 1d candles, last 30d, covers 7d/30d
--   compute_variations:   local-only derivation into market_window_state

CREATE TABLE IF NOT EXISTS price_candles (
    market_id TEXT NOT NULL,
    token_id TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'heisenberg',
    interval TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    probability REAL,
    volume REAL,
    raw_json TEXT,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (token_id, interval, observed_at)
);

CREATE INDEX IF NOT EXISTS idx_price_candles_market ON price_candles(market_id, interval, observed_at);
CREATE INDEX IF NOT EXISTS idx_price_candles_token ON price_candles(token_id, interval, observed_at);

CREATE TABLE IF NOT EXISTS market_scan_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id TEXT NOT NULL,
    token_id TEXT NOT NULL,
    job_type TEXT NOT NULL CHECK (job_type IN ('fetch_recent_candles', 'fetch_long_candles', 'compute_variations')),
    next_due_at TEXT NOT NULL,
    priority INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'done', 'failed', 'dead')),
    attempts INTEGER DEFAULT 0,
    last_error TEXT,
    last_run_at TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_queue_due ON market_scan_queue(next_due_at, priority DESC) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_queue_market_type ON market_scan_queue(market_id, token_id, job_type, status);
CREATE INDEX IF NOT EXISTS idx_queue_terminal_finished ON market_scan_queue(status, finished_at);

CREATE TABLE IF NOT EXISTS market_window_state (
    market_id TEXT NOT NULL,
    token_id TEXT NOT NULL,
    window TEXT NOT NULL CHECK (window IN ('1h', '6h', '24h', '7d', '30d')),
    is_eligible INTEGER,
    skip_reason TEXT CHECK (skip_reason IN ('too_young', 'closed', 'no_token', 'provider_error', 'deferred', 'resolved') OR skip_reason IS NULL),
    checked_at TEXT,
    current_probability REAL,
    previous_probability REAL,
    delta_points REAL,
    delta_pct REAL,
    volume_window REAL,
    volume_24h REAL,
    liquidity REAL,
    relevant_volume REAL,
    volume_source TEXT,
    evidence_observed_at TEXT,
    baseline_observed_at TEXT,
    gate_version TEXT,
    rejection_json TEXT,
    evidence_provider TEXT,
    activity_value REAL,
    activity_unit TEXT,
    liquidity_unit TEXT,
    provider TEXT CHECK (provider IN ('heisenberg', 'local_cache', 'polymarket_api', 'polymarket_clob_history', 'skipped') OR provider IS NULL),
    confidence TEXT CHECK (confidence IN ('high', 'medium', 'low', 'unknown') OR confidence IS NULL),
    is_public_candidate INTEGER DEFAULT 0,
    public_reason TEXT,
    PRIMARY KEY (market_id, token_id, window)
);

CREATE INDEX IF NOT EXISTS idx_market_window_state_window ON market_window_state(window, is_public_candidate, checked_at);
CREATE INDEX IF NOT EXISTS idx_market_window_state_market ON market_window_state(market_id, token_id);

CREATE TABLE IF NOT EXISTS coverage_report (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    generated_at TEXT NOT NULL,
    window TEXT NOT NULL,
    total_active_markets INTEGER DEFAULT 0,
    total_eligible INTEGER DEFAULT 0,
    checked_heisenberg INTEGER DEFAULT 0,
    checked_local_cache INTEGER DEFAULT 0,
    skipped_too_young INTEGER DEFAULT 0,
    skipped_closed INTEGER DEFAULT 0,
    skipped_no_token INTEGER DEFAULT 0,
    skipped_provider_error INTEGER DEFAULT 0,
    deferred_budget INTEGER DEFAULT 0,
    public_candidates INTEGER DEFAULT 0,
    public_rows_shown INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_coverage_report_generated ON coverage_report(generated_at, window);

-- ---------------------------------------------------------------------------
-- AI Decision Log: token ROI and Hermes/public gate audit trail
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_decision_log (
    decision_id TEXT PRIMARY KEY,
    cycle_id TEXT,
    stage TEXT NOT NULL,
    packet_id TEXT,
    action TEXT,
    before_score REAL,
    after_score REAL,
    tokens_estimated INTEGER,
    accepted INTEGER,
    reason TEXT,
    created_at TEXT NOT NULL,
    decision_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_ai_decision_stage ON ai_decision_log(stage, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_decision_cycle ON ai_decision_log(cycle_id);

-- ---------------------------------------------------------------------------
-- Editorial Cache: accepted copy keyed by immutable factual evidence
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS editorial_cache (
    evidence_fingerprint TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    condition_id TEXT,
    outcome_token_id TEXT,
    event_id TEXT,
    movement_window TEXT,
    section_assignment TEXT,
    event_context_hash TEXT,
    evidence_json TEXT NOT NULL,
    story_json TEXT NOT NULL,
    writer_provider TEXT NOT NULL,
    writer_model TEXT NOT NULL,
    writer_tier TEXT NOT NULL,
    writer_generated_at TEXT NOT NULL,
    source_signal_id TEXT,
    source_cycle_id TEXT,
    source_status TEXT NOT NULL DEFAULT 'candidate',
    created_at TEXT NOT NULL,
    last_validated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_editorial_cache_market_window
    ON editorial_cache(market_id, movement_window, writer_generated_at);
CREATE INDEX IF NOT EXISTS idx_editorial_cache_source_status
    ON editorial_cache(source_status, created_at);
CREATE INDEX IF NOT EXISTS idx_editorial_cache_source_signal
    ON editorial_cache(source_signal_id);

-- ---------------------------------------------------------------------------
-- API Keys: commercial customer authentication
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS api_keys (
    key_id TEXT PRIMARY KEY,
    name TEXT,
    key_hash TEXT NOT NULL,
    tier TEXT DEFAULT 'free',
    status TEXT DEFAULT 'active',
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_api_keys_status ON api_keys(status);

-- ---------------------------------------------------------------------------
-- API Usage: request logs per key
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS api_usage (
    usage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id TEXT,
    endpoint TEXT,
    status_code INTEGER,
    requested_at TEXT NOT NULL,
    response_count INTEGER,
    latency_ms INTEGER,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_api_usage_key ON api_usage(key_id);
CREATE INDEX IF NOT EXISTS idx_api_usage_time ON api_usage(requested_at);

-- ---------------------------------------------------------------------------
-- Webhook Subscriptions: customer push alert config
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS webhook_subscriptions (
    subscription_id TEXT PRIMARY KEY,
    key_id TEXT NOT NULL,
    url TEXT NOT NULL,
    event_types TEXT NOT NULL,
    filters_json TEXT,
    secret TEXT,
    status TEXT DEFAULT 'active',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_webhooks_key ON webhook_subscriptions(key_id);
CREATE INDEX IF NOT EXISTS idx_webhooks_status ON webhook_subscriptions(status);

-- ---------------------------------------------------------------------------
-- Webhook Deliveries: delivery attempt log
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS webhook_deliveries (
    delivery_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    payload_json TEXT,
    response_status INTEGER,
    response_body TEXT,
    attempted_at TEXT NOT NULL,
    success INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_deliveries_sub ON webhook_deliveries(subscription_id);
CREATE INDEX IF NOT EXISTS idx_deliveries_event ON webhook_deliveries(event_id);
