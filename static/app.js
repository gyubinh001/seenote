/* SeeNote front-end — vanilla JS, no dependencies. */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    samples: [],
    runId: null,
    result: null,
    pollTimer: null,
    tickTimer: null,
    startedAt: 0,
    lastStepCount: 0,
    activeRoi: null,
  };

  // ------------------------------------------------------------------ helpers
  function el(tag, attrs, ...children) {
    const e = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") e.className = v;
        else if (k === "text") e.textContent = v;
        else if (k === "html") e.innerHTML = v;
        else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v);
        else if (k === "style") e.setAttribute("style", v);
        else e.setAttribute(k, v === true ? "" : String(v));
      }
    }
    for (const c of children.flat(4)) {
      if (c === null || c === undefined || c === false) continue;
      e.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
    return e;
  }

  function won(v) {
    if (v === null || v === undefined) return "—";
    return "₩" + Number(v).toLocaleString("en-US");
  }

  function fmtDateKo(iso) {
    if (!iso) return "—";
    const d = new Date(iso + "T00:00:00");
    const wd = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getDay()];
    return wd;
  }

  function relDays(days) {
    if (days === null || days === undefined) return null;
    if (days === 0) return "today";
    if (days > 0) return `in ${days} day${days === 1 ? "" : "s"}`;
    return `${-days} day${days === -1 ? "" : "s"} ago`;
  }

  const CHIP = {
    verified: ["chip-ok", "✓ Verified · photo + zoom agree"],
    corrected: ["chip-warn", "⚠ Two readings — check"],
    single: ["chip-info", "· one read"],
    manual: ["chip-manual", "✎ manual correction"],
    missing: ["chip-miss", "— not read"],
  };

  function chipFor(conf, confirmed) {
    if (confirmed) return el("span", { class: "chip chip-ok", text: "✓ you checked" });
    const [cls, text] = CHIP[conf] || CHIP.single;
    return el("span", { class: "chip " + cls, text });
  }

  async function api(url, opts) {
    const res = await fetch(url, opts);
    if (!res.ok) {
      let msg = res.statusText;
      try { msg = (await res.json()).error || msg; } catch (e) { /* ignore */ }
      throw new Error(msg);
    }
    return res.json();
  }

  // ------------------------------------------------------------------ init
  async function init() {
    try {
      const d = await api("/api/samples");
      state.samples = d.samples;
    } catch (e) { state.samples = []; }
    renderSamples();
    setupUpload();
    checkStatus();
    setInterval(checkStatus, 12000);
  }

  async function checkStatus() {
    const pill = $("#modelPill");
    try {
      const s = await api("/api/status");
      pill.classList.toggle("off", !s.server_ok);
      pill.lastChild.textContent = s.server_ok ? "VisionPsy2-850M · local · CPU" : "VisionPsy2 server restarting…";
    } catch (e) { /* ignore */ }
  }

  function renderSamples() {
    const box = $("#samples");
    box.innerHTML = "";
    for (const s of state.samples) {
      const btn = el("button", { class: "sample", type: "button", "data-id": s.id, onclick: () => startSample(s.id) },
        el("img", { src: s.url, alt: s.en }),
        el("span", null,
          el("div", { class: "sample-name", text: s.ko }),
          el("div", { class: "sample-en", text: s.en }),
          el("div", { class: "sample-sub", text: s.sub }),
        ),
        s.tricky ? el("span", { class: "badge-tricky", text: "tricky" }) : el("span")
      );
      box.append(btn);
    }
  }

  function setupUpload() {
    const input = $("#fileInput");
    const dz = $("#dropzone");
    input.addEventListener("change", () => { if (input.files[0]) startUpload(input.files[0]); });
    ["dragover", "dragenter"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add("hot"); }));
    ["dragleave", "drop"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("hot"); }));
    dz.addEventListener("drop", e => {
      const f = e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) startUpload(f);
    });
  }

  // ------------------------------------------------------------------ run
  function resetStages() {
    $("#emptyState").hidden = true;
    $("#resultState").hidden = true;
    $("#progressState").hidden = false;
    $("#photoCheckPanel").hidden = true;
    $("#tracePanel").hidden = true;
    $("#progressSteps").innerHTML = "";
    $("#progressSub").textContent = "starting";
    state.lastStepCount = 0;
  }

  async function startSample(id) {
    document.querySelectorAll(".sample").forEach(b => b.classList.toggle("active", b.dataset.id === id));
    await beginAnalyze({ json: { sample: id } }, `/api/analyze`);
  }

  async function startUpload(file) {
    document.querySelectorAll(".sample").forEach(b => b.classList.remove("active"));
    const fd = new FormData();
    fd.append("file", file, file.name || "photo.jpg");
    await beginAnalyze({ form: fd }, `/api/analyze`);
  }

  async function beginAnalyze(payload, url) {
    resetStages();
    clearTimers();
    try {
      const res = await api(url, payload.form ? { method: "POST", body: payload.form } : {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload.json),
      });
      state.runId = res.run_id;
      state.startedAt = Date.now();
      state.tickTimer = setInterval(tick, 100);
      pollStatus();
    } catch (e) {
      showError(e.message || String(e));
    }
  }

  function clearTimers() {
    if (state.pollTimer) clearTimeout(state.pollTimer);
    if (state.tickTimer) clearInterval(state.tickTimer);
    state.pollTimer = null; state.tickTimer = null;
  }

  function tick() {
    const s = ((Date.now() - state.startedAt) / 1000).toFixed(1);
    const t = $("#progressTimer");
    if (t) t.textContent = s + "s";
  }

  async function pollStatus() {
    const rid = state.runId;
    if (!rid) return;
    try {
      const st = await api(`/api/run/${rid}/status`);
      renderProgressSteps(st.steps || []);
      if (st.status === "done") {
        clearTimers();
        const result = await api(`/api/run/${rid}`);
        state.result = result;
        showResult(result);
        return;
      }
      if (st.status === "error") {
        clearTimers();
        showError(st.error || "analysis failed");
        return;
      }
    } catch (e) { /* transient */ }
    state.pollTimer = setTimeout(pollStatus, 500);
  }

  const STEP_LABEL = {
    photo_check: "Photo check (OpenCV)", triage: "VisionPsy2: what is this?", read_fields: "VisionPsy2: read the fields",
    validate: "Check the answer (rules)", zoom_reread: "VisionPsy2: zoomed re-read", compose: "Compose the note",
    reader: "Reader slot",
  };

  function renderProgressSteps(steps) {
    const list = $("#progressSteps");
    if (steps.length < state.lastStepCount) list.innerHTML = "";
    for (let i = state.lastStepCount; i < steps.length; i++) {
      const s = steps[i];
      const title = s.title || STEP_LABEL[s.step] || s.step;
      const detail = s.detail || (s.parsed && s.parsed.doc_type ? `→ ${s.parsed.doc_type}` : "");
      const li = el("li", null,
        el("span", { class: "ps-ico", text: i + 1 }),
        el("span", null, el("b", { text: title }), detail ? el("span", { class: "ps-detail", text: "  " + detail }) : null),
        s.seconds ? el("span", { class: "ps-sec", text: s.seconds + " s" }) : null
      );
      list.append(li);
    }
    state.lastStepCount = steps.length;
    if (steps.length) $("#progressSub").textContent = `step ${steps.length}: ${steps[steps.length - 1].title || steps[steps.length - 1].step}`;
  }

  function showError(msg) {
    resetStages();
    $("#progressSteps").innerHTML = "";
    $("#progressState").querySelector(".spinner").style.display = "none";
    $("#progressSub").textContent = msg;
  }

  // ------------------------------------------------------------------ result rendering
  function showResult(r) {
    $("#progressState").hidden = true;
    $("#emptyState").hidden = true;
    $("#resultState").hidden = false;
    renderResult(r);
  }

  function renderResult(r) {
    const rid = r.id;

    // header
    $("#docChip").textContent = `${r.doc_type_label.ko} · ${r.doc_type_label.en}`;
    $("#issuerName").textContent = r.issuer.value || "—";
    const ib = $("#issuerBadge"); ib.innerHTML = "";
    ib.append(chipFor(r.issuer.confidence, (r.user_confirmed || []).includes("issuer")));
    let cbtn = $("#issuerConfirmBtn");
    if (!cbtn) {
      cbtn = el("button", { class: "btn btn-ok", id: "issuerConfirmBtn", type: "button", text: "Looks right ✓" });
      ib.after(cbtn);
    }
    cbtn.style.display = (r.issuer.needs_check && !(r.user_confirmed || []).includes("issuer")) ? "" : "none";
    cbtn.onclick = () => confirmField("issuer");
    $("#issuerFixBtn").onclick = () => openInlineFix($("#issuerName").parentElement, r.issuer.value, async (val) => {
      await fixField(rid, "issuer", val);
    });
    $("#resultMeta").innerHTML = "";
    const q = r.source.quality;
    $("#resultMeta").append(
      el("span", { text: `${r.source.file} · ${r.source.width}×${r.source.height} px` }),
      el("span", { text: `read in ${r.elapsed_seconds}s` }),
      el("span", { text: `model ${r.agent.model.split("(")[0].trim()}` }),
    );

    renderWhat(r);
    renderWhen(r);
    renderHow(r);
    renderPhoto(r);
    renderSeen(r);
    renderPhotoCheck(r);
    renderTrace(r);
  }

  function openInlineFix(container, current, onSave, onCancel) {
    const existing = container.querySelector(":scope > .fix-form");
    if (existing) { existing.remove(); return; }
    const input = el("input", { type: "text", value: current || "" });
    const form = el("form", { class: "fix-form",
      onsubmit: async (e) => {
        e.preventDefault();
        const v = input.value.trim();
        if (!v) return;
        form.remove();
        await onSave(v);
      } });
    form.append(input,
      el("button", { class: "btn btn-primary", type: "submit", text: "Save" }),
      el("button", { class: "btn", type: "button", text: "Cancel", onclick: () => { form.remove(); if (onCancel) onCancel(); } }));
    container.append(form);
    input.focus(); input.select();
  }

  async function fixField(field, value, index) {
    const r = state.result;
    const url = `/api/run/${r.id}/fix`;
    const updated = await api(url, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ field, value, index }) });
    state.result = updated;
    renderResult(updated);
  }

  async function confirmField(field) {
    const r = state.result;
    const updated = await api(`/api/run/${r.id}/confirm`, { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ field }) });
    state.result = updated;
    renderResult(updated);
  }

  function readingsBlock(readings, sourceLabels) {
    if (!readings || readings.length < 2) return null;
    const box = el("div", { class: "nc-readings" });
    for (const rd of readings) {
      const label = sourceLabels[rd.source] || rd.source;
      const v = Array.isArray(rd.value) ? rd.value.join(", ") : (rd.value === null ? "—" : String(rd.value));
      box.append(el("div", { class: "reading" }, el("span", { class: "src", text: label }), el("span", { text: v })));
    }
    return box;
  }

  function renderWhat(r) {
    const card = $("#cardWhat");
    card.innerHTML = "";
    const w = r.what;
    const conf = w.items_confidence || "single";
    const confirmed = w.items_confirmed || (r.user_confirmed || []).includes("what");
    card.append(el("div", { class: "nc-head" },
      el("span", { class: "nc-label", text: "What" }), el("span", { class: "nc-ko", text: "무엇을" }),
      el("span", { class: "nc-chip" }, chipFor(conf, confirmed))));

    card.append(el("div", { class: "nc-value", text: w.title_ko || "—" }));
    if (w.subtitle_en) card.append(el("div", { class: "nc-sub", text: w.subtitle_en }));

    if (w.directions) {
      const dirWrap = el("div", { class: "nc-extra" });
      dirWrap.append(el("span", { class: "k", text: "how to take" }), el("b", { text: w.directions }));
      if (w.days_supply) dirWrap.append(document.createTextNode(` · ${w.days_supply}일분`));
      dirWrap.append(" ", chipFor(w.directions_confidence || "single", w.directions_confirmed));
      dirWrap.append(" ", el("button", { class: "link-btn", type: "button", text: "Fix",
        onclick: () => openInlineFix(dirWrap, w.directions, (v) => fixField("what.directions", v)) }));
      const rr = readingsBlock(w.directions_readings, { photo: "photo", "zoom:body": "zoom" });
      if (rr && w.directions_confidence === "corrected") dirWrap.append(rr);
      card.append(dirWrap);
    }

    if (w.items && w.items.length) {
      const ul = el("ul", { class: "nc-items" });
      w.items.forEach((it, idx) => {
        const li = el("li", null,
          el("span", { class: "it-text", text: it }),
          el("button", { class: "link-btn", type: "button", text: "Fix", onclick: (ev) => {
            const row = ev.target.closest("li");
            row.classList.add("editing");
            openInlineFix(row, it, (v) => { row.classList.remove("editing"); return fixField("what.items", v, idx); },
              () => row.classList.remove("editing"));
          } }));
        ul.append(li);
      });
      card.append(ul);
    }
    const rr = readingsBlock(w.items_readings, { photo: "photo", "zoom:body": "zoom" });
    if (rr && conf === "corrected") card.append(rr);

    if (conf === "corrected" && !confirmed) {
      card.append(el("div", { class: "nc-actions" },
        el("button", { class: "btn btn-ok", type: "button", text: "Looks right ✓", onclick: () => confirmField("what") })));
    }
  }

  function renderWhen(r) {
    const card = $("#cardWhen");
    card.innerHTML = "";
    const d = r.deadline;
    const confirmed = d.confirmed || (r.user_confirmed || []).includes("deadline");
    card.append(el("div", { class: "nc-head" },
      el("span", { class: "nc-label", text: "By when" }), el("span", { class: "nc-ko", text: "언제까지" }),
      el("span", { class: "nc-chip" }, chipFor(d.confidence, confirmed))));

    if (d.date) {
      card.append(el("div", { class: "nc-value big-date", text: d.date }));
      card.append(el("div", { class: "nc-when-label", text: `${d.label_en} · ${d.label_ko}  (${fmtDateKo(d.date)})` }));
      if (d.days_left !== null && d.days_left !== undefined) {
        const rel = relDays(d.days_left);
        card.append(el("div", { class: "nc-rel" }, d.days_left < 0 ? el("b", { text: "passed · " + rel }) : rel));
      }
    } else {
      card.append(el("div", { class: "nc-value", text: "no deadline found" }));
      if (d.note) card.append(el("div", { class: "nc-note", text: d.note }));
    }

    const ev = el("div", { class: "ev" });
    if (d.evidence) ev.append(el("div", { class: "quote", text: d.evidence }));
    if (d.derived) ev.append(el("div", { class: "nc-note", text: "see note computed it: " + d.derived }));
    if (d.note && d.date) ev.append(el("div", { class: "nc-note" + (d.needs_check ? " amber" : ""), text: d.note }));
    const rr = readingsBlock(d.readings, { photo: "photo", "zoom:box": "zoom", "zoom:body": "zoom", derived: "derived" });
    if (rr && d.readings && d.readings.length > 1) ev.append(rr);
    card.append(ev);

    const actions = el("div", { class: "nc-actions" });
    if (d.needs_check && !confirmed) {
      actions.append(el("button", { class: "btn btn-ok", type: "button", text: "Looks right ✓", onclick: () => confirmField("deadline") }));
    }
    actions.append(el("button", { class: "link-btn", type: "button", text: d.date ? "Fix date" : "Add date",
      onclick: () => openInlineFix(actions, d.date || "", (v) => fixField("deadline.date", v)) }));
    if (d.date) actions.append(el("a", { class: "btn", href: `/api/run/${r.id}/ics`, text: "＋ Add to calendar (.ics)" }));
    card.append(actions);
  }

  function renderHow(r) {
    const card = $("#cardHow");
    card.innerHTML = "";
    const a = r.amount;
    const confirmed = a.confirmed || (r.user_confirmed || []).includes("amount");
    card.append(el("div", { class: "nc-head" },
      el("span", { class: "nc-label", text: "How much" }), el("span", { class: "nc-ko", text: "얼마" }),
      el("span", { class: "nc-chip" }, chipFor(a.confidence, confirmed))));
    card.append(el("div", { class: "nc-value big-money", text: won(a.value_krw) }));
    card.append(el("div", { class: "nc-when-label", text: [a.label_en, a.label_ko].filter(Boolean).join(" · ") }));

    const ev = el("div", { class: "ev" });
    if (a.evidence) ev.append(el("div", { class: "quote", text: a.evidence }));
    if (a.note && a.needs_check) ev.append(el("div", { class: "nc-note amber", text: a.note }));
    const rr = readingsBlock(a.readings, { photo: "photo", "zoom:box": "zoom", "zoom:amount": "zoom" });
    if (rr && a.readings && a.readings.length > 1) ev.append(rr);
    card.append(ev);

    const actions = el("div", { class: "nc-actions" });
    if (a.needs_check && !confirmed) {
      actions.append(el("button", { class: "btn btn-ok", type: "button", text: "Looks right ✓", onclick: () => confirmField("amount") }));
    }
    actions.append(el("button", { class: "link-btn", type: "button", text: "Fix",
      onclick: () => openInlineFix(actions, a.value_krw ?? "", (v) => fixField("amount.value_krw", v)) }));
    card.append(actions);
  }

  // ------------------------------------------------------------------ photo + zoom crops
  const ZOOM_SOURCE_LABEL = { header: "header crop", body: "body crop", amount: "amount crop", bottom: "bottom crop", totals: "totals crop", box: "amount box crop" };

  function zoomReadSummary(step) {
    const p = step.parsed || {};
    const parts = [];
    for (const [k, v] of Object.entries(p)) {
      if (v === null || v === undefined || v === "" || k === "unclear") continue;
      if (Array.isArray(v)) parts.push(v.join(", "));
      else if (typeof v === "boolean") continue;
      else parts.push(String(v));
    }
    return parts.join(" · ").slice(0, 160);
  }

  function renderPhoto(r) {
    const img = $("#docImage");
    img.src = `/api/run/${r.id}/source.jpg`;
    const layer = $("#roiLayer");
    layer.innerHTML = "";
    const W = r.source.width, H = r.source.height;
    const zooms = r.trace.filter(t => t.step === "zoom_reread" && t.roi && t.roi.box_px);
    zooms.forEach((z, i) => {
      const [x0, y0, x1, y1] = z.roi.box_px;
      const box = el("div", { class: "roi", "data-crop": z.crop_name,
        style: `left:${(x0 / W) * 100}%;top:${(y0 / H) * 100}%;width:${((x1 - x0) / W) * 100}%;height:${((y1 - y0) / H) * 100}%` },
        el("span", { class: "roi-tag", text: `${ZOOM_SOURCE_LABEL[z.crop_name] || z.crop_name} ×${z.roi.scale}` }));
      layer.append(box);
    });
    $("#photoDims").textContent = `${W}×${H} px`;
    const q = r.source.quality;
    $("#photoFoot").textContent = `sharpness ${q.sharpness_laplacian_var} · brightness ${q.brightness} · ${q.verdict === "soft" ? "soft photo → zoom re-read used to confirm" : "sharp photo"}`;
  }

  function setActiveRoi(cropName) {
    document.querySelectorAll(".roi").forEach(x => x.classList.toggle("active", x.dataset.crop === cropName));
    document.querySelectorAll(".zoom-item").forEach(x => x.classList.toggle("active", x.dataset.crop === cropName && cropName !== null));
    state.activeRoi = cropName;
  }

  function renderSeen(r) {
    const list = $("#zoomList");
    list.innerHTML = "";
    const zooms = r.trace.filter(t => t.step === "zoom_reread");
    $("#seenDims").textContent = `${zooms.length} zoomed re-read${zooms.length === 1 ? "" : "s"}`;
    zooms.forEach(z => {
      const item = el("div", { class: "zoom-item", "data-crop": z.crop_name,
        onmouseenter: () => setActiveRoi(z.crop_name), onmouseleave: () => setActiveRoi(null) },
        el("img", { src: z.crop_url, alt: z.crop_name }),
        el("div", null,
          el("div", { class: "zoom-cap", text: `${ZOOM_SOURCE_LABEL[z.crop_name] || z.crop_name} · ×${z.roi ? z.roi.scale : ""} · ${z.seconds || "?"}s` }),
          el("div", { class: "zoom-read", text: zoomReadSummary(z) }),
          el("div", { class: "zoom-raw", text: (z.raw || "").replace(/\s+/g, " ") }),
        ));
      list.append(item);
    });

    const quotes = $("#quotes");
    quotes.innerHTML = "";
    const rows = [];
    if (r.deadline.evidence) rows.push(["by when", r.deadline.evidence]);
    if (r.amount.evidence) rows.push(["how much", r.amount.evidence]);
    if (r.deadline.purchase_date) rows.push(["purchase", r.deadline.purchase_date]);
    for (const [k, v] of rows) {
      quotes.append(el("div", { class: "q-row" }, el("span", { class: "q-field", text: k }), el("span", { class: "q-text", text: v })));
    }
  }

  // ------------------------------------------------------------------ left rail: photo check + trace
  function renderPhotoCheck(r) {
    const panel = $("#photoCheckPanel");
    panel.hidden = false;
    const q = r.source.quality;
    const box = $("#photoCheck");
    box.innerHTML = "";
    const pct = Math.min(100, Math.max(0, (Math.log10(Math.max(1, q.sharpness_laplacian_var)) / Math.log10(2000)) * 100));
    const thr = (Math.log10(q.sharpness_threshold) / Math.log10(2000)) * 100;
    box.append(
      el("div", { class: "qc-top" },
        el("span", { class: "qc-num", text: q.sharpness_laplacian_var }),
        el("span", { class: "qc-unit", text: "Laplacian variance" }),
        el("span", { class: "qc-verdict" }, q.verdict === "soft"
          ? el("span", { class: "chip chip-warn", text: "soft photo → zoom re-read" })
          : el("span", { class: "chip chip-ok", text: "✓ sharp" }))),
      el("div", { class: "qc-bar" },
        el("span", { class: "thr", style: `left:${thr}%`, title: "soft threshold" }),
        el("span", { class: "mark", style: `left:${pct}%` })),
      el("div", { class: "qc-scale" }, el("span", { text: "soft" }), el("span", { text: `threshold ${q.sharpness_threshold}` }), el("span", { text: "sharp" })),
      el("div", { class: "qc-meta" },
        el("span", { class: "kv" }, "brightness ", el("b", { text: q.brightness })),
        el("span", { class: "kv" }, "size ", el("b", { text: `${q.width}×${q.height}` })),
        el("span", { class: "kv" }, "model ", el("b", { text: "VisionPsy2-850M" }))),
    );
  }

  function renderTrace(r) {
    const panel = $("#tracePanel");
    panel.hidden = false;
    const list = $("#traceList");
    list.innerHTML = "";
    r.trace.forEach((t, i) => {
      const wrap = el("details", { class: "tr-step" });
      const sum = el("summary", { class: "tr-head" },
        el("span", { class: "tr-idx", text: i + 1 }),
        el("span", { class: "tr-title", text: t.title || t.step }),
        t.seconds ? el("span", { class: "tr-sec", text: t.seconds + " s" }) : null);
      wrap.append(sum);
      const body = el("div", { class: "tr-body" });
      if (t.step === "photo_check") {
        body.append(el("div", { class: "tr-check", text: t.detail }));
      } else if (t.step === "validate") {
        (t.checks || []).forEach(c => body.append(el("div", { class: "tr-check" },
          el("span", { class: "st st-" + c.status, text: c.status.toUpperCase() }), el("span", { text: c.message }))));
      } else if (t.step === "compose") {
        body.append(el("div", { class: "tr-check", text: t.detail }));
      } else {
        if (t.crop_url) body.append(el("img", { class: "tr-crop", src: t.crop_url, alt: t.crop_name }));
        if (t.prompt) { body.append(el("div", { class: "tr-label", text: "prompt sent to VisionPsy2" })); body.append(el("pre", { class: "tr-pre", text: t.prompt })); }
        if (t.raw) { body.append(el("div", { class: "tr-label", text: "raw answer" })); body.append(el("pre", { class: "tr-pre", text: t.raw })); }
      }
      wrap.append(body);
      list.append(wrap);
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
