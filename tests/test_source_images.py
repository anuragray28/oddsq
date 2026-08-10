from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from pmn.media.manual_images import apply_manual_image
from pmn.media.source_images import apply_source_image, select_source_image
from pmn.publish.stories import render_story_html
from pmn.reporter.article import build_article_sections


class SourceImageTests(unittest.TestCase):
    def test_select_source_image_returns_license_metadata(self):
        image = select_source_image({"question": "US-Iran nuclear deal before 2027?"})
        self.assertIsNotNone(image)
        self.assertIn("Wikimedia", image["provider"])
        self.assertTrue(image["source_url"].startswith("https://commons.wikimedia.org/"))
        self.assertTrue(image["license"])
        self.assertTrue(image["license_url"])

    def test_anthropic_story_uses_company_logo(self):
        image = select_source_image({"question": "Will Anthropic have the best AI model at the end of June 2026?"})
        self.assertIsNotNone(image)
        self.assertEqual(image["alt"], "Anthropic logo")
        self.assertIn("Anthropic_logo.svg", image["url"])
        self.assertTrue(image["license"])
        self.assertTrue(image["license_url"])

    def test_commons_search_fallback_returns_open_license_metadata(self):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return json.dumps({
                    "query": {"pages": {"1": {
                        "title": "File:European election ballot.jpg",
                        "imageinfo": [{
                            "thumburl": "https://upload.wikimedia.org/fake/election.jpg",
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:European_election_ballot.jpg",
                            "extmetadata": {
                                "ObjectURL": {"value": "https://commons.wikimedia.org/wiki/File:European_election_ballot.jpg"},
                                "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                                "Artist": {"value": "Commons photographer"},
                                "ImageDescription": {"value": "Election ballot box"},
                            },
                        }],
                    }}}
                }).encode("utf-8")

        with patch("pmn.media.source_images.urllib.request.urlopen", return_value=FakeResponse()):
            image = select_source_image({"question": "Will a pro-Europe party win the election?", "category": "Politics"})
        self.assertIsNotNone(image)
        self.assertEqual(image["provider"], "Wikimedia Commons search")
        self.assertEqual(image["license"], "CC BY-SA 4.0")
        self.assertIn("commons.wikimedia.org", image["source_url"])
        self.assertGreaterEqual(image["image_relevance_score"], 0.22)
        self.assertIn("europe", image["image_relevance_terms"])
        self.assertTrue(image["image_query"])

    def test_commons_search_rejects_off_context_image(self):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return json.dumps({
                    "query": {"pages": {"1": {
                        "title": "File:Random mountain lake.jpg",
                        "imageinfo": [{
                            "thumburl": "https://upload.wikimedia.org/fake/lake.jpg",
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Random_mountain_lake.jpg",
                            "extmetadata": {
                                "ObjectURL": {"value": "https://commons.wikimedia.org/wiki/File:Random_mountain_lake.jpg"},
                                "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                                "Artist": {"value": "Commons photographer"},
                                "ImageDescription": {"value": "Mountain lake landscape"},
                            },
                        }],
                    }}}
                }).encode("utf-8")

        with patch("pmn.media.source_images.urllib.request.urlopen", return_value=FakeResponse()):
            image = select_source_image({"question": "Will a pro-Europe reform candidate win the election?", "category": "Politics"})
        self.assertIsNone(image)

    def test_article_sections_attach_sourced_image_without_generation(self):
        story = {"question": "Fed rate hike in 2026?", "slug": "fed-rate-hike"}
        signal = {
            "question": "Fed rate hike in 2026?",
            "current_probability": 53,
            "previous_probability": 34,
            "delta_points": 19,
            "window": "3d",
            "volume_24h": 1_800_000,
            "source_url": "https://polymarket.com/event/fed-rate-hike-in-2026",
        }
        article = build_article_sections(story, signal, conn=None)
        # OddsQ no longer builds article sections.
        self.assertEqual(article, {})

    def test_manual_owner_image_override_wins_over_source_image(self):
        story = {"slug": "us-iran-nuclear-deal-before-2027", "question": "US-Iran nuclear deal before 2027?"}
        signal = {"market_id": "polymarket:us-iran-nuclear-deal-before-2027"}
        image = apply_manual_image(story, signal)
        self.assertEqual(image["image_provider"], "manual_chatgpt_owner_via_telegram")
        self.assertEqual(image["image_url"], "out/manual-images/us-iran-nuclear-deal-before-2027.png")
        self.assertEqual(image["image_context_basis"], "owner_manual_qa_override")

    def test_story_html_rebases_out_image_paths_for_story_pages(self):
        html = render_story_html({
            "slug": "us-iran-nuclear-deal-before-2027",
            "headline": "US-Iran nuclear deal odds jump",
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
            "image_url": "out/manual-images/us-iran-nuclear-deal-before-2027.png",
            "image_alt": "US-Iran diplomacy market chart",
        })
        self.assertIn('src="../out/manual-images/us-iran-nuclear-deal-before-2027.png"', html)

    def test_story_html_renders_image_attribution(self):
        story = {
            "story_id": "story-fed",
            "signal_id": "sig-fed",
            "market_id": "polymarket:fed",
            "slug": "fed-rate-hike",
            "headline": "Fed rate-hike odds jump from 34% to 53% over 3d",
            "subtitle": "Fed rate hike in 2026 rose from 34% to 53% over the 3d window.",
            "body": "Body",
            "question": "Fed rate hike in 2026?",
            "probability": 53,
            "previous_probability": 34,
            "delta_points": 19,
            "window": "3d",
            "volume_24h": 1_800_000,
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/fed-rate-hike-in-2026",
            **apply_source_image({"question": "Fed rate hike in 2026?"}),
        }
        html = render_story_html(story)
        self.assertIn("memo-image-credit", html)
        self.assertIn("Wikimedia", html)
        self.assertIn("Public domain", html)


