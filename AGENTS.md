# AGENTS.md: Volleyball Rally Clipper

## Project Context
**Goal:** Build volleyball clipping software that proposes rally clips from motion within the court, with review and export before expanding into deeper analysis.
**MVP Deliverable:** A runnable local web app that uploads video, measures motion within a user-selected court region, proposes rally intervals, lets users keep/skip and adjust boundaries, and exports selected clips. Court selection is once per recording. The workflow requires no annotated dataset or model weights.
**Future Scope:** Better rally boundaries, player highlights, and match statistics. Manual speed estimates are optional.
**Camera Setup:** Fixed tripod behind the court or on a corner (1080p, 60fps).
**Tech Stack:** Python, OpenCV, NumPy, and a basic HTML/CSS/JavaScript browser UI served by a lightweight local Python server. Keep dependencies strictly minimal and reuse the existing analysis pipeline. A native desktop toolkit is not required.
**UI Direction:** Use a compact dark workspace inspired by Adobe creative applications: neutral docked panels, a prominent video monitor, restrained blue accents, and small functional labels. Avoid marketing headlines, slogans, descriptive feature cards, and oversized dashboard tiles. Keep measurement qualifications in concise status text or expandable details.
**Product Focus:** Reduce the time spent correcting rally cuts. Prioritize an explainable review queue and fast keyboard editing, then measure rally coverage, boundary errors, and review time on held-out footage. Do not claim unique clipping technology or unmeasured accuracy.

---

## Phase 1: Motion-Based Rally Clipping (The MVP)

### 0. Local Web Application & Video Upload UI
*   **Objective:** Let a user select a video, find motion-based rally candidates, review boundaries, and export clips through the local app.
*   **Required User Flow:**
    *   Provide a single documented launch command that starts a loopback-only local server and opens the app in the user's browser. No cloud deployment or external upload is required.
    *   Upload/select a local video and display a preview with its filename, resolution, frame rate, and duration when available.
    *   Select a court region once per video in the source preview. Keep motion thresholds and other tuning options in an advanced section.
    *   Provide an Analyze action with progress, a clear processing state, and understandable errors. Long-running analysis must keep the UI responsive and prevent accidental duplicate runs.
    *   Show an editable candidate list with keep/skip, preview, exact in/out frames, and selected-clip export. Save the clip manifest and make the selected court region and measured activity available for review.
*   **Results:** Show source duration, footage kept or cut, review progress, and how many manually marked points are kept whole, split or cut, or missed. Report downtime cut and clips without a point only when the full source has been marked.
*   **Architecture:** Keep court-motion measurement and clip proposal logic separate from the UI. Reuse the same backend from the app and CLI. Keep footage and analysis local by default.
*   **Acceptance:** The MVP must launch and complete the workflow through the UI using a valid video and a court region. Reuse the selected region for repeated analyses of that upload.

### 1. Motion-Based Rally Candidates
*   **Input:** A recording with a stable court view and a court region selected once for that recording.
*   **Logic:** Use OpenCV frame differences at a fixed sampling rate to measure the share of changed pixels in the court region. Smooth motion over time, bridge brief lulls, and use sustained activity to propose footage to keep. Keep settings configurable for different camera views.
*   **Court Zones:** Divide the court region into zones and measure how widely motion is spread. A sustained shift to localized motion can suggest an earlier end for review. Players regrouping may still move across multiple zones, and live play can be localized. Use padding to protect the start and end of play.
*   **Clips:** Reject very short motion intervals, add configurable before/after padding, clamp to the video, and merge overlapping padded candidates.
*   **Review:** Present results as proposals. High-fives, resets, ball retrieval, camera bumps, edits, and lighting changes can affect motion scores. Provide keep/skip, manual clips, boundary edits, and source preview before export.
*   **Uncertain Boundaries:** Flag plausible boundary issues such as activity near the threshold, a zone-based ending, camera motion, a recording edge, or merged candidates. Store the reason, boundary, and source frame. These flags help prioritize review.
*   **Review Queue:** Provide All clips / Needs review views, previous/next flagged navigation, a visible active clip, and an explicit reviewed/unreviewed state. Retain original flags and original proposal boundaries after edits. Persist review decisions in the clip manifest; saving or exporting must not silently mark untouched flags reviewed. Boundary edits reopen review. Skipping a clip counts as a human disposition, and keeping it again reopens review.
*   **Keyboard Review:** Space plays/pauses; Left/Right steps one frame and Shift steps ten; N/P selects next/previous clips and Shift+N/P selects unresolved flagged clips; I/O sets in/out at the displayed frame; R toggles reviewed; X keeps/skips; Ctrl/Cmd+S saves; ? opens shortcut help. Do not intercept typing, native form-control keys, other browser shortcuts, IME composition, or keys in other workspace tabs. Disable editing shortcuts during processing/export/calibration. Out is exclusive in manifests and includes the displayed frame when set with O.
*   **Export:** Reuse source frames and actual FPS; reuse saved proposals for edits and exports. Save original proposals and reviewed boundaries in a manifest. The OpenCV MVP exports silent MP4 clips; label the lack of audio in the UI and documentation.
*   **Acceptance:** Test quiet footage, sustained activity, short lulls, zone-based endings, camera movement, padding, source bounds, cancellation, exact exported frame counts, and the browser review/export flow. Validate real quality on the user's footage; synthetic tests do not establish rally accuracy.
*   **Evaluation:** Mark rally boundaries on separate footage for evaluation. Compare court-motion rules with and without zone-based trimming. Report downtime removed, live play removed, missed rallies, extra clips, boundary errors, and review time.

### 2. Manual Speed Estimate (Optional)
*   Accept user-supplied court-floor positions beneath contact and at landing, with elapsed time or selected source frames and actual FPS.
*   Divide horizontal displacement by flight time. Label the result as average horizontal speed.

---

## Project Structure
```text
volleyball_analyzer/
├── app.py                 # Local web server entry point / browser launcher
├── ui/                    # Local API plus HTML/CSS/JS for upload, preview, and results
├── data/                  # Source videos
├── outputs/               # Clip exports, manifests, and experiment results
├── src/
│   ├── video.py           # Video input validation and frame extraction
│   ├── court_motion.py    # Court zones, motion sampling, and candidate cuts
│   ├── clip_evaluation.py # Compare selected cuts with manually marked points
│   ├── rallies.py         # Motion candidates, reviewed intervals, and clip export
│   └── speed_calc.py      # Optional manual speed calculations
├── tests/                 # Backend checks and app workflow verification
└── main.py                # CLI pipeline entry point
```

Keep the browser UI separate from the reusable analysis backend. The existing CLI
remains available for automation and debugging.
