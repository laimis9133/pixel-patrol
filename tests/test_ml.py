from dataclasses import replace
from datetime import date

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from pixel_patrol.analysis import buildup, radar  # noqa: E402
from pixel_patrol.analysis.change import load_detector  # noqa: E402
from pixel_patrol.data.timeline import month_windows  # noqa: E402
from pixel_patrol.ml.contrastive import (  # noqa: E402
    ContrastiveDetector,
    EncoderConfig,
    SarEncoder,
    encoder_input,
    load_checkpoint,
    save_checkpoint,
)
from pixel_patrol.ml.contrastive.checkpoint import Checkpoint  # noqa: E402
from pixel_patrol.ml.contrastive.comparison import (  # noqa: E402
    ChangeComparison,
    ComparisonConfig,
    compare_passes,
    difference_input,
)
from pixel_patrol.ml.contrastive.encoder import normalised_db  # noqa: E402
from pixel_patrol.ml.contrastive.loss import (  # noqa: E402
    ChangeLoss,
    ComparisonLoss,
    info_nce,
    sample_pixels,
)
from pixel_patrol.ml.contrastive.pairs import (  # noqa: E402
    BRIGHTER,
    DARKER,
    UNCERTAIN,
    UNCHANGED,
    ChangePairs,
    PairParams,
    construction_site,
    draw_unchanged_passes,
    site_from_stack,
)
from pixel_patrol.ml.train import (  # noqa: E402
    TrainingConfig,
    calibrate_thresholds,
    split_for_calibration,
    train_model,
)
from tests.synthetic import every, radar_stack, step  # noqa: E402

SMALL = EncoderConfig(width=8, embedding_dim=8, dilations=(1, 2))
CROPS = PairParams(crop_px=32, max_insert_px=200)
QUICK = TrainingConfig(
    epochs=2, batch_size=4, crops_per_epoch=8, workers=0, device="cpu", pairs=CROPS
)


def six_months(seed=0, effects=None):
    return radar_stack(every(3, date(2021, 1, 1), 60), (48, 48), effects, seed=seed)


def test_encoder_output_shape_and_unit_length():
    encoder = SarEncoder(SMALL)
    embeddings = encoder.embed(encoder_input(six_months()))
    assert embeddings.shape == (8, 48, 48)
    assert np.allclose(np.linalg.norm(embeddings, axis=0), 1.0, atol=1e-4)
    assert SMALL.receptive_field_px == 9


def test_info_nce_prefers_matching_pairs():
    anchors = torch.nn.functional.normalize(torch.randn(16, 8), dim=1)
    noise = torch.nn.functional.normalize(torch.randn(16, 8), dim=1)
    assert info_nce(anchors, anchors, 0.1) < info_nce(anchors, noise, 0.1)


def test_sample_pixels_keeps_correspondence():
    first = torch.randn(2, 8, 32, 32)
    a, b = sample_pixels(first, first.clone(), 8, torch.Generator().manual_seed(0))
    assert a.shape == (2 * 16, 8) and torch.equal(a, b)


def test_normalised_db_matches_encoder_input():
    s1 = six_months()
    assert np.allclose(normalised_db(s1.data), encoder_input(s1))


def test_change_loss_separates_changed_from_unchanged_pixels():
    loss = ChangeLoss(info_nce_weight=0.0)
    first = torch.nn.functional.normalize(torch.randn(1, 8, 16, 16), dim=1)
    changed = torch.ones(1, 16, 16, dtype=torch.long)
    assert loss(first, -first, changed) < loss(first, first, changed)
    assert loss(first, first, 0 * changed) < loss(first, -first, 0 * changed)


def test_pairs_have_labelled_insertions():
    site = site_from_stack(six_months(), "synthetic")
    assert len(site.months) == 6 and site.shape == (48, 48)
    quiet = ChangePairs([site], replace(CROPS, insert_share=0.0))
    first, second, difference, label = next(iter(quiet))
    assert first.shape == second.shape == (2, 32, 32) and difference.shape == (4, 32, 32)
    assert (label == UNCHANGED).all()

    strong = replace(CROPS, insert_share=1.0, min_gain=20.0, max_gain=30.0, offset_db=0.0)
    seen = set()
    for (_, _, difference, label), _ in zip(ChangePairs([site], strong), range(12), strict=False):
        for direction, sign in ((BRIGHTER, 1), (DARKER, -1)):
            if (label == direction).any():
                seen.add(direction)
                assert sign * difference[0][label == direction].mean() > 0.3
    assert seen == {BRIGHTER, DARKER}  # the order of the images is random


