# Learned comparison model

`sar_contrastive_learned_comparison.pth` is the trained model behind `--model learned` and the
**Model** option of the web interface. It ships with pixel-patrol, so you don't need to train
anything to try it:

```bash
pip install -e ".[ml]"
pixel-patrol examples/geojson/yelnya.geojson --start 2021-01 --end 2022-02 \
    --baseline previous_year --model learned
```

| | |
|---|---|
| Input | Sentinel-1 VV and VH backscatter at 10 m, which pixel-patrol downloads |
| Size | 67,425 parameters (encoder 38,976, comparison 28,449), 284 KB. Runs on a CPU |
| Thresholds | 0.6297 at normal sensitivity, 0.2474 at high sensitivity |
| Training | 20 epochs on 16 areas in Europe, 6 of them with outlined construction sites |
| Checkpoint format | Version 2, needs pixel-patrol 0.3.0 or later |

For the design and the training method, see
[Machine learning design notes](../../docs/machine-learning.md).

## Before and after: Yelnya, winter 2021–2022

This is the [example from the main README](../../README.md#example-yelnya-winter-20212022),
analyzed with this model. Its verdict:

> **BUILD-UP DETECTED:** October 2021 – January 2022, peak 22.3 ha of new
> metal/structure-like radar returns in January 2022.

![Radar and optical images of the Yelnya area in January 2021 and January 2022, with the zones
that the model reports outlined in red on the 2022 images.](yelnya_before_after.jpg)

![Bar chart of new and removed radar-bright area per month with the model. New area rises from
0.4 ha in September 2021 to 22.3 ha in January 2022.](yelnya_chart.png)

The same images, analyzed with both detectors:

| | `classic` | `learned` |
|---|---|---|
| Build-up | November 2021 – February 2022 | October 2021 – January 2022 |
| New area, October 2021 | 3.7 ha | 5.0 ha |
| New area, November 2021 | 7.8 ha | 10.1 ha |
| New area, December 2021 | 10.6 ha | 20.6 ha |
| New area, January 2022 (peak) | 16.8 ha | 22.3 ha |
| New area, February 2022 | 4.8 ha | 2.2 ha |
| Typical month | 1.7 ha | 1.6 ha |
| Zones confirmed by optical images | 7 of 8 | 8 of 10 |

There is no ground truth for this area, so more area doesn't mean better. Zone 5 of the model
(8 ha, January to June 2021) is the least certain: the average backscatter changed by only
1.4 dB, and no optical image confirms it.

## Test on construction sites

Four construction sites were kept out of training. The table shows the area flagged inside and
outside their outlines:

| Detector | Inside | Outside |
|---|---|---|
| `classic` | 294 ha | 106 ha |
| `learned` | 367 ha | 10 ha |

## Known limits

- Slow construction can stay below the threshold when each month is compared with the one
  before. Use `--baseline first_month` or `previous_year` to look for it.
- The model was trained before a small fix to the construction labels. Retraining with the fix
  scored slightly lower on three development sites, so this version was kept.
