# Activity check: Opuk training ground

*February 2021 – July 2021, each month vs. the previous month · detector: classic*

Made with pixel-patrol 0.5.0 and the area in [`examples/geojson/opuk_training_ground.geojson`](../../geojson/opuk_training_ground.geojson):

```bash
pixel-patrol examples/geojson/opuk_training_ground.geojson --start 2021-02 --end 2021-07
```

> ## POSSIBLE BUILD-UP DETECTED
>
> 43 large objects per pass in April 2021 – July 2021, usually 10

**What happened**

- Mar 2021: 🟦 **Unusual movement** Large objects arriving and leaving in March 2021 (23 arrived, 2 left)
- Apr 2021: 🟨 **Objects accumulating** 43 large objects per pass in April 2021 – July 2021, usually 10
- Apr 2021: 🟨 **Came and went** 10.7 ha of radar-bright objects arrived in April 2021 and left by May 2021
- Apr 2021: 🟦 **Unusual movement** Large objects arriving and leaving in April 2021 (94 arrived, 56 left)
- May 2021: 🟩 **Objects moving** Large objects arriving and leaving in May 2021 (73 arrived, 95 left)
- Jun 2021: 🟩 **Objects moving** Large objects arriving and leaving in June 2021 (16 arrived, 9 left)
- Jul 2021: 🟩 **Objects moving** Large objects arriving and leaving in July 2021 (24 arrived, 61 left)
- Jul 2021: 🟦 **Removed** 10.1 ha of radar-bright area disappeared in July 2021

<details><summary>Details</summary>

- Unusual movement in March 2021: on 28 Mar 23 arrived and 2 left (usually 1 and 1 on this orbit track). In total 23 large objects (vehicles, aircraft, equipment) arrived and 2 left over 1 pass pairs. Most movement at 45.0325N 35.9627E.
- Objects accumulating: in April 2021 – July 2021 on average 43 large objects (vehicles, aircraft, equipment) stand in the area, far more than the usual 10 per pass before the period; 25 passes on the orbit tracks agree. Most movement at 45.0325N 35.9627E.
- Came and went: 10.7 ha of new radar-bright area in April 2021, mainly zone 7 (5.32 ha at 45.0331N 35.9665E) and zone 1 (3.85 ha at 45.0401N 35.9604E), gone again by May 2021 (vehicles or equipment that stayed for a while?).
- Unusual movement in April 2021: on 1 Apr 24 arrived and 6 left (usually 1 and 1 on this orbit track); on 3 Apr 19 arrived and 8 left (usually 1 and 1 on this orbit track); on 9 Apr 21 arrived and 9 left (usually 1 and 1 on this orbit track); on 21 Apr 14 arrived and 3 left (usually 1 and 1 on this orbit track); on 27 Apr 9 arrived and 22 left (usually 1 and 1 on this orbit track). In total 94 large objects (vehicles, aircraft, equipment) arrived and 56 left over 6 pass pairs. Most movement at 45.0325N 35.9627E.
- Large objects moving in May 2021: 73 large objects (vehicles, aircraft, equipment) arrived and 95 left over 11 pass pairs, far above what these passes usually show (about 22). Most movement at 45.0325N 35.9627E.
- Large objects moving in June 2021: 16 large objects (vehicles, aircraft, equipment) arrived and 9 left over 3 pass pairs, far above what these passes usually show (about 6). Most movement at 45.0325N 35.9627E.
- Removed: 10.1 ha of radar-bright area disappeared in July 2021, mainly zone L4 (3.02 ha at 45.0279N 35.9584E) and zone L7 (1.33 ha at 45.0239N 35.9670E) (vehicles or equipment left, structures removed, or ground cleared).
- Large objects moving in July 2021: 24 large objects (vehicles, aircraft, equipment) arrived and 61 left over 8 pass pairs, far above what these passes usually show (about 16). Most movement at 45.0325N 35.9627E.
- Each month compared with the previous month.
- Normal background: about 0.8 ha/month of new and 2.7 ha/month of removed radar-bright area (ordinary change).
- Zone 1: 3.85 ha at 45.0401N 35.9604E, Apr 2021 → Apr 2021, strongest Apr 2021; not confirmed by optical.
- Zone 2: 3.39 ha at 45.0362N 35.9615E, Apr 2021 → Apr 2021, strongest Apr 2021; not confirmed by optical.
- Zone 3: 2.03 ha at 45.0396N 35.9569E, Apr 2021 → Apr 2021, strongest Apr 2021; not confirmed by optical.
- Zone 4: 1.64 ha at 45.0422N 35.9577E, Mar 2021 → Mar 2021, strongest Mar 2021; optical confirms (Mar 2021).
- Less-zone L1: 12.69 ha at 45.0297N 35.9650E lost radar return, strongest Jun 2021.
- Less-zone L2: 7.89 ha at 45.0376N 35.9567E lost radar return, strongest May 2021.
- Optical (Sentinel-2) confirms 2 of 9 'more' zones that had a clear image while active.
- Large objects over the whole period: 294 arrived and 295 left between 102 pairs of passes (chance: about 1.7 per pair).

