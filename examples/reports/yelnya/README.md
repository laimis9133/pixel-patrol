# Activity check: Yelnya

*January 2021 – February 2022, each month vs. the same month a year earlier · detector: classic*

Made with pixel-patrol 0.5.0 and the area in [`examples/geojson/yelnya.geojson`](../../geojson/yelnya.geojson):

```bash
pixel-patrol examples/geojson/yelnya.geojson --start 2021-01 --end 2022-02 --baseline previous_year
```

> ## BUILD-UP DETECTED
>
> November 2021 – February 2022, peak 16.8 ha of new metal/structure-like radar returns in January 2022

**What happened**

- Feb 2021: 🟦 **Removed** 5.3 ha of radar-bright area disappeared in February 2021
- Nov 2021: 🟥 **Build-up** November 2021 – February 2022, peak 16.8 ha of new metal/structure-like radar returns in January 2022

<details><summary>Details</summary>

- Removed: 5.3 ha of radar-bright area disappeared in February 2021, mainly zone L1 (10.32 ha at 54.6100N 33.1697E) and zone L2 (1.02 ha at 54.6133N 33.1715E) (vehicles or equipment left, structures removed, or ground cleared).
- Build-up: November 2021 – February 2022, 7.9 → 13.8 → 16.8 → 4.8 ha of new radar-bright area, mainly zone 1 (10.42 ha at 54.6052N 33.1653E) and zone 2 (4.77 ha at 54.6065N 33.1618E).
- Each month compared with the same month a year earlier.
- Normal background: about 1.8 ha/month of new and 0.2 ha/month of removed radar-bright area (ordinary change).
- Build-up from November 2021 to February 2022: new area grew 7.9 → 13.8 → 16.8 → 4.8 ha (peak 16.8 ha in January 2022, 9× background).
- First signs already in Oct 2021 (Zone 1).
- Still elevated at the end of the period.
- Zone 1: 10.42 ha at 54.6052N 33.1653E, Oct 2021 → Jan 2022, strongest Dec 2021; optical confirms (Nov 2021, Jan 2022); gone at the end.
- Zone 2: 4.77 ha at 54.6065N 33.1618E, Nov 2021 → Jan 2022, strongest Dec 2021; not confirmed by optical; gone at the end.
- Zone 3: 2.43 ha at 54.6171N 33.1665E, Dec 2021 → Feb 2022, strongest Jan 2022; not confirmed by optical; still there at the end.
- Zone 4: 1.46 ha at 54.5979N 33.1728E, Jan 2022 → Jan 2022, strongest Jan 2022; optical confirms (Jan 2022); gone at the end.
- Less-zone L1: 10.32 ha at 54.6100N 33.1697E lost radar return, strongest Feb 2021.
- Less-zone L2: 1.02 ha at 54.6133N 33.1715E lost radar return, strongest Apr 2021.
- Optical (Sentinel-2) confirms 6 of 8 'more' zones that had a clear image while active.
- Large objects over the whole period: 140 arrived and 121 left between 108 pairs of passes (chance: about 2.8 per pair).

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
| Jan 2021 | 6 | 9 | 7 | 16 | 7.1 |  |  | 1 |
| Feb 2021 | 4 | 7 | 6 | 12 | 8.4 |  |  | 4 |
| Mar 2021 | 0 | 0 | 0 | 0 | 8.1 |  |  | 7 |
| Apr 2021 | 4 | 0 | 2 | 8 | 11.4 |  |  | 4 |
| May 2021 | 5 | 8 | 3 | 14 | 10.7 |  |  | 2 |
| Jun 2021 | 7 | 7 | 10 | 20 | 13.1 |  |  |  |
| Jul 2021 | 5 | 9 | 9 | 14 | 11.6 |  |  | 2 |
| Aug 2021 | 8 | 10 | 11 | 22 | 9.5 |  |  |  |
| Sep 2021 | 5 | 10 | 4 | 10 | 10.6 |  |  | 2 |
| Oct 2021 | 0 | 0 | 0 | 0 | 11.0 |  |  | 9 |
| Nov 2021 | 1 | 0 | 0 | 2 | 12.0 |  |  | 6 |
| Dec 2021 | 0 | 0 | 0 | 0 | 7.5 |  |  | 6 |
| Jan 2022 | 5 | 7 | 8 | 16 | 6.4 |  |  |  |
| Feb 2022 | 4 | 5 | 7 | 10 | 5.8 |  |  | 1 |

