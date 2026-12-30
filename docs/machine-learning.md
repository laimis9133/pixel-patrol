# Machine learning design notes

This document describes how models fit into pixel-patrol, the design of the contrastive SAR
encoder, and the open questions for its next development steps. For instructions on training
and using a model, see [Add a model](../README.md#add-a-model) in the README.

## Where a model fits

pixel-patrol splits every build-up analysis into two parts:

- **Change detection** turns the Sentinel-1 images of two periods into a score for every
  pixel. A model can replace this part.
- **Decision** applies the threshold, measures the noise floor, forms zones over time, checks
  the zones in optical images, and reaches a verdict. Every detector shares this part.

The interface between the two parts is the `ChangeDetector` protocol in
`src/pixel_patrol/analysis/change.py`. The README describes its members.

The noise floor calibrates every detector to the data. For each month, pixel-patrol also
uses the detector to compare the two halves of the month's passes, where nothing real
changed. The largest group of changed pixels between the halves sets the smallest area that
counts as change in that month. A detector that reacts to speckle or weather therefore raises
its own bar.

The airfield analysis doesn't use a change detector. Its object detectors, `detect_s1` and
`detect_s2` in `src/pixel_patrol/analysis/airfield.py`, are the place to add a trained object
detection model later.

## The contrastive SAR encoder

The code is in `src/pixel_patrol/ml/contrastive/`:

| File | Contents |
|---|---|
| `encoder.py` | `SarEncoder`, a fully convolutional network. Its dilated 3 x 3 convolutions give each pixel a view of 33 pixels (about 330 meters), and it outputs an embedding of unit length for each pixel. `encoder_input` converts a stack of images into the normalized median VV and VH backscatter in dB. |
| `pairs.py` | The training data. `Site` holds the passes of one area by month and orbit track. `ChangePairs` draws crops of two groups of passes of one track, inserts changes, and labels the pixels as changed, unchanged, or uncertain. |
| `comparison.py` | `ChangeComparison`, a small network that sees both embeddings of a pixel and the measured difference in dB, and scores "became brighter" and "became darker". `difference_input` computes the difference, and leaves out pixels that a track doesn't cover in both periods. |
| `loss.py` | The comparison loss classifies every pixel as brighter, darker, or unchanged. The change loss works on the embeddings: embeddings of a pixel must be close where nothing changed and far apart where a change was inserted. A small pixel-level InfoNCE term keeps different places apart. |
| `checkpoint.py` | The versioned checkpoint format: architecture, weights, calibrated thresholds, and training notes. |
| `detector.py` | `ContrastiveDetector`, which embeds both periods for each orbit track, runs the comparison, and averages the scores of the tracks that cover a pixel. Checkpoints without a comparison use the cosine distance between the embeddings instead. The `classic` detector then decides whether a change is an increase or a decrease; pixels that changed by less than 1.5 dB have no direction and don't count. |

The training command, `pixel-patrol-train`, is in `src/pixel_patrol/ml/train.py`.

### How the training pairs are made

The pairs match what the detector does: both images come from the same orbit track, and each
is the median of only a few passes. An earlier version compared medians over all tracks, and
its thresholds were far too low for the noisier images of a single track.

- **Unchanged pixels** come from two groups of passes of one month, or of two different
  months. Pairs across months teach the model to ignore seasons, such as snow and crops.
  They can also contain real change. Mark places where that is likely, such as ports, with
  `--busy`.
- **Changed pixels** come from insertions: backscatter of bright places in the training
  images, multiplied by a random strength, is added to one image. A pixel is labeled as
  changed if the insertion made it at least 3 dB brighter, and as unchanged below 0.5 dB.
  The loss doesn't use pixels in between.
- **Construction** comes from real sites outlined by hand on optical images
  (`--construction`). Each site has passes from before, during, and after the work. Inside
  the outline, pixels that changed by at least 3 dB count as brighter or darker, and the loss
  doesn't use the rest. Away from the outline, everything counts as unchanged.

The insertions are simulated, and the outlines cover only a few kinds of construction. The
insertions look like new structures or material, but they don't cover
every kind of real change. Always compare a new checkpoint with the `classic` detector on real
areas that weren't used for training.

### Real construction sites

`examples/geojson/construction_sites.geojson` has the outlines of five factories and one tunnel site
that were built between 2018 and 2024, drawn by eye on optical images. Every feature has two
properties:

- `site`: the name of the area. The Sentinel-1 downloads must start with this name.
- `kind`: `construction`, or `ignore` for places that may have changed too.

Each site needs passes from at least two calendar quarters. The included outlines were made
for the following quarters, plus one about halfway between them:

| Site | Before | After |
|---|---|---|
| `arnstadt_catl` | 2019 Q3 | 2021 Q2 |
| `biskupice_lg` | 2018 Q3 | 2021 Q3 |
| `debrecen_catl` | 2022 Q3 | 2024 Q3 |
| `god_samsung` | 2018 Q3 | 2021 Q3 |
| `ivancsa_sk` | 2021 Q2 | 2023 Q2 |
| `rodby_tunnel` | 2021 Q2 | 2023 Q2 |

### How the thresholds are calibrated

The right-hand third of every training image is held out. After training, pixel-patrol draws
no-change pairs from these parts, within and across months, and computes their change scores:

- The `normal` threshold is the score that 0.5% of these pixels exceed.
- The `high` threshold is the score that 2% of these pixels exceed.

The noise floor then decides which groups of pixels above the threshold are large enough to
count.

## Evaluation on construction sites

Four construction sites were kept out of training and out of every design decision: Szeged,
Sagunto, Savannah, and Austin. The outlines were drawn on optical images before any detector
was run. The table shows the area flagged between the quarter before and the quarter after
construction, inside and outside the outlines:

| Detector | Inside | Outside |
|---|---|---|
| `classic` | 294 ha | 106 ha |
| Encoder with cosine distance | 350 ha | 6 ha |
| Encoder with learned comparison | 367 ha | 10 ha |

When the thresholds are set so that each detector flags 0.2% of the area outside, they find
3.9%, 24.5%, and 30.9% of the area inside, averaged over the sites. The outlines include
ground that didn't change, so 100% isn't possible.

The evaluated model was trained before a small fix to the construction labels (ground that a
track doesn't cover could count as change). Retraining with the fix scored slightly lower on
three development sites.

These sites have now been looked at. Use new ones to evaluate the next design.

## Training data

Every analysis caches its downloads, so the training data grows as you use pixel-patrol. To
build a dedicated training set, run analyses over representative areas and seasons: cities,
industrial and military sites, farmland, forest, and areas with snow. You can also download
data directly with `SentinelClient.fetch_s1` in `src/pixel_patrol/data/sentinel.py`.

## Open questions

The following questions are open for the next development steps:

- **Evaluation.** Comparing detectors requires examples of known changes, and of known
  non-changes such as snow, floods, and harvests. The synthetic data in `tests/synthetic.py`
  is a start. A small set of labeled examples from past reports would be better.
- **Training pairs.** Pairs across months can contain slow real change, which the model then
  learns to ignore. Pairs of the same month in different years are not used yet.
- **Inputs.** The encoder only uses median VV and VH backscatter. Dividing the difference by
  the usual variation of a pixel (`--variation`) didn't help in a first test with two seeds:
  the models found less at the same false alarm rate. Other candidates are quantiles, separate
  ascending and descending orbits, and Sentinel-2 bands.
- **Slow change.** Construction that grows a little each month can stay below the threshold
  when a month is compared with the one before. Looking at several months together could help.
- **Architecture.** The small network runs well on a CPU. A pretrained SAR foundation model
  could replace `SarEncoder` behind the same checkpoint format.
- **Thresholds.** With labeled data, the thresholds could target a chosen false alarm rate
  per square kilometer.
