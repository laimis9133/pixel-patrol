# Build-up activity model

This document describes the learned build-up detection model that is being researched, the
dataset it is trained on, and how it compares with the classic detector of pixel-patrol
0.5.0. For the aims and the articles that inspired it, see the [research overview](README.md).

## Summary

- **Dataset.** A Sentinel-1 radar dataset of 221 sites: 59 military sites, 44 factory and
  other large construction sites in Europe and Russia, and 118 quiet control areas. It holds
  138,765 radar passes (102 GB), monthly composites, and a reusable contrastive training
  set (1.7 GB).
- **Models.** Three networks, each trained in under 1.5 hours on a consumer GPU (RTX 2060):
  1. a contrastive SAR encoder,
  2. an activity network that compares each month with the site's own past,
  3. a pass-to-pass network (PassNet) for vehicles and aircraft that come and go.

  A small learned decision step combines their outputs with the classic object tracker.
- **Result.** On 20 sites with reported activity and 40 matched control areas (80
  control-years), none of them used for training:

  | | Classic 0.5.0 | New model (default threshold) |
  |---|---|---|
  | Reported events found (confident finding in the reported month) | 12 / 20 | 15 / 20 |
  | Control-years with a false alarm | 27 / 80 (34%) | 20 / 80 (25%) |
  | Same sites flagged in the quiet year before the event | 9 / 19 | 7 / 19 |

  The model finds 3 more events with 26% fewer false alarms. With a stricter threshold it
  finds the same 12 events as classic with 15 false alarms instead of 27. At factory
  construction sites it sees the construction at 29 of 35 sites, and 18 of 35 pass a strict
  test.
