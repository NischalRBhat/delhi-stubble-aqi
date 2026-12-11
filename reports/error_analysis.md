# Error analysis (PLAN 4.10)

The 10 largest absolute errors per LOSO test season (2018–2021) of the frozen
met-free LightGBM at h = 1 (40 of 284 test days). Units µg/m³; error =
forecast − observed. Tags are rules on our data; the target-day weather in them is ERA5
reanalysis (hindsight), used only to explain errors, never as a model input here.

Tag rules: **Diwali** target day in D−1…D+2; **rain** ≥ 2 mm on T or T+1; **few
stations** < 15 valid sites on the target day; **wind shift** 10 m wind direction
changes > 90° from T to T+1; **deeper/shallower mixing** night-time minimum BLH of
T+1 vs T ratio > 2 / < 0.5; **no PM today** persistence fell back to earlier days;
**jump** observed differs from today's level by > 50%; **fire-load spike**
transport-weighted fire load above the season's 90th percentile.

## Tag frequency

| tag | worst_% | all_test_days_% | ratio |
|---|---|---|---|
| Diwali | 25.0 | 5.6 | 4.4 |
| rain | 12.5 | 14.4 | 0.9 |
| few stations | 0.0 | 3.2 | 0.0 |
| wind shift | 32.5 | 17.6 | 1.8 |
| deeper mixing | 20.0 | 15.5 | 1.3 |
| shallower mixing | 25.0 | 34.9 | 0.7 |
| no PM today | 10.0 | 9.5 | 1.1 |
| jump | 60.0 | 19.0 | 3.2 |
| fire-load spike | 25.0 | 10.6 | 2.4 |

Sign of the worst errors: 23 under-forecasts, 17 over-forecasts.
Persistence was closer than the model on 9 of these 40 days.

## Takeaways

- **Most of the worst errors are sudden day-to-day jumps** (60% of the worst days vs 19% of all
  test days). The model stays close to today's level and misses the turn by one day, in both
  directions (23 under- and 17 over-forecasts). On 31 of these 40 days, persistence was even
  further off. The largest miss (2018-11-05: 383 observed vs 72 forecast) followed a day at 109
  (00–18 h: 65) with east winds; about 24 stations reported on both days, so the jump is real.
- **Diwali and wind reversals are over-represented** (Diwali 4.4×, a > 90° wind shift 1.8× their
  share of all days). Fireworks are not a model input apart from a calendar flag, and a
  south-east → north-west turn on T+1 is unknown at issue time in the met-free model. The
  perfect-met variant (`reports/met_variants.md`) shows how much a good wind forecast would help.
- **Fire-load spikes cut both ways** (2.4×). High upwind fire load came with both under-forecasts
  (2020-11-09: 538 vs 312) and over-forecasts (2021-11-13/14), so the model cannot yet tell when
  smoke will actually reach the city. Missing stations are not a cause: none of the worst days had
  fewer than 15 sites. Rain appears at its base rate.

## Worst days

### 2018

| target_day | y | yhat | err | persistence | fire_tw24 | tags |
|---|---|---|---|---|---|---|
| 2018-11-05 | 383 | 72 | -311 | 65 | 5 | wind shift 101°→308°, jump +489% vs today |
| 2018-11-06 | 173 | 416 | 242 | 433 | 12462 | Diwali, jump -60% vs today, fire-load spike |
| 2018-11-08 | 398 | 171 | -227 | 150 | 14704 | Diwali, wind shift 298°→75°, shallower mixing, jump +166% vs today, fire-load spike |
| 2018-11-15 | 114 | 225 | 111 | 257 | 0 | rain, wind shift 112°→353°, deeper mixing, no PM today (fallback), jump -56% vs today |
| 2018-11-09 | 297 | 364 | 68 | 394 | 3 | Diwali |
| 2018-10-31 | 211 | 267 | 56 | 284 | 7136 | fire-load spike |
| 2018-10-24 | 186 | 134 | -53 | 109 | 2082 | wind shift 310°→77°, shallower mixing, jump +72% vs today |
| 2018-10-04 | 105 | 53 | -52 | 49 | 104 | wind shift 267°→98°, jump +115% vs today |
| 2018-10-13 | 122 | 72 | -49 | 65 | 2 | jump +87% vs today |
| 2018-10-30 | 269 | 220 | -49 | 235 | 4921 | – |

