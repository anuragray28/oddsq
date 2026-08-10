from pmn.curation.clustering import cluster_key


def test_gold_cluster_does_not_capture_golden_sports_awards() -> None:
    assert cluster_key("Will Gold exceed $4,000?", "World") == "commodities:gold"
    assert cluster_key("Will Unai Simon win the Golden Glove at the World Cup?", "World") == "sports"
    assert cluster_key("Will Lionel Messi win the Golden Ball at the World Cup?", "World") == "sports"


def test_short_entity_keywords_use_token_boundaries() -> None:
    assert cluster_key("Will OpenAI release a model?", "Tech") == "tech:ai"
    assert cluster_key("Will the candidate said this?", "Politics") != "tech:ai"


def test_named_topic_clusters_support_window_diversification() -> None:
    assert cluster_key("Will Trump meet Netanyahu by July 19?", "World") == "politics:trump"
    assert cluster_key("Will Ethereum exceed $2,000?", "Crypto") == "crypto:ethereum"
