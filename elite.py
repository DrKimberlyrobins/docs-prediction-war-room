"""Versioned ELITE 10 evidence review for the existing market selections."""
from collections import defaultdict
from math import isfinite
from statistics import mean, pstdev
from urllib.parse import urlsplit

from feeds import CENTRAL
from model import grade, utc
from matchup_model import market_measure

VERSION = "elite-1"
WEIGHTS = {
    "Verified current statistical data": 15,
    "Comparable opponents": 15,
    "Adjusted offensive efficiency": 10,
    "Adjusted defensive efficiency": 10,
    "Availability and rotation": 10,
    "Scoring consistency": 10,
    "Rebounding and ball security": 10,
    "Tempo and matchup": 5,
    "Rest, travel and venue": 5,
    "Independent projection agreement": 10,
}
CURRENT, COMPARABLE, OFFENSE, DEFENSE, AVAILABILITY, CONSISTENCY, POSSESSION, TEMPO, REST, INDEPENDENT = WEIGHTS
REQUIRED = (CURRENT, COMPARABLE, OFFENSE, DEFENSE, AVAILABILITY, CONSISTENCY, TEMPO, INDEPENDENT)
QUOTE = ("type", "side", "line", "odds", "provider", "team")


def clock(value):
    try:
        time = utc(value)
        return time if time.utcoffset() is not None else None
    except (AttributeError, ValueError, TypeError):
        return None


def source(url):
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username
    except (AttributeError, ValueError, TypeError):
        return False


def number(value):
    return type(value) in (int, float) and isfinite(value)


def verified_pick(pick):
    if not pick or not all(number(pick.get(k)) for k in ("line", "odds", "edge")):
        return False
    sides = {"spread": ("home", "away"), "moneyline": ("home", "away"),
             "total": ("over", "under"), "team_total": ("over", "under"),
             "half_spread": ("home", "away"), "half_total": ("over", "under")}
    return (pick.get("side") in sides.get(pick.get("type"), ())
            and (pick.get("type") != "team_total" or pick.get("team") in ("home", "away"))
            and bool(pick.get("provider")) and abs(pick["odds"]) >= 100
            and (pick["rank"] is not None if "expected_return" in pick else pick["edge"] > 0))


def assess(forecast, review, observed):
    """Score contemporaneous, source-attributed review items for one exact quote."""
    pick = forecast.get("pick")
    tip, captured = clock(forecast.get("tip")), clock(forecast.get("captured"))
    valid = tip and captured and captured <= observed < tip and verified_pick(pick)
    matching = review and valid and review.get("forecast_digest") == forecast.get("digest") and all(
        review.get("quote", {}).get(key) == pick.get(key) for key in QUOTE)
    reviewed = clock(review.get("captured")) if matching else None
    evidence = {}
    if reviewed and captured <= reviewed <= observed:
        for category, maximum in WEIGHTS.items():
            item = review.get("evidence", {}).get(category, {})
            timestamp = clock(item.get("as_of"))
            points = item.get("points")
            urls = item.get("sources") or []
            if (timestamp and timestamp <= reviewed and str(item.get("finding") or "").strip()
                    and isinstance(urls, list) and urls and all(source(url) for url in urls)
                    and type(points) is int and 0 <= points <= maximum
                    and item.get("status") in ("supports", "mixed", "opposes", "unresolved")
                    and (item["status"] in ("supports", "mixed") or points == 0)):
                evidence[category] = item
    score = sum(item["points"] for item in evidence.values())
    missing = [category for category in WEIGHTS if category not in evidence]
    flags = []
    if not valid:
        flags.append("No verified pregame market selection with positive model edge")
    if any(item["status"] in ("opposes", "unresolved") for item in evidence.values()):
        flags.append("Conflicting or unresolved evidence")
    if any(evidence.get(category, {}).get("status") != "supports" for category in REQUIRED):
        flags.append("Mandatory two-team evidence incomplete")
    tier = ("Unqualified" if not valid or not evidence else
            "Unqualified" if flags and score >= 80 else
            "Elite" if score >= 90 else "Strong" if score >= 80 else
            "Moderate" if score >= 65 else "Weak" if score >= 50 else "Unqualified")
    return {"score": score, "tier": tier, "missing": missing, "flags": flags, "evidence": evidence}