### 2019

| target_day | y | yhat | err | persistence | fire_tw24 | tags |
|---|---|---|---|---|---|---|
| 2019-11-16 | 175 | 315 | 140 | 404 | 536 | deeper mixing, jump -57% vs today |
| 2019-10-28 | 296 | 191 | -105 | 181 | 9370 | Diwali, shallower mixing, jump +64% vs today, fire-load spike |
| 2019-12-13 | 98 | 200 | 103 | 301 | 10 | rain, deeper mixing, jump -67% vs today |
| 2019-12-05 | 280 | 187 | -93 | 145 | 227 | shallower mixing, jump +92% vs today |
| 2019-11-17 | 96 | 163 | 67 | 176 | 334 | – |
| 2019-11-27 | 68 | 134 | 66 | 127 | 0 | rain |
| 2019-10-27 | 215 | 150 | -65 | 125 | 2 | Diwali, wind shift 121°→312°, shallower mixing, jump +72% vs today |
| 2019-12-11 | 302 | 237 | -64 | 217 | 84 | wind shift 323°→121°, shallower mixing |
| 2019-11-23 | 126 | 186 | 60 | 203 | 254 | deeper mixing |
| 2019-11-30 | 104 | 55 | -50 | 47 | 4 | wind shift 54°→310°, deeper mixing, jump +122% vs today |

### 2020

| target_day | y | yhat | err | persistence | fire_tw24 | tags |
|---|---|---|---|---|---|---|
| 2020-11-11 | 170 | 487 | 317 | 571 | 89 | jump -70% vs today |
| 2020-11-09 | 538 | 312 | -226 | 380 | 11833 | shallower mixing, fire-load spike |
| 2020-11-04 | 349 | 181 | -168 | 159 | 9388 | no PM today (fallback), jump +120% vs today |
| 2020-11-01 | 138 | 285 | 147 | 310 | 12308 | shallower mixing, jump -55% vs today, fire-load spike |
| 2020-11-16 | 87 | 229 | 141 | 332 | 6 | Diwali, rain, jump -74% vs today |
| 2020-11-14 | 356 | 219 | -137 | 185 | 4163 | Diwali, jump +92% vs today |
| 2020-11-07 | 350 | 238 | -112 | 270 | 11299 | deeper mixing, fire-load spike |
| 2020-11-02 | 159 | 270 | 111 | 287 | 9441 | shallower mixing, no PM today (fallback) |
| 2020-12-07 | 288 | 179 | -109 | 185 | 19 | wind shift 123°→301°, jump +56% vs today |
| 2020-11-24 | 229 | 142 | -87 | 123 | 326 | wind shift 314°→99°, no PM today (fallback), jump +87% vs today |

### 2021

| target_day | y | yhat | err | persistence | fire_tw24 | tags |
|---|---|---|---|---|---|---|
| 2021-11-05 | 436 | 248 | -188 | 281 | 838 | Diwali, wind shift 187°→323°, jump +55% vs today |
| 2021-11-13 | 259 | 427 | 168 | 430 | 18661 | fire-load spike |
| 2021-11-04 | 322 | 167 | -155 | 155 | 86 | Diwali, wind shift 152°→294°, jump +108% vs today |
| 2021-11-12 | 417 | 295 | -122 | 292 | 15856 | fire-load spike |
| 2021-11-14 | 177 | 293 | 115 | 297 | 13009 | fire-load spike |
| 2021-10-18 | 15 | 111 | 96 | 136 | 0 | rain, deeper mixing, jump -89% vs today |
| 2021-12-13 | 201 | 109 | -92 | 116 | 15 | wind shift 297°→142°, jump +74% vs today |
| 2021-11-06 | 342 | 428 | 86 | 460 | 12865 | Diwali |
| 2021-12-02 | 269 | 187 | -82 | 220 | 2 | deeper mixing |
| 2021-12-01 | 241 | 159 | -82 | 171 | 182 | shallower mixing |