</details>

## Month by month

![Month by month](images/01_month_by_month.png)

<sub>Red bars: radar-bright area (vehicles, equipment, structures) that appeared during the month; blue bars: area that disappeared. Only clusters larger than the month's noise level count. A month is significant above the dashed line; the tag above it says what was found.</sub>

## Pass by pass: large objects

![Pass by pass: large objects](images/02_pass_by_pass_large_objects.png)

<sub>Every radar pass is compared with the previous pass of the same orbit track (same viewing angle). A compact object far brighter than its surroundings that was not there before has arrived; one that was there and is gone has left. These are vehicles, aircraft, equipment or containers; one object can be several vehicles parked close together. Hollow markers: passes whose whole scene changed (wet snow, frost, rain); their movements count only if another orbit saw the same. Dashed lines: each orbit's usual number of objects before the period; shaded: windows with clearly more (yellow) or fewer (blue) objects than usual on several passes. One unusual pass is weak evidence; two in a window, or a window far above its usual level, are strong.</sub>

<details><summary>Numbers per window</summary>

| window | pass pairs | arrived | left | usually | movable objects per pass | unusual passes | evidence | weather-affected pairs |
|---|---|---|---|---|---|---|---|---|
| Feb 2021 | 3 | 3 | 1 | 6 | 12.9 |  |  | 6 |
| Mar 2021 | 1 | 23 | 2 | 2 | 15.1 | 28 Mar | strong | 9 |
| Apr 2021 | 6 | 94 | 56 | 12 | 44.1 | 1 Apr, 3 Apr, 9 Apr, 21 Apr, 27 Apr | strong | 4 |
| May 2021 | 11 | 73 | 95 | 22 | 49.4 |  |  |  |
| Jun 2021 | 3 | 16 | 9 | 6 | 44.9 |  |  | 7 |
| Jul 2021 | 8 | 24 | 61 | 16 | 24.6 |  |  | 2 |

</details>

## Where

![Where](images/03_where.jpg)

<sub>Numbered outlines: zones where radar-bright area appeared (numbers) or disappeared (L1, L2 ...). Dashed: the area of interest.</sub>

![Where](images/04_where.png)

## Where objects came and went

![Where objects came and went](images/05_where_objects_came_and_went.jpg)

<sub>Green: objects that arrived; pink: objects that left. Large circles are unusual passes; numbers mark the busiest places, listed below.</sub>

