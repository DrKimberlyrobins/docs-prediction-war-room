"""Independent possession forecasts and price-aware market evaluation."""
from collections import defaultdict
from datetime import datetime, timedelta
from math import floor, ceil, isfinite
from statistics import mean, pstdev

from model import utc

VERSION = "2.0.0"
FORMULA = ("Scores use opponent-adjusted points per 100 possessions, expected tempo, venue and rest. "
           "First halves use historical scoring shares. Probabilities use prior rolling forecast errors. "
           "Sportsbook quotes enter only after the score forecast is set.")
SIDES = ("home", "away")


def fit(games, cutoff, league):
    duration = 48 if league == "nba" else 40
    observations = defaultdict(list)
    totals = []
    for game in games:
        age = (cutoff - utc(game["tip"])).total_seconds() / 86400
        if age < 0 or game["league"] != league or game["status"] != "STATUS_FINAL":
            continue
        h, a = (game[s].get("box") for s in SIDES)
        if not h or not a or any(game[s].get("score") is None for s in SIDES):
            continue
        possessions = mean(b["fga"] + .44*b["fta"] - b["oreb"] + b["tov"] for b in (h, a))
        if possessions < 35:
            continue
        minutes = duration + 5 * game.get("overtimes", 0)
        pace = possessions * duration / minutes
        for side, other in (SIDES, SIDES[::-1]):
            own, opp = game[side], game[other]
            b, ob = own["box"], opp["box"]
            venue = 0 if game["neutral"] else 1 if side == "home" else -1
            efficiency = 100 * own["score"] / possessions - 2 * venue
            observations[own["id"]].append({
                "opponent": opp["id"], "eff": efficiency, "pace": pace,
                "margin": own["score"] - opp["score"], "score": own["score"],
                "half_share": own["half"] / own["score"] if own.get("half") is not None and own["score"] and minutes == duration else None,
                "tov_pct": 100*b["tov"]/possessions, "forced_tov_pct": 100*ob["tov"]/possessions,
                "orb_pct": 100*b["oreb"]/max(1, b["oreb"]+ob["dreb"]),
                "drb_pct": 100*b["dreb"]/max(1, b["dreb"]+ob["oreb"]),
                "efg_pct": 100*(b["fgm"] + .5*b["three"])/max(1,b["fga"]),
                "ft_pct": 100*b["ftm"]/b["fta"] if b["fta"] else None,
                "venue": venue, "tip": game["tip"], "source": game["source"],
                "venue_id": game.get("venue"), "rotation": own.get("rotation", []),
                "weight": .5 ** (age / 45),
            })
            totals.append(efficiency)
    if not totals:
        return None
    center = mean(totals)
    off = dict.fromkeys(observations, 0)
    defense = off.copy()
    against = defaultdict(list)
    for team, rows in observations.items():
        for row in rows:
            against[row["opponent"]].append((team, row))
    for _ in range(16):
        off = {team: sum(r["weight"]*(r["eff"]-center-defense[r["opponent"]]) for r in rows) /
               (1.25+sum(r["weight"] for r in rows)) for team, rows in observations.items()}
        defense = {team: sum(r["weight"]*(r["eff"]-center-off[opp]) for opp, r in rows) /
                   (1.25+sum(r["weight"] for _,r in rows)) for team, rows in against.items()}
    league_rows = [r for rows in observations.values() for r in rows]
    fields = ("tov_pct", "forced_tov_pct", "orb_pct", "drb_pct", "efg_pct", "ft_pct", "half_share", "pace")
    averages = {field: mean(r[field] for r in league_rows if r[field] is not None)
                for field in fields if any(r[field] is not None for r in league_rows)}
    rating = {}
    for team, rows in observations.items():
        adjusted = [r["eff"]-defense[r["opponent"]] for r in rows]
        profile = {k: round(mean(values), 3) for k in fields
                   if (values := [r[k] for r in rows if r[k] is not None])}
        rating[team] = {**profile, "games": len(rows), "adj_o": center+off[team], "adj_d": center+defense[team],
                        "adj_em": off[team]-defense[team],
                        "sos": mean(off[r["opponent"]]-defense[r["opponent"]] for r in rows),
                        "scoring_sd": pstdev(adjusted), "last_tip": max(r["tip"] for r in rows),
                        "splits": {str(v): round(mean(r["margin"]-off[r["opponent"]]+defense[r["opponent"]]
                                                        for r in rows if r["venue"] == v), 2)
                                   for v in (-1, 0, 1) if any(r["venue"] == v for r in rows)}}
        recent = sorted(rows, key=lambda r:r["tip"], reverse=True)[:5]
        minutes = defaultdict(float)
        for row in recent:
            for player in row["rotation"]:
                minutes[player["player"]] += player["minutes"]/len(recent)
        rating[team]["last_venue"] = recent[0]["venue_id"]
        rating[team]["recent_tips"] = [r["tip"] for r in recent]
        rating[team]["rotation"] = dict(sorted(minutes.items(), key=lambda item: -item[1])[:8])
        rating[team]["opponents"] = [{"id": r["opponent"], "adjusted_margin": round(off[r["opponent"]]-defense[r["opponent"]], 2),
                                       "source": r["source"]} for r in recent]
    qualified = sorted((t for t in rating if rating[t]["games"] >= 4), key=lambda t: (-rating[t]["adj_em"], t))
    for rank, team in enumerate(qualified, 1):
        rating[team]["model_rank"] = rank
    return center, averages, rating, observations


