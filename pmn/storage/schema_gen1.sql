-- PMN Gen 1 Schema Extensions: Feedback, Logging, Model Registry
-- Safe to run multiple times. All CREATE statements use IF NOT EXISTS.

-- ---------------------------------------------------------------------------
-- Story Events: raw telemetry (page views, clicks, dwell, scroll, shares)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS story_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE,
    ts TEXT NOT NULL,
    session_id TEXT,
    user_hash TEXT,
    story_id TEXT,
    signal_id TEXT,
    market_id TEXT,
    source TEXT,
    event_type TEXT NOT NULL,
    referrer TEXT,
    page_url TEXT,
    metadata_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_story_events_ts ON story_events(ts);
CREATE INDEX IF NOT EXISTS idx_story_events_story ON story_events(story_id);
CREATE INDEX IF NOT EXISTS idx_story_events_signal ON story_events(signal_id);
CREATE INDEX IF NOT EXISTS idx_story_events_type ON story_events(event_type);
CREATE INDEX IF NOT EXISTS idx_story_events_session ON story_events(session_id);

-- ---------------------------------------------------------------------------
-- Signal Feedback: aggregated performance per signal/story
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS signal_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    signal_id TEXT NOT NULL,
    story_id TEXT,
    market_id TEXT,
    source TEXT,
    views INTEGER DEFAULT 0,
    unique_views INTEGER DEFAULT 0,
    source_clicks INTEGER DEFAULT 0,
    shares INTEGER DEFAULT 0,
    api_pulls INTEGER DEFAULT 0,
    avg_dwell_seconds REAL,
    avg_scroll_depth REAL,
    bounce_rate REAL,
    x_likes INTEGER DEFAULT 0,
    x_reposts INTEGER DEFAULT 0,
    x_replies INTEGER DEFAULT 0,
    x_bookmarks INTEGER DEFAULT 0,
    feedback_score REAL,
    aggregation_window TEXT,
    metadata_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_signal_feedback_ts ON signal_feedback(ts);
CREATE INDEX IF NOT EXISTS idx_signal_feedback_signal ON signal_feedback(signal_id);
CREATE INDEX IF NOT EXISTS idx_signal_feedback_story ON signal_feedback(story_id);

-- ---------------------------------------------------------------------------
-- Model Versions: registry for rankers, reporters, feature sets
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_versions (
    id TEXT PRIMARY KEY,
    model_type TEXT NOT NULL,
    version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    artifact_path TEXT,
    prompt_path TEXT,
    feature_version TEXT,
    eval_report_path TEXT,
    status TEXT NOT NULL DEFAULT 'candidate',
    metadata_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_model_versions_type ON model_versions(model_type);
CREATE INDEX IF NOT EXISTS idx_model_versions_status ON model_versions(status);

-- ---------------------------------------------------------------------------
-- Prediction Logs: every important decision trace
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS prediction_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    signal_id TEXT,
    story_id TEXT,
    market_id TEXT,
    stage TEXT NOT NULL,
    feature_version TEXT,
    model_version TEXT,
    prompt_version TEXT,
    input_json TEXT,
    output_json TEXT,
    decision_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_prediction_logs_ts ON prediction_logs(ts);
CREATE INDEX IF NOT EXISTS idx_prediction_logs_stage ON prediction_logs(stage);
CREATE INDEX IF NOT EXISTS idx_prediction_logs_signal ON prediction_logs(signal_id);

-- ---------------------------------------------------------------------------
-- Story Variants: multiple headline/body variants per story
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS story_variants (
    id TEXT PRIMARY KEY,
    story_id TEXT,
    signal_id TEXT,
    market_id TEXT,
    variant_type TEXT NOT NULL,
    headline TEXT,
    subtitle TEXT,
    lede TEXT,
    body TEXT,
    social_text TEXT,
    image_prompt TEXT,
    writer_version TEXT,
    quality_score REAL,
    selected INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    metadata_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_story_variants_story ON story_variants(story_id);
CREATE INDEX IF NOT EXISTS idx_story_variants_signal ON story_variants(signal_id);
CREATE INDEX IF NOT EXISTS idx_story_variants_selected ON story_variants(selected);

-- ---------------------------------------------------------------------------
-- Feature Store: computed features per entity
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS feature_store (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    feature_version TEXT NOT NULL,
    features_json TEXT NOT NULL,
    UNIQUE(entity_type, entity_id, feature_version, ts)
);

CREATE INDEX IF NOT EXISTS idx_feature_store_entity ON feature_store(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_feature_store_version ON feature_store(feature_version);
CREATE INDEX IF NOT EXISTS idx_feature_store_ts ON feature_store(ts);

-- ---------------------------------------------------------------------------
-- Editor Labels: human quality labels and annotations
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS editor_labels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    label_type TEXT NOT NULL,
    label_value TEXT NOT NULL,
    labeler TEXT,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_editor_labels_entity ON editor_labels(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_editor_labels_type ON editor_labels(label_type);
CREATE INDEX IF NOT EXISTS idx_editor_labels_ts ON editor_labels(ts);

-- ---------------------------------------------------------------------------
-- Safe additive migrations for existing local SQLite DBs
-- ---------------------------------------------------------------------------
PRAGMA foreign_keys = ON;
