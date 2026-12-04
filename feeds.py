"""Retrieve ESPN daily scoreboards, preserving per-league fetch failures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import gzip
import json
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
LEAGUES = {"nba": "NBA", "mens-college-basketball": "Men's College Basketball",
           "womens-college-basketball": "Women's College Basketball"}
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball"
CACHE = Path(".cache")

def scoreboard(league, day, today):
    key = CACHE / f"{league}-{day}.json"
    if day < today - timedelta(days=2) and key.exists():
        return json.loads(key.read_text())
    query = f"dates={day:%Y%m%d}&limit=300"
    if league != "nba":
        query += "&groups=50"
    with urlopen(Request(f"{ESPN}/{league}/scoreboard?{query}",
                         headers={"Accept-Encoding": "gzip", "User-Agent": "PredictionWarRoom/1.0"}), timeout=18) as response:
        payload = response.read()
    if payload.startswith(b"\x1f\x8b"):
        payload = gzip.decompress(payload)
    events = json.loads(payload)["events"]
    if len(events) >= 300:
        raise ValueError("Schedule may be truncated")
    key.write_text(json.dumps(events, separators=(",", ":")))
    return events

def supplement_pregame(league, events):
    """Read fixture-matched pregame availability, predictor and supplemental quotes."""
    def supplement(event):
        comp = event["competitions"][0]
        if comp.get("status", {}).get("type", {}).get("name") != "STATUS_SCHEDULED":
            return
        try:
            url = f"{ESPN}/{league}/summary?event={event['id']}"
            with urlopen(Request(url, headers={"User-Agent": "PredictionWarRoom/1.0"}), timeout=8) as response:
                summary = json.load(response)
            quotes = summary.get("pickcenter") or []
            header = summary.get("header", {}).get("competitions", [])
            if not header:
                return
            expected = {c["homeAway"]: str(c["team"]["id"]) for c in comp["competitors"]}
            actual = {c["homeAway"]: str(c["team"]["id"]) for c in header[0].get("competitors", [])}
            if expected != actual or header[0].get("status", {}).get("type", {}).get("name") != "STATUS_SCHEDULED":
                return
            if isinstance(quotes, list):
                existing = {q.get("provider", {}).get("id") for q in comp.get("odds", [])}
                comp.setdefault("odds", []).extend(q for q in quotes if isinstance(q, dict)
                    and q.get("provider", {}).get("id") not in existing and q.get("provider"))
            availability = {}
            for team in summary.get("injuries", []):
                ident = str(team.get("team", {}).get("id"))
                if ident in expected.values() and isinstance(team.get("injuries"), list):
                    availability[ident] = [{"player": entry.get("athlete", {}).get("displayName"),
                                           "status": entry.get("status"), "date": entry.get("date")}
                                          for entry in team["injuries"]]
            comp["research"] = {"source": url, "availability": availability,
                                "predictor": summary.get("predictor", {}),
                                "venue_address": summary.get("gameInfo", {}).get("venue", {}).get("address", {})}
        except (OSError, ValueError, KeyError, TypeError):
            return
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(supplement, events))

def load(today, lookback=35):
    CACHE.mkdir(exist_ok=True)
    jobs = [(league, today - timedelta(days=i)) for i in range(-1, lookback + 1)
            for league in LEAGUES if league == "nba" or i <= 22]
    results = {}
    failures = []
    with ThreadPoolExecutor(max_workers=16) as pool:
        pending = {job: pool.submit(scoreboard, *job, today) for job in jobs}
        for job, future in pending.items():
            try:
                results[job] = future.result()
            except (ValueError, OSError, KeyError) as error:
                failures.append({"league": job[0], "day": str(job[1]), "error": str(error)})
    for (league, day), events in results.items():
        if today <= day <= today + timedelta(days=1):
            supplement_pregame(league, events)
    return results, failures

if __name__ == "__main__":
    data, failures = load(datetime.now(CENTRAL).date())
    print(f"{len(data)} successful feeds", failures)


def verified_box(game):
    """Read final box scores with explicit team-ID and status checks."""
    key = CACHE / f"box-{game['id']}.json"
    if key.exists():
        return json.loads(key.read_text())
    event = game["id"].rsplit("-", 1)[-1]
    url = f"{ESPN}/{game['league']}/summary?event={event}"
    with urlopen(Request(url, headers={"User-Agent": "PredictionWarRoom/2.0"}), timeout=7) as response:
        summary = json.load(response)
    comp = summary["header"]["competitions"][0]
    if str(comp["id"]) != event or comp["status"]["type"]["name"] != "STATUS_FINAL":
        return {}
    boxes = {}
    wanted = {game[s]["id"]: s for s in ("home", "away")}
    for team in summary.get("boxscore", {}).get("teams", []):
        side = wanted.get(str(team["team"]["id"]))
        if side is None:
            continue
        stats = {row["name"]: row["displayValue"] for row in team["statistics"]}
        try:
            fgm, fga = map(int, stats["fieldGoalsMade-fieldGoalsAttempted"].split("-"))
            ftm, fta = map(int, stats["freeThrowsMade-freeThrowsAttempted"].split("-"))
            three, _ = map(int, stats["threePointFieldGoalsMade-threePointFieldGoalsAttempted"].split("-"))
            box = {"fgm": fgm, "fga": fga, "ftm": ftm, "fta": fta, "three": three,
                   "oreb": int(stats["offensiveRebounds"]), "dreb": int(stats["defensiveRebounds"]),
                   "tov": int(stats["totalTurnovers"])}
            if min(box.values()) >= 0 and fga >= fgm >= three and fta >= ftm and fga:
                boxes[side] = box
        except (KeyError, ValueError):
            continue
    result = boxes if len(boxes) == 2 else {}
    if result:
        players = {}
        for entry in summary.get("boxscore", {}).get("players", []):
            side = wanted.get(str(entry.get("team", {}).get("id")))
            rotation = []
            for group in entry.get("statistics", []):
                labels = group.get("labels", [])
                if "MIN" not in labels:
                    continue
                for row in group.get("athletes", []):
                    try:
                        minutes = float(row["stats"][labels.index("MIN")])
                        player = row["athlete"]["displayName"]
                    except (IndexError, KeyError, TypeError, ValueError):
                        continue
                    if minutes > 0:
                        rotation.append({"player": player, "minutes": minutes})
            if side and rotation:
                players[side] = sorted(rotation, key=lambda p: -p["minutes"])
        result["rotation"] = players
    temporary = key.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, separators=(",", ":")))
    temporary.replace(key)
    return result


def load_boxes(games):
    def apply(game):
        try:
            boxes = verified_box(game)
            if not boxes:
                return False
            for side in ("home", "away"):
                game[side]["box"] = boxes[side]
                game[side]["rotation"] = boxes.get("rotation", {}).get(side, [])
            return True
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return False
    with ThreadPoolExecutor(max_workers=48) as pool:
        return sum(pool.map(apply, games))
