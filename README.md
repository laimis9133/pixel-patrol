# pixel-patrol

pixel-patrol finds activity in an area that you describe with a GeoJSON polygon: new
structures, vehicles that arrive or leave, and aircraft that come and go. It uses free
satellite data from the European Copernicus program:

- **Sentinel-1 radar** sees through clouds and responds strongly to metal objects and
  buildings. pixel-patrol uses it to detect changes.
- **Sentinel-2 optical images** show the area like a photo. pixel-patrol uses them to
  confirm what the radar detects.

You run one command with a GeoJSON file and a date range. pixel-patrol downloads the data,
analyzes it month by month (or half month by half month), follows large objects from one
radar pass to the next, and writes a report with maps, charts, and a verdict.

The report lists every finding, so one run can show, for example, a build-up in autumn and a
departure in February.

```bash
pixel-patrol examples/geojson/aoi.geojson --start 2024-01 --end 2024-06
```

## Example: Yelnya, winter 2021–2022

This example shows what pixel-patrol found in a 3 x 3 km area south of Yelnya, in the
Smolensk region of Russia. The analysis compares every month from January 2021 to
February 2022 with the same month a year earlier. To run it yourself, use the included area,
[`examples/geojson/yelnya.geojson`](examples/geojson/yelnya.geojson):

```bash
pixel-patrol examples/geojson/yelnya.geojson --start 2021-01 --end 2022-02 \
    --baseline previous_year --open
```

The verdict:

> **BUILD-UP DETECTED:** November 2021 – February 2022, peak 16.8 ha of new
> metal/structure-like radar returns in January 2022.

The following figure shows the area in January 2021 and January 2022. The top row shows
Sentinel-1 radar images, where metal objects look bright. The bottom row shows Sentinel-2
optical images of the same area. The red outlines are the zones where pixel-patrol detected
significantly more radar return in January 2022.

![Radar and optical images of the Yelnya area in January 2021 and January 2022. In 2022, new
bright areas appear in the radar image, and rows of dark objects appear on the snow in the
optical image, at the outlined zones.](docs/images/yelna_overview.jpg)

The following figure shows close-ups of three zones. In each row, the radar images show new
strong reflectors in 2022. The optical images show rows of objects on the snow in the same
places, which were empty a year earlier. Optical images confirmed 6 of the 8 zones that had a
clear image while active.

![Close-ups of zones 1, 3, and 4. For each zone: radar in January 2021 and January 2022, and
optical images from 17 January 2021 and 12 January 2022, with the zone outlined in
red.](docs/images/yelna_zones.jpg)

The following chart shows the new (red) and removed (blue) radar-bright area of each month,
compared with the same month a year earlier. A normal month adds about 1.7 ha; a month counts
as significant above the dashed line, and the tag above it says what was found. From October
2021, the new area grows to 16.8 ha in January 2022.

![Bar chart of new and removed radar-bright area per month, from January 2021 to February
2022. New area stays below 3.1 ha until September 2021, then rises to 3.7, 7.9, 13.8, and
16.8 ha by January 2022; November to February are tagged build-up, and February 2021 is
tagged removed.](docs/images/yelna_chart.png)

Counted pass by pass inside the deployment area itself, the large objects rise from the usual
8–9 to 10–15 from late September to November 2021, and most leave in December.

![Two charts from August 2020 to April 2022. Top: large objects on each radar pass of two
orbits, usually 8 to 9, about 10 to 15 from late September to November 2021, and 1 to 5 in
January and February 2022. Bottom: objects that arrived or left since the previous pass of
the same orbit, with large departures in December 2021.](docs/images/yelna_passes.png)

pixel-patrol shows *where* new metal objects or structures appeared and *when*. At 10 m per
pixel, it can't identify or count individual vehicles.

