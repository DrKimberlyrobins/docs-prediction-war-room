"""Audit coverage, then replay only exact, contemporaneously saved evidence."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from elite import assess, clock, verified_pick
from feeds import CENTRAL
from model import grade


def replay(receipts, reviews, finals):
    baseline, qualified, candidates = defaultdict(Counter), defaultdict(Counter), defaultdict(list)
    seen_market = set()
    seen = set()
    dates = set()
    gaps = Counter()
    for receipt in sorted(receipts, key=lambda row: row["captured"]):
        game_id = receipt["game_id"]
        captured, tip = clock(receipt["captured"]), clock(receipt["tip"])
        if not captured or not tip or captured >= tip:
            continue
        day = tip.astimezone(CENTRAL).date().isoformat()
        dates.add(day)
        league = receipt["league"]
        seen.add(game_id)
        if not verified_pick(receipt.get("pick")):
            continue
        final = finals.get(game_id)
        outcome = (grade(final, receipt["pick"]) if final else None) or "Pending"
        if game_id not in seen_market:
            baseline[league][outcome] += 1
            seen_market.add(game_id)
        review = reviews.get(day, {}).get(game_id, {})
        reviewed = clock(review.get("captured"))
        if not reviewed or not captured <= reviewed < tip:
            gaps["Missing contemporaneous review"] += 1
            continue
        assessment = assess(receipt, review, reviewed)
        if not assessment["evidence"]:
            gaps["No valid matching review evidence"] += 1
        elif assessment["tier"] in ("Elite", "Strong"):
            candidates[day].append((reviewed, assessment["score"], league, tip, game_id, outcome, assessment["tier"]))
    for daily in candidates.values():
        accepted = set()
        for _, _, league, _, game_id, outcome, tier in sorted(
                daily, key=lambda r: (r[0], -r[1], r[2] == "nba", r[3], r[4])):
            if game_id not in accepted and len(accepted) < 10:
                qualified[league][outcome] += 1
                qualified[tier][outcome] += 1
                accepted.add(game_id)
    return {"pregame_receipts": len(receipts), "games": len(seen), "first_verified_markets": len(seen_market),
            "slate_dates": sorted(dates), "baseline": baseline, "qualified": qualified, "coverage_gaps": gaps}


if __name__ == "__main__":
    root = Path("site/data")
    results = json.loads((root / "results.json").read_text())
    finals = json.loads((root / "finals.json").read_text())
    reviews = {p.stem: json.loads(p.read_text()) for p in Path("elite-reviews").glob("*.json")}
    print(json.dumps(replay(results["receipts"], reviews, finals), indent=2, sort_keys=True))
