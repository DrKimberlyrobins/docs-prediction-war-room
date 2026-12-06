"""Replay recorded pregame quotes with rolling-origin fits and verified finals."""
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path
from statistics import mean
import argparse
import json

from feeds import CACHE, CENTRAL, LEAGUES
from matchup_model import calibration, evaluate, fit, payout, project, retain_training
from model import grade, normalize, utc

ROOT = Path("site/data")


def recorded_quotes(receipt):
    quotes = receipt.get("market", receipt.get("cover_market") or [])
    pick = receipt.get("pick")
    if pick:
        quotes = [*quotes, pick]
    keys = ("type", "side", "line", "odds", "provider", "team")
    unique = {tuple((key, q[key]) for key in keys if key in q): None
              for q in quotes if payout(q.get("odds")) is not None}
    return [dict(row) for row in unique]


def summary(rows):
    settled = [(p, result) for p, result in rows if result in ("Win", "Loss", "Push")]
    wins = sum(result == "Win" for _, result in settled)
    losses = sum(result == "Loss" for _, result in settled)
    priced = [(payout(p.get("odds")), result) for p, result in settled if payout(p.get("odds")) is not None]
    calibrated = [(p["probability"], 1 if result == "Win" else 0)
                  for p, result in settled if p.get("probability") is not None]
    bins = defaultdict(list)
    for probability, won in calibrated:
        bins[min(9, int(10*probability))].append((probability, won))
    return {"wins": wins, "losses": losses, "pushes": len(settled)-wins-losses,
            "unsettled": len(rows)-len(settled),
            "win_rate": round(wins/(wins+losses), 4) if wins+losses else None,
            "priced": len(priced),
            "roi": round(mean(odds if result == "Win" else -1 if result == "Loss" else 0
                              for odds, result in priced), 4) if priced else None,
            "brier": round(mean((p-y)**2 for p,y in calibrated), 4) if calibrated else None,
            "calibration_bins": {f"{i*10}–{i*10+10}%": {"n":len(bucket), "mean_probability":round(mean(p for p,_ in bucket), 4),
                                                         "observed_win_rate":round(mean(y for _,y in bucket), 4)}
                                 for i,bucket in sorted(bins.items())}}


def rate_groups(rows):
    groups = defaultdict(list)
    for p, outcome in rows:
        groups["overall"].append((p, outcome))
        groups[p["type"]].append((p, outcome))
        if p["type"] in ("spread", "half_spread") and p["line"]:
            side = "favorite" if p["line"] < 0 else "underdog"
            groups[f'{p["type"]}_{side}'].append((p, outcome))
            if abs(p["line"]) >= (10 if p["type"] == "half_spread" else 20):
                groups[f'{p["type"]}_large_{side}'].append((p, outcome))
    return {name: summary(group) for name, group in sorted(groups.items())}


def projection_metrics(pairs):
    metrics = defaultdict(list)
    for forecast, final in pairs:
        for period, field in (("projection", "score"), ("first_half", "half")):
            p = forecast.get(period)
            if not p or any(final[s].get(field) is None for s in ("home", "away")):
                continue
            h, a = [final[s][field]-p[s] for s in ("home", "away")]
            metrics[period+"_margin_error"].append(abs(h-a))
            metrics[period+"_total_error"].append(abs(h+a))
            actual_margin = final["home"][field]-final["away"][field]
            if actual_margin:
                metrics[period+"_winner"].append(int(actual_margin*(p["home"]-p["away"])>0))
    return {key: {"n":len(values), "mean":round(mean(values), 4)} for key, values in metrics.items()}


def cached_games():
    games = {}
    for path in sorted(CACHE.glob("*.json")):
        league = next((league for league in LEAGUES if path.name.startswith(league)), None)
        if not league:
            continue
        for event in json.loads(path.read_text()):
            game = normalize(league, event)
            if not game:
                continue
            box = CACHE / f"box-{game['id']}.json"
            if box.exists():
                boxes = json.loads(box.read_text())
                if boxes:
                    for side in ("home", "away"):
                        game[side]["box"] = boxes[side]
                        game[side]["rotation"] = boxes.get("rotation", {}).get(side, [])
            games[game["id"]] = game
    return games


def replay():
    finals = json.loads((ROOT / "finals.json").read_text())
    receipts = json.loads((ROOT / "results.json").read_text())["receipts"]
    elite = json.loads((ROOT / "elite" / "receipts.json").read_text())
    games = cached_games()
    all_finals = [g for g in games.values() if g["status"] == "STATUS_FINAL"]
    projections, picks, paired, origins = {}, {}, {}, {}
    coverage = defaultdict(int)
    for receipt in sorted(receipts, key=lambda row: row["captured"]):
        captured, tip = utc(receipt["captured"]), utc(receipt["tip"])
        key = receipt["game_id"]
        if captured >= tip or receipt["version"] != "1.0.0":
            continue
        if key in picks or not receipt.get("pick"):
            continue
        final = finals.get(key)
        picks[key] = receipt["pick"], grade(final, receipt["pick"]) if final else None
        if not final:
            continue
        projections[key] = (receipt, final)
        game = games.get(key)
        if not game or utc(game["tip"]) != tip:
            coverage["Missing fixture or changed tip"] += 1
            continue
        league = game["league"]
        day = captured.astimezone(CENTRAL).date()
        origin_key = day, league, game["season"]
        if origin_key not in origins:
            cutoff = datetime.combine(day, time.min, tzinfo=CENTRAL)
            history = [g for g in all_finals if g["league"] == league and g["season"] == game["season"]]
            origins[origin_key] = (fit(retain_training(history, cutoff, CENTRAL), cutoff, league),
                                   calibration(history, league, cutoff, CENTRAL))
        fitted, residuals = origins[origin_key]
        # Remove current rank, injury and market data. Only receipt-time quotes may be used.
        fixture = {**game, "market": recorded_quotes(receipt), "research": {},
                   **{s: {**game[s], "rank":None} for s in ("home", "away")}}
        prediction = project(fixture, fitted)
        if not prediction:
            coverage["Insufficient prior verified team box scores"] += 1
            continue
        revised = next((p for p in evaluate(fixture, prediction, residuals) if p["rank"] is not None), None)
        paired[key] = (receipt, prediction, final, revised)
    reviewed = [(r["pick"], grade(finals[r["id"]], r["pick"]) if r["id"] in finals else None)
                for r in elite.values() if utc(r["captured"]) < utc(r["tip"])]
    return {"coverage": dict(coverage), "legacy_all": rate_groups(list(picks.values())),
            "legacy_paired": rate_groups([picks[k] for k in paired]),
            "revised_paired": rate_groups([(p, grade(f,p)) for _,_,f,p in paired.values() if p]),
            "paired_fixtures": len(paired),
            "legacy_paired_projection": projection_metrics([(old,f) for old,_,f,_ in paired.values()]),
            "revised_paired_projection": projection_metrics([(new,f) for _,new,f,_ in paired.values()]),
            "legacy_elite": summary(reviewed), "revised_elite": None,
            "revised_elite_gap": "Historical two-team availability and independent market evidence were not timestamped and saved."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(replay(), indent=2)
    if args.output:
        args.output.write_text(result+"\n")
    else:
        print(result)
