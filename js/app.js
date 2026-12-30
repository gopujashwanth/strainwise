(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  // Backend address. js/config.js can set window.STRAINWISE_API (used when the page is on Vercel).
  // Same origin when Flask serves the page; localhost:5000 when opened from Live Server or a file.
  const cfg = (window.STRAINWISE_API || "").replace(/\/+$/, "");
  const isLocal = ["localhost", "127.0.0.1", ""].includes(location.hostname);
  const API = cfg || (isLocal && location.port !== "5000" ? "http://localhost:5000" : "");

  // Demo model used only when the backend is offline (same shape as the real strain info).
  const DEMO = [
    ["B. subtilis", 37, 7.0, 60, 42], ["E. coli", 37, 7.0, 55, 35], ["S. cerevisiae", 30, 5.0, 65, 50],
    ["P. pastoris", 28, 6.0, 70, 60], ["C. glutamicum", 30, 7.2, 60, 48],
  ].map(([name, t, ph, n, max]) => ({ name, optimum: { temperature: t, ph, nutrient: n }, ceiling: max }));
  const demoY = (s, T, P, N) => s.ceiling * Math.exp(-0.5 * (((T - s.optimum.temperature) / 4) ** 2 +
    ((P - s.optimum.ph) / 0.9) ** 2 + ((N - s.optimum.nutrient) / 22) ** 2));

  let strains = [], offline = true, seq = 0, lastRec = null;
  const files = { ds: null, img: null, zip: null };

  // ---- helpers ----
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const fmt = (v, d = 1) => Number(v).toFixed(d);
  const say = (node, text, kind = "") => { node.textContent = text; node.className = "msg " + kind; };
  async function api(path, opts = {}) {
    const r = await fetch(API + path, opts);
    let j = {}; try { j = await r.json(); } catch (_) {}
    if (!r.ok) throw new Error(j.error || `Request failed (${r.status})`);
    return j;
  }
  const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const current = () => ({ strain: $("strainSelect").value, temperature: +$("tempRange").value, ph: +$("phRange").value, nutrient: +$("nutRange").value });
  async function busy(btn, fn) {
    btn.disabled = true; btn.classList.add("busy");
    try { await fn(); } finally { btn.disabled = false; btn.classList.remove("busy"); updateButtons(); }
  }

  // ---- console: prediction ----
  function localPredict(c) {
    const s = strains.find((x) => x.name === c.strain) || strains[0];
    const curve = []; for (let t = 20; t <= 45; t += 0.5) curve.push([t, demoY(s, t, c.ph, c.nutrient)]);
    return { yield: demoY(s, c.temperature, c.ph, c.nutrient), curve };
  }

  function drawChart(curve, optT, curT) {
    const W = 400, H = 140, px = 8, py = 12;
    const ymax = Math.max(...curve.map((p) => p[1]), 1e-9) * 1.1;
    const X = (t) => px + ((t - 20) / 25) * (W - 2 * px), Y = (y) => H - py - (y / ymax) * (H - 2 * py);
    const d = curve.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join(" ");
    const ns = 'vector-effect="non-scaling-stroke"';
    $("tempChart").innerHTML =
      `<line x1="${px}" x2="${W - px}" y1="${H - py}" y2="${H - py}" stroke="var(--line)" ${ns}/>` +
      `<path d="${d} L${X(45)} ${H - py} L${X(20)} ${H - py} Z" fill="var(--moss)" opacity=".12"/>` +
      `<path d="${d}" fill="none" stroke="var(--moss)" stroke-width="2" ${ns}/>` +
      (optT != null ? `<line x1="${X(optT)}" x2="${X(optT)}" y1="${py}" y2="${H - py}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="4 4" ${ns}/>` : "") +
      `<line x1="${X(curT)}" x2="${X(curT)}" y1="${py}" y2="${H - py}" stroke="var(--ink)" stroke-width="1.5" ${ns}/>`;
  }

  async function refresh() {
    const mine = ++seq, c = current();
    $("tempVal").textContent = `${fmt(c.temperature)} °C`; $("phVal").textContent = fmt(c.ph);
    $("nutVal").textContent = `${Math.round(c.nutrient)} %`;
    if (!c.strain) return;
    let res;
    try { res = offline ? localPredict(c) : await post("/api/predict", { ...c, curve: true }); }
    catch (e) { $("predCap").textContent = e.message; return; }
    if (mine !== seq) return; // a newer request superseded this one
    const s = strains.find((x) => x.name === c.strain);
    const pct = Math.min(100, (res.yield / (s?.ceiling || res.yield || 1)) * 100);
    $("predCap").textContent = offline ? "at current settings (demo curve)" : "at current settings";
    $("predYield").textContent = $("heroYield").textContent = fmt(res.yield);
    $("heroPct").textContent = `${Math.round(pct)} % of strain ceiling`;
    $("heroRing").setAttribute("stroke-dashoffset", 226 * (1 - pct / 100));
    $("heroStrainLabel").textContent = c.strain;
    $("heroT").textContent = `${fmt(c.temperature)} °C`; $("heroPH").textContent = fmt(c.ph); $("heroN").textContent = `${Math.round(c.nutrient)} %`;
    drawChart(res.curve, s?.optimum.temperature, c.temperature);
  }
  let timer; const schedule = () => { clearTimeout(timer); timer = setTimeout(refresh, 90); };
  ["tempRange", "phRange", "nutRange"].forEach((id) => $(id).addEventListener("input", schedule));
  $("strainSelect").addEventListener("change", () => { $("recBox").style.display = "none"; refresh(); });

  // ---- console: optimizer ----
  function showRec(r) {
    lastRec = r;
    $("recStrainName").textContent = r.strain;
    $("recT").textContent = `${fmt(r.temperature)} °C`; $("recPH").textContent = fmt(r.ph);
    $("recN").textContent = `${Math.round(r.nutrient)} %`; $("recY").textContent = `${fmt(r.yield)} g/L`;
    $("recBox").style.display = "";
  }
  $("optimizeBtn").addEventListener("click", () => busy($("optimizeBtn"), async () => {
    const name = $("strainSelect").value;
    try {
      if (offline) { const s = strains.find((x) => x.name === name); showRec({ strain: name, ...s.optimum, yield: s.ceiling }); }
      else showRec(await post("/api/optimize", { strain: name }));
    } catch (e) { $("predCap").textContent = e.message; }
  }));
  function applyConditions(r) {
    if (strains.some((s) => s.name === r.strain)) $("strainSelect").value = r.strain;
    $("tempRange").value = r.temperature; $("phRange").value = r.ph; $("nutRange").value = r.nutrient;
    refresh();
  }
  $("applyBtn").addEventListener("click", () => lastRec && applyConditions(lastRec));

  // ---- status -> UI ----
  function fillStrains() {
    const sel = $("strainSelect"), keep = sel.value;
    sel.replaceChildren(...strains.map((s) => { const o = el("option", "", s.name); o.value = s.name; return o; }));
    if (strains.some((s) => s.name === keep)) sel.value = keep;
  }

  function renderStatus(s) {
    const pill = $("backendPill");
    pill.textContent = offline ? "Demo mode: backend offline" : "Model online";
    pill.className = "pill " + (offline ? "warn" : "ok");
    const d = s?.dataset, m = d?.metrics;
    $("evR2").textContent = m ? m.r2 : "n/a";
    $("evMae").textContent = m ? `${m.mae} g/L` : "n/a";
    $("evRows").textContent = d ? d.rows : "—";
    $("evStrains").textContent = d ? d.strains.length : "—";
    $("evNote").textContent = offline ? "Start the backend to see real metrics."
      : m ? `Scored on ${m.test_rows} held-out batches out of ${d.rows}.`
          : "Not enough batches for a held-out test (needs 40 or more).";
    $("dsRows").textContent = d ? d.rows : "—";
    $("dsStrains").textContent = d ? d.strains.map((x) => x.name).join(", ") : "—";
    $("dsSource").textContent = d ? d.source : "—";
    $("dsTrained").textContent = d ? d.trained_at : "—";
    const im = s?.image_model;
    $("imgModelState").textContent = offline ? "Backend offline."
      : im?.trained ? `Trained on ${im.images} photos across ${Object.keys(im.classes).length} strains (cross-validated accuracy ${Math.round(im.cv_accuracy * 100)} %). Upload another zip to retrain.`
      : "Not trained yet. Upload a zip of labeled photos so the model can recognize strains.";
    if (offline) { const t = "Backend not running. Start it with: python backend/app.py"; ["dsMsg", "imgMsg", "zipMsg"].forEach((i) => say($(i), t, "err")); }
    $("dsTemplate").href = API + "/api/dataset/template";
    updateButtons();
  }

  async function loadStatus() {
    let s = null;
    try { s = await api("/api/status"); offline = false; strains = s.dataset.strains; }
    catch (_) { offline = true; strains = DEMO; }
    fillStrains(); renderStatus(s); refresh();
  }

  function updateButtons() {
    $("dsUpload").disabled = offline || !files.ds;
    $("dsReset").disabled = offline;
    $("imgAnalyze").disabled = offline || !files.img;
    $("zipTrain").disabled = offline || !files.zip;
  }

  // ---- file pickers (click or drag and drop) ----
  function bindPick(key, dropId, inputId, nameId, check, onPick) {
    const drop = $(dropId), input = $(inputId);
    const pick = (f) => {
      if (!f) return;
      if (!check(f)) { $(nameId).textContent = "That file type isn't supported here."; return; }
      files[key] = f; $(nameId).textContent = f.name; onPick?.(f); updateButtons();
    };
    input.addEventListener("change", () => pick(input.files[0]));
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("over")));
    drop.addEventListener("drop", (e) => { e.preventDefault(); pick(e.dataTransfer.files[0]); });
  }
  const ext = (f, ...xs) => xs.some((x) => f.name.toLowerCase().endsWith(x));
  bindPick("ds", "dsDrop", "dsFile", "dsName", (f) => ext(f, ".csv"));
  bindPick("zip", "zipDrop", "imgZip", "zipName", (f) => ext(f, ".zip"));
  bindPick("img", "imgDrop", "imgFile", "imgName", (f) => f.type.startsWith("image/"), (f) => {
    const p = $("imgPreview"); if (p.src.startsWith("blob:")) URL.revokeObjectURL(p.src);
    p.src = URL.createObjectURL(f); p.hidden = false; $("imgResult").replaceChildren(); say($("imgMsg"), "");
  });

  // ---- dataset ----
  $("dsUpload").addEventListener("click", () => busy($("dsUpload"), async () => {
    const fd = new FormData();
    fd.append("file", files.ds); fd.append("mode", document.querySelector('input[name="dsMode"]:checked').value);
    say($("dsMsg"), "Uploading and retraining…");
    try {
      const r = await api("/api/dataset", { method: "POST", body: fd });
      const score = r.metrics ? `R² ${r.metrics.r2}, MAE ${r.metrics.mae} g/L` : "too few rows for a held-out score";
      say($("dsMsg"), `Added ${r.added} batches${r.dropped ? ` (${r.dropped} invalid rows skipped)` : ""}. Model retrained on ${r.rows} batches: ${score}.`, "ok");
      await loadStatus();
    } catch (e) { say($("dsMsg"), e.message, "err"); }
  }));
  $("dsReset").addEventListener("click", () => {
    if (!confirm("Discard the uploaded data and go back to the sample dataset?")) return;
    busy($("dsReset"), async () => {
      say($("dsMsg"), "Resetting and retraining…");
      try { await api("/api/dataset/reset", { method: "POST" }); say($("dsMsg"), "Back on the sample dataset.", "ok"); await loadStatus(); }
      catch (e) { say($("dsMsg"), e.message, "err"); }
    });
  });

  // ---- image ----
  $("zipTrain").addEventListener("click", () => busy($("zipTrain"), async () => {
    const fd = new FormData(); fd.append("file", files.zip);
    say($("zipMsg"), "Training on your photos…");
    try {
      const r = await api("/api/image/train", { method: "POST", body: fd });
      say($("zipMsg"), `Trained on ${r.images} photos. Cross-validated accuracy ${Math.round(r.cv_accuracy * 100)} %.`, "ok");
      await loadStatus();
    } catch (e) { say($("zipMsg"), e.message, "err"); }
  }));

  function renderImage(r) {
    const box = $("imgResult"); box.replaceChildren();
    const m = r.measurements, meas = el("div", "res-block");
    const grid = el("div", "meas");
    const cell = (k, v, sw) => { const c = el("div"); c.append(el("div", "k", k)); const val = el("div", "v"); if (sw) { const s = el("span", "swatch"); s.style.background = sw; val.append(s); } val.append(v); c.append(val); return c; };
    grid.append(cell("Dominant color", m.dominant_color, m.dominant_color), cell("Brightness", `${m.brightness} %`), cell("Saturation", `${m.saturation} %`), cell("Texture", `${m.texture}`));
    meas.append(grid); box.append(meas);
    const res = r.result;
    if (res) {
      const blk = el("div", "res-block");
      blk.append(el("div", "ident", `${res.label} (${Math.round(res.confidence * 100)} % match)`));
      res.top.forEach((t) => {
        const b = el("div", "bar"), tr = el("div", "track"), f = el("div", "fill");
        f.style.width = `${t.prob * 100}%`; tr.append(f);
        b.append(el("span", "", t.strain), tr, el("span", "pct", `${Math.round(t.prob * 100)}%`)); blk.append(b);
      });
      box.append(blk);
      if (res.recommended) {
        const rec = res.recommended, rb = el("div", "res-block");
        rb.append(el("div", "small", "Recommended conditions for this strain"));
        const g = el("div", "rec-grid");
        [["Temperature", `${fmt(rec.temperature)} °C`], ["pH", fmt(rec.ph)], ["Nutrient", `${Math.round(rec.nutrient)} %`], ["Predicted yield", `${fmt(rec.yield)} g/L`]]
          .forEach(([k, v]) => { const i = el("div", "rec-item"); i.append(el("div", "k", k), el("div", "v", v)); g.append(i); });
        const btn = el("button", "btn btn-ghost", "Load into console"); btn.type = "button";
        btn.addEventListener("click", () => { applyConditions(rec); showRec(rec); $("console").scrollIntoView(); });
        rb.append(g, btn); box.append(rb);
      }
    }
    if (r.note) box.append(el("p", "small res-block", r.note));
  }

  $("imgAnalyze").addEventListener("click", () => busy($("imgAnalyze"), async () => {
    const fd = new FormData(); fd.append("file", files.img);
    say($("imgMsg"), "Analyzing…");
    try { renderImage(await api("/api/image/analyze", { method: "POST", body: fd })); say($("imgMsg"), ""); }
    catch (e) { say($("imgMsg"), e.message, "err"); $("imgResult").replaceChildren(); }
  }));

  loadStatus();
})();
