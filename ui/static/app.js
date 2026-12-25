"use strict";
const $ = id => document.getElementById(id);
let video = null, court = null, currentJob = null, frame = 0;
let running = false, exporting = false, uploading = false, selectingCourt = false, playing = false;
let corners = [], image = null, frameSerial = 0, flightCalculation = null;
let clipDraft = [], previewRange = null;
let reference = {points: [], complete: false};
let savingCourt = false;
let activeClipId = null, reviewDirty = false;
const Review = window.VBReview;
const cornerNames = ["near-left", "near-right", "far-right", "far-left"];
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const fmt = (value, digits = 1) => value == null ? "—" : Number(value).toFixed(digits);

function showError(error) {
  const alert = $($("settings").open ? "settings-error" : "error");
  alert.textContent = error.message || String(error);
  alert.hidden = false;
}
function clearError() { $("error").hidden = true; $("settings-error").hidden = true; }
function on(id, event, callback) {
  $(id).addEventListener(event, e => {
    try { Promise.resolve(callback(e)).catch(showError); } catch (error) { showError(error); }
  });
}
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-VBTrack-Token": window.APP_TOKEN},
    body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The request failed");
  return result;
}
function activity(label, completed = 0, total = null) {
  $("activity").hidden = false;
  $("activity-label").textContent = label;
  $("activity-count").textContent = total ? `${completed.toLocaleString()} / ${total.toLocaleString()}` : "";
  if (total) $("progress").value = Math.min(100, completed / total * 100);
  else $("progress").removeAttribute("value");
}
function controls() {
  const busy = running || exporting || uploading || savingCourt;
  $("setup").disabled = busy;
  $("video-file").disabled = busy || selectingCourt;
  $("open-settings").disabled = busy || selectingCourt;
  $("analyze").disabled = busy || !video || selectingCourt;
  $("analyze").textContent = running ? "Finding clips…" : "Find clips";
  $("cancel").hidden = !(running || exporting);
  $("cancel").textContent = exporting ? "Cancel export" : "Cancel analysis";
  $("select-court").disabled = !video || busy || selectingCourt;
  $("select-court").textContent = court ? "Edit court" : "Select court";
  $("save-court").disabled = busy || corners.length !== 4;
  $("reset-corners").disabled = busy;
  $("cancel-court").disabled = busy;
  ["play", "previous", "next", "seek", "frame-index", "go-frame"].forEach(id => {
    $(id).disabled = !video || uploading || selectingCourt;
  });
  $("play").disabled = !video || !video.frames || uploading || selectingCourt;
  ["mark-hit", "mark-landing"].forEach(id => { $(id).disabled = !video; });
  $("state-badge").textContent = exporting ? "Saving" : running ? "Processing" : uploading ? "Importing" : court ? "Court set" : video ? "Select court" : "Idle";
  $("state-badge").classList.toggle("busy", busy);
  const ready = !busy && !selectingCourt && currentJob?.status === "complete";
  $("evaluation").querySelectorAll("input,button").forEach(control => { control.disabled = !ready; });
  $("removed-footage").querySelectorAll("input,button").forEach(control => { control.disabled = !ready; });
  $("add-clip").disabled = !ready;
  $("save-clips").disabled = !ready;
  $("export-clips").disabled = !ready || !clipDraft.some(clip => clip.selected);
  $("full-source").disabled = !video || selectingCourt;
  ["previous-flag", "next-flag"].forEach(id => { $(id).disabled = !ready || !clipDraft.some(Review.needsReview); });
  $("review-filter").disabled = !ready;
  $("clip-rows").querySelectorAll("input,button").forEach(control => { control.disabled = !ready; });
}
function stopPlaying() { playing = false; $("play").textContent = "Play"; }
function clearResults() {
  currentJob = null;
  clipDraft = []; previewRange = null; activeClipId = null; reviewDirty = false;
  $("removed-footage").open = false; $("all-gaps").checked = false;
  $("review-filter").value = "all"; renderClips();
  reference = {points: [], complete: false};
  $("point-start").value = ""; $("point-end").value = "";
  $("downloads").hidden = true;
  renderEvaluation();
}
async function upload(file) {
  if (!file || running || exporting || uploading || savingCourt || selectingCourt) return;
  clearError(); stopPlaying(); uploading = true; controls();
  try {
    activity("Importing video");
    const result = await new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("POST", `/api/upload?kind=video&name=${encodeURIComponent(file.name)}`);
      request.setRequestHeader("X-VBTrack-Token", window.APP_TOKEN);
      request.upload.onprogress = event => activity(`Uploading ${file.name}`, event.loaded, event.lengthComputable ? event.total : null);
      request.onerror = () => reject(new Error("Upload failed. Check that the local server is still running."));
      request.onload = () => {
        try {
          const body = JSON.parse(request.responseText);
          if (request.status >= 400) reject(new Error(body.error || "Upload failed"));
          else resolve(body);
        } catch { reject(new Error("The server returned an unreadable upload response")); }
      };
      request.send(file);
    });
    video = result; frame = 0; court = null; corners = []; selectingCourt = false;
    $("court-tools").hidden = true;
    $("filename").textContent = video.name;
    $("meta-resolution").textContent = `${video.width} × ${video.height}`;
    $("meta-fps").textContent = video.fps ? `${fmt(video.fps, 2)} fps` : "FPS unavailable";
    $("meta-duration").textContent = video.duration_s == null ? "Duration unavailable" : `${fmt(video.duration_s)} s`;
    $("meta-frames").textContent = `${video.frames == null ? "Unknown" : video.frames.toLocaleString()} frames`;
    $("seek").max = Math.max(0, (video.frames || 1) - 1);
    $("frame-index").max = video.frames ? video.frames - 1 : "";
    $("flight-fps").value = video.fps || "";
    $("hit-frame").value = ""; $("landing-frame").value = "";
    $("flight-result").hidden = true; flightCalculation = null;
    clearResults(); await showFrame(0);
  } finally {
    uploading = false; $("activity").hidden = true; controls();
  }
}
function paint() {
  if (!image || !video) return;
  const canvas = $("preview"), ctx = canvas.getContext("2d");
  canvas.width = image.width; canvas.height = image.height;
  fitPreview();
  ctx.drawImage(image, 0, 0);
  if (selectingCourt) {
    const scaled = corners.map(([x, y]) => [x * canvas.width, y * canvas.height]);
    ctx.strokeStyle = "#ffba75"; ctx.fillStyle = "#ffba75"; ctx.lineWidth = 3;
    if (scaled.length > 1) {
      ctx.beginPath(); scaled.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
      if (scaled.length === 4) ctx.closePath(); ctx.stroke();
    }
    scaled.forEach(([x, y], i) => {
      ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill();
      ctx.font = "bold 20px sans-serif"; ctx.fillText(String(i + 1), Math.min(canvas.width - 20, x + 10), Math.max(24, y - 10));
    });
  }
}
function fitPreview() {
  if (!image) return;
  const surface = $("preview-surface"), canvas = $("preview");
  const scale = Math.min(surface.clientWidth / image.width, surface.clientHeight / image.height);
  canvas.style.width = `${image.width * scale}px`;
  canvas.style.height = `${image.height * scale}px`;
}
async function showFrame(index) {
  if (!video) return;
  const selectedVideo = video.id, serial = ++frameSerial;
  frame = Math.max(0, Math.min(Math.round(index), video.frames ? video.frames - 1 : 100000000));
  $("seek").value = frame; $("frame-index").value = frame;
  $("selected-frame").textContent = `Current review frame: ${frame} (zero-based)`;

  const response = await fetch(`/api/videos/${selectedVideo}/frame?index=${frame}`);
  if (!response.ok) { const error = await response.json(); throw new Error(error.error); }
  const nextImage = await createImageBitmap(await response.blob());
  if (serial !== frameSerial || selectedVideo !== video.id) { nextImage.close(); return; }
  if (image) image.close(); image = nextImage;
  $("empty-preview").hidden = true; $("preview").hidden = false;
  $("frame-status").textContent = `Frame ${frame}${video.fps ? ` · ${fmt(frame / video.fps, 2)} s` : ""}`;
  paint();
}
async function play() {
  if (playing) { stopPlaying(); return; }
  if (!video?.frames) return;
  playing = true; $("play").textContent = "Pause";
  const end = previewRange ? previewRange.end_frame - 1 : video.frames - 1;
  const begin = previewRange ? previewRange.start_frame : 0;
  if (frame >= end || frame < begin) await showFrame(begin);
  const startFrame = frame, startTime = performance.now(), fps = currentJob?.summary?.fps || video.fps || 30;
  try {
    while (playing) {
      const next = Math.min(end, startFrame + Math.floor((performance.now() - startTime) / 1000 * fps));
      if (next !== frame) await showFrame(next);
      if (frame >= end) break;
      await sleep(80);
    }
  } finally { stopPlaying(); }
}
function cornerPrompt() {
  $("corner-prompt").textContent = corners.length < 4 ? `Click the ${cornerNames[corners.length]} corner` : "Four corners selected";
  controls(); paint();
}
function displayResults(job) {
  const summary = job.summary;
  video.frames = summary.frames;
  $("seek").max = summary.frames - 1;
  $("frame-index").max = summary.frames - 1;
  $("point-start").max = summary.frames - 1;
  $("point-end").max = summary.frames - 1;
  $("meta-frames").textContent = `${summary.frames.toLocaleString()} frames`;
  $("meta-duration").textContent = `${fmt(summary.frames / summary.fps)} s`;
  $("downloads").replaceChildren();
  job.artifacts.forEach(name => {
    const anchor = document.createElement("a"); anchor.className = "button secondary";
    anchor.textContent = {"motion.csv": "Motion CSV", "summary.json": "Summary JSON", "clips.json": "Clip manifest"}[name];
    anchor.href = `/api/jobs/${job.id}/files/${name}`; $("downloads").append(anchor);
  });
  $("downloads").hidden = false;
  $("clip-note").textContent = "Silent MP4";
  reference = structuredClone(job.reference || {points: [], complete: false});
  clipDraft = job.clips.map(clip => ({...clip})); reviewDirty = false;
  renderClips(); renderEvaluation();
}
function selectCourt() {
  stopPlaying(); clearError(); selectingCourt = true; corners = [];
  $("preview").classList.add("selecting-court"); $("court-tools").hidden = false;
  cornerPrompt();
}
function closeCourt() {
  selectingCourt = false; corners = [];
  $("preview").classList.remove("selecting-court"); $("court-tools").hidden = true;
  controls(); paint();
}
async function analyzeVideo() {
  if (running || exporting || uploading || !video || selectingCourt) return;
  if (!court) { selectCourt(); return; }
  const courtSettings = {};
  for (const id of ["motion-percent", "bridge-seconds", "minimum-seconds", "before-seconds", "after-seconds"]) {
    const input = $(id);
    if (input.value === "" || !input.checkValidity()) {
      openSettings(); input.focus(); input.reportValidity();
      showError("Enter valid court motion settings.");
      return;
    }
    courtSettings[id.replaceAll("-", "_")] = Number(input.value);
  }
  courtSettings.zone_trim = $("zone-trim").checked;
  clearError(); stopPlaying(); clearResults(); running = true; controls();
  try {
    activity("Measuring court motion");
    currentJob = await api("/api/jobs", {video_id: video.id, method: "court_zone_motion", court_settings: courtSettings});
    while (currentJob.status === "running") {
      const p = currentJob.progress; activity(p.phase[0].toUpperCase() + p.phase.slice(1), p.completed, p.total);
      await sleep(650); currentJob = await api(`/api/jobs/${currentJob.id}`);
    }
    if (currentJob.status === "complete") { displayResults(currentJob); await showFrame(frame); }
    else if (currentJob.status === "cancelled") { $("clips-empty").textContent = "Analysis cancelled"; }
    else throw new Error(currentJob.error || "Analysis failed");
  } finally { running = false; controls(); $("activity").hidden = true; }
}
function clipTime(index) {
  const fps = currentJob?.summary?.fps || video?.fps || 30;
  return `${(index / fps).toFixed(3)} s`;
}
const gapReasons = {
  zone_ending: "After a zone-based cut",
  activity: "Court activity in removed footage",
  near_threshold: "Court motion near the threshold"
};
function currentGaps() {
  return Review.removedGaps(clipDraft, currentJob.summary.frames, currentJob.gap_evidence || [], currentJob.summary.fps);
}
function renderGaps() {
  const ready = currentJob?.status === "complete";
  $("removed-footage").hidden = !ready;
  if (!ready) return;
  const valid = clipDraft.every(clip => Number.isInteger(clip.start_frame) && Number.isInteger(clip.end_frame) &&
    clip.start_frame >= 0 && clip.start_frame < clip.end_frame && clip.end_frame <= currentJob.summary.frames);
  const gaps = valid ? currentGaps() : [];
  const flagged = gaps.filter(gap => gap.reasons.length);
  const visible = $("all-gaps").checked ? gaps : flagged;
  if (previewRange?.gap && !gaps.some(gap => gap.id === previewRange.id)) previewRange = null;
  $("gap-count").textContent = `· ${flagged.length} flagged / ${gaps.length} total`;
  $("gap-status").textContent = !valid ? "Finish editing the clip boundaries to review gaps." :
    !gaps.length ? "The selected clips cover the whole source." :
    !visible.length ? "No motion cues found. Show all gaps to check the remaining footage." :
    "Motion cues highlight places to check.";
  $("gap-tools").hidden = !previewRange?.gap;
  const list = $("gap-list");
  list.replaceChildren();
  if (!$("removed-footage").open) return;
  for (const gap of visible) {
    const row = document.createElement("li");
    const label = `${clipTime(gap.start_frame)} – ${clipTime(gap.end_frame)}`;
    const button = document.createElement("button"); button.type = "button";
    button.textContent = `Preview ${label}`;
    button.setAttribute("aria-pressed", String(!!previewRange?.gap && previewRange.id === gap.id));
    button.addEventListener("click", () => previewGap(gap).catch(showError));
    const reason = document.createElement("span");
    reason.textContent = gap.reasons.map(key => gapReasons[key]).join(" · ") || "No motion cue";
    row.append(button, reason); list.append(row);
  }
}
async function previewGap(gap) {
  if (!validClipDraft()) return;
  stopPlaying(); clearError();
  previewRange = {...gap, gap: true};
  for (const [id, value] of [["gap-in", gap.start_frame], ["gap-out", gap.end_frame - 1]]) {
    const input = $(id);
    input.min = gap.start_frame; input.max = gap.end_frame - 1; input.value = value;
  }
  renderClips();
  $("play").focus({preventScroll: true});
  await showFrame(gap.jump_frame);
}
function markGapFrame(id) {
  if (!previewRange?.gap) return;
  if (frame < previewRange.start_frame || frame >= previewRange.end_frame) {
    throw new Error("Move the playhead inside the removed gap before marking a boundary.");
  }
  $(id).value = frame;
}
async function restoreGap() {
  if (!previewRange?.gap || !validClipDraft()) return;
  const start = $("gap-in").valueAsNumber, last = $("gap-out").valueAsNumber;
  if (!Number.isInteger(start) || !Number.isInteger(last) || start > last ||
      start < previewRange.start_frame || last >= previewRange.end_frame) {
    throw new Error("Choose a start and last frame inside this gap, with start before or equal to end.");
  }
  if (clipDraft.length >= 500) throw new Error("This run already has the maximum of 500 clips.");
  stopPlaying(); clearError();
  const id = Math.max(0, ...clipDraft.map(clip => clip.id)) + 1;
  const clip = {id, start_frame: start, end_frame: last + 1, selected: true, reviewed: false,
    source: "restored_gap", review_flags: [{code: "restored_gap", boundary: "clip", message: "Restored from removed footage", frame: start}]};
  clipDraft.push(clip); clipDraft.sort((a, b) => a.start_frame - b.start_frame || a.id - b.id);
  previewRange = null;
  draftChanged();
  await selectClip(id);
}
function renderEvaluation() {
  const metrics = currentJob?.evaluation;
  $("evaluation").hidden = !metrics;
  if (!metrics) return;
  const fields = [
    ["Selected clips", metrics.selected_clips], ["Still to review", metrics.pending_clips],
    ["Source", clipTime(currentJob.summary.frames)], ["Time kept", `${fmt(metrics.kept_s)} s`],
    ["Time cut", `${fmt(metrics.cut_s)} s · ${fmt(metrics.cut_percent)}%`],
    ["Analysis time", currentJob.summary.processing_seconds == null ? "—" : `${fmt(currentJob.summary.processing_seconds)} s`],
    ["Marked points", metrics.marked_points], ["Fully kept in one clip", metrics.whole_points],
    ["Cut or split", metrics.partial_points], ["Missed", metrics.missed_points],
    ["Marked play cut", metrics.play_cut_s == null ? "—" : `${fmt(metrics.play_cut_s)} s`],
    ["Downtime cut", metrics.downtime_cut_s == null ? "—" : `${fmt(metrics.downtime_cut_s)} s`],
    ["Clips with no point", metrics.extra_clips]
  ];
  const list = $("evaluation-metrics");
  list.replaceChildren();
  for (const [label, value] of fields) {
    const item = document.createElement("div");
    const term = document.createElement("dt"), amount = document.createElement("dd");
    term.textContent = label; amount.textContent = value ?? "—";
    item.append(term, amount); list.append(item);
  }
  $("evaluation-note").textContent = reviewDirty ? "Save to refresh the metrics." :
    "Metrics reflect saved cuts. Point counts use your marks. Downtime and clips with no point require a full source review.";
  $("reference-complete").checked = reference.complete;
  $("point-list").replaceChildren();
  reference.points.forEach((point, index) => {
    const row = document.createElement("li");
    const range = document.createElement("button"); range.type = "button";
    const result = !reviewDirty && metrics.point_results?.[index];
    const outcome = {whole: "Fully kept", partial_or_split: "Cut or split", missed: "Missed"};
    range.textContent = `${clipTime(point.start_frame)} – ${clipTime(point.end_frame)}${result ? ` · ${outcome[result.status]}` : ""}`;
    range.addEventListener("click", () => { stopPlaying(); previewRange = null; renderClips(); showFrame(point.start_frame).catch(showError); });
    const remove = document.createElement("button"); remove.type = "button"; remove.textContent = "Remove";
    remove.setAttribute("aria-label", `Remove marked point ${index + 1}`);
    remove.addEventListener("click", () => { reference.points.splice(index, 1); reference.complete = false; draftChanged(); renderEvaluation(); });
    row.append(range, remove); $("point-list").append(row);
  });
  controls();
}
function renderClips() {
  const ready = currentJob?.status === "complete";
  const flaggedOnly = $("review-filter").value === "flagged";
  const visible = clipDraft.filter(clip => !flaggedOnly || Review.needsReview(clip));
  if (!visible.some(clip => clip.id === activeClipId)) activeClipId = visible[0]?.id ?? null;
  const remaining = clipDraft.filter(Review.needsReview).length;
  $("review-status").textContent = ready ? `${remaining} need review${reviewDirty ? " · unsaved" : ""}` : "";
  $("clip-count").textContent = ready ? `${clipDraft.length} · ${clipDraft.filter(c => c.selected).length} kept` : "";
  $("clip-table").hidden = !visible.length;
  $("clips-empty").hidden = !!visible.length;
  $("clips-empty").textContent = ready ? flaggedOnly ? "No flagged clips left to review." : "No clips found. Adjust the threshold in Settings or add a clip." : video ? "Select Find clips to start." : "No clips yet.";
  renderGaps();
  $("clip-range").textContent = previewRange ? `${previewRange.gap ? "Removed footage" : `Clip ${previewRange.id}`} · ${clipTime(previewRange.start_frame)} – ${clipTime(previewRange.end_frame)}` : `Full source${activeClipId ? ` · selected clip ${activeClipId}` : ""}`;
  $("clip-rows").replaceChildren();
  visible.forEach(clip => {
    const row = document.createElement("tr"); row.classList.toggle("skipped", !clip.selected);
    row.classList.toggle("active-clip", clip.id === activeClipId);
    row.classList.toggle("flagged-clip", Review.needsReview(clip));
    const cell = () => { const td = document.createElement("td"); row.append(td); return td; };
    const keep = document.createElement("input"); keep.type = "checkbox"; keep.checked = clip.selected;
    keep.setAttribute("aria-label", `Keep clip ${clip.id}`);
    keep.addEventListener("change", () => { Promise.resolve(changeKeep(clip.id, keep.checked)).catch(showError); });
    cell().append(keep); cell().textContent = String(clip.id).padStart(2, "0");
    ["start_frame", "end_frame"].forEach(key => {
      const td = cell(), input = document.createElement("input"), time = document.createElement("small");
      input.type = "number"; input.min = key === "start_frame" ? 0 : 1;
      input.max = currentJob.summary.frames - (key === "start_frame" ? 1 : 0);
      input.step = 1; input.required = true; input.value = clip[key];
      input.setAttribute("aria-label", `${key === "start_frame" ? "In" : "Out"} frame clip ${clip.id}`);
      time.textContent = clipTime(clip[key]);
      input.addEventListener("input", () => {
        stopPlaying(); activeClipId = clip.id; clip[key] = Number(input.value); clip.reviewed = false;
        clip.needs_review = Review.needsReview(clip); time.textContent = clipTime(clip[key]); draftChanged();
        row.classList.toggle("flagged-clip", Review.needsReview(clip));
        const status = row.querySelector(".clip-flags summary");
        if (status) status.textContent = `${clip.review_flags.length} flags · Needs review`;
        const reviewButton = row.querySelector(".mark-reviewed");
        if (reviewButton) { reviewButton.textContent = "Mark reviewed"; reviewButton.setAttribute("aria-label", `Mark reviewed clip ${clip.id}`); }
      });
      td.append(input, time);
    });
    const flagsCell = cell(); flagsCell.className = "clip-flags";
    if (clip.review_flags?.length) {
      const details = document.createElement("details"), summary = document.createElement("summary"), list = document.createElement("ul");
      summary.textContent = `${clip.review_flags.length} flag${clip.review_flags.length === 1 ? "" : "s"} · ${clip.reviewed ? "Reviewed" : "Needs review"}`;
      clip.review_flags.forEach(flag => { const item = document.createElement("li"); item.textContent = `${flag.boundary}: ${flag.message}`; list.append(item); });
      details.append(summary, list); flagsCell.append(details);
    } else flagsCell.textContent = clip.reviewed ? "Reviewed" : "No flags";
    const actions = cell(); actions.className = "clip-actions";
    [["Preview", () => selectClip(clip.id)], ["Set in", () => editBoundary(clip.id, "start")],
      ["Set out", () => editBoundary(clip.id, "end")],
      [clip.reviewed ? "Reopen review" : "Mark reviewed", () => markReviewed(clip.id)]].forEach(([label, action]) => {
        const button = document.createElement("button"); button.textContent = label; button.type = "button";
        button.setAttribute("aria-label", `${label} clip ${clip.id}`);
        if (label === "Mark reviewed" || label === "Reopen review") button.classList.add("mark-reviewed");
        button.addEventListener("click", () => Promise.resolve(action()).catch(showError)); actions.append(button);
      });
    $("clip-rows").append(row);
  });
  $("clip-downloads").replaceChildren();
  if (!reviewDirty && currentJob?.export?.status === "complete") {
    currentJob.export.files.forEach(filename => {
      const link = document.createElement("a"); link.className = "button secondary"; link.textContent = filename;
      link.href = `/api/jobs/${currentJob.id}/clips/files/${filename}`; $("clip-downloads").append(link);
    });
  }
  controls();
}
function draftChanged() {
  reviewDirty = true;
  $("clip-note").textContent = "Unsaved review · Out frame is exclusive · Silent MP4";
  $("clip-downloads").replaceChildren();
  $("clip-count").textContent = `${clipDraft.length} · ${clipDraft.filter(c => c.selected).length} kept`;
  $("review-status").textContent = `${clipDraft.filter(Review.needsReview).length} need review · unsaved`;
  $("evaluation-note").textContent = "Save to refresh the metrics.";
  renderGaps();
  controls();
}
async function selectClip(ident, flagged = false) {
  if (!validClipDraft()) return;
  const clip = clipDraft.find(c => c.id === ident);
  if (!clip) return;
  stopPlaying(); activeClipId = ident; previewRange = {...clip}; renderClips();
  const target = flagged ? clip.review_flags?.[0]?.frame ?? clip.start_frame : clip.start_frame;
  await showFrame(Math.max(clip.start_frame, Math.min(clip.end_frame - 1, target)));
}
async function navigateClips(direction, flagged = false) {
  const ident = Review.nextClipId(clipDraft, activeClipId, direction, flagged);
  if (ident === null) { $("review-status").textContent = "No flagged clips left to review"; return; }
  await selectClip(ident, flagged);
}
function editBoundary(ident, boundary) {
  const index = clipDraft.findIndex(c => c.id === ident);
  if (index < 0) return;
  const edited = Review.setBoundary(clipDraft[index], boundary, frame, currentJob.summary.frames);
  stopPlaying(); clipDraft[index] = edited; activeClipId = ident;
  if (previewRange?.id === ident) previewRange = {...edited};
  draftChanged(); renderClips();
}
async function finishDecision(clip) {
  activeClipId = clip.id; draftChanged();
  if ($("review-filter").value === "flagged" && !Review.needsReview(clip)) {
    const next = Review.nextClipId(clipDraft, clip.id, 1, true);
    if (next !== null) return selectClip(next, true);
    activeClipId = null; previewRange = null;
  }
  renderClips();
}
function markReviewed(ident) {
  if (!validClipDraft()) return;
  const clip = clipDraft.find(c => c.id === ident);
  if (!clip) return;
  clip.reviewed = !clip.reviewed; clip.needs_review = Review.needsReview(clip);
  return finishDecision(clip);
}
function changeKeep(ident, selected) {
  const clip = clipDraft.find(c => c.id === ident);
  if (!clip) return;
  clip.selected = selected; clip.reviewed = !selected; clip.needs_review = Review.needsReview(clip);
  return finishDecision(clip);
}
function validClipDraft() {
  for (const input of $("clip-rows").querySelectorAll("input[type=number]")) {
    if (!input.checkValidity()) { input.reportValidity(); return false; }
  }
  const maximum = currentJob.summary.frames;
  if (clipDraft.some(c => !Number.isInteger(c.start_frame) || !Number.isInteger(c.end_frame) || c.start_frame < 0 || c.start_frame >= c.end_frame || c.end_frame > maximum)) {
    showError(new Error("Clip bounds must satisfy 0 ≤ In < Out ≤ source frame count. Out is exclusive.")); return false;
  }
  return true;
}
async function saveClipReview(exportSelected = false) {
  if (!currentJob || running || exporting || uploading || !validClipDraft()) return;
  clearError(); stopPlaying(); exporting = true; controls();
  try {
    currentJob = await api(`/api/jobs/${currentJob.id}/clips${exportSelected ? "/export" : ""}`, {
      revision: currentJob.clips_revision,
      clips: clipDraft.map(({id, start_frame, end_frame, selected, reviewed, source}) =>
        ({id, start_frame, end_frame, selected, reviewed: !!reviewed, restored: source === "restored_gap"})),
      reference
    });
    if (exportSelected) {
      while (currentJob.export.status === "running") {
        const p = currentJob.export.progress; activity("Exporting selected clips", p.completed, p.total);
        await sleep(500); currentJob = await api(`/api/jobs/${currentJob.id}`);
      }
      if (currentJob.export.status === "failed") throw new Error(currentJob.export.error || "Clip export failed");
    }
    clipDraft = currentJob.clips.map(c => ({...c}));
    reference = structuredClone(currentJob.reference);
    reviewDirty = false;
    $("clip-note").textContent = currentJob.export.status === "cancelled" ? "Export cancelled · Review saved" : exportSelected ? "Export complete · Silent MP4" : "Review saved · Silent MP4";
    renderClips(); renderEvaluation();
  } finally { exporting = false; controls(); $("activity").hidden = true; }
}
function downloadJSON(data, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
  const link = document.createElement("a"); link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

function openSettings() {
  stopPlaying();
  clearError();
  $("settings").showModal();
}
on("open-settings", "click", openSettings);
on("close-settings", "click", () => $("settings").close());
on("settings", "close", () => { $("settings-error").hidden = true; });
on("video-file", "change", event => upload(event.target.files[0]));
on("review-filter", "change", () => { stopPlaying(); renderClips(); });
on("previous-flag", "click", () => navigateClips(-1, true));
on("next-flag", "click", () => navigateClips(1, true));
on("full-source", "click", () => { stopPlaying(); previewRange = null; renderClips(); });
on("removed-footage", "toggle", () => { renderGaps(); controls(); });
on("all-gaps", "change", () => { renderGaps(); controls(); });
on("mark-gap-in", "click", () => markGapFrame("gap-in"));
on("mark-gap-out", "click", () => markGapFrame("gap-out"));
on("restore-gap", "click", restoreGap);
on("add-clip", "click", () => {
  const total = currentJob.summary.frames;
  clipDraft.push({id: Math.max(0, ...clipDraft.map(c => c.id)) + 1,
    start_frame: Math.min(frame, total - 1), end_frame: Math.min(total, frame + Math.round(5 * currentJob.summary.fps)), selected: true,
    reviewed: false, review_flags: [{code: "manual_clip", boundary: "clip", message: "Manual clip; check its boundaries", frame}]});
  activeClipId = clipDraft[clipDraft.length - 1].id;
  draftChanged(); renderClips();
});
on("save-clips", "click", () => saveClipReview(false));
on("export-clips", "click", () => saveClipReview(true));
on("point-current-start", "click", () => { $("point-start").value = frame; });
on("point-current-end", "click", () => { $("point-end").value = frame; });
on("add-point", "click", () => {
  clearError();
  const start = $("point-start").valueAsNumber, last = $("point-end").valueAsNumber;
  if (!Number.isInteger(start) || !Number.isInteger(last) || start < 0 || start > last || last >= currentJob.summary.frames) {
    throw new Error("Enter a point's start and last frame within the source.");
  }
  const end = last + 1;
  if (reference.points.some(point => start < point.end_frame && end > point.start_frame)) {
    throw new Error("Marked points cannot overlap.");
  }
  reference.points.push({start_frame: start, end_frame: end});
  reference.points.sort((a, b) => a.start_frame - b.start_frame);
  reference.complete = false;
  $("point-start").value = ""; $("point-end").value = "";
  draftChanged(); renderEvaluation(); $("point-start").focus();
});
on("reference-complete", "change", event => { reference.complete = event.target.checked; draftChanged(); });
on("save-evaluation", "click", () => saveClipReview(false));
document.addEventListener("keydown", event => {
  if ($("settings").open || running || exporting || uploading || selectingCourt || event.isComposing) return;
  const target = event.target;
  if (target?.isContentEditable || target?.closest?.("input, textarea, select, [contenteditable], [role=textbox]")) return;
  if (event.key === " " && target?.closest?.("button, a, summary")) return;
  const action = Review.shortcut(event);
  if (!action) return;
  if (action === "help") {
    event.preventDefault(); openSettings(); $("shortcut-help").focus(); return;
  }
  if (!video || (["play", "back-frame", "forward-frame", "back-ten", "forward-ten"].includes(action) ? false : currentJob?.status !== "complete")) return;
  event.preventDefault(); clearError();
  const actions = {
    "play": play,
    "back-frame": () => stepReview(-1), "forward-frame": () => stepReview(1),
    "back-ten": () => stepReview(-10), "forward-ten": () => stepReview(10),
    "next-clip": () => navigateClips(1), "previous-clip": () => navigateClips(-1),
    "next-flag": () => navigateClips(1, true), "previous-flag": () => navigateClips(-1, true),
    "set-in": () => previewRange?.gap ? markGapFrame("gap-in") : editBoundary(activeClipId, "start"),
    "set-out": () => previewRange?.gap ? markGapFrame("gap-out") : editBoundary(activeClipId, "end"),
    "reviewed": () => { if (!previewRange?.gap) return markReviewed(activeClipId); },
    "keep": () => { const clip = clipDraft.find(c => c.id === activeClipId); if (!previewRange?.gap && clip) return changeKeep(clip.id, !clip.selected); },
    "save": () => saveClipReview(false)
  };
  try { Promise.resolve(actions[action]()).catch(showError); } catch (error) { showError(error); }
});
function stepReview(delta) { stopPlaying(); return showFrame(frame + delta); }
on("dropzone", "dragover", event => { event.preventDefault(); if (!running && !uploading) $("dropzone").classList.add("dragging"); });
on("dropzone", "dragleave", () => $("dropzone").classList.remove("dragging"));
on("dropzone", "drop", event => { event.preventDefault(); $("dropzone").classList.remove("dragging"); return upload(event.dataTransfer.files[0]); });
on("play", "click", play);
on("previous", "click", () => { stopPlaying(); return showFrame(frame - 1); });
on("next", "click", () => { stopPlaying(); return showFrame(frame + 1); });
let seekTimer;
on("seek", "input", event => { stopPlaying(); clearTimeout(seekTimer); const value = event.target.value; seekTimer = setTimeout(() => showFrame(Number(value)).catch(showError), 90); });
on("go-frame", "click", () => {
  stopPlaying(); if (!$("frame-index").checkValidity()) return $("frame-index").reportValidity();
  return showFrame(Number($("frame-index").value));
});
on("frame-index", "keydown", event => { if (event.key === "Enter") $("go-frame").click(); });
on("select-court", "click", selectCourt);
on("preview", "click", event => {
  if (!selectingCourt || savingCourt || corners.length >= 4) return;
  const rect = $("preview").getBoundingClientRect();
  corners.push([Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
                Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height))]);
  cornerPrompt();
});
on("reset-corners", "click", () => { clearError(); corners = []; cornerPrompt(); });
on("cancel-court", "click", () => { clearError(); closeCourt(); });
on("save-court", "click", async () => {
  clearError(); savingCourt = true; controls();
  try {
    court = await api("/api/court", {video_id: video.id, points: corners});
    closeCourt();
  } finally { savingCourt = false; controls(); if (!selectingCourt) $("analyze").focus(); }
});
on("analyze", "click", analyzeVideo);
on("cancel", "click", async () => {
  if (currentJob && (running || exporting)) { await api(`/api/jobs/${currentJob.id}/cancel`, {}); $("activity-label").textContent = "Cancelling after the current operation…"; }
});
on("timing-mode", "change", () => {
  const frames = $("timing-mode").value === "frames";
  $("frames-fields").hidden = !frames; $("seconds-fields").hidden = frames;
  $("seconds").disabled = frames; $("seconds").required = !frames;
  ["hit-frame", "landing-frame", "flight-fps"].forEach(id => { $(id).disabled = !frames; $(id).required = frames; });
});
on("mark-hit", "click", () => { $("hit-frame").value = frame; });
on("mark-landing", "click", () => { $("landing-frame").value = frame; });
on("flight-form", "submit", async event => {
  event.preventDefault(); clearError();
  const data = {start_m: [Number($("start-x").value), Number($("start-y").value)], end_m: [Number($("end-x").value), Number($("end-y").value)], mode: $("timing-mode").value, seconds: $("seconds").value, hit_frame: $("hit-frame").value, landing_frame: $("landing-frame").value, fps: $("flight-fps").value};
  flightCalculation = await api("/api/flight-speed", data);
  flightCalculation.measurement = "average_horizontal_displacement_over_time_not_3d_or_contact_speed";
  flightCalculation.inputs = data;
  $("flight-answer").textContent = `${fmt(flightCalculation.average_horizontal_mph)} mph · ${fmt(flightCalculation.average_horizontal_kmh)} km/h · ${fmt(flightCalculation.average_horizontal_mps)} m/s`;
  $("flight-detail").textContent = `${fmt(flightCalculation.horizontal_distance_m, 2)} m / ${fmt(flightCalculation.elapsed_s, 3)} s`;
  $("flight-result").hidden = false;
});
on("flight-download", "click", () => { if (flightCalculation) downloadJSON(flightCalculation, "flight-speed.json"); });
window.addEventListener("beforeunload", event => { if (running || exporting || uploading) { event.preventDefault(); event.returnValue = ""; } });
controls();
new ResizeObserver(fitPreview).observe($("preview-surface"));
