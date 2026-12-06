# Prediction War Room underdog-bias audit

The first archived spread selection for 491 of 610 matchups backed the underdog. Of 91 selections taking at least 20 points, 89 had a recorded final. The legacy forecast overstated the underdog's scoring margin by 18.73 points per game in that settled group. The group still went 49–40 against its recorded lines. That result measures covers and does not support the degree of confidence implied by the model's edge.

The signed spread math is correct. For either team, its projected scoring margin plus its signed spread is the positive-cover condition. The bias came from the point model and ranking. The legacy fit shrank early-season teams toward the league average with five prior games and a 14-day half-life. Its 36-day cap, shorter college feed window, and lack of possession inputs also limited the quality of the adjustment for mismatched teams. The board ranked disagreement divided by historical RMSE and discounted small samples. It could give a high rank to an underdog receiving a huge cushion even when its offense and defense could not support the projected game. The old ranking also ignored the payout.

## Chronological replay

The archive contained 644 first market selections, of which 619 had grades. Of those, 308 had a matching fixture and enough prior verified team boxes for both models to be evaluated. Another 278 were missing sufficient prior team boxes, and 33 lacked a fixture match or had a changed tip. The replay reconstructs statistical inputs with ESPN finals and boxes from games at least two Central calendar dates before each receipt's capture date. It uses only quotes saved on the receipt and applies no reconstructed injury assumptions. The revised model can decline a recorded market, so the pick denominators differ. The archive covers Nov. 23 through Dec. 5, 2026, including unsettled scheduled fixtures.

| Settled market selections | Legacy, full archive | Legacy, paired fixtures | Revised, paired fixtures |
| --- | ---: | ---: | ---: |
| Favorite spread | 53–58 (47.7%) | 20–25 (44.4%) | 20–29 (40.8%) |
| Underdog spread | 263–212 (55.4%) | 123–107 (53.5%) | 22–24 (47.8%) |
| Large favorite, laying 20+ | 1–0 | 0 | 0 |
| Large underdog, getting 20+ | 49–40 (55.1%) | 22–24 (47.8%) | 0–1 |
| Full-game total | 15–18 (45.5%) | 15–18 (45.5%) | 12–14 (46.2%) |
| All selections | 331–288 (53.5%) | 158–150 (51.3%) | 54–67 (44.6%) |
| ROI at recorded prices | +1.87% (618 prices) | −1.89% (307 prices) | −14.43% (121 prices) |

| Paired forecast metric | Legacy | Revised | Sample |
| --- | ---: | ---: | ---: |
| Full-game winner accuracy | 66.9% | 68.8% | 308 |
| First-half leader accuracy | 59.9% | 64.0% | 292 non-tied halves |
| Full-game margin MAE | 11.88 | 11.76 | 308 |
| First-half margin MAE | 8.88 | 8.57 | 308 |
| Full-game total MAE | 14.32 | 15.08 | 308 |
| First-half total MAE | 8.79 | 9.10 | 308 |

No first-half market picks settled in the replay, so first-half accuracy above refers to the projected leader and scoring errors. Neither model has a usable historical Elite 10 sample. Saved receipts lacked sufficient contemporaneous availability and independent market-specific evidence to reconstruct one.

Legacy receipts do not contain win probabilities. Revised selections had a Brier score of 0.2955. The 43 forecasts in the 60–70% bin averaged 65.1% but won 48.8%. The 21 in the 70–80% bin averaged 73.6% but won 42.9%. These are results for selected picks, which is the subset the site would highlight. The model's probability estimates were overconfident on that subset.

## Review status

The revised model reduced underdogs from 84% of legacy paired spread picks to 48% and improved margin error slightly. Its priced performance and calibration were worse. It is proposed for review and has no live deployment. The source still lacks broadly available explicitly priced first-half and team totals, complete college availability, verified travel distance and a separate line-level projection for spreads and totals. ESPN provides an independent win probability for some fixtures. That can support moneyline review only. The model's possession and fatigue adjustments and blowout thresholds are provisional research settings.
