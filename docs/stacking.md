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
