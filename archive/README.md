# VBTrack archive

`pre-cleanup/` holds a snapshot of the earlier implementation and the assets
that were removed from the active app on the transition to court-zone clipping.

- `data/frames/` contains extracted source frames.
- `data/volleyball/` contains detector images and labels. The three ZIPs under
  `data/` are original annotation exports.
- `runs/`, `weights/`, and `yolov8n.pt` contain the prior training artifacts.
- `outputs/` contains prior motion experiments, diagnostics, and walkthroughs.
- The previous source, tests, documentation, and dependency lock are saved
  alongside the assets. `inventory.json` records the moved paths.

All six original recordings remain under the main project's `data/` folder.
The snapshot preserves original run metadata, which can refer to absolute
paths from before the move. Adjust those paths if reproducing an experiment.
