# Focus stacking on the Mac

## Inspect a focus bracket

Use **Check focus bracket…** in [Burst Review](../XNE%20Burst%20Review.command)
to see which frames captured the most detail at two different depths.
For an existing stock X-H1 FOCUS BKT sequence, the
[X-H1 manual](https://fujifilm-dsc.com/en/manual/x-h1/menu_shooting/shooting_setting/index.html)
describes a sweep toward infinity. It can end early when the lens
reaches infinity. The [new features guide](https://fujifilm-dsc.com/en/manual/x-h1/x-h1_nfg_omw_en_s_f.pdf#page=10)
dates this feature to 1.10. A step setting has no calibrated distance
in XNE. The order of detail peaks can help check a known bracket,
but cannot establish how the camera was operated.

1. Open at least three consecutive files from one folder. Keep original
   numbering and a common prefix. Use only X-H1 RAFs or only JPEG/PNG
   exports, with matching framing, exposure and processing.
2. Before ranking, draw the blue box around a textured **near** detail.
   Select **Check focus bracket…** and click a **far** detail to place
   the same-size amber box. Keep both boxes separate. Choose a static
   scene where the details remain in their respective boxes.
3. Choose **Compare details**. Click the graph to inspect a frame.
   The peak buttons jump to the best measured frames for each region.
   Each curve is scaled to its own maximum. A high point on one curve
   does not mean that region is sharper than the other. Inspect any
   edge movement or change of subject before trusting the result.

Closing the window leaves the original selection and files alone.
After results appear, blind pick grading is disabled for this review.
For RAFs the scores use the embedded JPEG. Check the exported originals
before choosing a final stack. Only the separate stack command below
creates an output image.

The command-line equivalent takes two boxes in oriented image pixels,
each in left, top, right, bottom order. The example uses a 1920 × 1280
preview. File numbers in the report start at one for the first file.

```sh
.venv/bin/python -m xne.bracket bracket/*.RAF --near 240 540 400 700 --far 1320 540 1480 700
```

XNE measures the existing noise-corrected detail score in each fixed
box. It groups frames reaching 90% of the local peak into a band.
The report gives an order only if both bands are contiguous and do
not overlap. It withholds a peak for a score below 2, a drop from the
maximum of less than 20%, or a mean brightness range above 15% of
the brightest frame in that region. These are screening heuristics.
Movement, contrast changes at constant brightness and processing
changes can still mimic focus. There is no focus-lock measurement.

### Bracket tests

At e27829d, each of 24 texture pairs from two public X-H1 previews
supplied eight generated nine-frame sequences. The preview sources
report 1.01 and are **not real brackets**. In the forward test, separate
Gaussian blur minima fell at frames 3 and 7. The reverse test swapped
them. The scale test added up to 1.6% magnification change and small
translations. Tests added independent brightness noise with standard
deviation 3 and saved JPEGs at quality 93. Seeds 257000–257023 repeat
across conditions. These are paired development checks on two scenes.

| Generated sequence | Correct order | Unclear | Wrong order |
|---|---:|---:|---:|
| Near first | 20 | 4 | 0 |
| Far first | 20 | 4 | 0 |
| Near first with scale and shift | 20 | 4 | 0 |

All 60 reported pairs identified both programmed peak frames. All
120 controls returned unclear, including simultaneous peaks, a repeated
peak, static texture, shifts alone and changes in lighting alone.
Before the brightness check, lighting alone produced 20 false orders
in 24 trials. This result informed the check and is not independent
validation. No physical 2.15 lens response was measured.

Run with local copies of [public samples 2537 and 2538](../evidence/hardware.json)
named `2537.RAF` and `2538.RAF`. Two runs produced CSV SHA-256
`9841ba22e234c712d207f6dfb69cd30abfbe7e8df85b20a94fd42117920d2610`.

```sh
.venv/bin/python -m tools.check_xh1_bracket artifacts/xh1-samples
```

### Research check for X-H1 RAF metadata

Run this separate, optional check only on an existing, independently
identified focus bracket. The ordinary reviewer never reads RAFData.

```sh
.venv/bin/python -m tools.check_raf_bracket bracket/*.RAF --near 240 540 400 700 --far 1320 540 1480 700
```

The tool compares reported firmware, lens model and focal length.
It reads two candidate words at offsets 0x2550 and 0x20e4 inside
[RAFData](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm#L1447-L1513).
These come from an [X-T2 hypothesis](https://github.com/exiftool/exiftool/discussions/504).
The output gives the optical order and counts of increases, decreases
and ties across consecutive files. A value below 256 at 0x2550 falls
outside that proposed distance encoding. The JSON omits filenames,
identifiers, pixels, raw field values and lens names. Errors can include
local paths. Nothing is sent anywhere.

A monotonic counter could mimic a lens reading. Check independently
labeled target distances across separate sessions and stationary controls
before interpreting any field. Neither the [public samples](burst.md#recorded-focus-point)
nor generated metadata establish an X-H1 mapping. These values never
drive the emulator or the camera.

## Combine exported images

`python -m xne.stack --align frame1.JPG frame2.JPG frame3.JPG -o merged.png`
combines an existing focus bracket. Use a static subject and consistent
exposure. Inspect the result at 100% before relying on it. The first
frame sets the reference, so put the frame you prefer for moving detail
first. The program refuses to overwrite an existing file.

The tool measures local fine detail in luminance. Each new image can
replace regions of the current composite where it has higher contrast.
The transition mask is softened to reduce seams. Broad changes in
brightness relative to frame one suppress replacements in that region.
This can preserve blur where exposure changes. Small or similarly
colored moving objects can still appear twice.

With `--align`, the tool estimates translation and uniform scale on
blurred thumbnails. It uses the common overlap with a safety margin.
It does not correct rotation, parallax or perspective. Fine repeating
patterns can mislead the alignment. The algorithm holds a running
composite and score map, so memory does not grow with the total number
of full-resolution frames.

## Synthetic evaluation

Tested on an M2 Mac with Python 3.13.7 and Pillow 13.0.0. Each of eight
seeds (200–207) generated a 600 × 400 reference of colored circles and
three JPEGs at quality 94 with no chroma subsampling. Each JPEG kept one
vertical third sharp and blurred the rest with a Gaussian radius of 3.
For each case the score is median mean absolute RGB error against the
known sharp reference, in 8-bit levels, excluding 42 border pixels.
Lower is better. The single-frame score uses the lowest-error input.

| Scene | Best input | Stack without alignment | Stack with alignment |
| --- | ---: | ---: | ---: |
| Stationary | 19.71 | 3.53 | — |
| Shifts of (2, −1) and (6, −2) pixels | 21.83 | 26.21 | 3.53 |
| Scale changes of 0.6% and 1.2% | 21.83 | 14.45 | 5.62 |

The unaligned shifted stack performed worse than a single source.
In a separate motion test a bright yellow rectangle moved through three
positions. An initial version retained all three positions on development
seeds 100–105. With the brightness check, only one position had more
than 30 yellow pixels on each of seeds 200–207. This narrow test does
not establish general motion handling.

A single 6000 × 4000 trial (seed 201, stationary, three JPEGs,
`--align`) took 2.98 seconds including PNG output. Peak process memory
was about 509 MB. Full-frame error was 3.40 versus 21.11 for the best
input. These are host measurements with generated scenes. Quality on
actual X-H1 brackets and performance on the camera remain unmeasured.

Run `python -m unittest tests.test_stack -v` with Pillow installed for
the small deterministic regression tests covering detail, shift,
magnification, motion, orientation, privacy and file handling.

## Burst denoising

Use `--denoise` for an existing burst with the focus, exposure and white
balance held constant. Choose a sharp first frame. To specify its position
explicitly, list each file once in the desired order.

```sh
.venv/bin/python -m xne.stack --denoise DSCF0103.JPG DSCF0101.JPG DSCF0102.JPG DSCF0104.JPG -o cleaner.png
```

The Mac needs Pillow and NumPy. Use matching JPEG or opaque 8-bit RGB PNG
exports. For RAFs, use the separate [16-bit workflow](#denoise-a-raw-burst-in-16-bit-color).
As with focus stacking,
the program applies orientation, checks dimensions and color profiles,
keeps a shared RGB ICC profile and omits EXIF from the new PNG. It refuses
to overwrite files. Add `--align` for small shifts and magnification changes.
The alignment limitations above apply. Inspect for double edges and
missing detail before deciding whether to use the result.

Each later frame contributes only where it resembles frame one. XNE
averages absolute RGB differences over 3 × 3 blocks, takes the largest
channel and smooths over neighboring blocks. A threshold based on the
quietest tenth of the scene excludes changes and their immediate
neighbors. The mean of accepted pixels is rounded once in exported RGB
space. Frame one always contributes. Movement can leave an area as
noisy as the original. Faint changes can pass the check, especially if
most of the scene moves. Noise that repeats across frames can survive.

### Synthetic denoising results

At `462c397`, compare the first JPEG, a simple average and the masked
average against the clean scene at frame one. Each of 16 seeds
(191000–191015) generated six 640 × 480 JPEGs at quality 92, with fresh
Gaussian brightness and color noise (standard deviations 10 and 4).
Repeat each seed with a fixed random offset per column (standard
deviation 8). Two patches with brightness differences of 64 and 12
moved after frame one. Measure both old and new locations. No alignment
was needed. The table gives median RGB root mean square error in
8-bit levels. Lower is better.

| Column offsets | Method | Still scene | Fine stripes | Strong motion | Faint motion |
|---|---|---:|---:|---:|---:|
| None | First | 10.82 | 10.89 | 10.87 | 10.90 |
| None | Simple mean | 4.42 | 4.44 | 53.53 | 10.96 |
| None | Denoise | 4.47 | 4.50 | 10.87 | 10.86 |
| Fixed | First | 13.40 | 13.52 | 13.48 | 13.59 |
| Fixed | Simple mean | 9.09 | 9.20 | 54.26 | 13.15 |
| Fixed | Denoise | 9.11 | 9.23 | 13.48 | 13.54 |

The simple mean had the lowest stationary error. The motion mask kept
strong-motion error at the first frame's level in all 32 trials. With
fixed offsets, faint-motion error exceeded the simple mean in 10 of 16
trials. These synthetic scenes do not establish quality on X-H1 files.

One separate stationary six-JPEG test at 6000 × 4000 (seed 190000,
brightness noise standard deviation 12) reduced full-frame error from
12.37 to 5.10. On the M2 with Darwin 27.2.0 arm64, Python 3.13.7,
Pillow 13.0.0 and NumPy 2.5.5 the command took 3.25 seconds including
startup, decoding and PNG output. Peak resident memory was 1.11 GiB.
Two PNG runs agreed byte for byte.

Reproduce the [32 burst measurements](../evidence/burst-denoise.csv)
from the project root. Both runs matched locally. All 246 tests passed
and both seed 42 benchmarks (40 episodes, with and without FocusNet)
matched prior outputs.

```sh
.venv/bin/python -m tools.check_denoise > artifacts/denoise.csv
cmp artifacts/denoise.csv evidence/burst-denoise.csv
```

### Handheld denoising

Use a sharp reference first and keep one shot per exposure. This Mac
option takes JPEG or opaque 8-bit PNG files. Keep the same focus, exposure
and white balance. Use it only for a mostly static scene.

```sh
.venv/bin/python -m xne.stack --denoise --handheld path/to/burst/*.JPG -o handheld.png
```

XNE estimates translation, rotation and uniform scale on a 7 × 7 grid,
then refines the fit at higher resolution. At least six matches must
agree across the frame. A separate grid checks alignment between these
positions. At least 80% of its usable matches must land within 1.5
original pixels. A full-resolution center patch must also match within
1.5 pixels. This checks the image center even when the recorded focus
point lies elsewhere. The result uses the common interior of all frames.

If any frame fails, the command reports its position and writes no
image. A plain wall, repeating patterns or movement can defeat the
checks. The motion mask can still miss faint changes or preserve noise.
Inspect off-center subjects and fine edges for smearing or doubling.
Keep the originals. To undo the operation, discard the new PNG.

#### X-H1 capture check

Six private bursts contained 22 JPEG and RAF pairs from an X-H1 reporting
2.15 with the XF90mmF2 R LM WR. The [Fujifilm tag definitions](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm)
indicated continuous low drive and AF-S. Sequence numbers restarted at
one for each group. This records a setting and file order. No AF-C
response or frame rate was measured.

Use the JPEGs only. Start tracking at the recorded point with a 400-pixel
box. Select the top low-light detail score among matches, or the first
frame if the tracker cannot start. Test every other frame against this
reference. Five complete bursts failed alignment. In one, two frames
passed the distributed check despite local shifts exceeding ten pixels
near the subject. This motivated the center check. These files informed
development and are unsuitable for independent validation.

One four-shot ISO 6400 burst passed. The second shot anchored a
5892 × 3956 PNG. The motion mask used multiple samples at 85.6% of
output pixels, including all four samples at 63.3%. The M2 took
5.74 seconds including PNG encoding, with peak process memory of
1,323 MiB. The output had no EXIF and matched the source ICC profile
field. The inputs retained their sizes and modification times.

Compare the reference and result over their common crop. In 100 × 100
tiles, measure the standard deviation of luminance minus a radius-1.2
Gaussian blur. Group tiles by reference luminance variation after a
radius-4 blur. The median residual fell from 3.83 to 1.75 in the
quietest quarter and from 4.71 to 4.03 in the most textured quarter.
This includes detail as well as noise. There is no clean reference
for this scene or independent sharpness grade.

#### Known-motion controls

At `6f510bb` the [generated trials](../evidence/handheld-denoise.csv)
used 16 five-frame bursts, seeds 418000–418015, 640 × 480 JPEGs,
shifts up to 14 pixels per axis and rotations up to one degree. The
median worst corner error per burst fell from 8.13 pixels with the
original alignment to 0.19. The largest new error was 0.57. Median
luminance RMS error against the clean first scene fell from 9.31
to 4.64 on texture, 9.32 to 4.01 on stripes and 9.33 to 6.91 in a
region containing both positions of a moving patch.

```sh
.venv/bin/python -m tools.check_handheld > artifacts/handheld.csv
cmp artifacts/handheld.csv evidence/handheld-denoise.csv
.venv/bin/python -m unittest tests.test_stack -v
```

### Denoise a RAW burst in 16-bit color

On the Mac, choose two to eight X-H1 RAFs of a mostly stationary scene
at the same focus, white balance and exposure. Put the sharpest frame
first. Use the project environment with NumPy and Pillow, Swift and the
macOS X-H1 RAW decoder. Choose a new filename on the Mac's internal
drive and leave at least 500 MB free for the images.

In [Burst Review](../XNE%20Burst%20Review.command), open the RAFs and
click the frame to keep for moving detail. You can select any row before
drawing a box or after ranking. To track the subject, select frame one
and draw the box. After ranking, explicitly exclude unwanted frames,
including any missed by the tracker. Choose **Denoise**. Check the count
and reference number on the button before saving. The export uses the
full image regardless of the selected box. Keep the drive connected
until the completion message appears.

**Export frame** develops only the selected RAF, even if excluded from
the burst. **Exposure (EV)** and **Compress highlights** affect both
buttons. They leave the preview and ranking unchanged. Each RAF gets
the same settings before alignment, motion detection and averaging.
Compressing highlights can change local contrast and which areas merge.

To use the same processor in Terminal, list the reference first.

```sh
.venv/bin/python -m xne.raw_burst shot2.RAF shot1.RAF shot3.RAF shot4.RAF -o cleaner.tif
```

Add `--ev -0.5` to lower exposure by half a stop in every development.
Add `--highlights` for [highlight compression](../README.md#develop-an-x-h1-raf-into-a-16-bit-tiff-on-your-mac).
XNE checks shutter speed, aperture, ISO and focal length from the
embedded previews. It cannot verify matching focus or white balance.
The [native developer](../tools/develop.swift) renders each RAW separately.
XNE reads only the uncompressed, contiguous 16-bit TIFF layout tested
here. Other OS versions may produce a different layout and stop the merge.

Handheld alignment and motion detection use the upper eight bits of
each rendered channel. XNE resamples and averages the full 16-bit
values in floating point after decoding the
[Display P3 transfer curve](https://www.w3.org/TR/css-color-4/#predefined-display-p3).
These are rendered colors, so clipped detail is already lost. The
result preserves the full dimensions and profile of the first TIFF.
Pixels outside reliable overlap or with no accepted match retain the
first frame's exact values. This can leave noisier borders. Inspect
fine textures and moving edges at full size. Reject the result if
subjects look doubled or softened. The originals stay untouched.

The output folder must support hard links so the finished file can
appear without replacing an existing photo. Temporary images are
removed after a normal return or error. An abrupt interruption can
leave a temporary directory beside the destination.

#### RAW burst checks

On an M2 Mac, four existing X-H1 2.15 captures at ISO 6400, 1/1000 s,
f/2 and 90 mm used frame two as reference. Multiple frames contributed
to 94.5% of the full 6000 × 4000 result. All 1,322,319 remaining pixels
matched the reference exactly. The three channels used 63,935, 64,035
and 55,633 distinct values. The file retained the Display P3 profile
and omitted EXIF. The development run took 18.0 s with a peak Python
resident size of 1,539 MiB, excluding child processes.

Divide the reference into 2,400 blocks of 100 × 100 pixels. Rank by the
standard deviation of 10 × 10 cell means within each block. Measure
fine variation as the standard deviation of each interior pixel minus
the average of its four direct neighbors. Use rendered RGB weighted
0.299, 0.587 and 0.114 and divided by 257. In the smoothest quarter,
median fine variation fell from 2.46 to 1.09. In the most structured
quarter it fell from 3.08 to 2.08. Without a clean reference these
measurements cannot separate noise reduction from lost detail.

Run `.venv/bin/python -m unittest tests.test_raw_burst -v` for generated
controls, including seed 618 with known translation and movement.
The controls check sub-byte precision, borders, color motion and
errors against clean detail. The private photos stay local.

#### Checking for shifts on identical input

The Mac reviewer's two export paths were checked using public X-H1
samples 2537 and 2538, each paired with an exact copy. With −0.5 EV and
highlight compression, subpixel alignment moved already matching detail.
Sampling every fourth pixel along each axis gave 99th percentile absolute
channel differences of 239 and 197 in 16-bit codes versus a single export.
The matcher now skips peak interpolation at a perfect correlation.
All 6000 × 4000 pixels matched the corresponding single export in each
test. The three alignment transforms from the private 2.15 burst and the
[16 generated motion results](../evidence/handheld-denoise.csv) were unchanged.

These copies test alignment and rendering only. They cannot demonstrate a
noise benefit. The [native RAW test](../tests/test_develop.py) repeats the
comparison at zero EV with highlight compression. Use the
[public sample setup](../README.md#develop-an-x-h1-raf-into-a-16-bit-tiff-on-your-mac).