def test_busy_sites_only_give_pairs_within_a_month():
    site = site_from_stack(six_months(), "port", busy=True)
    rng = np.random.default_rng(0)
    for _ in range(20):
        drawn = draw_unchanged_passes(site, rng, across_months=True)
        if drawn is None:
            continue
        months = [
            {
                month
                for month, tracks in site.months.items()
                for passes in tracks.values()
                if any(np.array_equal(group[0], image) for image in passes)
            }
            for group in drawn
        ]
        assert months[0] == months[1]


def test_calibration_split_keeps_the_parts_apart():
    wide = site_from_stack(radar_stack(every(3, date(2021, 1, 1), 60), (40, 150)), "wide")
    training, calibration = split_for_calibration([wide], 1 / 3, crop_px=32)
    assert training[0].shape == (40, 80) and calibration[0].shape == (40, 50)


@pytest.mark.parametrize(
    "config", [ComparisonConfig(8), ComparisonConfig(8, use_variation=True), None]
)
def test_training_calibration_and_checkpoint_round_trip(tmp_path, config):
    sites = [site_from_stack(six_months(), "synthetic")]
    training, calibration = split_for_calibration(sites, 1 / 3, crop_px=32)
    encoder, comparison, history = train_model(training, replace(QUICK, comparison=config), SMALL)
    assert (comparison is None) == (config is None)
    assert len(history) == 2 and all(np.isfinite(history))
    thresholds = calibrate_thresholds(encoder, calibration, comparison)
    assert 0 <= thresholds["high"] <= thresholds["normal"] <= 2

    path = tmp_path / "model.pt"
    save_checkpoint(Checkpoint(encoder, thresholds, {"note": "test"}, comparison), path)
    loaded = load_checkpoint(path)
    assert loaded.thresholds == thresholds and loaded.training == {"note": "test"}
    image = encoder_input(six_months())
    assert np.allclose(loaded.encoder.embed(image), encoder.embed(image), atol=1e-5)

    before, after = six_months(), six_months(seed=1)
    if comparison is not None:
        assert loaded.comparison is not None and loaded.comparison.config == config
        scores = [
            compare_passes(model.encoder, model.comparison, before.data, after.data)
            for model in (loaded, Checkpoint(encoder, thresholds, comparison=comparison))
        ]
        assert np.allclose(*scores, atol=1e-4)
    detector = load_detector(str(path))
    assert isinstance(detector, ContrastiveDetector) and detector.name == "model-model"


def test_contrastive_detector_drives_the_buildup_analysis():
    """An untrained encoder still gives a well-formed change map the analysis can use."""
    detector = ContrastiveDetector(SarEncoder(SMALL), {"normal": 0.5, "high": 0.3})
    effects = [(step(date(2021, 3, 1), 9.0), slice(18, 30), slice(18, 30))]
    s1 = six_months(effects=effects)
    months = month_windows(date(2021, 1, 1), date(2021, 6, 30))
    first, second = s1.subset(months[1]), s1.subset(months[2])
    valid = radar.footprint([first, second], detector.border_px)
    change = detector.compare(first, second, valid)
    assert change.increase.shape == (48, 48)
    assert (change.increase >= 0).all() and (change.decrease >= 0).all()
    assert not change.increase[~valid].any()
    assert change.increase[20:28, 20:28].mean() > change.increase[valid].mean()

    result = buildup.analyse(s1, None, months, detector, buildup.BuildupParams())
    assert result.detector == "contrastive" and len(result.month_changes) == 6


def test_contrastive_detector_needs_a_clear_direction():
    detector = ContrastiveDetector(SarEncoder(SMALL), {"normal": 0.5, "high": 0.3})
    s1 = six_months(effects=[(step(date(2021, 3, 1), 9.0), slice(18, 30), slice(18, 30))])
    months = month_windows(date(2021, 1, 1), date(2021, 6, 30))
    before, after = s1.subset(months[1]), s1.subset(months[2])
    valid = radar.footprint([before, after], detector.border_px)
    reference = detector.classic.compare(before, after, valid)
    change = detector.compare(before, after, valid)
    assert (reference.increase[change.increase > 0] >= detector.min_direction_db).all()
    assert (reference.decrease[change.decrease > 0] >= detector.min_direction_db).all()
    assert change.increase[20:28, 20:28].all()


def test_difference_counts_more_where_a_pixel_is_usually_steady():
    rng = np.random.default_rng(0)
    db = np.full((2, 6, 40, 40, 2), -12.0) + rng.normal(0, 0.3, (2, 6, 40, 40, 2))
    db[:, :, :, 20:] += rng.normal(0, 5, (2, 6, 1, 1, 1))  # restless from pass to pass
    db[1, :, 8:14, 5:11] += 4
    db[1, :, 8:14, 28:34] += 4
    before, after = 10 ** (db / 10)
    change = difference_input(before, after)
    steady, restless = change[2, 9:13, 6:10].mean(), change[2, 9:13, 29:33].mean()
    assert steady > 1.5 * restless
    assert np.allclose(difference_input(after, before), -change, atol=1e-5)


