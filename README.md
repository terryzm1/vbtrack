# Volleyball analyzer — Phase 1

A local web app that proposes volleyball rally clips from court motion. Review
the boundaries, measure how the cuts cover manually marked points, and export
selected clips. The main workflow uses OpenCV and NumPy.

## Setup

Use Python 3.12. This checkout has an isolated `.venv`; activate it with:

```sh
source .venv/bin/activate
python app.py
```

For a fresh checkout:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

The app opens at **http://127.0.0.1:8765** in your browser. On this Mac you can also
double-click `launch.command`. Keep the terminal open while using the app; press
Ctrl+C there to stop it. Use `python app.py --port 8766` if the default port is busy,
or `--no-browser` to start only the server. `python main.py --help` opens CLI help.

## First version: rally clipping

1. **Import video.** Select or drop a recording. Files stay on this computer.
2. **Select court.** Click near-left, near-right, far-right, and far-left around
   the visible playing region, then choose **Use court**. The region is reused
   for each analysis of the current upload.
3. **Find clips.** The background job measures changed pixels in the court and
   suggests intervals to keep. Review, edit, and export from the same workspace.

Under **Settings**, tune the percentage of changed court pixels, how long to
bridge a lull, minimum activity, and padding. The starting settings are 8% motion,
1.5 seconds of gap tolerance and minimum activity, and one second of padding on
each side. Zone trimming uses a sustained shift from distributed to localized
motion to suggest earlier endings. High-fives, camera shifts, and between-point
activity can still produce proposals, and quiet play can be trimmed.

Review the candidate table below the monitor. **Preview** selects an interval;
**Play** reviews only that range. **Full source** restores unrestricted playback.
Edit In/Out frame numbers, or seek to a frame and use **Set in / Set out**. Out is
exclusive: In 100 / Out 160 exports frames 100 through 159. Set out includes the
currently displayed frame. Uncheck Keep to skip a candidate; use **Add clip** if
motion detection missed an interval. **Save** persists the choices without
rerunning detection. **Export selected** saves the review and creates individual
MP4 downloads in the background. Both analysis and export can be cancelled.

### Uncertain-boundary review

Original proposals carry review flags for court activity near the threshold,
zone-based endings, widespread movement outside the court, recording edges,
or merged candidates. Select **Needs review** in the clip filter and use the
flag navigation arrows. **Mark reviewed** resolves a flag. Editing a boundary
reopens it. Saving preserves the original proposals and flags in `clips.json`.

| Key | Action |
|---|---|
| Space | Play / pause |
| Left / Right | Step one frame |
| Shift + Left / Right | Step ten frames |
| N / P | Next / previous clip |
| Shift + N / P | Next / previous unresolved flagged clip |
| I / O | Set in / out at current frame; O includes that frame |
| R | Toggle reviewed |
| X | Keep / skip |
| Ctrl/Cmd + S | Save review |
| ? | Show shortcut help |

Shortcuts operate in video review, pause during processing, export, or court selection, and
leave text/number fields and native form interactions alone. Check All clips as
well: a lack of flags does not guarantee a correct rally or boundary.

**Clip exports are silent** and retain source resolution and FPS. Video frames are
re-encoded with OpenCV. Original proposals and reviewed choices are stored in
`outputs/<run>/clips.json`; exports and their provenance are under
`outputs/<run>/clips/<export>/`. Existing results are never overwritten by a new
export. Download the manifest to preserve the boundaries; no clip-review history
UI is provided after a browser refresh/server restart in this version.

### Review removed footage

Open **Review removed footage** to preview gaps in the current clip selection.
Flags indicate sustained court activity, activity near the motion threshold,
or footage immediately after a zone-based ending. These are places to check.
Use **Show all gaps** to inspect quiet stretches as well.

Preview a gap, use the playhead and **Use current start/end** (or **I/O**) to
mark the rally, then choose **Restore as clip**. The ending frame is inclusive
in the restore controls. Review the new clip and save or export as usual.
To join a clipped tail to a rally already in the list, extend that clip's
existing Out boundary. Gaps update as you adjust boundaries or keep and skip clips.

### Evaluation

Open **Evaluation** after analysis to see source duration, selected clip count,
time kept and cut, review progress, and analysis time. Kept time counts unique
source frames, even if selected clips overlap.

To measure point coverage, use the source monitor to find a point's first and
last frame. Enter those frames or use **Use current start** and **Use current
end**, then choose **Add point**. Repeat for points inside and outside the
proposals and select **Save evaluation**.

A point is fully kept when one selected clip contains the entire marked
interval. Footage cut away or split between exports counts as **Cut or split**.
A point with no selected footage counts as **Missed**. Point results apply only
to the marked intervals. Check **I marked every point in the source** to also
see downtime cut and clips without a point. The saved clip manifest includes the
reference marks and evaluation, and saved marks carry over when you rerun
analysis for the same upload.

`motion.csv` contains the sample-by-sample motion in each zone. The optional
flight-speed calculator in **Settings** uses manually entered floor positions
and elapsed time or frame numbers.

CLI equivalents:

```sh
python main.py court-clips data/match.mp4 --points .05,.9 .95,.9 .85,.4 .15,.4 --output outputs/match
python main.py export-clips data/match.mp4 --manifest outputs/match/clips.json --output outputs/match-export
```

Use normalized source coordinates for the four corners in the CLI, where
`0,0` is the top left and `1,1` the bottom right.

## Repository layout

- `data/` holds original recordings and local video uploads.
- `outputs/` holds motion CSVs, summaries, clip manifests, and exports from new runs.
- `src/` contains court-motion analysis, point evaluation, clip export, and manual speed math.
- `ui/` contains the local HTTP server and browser workspace.

See the [roadmap](ROADMAP.md) for the next evaluation and editing milestones.
Earlier training assets, source snapshots, and experiment outputs are catalogued
in the [archive](archive/README.md).

## Verification

```sh
python -m unittest discover -s tests -v
node --test tests/review.test.cjs
```

The tests cover region validation, motion candidates and zone endings, point
coverage, reviewed boundaries, cancellation, and exact exported frames. Use
manually reviewed real recordings to evaluate rally accuracy. For a browser
check, run `python -m tests.browser_fixture` and open the printed URL. It starts
with a synthetic source ready for court selection.

## License

VBTrack is licensed under the [MIT License](LICENSE).
