# DOC'S PREDICTION WAR ROOM

Independent basketball slate, pregame projections, market comparisons, and immutable forecast receipts.

## Run locally

Use Python 3.12 or later. Install Poppler's `pdftotext` to include official NBA injury reports.

```sh
python -m unittest -v
python publish.py
python -m http.server 8765 --directory site
```

Open http://localhost:8765 for the dashboard and /results.html for the grading page.

## GitHub Pages

In a new public repository on branch `main`, select **GitHub Actions** under **Settings → Pages**. Give the workflow write access to the new repo's default branch so it can commit forecast receipts. Run **Refresh and publish War Room** manually the first time. The workflow targets 13 and 43 minutes past each hour, also runs on code pushes, archives forecast versions, and deploys its generated static files to Pages. Scheduled runners can start late.

## Data and methodology

- ESPN daily scoreboards provide fixtures, home/away, neutral sites, final scores, period scores, and attributed lines. Men's and women's college scoreboards use ESPN's Division I group. The dashboard covers the current and next Central dates.
- Final ESPN summaries must match the event ID and team IDs. Box scores supply field-goal attempts, free throws, turnovers and offensive rebounds for possession estimates. Each team needs four verified games in the current-season lookback.
- The score model adjusts offensive and defensive efficiency for opponent quality. It projects possessions, then applies venue, short rest, recent schedule congestion and a bounded adjustment for reported absences matched to recent rotation minutes. First-half scores use verified historical first-half scoring shares.
- The market evaluator supports full-game spreads, moneylines, totals, and explicitly priced first-half spreads, first-half totals and team totals. It uses empirical rolling-origin forecast errors, handles pushes, and ranks verified prices by estimated return. Large projected favorites and underdogs require an error sample from comparable projected margins. Underdog selections also require evidence on scoring, defense, turnovers, rebounding, comparable opponents and blowout risk.
- Only timestamped pregame snapshots are accepted. Quotes enter after score projection. The capture time records when the War Room observed ESPN prices. Scheduled-game selections require the current model version and quote.
- The first accepted market forecast per game drives the record. Each revision receives an individual grade against its saved quote and the relevant official period score.
- Run `python bias_backtest.py` after building the ESPN scoreboard and box-score cache. The comparison uses the original archived quotes and a conservative two-Central-date training lag. Its output includes paired score errors, market outcomes, unit-stake ROI and reliability bins, with sample sizes.

## Current coverage limits

Market coverage depends on what the attributed ESPN payload exposes for each game. First-half lines and team totals require explicit quotes and are never derived from full-game markets. Team and player information is restricted to ESPN and the official NBA injury reports. Complete college availability, starting lineup confirmation, individual defender assignments, and verified travel mileage remain unavailable. The historical audit cannot reconstruct missing pregame injury, price, or Elite evidence.

## ELITE 10

The ELITE 10 tab shows the current three-league scan, source-linked recent form, qualification status, and printable historical receipts. The existing schedule refresh generates the tab's data. It saves no more than ten qualified pregame receipts per Central slate and grades each against its saved market. See [the verification report](ELITE-10-VERIFICATION.md) for weights, provisional thresholds and the first slate.

The automated scan scores the available statistical evidence. For approval of a quote that has additional verified evidence, the engine can also read a reviewed JSON file at `elite-reviews/YYYY-MM-DD.json`. Keys are War Room game IDs. For each reviewed forecast, use the following fields:

- `forecast_digest` is the exact immutable forecast digest.
- `captured` is the timestamp when the review was prepared, with a timezone.
- `quote` copies `type`, `side`, `line`, `odds`, `provider` and `team` for team totals from the reviewed forecast.
- `evidence` maps category names from `elite.py` to an object with `points`, `status`, `as_of`, `sources` (HTTPS URLs) and `finding`. Describe both teams, the sample and its limits, and why the evidence matters to the specific selection. Use `supports`, `mixed`, `opposes` or `unresolved`. Assign zero for opposing or unresolved items. Independent projections must address the exact side or total at the recorded line.

Record and commit the source review before tip-off. The pipeline checks the schema, chronology and quote match. Source authenticity, context, and point judgments require review. At refresh, only today’s scheduled fixtures are eligible for a receipt. If the price changes, review the new quote before qualification. Already-saved evidence stays on its original receipt. Run `python elite_backtest.py` to audit historical coverage and replay available reviews.
