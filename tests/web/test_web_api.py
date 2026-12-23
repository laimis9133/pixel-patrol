"""HTTP API with the fake runner (no network)."""

import json

from pixel_patrol.web.app import create_app

from .conftest import SQUARE, wait_for

BUILDUP = {"mode": "buildup", "from_month": "2021-01", "to_month": "2021-06"}


def test_health_and_meta(client):
    assert client.get("/api/health").json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert meta["runner"] == "fake"
    assert {m["id"] for m in meta["modes"]} == {"buildup", "patrol"}


def test_index_and_static(client):
    r = client.get("/")
    assert r.status_code == 200 and 'data-testid="map"' in r.text
    for path in (
        "/static/app.css",
        "/static/js/main.js",
        "/static/vendor/leaflet/leaflet.js",
        "/static/vendor/leaflet-draw/leaflet.draw.js",
    ):
        assert client.get(path).status_code == 200, path


def test_plan(client):
    r = client.post("/api/plan", json={"aoi": SQUARE, "name": "test", "params": BUILDUP})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["analysis"] == "buildup" and body["aoi"]["name"].startswith("test_")
    assert 3 < body["aoi"]["area_km2"] < 5
    assert "geometry" not in body


def test_plan_rejects_bad_aoi_and_dates(client):
    point = {"type": "Point", "coordinates": [25, 54]}
    assert client.post("/api/plan", json={"aoi": point, "params": BUILDUP}).status_code == 422
    bad = {**BUILDUP, "to_month": "2020-01"}
    r = client.post("/api/plan", json={"aoi": SQUARE, "params": bad})
    assert r.status_code == 422 and "after" in json.dumps(r.json())


def test_area_limit(settings):
    from fastapi.testclient import TestClient

    with TestClient(create_app(settings, runner="fake", max_area_km2=1.0)) as c:
        r = c.post("/api/plan", json={"aoi": SQUARE, "params": BUILDUP})
    assert r.status_code == 422 and "limit" in r.json()["detail"]


def test_job_lifecycle(client, settings):
    r = client.post("/api/jobs", json={"aoi": SQUARE, "name": "base", "params": BUILDUP})
    assert r.status_code == 201, r.text
    job = wait_for(client, r.json()["id"])
    assert job["status"] == "succeeded", job
    assert job["report_url"].startswith("/outputs/base_")
    assert any("fake" in line for line in job["log"])
    assert "FAKE buildup" in job["summary"]
    assert client.get(job["report_url"]).status_code == 200
    # AOI was saved for the pipeline / re-runs
    assert (settings.output_dir / "_web" / "aois" / f"{job['aoi_name']}.geojson").exists()
    listed = client.get("/api/jobs").json()
    assert [j["id"] for j in listed] == [job["id"]] and "log" not in listed[0]
    assert client.get("/api/reports").json()[0]["url"] == job["report_url"]


def test_job_failure_is_reported(client):
    r = client.post("/api/jobs", json={"aoi": SQUARE, "name": "please-fail", "params": BUILDUP})
    job = wait_for(client, r.json()["id"])
    assert job["status"] == "failed" and "Fake failure" in job["error"]


def test_cancel_and_404(client):
    assert client.get("/api/jobs/nope").status_code == 404
    assert client.delete("/api/jobs/nope").status_code == 404
    r = client.post("/api/jobs", json={"aoi": SQUARE, "params": BUILDUP})
    wait_for(client, r.json()["id"])
    assert client.delete(f"/api/jobs/{r.json()['id']}").status_code == 409