- **Caveats.** 20 events is a small test set, and a difference of ±2 events is within noise.
  Most of the gain comes from the learned decision step; the neural networks add about 2
  events at the same false alarm rate. See [Limitations](#limitations).
- **Large areas.** A scan splits any GeoJSON into 4.4 km tiles and writes a map of flagged
  tiles with hotspot outlines. At Yelnya it flags October to December 2021 and February
  2022, which matches the reported build-up.

## Dataset

### Data source

Sentinel-1 radar data, terrain corrected (`sentinel-1-rtc`), from Microsoft Planetary
Computer. The files are free and can be read in parts without a login, which made the
download about 20 times faster than through openEO. The two sources agree well: images of
the same site and quarter correlate at 0.95. Planetary Computer values are 1.4 dB brighter,
a constant offset that the models learn to ignore.

### Contents

| Part | Contents |
|---|---|
| Military sites | 59 sites, 2019-01 to 2026-11, up to 5 x 5 km each |
| Construction sites | 44 sites in Germany, Poland, Hungary, Slovakia, Czechia, Serbia, Romania, France, Spain, Denmark, Sweden, Finland, Lithuania, Belarus, and Russia, each with its construction period and data from 18 months before to 18 months after. 26 locations were checked against OpenStreetMap by name. Russian sites include Arctic LNG 2 (Belokamenka), Ust-Luga, Haval Tula, Mercedes Esipovo, Pregolskaya power plant, Zvezda, and Amur GPP. Up to 7 x 7 km each. |
| Control areas | 118 areas of 2.4 x 2.4 km, two per military site, 10 to 30 km away. OpenStreetMap was checked so that no military, industrial, quarry, construction site, or airfield is within 1.5 km. The 40 controls near the 20 test sites cover 2019 to 2026, the others 2019 to mid-2022. |
| Passes | Every radar pass on a fixed 10 m grid: VV and VH backscatter in dB, stored as 1 byte per value, with the date and orbit track of each pass |
| Monthly composites | Per orbit track: the median, the medians of two independent halves of the month's passes, and the second-highest value, which shows objects that were present on only some passes |
| Labels | 20 dated test events from public reporting, and weaker training labels for 24 other military sites. Borisovka is excluded because it covers the same area as the Grayvoron test site. |
| Contrastive set | 32,000 crops of 96 x 96 pixels. Each crop has a half-month A, a half-month B of the same place (same ground, different noise), the same month a year earlier, a copy of A with a synthetic object inserted, and a mask of the insertion. Plus 2,244 before/after crop pairs from labeled events and controls. |

A stored value decodes as `dB = value * 50/254 - 35`. The value 255 means no data.

## The model

The model looks at every month of every orbit track and asks: is something radar-bright here
that the site's own normal doesn't have? The site's normal is the 12 months one year earlier
plus the last 3 months.

1. **Contrastive encoder** (25 epochs). It learns a 32-number description of each pixel and
   about 370 m around it.
   - Two independent halves of one month's passes over the same ground must get the same
     description, even though their radar noise and weather differ. This is the
     self-supervised part.
   - Consecutive months at control sites must also match, so the encoder learns to ignore
     seasons.
   - Other pixels, and the same pixel after a synthetic object is inserted, must get
     different descriptions.
   - It tells the 256 sampled pixels apart with 97% accuracy.
2. **Activity network** (24 epochs, on top of the frozen encoder). For each pixel it gives
   three probabilities:
   - *arrival*: present now, not in the normal
   - *removal*: was in the normal, gone now
   - *onset*: new compared with the last 3 months

   It is trained on synthetic vehicle parks, tent camps, parked aircraft, buildings, and
   depots inserted into real radar images of 124 training sites, with realistic strength,
   rows, spacing, partial presence, and look-angle differences. This follows the synthetic
   training data approach of [2511.04304](https://arxiv.org/pdf/2511.04304) and the
   change-aware training of [2408.15678](https://arxiv.org/pdf/2408.15678). Control sites
   teach it that crops, harvest, snow, and moisture are not activity. On held-out synthetic
   data it finds 94% of inserted objects and wrongly flags 0.06% of pixels.
3. **PassNet** (20 epochs). It compares each radar pass with the previous pass of the same
   track and the 4 passes before that, and finds objects that arrived or left. It is the
   learned version of the classic objects-per-pass evidence, which has been the clearest
   signal so far. It finds 96% of synthetic arrivals with 0.03% false pixels. At
   Oktyabrskoye it counts 203 arrivals in February 2022, against 0 to 26 in other months.
4. **Site-month decision.** For each month it computes the areas, counts, and how unusual
   they are compared with the site's own history. It uses only relative features, so it
   can't learn "this is a military site". A small logistic model combines them. Its
   threshold is set so that at most 15% of the independent training controls raise an
   alarm.

## Evaluation

The classic detector was run on exactly the same Planetary Computer data and months through
the pixel-patrol 0.5.0 code: radar and object tracking, no optical check. On this data and
protocol it finds 12 of 20 events, compared with 8 of 20 in an earlier run on openEO data.

The counting rules:

- **Event found:** a confident finding falls in a reported month. Each site is analyzed from
  6 months before its event to 1 month after.
- **False alarm:** any confident finding in a control's 12-month period. Each control has two
  periods: March 2021 to February 2022, and March 2024 to February 2025.
- **Year before:** the event site, one year before its event. Flags there are mostly false
  alarms at a busy site.

The decision step is trained leave-one-site-out: each test site and its own controls are
predicted by a decision trained without them. The threshold of each round comes only from
the training controls.

### Configurations

| Configuration | Threshold (share of training controls flagged) | Events found / 20 | False alarms / 80 | Year-before flags / 19 |
|---|---|---|---|---|
| Classic 0.5.0 (its own verdict) | – | 12 | 27 | 9 |
| Activity model v1 (median only) | 0.30 | 8 | 20 of 48 | 4 |
| Activity model v2 (median and second-highest) | 0.30 | 12 | 22 | 3 |
| v2 + PassNet (neural only) | 0.20 | 10 | 12 | 3 |
| Classic objects + learned decision (no neural network) | 0.15 | 13 | 16 | 7 |
| **v2 + PassNet + classic objects (final)** | **0.15** | **15** | **20** | **7** |
| Final, stricter | 0.10 | 12 | 15 | 6 |
| Final, more sensitive | 0.20 | 16 | 21 | 8 |

### Results per site

Final model at the default threshold:

| Site | Model | Classic |
|---|---|---|
| Yelnya | found, Oct 2021 | found (Oct, Nov 2021, Feb 2022) |
| Opuk | found, Mar–Apr 2021 | found |
| Angarsky | found, Feb 2022 | found |
| Soloti | near (Mar 2022) | found |
| Asipovichy | found, Feb 2022 | missed |
| Klintsy | missed | missed |
| Rechytsa | found, Feb 2022 | near |
| Pochep | found, Feb 2022 | found |
| Medvedivka | found, Mar 2023 | found |
| Kamenka | found | found |
| Grayvoron | found, May 2024 | near |
| Oktyabrskoye, Luninets, Bolshoy Bokov, Lida | found, Feb 2022 | found |
| Zyabrovka | near (Mar 2022) | found |
| Dzhankoi | found, Oct 2022 (flagged Apr–Nov 2022) | near |
| Millerovo | found, Feb 2022 (flagged Aug 2021–Mar 2022) | near |
| Smuravyevo, Severomorsk-2 | missed | missed / near |

### Construction sites

At 29 of 35 factory sites, the arrival map shows more new area during construction than
after the plant had been standing for a year. 18 of 35 pass a strict test: at least twice the
later level and 3 ha more. The misses are mostly sites that kept expanding, such as ACC,
InoBat, and Verkor, or sites whose coordinates are approximate.

## Scanning large areas

A scan takes any GeoJSON and a period:

1. It splits the area into 4.4 km tiles (5 km with the margin).
2. It downloads 25 months of history plus the period for each tile.
3. It runs the three models and the decision.
4. It writes `scan.json`, `scan.geojson`, and `scan.html`. `scan.geojson` holds the flagged
   tiles and, inside them, outlines of arrival, removal, and onset areas with their area and
   probability. `scan.html` is a Leaflet map.

**Cost.** About 1 to 2 minutes of download per tile on a home connection (about 12 MB/s),
using at most 3 orbit tracks and 4 passes per track per month. The GPU needs less than a
minute. 10,000 km² is about 500 tiles: 10 to 15 hours of download and less than 1 hour of
GPU time.

**To go faster:**

- Run near the data (Azure West Europe), or let openEO build the monthly composites on the
  server, per orbit track. The activity model only needs monthly composites, about 15 times
  less data than all passes.
- Run tiles in parallel.
- Cache each tile's history, so that a new month costs only its own passes.
- Screen in two stages: run the cheap monthly activity model everywhere, then PassNet and
  the object tracker only on tiles that look unusual.

Every decision is relative to the tile's own history. A city, a field, and a forest each get
their own normal, so one threshold works across mixed land. For very large areas, raise the
threshold and rank tiles by probability.

## Limitations

- **Small test set.** 20 events and 80 control-years. A difference of 2 to 3 events is close
  to noise.
- **Not fully blind.** The test-site signals were looked at while choosing the feature
  design (only relative features, PassNet surprise, adding object features). The decision
  weights and thresholds were never fitted on the site being predicted, but the design
  choices were not blind, so the numbers are probably slightly optimistic.
- **Where the gain comes from.** A learned decision on top of the classic object evidence
  alone already finds 13 events with 16 false alarms. The neural networks add 2 events. The
  neural-only setup (10 events, 12 false alarms, 3 year-before flags) is the most specific,
  but finds fewer events than classic.
- **Weak training labels.** The 24 additional military training labels come from public
  reporting and didn't help. Many large training grounds are wider than the 5 km crop, so the
  camp may be outside it.
- **Long runs of flagged months.** Dzhankoi and Millerovo are flagged for many months in a
  row. That is plausible for wartime airbases, but it makes their hits less specific.
- **Control areas.** Some controls probably contain real activity, such as farm machinery or
  new buildings, so part of the 20 false alarms may be real.
- **Data source.** The models are trained on Planetary Computer data. They should work on
  openEO downloads, because inputs are compared relative to the same track and the offset is
  learned away, but this hasn't been tested.
- **No optical images.** No Sentinel-2 data is used yet. The optical check of pixel-patrol
  could be added on top.

## Next steps

1. **Data access.** Add a STAC data source (Planetary Computer or AWS) next to openEO.
   Download speed is the main bottleneck.
2. **Bring the model into the main command.** Add `--model activity` to `pixel-patrol`,
   behind the existing `ChangeDetector` and verdict layers. It needs a monthly-composite
   cache, because the model uses 25 months of history.
3. **Evaluation harness.** Keep the evaluation and the labeled events in the repository as a
   benchmark that runs offline on cached data. Grow the labeled set: more dated events, more
   controls, and quiet periods at military sites.
4. **Polygons.** The area outlines matter as much as the detector. For the large ranges
   (Barysaw, Repishcha, Pogonovo), outline the camps from imagery or scan the whole range.
5. **Environment.** Pin a Python version in CI. With Python 3.14, data loaders must not pass
   memory-mapped arrays to worker processes, or each worker gets a full copy.
6. **Small follow-ups.**
   - The second-highest monthly value improved the model; use it in the classic detector too.
   - Store per-pass object counts in `result.json`.
   - Add the optical texture check to scan hotspots.
