"""End-to-end UI flows in a real browser against the fake runner."""

import json
import re

import pytest
from playwright.sync_api import Page, expect

from ..conftest import SQUARE

pytestmark = pytest.mark.e2e


def tid(page: Page, name: str):
    return page.get_by_test_id(name)


def plan_state(page: Page, state: str):
    page.wait_for_selector(f"body[data-plan-state='{state}']")


def test_loads_in_dark_mode(app: Page):
    bg = app.evaluate("getComputedStyle(document.body).backgroundColor")
    r, g, b = map(int, re.findall(r"\d+", bg)[:3])
    assert max(r, g, b) < 40, bg
    expect(tid(app, "runner-badge")).to_have_text("fake runner")
    expect(tid(app, "modes").locator("button")).to_have_count(2)
    expect(tid(app, "mode-buildup")).to_have_attribute("aria-checked", "true")
    expect(tid(app, "run")).to_be_disabled()


def test_draw_rectangle_with_mouse(app: Page):
    tid(app, "goto-input").fill("54.68, 25.27")
    tid(app, "goto-input").press("Enter")
    tid(app, "draw-rectangle").click()
    box = tid(app, "map").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    app.mouse.move(cx - 60, cy - 40)
    app.mouse.down()
    app.mouse.move(cx + 60, cy + 40, steps=5)
    app.mouse.up()
    expect(tid(app, "aoi-info")).to_contain_text("km²")
    plan_state(app, "ok")
    expect(tid(app, "run")).to_be_enabled()
    assert app.evaluate("window.pixelPatrol.getAoi().geometry.type") == "Polygon"


def test_draw_polygon_with_clicks(app: Page):
    app.evaluate("window.pixelPatrol.map.setView([54.68, 25.27], 13)")
    tid(app, "draw-polygon").click()
    box = tid(app, "map").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    pts = [(-50, -40), (60, -30), (40, 50), (-40, 40)]
    vertices = app.locator(".leaflet-marker-icon.leaflet-div-icon")
    for i, (dx, dy) in enumerate(pts):
        # leaflet-draw ignores mouse-downs for 50 ms after placing a vertex (_enableNewMarkers).
        app.mouse.move(cx + dx, cy + dy, steps=3)
        app.mouse.down()
        app.mouse.up()
        expect(vertices).to_have_count(i + 1)
        app.wait_for_timeout(120)
    app.mouse.click(cx + pts[0][0], cy + pts[0][1])  # close the ring
    plan_state(app, "ok")
    coords = app.evaluate("window.pixelPatrol.getAoi().geometry.coordinates[0]")
    assert len(coords) == len(pts) + 1


def test_upload_geojson(app: Page, tmp_path):
    f = tmp_path / "my-site.geojson"
    f.write_text(json.dumps(SQUARE))
    tid(app, "upload-geojson").set_input_files(str(f))
    expect(tid(app, "aoi-name")).to_have_value("my-site")
    plan_state(app, "ok")
    expect(tid(app, "plan")).to_contain_text("my-site_")


def test_validation_errors_shown(app: Page):
    app.evaluate(f"window.pixelPatrol.setAoi({json.dumps(SQUARE)})")
    plan_state(app, "ok")
    tid(app, "buildup-from").fill("2022-06")
    tid(app, "buildup-to").fill("2022-01")
    plan_state(app, "error")
    expect(tid(app, "plan-error")).to_contain_text("must not be after")
    expect(tid(app, "run")).to_be_disabled()


def test_patrol_reference_modes(app: Page):
    app.evaluate(f"window.pixelPatrol.setAoi({json.dumps(SQUARE)})")
    tid(app, "mode-patrol").click()
    tid(app, "patrol-start").fill("2024-01-01")
    tid(app, "patrol-end").fill("2024-03-31")
    tid(app, "patrol-ref-kind").select_option("year")
    tid(app, "patrol-ref-year").fill("2021")
    plan_state(app, "ok")
    expect(tid(app, "plan")).to_contain_text("Compare with 2021-01-01 → 2021-03-31")
    tid(app, "patrol-ref-kind").select_option("none")
    plan_state(app, "ok")
    expect(tid(app, "plan")).to_contain_text("No reference period")


def test_run_job_and_open_report(app: Page):
    app.evaluate(f"window.pixelPatrol.setAoi({json.dumps(SQUARE)})")
    tid(app, "aoi-name").fill("e2e-run")
    plan_state(app, "ok")
    tid(app, "run").click()
    expect(tid(app, "panel-runs")).to_be_visible()
    expect(tid(app, "detail-status")).to_have_text("succeeded", timeout=10_000)
    expect(tid(app, "detail-summary")).to_contain_text("FAKE buildup")
    link = tid(app, "open-report")
    href = link.get_attribute("href")
    assert href.startswith("/outputs/e2e-run_")
    with app.context.expect_page() as new:
        link.click()
    report = new.value
    expect(report.get_by_test_id("fake-report")).to_be_visible()


def test_failed_job_and_edit_rerun(app: Page):
    app.evaluate(f"window.pixelPatrol.setAoi({json.dumps(SQUARE)})")
    tid(app, "mode-patrol").click()
    tid(app, "aoi-name").fill("should-fail")
    plan_state(app, "ok")
    tid(app, "run").click()
    expect(tid(app, "detail-status")).to_have_text("failed", timeout=10_000)
    expect(tid(app, "detail-error")).to_contain_text("Fake failure")
    tid(app, "edit-rerun").click()
    expect(tid(app, "panel-new")).to_be_visible()
    expect(tid(app, "mode-patrol")).to_have_attribute("aria-checked", "true")
    expect(tid(app, "aoi-name")).to_have_value("should-fail")
    plan_state(app, "ok")


def test_choose_model_detector(app: Page):
    app.evaluate(f"window.pixelPatrol.setAoi({json.dumps(SQUARE)})")
    expect(tid(app, "detector-classic")).to_have_attribute("aria-checked", "true")
    tid(app, "detector-learned").click()
    expect(tid(app, "detector-learned")).to_have_attribute("aria-checked", "true")
    expect(tid(app, "plan")).to_contain_text("Detector: trained model")
    tid(app, "mode-patrol").click()  # airfields have no model
    expect(tid(app, "detectors")).to_be_hidden()


def test_delete_report(app: Page):
    app.evaluate(f"window.pixelPatrol.setAoi({json.dumps(SQUARE)})")
    tid(app, "aoi-name").fill("delete-me")
    plan_state(app, "ok")
    tid(app, "run").click()
    expect(tid(app, "detail-status")).to_have_text("succeeded", timeout=10_000)
    tid(app, "tab-reports").click()
    item = tid(app, "report-item").filter(has_text="delete-me")
    expect(item).to_have_count(1)
    app.once("dialog", lambda dialog: dialog.dismiss())
    item.get_by_test_id("delete-report").click()
    expect(item).to_have_count(1)
    app.once("dialog", lambda dialog: dialog.accept())
    item.get_by_test_id("delete-report").click()
    expect(item).to_have_count(0)
