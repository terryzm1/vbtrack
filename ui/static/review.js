/* Pure review rules shared by the browser and dependency-free Node tests. */
(function (root) {
  "use strict";
  function needsReview(clip) {
    return !!clip.review_flags?.length && !clip.reviewed;
  }
  function nextClipId(clips, currentId, direction, flaggedOnly = false) {
    if (!clips.length) return null;
    let start = clips.findIndex(c => c.id === currentId);
    if (start < 0) start = direction > 0 ? -1 : 0;
    for (let step = 1; step <= clips.length; step++) {
      const clip = clips[(start + direction * step + clips.length * 2) % clips.length];
      if (!flaggedOnly || needsReview(clip)) return clip.id;
    }
    return null;
  }
  function setBoundary(clip, boundary, frame, total) {
    const edited = {...clip, [boundary === "start" ? "start_frame" : "end_frame"]: frame + (boundary === "end" ? 1 : 0)};
    if (!Number.isInteger(frame) || edited.start_frame < 0 || edited.start_frame >= edited.end_frame || edited.end_frame > total) {
      throw new Error("In must be before Out, within the source. Out includes the current frame.");
    }
    return {...edited, reviewed: false, needs_review: !!edited.review_flags?.length};
  }
  function shortcut(event) {
    const key = event.key.toLowerCase();
    if (event.altKey) return null;
    if (event.metaKey || event.ctrlKey) return key === "s" ? "save" : null;
    if (event.repeat && !key.startsWith("arrow")) return null;
    if (key === "arrowleft") return event.shiftKey ? "back-ten" : "back-frame";
    if (key === "arrowright") return event.shiftKey ? "forward-ten" : "forward-frame";
    if (key === "n") return event.shiftKey ? "next-flag" : "next-clip";
    if (key === "p") return event.shiftKey ? "previous-flag" : "previous-clip";
    return {" ": "play", "i": "set-in", "o": "set-out", "r": "reviewed", "x": "keep", "?": "help"}[key] || null;
  }
  const rules = {needsReview, nextClipId, setBoundary, shortcut};
  if (typeof module === "object" && module.exports) module.exports = rules;
  else root.VBReview = rules;
})(typeof window === "object" ? window : null);
