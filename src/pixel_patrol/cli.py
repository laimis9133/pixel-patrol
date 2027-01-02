r"""The ``pixel-patrol`` command.

Examples::

    # Month by month: any activity? Build-up, removals, moving vehicles or aircraft
    pixel-patrol area.geojson --start 2021-01 --end 2022-02

    # Recent weeks, half month by half month (faster change)
    pixel-patrol area.geojson --start 2026-10 --end 2026-12 --cadence half-month

    # Same, more sensitive, with the trained model that ships with pixel-patrol
    pixel-patrol area.geojson --start 2021-01 --end 2022-02 --sensitivity high \
        --model learned

    # Aircraft on an airfield, compared with the same period a year earlier
    pixel-patrol airfield.geojson --start 2024-09-01 --end 2024-11-30 \
        --analysis airfield --baseline previous_year

The first run opens an openEO login link (Copernicus Data Space account); the token is
then cached. For non-interactive use see :mod:`pixel_patrol.settings`.
"""

from __future__ import annotations

import argparse
import logging
import sys
import webbrowser
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import cast

from pixel_patrol import __version__
from pixel_patrol.analysis.buildup import BASELINES, Baseline
from pixel_patrol.analysis.change import CLASSIC
from pixel_patrol.data.aoi import load_aoi
from pixel_patrol.data.timeline import CADENCES, Cadence, TimeWindow, parse_date
from pixel_patrol.pipeline import AirfieldRequest, BuildupRequest, run
from pixel_patrol.settings import OpenEOSettings, Settings

ANALYSES = ("buildup", "airfield")
AIRFIELD_BASELINES = ("none", "previous_year")
SENSITIVITIES = ("auto", "normal", "high")


def _start_date(text: str) -> date:
    try:
        return parse_date(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _end_date(text: str) -> date:
    try:
        return parse_date(text, period_end=True)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def build_parser() -> argparse.ArgumentParser:
    """Command-line options of ``pixel-patrol``."""
    parser = argparse.ArgumentParser(
        prog="pixel-patrol",
        description="Find activity in an area (build-up, removals, moving vehicles or "
        "aircraft) with Sentinel-1 radar and Sentinel-2 optical imagery.",
        epilog="Dates are YYYY-MM-DD or YYYY-MM (a month means its first day for --start "
        "and its last day for --end).",
    )
    parser.add_argument("geojson", type=Path, help="area of interest (GeoJSON polygon)")
    parser.add_argument("--start", type=_start_date, required=True, help="first date or month")
    parser.add_argument("--end", type=_end_date, required=True, help="last date or month")
    parser.add_argument(
        "--analysis",
        choices=ANALYSES,
        default="buildup",
        help="buildup: activity window by window: build-up, removals and moving objects "
        "(default); airfield: aircraft-sized objects on hard surfaces",
    )
    parser.add_argument(
        "--cadence",
        choices=CADENCES,
        default="month",
        help="buildup: length of the windows compared: month (default) or half-month "
        "(faster change, noisier)",
    )
    parser.add_argument(
        "--sensitivity",
        choices=SENSITIVITIES,
        default="auto",
        help="normal, high (finds weaker and smaller changes, more false alarms), or auto: "
        "normal, rescanning at high if nothing is found (default)",
    )
    parser.add_argument(
        "--model",
        default=CLASSIC,
        help="change detector: 'classic' (default), 'learned' (the trained model that ships "
        "with pixel-patrol, needs the ml extra) or the path of a checkpoint from "
        "pixel-patrol-train",
    )
    parser.add_argument(
        "--baseline",
        help="what to compare with. buildup: previous_month (default), first_month or "
        "previous_year; airfield: none (default) or previous_year",
    )
    parser.add_argument(
        "--output", type=Path, default=Path("outputs"), help="output directory (default: outputs)"
    )
    parser.add_argument(
        "--credentials",
        type=Path,
        help="openEO client-credentials file with 'client id:' and 'client secret:' lines",
    )
    parser.add_argument(
        "--keep-anomalous-passes",
        action="store_true",
        help="keep radar passes whose whole scene is far off its orbit track's usual level "
        "(wrongly calibrated or damaged products, interference). By default they are left out; "
        "the report lists them either way",
    )
    parser.add_argument("--open", action="store_true", help="open the report in a browser")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def request_from_args(args: argparse.Namespace) -> BuildupRequest | AirfieldRequest:
    """Turn parsed command-line arguments into an analysis request.

    Raises:
        ValueError: If the arguments do not describe a valid analysis.
    """
    aoi = load_aoi(args.geojson)
    if args.analysis == "buildup":
        baseline = args.baseline or "previous_month"
        if baseline not in BASELINES:
            raise ValueError(f"--baseline for buildup must be one of {', '.join(BASELINES)}")
        return BuildupRequest(
            aoi,
            args.start,
            args.end,
            cast(Baseline, baseline),
            args.sensitivity,
            args.model,
            cast(Cadence, args.cadence),
            pass_check=not args.keep_anomalous_passes,
        )

    baseline = args.baseline or "none"
    if baseline not in AIRFIELD_BASELINES:
        raise ValueError(f"--baseline for airfield must be one of {', '.join(AIRFIELD_BASELINES)}")
    if args.model != CLASSIC:
        raise ValueError("The airfield analysis has no learned model yet: use --model classic")
    if args.cadence != "month":
        raise ValueError("--cadence applies to the buildup analysis only")
    period = TimeWindow(args.start, args.end)
    reference = period.previous_year() if baseline == "previous_year" else None
    return AirfieldRequest(
        aoi, period, reference, args.sensitivity, pass_check=not args.keep_anomalous_passes
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of ``pixel-patrol``; returns the process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not args.geojson.is_file():
        parser.error(f"GeoJSON file not found: {args.geojson}")
    try:
        request = request_from_args(args)
        settings = Settings(OpenEOSettings.from_environment(args.credentials), args.output)
    except ValueError as error:
        parser.error(str(error))

    try:
        result = run(request, settings)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    print(result.summary)
    print(f"\nReport: {result.report}")
    if args.open:
        webbrowser.open(result.report.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
