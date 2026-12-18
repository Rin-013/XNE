# Check sustained detail in a burst

Use a fixed-composition series of JPEGs, 8-bit PNGs or X-H1 RAFs on your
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

## X-H1 RAF previews

Open a burst of X-H1 RAF files directly in [Burst Review](#visual-burst-review)
or pass them to `xne.sharpness` or `xne.burst`. Use only RAFs for the whole
run, including references. Keep matching JPEGs out of the selection to
avoid scoring two versions of the same shot.

```sh
.venv/bin/python -m xne.sharpness burst/*.RAF --track --box 800 480 1120 800
```

The example follows a central detail in a 1920 × 1280 preview. The window
title gives the oriented preview dimensions. All coordinates, scores and
**100% crop** refer to the embedded JPEG. The JSON reports include
`"source": "raf_preview"`. Small focus differences can disappear during
resizing or sharpening. Check your finalists with full-resolution exports.
Focus stacking still requires exports. The separate
[Denoise button](stacking.md#denoise-a-raw-burst-in-16-bit-color)
uses the full sensor data to create a 16-bit TIFF on your Mac.
For one image, [export the selected frame](../README.md#develop-an-x-h1-raf-into-a-16-bit-tiff-on-your-mac)
directly. Exposure and highlight settings leave ranking and crops unchanged.

For review and ranking, XNE reads the [RAF header offsets documented by ExifTool](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm#L1229-L1248)
and decodes only the declared JPEG. It leaves the sensor data untouched.
Use a JPEG export if the preview is missing or unsupported.

On 2026-12-17 the Mac reviewer opened, ranked and zoomed two public
CC0 [raw.pixls.us](https://raw.pixls.us/) X-H1 samples, one compressed
and one uncompressed. Both original SHA-256 hashes were unchanged.
The [sample records](../evidence/hardware.json) give the sources and
measurements. Both files report firmware 1.01. They establish compatibility
with those files only. They lack focus labels and do not test AF on 2.15.

### Checking TIFF exposure

In Burst Review, select an X-H1 RAF and click **Preview**. The Mac
develops that frame into a temporary 16-bit Display P3 TIFF. Adjust
**Exposure (EV)** or **Compress highlights** to render again. Turn on
**Mark clipping in pink** to locate highlights at the output limit.
Check whether an important detail falls in the marked area. A few
specular reflections can be fine. Zero clipping alone cannot establish
that texture survived capture.

**Use settings** copies the two adjustments to the main window for
subsequent exports. **Cancel** or Escape leaves them alone. If you close
the window during a render, let it finish in the background before
starting another. The temporary file is removed after processing. Allow
about 200 MB of temporary space. Saving an image is a separate step.

The counter checks all 24 million pixels. A pixel counts once if any
RGB channel is 65,535, regardless of alpha. Each pink mark covers a
4 × 4 block containing at least one such pixel before window resizing.
The display copy is reduced to 8-bit sRGB. Use the TIFF in a color-managed
editor to assess wide-gamut color. A denoised blend can differ from
this single-frame preview. The count describes the TIFF output only.

On 2026-12-18, the two public samples above gave the following counts
on an M2 Mac. Only the last column uses highlight compression.

| Sample | −0.5 EV | 0 EV | +0.5 EV | 0 EV compressed |
|---|---:|---:|---:|---:|
| 2537 | 1,651,456 | 3,133,624 | 3,919,046 | 0 |
| 2538 | 1,376,081 | 2,984,387 | 3,837,547 | 0 |

The eight previews took 1.77–1.99 seconds each including Swift
compilation and temporary file handling, excluding window drawing.
The [Mac integration test](../tests/test_develop.py) compares both
0 EV counts and masks with separately exported TIFFs. The desktop
workflow also matched the second sample's saved TIFF at −0.5 EV.
Three previously developed 2.15 TIFFs gave matching counts and masks
against a separate full-array calculation. That check only covers
the display and counting step. It did not rerender the 2.15 RAFs.

### Recorded focus point

Open at least two X-H1 camera JPEGs or two RAFs in Burst Review.
Choose **Start at JPEG point** or **Start at RAF point** to center a
box on the first file’s recorded point. The default side is one tenth
of the shorter dimension, at least 128 pixels when available. This
gives 400 × 400 on a 6000 × 4000 JPEG and 128 × 128 on a 1920 × 1280 preview.
If you already drew a box, the button keeps its size. XNE shifts the
box inward near the edges. Check that the blue box covers your subject,
redraw it if needed and choose **Rank burst**.

**Show JPEG point** or **Show RAF point** toggles an amber ring on the fitted frame. After
ranking, select each file to compare the ring with the blue tracked
region. Later points never steer tracking, change a score or appear
in the separate labeling window. The ring is hidden at 100% zoom.
If the point is unavailable, select a detail by hand. Use manual
selection for PNGs, edited files and crops with stale camera metadata.

The marker is approximate. XNE reads the two unsigned shorts in
[Fujifilm FocusPixel](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm#L348-L352)
when the EXIF dimensions match the decoded JPEG. It treats them as
zero-based coordinates and applies the image orientation. Pixel
origin has not been independently calibrated. The box size is an
XNE choice. A recorded point can be misleading after recomposing
or in manual focus, as the [Focus Points project](https://focuspointslrc.github.io/Focus-Points/docs/Focus-Points.html)
explains. Judge identity and sharpness from the picture.

On both [public 1.01 files](../evidence/hardware.json) the point was
(961, 775) in a 1920 × 1280 preview. The Mac window started with box
(897, 711, 1025, 839) and found a candidate in the second file.
This pair has no verified motion labels. Neither file supplied EXIF
SubjectDistance. A [community X-T2 study](https://discuss.pixls.us/t/help-needed-fuji-focus-distance-tags/61859)
suggested two offsets in [RAFData](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm#L1447-L1513).
Both X-H1 samples read zero at 0x2550, outside the proposed encoding.
The values at 0x20e4 differed, with no evidence establishing lens
position or direction. XNE does not use either field for tracking.

To repeat the metadata check, use local copies named `2537.RAF` and
`2538.RAF` from the sample records. Only the research command checks
the RAFData block, after verifying the two public SHA-256 hashes.
The reviewer reads the embedded JPEG and leaves the files untouched.

```sh
.venv/bin/python -m tools.check_raf_tracking artifacts/xh1-samples --focus
```

### Paired X-H1 files

At `46aa8ff`, 30 private JPEG and RAF pairs reporting firmware 2.15
and the XF90mmF2 R LM WR decoded on the Mac. All recorded points agreed
within two preview pixels per axis after applying orientation and
scaling JPEG coordinates by 0.32. All were near the center. This
checks consistency at those locations only. Neither EXIF nor the
two experimental RAF fields above established subject distance.

The [ExifTool Fujifilm definitions](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm)
interpret the low four bits of tag 0x102d as focus mode and the low
byte of 0x1103 as drive mode. All 30 exposures indicated AF-S and
single-frame drive. Tag 0x1300 indicated blur risk in 23 exposures.
Tag 0x1301 gave no focus warning. Neither flag measures optical focus.

Pair files by stem and check matching capture settings and timestamps.
Group consecutive numbered shots with the same dimensions, orientation,
lens and focal length, allowing zero or one second between adjacent
whole-second capture times. This yielded six groups of two to seven
frames and three singletons. For each group and format separately, use
the first recorded point, the default box and low-light scoring. Fixed
crops gave the same winner across formats in all six groups. Ordinary
tracking and rotation matching each agreed across formats in five.
Fixed and tracked full-resolution picks differed in three groups.
These comparisons have no independently marked subject or sharpness
labels. They cannot establish which pick was better or how quickly
the camera focused. Keep these exploratory groups separate from blind
evaluation. The originals, paths and individual scores remain local.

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

## Following a moving detail

Use [the tracked picker](../README.md#follow-a-moving-subject-in-a-burst)
on equal-sized JPEGs, 8-bit PNGs or X-H1 RAF previews. Pass the files in capture order.
Select a textured area on the subject in the first image. Keep as much
background as possible outside the box. Coordinates are left, top, right
and bottom after orientation. Right and bottom are exclusive. Avoid
long narrow strips. Start a new series if the subject changes size or
rotates significantly.

Inspect the cyan box on the preview before accepting the winner. The
tracker follows a grayscale pattern. It cannot tell two identical
subjects apart. A skipped file means the tracker did not find a reliable
match. A scored file can still contain the wrong subject. If only the
first frame matched, it wins by default. For a group crossing paths,
split the burst and reselect the subject after the crossing.

### Method

The [tracker](../xne/tracking.py) keeps the first patch unchanged.
It reduces the template to at most 64 pixels on the long side, requires
at least 16 on the short side and smooths the grayscale proxy. The
initial standard deviation must reach three grayscale levels. It finds
the best normalized correlation within one box width and height of the
previous match. After a miss the search extends to two widths and heights.
The match needs a correlation of at least 0.65 and a margin of 0.08 over
the next peak outside a neighborhood extending a third of the box in
each direction. For selections longer than 128 pixels on either axis,
the tracker fits a parabola through the best correlation and its two
neighbors on each axis. Ties and boundary peaks keep their grid
coordinates. The refined position determines the displayed crop and
sharpness score. The next search and reversal checks still use the grid
position. Small selections keep their original positions. Applying the
fit to 112 × 96 selections reduced keepers from six to five in the
40 parallel look-alike bursts below.

In the development examples a reversing look-alike stole the track
in all eight bursts. The tracker now skips an apparent reversal when
the velocity changes by more than 0.6 box lengths per frame. Displacements
are normalized by width and height and averaged across missed frames.
After two misses the next search ignores velocity. A true reversal can
therefore cost two frames. These settings are experimental.

### Measuring small shifts in X-H1 previews

With a 320 × 320 detail the search grid is about five pixels apart.
To test movement between grid points, shift the crop origin of each
[public X-H1 preview](#x-h1-raf-previews) by known integer offsets.
This keeps the texture identical. Evaluate 15 locations per offset.
Values below are mean and maximum Euclidean position error in preview
pixels, before and after refining the crop. All 180 matches were accepted.

| Public sample | Shifts | Trials | Mean error | Worst error |
|---|---|---:|---:|---:|
| 2537 | Between grid points | 60 | 2.528 → 0.447 | 3.606 → 4.123 |
| 2538 | Between grid points | 60 | 2.554 → 0.612 | 3.606 → 2.236 |
| 2537 | Stationary and (5, −5) | 30 | 0.494 → 0.228 | 1.414 → 1.414 |
| 2538 | Stationary and (5, −5) | 30 | 0.494 → 0.294 | 1.414 → 1.414 |

The worst case increased on sample 2537. Both files show the same scene.
These controlled shifts cannot establish a higher keeper rate or better
camera AF. The original 6,720 small and 96 large generated validation
rows below matched the prior results excluding timing.

To repeat the check, put the two files linked in
[hardware.json](../evidence/hardware.json) in a local folder as
`2537.RAF` and `2538.RAF`. The command checks their hashes offline.

```sh
.venv/bin/python -m tools.check_raf_tracking artifacts/xh1-samples
```

### Generated moving burst checks

Each row uses 40 eight-frame 640 × 480 JPEG bursts. The target translates
55 pixels horizontally per frame with smaller vertical shifts, except
in the stationary control. The first box is 112 × 96. All methods use
the same low-light score. A keeper must select a visible target with
at least 0.75 intersection over union with its known box and a blur
radius of 0.4 or 0.7 pixels. The fixed picker always uses the starting
box, so a sharp frame at the wrong location cannot count. The known
box control scores the true location on visible frames only. It selected
a keeper in all 40 bursts per condition.

| Scene | Fixed keepers | Tracked keepers | Visible frames skipped | Wrong visible matches | Median tracked ms/file |
|---|---:|---:|---:|---:|---:|
| Still | 40 | 40 | 0 / 320 | 0 | 2.16 |
| Moving | 7 | 40 | 0 / 320 | 0 | 2.31 |
| Hidden for two frames | 7 | 40 | 0 / 240 | 0 | 2.77 |
| Hidden, look-alike turns back | 6 | 40 | 0 / 240 | 0 | 2.73 |
| Hidden, look-alike continues | 7 | 6 | 0 / 240 | 0 | 2.31 |
| Rotating 4° per frame | 7 | 31 | 146 / 320 | 2 | 3.02 |
| Subject reverses direction | 7 | 40 | 80 / 320 | 0 | 2.85 |

The subject was absent on frames four and five in the three hidden
conditions. Tracking skipped both frames and found the target on frame
six in all 40 bursts with no decoy or a reversing decoy. A sharp copy
continuing along a parallel path 30 pixels away produced **80 wrong
matches in 80 hidden frames** and won 34 bursts. Recovery on frame six
did not undo those wrong picks. The rotating subject also produced one
winner at an incorrect location.

The generator uses quarter brightness, Gaussian noise with standard
deviation 10–14, quality 92 and the eight shuffled blur radii above.
At least one sharp frame remains visible. Synthetic targets are
rectangular patches with repeated lines and circles. These results
cannot establish accuracy on people, eyes, animals or X-H1 exports.

Four additional moving bursts at 6000 × 4000 RGB produced four tracked
keepers and one fixed keeper. Median processing cost including loading
was 122 ms per file tracked and 116 ms fixed. Timing excludes startup,
image generation and preview output. The small moving fixed control
took 1.45 ms per file.

Reproduce from commit `3a7fcae` with Pillow 13.0.0 and NumPy 2.5.5
on Python 3.13.7, Darwin 27.2.0 arm64. The development seeds were
151000–151007 and 151010. Validation used 152000–152039 and 153000–153003.
The small test reproduced all 6,720 rows excluding timing. The local
CSV without timing had SHA-256
`aa198af829d3f1e0bb91c2b86055f11beb6841c3b93748115268ca2293bcb703`.

```sh
.venv/bin/python -m tools.check_tracking --validation
.venv/bin/python -m tools.check_tracking --validation --large
```

## Matching a turning detail

In [Burst Review](#visual-burst-review), select **Match rotated details**
before ranking if the subject tilts within the frame. Check the crop
against the original, especially if another subject looks similar.
Choose **New selection** and clear the option to return to ordinary
tracking. Files stay unchanged. The command-line equivalent is

```sh
.venv/bin/python -m xne.sharpness path/to/burst/*.JPG --track --rotate --box 800 480 1120 800
```

The search adds copies of the initial grayscale template rotated by
±12° and ±24°. Each rotated score loses 0.05 before competing with
the upright score. All orientations share the same peak and ambiguity
checks. The box stays axis-aligned with its original dimensions.
This cannot identify a face, handle every change in size or infer
how a subject looks from a different viewpoint.

On [404 generated bursts](../evidence/burst-turns.csv), the original
three methods reproduced their earlier results. On the 40 turning
bursts, Track located 128 of 280 frames after the anchor and picked
31 sharp winners. Turns located all 280 and picked 40 sharp winners.
Both picked the parallel copy 36 times in 40 bursts. In a separate
generated test with 24 turning subjects, first-frame returns after
two hidden frames improved from 1 to 24. When an identical replacement
continued the turn, false matches rose from 24 to 142 in 144 frames.
Keep the option off when identity is uncertain. See also the
[virtual lens results](evaluation.md#turning-details-in-virtual-autofocus).

At `d9fcfd2`, the first set used seeds 214000–214039 and 216000–216003.
The separate textured JPEG check used seeds 385300–385323 with
96 × 80 boxes and turns up to ±32°. Reproduce the first set with

```sh
.venv/bin/python -m tools.check_burst_labels --rotate > artifacts/burst-turns.csv
cmp artifacts/burst-turns.csv evidence/burst-turns.csv
```

## Checking a steady path

If you expect smooth motion and have an evenly spaced sequence, try

```sh
.venv/bin/python -m xne.sharpness path/to/burst/*.JPG --low-light \
  --track --steady --box 2040 1440 2760 2160 --preview steady.png
```

Use coordinates for your subject in the first frame. Compare with the
ordinary tracked ranking before discarding any images. Leave off
`--steady` for abrupt sideways motion, uneven capture intervals or
missing files. The check uses future frames and runs only on saved bursts.

After matching, the picker examines one to three consecutive frames
bracketed by two matches on each side. It never bridges a skipped frame.
The incoming, outgoing and interpolated velocities must agree within
0.35 box lengths per frame. It checks for a change of at least 0.12 at
each boundary, then skips the interval if every offset from the straight
path exceeds 0.20 box lengths along their mean direction. Requiring
changes at both ends reduced false alarms on smooth bends in development.
The check does not change the matching process or sharpness scores.

### Subject switch tests

The comparison uses the same low-light score and keeper definition as
the moving burst tests. Each row below covers 40 new eight-frame bursts
at 640 × 480. Counts compare ordinary tracking / tracking with
`--steady`. Only a visible, correctly located subject in one of the
two sharpest blur classes counts as a keeper.

| Look-alike movement during occlusion | Frames scored on copy | Bursts won by copy | Keepers |
|---|---:|---:|---:|
| Previous two-frame case, 30 pixels below the path | 80 / 0 | 35 / 0 | 5 / 40 |
| Offset 24–48 pixels above or below | 84 / 16 | 37 / 7 | 3 / 33 |
| Offset 8–16 pixels | 84 / 66 | 36 / 30 | 4 / 10 |
| Same path | 84 / 84 | 33 / 33 | 7 / 7 |

The last three rows replace the subject for one to three frames at
varying times. The smallest blur radius falls inside that interval and
the second smallest falls outside. In the 24–48 pixel case the keeper
rate rose by 75 percentage points (95% paired interval 60 to 87.5,
2,000 resamples by seed with seed 156000). At zero offset the copy
cannot be distinguished by motion.

**The same pixels can represent a genuine sidestep.** Relabeling the
24–48 pixel copy as the original subject made all 40 winners keepers
under both rules. However the motion check skipped 68 additional valid
frames, including 33 of the 40 sharpest frames. It selected the sharpest
blur class in just seven bursts, down from 37. This is why the check is
optional.

Both methods selected 40 keepers at rest, 40 in ordinary motion, 40 on
gentle reversals, 38 on faster reversals, 39 with an empty two-frame
occlusion, 40 with a reversing decoy and 31 with rotation. The original
tracker already skipped 80 frames on faster reversals. The added check
caused no further losses in either reversal control. The ordinary moving
test took a median 2.34 / 2.37 ms per file on this Mac. None of these
generated-image results establish identity recognition or camera AF gains.

Run at `c28faa8` on Darwin 27.2.0 arm64, Python 3.13.7, NumPy 2.5.5
and Pillow 13.0.0. Development used seeds 154000–154007 and validation
used 155000–155039.

```sh
.venv/bin/python -m tools.check_tracking --steady --validation
```

A second run matched all 11,520 rows excluding timing. The local CSV
without timing had SHA-256
`3f1f80c3559c737f3e93391ff0e2748d49b84265f3b80cad46d7a69c85cb743f`.
All 320 pairs of switch and sidestep JPEGs matched byte for byte.
The previous 6,720 ordinary tracking rows reproduced excluding timing.

## Reacquiring a detail after a gap

Compare the ordinary tracker with a wider search after two or more
consecutive missed matches. Search up to one box length per elapsed
frame, capped at four in each direction. Keep the original template,
competitor check and ranking. Keep the wider search opt-in.

Use development seeds 213000–213007, validation seeds 214000–214039
and 2,000 paired resamples with seed 215000. Compare the seven
ordinary scenarios with three four-frame gaps. Use the existing
640 × 480 noisy JPEG scenes. In the gap tests frames 3–6 have no
subject. Randomly assign the two sharpest blur classes to two of
frames 1, 2, 7 and 8. Test a clean return and an identical copy near
the old location alongside the returning subject on frame 7. Also
relabel the clean return as a look-alike in both final frames. This
last case tests an identity ambiguity with exactly the same pixels.

Count matches on return, skipped visible frames, matches during the
gap, wrong winners, keepers and median time per file. Include a
separate full-resolution clean return. The known-box reference sees
only the intended subject. No camera input or personal images.

### Recovery results

For a single distinctive subject that leaves view briefly, run from
the XNE directory with files in shooting order. Replace the example
coordinates with your subject's box in the first image.

```sh
.venv/bin/python -m xne.sharpness path/to/burst/*.JPG --low-light \
  --track --reacquire --box 2040 1440 2760 2160 --preview recovered.png
```

**Check the subject in the cyan box after a gap.** The wider search
matches appearance and cannot establish identity. It keeps the last
good box as its center and resets to the ordinary search after a
match. It needs no camera connection and leaves the originals alone.

Each pair below shows ordinary / wider search across 40 bursts. A
keeper requires the intended subject, box overlap of at least 0.75
and one of the two sharpest blur classes. The [full results](../evidence/burst-reacquire.csv)
also include the known-box reference and per-file timings.

| Return | Correct on frame 7 | Correct on frame 8 | Wrong winners | Keepers |
|---|---:|---:|---:|---:|
| Clean | 0 / 39 | 0 / 39 | 0 / 0 | 34 / 40 |
| Copy also visible on frame 7 | 0 / 0 | 0 / 39 | 9 / 0 | 31 / 40 |
| Only a replacement appears | — | — | 0 / 21 | 34 / 19 |

For a clean return, keepers improved by 15 percentage points (95%
paired interval 5–27.5). With both subjects visible on frame 7, the
wider search ranked no frame-7 copy. The ordinary search scored 39
of them. Both methods incorrectly scored three of 160 empty frames
in each gap scenario. The clean and replacement cases had 320
byte-identical JPEG pairs. Only the labels changed. With the replacement,
the wider search scored the copy in 78 of 80 frames. The two sharpest
images could both be copies in that case. Keeper counts were unchanged
across all seven ordinary scenarios, including just four keepers in
40 bursts with a parallel look-alike.

In a separate four-burst check at 6000 × 4000 RGB, wider search
recovered all four subjects on return. Ordinary tracking recovered
none. Both still picked four keepers because sharp frames were
available before the gap. Median processing took 123 / 127 ms per
file including JPEG loading. Small clean returns took 3.41 / 3.38 ms.
These are indicative Mac timings during other work. All tests used
generated images. Accuracy on real X-H1 exports remains unmeasured.

Reproduce at `3631432` with Darwin 27.2.0 arm64, Python 3.13.7,
Pillow 13.0.0 and NumPy 2.5.5. Large seeds were 216000–216003.

```sh
.venv/bin/python -m tools.check_tracking --reacquire --validation
.venv/bin/python -m tools.check_tracking --reacquire --validation --large
```

Two small runs matched across 9,600 rows excluding timing. Local CSV
SHA-256 without the timing column was
`f5cc10f033dcd89373d1404095966766d29c76a7231c5dab575ea2111d1ab0bd`
for small and
`a2f55b58d0db1f79ede27d1069834eaa495c5062207c37611499bf44dd535916`
for large. The 6,720 previous ordinary tracking rows and both seed 42
benchmarks reproduced. All 277 tests passed.

## Visual burst review

Double-click **XNE Burst Review.command** in the project folder on
the configured Mac, or run `.venv/bin/python -m xne.review`. The
launcher uses this checkout's venv. It needs Python with Tk, Pillow
and NumPy. Close the review window to exit. There is no connection
to a camera, background service, upload or automatic file export.

One X-H1 RAF can be opened on its own for **Export frame**. When
browsing several RAFs before ranking, return to the first row before
drawing the tracking box. To change rows once the box is drawn, rank
the burst or choose **New selection** to clear it.

1. Choose **Open burst** and select at least two local X-H1 RAFs or
   JPEG/PNG exports from the same folder. Use equal dimensions after
   orientation. Files sort by name with numbers in numeric
   order. Split rollovers and mixed sequences before opening.
2. Drag across the subject in the first photo. Choose a distinctive
   detail with contrast and some surrounding texture. Avoid thin
   strips or an area containing several similar subjects.
3. Choose **Low light** for noisy images. Leave **Wider search** off
   around look-alikes. It uses the [gap recovery rule](#reacquiring-a-detail-after-a-gap).
   Choose **Rank burst**. Cancel or press Escape to abandon a run.
4. Choose **Suggested pick** to jump to the highest remaining detail
   score. Ties favor earlier files. Select other rows to compare
   the original detail with each match. **100% crop** shows a window
   of source pixels centered on the match without resizing. Choose
   **Fit frame** for context. The visible box is in the oriented image.
5. **Missed** means the tracker skipped the frame. **Check ID**
   flags every subsequent match until you mark the subject again.
   It also flags [brief path changes](#checking-a-steady-path)
   between manual marks. This check looks ahead in the saved files.
   Inspect other frames too. A switch can happen without a gap.
   **Exclude** removes a frame from consideration without changing
   the tracking path. **Restore** puts it back.
6. For an incorrect or missed match, select that frame, choose
   **Mark subject here** and click the subject's center. The reviewer
   retains the original box dimensions and reruns tracking from that
   photo. Earlier scores and exclusions remain. This replaces any
   later manual marks. The original crop stays visible for comparison.
   **New selection** clears the review and returns to the first photo.

All decisions live in memory. Note the selected filename before
closing the window or opening another burst. Keep exports outside
version control. The suggested pick can still be soft. These rankings
do not measure focus lock or acquisition time. Keep manually corrected
results separate from unassisted tracking and independent labels.

### Picking an action moment

Select a frame in the ranked list. The button below the list shows
the highest detail score's frame number within the selected frame
and up to three previous files. For example, **Frames 2–5 • Best is 2**
jumps from frame five to frame two. Selecting a different frame updates
the range. A tie favors the most recent file. Excluded and missed
frames still take up a slot. The button stays disabled if the current
frame wins or there is no eligible match. The whole-burst pick stays
available separately. These are positions in the file list, with no
assumption about frame rate or missing photos.

Use the **Check ID** hint to inspect the subject. In particular, the
highest score may belong to a look-alike. A real sidestep can trigger
the same warning, so the reviewer keeps flagged frames eligible.

At `128aac8`, run `.venv/bin/python -m tools.check_tracking --recent`.
Each row below covers 40 generated low-light eight-file JPEG bursts
(seeds 220000–220039, reused across scenarios). Pick at file five,
using files two through five. The tracker starts at file one and uses
ordinary search. The warning can use later files. Count a keeper only
when the subject is visible, the blur radius is at most 0.7 pixels and
the selected box overlaps the true box by at least 0.75 IoU. The first
two columns use ground truth without requiring successful tracking.

| Scenario | Sharp at five | Sharp available | Keepers | Incorrect matches | Picks flagged |
| --- | ---: | ---: | ---: | ---: | ---: |
| Straight | 7 | 24 | 24 | 0 | 0 |
| Reverse | 7 | 24 | 24 | 0 | 0 |
| Rotating | 7 | 24 | 21 | 0 | 0 |
| Briefly hidden | 0 | 19 | 18 | 1 | 1 |
| Parallel copy | 0 | 19 | 2 | 38 | 38 |
| Longer gap | 0 | 20 | 20 | 1 | 1 |
| Genuine sidestep | 13 | 36 | 36 | 0 | 28 |

All incorrect matches here had warnings. Three rotating trials lost
a sharp fifth frame by selecting a softer one. These patterns helped
motivate the warnings. They cannot establish independent performance
on X-H1 photos. See also the [virtual AF-C timing test](xh1-startup-analysis.md#feedback-before-the-next-rescan).

### Mac window checks

At `ea6c49e` the 282 non-window tests passed, followed by the
opt-in native window test. Both 40-episode benchmarks with seed 42
and the 9,600 reacquisition rows excluding timing reproduced. On
Darwin 27.2.0 arm64 with Python 3.13.7, Aqua Tk 8.6.16, Pillow
13.0.0 and NumPy 2.5.5, run

```sh
XNE_TEST_TK=1 .venv/bin/python -m unittest tests.test_review -v
```

The invisible window test uses a generated sequence (seed 213000).
It exercises reverse drag, cancellation, a gap, exclusion, restoration,
zoom, a new subject mark and reset. The file chooser and Finder launch
were not automated. On a separate generated 6000 × 4000 JPEG burst
(seed 216000, eight frames, low light and wider search), two local
runs from ranking to display took 1.41 and 1.46 seconds. Both selected
frame eight like the command line, detected both returning frames and
matched the center source pixel in the zoomed view. All input checksums
were unchanged. This does not establish real-photo accuracy.

## Check picks before ranking

Use this option on a fresh burst to compare automatic methods against
your own judgment. Keep each burst from one capture session together.
Use separate sessions to try settings and to evaluate them. For
independent assessment, use a reviewer who has not seen the suggested
picks. The app cannot tell if someone previously viewed the same files.

1. Open the burst in [Burst Review](#visual-burst-review). Choose
   **Low light** if needed. Pick one identifiable detail and decide
   how sharp it must look at full size before viewing the remaining
   frames. Draw its box on frame one. Start with a visible subject.
2. Choose **Check picks before ranking…**. The first frame uses the
   supplied box. On later frames click the center of the same detail.
   The box keeps the same dimensions. Inspect **100% crop**, then
   choose **Sharp** or **Soft**. Choose **Absent** when the subject
   is out of view or hidden. Choose **Unsure** when identity or
   sharpness cannot be judged. Both are available after frame one.
3. Use **Back** and **Next** to review labels. Moving a box clears
   that grade. **Compare** becomes available after every frame has
   a grade. Close during scoring to cancel without seeing partial
   results. Results disable another check on that loaded burst.
4. **Save report…** optionally creates a new local JSON file. It
   never replaces a file. The report lists grades and results in
   frame order, one-based picks, the low-light setting and timings.
   It omits filenames, image data, coordinates and EXIF. Keep notes
   on capture settings, camera, lens, session and code revision
   separately. Keep the reports and photos private.

### Reading the comparison

Each method sees the first box and the same photos in the same order.
Fixed always scores that box. Track and Wider start independent trackers
with ordinary and expanded search respectively. The main window's
Wider search switch has no effect on this comparison. Enabling
**Match rotated details** adds **Turns** and **Wide turns**, using
the same two search radii with rotated templates. Later human
locations, exclusions and grades never guide the predictions.
A file identity, size or modification time change detected between
loading, labeling and scoring invalidates the check.

- A **sharp** winner must cover the intended detail and have a Sharp
  label. A **soft** winner covered the detail but failed the sharpness
  judgment. A winner on an Unsure frame stays **unknown**. All frames
  remain in the input and no runner-up is substituted.
- **On target** counts visible matches with at least 75% intersection
  over union with the human box. **Missed** means no box on a visible
  subject. **Off target** means insufficient overlap, which may
  reflect marking error, scale change or a different subject.
- **Absent hits** count selections of a region while the subject is
  absent. Fixed always scores these frames. The report calls these
  per-frame outcomes `false_match`. The supplied first frame can win,
  but does not count toward tracking totals. Unsure frames are also
  outside the localization counts.
- **Clean returns** counts a match on the first visible selected photo
  after an absence, with no boxes during the absence. Both Sharp and
  Soft count as visible. The denominator counts runs of Absent labels
  immediately preceded and followed by a visible subject. Unsure at
  either boundary, an unfinished absence or a known numbering break
  excludes that return. A dash means no eligible returns.

The list flags skipped numbers, repeats and changes of prefix between
adjacent numbered filenames. These checks cannot identify separate
bursts with continuous numbers or detect renumbered exports. Select
one burst and one copy per shot. Ranking still uses every selected
file. The optional report records `numbering_breaks` as one-based
positions after breaks, without the original file numbers. Each
method's `returns` lists the first absent position, first visible
position back, match result, false matches during cover and whether
the return was clean.

Report outcomes across bursts, including misses, unknowns and bursts
with no sharp frames. Comparison decodes each photo once and keeps
independent tracker histories. Each method's `ms_per_file` includes
the same load time plus its own processing, excluding UI waits.
Adding the three timings would count loading three times.
These labels are subjective.
They cannot establish optical calibration, AF lock, lens response,
or improvement over stock X-H1 autofocus.

### Generated label checks

The [comparison table](../evidence/burst-check.csv) uses the same
404 generated bursts as the recovery test. Locations and visibility
come from the generator. Visible blur radii at most 0.7 count as
sharp. There are no human judgments in this table. The tests use
the low-light score throughout.

| Sharp picks, each out of 40 | Fixed | Track | Wider |
|---|---:|---:|---:|
| Still | 40 | 40 | 40 |
| Moving | 4 | 40 | 40 |
| Clean return after a gap | 11 | 34 | 40 |
| Two copies at return | 10 | 31 | 40 |
| Only a replacement returns | 11 | 34 | 19 |
| Parallel copy during occlusion | 4 | 4 | 4 |

In the parallel case both trackers matched all 200 visible details
after frame one but also scored all 80 absent frames. The copy won
36 of 40 bursts. Counting only visible matches would conceal this
failure. Relabeling a return as a replacement changed its evaluation
without changing the selected frame.

Reproduce from the XNE directory on the same Mac used for window
checks. The two window tests require a desktop session.

```sh
.venv/bin/python -m tools.check_burst_labels > artifacts/burst-check.csv
cmp artifacts/burst-check.csv evidence/burst-check.csv
XNE_TEST_TK=1 .venv/bin/python -m unittest tests.test_review tests.test_burst_check
```

At `4680ffe`, 287 non-window tests and both window tests passed.
Both 40-episode seed 42 benchmarks reproduced. Two local comparisons
matched excluding timing. The 3,232 per-frame results for each tracker
and all their winners agreed with the earlier recovery test records.

### First visible frame after cover

The [return counts](../evidence/burst-returns.csv) use the same 404
bursts as the generated label checks. In the small gap scenes, Wider
made 39 clean returns out of 40. Track made none. In the parallel
copy scenes, both trackers matched all 40 first visible frames back
but made zero clean returns. Each had already followed the copy.
The replacement-only scenes end in absence and have no eligible
returns. A clean return measures localization, independent of whether
the subject is sharp.

At `af702b8` all 422 tests passed, including four Mac window tests
run separately. Both 40-episode benchmarks with seed 42 reproduced.
The original comparison CSV was byte-identical. Check both reports
from the repository root with Pillow and NumPy.

```sh
.venv/bin/python -m tools.check_burst_labels > artifacts/burst-check.csv
cmp artifacts/burst-check.csv evidence/burst-check.csv
.venv/bin/python -m tools.check_burst_labels --returns > artifacts/burst-returns.csv
cmp artifacts/burst-returns.csv evidence/burst-returns.csv
```

### Comparison speed on the Mac

Elapsed seconds for all three methods together, before and after
sharing the decoded image. Use low-light scoring, one warm-up pair
and the median of five timed pairs, alternating execution order.
Generated gap bursts use `tools.check_tracking.generate` with seed
264000. The two hash-checked public RAF previews use a 128 × 128 box
centered on (961, 775). The public images lack independent labels
and serve only as a decoding and timing check.

| Local input | Three reads (`2088319`) | One read (`490078e`) |
|---|---:|---:|
| Eight 640 × 480 JPEGs | 0.066 | 0.046 |
| Eight 6000 × 4000 RGB JPEGs | 3.218 | 1.334 |
| Two public X-H1 RAF previews | 0.072 | 0.029 |

All picks and per-frame outcomes agreed. Timings include loading
and scoring and exclude image generation, labeling and window updates.
Recorded on Darwin 27.2 arm64 with Python 3.13.7, Pillow 13.0.0 and
NumPy 2.5.5. Raw timings are local in `artifacts/burst-return`.
