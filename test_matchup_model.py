from datetime import datetime, timedelta, timezone
from unittest import TestCase

from matchup_model import evaluate, fit, probabilities, project
from model import grade


class MatchupModelTest(TestCase):
    def test_discrete_probability_push_and_complements(self):
        sample = [i % 21 - 10 for i in range(210)]
        above, push = probabilities(0, sample, 0, 1)
        below, other_push = probabilities(0, sample, 0, -1)
        self.assertAlmostEqual(above+below+push, 1)
        self.assertEqual(push, other_push)
        self.assertEqual(probabilities(0, sample, 0.5, 1)[1], 0)

    def test_symmetric_spread_and_price_at_same_line(self):
        quotes = [{"type":"spread", "side":side, "line":line, "odds":odds, "provider":"Test"}
                  for side,line,odds in (("home",-4.5,-110),("away",4.5,-110),("home",-4.5,-130))]
        team = {"expected_efficiency":105, "tov_pct":18, "forced_tov_pct":18,
                "orb_pct":30, "drb_pct":70, "comparable":[{"margin":-10}]*2}
        inputs = {"home":team, "away":team, "league_efficiency":105, "averages":{"tov_pct":18}}
        p = {"projection":{"home":80,"away":70,"inputs":inputs},"first_half":None}
        game = {"home":{"name":"Home"}, "away":{"name":"Away"}, "market":quotes}
        sample = [i % 21 - 10 for i in range(210)]
        home, expensive, away = evaluate(game,p,{"margin":sample})
        self.assertAlmostEqual(home["probability"]+away["probability"],1)
        self.assertEqual(home["probability"],expensive["probability"])
        self.assertGreater(home["expected_return"],expensive["expected_return"])
        self.assertEqual(home["edge"],5.5)
        self.assertEqual(away["edge"],-5.5)

    def test_underdog_can_fail_even_with_large_points_and_positive_value(self):
        team = {"expected_efficiency":75, "tov_pct":30, "forced_tov_pct":20, "orb_pct":22, "drb_pct":60,
                "comparable":[]}
        inputs = {"home":{**team,"expected_efficiency":115}, "away":team,
                  "league_efficiency":100, "averages":{"tov_pct":18}}
        p = {"projection":{"home":78,"away":65,"inputs":inputs},"first_half":None}
        quote = {"type":"spread", "side":"away", "line":30.5, "odds":-110, "provider":"Test"}
        row, = evaluate({"away":{"name":"Away"},"market":[quote]},p,{"margin":[0]*60})
        self.assertGreater(row["expected_return"],0)
        self.assertIsNone(row["rank"])
        self.assertFalse(row["competitiveness"]["checks"]["scoring"])

    def test_halftime_and_team_total_grades(self):
        final = {"status":"STATUS_FINAL", "home":{"score":80,"half":29},"away":{"score":70,"half":31}}
        self.assertEqual(grade(final,{"type":"half_spread","side":"away","line":0}), "Win")
        self.assertEqual(grade(final,{"type":"half_total","side":"under","line":60}), "Push")
        self.assertEqual(grade(final,{"type":"team_total","team":"away","side":"over","line":70.5}), "Loss")
        self.assertEqual(grade(final,{"type":"moneyline","side":"home","line":0}), "Win")

    def test_projection_ignores_book_prices_and_lines(self):
        now = datetime(2026,12,3,tzinfo=timezone.utc)
        box = {"fgm":25,"fga":55,"fta":18,"ftm":13,"oreb":8,"dreb":20,"three":7,"tov":12}
        games = [{"league":"nba","tip":(now-timedelta(days=i+3)).isoformat(),"status":"STATUS_FINAL",
                  "neutral":False,"source":"https://example.com",
                  "home":{"id":"1","score":80,"half":40,"box":box},
                  "away":{"id":"2","score":68,"half":34,"box":box}} for i in range(6)]
        trained = fit(games,now,"nba")
        fixture = {**games[0],"tip":now.isoformat(),"market":[]}
        self.assertEqual(project(fixture,trained),project({**fixture,"market":[{"line":40,"odds":-250}]},trained))
