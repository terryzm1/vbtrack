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
  function removedGaps(clips, total, evidence, fps) {
    const selected = clips.filter(clip => clip.selected).sort((a, b) => a.start_frame - b.start_frame);
    const gaps = [];
    let cursor = 0;
    function add(start, end) {
      const cues = evidence.flatMap(cue => {
        const from = Math.max(start, cue.start_frame), to = Math.min(end, cue.end_frame);
        return from < to ? [{...cue, from, length: to - from}] : [];
      });
      const priority = {zone_ending: 3, activity: 2, near_threshold: 1};
      cues.sort((a, b) => priority[b.reason] - priority[a.reason] || b.length - a.length || a.from - b.from);
      gaps.push({start_frame: start, end_frame: end, id: `${start}-${end}`,
                 reasons: Array.from(new Set(cues.map(cue => cue.reason))),
                 jump_frame: cues.length ? Math.max(start, cues[0].from - Math.round(fps)) : start});
    }
    for (const clip of selected) {
      if (clip.start_frame > cursor) add(cursor, clip.start_frame);
      cursor = Math.max(cursor, clip.end_frame);
    }
    if (cursor < total) add(cursor, total);
    return gaps;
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
  const rules = {needsReview, nextClipId, setBoundary, removedGaps, shortcut};
  if (typeof module === "object" && module.exports) module.exports = rules;
  else root.VBReview = rules;
})(typeof window === "object" ? window : null);
