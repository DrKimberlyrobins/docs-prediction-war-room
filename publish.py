"""Build the static slate, immutable forecasts, and retrospective grades."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import os

from elite import update as update_elite
from feeds import CENTRAL, LEAGUES, load, load_boxes
from injuries import load_injuries, matchup
from model import grade, normalize, score as legacy_score, train as legacy_train, utc
from matchup_model import FORMULA, VERSION, calibration, evaluate, fit, project
from statistics import mean
from math import sqrt

ROOT = Path("site/data")
ARCHIVE = ROOT / "receipts"

def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(path)

def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default

def archive(g, forecast, observed):
    if datetime.now(timezone.utc) >= utc(g["tip"]):
        return
    content = json.dumps(forecast, sort_keys=True).encode()
    digest = hashlib.sha256(content).hexdigest()
    folder = ARCHIVE / g["id"]
    previous = sorted(folder.glob("*.json"))
    if previous:
        last = json.loads(previous[-1].read_text())
        p, old = forecast["projection"], last["projection"]
        quote_keys = ("type", "side", "line", "odds", "provider")
        def comparable(receipt):
            pick = receipt["pick"] or {}
            return [pick.get(key) for key in quote_keys]
        same_picks = comparable(last) == comparable(forecast)
        same_market = last.get("market") == forecast.get("market") and last.get("candidates") == forecast.get("candidates")
        same_review = all(last.get(key) == forecast.get(key) for key in ("research", "crosscheck"))
        same_probability = (last.get("pick") or {}).get("probability") == (forecast.get("pick") or {}).get("probability")
        same_picks = same_picks and same_probability and same_review
        new_injuries = (forecast.get("injuries") or {}).get("entries")
        old_injuries = (last.get("injuries") or {}).get("entries")
        halves = forecast["first_half"], last["first_half"]
        same_half = (halves[0] is None and halves[1] is None) or (
            all(halves) and all(abs(halves[0][side] - halves[1][side]) < .25 for side in ("home", "away")))
        same_score = all(abs(p[side] - old[side]) < .25 for side in ("home", "away"))
        if same_market and same_picks and same_score and same_half and new_injuries == old_injuries and last["version"] == forecast["version"]:
            return
    receipt = {"game_id": g["id"], "league": g["league"], "tip": g["tip"],
               "home": g["home"]["name"], "away": g["away"]["name"],
               "source": g["source"], "captured": observed.isoformat(),
               "digest": digest, **forecast}
    write(folder / f"{observed:%Y%m%dT%H%M%S%fZ}.json", receipt)

def metrics(rows):
    wins = sum(r["grade"] == "Win" for r in rows)
    losses = sum(r["grade"] == "Loss" for r in rows)
    errors = [r["margin_error"] for r in rows if r.get("margin_error") is not None]
    return {"wins": wins, "losses": losses, "pushes": sum(r["grade"] == "Push" for r in rows),
            "win_pct": round(100 * wins / (wins + losses), 1) if wins + losses else None,
            "margin_mae": round(sum(errors) / len(errors), 2) if errors else None}

def grade_archive(all_games):
    store = ROOT / "finals.json"
    finals = json.loads(store.read_text()) if store.exists() else {}
    rows = []
    groups = defaultdict(list)
    for folder in sorted(ARCHIVE.glob("*")):
        current = all_games.get(folder.name)
        if current and current["status"] == "STATUS_FINAL":
            if all(current[s].get("score") is not None for s in ("home", "away")):
                finals[folder.name] = current
        final = finals.get(folder.name)
        market_started = False
        for index, ref in enumerate(sorted(folder.glob("*.json"))):
            r = json.loads(ref.read_text())
            if utc(r["captured"]) >= utc(r["tip"]):
                continue
            r["first"] = index == 0
            r["first_market"] = bool(r["pick"]) and not market_started
            market_started |= bool(r["pick"])
            r["grade"] = grade(final, r["pick"]) if final else None
            if final:
                r["final"] = {s: final[s]["score"] for s in ("home", "away")}
                r["halftime"] = {s: final[s].get("half") for s in ("home", "away")}
                p = r["projection"]
                r["margin_error"] = abs((p["home"]-p["away"])-(r["final"]["home"]-r["final"]["away"]))
            r["receipt"] = str(ref.relative_to("site"))
            if r["first_market"] and r["grade"]:
                groups["Overall"].append(r)
                groups[r["league"]].append(r)
                groups[f"{r['league']} / {r['pick']['type']}"].append(r)
            rows.append(r)
    write(store, finals)
    return {"receipts": sorted(rows, key=lambda r: r["captured"], reverse=True),
            "records": {key: metrics(value) for key, value in groups.items()}}

def main():
    today = datetime.now(CENTRAL).date()
    raw, failures = load(today)
    observed = datetime.now(timezone.utc)
    injury_report = load_injuries(observed)
    observed = datetime.now(timezone.utc)
    all_games = {}
    counts = defaultdict(int)
    for (league, _), events in sorted(raw.items()):
        for event in events:
            game = normalize(league, event)
            if game:
                all_games[game["id"]] = game
    finals = [game for game in all_games.values() if game["status"] == "STATUS_FINAL"]
    verified = load_boxes(finals)
    if verified < len(finals):
        failures.append({"league": "Box scores", "day": str(today),
                         "error": f"{verified} of {len(finals)} completed games have verified team boxes"})
    observed = datetime.now(timezone.utc)
    upcoming = []
    reports = {}
    for league in LEAGUES:
        games = [g for g in all_games.values() if g["league"] == league]
        history = [g for g in games if g["status"] == "STATUS_FINAL" and utc(g["tip"]) < observed]
        active_season = max((g["season"] for g in games if g["season"] is not None), default=None)
        history = [g for g in history if g["season"] == active_season]
        residuals = calibration(history, league, observed, CENTRAL)
        labels = {"margin": "score_margin", "total": "score_total",
                  "half_margin": "half_margin", "half_total": "half_total"}
        validation = {label: {"n": len(residuals[field]),
                              "rmse": round(sqrt(mean(e*e for e in residuals[field])), 2)}
                      for field, label in labels.items() if residuals.get(field)}
        reports[league] = validation
        fitted = fit(history, observed, league)
        independent_full = legacy_train(history, observed, "score")
        independent_half = legacy_train(history, observed, "half")
        for game in games:
            day = utc(game["tip"]).astimezone(CENTRAL).date()
            if not today <= day <= today + timedelta(days=1):
                continue
            if (league, day) not in raw:
                continue
            counts[f"{league}/{day}"] += 1
            forecast = None
            if game["status"] == "STATUS_SCHEDULED" and game["time_valid"] and observed < utc(game["tip"]):
                projection = project(game, fitted)
                if projection:
                    candidates = evaluate(game, projection, residuals)
                    research = game.get("research", {})
                    crosscheck = {"projection": legacy_score(game, independent_full, 1.5),
                                  "first_half": legacy_score(game, independent_half, .75)}
                    crosscheck = {period: {s: value[s] for s in ("home", "away")} if value else None
                                  for period, value in crosscheck.items()}
                    forecast = {"version": VERSION, **projection, "market": game["market"],
                                "cover_market": [q for q in game["market"] if q["type"] in ("spread", "half_spread")],
                                "cover_validation": {key: validation.get(key) for key in ("score_margin", "half_margin")},
                                "pick": next((row for row in candidates if row["rank"] is not None), None),
                                "candidates": candidates, "research": research, "crosscheck": crosscheck,
                                "team_ids": {s: game[s]["id"] for s in ("home", "away")},
                                "coverage": ["Verified ESPN final box scores, opponent-adjusted efficiency, comparable opponents, rotations and rest.",
                                             "Travel mileage, individual matchup assignments and confirmed starting lineups are unavailable."]}
                    if league == "nba" and injury_report:
                        captured, url, entries = injury_report
                        key = matchup(game["away"]["abbr"], game["home"]["abbr"])
                        if (str(day), key) in entries:
                            forecast["injuries"] = {"as_of": captured, "url": url,
                                                    "entries": entries[str(day), key]}
                    archive(game, forecast, observed)
            previous = sorted((ARCHIVE / game["id"]).glob("*.json"))
            if previous:
                saved = json.loads(previous[-1].read_text())
                if game["status"] != "STATUS_SCHEDULED" or (
                        saved.get("version") == VERSION and saved["tip"] == game["tip"] and
                        saved.get("market") == game["market"]):
                    game["forecast"] = saved
            game["day"] = str(day)
            upcoming.append(game)
    # Preserve each daily slate before the rolling board drops it.
    for day in sorted({g["day"] for g in upcoming}):
        write(ROOT / "history" / f"{day}.json", {"games": [g for g in upcoming if g["day"] == day]})
    results = grade_archive(all_games)
    if not results["receipts"] and read(ROOT / "results.json", {}).get("receipts"):
        raise ValueError("Receipt archive unexpectedly empty. Existing results were retained.")
    write(ROOT / "results.json", results)
    write(ROOT / "board.json", {"generated": observed.isoformat(), "today": str(today),
                                "formula": FORMULA, "version": VERSION, "counts": dict(counts),
                                "leagues": LEAGUES, "validation": reports, "failures": failures,
                                "games": sorted(upcoming, key=lambda g: g["tip"])})
    try:
        elite_observed = datetime.now(timezone.utc)
        if elite_observed.astimezone(CENTRAL).date() == today:
            elite_dir = ROOT / "elite"
            current = read(elite_dir / "receipts.json", {})
            reviews = read(Path("elite-reviews") / f"{today}.json", {})
            elite = update_elite(upcoming, elite_observed, str(today), all_games,
                                read(ROOT / "finals.json", {}), reviews, current)
            write(elite_dir / "receipts.json", current)
            write(ROOT / "elite.json", {**elite, "failures": failures})
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"::warning::ELITE 10 refresh failed: {error}")
    print(f"{len(upcoming)} games, {sum('forecast' in g for g in upcoming)} projected, "
          f"{sum(bool(g.get('forecast', {}).get('pick')) for g in upcoming)} with market selections, {len(failures)} failed feeds")
    if not any((league, today) in raw for league in LEAGUES) and os.getenv("GITHUB_ACTIONS"):
        raise SystemExit("Today's schedule is unavailable from all three feeds")

if __name__ == "__main__":
    main()