def project(game, fitted):
    if fitted is None:
        return None
    center, averages, ratings, observations = fitted
    h, a = [ratings.get(game[s]["id"]) for s in SIDES]
    if not h or not a or min(h["games"], a["games"]) < 4:
        return None
    pace = (h["pace"] + a["pace"] + averages["pace"]) / 3
    full, half, teams = {}, {}, {}
    for side, other in (SIDES, SIDES[::-1]):
        team, opp = (ratings[game[s]["id"]] for s in (side, other))
        direction = 1 if side == "home" else -1
        rest = (utc(game["tip"]) - utc(team["last_tip"])).total_seconds()/3600
        last_venue = team["last_venue"]
        venue = game.get("venue")
        venue_change = venue != last_venue if venue and last_venue else None
        congestion = sum((utc(game["tip"])-utc(tip)).total_seconds() < 72*3600 for tip in team["recent_tips"])
        fatigue = (.8 if rest < 30 else 0) + (.35 if congestion >= 2 else 0)
        adjustment = (0 if game["neutral"] else 2*direction) - fatigue
        availability = availability_adjustment(game, team, side)
        adjustment -= availability
        # Box-score efficiency already captures shooting and possession outcomes.
        # Use style interactions to model which effects may carry into this matchup.
        turnover_effect = -.15*(team["tov_pct"]-averages["tov_pct"])*(opp["forced_tov_pct"]-averages["forced_tov_pct"])
        rebound_effect = -.04*(team["orb_pct"]-averages["orb_pct"])*(opp["drb_pct"]-averages["drb_pct"])
        ppp = max(55, team["adj_o"] + opp["adj_d"] - center +
                  max(-4, min(4, turnover_effect+rebound_effect)))
        full[side] = round(pace*ppp/100 + adjustment, 2)
        if "half_share" in averages:
            share = (team.get("half_share", averages["half_share"]) + averages["half_share"])/2
            half[side] = round(full[side]*share, 2)
        comparable = [r for r in observations[game[side]["id"]]
                      if abs(ratings[r["opponent"]]["adj_em"] - opp["adj_em"]) <= 8]
        teams[side] = {**team, "published_rank": game[side].get("rank"), "rest_hours": round(rest, 1), "venue_change": venue_change, "games_previous_72h": congestion,
                       "fatigue_points": fatigue, "availability_points": round(availability, 2), "expected_efficiency": round(ppp, 1),
                       "comparable": [{k:r[k] for k in ("opponent", "margin", "eff", "tip", "source")}
                                      for r in sorted(comparable, key=lambda r:r["tip"], reverse=True)[:8]]}
    inputs = {"home": teams["home"], "away": teams["away"], "possessions": round(pace, 2),
              "league_efficiency": round(center, 2), "averages": averages}
    return {"projection": {**full, "inputs": inputs},
            "first_half": {**half, "inputs": inputs} if len(half) == 2 else None}


def retain_training(games, cutoff, central):
    # Historical feeds rarely provide the final-status observation timestamp.
    # Allow a full calendar day after tip before using a retrospective result.
    day = cutoff.astimezone(central).date()
    return [g for g in games if utc(g["tip"]).astimezone(central).date() < day-timedelta(days=1)]


def errors(prediction, final):
    for prefix, field, period in (("", "score", "projection"), ("half_", "half", "first_half")):
        p = prediction.get(period)
        if not p or any(final[s].get(field) is None for s in SIDES):
            continue
        home, away = (final[s][field]-p[s] for s in SIDES)
        yield prefix+"margin", home-away
        yield prefix+"total", home+away
        yield prefix+"team_total", home
        yield prefix+"team_total", away


def calibration(games, league, cutoff, central):
    history = retain_training(games, cutoff, central)
    residuals = defaultdict(list)
    by_day = defaultdict(list)
    for game in history:
        by_day[utc(game["tip"]).astimezone(central).date()].append(game)
    for day, targets in sorted(by_day.items()):
        origin = datetime.combine(day, datetime.min.time(), tzinfo=central)
        trained = fit(retain_training(history, origin, central), origin, league)
        for target in targets:
            p = project(target, trained)
            if p:
                for field, error in errors(p, target):
                    residuals[field].append(error)
                    if field in ("margin", "half_margin"):
                        period = p["first_half" if field.startswith("half") else "projection"]
                        margin = period["home"]-period["away"]
                        if abs(margin) >= (10 if field.startswith("half") else 18):
                            residuals[field+"_large"].append(error if margin >= 0 else -error)
    return residuals


def payout(odds):
    if type(odds) not in (int, float) or not isfinite(odds) or abs(odds) < 100:
        return None
    return odds/100 if odds > 0 else -100/odds


