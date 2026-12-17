# Focus stacking on the Mac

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
exports. Convert RAFs with identical settings first. As with focus stacking,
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