def test_difference_ignores_uncovered_pixels():
    s1 = six_months()
    before, after = s1.data[:5].copy(), s1.data[5:10].copy()
    before[:, :, :10] = np.nan
    change = difference_input(before, after)
    assert not change[:, :, :11].any() and np.isfinite(change).all()


def test_comparison_treats_both_directions_alike():
    model = ChangeComparison(8, ComparisonConfig(8)).eval()
    first, second, difference = (
        torch.randn(1, 8, 9, 9),
        torch.randn(1, 8, 9, 9),
        torch.randn(1, 4, 9, 9),
    )
    forward, backward = model(first, second, difference), model(second, first, -difference)
    assert torch.allclose(forward, backward.flip(1), atol=1e-6)


def test_comparison_loss_wants_the_right_direction():
    brighter = torch.ones(1, 4, 4, dtype=torch.long)
    logits = torch.stack([torch.full((1, 4, 4), 3.0), torch.full((1, 4, 4), -3.0)], dim=1)
    loss = ComparisonLoss()
    assert loss(logits, brighter) < loss(logits.flip(1), brighter)
    assert loss(-logits.abs(), 0 * brighter) < loss(logits, 0 * brighter)


def test_construction_site_labels_both_directions():
    dates = [*every(3, date(2021, 1, 1), 20), *every(3, date(2022, 1, 2), 20)]
    built = step(date(2021, 12, 1), 9.0)
    cleared = step(date(2021, 12, 1), -9.0)
    rows = slice(8, 18)
    s1 = radar_stack(
        dates, (48, 48), [(built, rows, slice(8, 18)), (cleared, rows, slice(18, 28))]
    )
    outline = np.zeros((48, 48), dtype=bool)
    outline[4:22, 4:32] = True
    site = construction_site(s1, outline, np.zeros_like(outline), "works")
    label = site.labels[0, 1]
    assert (label[10:16, 10:16] == BRIGHTER).all() and (label[10:16, 20:26] == DARKER).all()
    assert (label[40:, :] == UNCHANGED).all() and label[4, 30] == UNCERTAIN

    quiet = [site_from_stack(six_months(), "field")]
    pairs = ChangePairs(quiet, replace(CROPS, construction_share=1.0), construction=[site])
    labels = [example[3] for example, _ in zip(pairs, range(8), strict=False)]
    assert any((label == BRIGHTER).any() for label in labels)


def test_construction_label_ignores_tracks_without_data():
    dates = [*every(3, date(2021, 1, 1), 20), *every(3, date(2022, 1, 2), 20)]
    s1 = radar_stack(dates, (48, 48))
    partial = radar.track_of(dates[0])
    assert len({radar.track_of(day) for day in dates}) > 1
    for index, day in enumerate(dates):
        if radar.track_of(day) == partial and day.year == 2022:
            s1.data[index, :, :24] = np.nan
    outline = np.zeros((48, 48), dtype=bool)
    outline[10:30, 10:40] = True
    label = construction_site(s1, outline, np.zeros_like(outline)).labels[0, 1]
    assert not (label > 0).any()


def test_learned_comparison_drives_the_buildup_analysis():
    detector = ContrastiveDetector(
        SarEncoder(SMALL),
        {"normal": 0.5, "high": 0.3},
        comparison=ChangeComparison(8, ComparisonConfig(8)),
    )
    s1 = six_months()
    s1.data[:, :, :12] = np.nan
    months = month_windows(date(2021, 1, 1), date(2021, 6, 30))
    before, after = s1.subset(months[1]), s1.subset(months[2])
    valid = radar.footprint([before, after], 2)
    change = detector.compare(before, after, valid)
    for score in (change.increase, change.decrease):
        assert ((score >= 0) & (score <= 1)).all() and not score[~valid].any()
    assert not (change.increase.astype(bool) & change.decrease.astype(bool)).any()
    result = buildup.analyse(s1, None, months, detector, buildup.BuildupParams())
    assert len(result.month_changes) == 6


def test_wrong_checkpoint_is_rejected(tmp_path):
    path = tmp_path / "other.pt"
    torch.save({"format": "something-else"}, path)
    with pytest.raises(ValueError, match="not a"):
        load_checkpoint(path)
    assert replace(QUICK, device="auto").torch_device in ("cpu", "cuda")


def test_bundled_checkpoint_loads():
    detector = load_detector("learned")
    assert detector.name == "model-sar_contrastive_learned_comparison"
    assert detector.comparison is not None
    assert 0 < detector.threshold("high") < detector.threshold("normal") < 1
