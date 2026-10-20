# xT model card (`xt-1`)

Expected threat (Singh 2019) value surface, 16 x 12 cells, for SPADL actions
attacking left to right. Ported from socceraction 1.5.3 (MIT); trained with spadlstream
0.1.0.dev0.

## Data
StatsBomb open data (https://github.com/statsbomb/open-data). Data provided by StatsBomb.
- FIFA World Cup 2018 (`43/3`, 64 matches)
- La Liga 2015/2016 (`11/27`, 380 matches)
- FIFA World Cup 2022 (`43/106`, 64 matches)

The grid is a statistic derived from StatsBomb open data and is subject to the StatsBomb
Public Data User Agreement: non-commercial use; credit StatsBomb in published analysis.

## Evaluation (gate run)
Trained on `43/3`, `11/27`; evaluated on the
held-out `43/106`: start-cell xT as a prediction of "acting team scores within 10 actions".

| Actions | Goal rate | Brier (xT) | Brier (constant) | Skill |
|---|---|---|---|---|
| 139004 | 0.0106 | 0.01009 | 0.01046 | +0.0359 |

## Intended use and limits
Valuing successful passes, crosses and dribbles (end cell minus start cell) in live and
offline analysis. xT only knows ball location: no pressure, players or game state. Values
reflect the competitions above and may not transfer to other levels of play.

## Reproduce
```
spadlstream train-xt --train 43/3 --train 11/27 --heldout 43/106 --refit-with-heldout --out src/spadlstream/models/data
```
