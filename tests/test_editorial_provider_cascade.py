from __future__ import annotations

import json
import sqlite3
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

from pmn.reporter.editorial_cache import mark_editorial_cycle_status
from pmn.reporter.hermes_engine import EditorialProvider, HermesWriter
from scripts.production_cycle import editorial_coverage_passed


def _iso(offset_hours: float = 0) -> str:
    value = datetime.now(timezone.utc) + timedelta(hours=offset_hours)
    return value.isoformat().replace("+00:00", "Z")


def _packet(signal_id: str = "signal-1", **changes):
    signal = {
        "signal_id": signal_id,
        "market_id": f"polymarket:{signal_id}",
        "source": "Polymarket",
        "question": "Will Candidate Alpha win the national election?",
        "slug": signal_id,
        "url": f"https://polymarket.com/event/{signal_id}",
        "condition_id": f"condition-{signal_id}",
        "yes_token_id": f"yes-{signal_id}",
        "event_id": f"event-{signal_id}",
        "event_slug": f"event-{signal_id}",
        "window": "6h",
        "current_probability": 60.0,
        "previous_probability": 50.0,
        "delta_points": 10.0,
        "volume_window": 500_000.0,
        "volume_24h": 700_000.0,
        "liquidity": 100_000.0,
        "market_end_date": "2099-12-31T23:59:59Z",
        "active": True,
        "closed": False,
        "archived": False,
        "accepting_orders": True,
        "acceptingOrders": True,
        "status": "active",
        "evidence_observed_at": _iso(),
        "section_assignment": "6h",
        "trigger_type": "belief_shift",
    }
    signal.update(changes)
    movement = {
        "window": signal["window"],
        "current_probability": signal["current_probability"],
        "previous_probability": signal["previous_probability"],
        "delta_points": signal["delta_points"],
        "volume_window": signal["volume_window"],
        "volume_24h": signal["volume_24h"],
        "liquidity": signal["liquidity"],
        "evidence_observed_at": signal["evidence_observed_at"],
    }
    return {
        "market": {
            "id": signal["market_id"],
            "source": signal["source"],
            "question": signal["question"],
            "slug": signal["slug"],
            "url": signal["url"],
            "condition_id": signal["condition_id"],
            "yes_token_id": signal["yes_token_id"],
            "market_end_date": signal["market_end_date"],
            "active": signal["active"],
            "closed": signal["closed"],
            "archived": signal["archived"],
            "accepting_orders": signal["accepting_orders"],
        },
        "event": {
            "id": signal["event_id"],
            "slug": signal["event_slug"],
            "title": "National election winner",
            "branch_market_id": signal["market_id"],
            "branch_question": signal["question"],
            "related_branches": [],
        },
        "movement": movement,
        "probability": {
            "current": signal["current_probability"],
            "previous_24h": signal["previous_probability"],
            "delta_24h": signal["delta_points"],
        },
        "attention": {
            "volume_24h": signal["volume_24h"],
            "liquidity": signal["liquidity"],
        },
        "signal": {"trigger_type": "belief_shift"},
        "writing_constraints": {},
        "_raw_signal": signal,
    }


def _response(prompt: str, label: str = "Candidate Alpha") -> str:
    payload = json.loads(prompt)
    stories = []
    for candidate in payload.get("candidates") or []:
        stories.append({
            "signal_id": candidate["signal_id"],
            "headline": f"{label} election probability climbs over the verified six-hour window",
            "cardHeadline": f"{label} election probability climbs over the six-hour window",
            "tickerLabel": f"{label} election probability climbs",
            "subtitle": "Polymarket moved from 50% to 60% over 6h, a 10 percentage-point increase.",
            "body": "The 6h volume was $500K and displayed liquidity was $100K. Market prices are not a guaranteed outcome.",
            "caveat": "Market prices are not certainty.",
        })
    return json.dumps({"stories": stories})


class EditorialProviderCascadeTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row

    def tearDown(self):
        self.conn.close()

    def _writer(self, primary, fallback=None, cycle="cycle-a"):
        providers = [EditorialProvider("kimi-coding", "kimi-k2.7-code", "kimi_primary", primary)]
        if fallback is not None:
            providers.append(EditorialProvider("openai-codex", "gpt-5.6-luna", "luna_fallback", fallback))
        return HermesWriter(providers=providers, ai_log_conn=self.conn, cycle_id=cycle)

    def test_kimi_success_does_not_call_luna(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(prompt):
            calls["kimi"] += 1
            return _response(prompt)

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        report = self._writer(kimi, luna).prepare_batch([_packet()])
        self.assertEqual(calls, {"kimi": 1, "luna": 0})
        self.assertEqual(report["provenance_counts"]["kimi_primary"], 1)

    def test_kimi_403_opens_circuit_and_switches_to_luna(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(_prompt):
            calls["kimi"] += 1
            raise RuntimeError("HTTP 403: usage limit has been reached")

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        packets = [_packet(f"signal-{index}") for index in range(30)]
        writer = self._writer(kimi, luna)
        writer.batch_max_prompt_bytes = 16 * 1024
        report = writer.prepare_batch(packets)
        # Quota exhaustion is retried (2 attempts) before the circuit opens.
        self.assertEqual(calls["kimi"], 2)
        self.assertTrue(report["providers"]["kimi_primary"]["circuit_open"])
        self.assertEqual(report["covered"], len(packets))
        self.assertEqual(report["provenance_counts"]["luna_fallback"], len(packets))

    def test_kimi_timeout_switches_to_luna(self):
        def kimi(_prompt):
            raise subprocess.TimeoutExpired("hermes", 30)

        report = self._writer(kimi, lambda prompt: _response(prompt, "Luna")).prepare_batch([_packet()])
        self.assertEqual(report["providers"]["kimi_primary"]["circuit_reason"], "bounded_timeout")
        self.assertEqual(report["provenance_counts"]["luna_fallback"], 1)

    def test_second_provider_receives_primary_rejection_feedback(self):
        fallback_prompts = []

        def primary(_prompt):
            return '{"stories":[]}'

        def fallback(prompt):
            fallback_prompts.append(json.loads(prompt))
            return _response(prompt, "Luna")

        report = self._writer(primary, fallback).prepare_batch([_packet()])
        self.assertEqual(report["provenance_counts"]["luna_fallback"], 1)
        self.assertEqual(len(fallback_prompts), 1)
        feedback = fallback_prompts[0]["candidates"][0]["repair_feedback"]
        self.assertTrue(any("missing_batch_row" in item for item in feedback))

    def test_missing_fallback_row_is_retried_as_single_story(self):
        fallback_calls = []

        def primary(_prompt):
            return '{"stories":[]}'

        def fallback(prompt):
            fallback_calls.append(json.loads(prompt))
            if len(fallback_calls) == 1:
                return '{"stories":[]}'
            return _response(prompt, "Luna")

        report = self._writer(primary, fallback).prepare_batch([_packet()])
        self.assertEqual(len(fallback_calls), 2)
        self.assertEqual(report["deterministic_raw"], 0)
        self.assertEqual(report["provenance_counts"]["luna_fallback"], 1)
        self.assertIn(
            "single_story_rescue_attempt_1",
            fallback_calls[1]["candidates"][0]["repair_feedback"],
        )

    def test_nonzero_hermes_cli_exit_opens_cycle_circuit(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(_prompt):
            calls["kimi"] += 1
            raise RuntimeError("Hermes CLI call failed")

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        packets = [_packet(f"signal-{index}") for index in range(30)]
        writer = self._writer(kimi, luna)
        writer.batch_max_prompt_bytes = 16 * 1024
        report = writer.prepare_batch(packets)

        # The failing chunk is retried (default 2 attempts) before the circuit
        # opens, so the whole edition is not sacrificed to one transient error.
        self.assertEqual(calls["kimi"], 2)
        self.assertTrue(report["providers"]["kimi_primary"]["circuit_open"])
        self.assertEqual(report["providers"]["kimi_primary"]["circuit_reason"], "provider_unavailable")
        self.assertEqual(report["provenance_counts"]["luna_fallback"], len(packets))

    def test_transient_kimi_error_recovers_without_circuit(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(prompt):
            calls["kimi"] += 1
            if calls["kimi"] == 1:
                raise RuntimeError("Hermes CLI call failed")
            return _response(prompt, "Kimi")

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        packets = [_packet(f"signal-{index}") for index in range(3)]
        writer = self._writer(kimi, luna)
        writer.batch_max_prompt_bytes = 16 * 1024
        report = writer.prepare_batch(packets)

        # First attempt fails, the bounded retry succeeds, and no fallback tier
        # or circuit opening is needed.
        self.assertEqual(calls["kimi"], 2)
        self.assertEqual(calls["luna"], 0)
        self.assertFalse(report["providers"]["kimi_primary"]["circuit_open"])
        self.assertEqual(report["provenance_counts"]["kimi_primary"], len(packets))

    def test_unclassified_provider_exception_opens_cycle_circuit(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(_prompt):
            calls["kimi"] += 1
            raise RuntimeError("opaque provider bridge failure")

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        packets = [_packet(str(index)) for index in range(12)]
        writer = self._writer(kimi, luna)
        writer.batch_max_candidates = 2
        writer.batch_max_prompt_bytes = 16 * 1024
        report = writer.prepare_batch(packets)

        # The first chunk is retried (2 attempts) before the circuit opens.
        self.assertEqual(calls["kimi"], 2)
        self.assertTrue(report["providers"]["kimi_primary"]["circuit_open"])
        self.assertEqual(report["providers"]["kimi_primary"]["circuit_reason"], "provider_error")
        self.assertEqual(report["provenance_counts"]["luna_fallback"], len(packets))

    def test_provider_error_envelope_opens_cycle_circuit(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(_prompt):
            calls["kimi"] += 1
            return json.dumps({
                "error": {
                    "message": "Your authentication token has been invalidated.",
                    "code": "token_invalidated",
                }
            })

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        packets = [_packet(f"signal-{index}") for index in range(30)]
        writer = self._writer(kimi, luna)
        writer.batch_max_prompt_bytes = 16 * 1024
        report = writer.prepare_batch(packets)

        self.assertEqual(calls["kimi"], 1)
        self.assertTrue(report["providers"]["kimi_primary"]["circuit_open"])
        self.assertEqual(report["providers"]["kimi_primary"]["circuit_reason"], "authentication_failed")
        self.assertEqual(report["provenance_counts"]["luna_fallback"], len(packets))

    def test_malformed_provider_response_opens_cycle_circuit(self):
        calls = {"kimi": 0, "luna": 0}

        def kimi(_prompt):
            calls["kimi"] += 1
            return "provider failed without a JSON payload"

        def luna(prompt):
            calls["luna"] += 1
            return _response(prompt, "Luna")

        packets = [_packet(f"signal-{index}") for index in range(30)]
        writer = self._writer(kimi, luna)
        writer.batch_max_prompt_bytes = 16 * 1024
        report = writer.prepare_batch(packets)

        self.assertEqual(calls["kimi"], 1)
        self.assertTrue(report["providers"]["kimi_primary"]["circuit_open"])
        self.assertEqual(report["providers"]["kimi_primary"]["circuit_reason"], "invalid_provider_response")
        self.assertEqual(report["provenance_counts"]["luna_fallback"], len(packets))

    def test_luna_failure_uses_factual_raw_copy(self):
        def unavailable(_prompt):
            raise RuntimeError("HTTP 403 quota exhausted")

        writer = self._writer(unavailable, unavailable)
        packet = _packet()
        report = writer.prepare_batch([packet])
        story = writer.write(packet).to_dict()
        self.assertEqual(report["covered"], 1)
        self.assertEqual(story["writer_tier"], "deterministic_raw")
        self.assertTrue(story["raw_factual_only"])
        combined = f"{story['headline']} {story['subtitle']} {story['body']}".lower()
        self.assertNotIn("because", combined)
        self.assertNotIn("caused by", combined)

    def test_partial_kimi_response_is_completed_by_luna(self):
        def kimi(prompt):
            payload = json.loads(prompt)
            payload["candidates"] = payload["candidates"][:1]
            return _response(json.dumps(payload), "Kimi")

        packets = [_packet("signal-a"), _packet("signal-b")]
        report = self._writer(kimi, lambda prompt: _response(prompt, "Luna")).prepare_batch(packets)
        self.assertEqual(report["covered"], 2)
        self.assertEqual(report["provenance_counts"]["kimi_primary"], 1)
        self.assertEqual(report["provenance_counts"]["luna_fallback"], 1)

    def test_approved_fingerprint_reuse_avoids_ai_call(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="cycle-approved")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "cycle-approved", "approved_edition")
        self.conn.commit()

        calls = []
        cached_writer = self._writer(lambda prompt: calls.append(prompt) or _response(prompt), cycle="next")
        report = cached_writer.prepare_batch([packet])
        self.assertEqual(calls, [])
        self.assertEqual(report["cache"]["hits"], 1)
        self.assertTrue(cached_writer.write(packet).get("writer_reused"))

    def test_prompt_version_change_invalidates_cache_without_judge(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="old-contract")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "old-contract", "approved_edition")
        row = self.conn.execute(
            "SELECT evidence_fingerprint, story_json FROM editorial_cache"
        ).fetchone()
        cached_story = json.loads(row["story_json"])
        cached_story["editorial_prompt_version"] = "oddsq-v5-window-story-old"
        self.conn.execute(
            "UPDATE editorial_cache SET story_json = ? WHERE evidence_fingerprint = ?",
            (json.dumps(cached_story), row["evidence_fingerprint"]),
        )
        self.conn.commit()

        calls = []
        current = self._writer(
            lambda prompt: calls.append(prompt) or _response(prompt),
            cycle="new-contract",
        )
        report = current.prepare_batch([packet])

        self.assertEqual(len(calls), 1)
        self.assertEqual(report["cache"]["hits"], 0)

    def test_failed_cycle_demotes_previously_approved_cache_rows(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="failed-after-approval")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "failed-after-approval", "approved_edition")
        changed = mark_editorial_cycle_status(
            self.conn,
            "failed-after-approval",
            "rejected_cycle_recovery_candidate",
            from_statuses=("cycle_candidate", "approved_edition"),
        )
        self.conn.commit()

        self.assertEqual(changed, 1)
        status = self.conn.execute(
            "SELECT source_status FROM editorial_cache WHERE source_cycle_id = ?",
            ("failed-after-approval",),
        ).fetchone()[0]
        self.assertEqual(status, "rejected_cycle_recovery_candidate")

    def test_changed_evidence_invalidates_cached_copy(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="cycle-approved")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "cycle-approved", "approved_edition")
        self.conn.commit()

        changed = _packet(current_probability=62.0, previous_probability=50.0, delta_points=12.0)
        calls = []
        next_writer = self._writer(
            lambda prompt: calls.append(prompt)
            or _response(prompt).replace("50% to 60%", "50% to 62%").replace(
                "10 percentage-point", "12 percentage-point"
            ),
            cycle="next",
        )
        report = next_writer.prepare_batch([changed])
        self.assertEqual(len(calls), 1)
        self.assertEqual(report["cache"]["hits"], 0)
        self.assertGreaterEqual(report["cache"]["stale_candidates"], 1)

    def test_immaterial_evidence_change_reuses_approved_copy(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="cycle-approved")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "cycle-approved", "approved_edition")
        self.conn.commit()

        changed = _packet(
            current_probability=60.4,
            previous_probability=50.2,
            delta_points=10.2,
            volume_window=515_000.0,
            liquidity=105_000.0,
        )
        calls = []
        next_writer = self._writer(lambda prompt: calls.append(prompt) or _response(prompt), cycle="next")
        report = next_writer.prepare_batch([changed])

        self.assertEqual(calls, [])
        self.assertEqual(report["cache"]["hits"], 1)
        self.assertEqual(report["cache"]["material_hits"], 1)
        self.assertTrue(next_writer.write(changed).get("writer_reused"))

    def test_immaterial_money_change_within_hourly_noise_reuses_copy(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="cycle-approved")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "cycle-approved", "approved_edition")
        self.conn.commit()

        changed = _packet(volume_window=625_000.0, liquidity=125_000.0)
        calls = []
        next_writer = self._writer(lambda prompt: calls.append(prompt) or _response(prompt), cycle="next")
        report = next_writer.prepare_batch([changed])

        self.assertEqual(calls, [])
        self.assertEqual(report["cache"]["material_hits"], 1)

    def test_sibling_volume_churn_does_not_invalidate_editorial_phrasing(self):
        packet = _packet()
        packet["event"] = {
            "id": "event-1",
            "slug": "event-1",
            "related_branches": [{
                "market_id": "sibling-1",
                "question": "Will the sibling outcome happen?",
                "probability": 45.0,
                "volume_24h": 100_000.0,
                "native_changes": {"24h": 2.0},
            }],
        }
        writer = self._writer(lambda prompt: _response(prompt), cycle="cycle-approved")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "cycle-approved", "approved_edition")
        self.conn.commit()

        changed = json.loads(json.dumps(packet))
        changed["event"]["related_branches"][0]["volume_24h"] = 300_000.0
        calls = []
        next_writer = self._writer(lambda prompt: calls.append(prompt) or _response(prompt), cycle="next")
        report = next_writer.prepare_batch([changed])

        self.assertEqual(calls, [])
        self.assertEqual(report["cache"]["material_hits"], 1)

    def test_expired_market_never_reuses_cached_copy(self):
        packet = _packet()
        writer = self._writer(lambda prompt: _response(prompt), cycle="cycle-approved")
        writer.prepare_batch([packet])
        mark_editorial_cycle_status(self.conn, "cycle-approved", "approved_edition")
        self.conn.commit()

        expired = _packet(market_end_date="2020-01-01T00:00:00Z")
        report = HermesWriter(ai_log_conn=self.conn, cycle_id="next").prepare_batch([expired])
        self.assertEqual(report["cache"]["hits"], 0)

    def test_rejected_cycle_recovery_requires_newer_observation(self):
        generated_at = _iso(-1)
        stale = _packet(evidence_observed_at=_iso(-2))
        source = HermesWriter(ai_log_conn=self.conn, cycle_id="rejected")
        output = json.loads(_response(json.dumps({"candidates": [{"signal_id": "signal-1"}]})))["stories"][0]
        accepted, _ = source.import_recovered_output(
            stale,
            output,
            provider="kimi-coding",
            model="kimi-k2.7-code",
            generated_at=generated_at,
            source_cycle_id="rejected",
        )
        self.assertTrue(accepted)
        stale_report = HermesWriter(ai_log_conn=self.conn, cycle_id="next").prepare_batch([stale])
        self.assertEqual(stale_report["cache"]["hits"], 0)

        fresh = _packet(evidence_observed_at=_iso())
        fresh_writer = HermesWriter(ai_log_conn=self.conn, cycle_id="next-fresh")
        fresh_report = fresh_writer.prepare_batch([fresh])
        self.assertEqual(fresh_report["cache"]["hits"], 1)
        self.assertEqual(fresh_report["recovered_kimi"], 1)

    def test_budget_forced_raw_never_calls_provider(self):
        calls = []
        packet = _packet()
        packet["_force_deterministic_raw"] = True
        writer = self._writer(lambda prompt: calls.append(prompt) or _response(prompt))
        report = writer.prepare_batch([packet])
        self.assertEqual(calls, [])
        self.assertEqual(report["budget_forced_raw"], 1)
        self.assertEqual(writer.write(packet).get("writer_tier"), "deterministic_raw")

    def test_launch_gate_rejects_unomitted_deterministic_coverage(self):
        ok, reason = editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "provider_cascade",
                "batch_write": {
                    "requested": 4,
                    "covered": 4,
                    "provenance_counts": {
                        "kimi_primary": 1,
                        "luna_fallback": 2,
                        "deterministic_raw": 1,
                    },
                    "public_omitted": 0,
                    "public_provider_backed": 3,
                    "public_deterministic_raw": 0,
                },
                "provider_stories_published": 3,
                "deterministic_stories_published": 0,
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_rejected_copy_not_fully_omitted")

    def test_provider_failure_does_not_hide_incomplete_coverage(self):
        ok, reason = editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "provider_cascade",
                "batch_write": {
                    "requested": 3,
                    "covered": 2,
                    "provenance_counts": {"luna_fallback": 2},
                },
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_candidates_not_fully_covered")


if __name__ == "__main__":
    unittest.main()
