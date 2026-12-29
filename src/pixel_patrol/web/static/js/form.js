// Analysis-type + date form. Produces the structured `params` object the API expects
// (see pixel_patrol/web/schemas.py). The server does all real validation.
import { iso, lastCompleteMonths, lastMonths } from "./dates.js";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const val = (id) => $(`#${id}`).value.trim();
const num = (id) => (val(id) === "" ? null : Number(val(id)));

export function initForm({ meta, today, onChange }) {
  let mode = "buildup";
  let detector = "classic";
  const changed = () => onChange();

  // ---------------------------------------------------------------- modes
  const modesEl = $("#modes");
  for (const m of meta.modes) {
    const b = document.createElement("button");
    b.type = "button";
    b.role = "radio";
    b.dataset.mode = m.id;
    b.dataset.testid = `mode-${m.id}`;
    b.textContent = m.label;
    b.addEventListener("click", () => setMode(m.id));
    modesEl.append(b);
  }

  function setMode(m) {
    mode = m;
    for (const b of $$("button", modesEl)) b.setAttribute("aria-checked", String(b.dataset.mode === m));
    for (const f of $$(".mode-form")) f.classList.toggle("active", f.dataset.mode === m);
    $("#mode-help").textContent = meta.modes.find((x) => x.id === m)?.help || "";
    changed();
  }

  // ---------------------------------------------------------------- detectors
  const detectorsEl = $("#detectors");
  for (const d of meta.detectors) {
    const b = document.createElement("button");
    b.type = "button";
    b.role = "radio";
    b.dataset.detector = d.id;
    b.dataset.testid = `detector-${d.id}`;
    b.textContent = d.label;
    b.disabled = Boolean(d.problem);
    b.title = d.problem || "";
    b.addEventListener("click", () => { setDetector(d.id); changed(); });
    detectorsEl.append(b);
  }

  /** Select a detector; one that this server can't run falls back to the classic one. */
  function setDetector(id) {
    const usable = meta.detectors.find((d) => d.id === id && !d.problem);
    detector = usable ? id : "classic";
    for (const b of $$("button", detectorsEl)) b.setAttribute("aria-checked", String(b.dataset.detector === detector));
    const problems = meta.detectors.filter((d) => d.problem).map((d) => `${d.label} is unavailable: ${d.problem}`);
    $("#detector-help").textContent = [meta.detectors.find((d) => d.id === detector).help, ...problems].join(" ");
  }
  setDetector(detector);

  // ---------------------------------------------------------------- limits + defaults
  for (const el of $$('input[type="date"]')) { el.min = meta.min_date; el.max = iso(today); }
  for (const el of $$('input[type="month"]')) { el.min = meta.min_date.slice(0, 7); el.max = iso(today).slice(0, 7); }
  $("#pa-ref-year").max = today.getUTCFullYear() - 1;

  function setRange(prefix, r) { $(`#${prefix}-start`).value = r.start; $(`#${prefix}-end`).value = r.end; }
  function setBuildup(r) { $("#bu-from").value = r.from; $("#bu-to").value = r.to; }

  setBuildup(lastCompleteMonths(today, 12));
  setRange("pa", lastMonths(today, 3));
  $("#pa-ref-year").value = today.getUTCFullYear() - 1;

  // ---------------------------------------------------------------- presets
  for (const chip of $$('[data-testid="presets-buildup"] .chip')) {
    chip.addEventListener("click", () => { setBuildup(lastCompleteMonths(today, +chip.dataset.months)); changed(); });
  }
  for (const chip of $$('[data-testid="presets-patrol"] .chip')) {
    chip.addEventListener("click", () => { setRange("pa", lastMonths(today, +chip.dataset.months)); changed(); });
  }

  // ---------------------------------------------------------------- patrol reference
  function showRef() {
    const k = val("pa-ref-kind");
    for (const el of $$(".ref-opt")) el.classList.toggle("active", el.dataset.ref === k);
  }
  $("#pa-ref-kind").addEventListener("change", showRef);
  showRef();

  // ---------------------------------------------------------------- read / write
  function params() {
    switch (mode) {
      case "buildup":
        return { mode, from_month: val("bu-from"), to_month: val("bu-to"), baseline: val("bu-baseline"),
          cadence: val("bu-cadence"), fallback: $("#bu-fallback").checked, model: detector };
      case "patrol": {
        const kind = val("pa-ref-kind");
        const reference = { kind };
        if (kind === "years_ago") reference.years = num("pa-ref-years");
        if (kind === "year") reference.year = num("pa-ref-year");
        if (kind === "range") reference.range = { start: val("pa-ref-start"), end: val("pa-ref-end") };
        return { mode, period: { start: val("pa-start"), end: val("pa-end") }, reference };
      }
      default:
        throw new Error(`Unknown mode ${mode}`);
    }
  }

  /** Fill the form from a previous request's params (used by "Edit & re-run"). */
  function load(p) {
    if (p.mode === "buildup") {
      setBuildup({ from: p.from_month, to: p.to_month });
      $("#bu-baseline").value = p.baseline || "previous_year"; // requests made before the option existed
      $("#bu-cadence").value = p.cadence || "month"; // requests made before the option existed
      $("#bu-fallback").checked = p.fallback !== false;
      setDetector(p.model || "classic");
    }
    if (p.mode === "patrol") {
      setRange("pa", p.period);
      const r = p.reference || { kind: "none" };
      $("#pa-ref-kind").value = r.kind;
      if (r.years != null) $("#pa-ref-years").value = r.years;
      if (r.year != null) $("#pa-ref-year").value = r.year;
      if (r.range) { $("#pa-ref-start").value = r.range.start; $("#pa-ref-end").value = r.range.end; }
      showRef();
    }
    setMode(p.mode);
  }

  // Any edit inside the form re-validates.
  for (const f of $$(".mode-form")) {
    f.addEventListener("input", changed);
    f.addEventListener("change", changed);
  }

  setMode(mode);
  return { params, load, setMode, getMode: () => mode };
}