| place | arrived | left | position | radius m |
|---|---|---|---|---|
| 1 | 263 | 266 | [45.0325N 35.9627E](https://www.google.com/maps/@45.03249,35.96272,17z/data=!3m1!1e3) | 712 |
| 2 | 6 | 7 | [45.0363N 35.9618E](https://www.google.com/maps/@45.03628,35.96176,17z/data=!3m1!1e3) | 69 |
| 3 | 3 | 4 | [45.0212N 35.9711E](https://www.google.com/maps/@45.02122,35.97111,17z/data=!3m1!1e3) | 107 |
| 4 | 3 | 3 | [45.0194N 35.9646E](https://www.google.com/maps/@45.01943,35.96461,17z/data=!3m1!1e3) | 60 |
| 5 | 3 | 3 | [45.0236N 35.9777E](https://www.google.com/maps/@45.02355,35.97773,17z/data=!3m1!1e3) | 78 |
| 6 | 2 | 3 | [45.0218N 35.9633E](https://www.google.com/maps/@45.0218,35.96334,17z/data=!3m1!1e3) | 48 |
| 7 | 2 | 1 | [45.0250N 35.9793E](https://www.google.com/maps/@45.02503,35.97934,17z/data=!3m1!1e3) | 57 |
| 8 | 2 | 1 | [45.0203N 35.9618E](https://www.google.com/maps/@45.02034,35.96175,17z/data=!3m1!1e3) | 41 |

## When each zone was active

![When each zone was active](images/06_when_each_zone_was_active.png)

<sub>Colour: radar change per month (red more, blue less). Boxed: significant. EO ✓ = the optical image confirms, EO – = no visible change, cloud = no clear image.</sub>

## Zones in detail

<sub>For each zone, one column per month: radar on top, the clearest optical image below. ● marks the months in which the zone changed.</sub>

### Zone 1

MORE radar-bright than the previous month (new objects/structures). **3.85 ha** at [45.0401N 35.9604E](https://www.google.com/maps/@45.04006,35.96037,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+4.1 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Zone 1](images/07_zone_1.jpg)

### Zone 2

MORE radar-bright than the previous month (new objects/structures). **3.39 ha** at [45.0362N 35.9615E](https://www.google.com/maps/@45.03618,35.96153,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+4.6 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Zone 2](images/08_zone_2.png)

### Zone 3

MORE radar-bright than the previous month (new objects/structures). **2.03 ha** at [45.0396N 35.9569E](https://www.google.com/maps/@45.03958,35.95689,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+4.4 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Zone 3](images/09_zone_3.png)

### Zone 4

MORE radar-bright than the previous month (new objects/structures). **1.64 ha** at [45.0422N 35.9577E](https://www.google.com/maps/@45.04221,35.95769,17z/data=!3m1!1e3). First **Mar 2021**, strongest **Mar 2021** (+4.8 dB), last **Mar 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in Mar 2021.

![Zone 4](images/10_zone_4.png)

### Zone 5

MORE radar-bright than the previous month (new objects/structures). **1.92 ha** at [45.0303N 35.9679E](https://www.google.com/maps/@45.03033,35.96786,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+3.3 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Zone 5](images/11_zone_5.png)

### Zone 6

MORE radar-bright than the previous month (new objects/structures). **1.29 ha** at [45.0235N 35.9590E](https://www.google.com/maps/@45.0235,35.95896,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+4.7 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Zone 7

MORE radar-bright than the previous month (new objects/structures). **5.32 ha** at [45.0331N 35.9665E](https://www.google.com/maps/@45.03308,35.96649,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+1.1 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Zone 7](images/12_zone_7.png)

### Zone 8

MORE radar-bright than the previous month (new objects/structures). **1.2 ha** at [45.0357N 35.9573E](https://www.google.com/maps/@45.03574,35.95725,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (+3.7 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Zone 9

MORE radar-bright than the previous month (new objects/structures). **0.87 ha** at [45.0254N 35.9659E](https://www.google.com/maps/@45.02541,35.96593,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (+4.0 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in Jul 2021.

### Less-zone L1

LESS radar-bright than the previous month (objects/structures gone). **12.69 ha** at [45.0297N 35.9650E](https://www.google.com/maps/@45.02971,35.96503,17z/data=!3m1!1e3). First **Jun 2021**, strongest **Jun 2021** (-2.5 dB), last **Jun 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Less-zone L1](images/13_less_zone_l1.jpg)

### Less-zone L2

LESS radar-bright than the previous month (objects/structures gone). **7.89 ha** at [45.0376N 35.9567E](https://www.google.com/maps/@45.03765,35.95674,17z/data=!3m1!1e3). First **May 2021**, strongest **May 2021** (-3.0 dB), last **May 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in May 2021.

![Less-zone L2](images/14_less_zone_l2.jpg)

### Less-zone L3

LESS radar-bright than the previous month (objects/structures gone). **3.53 ha** at [45.0362N 35.9615E](https://www.google.com/maps/@45.03621,35.96149,17z/data=!3m1!1e3). First **May 2021**, strongest **May 2021** (-6.7 dB), last **May 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in May 2021.

![Less-zone L3](images/15_less_zone_l3.png)

### Less-zone L4

LESS radar-bright than the previous month (objects/structures gone). **3.02 ha** at [45.0279N 35.9584E](https://www.google.com/maps/@45.02788,35.95843,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-4.5 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L5

LESS radar-bright than the previous month (objects/structures gone). **3.9 ha** at [45.0401N 35.9604E](https://www.google.com/maps/@45.04007,35.96036,17z/data=!3m1!1e3). First **May 2021**, strongest **May 2021** (-3.2 dB), last **May 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

![Less-zone L5](images/16_less_zone_l5.jpg)

### Less-zone L6

LESS radar-bright than the previous month (objects/structures gone). **1.8 ha** at [45.0422N 35.9577E](https://www.google.com/maps/@45.04222,35.95768,17z/data=!3m1!1e3). First **Apr 2021**, strongest **Apr 2021** (-5.8 dB), last **Apr 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in Apr 2021.

### Less-zone L7

LESS radar-bright than the previous month (objects/structures gone). **1.33 ha** at [45.0239N 35.9670E](https://www.google.com/maps/@45.02391,35.96701,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-5.0 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L8

LESS radar-bright than the previous month (objects/structures gone). **1.06 ha** at [45.0241N 35.9589E](https://www.google.com/maps/@45.02406,35.95894,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-5.3 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L9

LESS radar-bright than the previous month (objects/structures gone). **1.12 ha** at [45.0329N 35.9686E](https://www.google.com/maps/@45.03295,35.96857,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-4.7 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L10

LESS radar-bright than the previous month (objects/structures gone). **0.97 ha** at [45.0256N 35.9690E](https://www.google.com/maps/@45.02563,35.96902,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-4.8 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L11

LESS radar-bright than the previous month (objects/structures gone). **0.97 ha** at [45.0302N 35.9574E](https://www.google.com/maps/@45.03019,35.95738,17z/data=!3m1!1e3). First **Jun 2021**, strongest **Jun 2021** (-4.6 dB), last **Jun 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in Jun 2021.

### Less-zone L12

LESS radar-bright than the previous month (objects/structures gone). **0.84 ha** at [45.0252N 35.9797E](https://www.google.com/maps/@45.02519,35.97969,17z/data=!3m1!1e3). First **Jun 2021**, strongest **Jun 2021** (-5.1 dB), last **Jun 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L13

LESS radar-bright than the previous month (objects/structures gone). **1.04 ha** at [45.0220N 35.9636E](https://www.google.com/maps/@45.02198,35.96363,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-3.8 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L14

LESS radar-bright than the previous month (objects/structures gone). **0.85 ha** at [45.0241N 35.9625E](https://www.google.com/maps/@45.02405,35.96252,17z/data=!3m1!1e3). First **Jun 2021**, strongest **Jun 2021** (-4.2 dB), last **Jun 2021**; 1 month(s), active = changed that month. Optical confirms a visible change in Jun 2021.

### Less-zone L15

LESS radar-bright than the previous month (objects/structures gone). **0.73 ha** at [45.0303N 35.9673E](https://www.google.com/maps/@45.03025,35.96729,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-4.6 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

### Less-zone L16

LESS radar-bright than the previous month (objects/structures gone). **0.93 ha** at [45.0326N 35.9674E](https://www.google.com/maps/@45.03264,35.96739,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-3.4 dB), last **Jul 2021**; 1 month(s), active = changed that month. Optical shows no clear surface change when active.

## How to read this report

Each month of the study period is compared with **the month before it**, month after month from the first one (which is the baseline). Each bar is what changed during that month; something that arrives and stays shows up once, when it arrives. Radar (Sentinel-1) shows where strong reflectors appeared or disappeared: vehicles, equipment, containers, structures. Optical images (Sentinel-2) are then checked for a visible surface change in the same place. Only changes larger than the month's own noise level count. Separately, large single objects (vehicles, aircraft) are followed pass by pass.

Verdicts, strongest first: **BUILD-UP DETECTED** (new area in two or more consecutive months), **POSSIBLE BUILD-UP DETECTED** (new area in one month that is still there or too recent to tell), **SIGNIFICANT ACTIVITY DETECTED** (area disappeared, came and went, or moved around; or large objects came and went far more than usual), **NO SIGNIFICANT ACTIVITY**. **LOW-CONFIDENCE** marks weaker evidence: a high-sensitivity rescan, one unusual pass, or a cluttered area.

## Details

<details><summary>Method, data and limits</summary>

Data: Sentinel-1: 91 passes 2021-02-01..2021-07-31 (and 402 earlier passes for the noise floor), Sentinel-2: 109 scenes 2021-01-01..2021-09-30.

Detector **classic** at normal sensitivity: changes above 4 dB count.

| month | passes (ref/now) | new ha | removed ha | smallest counted cluster ha |
|---|---|---|---|---|
| Feb 2021 (baseline) | 14/14 |  |  |  |
| Mar 2021 | 14/15 | 1.37 | 0.0 | 0.3 |
| Apr 2021 | 15/15 | 10.72 | 2.71 | 0.76 |
| May 2021 | 15/16 | 0.76 | 10.4 | 0.76 |
| Jun 2021 | 16/15 | 1.0 | 5.89 | 0.55 |
| Jul 2021 | 15/16 | 0.77 | 10.1 | 0.3 |

- Radar: per-pixel median VV/VH per month, compared with the previous month on matching orbit tracks; overall shift and patterns larger than ~300 m removed; only compact areas larger than the noise floor (the largest 'change' between odd and even passes of the same month) count.
- Zones: all significant areas over all months, merged and numbered.
- Optical: clearest Sentinel-2 scene of the month against the scenes before the zone became active (snow kept); zone against a ring around it, so general snow and season differences cancel.
- Area: imagery is downloaded for the AOI plus a 300 m margin (the filters need surroundings); only change inside the AOI (dashed outline on the map) is counted.
- Limits: 10 m pixels; single vehicles are smaller than a pixel, so this measures the area where metal or structures appeared, not a vehicle count. Wet snow and thaw affect radar. No ground truth.

</details>

<sub>Generated by pixel-patrol. Copernicus Sentinel-1/2 data via openEO (Copernicus Data Space Ecosystem). 10 m pixels: results show where something large changed, they do not identify objects.</sub>