def market_measure(q, p):
    market, side = q["type"], q["side"]
    half = market.startswith("half_")
    kind = market.removeprefix("half_")
    period = p["first_half" if half else "projection"]
    if not period:
        return None
    h, a = (period[s] for s in SIDES)
    if kind in ("spread", "moneyline") and side in SIDES:
        sign = 1 if side == "home" else -1
        return h-a, sign, ("half_" if half else "")+"margin"
    if kind == "total" and side in ("over", "under"):
        return h+a, 1 if side == "over" else -1, ("half_" if half else "")+"total"
    if kind == "team_total" and q.get("team") in SIDES and side in ("over", "under"):
        return period[q["team"]], 1 if side == "over" else -1, ("half_" if half else "")+"team_total"
    return None


def probabilities(center, residuals, threshold, direction):
    if len(residuals) < 50:
        return None
    # Discrete actual scores: give whole-point lines a push interval.
    lower = ceil(threshold)-.5
    upper = floor(threshold)+.5
    higher = sum(center+r > upper for r in residuals)
    lower_count = sum(center+r <= lower for r in residuals)
    pushes = len(residuals)-higher-lower_count
    n = len(residuals)+2
    return (higher+1 if direction == 1 else lower_count+1)/n, pushes/n


def margin_sample(field, center, residuals):
    if abs(center) < (10 if field.startswith("half") else 18):
        return residuals.get(field, [])
    tail = residuals.get(field+"_large", [])
    return tail if center >= 0 else [-r for r in tail]


def competitiveness(side, prediction, residuals):
    home, away = (prediction["projection"][s] for s in SIDES)
    inputs = prediction["projection"]["inputs"]
    team, opp = inputs[side], inputs["home" if side == "away" else "away"]
    avg = inputs["averages"]
    line = 20 if side == "away" else -20
    blowout = probabilities(home-away, margin_sample("margin", home-away, residuals), line, 1 if side == "away" else -1)
    comparable = team["comparable"]
    tests = {
        "scoring": team["expected_efficiency"] >= .90*inputs["league_efficiency"],
        "defense": opp["expected_efficiency"] <= 1.12*inputs["league_efficiency"],
        "turnovers": mean([team["tov_pct"], opp["forced_tov_pct"]]) <= avg["tov_pct"]+2.5,
        "rebounding": team["orb_pct"]+team["drb_pct"] >= opp["orb_pct"]+opp["drb_pct"]-10,
        "comparable": (len(comparable) >= 2 and mean(r["margin"] for r in comparable) > -20),
        "blowout": blowout is not None and blowout[0]+blowout[1] < .5,
    }
    return {"checks": tests, "blowout_probability": sum(blowout) if blowout else None}


def evaluate(game, prediction, residuals):
    candidates = []
    for q in game["market"]:
        profit = payout(q.get("odds"))
        measure = market_measure(q, prediction)
        if profit is None or not measure or not q.get("provider"):
            continue
        center, direction, field = measure
        kind = q["type"].removeprefix("half_")
        side = q["side"]
        line = q["line"]
        threshold = -direction*line if kind == "spread" else line
        sample = (margin_sample(field, center, residuals) if field.endswith("margin")
                  else residuals.get(field, []))
        outcomes = probabilities(center, sample, threshold, direction)
        if outcomes is None:
            continue
        win, push = outcomes
        if kind == "moneyline":
            # Full-game basketball moneylines settle after overtime.
            win, push = win/(1-push), 0
        value = win*profit - (1-win-push)
        name = (f"{game[side]['name']} {line:+g}" if kind == "spread" else
                f"{game[side]['name']} ML" if kind == "moneyline" else
                f"{game[q['team']]['name']} {side.title()} {line:g}" if kind == "team_total" else
                f"{side.title()} {line:g}")
        if q["type"].startswith("half_"):
            name = "1H " + name
        dog = ((kind == "spread" and line > 0) or (kind == "moneyline" and q["odds"] > 0))
        check = competitiveness(side, prediction, residuals) if dog else None
        flags = [key for key, ok in check["checks"].items() if not ok] if check else []
        if value <= 0:
            flags.append("No positive expected return at the recorded price")
        candidates.append({**q, "name": name, "edge": round(direction*(center-threshold), 2),
                           "probability": win, "push_probability": push, "expected_return": value,
                           "break_even": 1/(1+profit), "rank": value if not flags else None,
                           "validation": {"n": len(sample)}, "competitiveness": check,
                           "flags": flags})
    return sorted(candidates, key=lambda row: (row["rank"] is None, -row["expected_return"], row["name"]))


def availability_adjustment(game, team, side, scale=1):
    """Conservative scoring adjustment based on minutes and reported availability."""
    research = game.get("research", {})
    entries = research.get("availability", {}).get(game[side]["id"], [])
    missing = sum(team["rotation"].get(row.get("player"), 0) *
                  {"Out": 1, "Doubtful": .75, "Questionable": .4}.get(row.get("status"), 0)
                  for row in entries)
    return scale * min(3, missing/12)