</details>

## Where

![Where](images/03_where.jpg)

<sub>Numbered outlines: zones where radar-bright area appeared (numbers) or disappeared (L1, L2 ...). Dashed: the area of interest.</sub>

![Where](images/04_where.png)

## Where objects came and went

![Where objects came and went](images/05_where_objects_came_and_went.png)

<sub>Green: objects that arrived; pink: objects that left. Large circles are unusual passes; numbers mark the busiest places, listed below.</sub>

| place | arrived | left | position | radius m |
|---|---|---|---|---|
| 1 | 84 | 70 | [54.6120N 33.1720E](https://www.google.com/maps/@54.61203,33.17204,17z/data=!3m1!1e3) | 344 |
| 2 | 10 | 8 | [54.5981N 33.1806E](https://www.google.com/maps/@54.59813,33.18062,17z/data=!3m1!1e3) | 130 |
| 3 | 9 | 7 | [54.6070N 33.1779E](https://www.google.com/maps/@54.60696,33.17788,17z/data=!3m1!1e3) | 120 |
| 4 | 6 | 5 | [54.5955N 33.1805E](https://www.google.com/maps/@54.59552,33.18053,17z/data=!3m1!1e3) | 31 |
| 5 | 7 | 4 | [54.6180N 33.1672E](https://www.google.com/maps/@54.61796,33.16724,17z/data=!3m1!1e3) | 49 |
| 6 | 2 | 2 | [54.6057N 33.1823E](https://www.google.com/maps/@54.60572,33.18229,17z/data=!3m1!1e3) | 12 |
| 7 | 1 | 3 | [54.6033N 33.1694E](https://www.google.com/maps/@54.60334,33.16936,17z/data=!3m1!1e3) | 20 |
| 8 | 2 | 2 | [54.6095N 33.1816E](https://www.google.com/maps/@54.60954,33.18157,17z/data=!3m1!1e3) | 40 |

## When each zone was active

![When each zone was active](images/06_when_each_zone_was_active.png)

<sub>Colour: radar change per month (red more, blue less). Boxed: significant. EO ✓ = the optical image confirms, EO – = no visible change, cloud = no clear image.</sub>

## Zones in detail

<sub>For each zone, one column per month: radar on top, the clearest optical image below. ● marks the months in which the zone changed.</sub>

### Zone 1

MORE radar-bright than the same month a year earlier (new objects/structures). **10.42 ha** at [54.6052N 33.1653E](https://www.google.com/maps/@54.6052,33.1653,17z/data=!3m1!1e3). First **Oct 2021**, strongest **Dec 2021** (+5.2 dB), last **Jan 2022**; 4 month(s), not at the end. Optical confirms a visible change in Nov 2021, Jan 2022.

![Zone 1](images/07_zone_1.jpg)

### Zone 2

MORE radar-bright than the same month a year earlier (new objects/structures). **4.77 ha** at [54.6065N 33.1618E](https://www.google.com/maps/@54.60648,33.16184,17z/data=!3m1!1e3). First **Nov 2021**, strongest **Dec 2021** (+5.0 dB), last **Jan 2022**; 3 month(s), not at the end. Optical shows no clear surface change when active.

![Zone 2](images/08_zone_2.jpg)

### Zone 3

MORE radar-bright than the same month a year earlier (new objects/structures). **2.43 ha** at [54.6171N 33.1665E](https://www.google.com/maps/@54.6171,33.16652,17z/data=!3m1!1e3). First **Dec 2021**, strongest **Jan 2022** (+4.7 dB), last **Feb 2022**; 3 month(s), **still so** at the end. Optical shows no clear surface change when active.

![Zone 3](images/09_zone_3.jpg)

### Zone 4

MORE radar-bright than the same month a year earlier (new objects/structures). **1.46 ha** at [54.5979N 33.1728E](https://www.google.com/maps/@54.59795,33.1728,17z/data=!3m1!1e3). First **Jan 2022**, strongest **Jan 2022** (+4.8 dB), last **Jan 2022**; 1 month(s), not at the end. Optical confirms a visible change in Jan 2022.

![Zone 4](images/10_zone_4.png)

### Zone 5

MORE radar-bright than the same month a year earlier (new objects/structures). **0.91 ha** at [54.5984N 33.1697E](https://www.google.com/maps/@54.59836,33.16966,17z/data=!3m1!1e3). First **Dec 2021**, strongest **Jan 2022** (+5.9 dB), last **Jan 2022**; 2 month(s), not at the end. Optical confirms a visible change in Dec 2021, Jan 2022.

![Zone 5](images/11_zone_5.png)

### Zone 6

MORE radar-bright than the same month a year earlier (new objects/structures). **1.12 ha** at [54.6101N 33.1732E](https://www.google.com/maps/@54.6101,33.17321,17z/data=!3m1!1e3). First **Mar 2021**, strongest **Apr 2021** (+4.5 dB), last **Nov 2021**; 7 month(s), not at the end. Optical confirms a visible change in Nov 2021.

![Zone 6](images/12_zone_6.png)

### Zone 7

MORE radar-bright than the same month a year earlier (new objects/structures). **0.7 ha** at [54.6018N 33.1546E](https://www.google.com/maps/@54.60183,33.15455,17z/data=!3m1!1e3). First **Jan 2022**, strongest **Jan 2022** (+4.7 dB), last **Jan 2022**; 1 month(s), not at the end. Optical confirms a visible change in Jan 2022.

### Zone 8

MORE radar-bright than the same month a year earlier (new objects/structures). **0.51 ha** at [54.5981N 33.1647E](https://www.google.com/maps/@54.59811,33.16471,17z/data=!3m1!1e3). First **Dec 2021**, strongest **Dec 2021** (+4.1 dB), last **Jan 2022**; 2 month(s), not at the end. Optical confirms a visible change in Dec 2021, Jan 2022.

### Less-zone L1

LESS radar-bright than the same month a year earlier (objects/structures gone). **10.32 ha** at [54.6100N 33.1697E](https://www.google.com/maps/@54.60996,33.16974,17z/data=!3m1!1e3). First **Jan 2021**, strongest **Feb 2021** (-3.6 dB), last **Feb 2021**; 2 month(s), not at the end. Optical confirms a visible change in Jan 2021, Feb 2021.

![Less-zone L1](images/13_less_zone_l1.jpg)

### Less-zone L2

LESS radar-bright than the same month a year earlier (objects/structures gone). **1.02 ha** at [54.6133N 33.1715E](https://www.google.com/maps/@54.61329,33.17149,17z/data=!3m1!1e3). First **Jan 2021**, strongest **Apr 2021** (-4.7 dB), last **Aug 2021**; 8 month(s), not at the end. Optical confirms a visible change in Aug 2021.

![Less-zone L2](images/14_less_zone_l2.png)

### Less-zone L3

LESS radar-bright than the same month a year earlier (objects/structures gone). **1.08 ha** at [54.6055N 33.1642E](https://www.google.com/maps/@54.60551,33.16416,17z/data=!3m1!1e3). First **Dec 2021**, strongest **Jan 2022** (-4.2 dB), last **Jan 2022**; 2 month(s), not at the end. Optical confirms a visible change in Jan 2022.

![Less-zone L3](images/15_less_zone_l3.png)

### Less-zone L4

LESS radar-bright than the same month a year earlier (objects/structures gone). **0.53 ha** at [54.6064N 33.1758E](https://www.google.com/maps/@54.60642,33.17585,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Jul 2021** (-4.7 dB), last **Jul 2021**; 1 month(s), not at the end. Optical shows no clear surface change when active.

### Less-zone L5

LESS radar-bright than the same month a year earlier (objects/structures gone). **0.85 ha** at [54.6123N 33.1680E](https://www.google.com/maps/@54.61226,33.16799,17z/data=!3m1!1e3). First **Feb 2021**, strongest **Jan 2022** (-1.8 dB), last **Jan 2022**; 2 month(s), not at the end. Optical shows no clear surface change when active.

![Less-zone L5](images/16_less_zone_l5.png)

### Less-zone L6

LESS radar-bright than the same month a year earlier (objects/structures gone). **0.55 ha** at [54.6110N 33.1773E](https://www.google.com/maps/@54.61099,33.1773,17z/data=!3m1!1e3). First **Jul 2021**, strongest **Aug 2021** (-1.5 dB), last **Aug 2021**; 2 month(s), not at the end. Optical shows no clear surface change when active.

## How to read this report

Each month of the study period is compared with **the same month one year earlier** (same season, so snow, crops and soil moisture largely cancel). Radar (Sentinel-1) shows where strong reflectors appeared or disappeared: vehicles, equipment, containers, structures. Optical images (Sentinel-2) are then checked for a visible surface change in the same place. Only changes larger than the month's own noise level count. Separately, large single objects (vehicles, aircraft) are followed pass by pass.

Verdicts, strongest first: **BUILD-UP DETECTED** (new area in two or more consecutive months), **POSSIBLE BUILD-UP DETECTED** (new area in one month that is still there or too recent to tell), **SIGNIFICANT ACTIVITY DETECTED** (area disappeared, came and went, or moved around; or large objects came and went far more than usual), **NO SIGNIFICANT ACTIVITY**. **LOW-CONFIDENCE** marks weaker evidence: a high-sensitivity rescan, one unusual pass, or a cluttered area.

## Details

<details><summary>Method, data and limits</summary>

Data: Sentinel-1: 190 passes 2020-01-04..2022-02-28 (and 141 earlier passes for the noise floor), Sentinel-2: 326 scenes 2020-01-03..2022-03-31.

Detector **classic** at normal sensitivity: changes above 4 dB count.

| month | passes (ref/now) | new ha | removed ha | smallest counted cluster ha |
|---|---|---|---|---|
| Jan 2021 | 8/7 | 2.7 | 3.33 | 0.3 |
| Feb 2021 | 7/8 | 2.63 | 5.28 | 0.3 |
| Mar 2021 | 8/7 | 2.77 | 2.55 | 0.3 |
| Apr 2021 | 7/8 | 3.11 | 2.81 | 0.3 |
| May 2021 | 8/7 | 2.32 | 1.9 | 0.3 |
| Jun 2021 | 7/7 | 1.44 | 1.58 | 0.3 |
| Jul 2021 | 8/7 | 1.6 | 2.9 | 0.3 |
| Aug 2021 | 8/8 | 0.44 | 0.95 | 0.3 |
| Sep 2021 | 8/7 | 0.38 | 0.0 | 0.31 |
| Oct 2021 | 8/9 | 3.72 | 0.0 | 0.39 |
| Nov 2021 | 7/7 | 7.86 | 0.0 | 0.35 |
| Dec 2021 | 8/6 | 13.8 | 0.0 | 0.66 |
| Jan 2022 | 7/5 | 16.82 | 1.99 | 0.3 |
| Feb 2022 | 8/5 | 4.77 | 0.76 | 0.58 |

- Radar: per-pixel median VV/VH per month, compared with the same month a year earlier on matching orbit tracks; overall shift and patterns larger than ~300 m removed; only compact areas larger than the noise floor (the largest 'change' between odd and even passes of the same month) count.
- Zones: all significant areas over all months, merged and numbered.
- Optical: clearest Sentinel-2 scene of the month against the scenes before the zone became active (snow kept); zone against a ring around it, so general snow and season differences cancel.
- Area: imagery is downloaded for the AOI plus a 300 m margin (the filters need surroundings); only change inside the AOI (dashed outline on the map) is counted.
- Limits: 10 m pixels; single vehicles are smaller than a pixel, so this measures the area where metal or structures appeared, not a vehicle count. Wet snow and thaw affect radar. No ground truth.

</details>

<sub>Generated by pixel-patrol. Copernicus Sentinel-1/2 data via openEO (Copernicus Data Space Ecosystem). 10 m pixels: results show where something large changed, they do not identify objects.</sub>
