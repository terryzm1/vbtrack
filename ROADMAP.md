# VBTrack roadmap

The app proposes volleyball cuts from motion inside a court region. Its main
goal is to reduce editing time while keeping live play. The source monitor,
flagged review, keyboard shortcuts, marked-point evaluation, and silent clip
export are available now.

| Milestone | Status | Evidence |
|---|---|---|
| Court selection and motion clipping | Implemented | Choose four corners once per upload and rerun with the same region |
| Clip review and export | Implemented | Review flags and exact frame edits are saved with the selections |
| Point coverage evaluation | Implemented | Manually marked points can be checked against the selected cuts |
| Benchmark on a separate recording | Next | Measure retained play, downtime cut, extra clips, and correction time |
| Restore saved runs | Planned | Reopen the source, court region, marks, and edits after a refresh or restart |

1. Use development footage to compare the looser motion setting with zone
   trimming on and off. Change one setting at a time, and record camera view,
   source FPS, settings, and analysis time.
2. On a separate recording, mark the first and last frame of each point across
   a complete section. Report whole, cut or split, and missed points alongside
   play removed, downtime removed, and clips without play. Mark every point
   in the section before certifying it as fully reviewed.
3. Time corrections on comparable footage. Record the number of boundary
   edits, skipped clips, and manually added clips. Compare ordinary review
   and flagged review, accounting for reviewers who have already seen a video.
4. Prioritize the changes the benchmark reveals. Likely candidates are better
   handling of camera cuts, reopening saved work, splitting merged clips, and
   preserving source audio if silent exports are a limitation.

Player highlights and match statistics are future extensions. The
[archive](archive/README.md) records the earlier experiments and assets.
