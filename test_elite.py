from datetime import datetime, timedelta, timezone
import unittest

from elite import QUOTE, WEIGHTS, assess, update
from elite_backtest import replay


class EliteTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 30, 21, tzinfo=timezone.utc)
        self.tip = self.now + timedelta(hours=1)
        self.pick = {"type": "spread", "side": "away", "line": 5.5,
                     "odds": -110, "provider": "Test market", "edge": 2, "name": "Away +5.5"}
        self.forecast = {"game_id": "m-1", "league": "mens-college-basketball",
                         "pick": self.pick, "captured": self.now.isoformat(),
                         "tip": self.tip.isoformat(), "digest": "fixture"}
        self.review = {"captured": self.now.isoformat(), "forecast_digest": "fixture",
                       "quote": {k: self.pick.get(k) for k in QUOTE},
                       "evidence": {k: {"points": p, "status": "supports", "as_of": self.now.isoformat(),
                                        "sources": ["https://example.com"], "finding": "Fixture evidence"}
                                    for k, p in WEIGHTS.items()}}

    def test_tiers_and_required_categories(self):
        self.assertEqual(assess(self.forecast, self.review, self.now)["tier"], "Elite")
        self.review["evidence"].pop("Rest, travel and venue")
        self.review["evidence"].pop("Rebounding and ball security")
        self.assertEqual(assess(self.forecast, self.review, self.now)["tier"], "Strong")
        self.review["evidence"].pop("Tempo and matchup")
        self.assertEqual(assess(self.forecast, self.review, self.now)["tier"], "Unqualified")

    def test_rejects_posttip_review_and_changed_quote(self):
        self.assertEqual(assess(self.forecast, self.review, self.tip)["tier"], "Unqualified")
        self.review["quote"]["line"] += 1
        self.assertEqual(assess(self.forecast, self.review, self.now)["score"], 0)

    def test_receipts_are_frozen_capped_and_graded(self):
        games, reviews, saved = [], {}, {}
        for i in range(11):
            key = f"game-{i:02d}"
            game = {"id": key, "league": self.forecast["league"], "tip": self.tip.isoformat(),
                    "day": "2026-11-30", "status": "STATUS_SCHEDULED", "time_valid": True,
                    "home": {"id": "1", "name": "Home"}, "away": {"id": "2", "name": "Away"},
                    "source": "https://example.com", "neutral": False,
                    "market": [self.pick], "forecast": self.forecast}
            games.append(game)
            reviews[key] = self.review
        live = update(games, self.now, games[0]["day"], {}, {}, reviews, saved)
        self.assertEqual(len(live["receipts"]), 10)
        self.assertEqual(len(live["scan"]), 11)
        lost = {"status": "STATUS_FINAL", "home": {"score": 80}, "away": {"score": 70}}
        graded = update([], self.tip, "2026-12-01", {}, {"game-00": lost}, {}, saved)
        self.assertEqual(graded["receipts"][0]["grade"], "Loss")
        self.assertEqual(graded["receipts"][0]["pick"]["line"], 5.5)
        self.assertNotIn("grade", saved["game-00"])

    def test_backtest_uses_archived_evidence_only(self):
        final = {"status": "STATUS_FINAL", "home": {"score": 80}, "away": {"score": 78}}
        blocked = replay([self.forecast], {}, {"m-1": final})
        self.assertFalse(blocked["qualified"])
        valid = replay([self.forecast], {"2026-11-30": {"m-1": self.review}}, {"m-1": final})
        self.assertEqual(valid["qualified"]["Elite"]["Win"], 1)