These results come from the default detector, `classic`. The trained model that ships with
pixel-patrol (`--model learned`) finds the same build-up from October 2021, with a peak of
22.3 ha. For a comparison, see the [model's README](weights/learned-comparison/README.md).

More examples, with full reports, can be found in [examples](examples/README.md) section.

## Contents

- [Example: Yelnya, winter 2021–2022](#example-yelnya-winter-20212022)
- [Quickstart](#quickstart)
- [Common options](#common-options)
- [Use the web interface](#use-the-web-interface)
- [How pixel-patrol works](#how-pixel-patrol-works)
- [Add a model](#add-a-model)
- [Reference](#reference)

## Quickstart

This section shows you how to install pixel-patrol, sign in to the data provider, and run
your first analysis.

### Before you begin

- Install Python 3.10 or later.
- Create a free account on the [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu)
  (CDSE). pixel-patrol downloads all satellite data from CDSE through the
  [openEO](https://openeo.org) API.

### Install pixel-patrol

1. Clone the repository and go to its directory:

   ```bash
   git clone https://github.com/laimis9133/pixel-patrol.git
   cd pixel-patrol
   ```

1. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

1. Install the package:

   ```bash
   pip install -e .
   ```

   This installs the `pixel-patrol` command.

### Set up openEO credentials

pixel-patrol supports two ways to sign in to openEO. Choose one.

- **Interactive sign-in (recommended for your own computer).** You don't need to prepare
  anything. The first time you run pixel-patrol, it prints a link. Open the link, sign in
  with your CDSE account, and the run continues. pixel-patrol caches the token, so later runs
  sign in without asking.

- **Client credentials (for servers and automation).** Create an OAuth client for your CDSE
  account, as described in the
  [CDSE documentation](https://documentation.dataspace.copernicus.eu). Then save the client
  ID and secret in a text file, for example `~/openeo.cred`:

  ```text
  client id: CLIENT_ID
  client secret: CLIENT_SECRET
  ```

  Replace `CLIENT_ID` and `CLIENT_SECRET` with the values of your OAuth client. Pass the file
  with `--credentials ~/openeo.cred`, or set environment variables instead. For a template,
  see [`.env.example`](.env.example).

### Prepare a GeoJSON file

pixel-patrol needs the area of interest (AOI) as a GeoJSON file with longitude and latitude
coordinates. The file can contain a `Polygon`, a `MultiPolygon`, a `Feature`, or a
`FeatureCollection`. pixel-patrol merges all polygons in a `FeatureCollection` into one area.

To draw an area, use a tool such as [geojson.io](https://geojson.io), or draw it in the
pixel-patrol [web interface](#use-the-web-interface). The repository includes an example
area in [`examples/geojson/aoi.geojson`](examples/geojson/aoi.geojson).

Keep areas to a few square kilometers for fast results. Larger areas work, but downloads
take longer.

### Run your first analysis

1. Run pixel-patrol with your GeoJSON file and a date range:

   ```bash
   pixel-patrol GEOJSON_FILE --start START --end END --open -v
   ```

   Replace the following:

   - `GEOJSON_FILE`: the path to your GeoJSON file, for example `examples/geojson/aoi.geojson`.
   - `START`: the first month to analyze, in the format `YYYY-MM`, for example `2024-01`.
   - `END`: the last month to analyze, for example `2024-06`.

   The `--open` flag opens the report in your browser when the run finishes, and `-v` shows
   progress.

1. If pixel-patrol prints a sign-in link, open it and sign in with your CDSE account.

The first run downloads data, which can take several minutes. pixel-patrol caches every
download, so later runs over the same area and dates take seconds to a minute.

### View the results

pixel-patrol prints a summary and saves its output in
`outputs/AOI_NAME/RUN_NAME/`, where `AOI_NAME` is the name of your GeoJSON file:

| File | Contents |
|---|---|
| `report.html` | A self-contained report with the verdict, charts, maps, and images of each zone. It works offline. |
| `result.json` | All results in machine-readable form. |
| `summary.txt` | The verdict and its explanation as plain text. |

Downloads are cached in `outputs/AOI_NAME/raw/`, together with the metadata of the radar
passes (`*.orbits.json`): the orbit track, satellite, orbit direction, acquisition time (UTC),
and product ids of each pass, from the Copernicus catalogue.

## Common options

| Option | Values | Description |
|---|---|---|
| `--start`, `--end` | `YYYY-MM` or `YYYY-MM-DD` | Required. The period to analyze. A month means its first day for `--start` and its last day for `--end`. Data is available from July 2015. |
| `--analysis` | `buildup` (default), `airfield` | `buildup` looks for any activity month by month: build-up, removals, and moving objects. `airfield` looks for aircraft-sized objects on runways and aprons, and reports unusual arrivals and departures. |
| `--cadence` | `month` (default), `half-month` | For `buildup`: the length of the windows that are compared. `half-month` shows faster change, such as the last few weeks, but is noisier. |
| `--sensitivity` | `auto` (default), `normal`, `high` | `high` finds weaker and smaller changes but raises more false alarms. `auto` scans at `normal` sensitivity first and scans again at `high` if it finds nothing. |
| `--model` | `classic` (default), `learned`, a checkpoint file | The change detector. `classic` is pure math. `learned` is the [trained model](weights/learned-comparison/README.md) that ships with pixel-patrol; it needs `pip install -e ".[ml]"`. To use your own model, pass the path of its checkpoint. See [Add a model](#add-a-model). |
| `--baseline` | See the description | What to compare each month with. For `buildup`: `previous_month` (default), `first_month` (cumulative change), or `previous_year` (same month a year earlier, which cancels seasonal effects). For `airfield`: `none` (default) or `previous_year`. |
| `--output` | A directory | Where to save results and downloads. The default is `outputs`. |
| `--credentials` | A file | An openEO client-credentials file. |
| `--keep-anomalous-passes` | | Keeps radar passes that fail the [pass quality check](#radar-pass-quality). By default they are left out. The report lists them either way. |
| `--open` | | Opens the report in your browser. |
| `-v` | | Shows progress. |

Examples:

```bash
# Compare each month with the same month a year earlier
pixel-patrol site.geojson --start 2021-01 --end 2022-02 --baseline previous_year

# Use the trained model instead of the classic detector
pixel-patrol site.geojson --start 2021-01 --end 2022-02 --model learned

# Look for weak changes only, without the automatic rescan
pixel-patrol site.geojson --start 2021-01 --end 2022-02 --sensitivity high

# What happened in the last weeks? Half month by half month
pixel-patrol site.geojson --start 2026-10 --end 2026-12 --cadence half-month

# Monitor an airfield and compare with the same months a year earlier
pixel-patrol airbase.geojson --start 2024-09-01 --end 2024-11-30 \
    --analysis airfield --baseline previous_year
```

For all options, run `pixel-patrol --help`.

## Use the web interface

The web interface lets you draw an area on a map, pick dates from presets, and browse past
reports, so you don't need to write GeoJSON files or remember options.

![The web interface: a satellite map with a rectangle drawn on the Curonian Spit, and a sidebar
with the steps Area, Analysis, Dates, and Run. The Model detector is
selected.](docs/images/webui.jpg)

![The web interface: the Runs tab showing the completed high-latitude build-up analysis near
the Finland border, with the report open in the browser.](docs/images/webui2.jpg)

1. Install the web dependencies:

   ```bash
   pip install -e ".[web]"
   ```

   To also use the trained model in the web interface, install `".[web,ml]"` instead.

1. Start the server:

   ```bash
   pixel-patrol-web --open
   ```

   The interface opens at `http://127.0.0.1:8000`. To use client credentials, add
   `--credentials CREDENTIALS_FILE`. If you don't pass the flag, the server uses
   `~/openeo.cred` when that file exists.

1. In the **New analysis** tab, follow the numbered steps:

   1. **Area**: Draw a rectangle or polygon, upload a GeoJSON file, or go to coordinates.
   1. **Analysis**: Choose **Build-up check** or **Object patrol** (airfields). For a build-up
      check, also choose the detector: **Classic** or **Model**.
   1. **Dates**: Choose a preset or pick the months.
   1. **Run**: Review the plan, then click **Run analysis**.

1. Follow the job in the **Runs** tab, and open the report when the job finishes. The
   **Reports** tab lists all reports in the output directory, including those from
   command-line runs. To delete a report from disk, click its **✕** button. Downloaded images
   are kept.

Jobs run one at a time, because openEO limits the number of requests for each account.

To work on the interface without downloading data, start the server with `--fake`. The fake
server creates placeholder reports immediately.

## How pixel-patrol works

This section describes the data flow and how pixel-patrol recognizes changes in the images.

### Data flow

Every run goes through the same steps:

```text
GeoJSON + dates
   │
   ▼
1. Download         Sentinel-1 and Sentinel-2 for the area plus 300 m around it,
                    one request per quarter, cached as netCDF files
   │
   ▼
   │
   ▼
   Check passes     radar passes whose whole scene is far off their orbit track's
                    usual level are left out
   │
   ▼
2. Detect change    a change detector compares the radar images of each month with
                    the baseline and scores every pixel; large objects are followed
                    from one radar pass to the next
   │
   ▼
3. Decide           noise floor, zones, optical check, verdict (build-up, possible
                    build-up, significant activity, or none)
   │
   ▼
4. Report           report.html, result.json, summary.txt
```

The code follows the same structure:

| Step | Code |
|---|---|
| Command line and run | `src/pixel_patrol/cli.py`, `src/pixel_patrol/pipeline.py` |
| Download and cache | `src/pixel_patrol/data/` |
| Check passes | `src/pixel_patrol/analysis/passqc.py` |
| Detect change | `src/pixel_patrol/analysis/change.py`, `objects.py`, `src/pixel_patrol/ml/` |
| Decide | `src/pixel_patrol/analysis/buildup.py`, `optical.py`, `verdict.py`, `airfield.py` |
| Report | `src/pixel_patrol/report/` |

### How radar images show change

A radar satellite sends a microwave pulse and measures how much of it comes back, called
*backscatter*. Smooth surfaces such as water, concrete, and asphalt reflect the pulse away
from the satellite and look dark. Metal objects and buildings form corners that reflect the
pulse straight back, so they look very bright. Vehicles, containers, and equipment therefore
show up clearly, by day or night and through clouds.

Sentinel-1 measures two *polarizations*: VV and VH. VH responds strongly to complex objects,
such as rows of vehicles, tents, and stacked material.

Single radar images are grainy. This random noise is called *speckle*. Weather, soil
moisture, and snow also change the backscatter. To separate real changes from these effects,
pixel-patrol combines all passes of a month into a median image, and then applies the
following steps.

### Radar pass quality

Some radar products are wrongly calibrated or damaged, for example by radio interference
from ground transmitters. Such a pass can be several decibels brighter everywhere, and the
runways and roads in it fade away. To the detectors this looks like new radar-bright area,
or like objects that appear and disappear.

Before any analysis, pixel-patrol compares every pass with the other passes of the same
orbit track: the median backscatter (VH) of the whole scene against the usual level of that
track. A pass more than 3.5 dB brighter or more than 6 dB darker is left out. Weather moves
the whole scene by less: wet snow darkens it by up to about 4 dB. Passes that cover less
than 30% of the area are not judged.

The report's **Radar data quality** section shows every pass, coloured by satellite, and
lists the passes that were left out, with their satellite, orbit, direction, and time. When
anomalous passes keep coming from one date on, the report names that date: a lasting change
in the data, not chance. `result.json` has the check of every pass under `pass_quality`.

In late 2026, for example, many Sentinel-1C and Sentinel-1D passes over parts of western
Russia were 4 to 34 dB too bright. Before this check, they produced false build-ups of up to
40 ha at single airfields.

### How the build-up analysis recognizes changes

The `buildup` analysis looks for any activity, not only build-up. It works on *windows*:
calendar months by default, or half months with `--cadence half-month`.

1. **Download with context.** pixel-patrol downloads the area plus 300 meters around it,
   because the filters in the next step need surroundings. It only reports changes inside
   your area.

1. **Score the change of each pixel.** The change detector compares each month with its
   baseline. The default detector, `classic`, does the following:

   1. It compares passes from the same orbit track only. The satellite views the ground from
      different angles on different tracks, and metal objects look very different from each
      angle. pixel-patrol identifies the track by the relative orbit of each pass, which it
      looks up in the CDSE catalogue. If the catalogue can't be reached, it guesses the
      track from the date, which is wrong across changes of the satellite constellation such
      as the one in June 2026.
   1. It computes the difference of the median backscatter in decibels (dB) for VV and VH.
   1. It removes the overall shift of the image, which comes from snow or soil moisture.
   1. It removes patterns larger than about 300 meters, such as fields drying out.

   A pixel counts as changed if its backscatter increases or decreases by more than 4 dB
   (3 dB at high sensitivity).

1. **Measure the noise floor.** pixel-patrol splits the passes of each month into two halves,
   alternating within each orbit track. Nothing real changes between the halves of one
   month, so any "change" between them comes from speckle and weather. The largest group of
   changed pixels between the halves is the month's *noise floor*. A real change must cover
   a larger area than the noise floor to count.

   Something that happens inside the month, such as equipment that arrives in mid-month,
   also makes the halves differ and would raise the month's own bar. pixel-patrol therefore
   also measures the noise floor of the same month one and two years earlier, with the same
   number of passes per orbit track, and caps the month's noise floor at twice that. A half
   month often has only one pass per orbit track, too few to split; it then uses the noise
   floor of earlier years, or the median noise floor of the windows that could be split.
   For this, pixel-patrol downloads radar images from two years before the study period.

1. **Leave out vegetation.** Metal and structures change both polarizations: VV, which
   responds to corners such as vehicle sides and walls, and VH. Growing crops, harvest, and
   forest change mostly VH. A group of changed pixels whose VV change is less than 10% of its
   VH change doesn't count, and the report lists it as vegetation-like change.

1. **Form zones.** pixel-patrol merges the significant changes of all months into numbered
   zones. For each zone, it records when the zone first changed, when the change was
   strongest, and whether the zone is still active at the end of the period.

1. **Check the optical images.** For each month that a zone is active, pixel-patrol selects
   the clearest Sentinel-2 image. It measures the fine texture inside the zone, relative to a
   ring around the zone. Rows of vehicles or containers create a fine, high-contrast
   texture, while fields, forest, and snow are smooth. If the texture ratio grows compared
   with the images before the zone became active, the optical images *confirm* the change.
   Because the zone is always compared with its own surroundings in the same image,
   differences in season, snow, and light cancel out.

1. **Follow large objects pass by pass.** Single vehicles and aircraft cover a few pixels and
   may stay only days, too little for the monthly comparison. pixel-patrol therefore compares
   every radar pass with the previous pass of the same orbit track, up to 25 days earlier:

   - An *object* is a compact group of pixels, up to 1 hectare, whose VV backscatter is at
     least 8 dB above its 90 m surroundings.
   - An object that is there now, where the previous pass showed nothing brighter than 5 dB
     above the surroundings, *arrived*. An object that was there before and is gone now
     *left*. Objects that only got a little weaker or stronger count neither way, so
     buildings and masts don't flicker in and out.
   - Pass pairs whose overall backscatter shifted by more than 2 dB in VH or 1.5 dB in VV
     are *weather-affected* (wet snow, frost, rain) and don't count, nor does the next pair
     on the same orbit (objects whose arrival didn't count can't leave either). Weather makes
     reflectors flicker both ways; a convoy arriving looks the same from every angle. So a
     weather-affected pair still counts if its change is one-sided (at least 6 arrivals or
     departures, and twice as many as the other way) and another orbit track saw the same
     within 7 days.
   - On quiet farmland and forest, about 0.4 arrivals or departures happen by chance per
     square kilometer and pass pair. A pass is *unusual* if its arrivals or departures are
     far above what its orbit track usually shows in this area: at least 6, very unlikely
     at the usual rate, and 1.5 times more than the busiest normal passes. This way the
     routine traffic of a road, a town, or an airfield isn't reported every time. A window
     also counts when its arrivals or departures together are very unlikely given what its
     passes usually show and clearly above chance, even if no single pass stands out.
   - The *level* is the number of movable objects standing in the area on a pass. Each
     orbit track's usual level comes from the year before the study period. A window has
     *more objects than usual* (or fewer) when at least three passes, and the passes of every
     orbit that saw the window at least twice, are at least 5 objects, 2 standard
     deviations, and 1.5 times above (below) their usual level. Vehicles parked en masse or
     aircraft deployed show up this way even when they arrived over many passes.
   - An area with many movable reflectors per square kilometre, such as a town, is
     *cluttered*, and its object evidence is weak. Clutter is judged on the year before the
     study period, so a build-up doesn't make its own site look like a town.

1. **Reach a verdict.** A window is an *arrival window* when all of the following are true:

   - The new radar-bright area is at least 2.5 times that of a typical window.
   - The new area is at least twice the area that disappeared in the same window.
   - The new area is at least 2 hectares, or 10% of a small area.

   A *removal window* is the same with new and disappeared area swapped. A window where both
   much appeared and much disappeared means that things *moved around*. pixel-patrol then
   decides, strongest first:

   - **BUILD-UP DETECTED**: at least two consecutive arrival windows.
   - **POSSIBLE BUILD-UP DETECTED**: a single arrival window whose new area stays, or that
     is the last window; a *gradual build-up*, where with the `previous_month` baseline two
     or more consecutive windows each add at least 0.5 ha (and little disappears) and
     together reach an arrival window's minimum (three or more windows reaching twice the
     minimum count as a build-up); or more objects than usual standing in the area.
   - **SIGNIFICANT ACTIVITY DETECTED**: a removal window; an arrival whose area disappears
     again later (it *came and went*); a window where things moved around; unusual passes
     or windows of large objects; or fewer objects than usual. In an area without routine
     traffic, a window with clearly more object movements than chance also counts.
   - **NO SIGNIFICANT ACTIVITY**: none of these.

1. **Rescan if needed.** With `--sensitivity auto`, if the normal scan finds nothing,
   pixel-patrol scans again at high sensitivity. With the `previous_month` baseline, it also
   compares every month with the first month, which reveals slow change. A result that only
   the rescan finds is marked **LOW-CONFIDENCE** in the report.

### How the airfield analysis recognizes objects

1. **Find the hard surfaces.** Runways, taxiways, and aprons have little vegetation in the
   optical images and look dark in radar. pixel-patrol keeps the largest such surfaces and
   fills holes the size of an aircraft.
1. **Detect objects on each date.** In radar, an object is a compact group of pixels much
   brighter than the apron on that date. In optical images, an object must differ from the
   apron *and* from how that pixel usually looks, so runway markings don't count.
1. **Group detections into parking positions.** pixel-patrol groups detections by location
   and computes how often each position is occupied. A position occupied on most dates is
   *long-term*; others are *intermittent*. A position that both radar and optical images
   detected within a few days is *confirmed*.
1. **Follow arrivals and departures.** As in the build-up analysis, every radar pass is
   compared with the previous pass of the same orbit track. Aircraft come and go on any
   airfield, so the verdict is **SIGNIFICANT ACTIVITY DETECTED** only for passes with
   unusually many arrivals or departures.

### Limitations

- Sentinel pixels are 10 by 10 meters. pixel-patrol shows where something large and metallic
  appeared. It doesn't count single vehicles or identify aircraft types.
- Wet snow, thaw, and flooding change the radar backscatter and can cause false alarms,
  especially in winter.
- Farmland changes with the season. Ploughing, sowing, and harvest can look like new or
  removed radar-bright area that the vegetation filter doesn't catch. The
  `previous_year` baseline doesn't remove this: crop rotation makes fields differ from year
  to year as well. Check the optical images of zones in fields.
- Before mid-2017 there are no two earlier years of radar data, so early months rely on
  their own noise floor, which a fast change inside the month can raise.
- Roads, railways, and towns have traffic. The object analysis treats regular traffic as
  routine, but unusual traffic, such as harvest machinery, is reported as activity.
- Sea ice and changing water levels look like change along coasts, rivers, and around
  islands. Keep areas to land where possible.
- There is no ground truth. Always check the zone images in the report.

## Add a model

pixel-patrol separates *change detection*, which a model can replace, from the *decision*
steps, which every model shares. This section describes the interface between them, how to
train and use the included contrastive model, and how to add your own detector.

### The change detector interface

A change detector compares the radar images of two periods and returns a score for every
pixel. All the steps after it work the same way for every detector, including the noise
floor. Because pixel-patrol measures the noise floor with the same detector, a detector that
reacts to speckle raises its own bar for what counts as change.

The interface is the `ChangeDetector` protocol in
[`src/pixel_patrol/analysis/change.py`](src/pixel_patrol/analysis/change.py). A detector has
the following members:

| Member | Description |
|---|---|
| `name` | A short identifier, for example `"classic"`. pixel-patrol uses it in the run directory name. |
| `unit` | The unit of the scores, for example `"dB"`. The report shows it. |
| `border_px` | The width, in pixels, of the image border where results aren't reliable. Use half the size of the area that the detector looks at around each pixel. |
| `threshold(sensitivity)` | Returns the score above which a pixel counts as changed, for `"normal"` or `"high"` sensitivity. |
| `compare(before, after, valid)` | Returns a `ChangeMap` for two stacks of Sentinel-1 images. `valid` marks the pixels with data in both periods. Scores outside `valid` must be zero. |

A `ChangeMap` contains four arrays with the shape of the image:

- `increase`: the score for more radar return than before, such as new objects.
- `decrease`: the score for less radar return than before, such as removed objects.
- `vv_db` and `vh_db`: the change of backscatter in dB. The report uses these values, and
  pixel-patrol uses `vh_db` to decide whether a zone is active.

pixel-patrol includes the following detectors:

| `--model` | Detector | How it scores change |
|---|---|---|
| `classic` | `RadarDifferenceDetector` | The filtered difference of the median backscatter in dB. It needs no training. |
| `learned` | `ContrastiveDetector` | The score of a trained neural network that compares both periods. It uses the checkpoint in [`weights/learned-comparison/`](weights/learned-comparison/README.md). |
| A checkpoint file | `ContrastiveDetector` | The same, with a model that you trained. |

### Train and use the contrastive model

The included model is a small neural network, the *SAR encoder*, that pixel-patrol trains
with *contrastive learning* on radar images. To use the trained model that ships with
pixel-patrol, install the machine learning dependencies and pass `--model learned`. The rest of
this section shows how to train your own. You don't need labeled data: pixel-patrol trains on
the radar data that earlier runs downloaded.

#### Before you begin

- Install the machine learning dependencies:

  ```bash
  pip install -e ".[ml]"
  ```

  For a smaller, CPU-only installation of PyTorch, first run
  `pip install torch --index-url https://download.pytorch.org/whl/cpu`.

- Run pixel-patrol over several areas and periods to collect training data. Each run caches
  its Sentinel-1 downloads in `outputs/AOI_NAME/raw/`. Varied areas, such as cities,
  industrial sites, fields, forest, and areas with snow, give a better model.

#### Train the model

1. Run the training command:

   ```bash
   pixel-patrol-train --data DATA_DIR --output CHECKPOINT_FILE --epochs EPOCHS -v
   ```

   Replace the following:

   - `DATA_DIR`: the directory to search for cached Sentinel-1 downloads, for example
     `outputs`.
   - `CHECKPOINT_FILE`: where to save the trained model, for example
     `weights/sar_contrastive.pt`.
   - `EPOCHS`: the number of training rounds, for example `20`.

   If some of your areas have constant activity, such as ports, add
   `--busy AREA_NAME [AREA_NAME ...]`. The training then never treats two different months of
   these areas as an example of "no change".

   To also train on real construction, add `--construction GEOJSON_FILE`, a file with the
   outlines of construction sites whose downloads are in `DATA_DIR`. For the format and the
   included example, `examples/geojson/construction_sites.geojson`, see
   [docs/machine-learning.md](docs/machine-learning.md#real-construction-sites).

   The command prints the number of training areas, the loss of each epoch, and the
   calibrated thresholds. Preparing the image crops takes most of the time: with 16 workers
   and a GPU, an epoch of the default size takes about 20 seconds.

1. Run an analysis with the trained model:

   ```bash
   pixel-patrol GEOJSON_FILE --start START --end END --model CHECKPOINT_FILE
   ```

   The run directory name ends with `model-` followed by the checkpoint name, so results of
   different models don't overwrite each other.

1. Compare the report with a run of the `classic` detector over the same area and dates.

The training command has the following options:

| Option | Default | Description |
|---|---|---|
| `--data` | `outputs` | The directory to search for `*_s1_*.nc` files. |
| `--output` | `weights/sar_contrastive.pt` | The checkpoint file to write. |
| `--busy` | None | Areas with constant activity, such as ports. Their months are never compared with each other in training. |
| `--construction` | None | A GeoJSON file with outlines of real construction sites to train on. |
| `--comparison` | `learned` | How two images are compared: `learned`, with a small trained network, or `distance`, the distance between their embeddings. |
| `--variation` | Off | Also give the learned comparison each difference relative to the usual variation of the pixel. |
| `--epochs` | `20` | The number of epochs. |
| `--batch-size` | `32` | The number of image crops in each training step. |
| `--crops-per-epoch` | `2400` | The number of random crops in each epoch. |
| `--learning-rate` | `0.003` | The peak learning rate of the AdamW optimizer. |
| `--workers` | Up to `8` | The number of processes that prepare image crops. |
| `--device` | `auto` | `cpu`, `cuda`, or `auto`, which uses a GPU when one is available. |
| `--seed` | `0` | The random seed, for reproducible training. |

#### How the training works

The training code is in
[`src/pixel_patrol/ml/`](src/pixel_patrol/ml/). It works as follows:

1. **Draw pairs of images that show no change.** Each pair shows the same place from the same
   orbit track, which is exactly what the detector compares later. The two images are medians
   of two random groups of passes, either of one month or of two different months. They
   differ in speckle, weather, moisture, and season, which a change detector should ignore.
   Areas marked with `--busy` only give pairs within one month.
   (Code: `ml/contrastive/pairs.py`.)

1. **Insert changes.** In most pairs, the training adds the radar signature of bright places,
   such as buildings and metal, to one of the images, with a random position, shape, and
   strength. The signatures come from the training images themselves. This way, the model
   sees examples of real-looking change, and pixel-patrol knows which pixels changed. With
   `--construction`, about a third of the pairs come from real construction sites instead.

1. **Augment the pairs.** Each training step uses random 96 x 96 pixel crops. Both images of
   a pair get the same rotation and flip. One image also gets a random brightness shift,
   which the model learns to ignore.

1. **Compute embeddings.** The SAR encoder turns each image into an *embedding* for every
   pixel: a list of 32 numbers that describes the pixel and about 330 meters around it. The
   encoder is a fully convolutional network with dilated convolutions.
   (Code: `ml/contrastive/encoder.py`.)

1. **Compare the embeddings.** A second, smaller network sees both embeddings of a pixel and
   the measured difference in dB. It scores whether the pixel became brighter or darker.
   (Code: `ml/contrastive/comparison.py`.)

1. **Apply the loss.** The loss rewards correct "brighter", "darker", and "unchanged" scores.
   It also rewards embeddings that are similar where nothing changed and different where
   something did. A small extra term, called *InfoNCE*, keeps the embeddings of different
   places apart. (Code: `ml/contrastive/loss.py`.)

1. **Calibrate the thresholds.** pixel-patrol keeps the right-hand third of every image
   aside. After training, it scores no-change pairs from these parts. The `normal` threshold
   is the score that only 0.5% of these pixels exceed; the `high` threshold is the score that
   2% exceed.

1. **Save a checkpoint.** The checkpoint file contains the network architecture, the trained
   weights, the thresholds, and notes about the training run. (Code:
   `ml/contrastive/checkpoint.py`.)

When you run an analysis with the checkpoint, the `ContrastiveDetector` embeds the median
image of each period for each orbit track, and compares them. The change score of a pixel is
the average over the tracks that cover it. Checkpoints trained with `--comparison distance`,
and older ones, use the *cosine distance* between the embeddings. For these, the `classic`
detector decides whether the change is an increase or a decrease, and pixels whose
backscatter changed by less than 1.5 dB don't count.

For design decisions and open questions, such as evaluation data and other kinds of training
pairs, see [docs/machine-learning.md](docs/machine-learning.md).

### Add your own detector

To add a detector that doesn't need a checkpoint file, do the following:

1. Create a class with the members of the `ChangeDetector` protocol. The following example
   flags changes of VH backscatter only:

   ```python
   from dataclasses import dataclass

   import numpy as np

   from pixel_patrol.analysis.change import ChangeMap, Sensitivity, track_matched_difference_db
   from pixel_patrol.data.stack import ImageStack


   @dataclass(frozen=True)
   class VhOnlyDetector:
       """Flags changes of VH backscatter only."""

       name: str = "vh-only"
       unit: str = "dB"
       border_px: int = 0

       def threshold(self, sensitivity: Sensitivity) -> float:
           return 3.0 if sensitivity == "high" else 4.0

       def compare(self, before: ImageStack, after: ImageStack, valid: np.ndarray) -> ChangeMap:
           vv_db = np.where(valid, track_matched_difference_db(before, after, "VV"), 0.0)
           vh_db = np.where(valid, track_matched_difference_db(before, after, "VH"), 0.0)
           return ChangeMap(
               increase=np.maximum(vh_db, 0.0),
               decrease=np.maximum(-vh_db, 0.0),
               vv_db=vv_db,
               vh_db=vh_db,
           )
   ```

1. Register the class in the `DETECTORS` dictionary in
   `src/pixel_patrol/analysis/change.py`:

   ```python
   DETECTORS = {CLASSIC: RadarDifferenceDetector, "vh-only": VhOnlyDetector}
   ```

1. Run pixel-patrol with the new name:

   ```bash
   pixel-patrol GEOJSON_FILE --start START --end END --model vh-only
   ```

1. Add a test with synthetic data. For an example, see `test_readme_detector_example` in
   `tests/test_change.py`, which tests the code in this section.

To add a detector that loads trained weights, follow the pattern of `ContrastiveDetector` in
`src/pixel_patrol/ml/contrastive/detector.py`: give it a `load` method that reads the
checkpoint, and call it from `load_detector` in `analysis/change.py`.

## Reference

### Project layout

| Path | Contents |
|---|---|
| `src/pixel_patrol/cli.py` | The `pixel-patrol` command. |
| `src/pixel_patrol/pipeline.py` | One run from download to report. |
| `src/pixel_patrol/settings.py` | openEO connection and credentials. |
| `src/pixel_patrol/data/` | The AOI, time windows, downloads with cache, and image stacks. |
| `src/pixel_patrol/analysis/` | The change detector interface, radar and optical helpers, the activity (build-up) analysis, object movements, the verdict, and the airfield analysis. |
| `src/pixel_patrol/ml/` | The contrastive SAR encoder and the `pixel-patrol-train` command. |
| `src/pixel_patrol/report/` | Figures, the location map, and the HTML reports. |
| `src/pixel_patrol/web/` | The web interface and its API (`pixel-patrol-web`). |
| `weights/learned-comparison/` | The trained model behind `--model learned`. Git ignores everything else in `weights/`. |
| `tests/` | Tests on synthetic data, including complete runs with a simulated download. |
| `examples/` | Example areas (`geojson/`) and full reports of real runs (`reports/`). |
| `docs/` | Design notes and the README images. |
| `tools/` | Optional helper scripts, such as `report_to_markdown.py`, which turns a `report.html` into Markdown with separate images. |

### Environment variables

| Variable | Description |
|---|---|
| `OPENEO_CLIENT_ID`, `OPENEO_CLIENT_SECRET` | The ID and secret of an OAuth client, for sign-in without interaction. |
| `OPENEO_CREDENTIALS_FILE` | A file with the ID and secret, in the same format as `--credentials`. |
| `OPENEO_BACKEND_URL` | The openEO back end. The default is `openeo.dataspace.copernicus.eu`. |
| `OPENEO_PROVIDER_ID` | The sign-in provider of the back end, for example `CDSE`. |

### Development

To set up a development environment and check your changes, run the following commands:

```bash
pip install -e ".[dev,ml,web]"
pre-commit install                                              # checks before every commit
ruff check . && ruff format --check . && mypy               # style, docstrings, types
pytest                                                          # tests
```

The code follows PEP 8, PEP 257, and PEP 484, and CI checks every change. For the coding
conventions, see [CONTRIBUTING.md](CONTRIBUTING.md).