def automated_review(forecast, pick):
    inputs = forecast["projection"]["inputs"]
    teams = [inputs[side] for side in ("home", "away")]
    research = forecast.get("research") or {}
    url = forecast["source"]
    sources = list(dict.fromkeys([url, *(g["source"] for team in teams for g in team["opponents"])]))
    entries = {}

    def add(category, supported, finding, urls=sources):
        entries[category] = {"as_of": forecast["captured"], "sources": urls,
                             "finding": finding, "points": WEIGHTS[category] if supported else 0,
                             "status": "supports" if supported else "mixed"}

    add(CURRENT, all(t["games"] >= 6 for t in teams), "Current-season verified box scores for both teams")
    add(COMPARABLE, all(len(t["comparable"]) >= 2 for t in teams), "Comparable opponent results by adjusted net efficiency")
    add(OFFENSE, all(number(t["adj_o"]) for t in teams), "Opponent-adjusted offensive efficiency evaluated for both teams")
    add(DEFENSE, all(number(t["adj_d"]) for t in teams), "Opponent-adjusted defensive efficiency evaluated for both teams")
    injury = forecast.get("injuries") or {}
    injury_entries = injury.get("entries", [])
    positions = {row.get("team") for row in injury_entries if row.get("team")}
    reports_complete = len(positions) == 2 and all(row.get("status") != "NOT YET SUBMITTED" for row in injury_entries)
    confirmed = reports_complete and not any(row.get("status") in ("Questionable", "Doubtful") for row in injury_entries)
    add(AVAILABILITY, confirmed and all(t["rotation"] for t in teams),
        "Official report status and recent minutes for both rotations" if confirmed else "Complete two-team availability is unverified",
        [injury["url"]] if injury.get("url") else sources)
    add(CONSISTENCY, all(t["scoring_sd"] <= 20 and t["games"] >= 6 for t in teams),
        "Opponent-adjusted scoring dispersion across current-season games")
    add(POSSESSION, all(all(number(t.get(k)) for k in ("tov_pct", "orb_pct", "drb_pct")) for t in teams),
        "Turnover rate and both rebounding rates from verified box scores")
    add(TEMPO, all(t["games"] >= 6 for t in teams), "Possessions estimated from attempts, rebounds and turnovers")
    add(REST, False, "Rest and venue are tracked. Travel distance is unverified.")
    alt = market_measure(pick, forecast.get("crosscheck", {})) if forecast.get("crosscheck") else None
    # The two algorithms share outcomes. Spreads/totals still require an external
    # market-specific projection before this category can support qualification.
    predictor = research.get("predictor", {})
    team_ids = forecast.get("team_ids", {})
    predicted = predictor.get(pick["side"] + "Team", {})
    try:
        espn = float(predicted["gameProjection"])/100 if str(predicted["id"]) == team_ids[pick["side"]] else None
    except (KeyError, TypeError, ValueError):
        espn = None
    agrees = (pick["type"] == "moneyline" and espn is not None and
              pick["break_even"] < espn <= 1 and alt and alt[0]*alt[1] > 0)
    add(INDEPENDENT, agrees, "ESPN win probability and a separate scoring model support the price"
        if agrees else "Independent support at this market and price is unverified",
        [research["source"]] if research.get("source") else sources)
    return {"forecast_digest": forecast["digest"], "quote": {key: pick.get(key) for key in QUOTE},
            "captured": forecast["captured"], "evidence": entries}

def results_index(games, observed):
    index = defaultdict(list)
    for game in games.values():
        if (game["status"] == "STATUS_FINAL" and utc(game["tip"]) < observed
                and all(number(game[s].get("score")) for s in ("home", "away"))):
            for side in ("home", "away"):
                index[game["league"], game[side]["id"]].append(game)
    return index


