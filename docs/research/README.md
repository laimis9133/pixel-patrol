# Research: learned area activity recognition

This branch collects the research on a learned model that recognizes activity in an area:
vehicle parks, tent camps, parked aircraft, depots, and new structures that appear in or
leave an area over weeks and months. The goal is a model that works on free Sentinel-1 radar
data, scans large areas tile by tile, and finds a build-up with fewer false alarms than the
classic detector in pixel-patrol 0.5.0.

The documents:

| Document | Contents |
|---|---|
| [`buildup-activity-model.md`](buildup-activity-model.md) | The current model: dataset, architecture, evaluation against classic 0.5.0, large-area scanning, and limitations |

## What the research aims at

The target is the kind of build-up that public satellite imagery showed around Ukraine in
the winter of 2021–2022: large numbers of vehicles, tents, and equipment that arrive at
training grounds and airfields over a few months, and then leave. pixel-patrol should flag
such an area on its own, give the months and the outlines of the activity, and stay quiet in
areas where only crops, snow, moisture, or normal traffic change.

The main questions are the following:

- Can a model learn the normal radar signature of each place, so that one threshold works
  for cities, fields, forests, and military sites alike?
- Can synthetic objects inserted into real radar images replace the large labeled datasets
  that are not available for this task?
- Can the model follow objects from one radar pass to the next, and not only compare
  monthly averages?
- Does a learned model find more reported events than the classic detector at the same or a
  lower false alarm rate?

## Inspiration

The following articles shaped the approach:

| Source | What it shows | How it is used here |
|---|---|---|
| Spanier, Hoeser, Kuenzer: [Deep learning-based object detection of offshore platforms on Sentinel-1 imagery and the impact of synthetic training data](https://arxiv.org/pdf/2511.04304) | A YOLOv10 detector for offshore platforms on Sentinel-1. Adding synthetic objects to real images raised the F1 score from 0.85 to 0.90, and the model transferred to regions that were not used for training. | Synthetic vehicle parks, tent camps, aircraft, buildings, and depots are inserted into real radar images to train the activity models. The evaluation holds out whole sites, not just images. |
| Mestre-Quereda, Lopez-Sanchez: [Deep learning based speckle filtering for polarimetric SAR images. Application to Sentinel-1](https://arxiv.org/pdf/2408.15678) | A CNN that removes speckle from dual-polarization Sentinel-1 images. A change detection step keeps areas with real change out of training, so the network learns only the noise. | Change-aware training: two halves of the same month's passes show the same ground with different noise, and the model learns to treat their differences as noise, not as change. Both VV and VH are used. |
| Grahn, Bianchi: [Recognition of polar lows in Sentinel-1 SAR images with deep learning](https://arxiv.org/pdf/2203.16401) | A labeled Sentinel-1 dataset built from an external reference (ERA5), and a classifier that works even when the feature is cropped or partly covered. | A dedicated, reusable Sentinel-1 dataset with labeled events and matched control areas, and a model that must work when the activity is only partly inside the tile. |
| Mullissa, Saatchi: [Sentinel-1 SAR based weakly supervised learning for tropical forest mapping](https://arxiv.org/html/2408.00107v2) | Good maps from a few precise labels plus many noisy ones, without manual annotation. | Self-supervised and weakly supervised training: a few dated events, many weak labels from public reporting, and large amounts of unlabeled radar data. |
| RFE/RL: [In photos: new images capture Russia massing weaponry around Ukraine](https://www.rferl.org/a/satellite-photos-russia-ukraine-troop-buildup/31662944.html) (February 2022) | Satellite photos from February 2022 and earlier of a large build-up of military hardware near the Ukrainian border, some of it in Belarus. | The kind of activity the model should find, and a public reference for the months and places of reported build-ups. |

## Status

The research is in progress. The current model, its results, and its limitations are in
[`buildup-activity-model.md`](buildup-activity-model.md). It is not part of the
`pixel-patrol` command yet; the next steps are listed at the end of that document.