class CuratedRegistryIntegrityTests(unittest.TestCase):
    """V23 audit: two curated registry files 404'd on Wikimedia Commons and
    shipped broken hero images on public story pages. The curated registry is
    checked before live search, so dead entries always win. These tests pin
    the registry to verified-live files and provide an opt-in live check."""

    _KNOWN_DEAD = (
        "Federal_Reserve_Board_Building.jpg",
        "Sam_Altman_TechCrunch_Disrupt_San_Francisco_2019_-_Day_2_(48834612831)_(cropped).jpg",
    )

    def test_registry_contains_no_known_dead_files(self):
        from pmn.media.source_images import _IMAGE_REGISTRY

        for keywords, image in _IMAGE_REGISTRY:
            for field in ("url", "source_url", "license_url"):
                for dead in self._KNOWN_DEAD:
                    self.assertNotIn(dead, image[field], (keywords, field))

    def test_registry_entries_are_well_formed(self):
        from pmn.media.source_images import _IMAGE_REGISTRY

        self.assertTrue(_IMAGE_REGISTRY)
        for keywords, image in _IMAGE_REGISTRY:
            self.assertTrue(keywords)
            for field in ("url", "source_url", "license_url"):
                value = image[field]
                self.assertTrue(value.startswith("https://"), (keywords, field, value))
                self.assertNotIn(" ", value, (keywords, field, value))
            self.assertIn("Special:FilePath/", image["url"])
            self.assertTrue(image["alt"], keywords)
            self.assertTrue(image["caption"], keywords)
            self.assertTrue(image["credit"], keywords)
            self.assertTrue(image["license"], keywords)

    def test_fed_story_uses_verified_eccles_building_image(self):
        image = select_source_image({"question": "Fed rate hike by October 2026 Meeting?"})
        self.assertIsNotNone(image)
        self.assertIn("US_Federal_Reserve_Eccles_Building_1937.jpg", image["url"])
        self.assertEqual(image["license"], "Public domain")

    def test_openai_story_uses_verified_altman_image(self):
        image = select_source_image({"question": "Will OpenAI release a new model in 2026?"})
        self.assertIsNotNone(image)
        self.assertIn("Sam_Altman_TechCrunch_SF_2019_Day_2_Oct_3_(cropped).jpg", image["url"])
        self.assertEqual(image["license"], "CC BY 2.0")

    def test_registry_urls_resolve_live(self):
        """Opt-in link-rot sweep: PMN_RUN_NETWORK_TESTS=1 pytest tests/test_source_images.py"""
        import os

        if os.environ.get("PMN_RUN_NETWORK_TESTS") != "1":
            self.skipTest("live Commons validation is opt-in")
        import time
        import urllib.request

        from pmn.media.source_images import _IMAGE_REGISTRY

        seen: set[str] = set()
        for _keywords, image in _IMAGE_REGISTRY:
            url = image["url"]
            if url in seen:
                continue
            seen.add(url)
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "OddsQ/1.0 (https://oddsq.com; editorial-image-validation)"},
            )
            with urllib.request.urlopen(request, timeout=15) as response:
                self.assertEqual(response.status, 200, url)
            time.sleep(2)


if __name__ == "__main__":
    unittest.main()