def test_jobs_persist_across_restart(settings, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PIXEL_PATROL_FAKE_DELAY", "0")
    with TestClient(create_app(settings, runner="fake")) as c:
        jid = c.post("/api/jobs", json={"aoi": SQUARE, "params": BUILDUP}).json()["id"]
        wait_for(c, jid)
    with TestClient(create_app(settings, runner="fake")) as c:
        assert c.get(f"/api/jobs/{jid}").json()["status"] == "succeeded"


def test_custom_runner_receives_job_spec(settings):
    from fastapi.testclient import TestClient

    from pixel_patrol.web.runners import RunOutcome

    calls = []

    def runner(analysis, geojson, options, s):
        calls.append((analysis, geojson.name, options))
        return RunOutcome("ok")

    with TestClient(create_app(settings, runner=runner)) as c:
        params = {
            "mode": "patrol",
            "period": {"start": "2024-01-01", "end": "2024-03-31"},
            "reference": {"kind": "year", "year": 2021},
        }
        jid = c.post("/api/jobs", json={"aoi": SQUARE, "name": "x", "params": params}).json()["id"]
        assert wait_for(c, jid)["status"] == "succeeded"
    assert calls == [
        (
            "airfield",
            calls[0][1],
            {
                "start": "2024-01-01",
                "end": "2024-03-31",
                "reference": ["2021-01-01", "2021-03-31"],
            },
        )
    ]
    assert calls[0][1].startswith("x_") and calls[0][1].endswith(".geojson")


def test_pipeline_runner_builds_requests(monkeypatch, tmp_path, settings):
    """The real runner turns the stored job spec into a pipeline request."""
    import json as json_module

    from pixel_patrol.pipeline import BuildupRequest, RunResult
    from pixel_patrol.web import runners

    seen = []

    def fake_run(request, s):
        seen.append(request)
        return RunResult("done", tmp_path / "report.html", tmp_path)

    monkeypatch.setattr(runners, "run", fake_run)
    geojson = tmp_path / "a.geojson"
    geojson.write_text(json_module.dumps(SQUARE))
    options = {"start": "2021-01", "end": "2021-06", "baseline": "first_month", "scan": "normal"}
    outcome = runners.pipeline_runner("buildup", geojson, options, settings)
    assert outcome.summary == "done"
    request = seen[0]
    assert isinstance(request, BuildupRequest)
    assert (str(request.start), str(request.end)) == ("2021-01-01", "2021-06-30")
    assert (request.baseline, request.scan) == ("first_month", "normal")


def test_delete_report_keeps_downloads_and_unlinks_the_job(client, settings):
    r = client.post("/api/jobs", json={"aoi": SQUARE, "name": "gone", "params": BUILDUP})
    job = wait_for(client, r.json()["id"])
    raw = settings.output_dir / job["aoi_name"] / "raw"
    raw.mkdir()
    (raw / "download.nc").write_text("data")
    report = client.get("/api/reports").json()[0]
    url = f"/api/reports/{report['aoi']}/{report['run']}"
    assert client.delete(url).status_code == 204
    assert client.get("/api/reports").json() == []
    assert client.get(job["report_url"]).status_code == 404
    assert client.get(f"/api/jobs/{job['id']}").json()["report_url"] is None
    assert (raw / "download.nc").exists()
    assert client.delete(url).status_code == 404


def test_only_listed_reports_can_be_deleted(client, settings):
    outside = settings.output_dir.parent / "run"
    outside.mkdir()
    (outside / "report.html").write_text("keep")
    for url in ("/api/reports/%2e%2e/run", "/api/reports/_web/jobs", "/api/reports/..%2f../run"):
        assert client.delete(url).status_code in (404, 405), url
    assert (outside / "report.html").exists()
    assert (settings.output_dir / "_web" / "jobs").is_dir()


def test_report_of_a_running_area_is_not_deleted(client, settings, monkeypatch):
    run = settings.output_dir / "busy" / "buildup"
    run.mkdir(parents=True)
    (run / "report.html").write_text("report")
    monkeypatch.setattr(client.app.state.jobs, "is_running_on", lambda aoi: aoi == "busy")
    assert client.delete("/api/reports/busy/buildup").status_code == 409
    assert run.exists()


def test_model_option(client, monkeypatch):
    from pixel_patrol.analysis import change

    monkeypatch.setattr(change, "find_spec", lambda name: object())
    request = {"aoi": SQUARE, "params": {**BUILDUP, "model": "learned"}}
    plan = client.post("/api/plan", json=request).json()
    assert plan["options"]["model"] == "learned"
    assert any("trained model" in line for line in plan["plan"])

    monkeypatch.setattr(change, "find_spec", lambda name: None)
    r = client.post("/api/plan", json=request)
    assert r.status_code == 422 and "PyTorch" in r.json()["detail"]
    detectors = {d["id"]: d["problem"] for d in client.get("/api/meta").json()["detectors"]}
    assert detectors["classic"] is None and "PyTorch" in detectors["learned"]

    # Only names are accepted: a request must not make the server load an arbitrary file.
    request["params"]["model"] = "/tmp/evil.pth"
    assert client.post("/api/plan", json=request).status_code == 422
