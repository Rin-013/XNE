# Check sustained detail in an exported burst

Use an existing fixed-composition series of JPEGs or 8-bit PNGs on your
Mac. Put only the test burst in `burst/`. Keep its original sequential
numbering, for example `DSCF0123.JPG` through `DSCF0150.JPG`. Use one
common prefix and split any numbering rollover into separate runs.

In `sharp/` and `soft/`, put at least two independently inspected examples
of each class, separate from the burst. Use the same stationary subject,
framing, exposure, ISO, lens, aperture, pixel dimensions and processing.
Judge the chosen region at full size before scoring. The reference files
set the threshold. Do not pick them from the scored run or change them
after looking at results.

From the XNE directory with Pillow in the venv, run

```sh
.venv/bin/python -m xne.burst burst/*.JPG --sharp sharp/*.JPG --soft soft/*.JPG
```

The default region is the middle half of each dimension. Append
`--box LEFT TOP RIGHT BOTTOM` with pixel coordinates after orientation
to isolate a fixed detail. The command reads images locally. It prints
JSON without filenames, image pixels or EXIF. Errors can contain paths.

- `first_confirmed_frame` gives the third frame of the first uninterrupted
  run passing the detail threshold. It is null if no run qualified.
- `longest_run` counts consecutive passes. `fraction_passing` uses observed
  files as the denominator. Missing frame numbers break a run.
- `frames` starts at 1 relative to the lowest file number. Gaps appear in
  those numbers. Sorting by number cannot recover deleted frames if an
  export renumbered them.

This measures detail in saved images. There is no AF trigger timestamp,
lens position or independent optical ground truth. It cannot establish
AF lock, acquisition latency or a stock comparison. Camera motion, subject
motion, texture changes, crop drift and mismatched noise can invalidate it.

## Scoring and checks

For each oriented crop, take the RMS difference of two grayscale Gaussian
blurs with radii 2 and 4 pixels. The threshold is halfway between the lowest
sharp and highest soft reference scores. The tool rejects overlapping
references, unequal sizes, file reuse and duplicate frame numbers. As a
coarse mismatch check, reject the burst if any frame's original fine-edge
RMS exceeds twice the largest reference value. Smaller mismatches can
still slip through. This check can also reject genuine changes in detail.

Development on generated JPEGs exposed a false positive. At quarter
brightness with noise standard deviation 24 and reference noise 4, the
blur comparison alone misclassified 80 of 96 soft frames as sharp across
four patterns. This led to the additional mismatch check.

Validation used commit `3d84e76`, Python 3.13.7, Pillow 13.0.0 and NumPy
2.5.5 for generating images on Darwin 27.2.0 arm64. Eight new 640 × 480
patterns of ellipses and lines (seeds 63000–63007) each supplied six
reference images and 48 test frames per condition. Blur radii of
0.3–0.7 pixels were labeled sharp and 1.8–2.8 soft before noise and JPEG
encoding at quality 92. Each sequence contained 24 of each class. The first
three-frame run ended at frame 8. Noise values are standard deviations
in 8-bit intensity units.

| Brightness | Test / reference noise | Accepted bursts | Incorrect frames in accepted bursts | Median ms/image |
|---|---:|---:|---:|---:|
| Full | 4 / 4 | 8 / 8 | 0 / 384 | 2.39 |
| Quarter | 12 / 12 | 8 / 8 | 0 / 384 | 2.74 |
| Full | 20 / 20 | 8 / 8 | 0 / 384 | 2.86 |
| Full | 20 / 4 | 8 / 8 | 0 / 384 | 2.81 |
| Quarter | 24 / 4 | 0 / 8 | No scores | — |

All accepted bursts confirmed at frame 8. One separate 6000 × 4000 RGB
test (seed 64100) took 1.42 seconds to analyze four references and four
test JPEGs and correctly confirmed at frame 4. Timings include image
loading and scoring, excluding synthesis and interpreter startup. These
simple patterns have well-separated blur classes. Real X-H1 accuracy,
including borderline defocus and moving subjects, remains unmeasured.
