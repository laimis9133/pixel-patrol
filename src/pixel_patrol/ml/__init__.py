"""Learned change detectors and their training code (needs the ``ml`` extra: PyTorch).

The analyses only depend on the :class:`~pixel_patrol.analysis.change.ChangeDetector`
interface: give it the Sentinel-1 passes of two periods, get back a
:class:`~pixel_patrol.analysis.change.ChangeMap`. Everything learned lives here:

* :mod:`.contrastive`: a SAR encoder trained with contrastive learning. Two images of the
  same place must give the same per-pixel embedding when they only differ in speckle, weather
  or season, and different ones where something changed. A small network then compares both
  embeddings and scores which pixels became brighter or darker.
* :mod:`.train`: ``pixel-patrol-train``, which trains the encoder on cached Sentinel-1
  downloads and writes a checkpoint that ``pixel-patrol --model <checkpoint>`` loads.
"""
