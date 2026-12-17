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

## Low-light frame selection

For a quick pick from one noisy burst, use the [sharpness command](../README.md#pick-a-frame-from-a-burst)
with `--low-light`. It prints a ranked list of local filenames. The
optional PNG shows the highest-ranked frame with green marks in the
selected region. Use a new filename each time. The tool never writes
to the input files. Unlike the numbered burst check, it needs no
references and cannot classify a frame as acceptably sharp. Even a
completely soft burst has a first result.

The default ranking measures the RMS difference between the crop
and a one-pixel Gaussian blur. The low-light option uses the same
two- and four-pixel blur comparison as the numbered burst check.
For ranking only, it subtracts 0.012 times the squared default score
from the squared band score, floors the result at zero and takes the
square root. The coefficient approximates the relative variance of
these two filters under independent white noise. Fine texture also
contributes to the estimate. Equal scores keep input order. The
preview highlights band differences of at least four grayscale levels.
Do not interpret an empty overlay as a focus failure.

### Generated JPEG checks

Development exposed two failures. In a 6000 × 4000 burst with more
noise on the softer frames, both the original selector and the
uncorrected band score chose the blurriest of four images. Noise
correction restored their expected order on that example. A preview
threshold of six missed most of a test edge at one-eighth brightness,
so the threshold was reduced to four before fresh tests.

Each test burst contains eight JPEGs at quality 92 showing one
fixed pattern of circles, lines and a vertical edge. The blur radii
are 0.4, 0.7, 1.2, 1.5, 1.8, 2.0, 2.2 and 2.6 pixels in shuffled
order. A pick counts as a keeper if it selects either of the two
smallest radii. Noise is additive Gaussian in 8-bit levels after
scaling brightness. A range means the standard deviation is drawn
uniformly per frame. The same files go to each ranker. The order of
rankers alternates between seeds. The 640 × 480 tests use 40 seeds
per condition. The preview check measures marks over a uniform area
and the fraction of rows marked within four pixels of the known edge
on the selected file. Noise alone can mark a row.

Each pair shows default / low-light mode. Times are median ranking
milliseconds per file including JPEG loading, excluding preview,
synthesis and interpreter startup.

| Brightness | Noise | Keepers out of 40 | Blank pixels marked | Edge rows marked | ms per file |
|---|---|---|---|---|---|
| Full | 4 | 40 / 40 | 0.008% / 0% | 100% / 100% | 1.36 / 2.32 |
| Quarter | 12 | 40 / 40 | 5.116% / 0.010% | 79.7% / 100% | 1.70 / 2.69 |
| Quarter | 10–14 | 10 / 40 | 6.669% / 0.008% | 78.0% / 100% | 1.70 / 2.68 |
| Quarter | 8–18 | 10 / 40 | 10.035% / 0.030% | 89.8% / 100% | 1.71 / 2.68 |
| Eighth | 12 | 20 / 40 | 4.154% / 0.002% | 58.0% / 84.7% | 1.67 / 2.67 |

The full-size check uses four new patterns scaled to 6000 × 4000
before blurring, with quarter brightness, noise 10–14 and RGB JPEG
encoding. The low-light picker selected radius 0.4 on all four.
The default selected a keeper once. Median time per image rose from
142 to 221 ms. This small synthetic test does not establish real
X-H1 keeper rate or speed. The patterns have strong edges, fixed
framing and no motion. Camera sharpening, correlated noise, changing
light and fine texture can all change the ranking. Check actual
exported images before relying on it.

Run from the repository root with NumPy and Pillow. Only temporary
synthetic files are used. The small test used seeds 129000–129039
and reproduced all selections and mask counts on a second run. The
large test used seeds 130000–130003. Timings vary. Recorded at
`94dcc0d` on Darwin 27.2.0 arm64 with Python 3.13.7, Pillow 13.0.0
and NumPy 2.5.5.

```sh
.venv/bin/python -m tools.check_low_light
.venv/bin/python -m tools.check_low_light --large
```