def team_form(game, index, cutoff):
    form = {}
    for side, opponent in (("home", "away"), ("away", "home")):
        team = game[side]["id"]
        history = sorted(index[game["league"], team], key=lambda g: g["tip"], reverse=True)
        sample = []
        for past in history:
            if utc(past["tip"]) >= cutoff:
                continue
            own, other = (side, opponent) if past[side]["id"] == team else (opponent, side)
            sample.append({"opponent_id": past[other]["id"], "opponent": past[other]["name"],
                           "scored": past[own]["score"], "allowed": past[other]["score"],
                           "tip": past["tip"], "source": past["source"]})
            if len(sample) == 8:
                break
        form[side] = {"games": sample}
        if sample:
            scores = [r["scored"] for r in sample]
            form[side].update(scored=round(mean(scores), 1),
                              allowed=round(mean(r["allowed"] for r in sample), 1),
                              scoring_sd=round(pstdev(scores), 1) if len(scores) > 1 else None,
                              calendar_days_since_last=(utc(game["tip"]).astimezone(CENTRAL).date() -
                                  utc(sample[0]["tip"]).astimezone(CENTRAL).date()).days)
    common = {g["opponent_id"]: g["opponent"] for g in form["home"]["games"]}
    form["common_opponents"] = sorted({common[g["opponent_id"]] for g in form["away"]["games"]
                                       if g["opponent_id"] in common})
    return form


def update(games, observed, today, all_games, finals, reviews, saved):
    """Freeze up to ten selections per Central slate and grade against their saved lines."""
    index = results_index(all_games, observed)
    rows = []
    for game in games:
        forecast = game.get("forecast", {})
        eligible = (game["status"] == "STATUS_SCHEDULED" and game["time_valid"]
                    and observed < utc(game["tip"]))
        pick = forecast.get("pick")
        candidate_reviews = []
        if eligible and forecast.get("version") == "2.0.0" and forecast.get("tip") == game["tip"]:
            for candidate in forecast.get("candidates", []):
                if not verified_pick(candidate) or not any(
                        all(q.get(k) == candidate.get(k) for k in QUOTE) for q in game["market"]):
                    continue
                selected = {**forecast, "pick": candidate}
                review = reviews.get(game["id"])
                automated = assess(selected, automated_review(selected, candidate), observed)
                manual = assess(selected, review, observed)
                best = max((automated, manual), key=lambda a: (a["tier"] in ("Elite", "Strong"), a["score"]))
                candidate_reviews.append((candidate, best))
        current_quote = verified_pick(pick) and any(
            all(q.get(key) == pick.get(key) for key in QUOTE) for q in game["market"])
        assessment = assess(forecast if eligible and current_quote and forecast.get("tip") == game["tip"] else {},
                            reviews.get(game["id"]), observed)
        if candidate_reviews:
            pick, assessment = max(candidate_reviews, key=lambda row: (
                row[1]["tier"] in ("Elite", "Strong"), row[0]["expected_return"], row[1]["score"]))
        row = {"id": game["id"], "league": game["league"], "day": game["day"],
               "tip": game["tip"], "home": game["home"]["name"], "away": game["away"]["name"],
               "status": game["status"], "source": game["source"], "eligible": eligible,
               "form": team_form(game, index, min(observed, utc(game["tip"]))) if eligible else None,
               "venue": "Neutral" if game["neutral"] else "Home court",
               "pick": pick, "projection": forecast.get("projection"),
               "injuries": forecast.get("injuries"), **assessment}
        if not pick and forecast.get("candidates"):
            available = forecast["candidates"]
            row["flags"] += list(dict.fromkeys(flag for candidate in available for flag in candidate.get("flags", [])))
        rows.append(row)
    by_id = {g["id"]: g for g in games}
    candidates = sorted(rows, key=lambda r: (-(r["pick"] or {}).get("expected_return", 0), -r["score"], r["tip"], r["id"]))
    for row in candidates:
        if (row["day"] != today or row["id"] in saved or row["tier"] not in ("Elite", "Strong")
                or sum(r["day"] == today for r in saved.values()) >= 10):
            continue
        forecast = by_id[row["id"]]["forecast"]
        saved[row["id"]] = {key: row[key] for key in (
            "id", "league", "day", "tip", "home", "away", "source", "pick", "score", "tier", "evidence")}
        saved[row["id"]].update(captured=observed.isoformat(),
                                forecast_digest=forecast["digest"], version=VERSION)
    history = []
    for row in saved.values():
        final = finals.get(row["id"])
        result = grade(final, row["pick"]) if final else None
        history.append({**row, "grade": result,
                        "final": {s: final[s]["score"] for s in ("home", "away")} if result else None})
    return {"version": VERSION, "generated": observed.isoformat(), "today": today,
            "weights": WEIGHTS, "scan": rows, "receipts": sorted(history, key=lambda r: (r["day"], r["tip"]))}
