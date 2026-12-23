"""pixel-patrol: find new structures and vehicles with Sentinel-1 and Sentinel-2 imagery.

The package is organised in the order data flows through it:

* :mod:`pixel_patrol.data`: area of interest, time windows, downloads and image stacks.
* :mod:`pixel_patrol.analysis`: the radar (SAR) and optical (EO) analyses.
* :mod:`pixel_patrol.ml`: learned change detectors and their training code.
* :mod:`pixel_patrol.report`: figures and the self-contained HTML reports.
* :mod:`pixel_patrol.pipeline`: ties the steps together for one run.
* :mod:`pixel_patrol.cli`: the ``pixel-patrol`` command.
"""

__version__ = "0.3.0"
