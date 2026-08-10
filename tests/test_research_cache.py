from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pmn.research.cache import fetch_research_context


class ResearchCacheTests(unittest.TestCase):
    def test_fetch_research_context_prefers_google_news_when_no_key(self):
        with patch("pmn.research.cache._fetch_google_news_rss", return_value=[{"title": "A", "url": "https://example.com", "source": "Google News"}]) as google_fetch:
            with patch("pmn.research.cache._fetch_gdelt", return_value=[]) as gdelt_fetch:
                rows = fetch_research_context("openai ipo")
        self.assertEqual(len(rows), 1)
        google_fetch.assert_called_once()
        gdelt_fetch.assert_not_called()

    def test_fetch_research_context_uses_explicit_gdelt_provider(self):
        with patch("pmn.research.cache._fetch_gdelt", return_value=[{"title": "B", "url": "https://example.com/b", "source": "GDELT"}]) as gdelt_fetch:
            rows = fetch_research_context("openai ipo", provider="gdelt")
        self.assertEqual(len(rows), 1)
        gdelt_fetch.assert_called_once()

    def test_fetch_research_context_uses_newsapi_when_key_present(self):
        with patch.dict(os.environ, {"PMN_NEWS_API_KEY": "test-key"}, clear=False):
            with patch("pmn.research.cache._fetch_newsapi", return_value=[{"title": "C", "url": "https://example.com/c", "source": "NewsAPI"}]) as news_fetch:
                rows = fetch_research_context("openai ipo")
        self.assertEqual(len(rows), 1)
        news_fetch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
