// Entry point: wires map, form, runs and reports together.
// QA hooks: every interactive element has a data-testid, <body data-ready="true"> is set once the
// app is initialised, and `window.pixelPatrol` exposes a small API for automated tests
// (e.g. set an AOI without simulating mouse drawing).
import { api } from "./api.js";
import { parseIso } from "./dates.js";
import { initForm } from "./form.js";
import { areaKm2, initMap } from "./map.js";
import { initReports, initRuns } from "./runs.js";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

let toastTimer;
function toast(msg, isError = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, isError ? 7000 : 3500);
}

function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

async function main() {
  const meta = await api.meta();
  const today = parseIso(meta.today);
  $("#version").textContent = `v${meta.version}`;
  if (meta.auth) {
    $("#auth").textContent = `openEO: ${meta.auth.replace(/ \(.*\)$/, "")}`;
    $("#auth").title = meta.auth;
    $("#auth").hidden = false;
  }
  if (meta.runner !== "pipeline") {
    const b = $("#runner-badge");
    b.textContent = `${meta.runner} runner`;
    b.title = "Jobs do not call openEO; reports are placeholders";
    b.hidden = false;
  }

  // ---------------------------------------------------------------- tabs
  function showTab(name) {
    for (const t of $$(".tab")) {
      t.classList.toggle("active", t.dataset.tab === name);
      t.setAttribute("aria-selected", String(t.dataset.tab === name));
    }
    for (const p of $$(".panel")) p.hidden = p.id !== `panel-${name}`;
    if (name === "runs") runs.refresh();
    if (name === "reports") reports.refresh();
  }
  for (const t of $$(".tab")) t.addEventListener("click", () => showTab(t.dataset.tab));

  // ---------------------------------------------------------------- map / AOI
  let aoi = null;
  const map = initMap($("#map"), {
    onAoiChange(gj) {
      aoi = gj;
      const info = $("#aoi-info");
      if (!gj) {
        info.textContent = "Draw a rectangle or polygon on the map.";
        info.dataset.area = "";
      } else {
        const a = areaKm2(gj);
        info.dataset.area = a.toFixed(3);
        info.textContent = `Area ≈ ${a < 1 ? `${(a * 100).toFixed(1)} ha` : `${a.toFixed(2)} km²`}`
          + (a > meta.max_area_km2 ? ` — over the ${meta.max_area_km2} km² limit` : "");
        info.classList.toggle("error-text", a > meta.max_area_km2);
      }
      for (const b of $$("#draw-rect, #draw-poly")) b.classList.remove("active");
      validate();
    },
  });
  $("#draw-rect").addEventListener("click", (e) => { map.startRectangle(); e.currentTarget.classList.add("active"); });
  $("#draw-poly").addEventListener("click", (e) => { map.startPolygon(); e.currentTarget.classList.add("active"); });
  $("#clear-aoi").addEventListener("click", () => map.clear());
  $("#upload").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      const gj = JSON.parse(await file.text());
      map.setAoi(gj);
      const n = gj.properties?.name || gj.features?.[0]?.properties?.name;
      if (n && !$("#aoi-name").value) $("#aoi-name").value = n;
      if (!$("#aoi-name").value) $("#aoi-name").value = file.name.replace(/\.(geo)?json$/i, "");
      validate();
    } catch (err) {
      toast(`Invalid GeoJSON: ${err.message}`, true);
    }
  });
  $("#goto-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const m = $("#goto-input").value.match(/^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$/);
    if (!m || Math.abs(+m[1]) > 90 || Math.abs(+m[2]) > 180) {
      toast("Enter coordinates as: lat, lon", true);
      return;
    }
    map.goto(+m[1], +m[2]);
  });

  // ---------------------------------------------------------------- form + plan
  const request = () => ({ aoi, name: $("#aoi-name").value.trim() || null, params: form.params() });
  let planSeq = 0;
  let lastPlanOk = false;

  const validate = debounce(async () => {
    const seq = ++planSeq;
    const runBtn = $("#run");
    const errEl = $("#plan-error");
    const planEl = $("#plan");
    runBtn.disabled = true;
    lastPlanOk = false;
    document.body.dataset.planState = "pending";
    if (!aoi) {
      planEl.replaceChildren();
      errEl.hidden = true;
      document.body.dataset.planState = "no-aoi";
      return;
    }
    try {
      const p = await api.plan(request());
      if (seq !== planSeq) return; // a newer edit superseded this response
      planEl.replaceChildren(...[`Area ${p.aoi.area_km2} km² → ${p.aoi.name}`, ...p.plan].map((t) => {
        const li = document.createElement("li");
        li.textContent = t;
        return li;
      }));
      errEl.hidden = true;
      runBtn.disabled = false;
      lastPlanOk = true;
      document.body.dataset.planState = "ok";
    } catch (e) {
      if (seq !== planSeq) return;
      planEl.replaceChildren();
      errEl.textContent = e.message;
      errEl.hidden = false;
      document.body.dataset.planState = "error";
    }
  }, 250);

  // initForm fires onChange synchronously, so `validate` must exist first.
  const form = initForm({ meta, today, onChange: () => validate() });
  $("#aoi-name").addEventListener("input", () => validate());

  $("#run").addEventListener("click", async () => {
    if (!lastPlanOk) return;
    const btn = $("#run");
    btn.disabled = true;
    try {
      const job = await api.submit(request());
      toast(`Queued ${job.aoi_name}`);
      showTab("runs");
      await runs.showDetail(job.id);
    } catch (e) {
      toast(e.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  // ---------------------------------------------------------------- runs
  const runs = initRuns({
    toast,
    onShowArea: (gj) => map.showOverlay(gj),
    onEdit: (req) => {
      map.setAoi(req.aoi);
      $("#aoi-name").value = (req.name || "");
      form.load(req.params);
      showTab("new");
    },
  });
  const reports = initReports({ toast, onDeleted: () => runs.refresh() });
  runs.refresh();

  // ---------------------------------------------------------------- QA hooks
  window.pixelPatrol = {
    meta,
    setAoi: (gj, opts) => map.setAoi(gj, opts),
    clearAoi: () => map.clear(),
    getAoi: () => aoi,
    getRequest: request,
    setMode: (m) => form.setMode(m),
    jobs: () => runs.getJobs(),
    showTab,
    map: map.map,
  };
  document.body.dataset.ready = "true";
}

main().catch((e) => {
  console.error(e);
  toast(`Failed to start: ${e.message}`, true);
  document.body.dataset.ready = "error";
});
