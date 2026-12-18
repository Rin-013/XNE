# XNE — X-H1 Neural Engine

> [!WARNING]
> **Fujifilm may refuse repairs on cameras running custom software.** Installing unofficial camera software can void your warranty, permanently damage the camera, erase images or prevent future firmware updates.
>
> Fujifilm’s [U.S. notice of December 14, 2026](https://www.fujifilm-x.com/en-us/news/important-notice-regarding-software-modification-tools/) warns that even cameras within the warranty period may be refused warranty service. [Fujifilm Japan](https://www.fujifilm-x.com/ja-jp/news/important-notice-regarding-software-modification-tools/) also warns of possible repair refusal. Check the terms for your region. Do not count on paid repair or recovery.
>
> **Keep XNE offline. Do not install or flash it on a camera.**

Open research into hardware-aware ML, predictive autofocus and computational photography on Fujifilm X-series cameras, starting with X-H1 / X-Processor Pro. GPL-3.0; unaffiliated with Fujifilm.

**Host-only research prototype. No firmware image, device control, or measured real-camera gains.**

Start with [AGENTS.md](AGENTS.md), [swarm investigation](docs/swarm.md), [safety](SAFETY.md), [roadmap](ROADMAP.md), [architecture](docs/architecture.md) and [hardware evidence](evidence/hardware.json).

Python 3.10+, from repo root:
```sh
python -m unittest discover -s tests -v
python -m xne.benchmark --seed 42 --episodes 40
python -m xne.budget --mmacs 1 --fps 30 --throughput 100
```
Optional ML experiment (install appropriate PyTorch for your platform):
```sh
python -m pip install -r requirements-ml.txt
python -m xne.train --epochs 12 --output artifacts/focusnet.pt
python -m xne.benchmark --model artifacts/focusnet.pt --episodes 40
```
Synthetic simulation is not a reproduction of stock AF. Compare neural methods with classical predictors and validate with camera traces before hardware integration.

To compare sustained tracking and lens reversals without camera hardware
or PyTorch, run `python -m xne.stress --paired`. The
[held-out comparison](docs/focus-comparison.md#learning-the-motion-center)
compares off-center tracking accuracy and lens hunting after a stop.

## Offline focus tools

### Review a burst on your Mac

Double-click [XNE Burst Review.command](XNE%20Burst%20Review.command)
in this checkout. Choose **Open burst** and select numbered X-H1 RAF
files or JPEG/PNG exports from one folder. For RAF files, XNE reads
the [embedded JPEG previews](docs/burst.md#x-h1-raf-previews).
Even at **100% crop** you see preview pixels. Use full-size exports
for fine focus decisions. Check the filename order, drag a box around a
distinctive detail in the first frame and choose **Rank burst**.

If the detail tilts as it moves, enable
[**Match rotated details**](docs/burst.md#matching-a-turning-detail)
before ranking. This can also follow a turning look-alike. Leave it
off for crowded scenes and check the suggested crop.

For X-H1 files, try [**Start at JPEG point** or **Start at RAF point**](docs/burst.md#recorded-focus-point)
to center the first box. Check the blue box before ranking.
The **Show** checkbox marks each file’s recorded location in amber.
The marker cannot tell you whether the subject was sharp.

Choose **Suggested pick** to see the highest-scoring match. Compare it
with the original crop, especially after a gap. **100% crop** shows
fine detail. If the tracker switched subjects, select the frame, choose
**Mark subject here** and click the correct subject's center.

For an action shot, select the moment you care about after ranking.
The button below the list shows the best detail in that frame and
the previous three files. Click it to jump back to the pick.
**Check ID** means the tracker saw a gap or a brief change of path.
Compare both crops before choosing a photo.

To compare automatic picks, open one burst at a time. Check the list
for numbering gaps. Choose either JPEGs or RAFs from a RAW+JPEG burst.
Draw the first box and choose **Check picks before ranking…**. Mark
the subject and label each frame before seeing any scores. **Compare**
runs a fixed crop, ordinary tracking and wider search. **Clean returns**
shows how often a method ignored a hidden subject's replacement and
found the subject on the first visible photo back. See the
[comparison guide](docs/burst.md#check-picks-before-ranking).

The [reviewer](docs/burst.md#visual-burst-review) runs locally in the
project venv with Tk, Pillow and NumPy. It leaves originals untouched.
No camera connection is needed.

### Develop an X-H1 RAF into a 16-bit TIFF on your Mac

Keep the RAF as your original. For a full-resolution, wide-gamut
editing copy, use macOS with Swift and the system X-H1 RAW decoder.
Choose a new filename on the Mac with about 200 MB free.

1. Double-click [XNE Burst Review.command](XNE%20Burst%20Review.command).
   Choose **Open burst** and open one X-H1 RAF or several from one folder.
2. Click the frame you want. You can browse before drawing a tracking
   box or after ranking. To release a box, use **New selection**.
3. Click **Preview** to develop the selected frame on your Mac. Turn on
   **Mark clipping in pink** to find areas where a color channel reaches
   the TIFF limit. Try **Compress highlights** or lower **Exposure (EV)**
   half a stop and compare the result.
4. Choose **Use settings** to carry the adjustments back to Burst Review
   or **Cancel** to discard them. The main view still shows the camera
   JPEG. The [RAW preview](docs/burst.md#checking-tiff-exposure) shows
   one frame, even when you plan to denoise a burst.
5. Choose **Export frame** and save to a new file. Open the TIFF in a
   color-managed editor to see the result. Opening a new set of photos
   resets exposure to zero and turns highlight compression off.

To develop one RAF from Terminal instead, run

```sh
swift tools/develop.swift source.RAF edit.tif
```

An optional number after the output adjusts exposure in stops, for example
`-0.5`. The [native developer](tools/develop.swift) renders from RAW
with Apple's default processing, using a floating-point working format.
The result is a 16-bit-per-channel Display P3 TIFF without the camera
EXIF. It may look different from Fujifilm's film simulation. Use a
color-managed editor. For handheld RAFs of the same scene, try the
[16-bit burst denoiser](docs/stacking.md#denoise-a-raw-burst-in-16-bit-color).
These tools do not change sensor precision.

If bright clouds or reflections turn white in the default export, try
another copy with `--highlights` at the end. Omit the flag to return to
the standard look.

```sh
swift -O tools/develop.swift source.RAF soft.tif --highlights
```

This asks Apple’s RAW decoder for extended range from the same shot.
Above a peak of 0.65 in linear Display P3, XNE scales all three channels
together to fit bright tones into the TIFF. Highlights may look softer
and the decoder can also shift some darker pixels. The option needs
roughly 2.5 GB of memory on the tested Mac. It uses one exposure and
cannot reconstruct detail lost at capture.

The [X-H1 specifications](https://www.fujifilm-x.com/en-us/products/cameras/x-h1/)
list 14-bit RAW. The 52 private RAFs checked reported 14 bits per
sensor sample. The paired JPEGs used 8 bits per channel. A 16-bit
output preserves more room for processing. To check both export modes
on the hash-verified public files
listed in [hardware evidence](evidence/hardware.json), run

```sh
XNE_PUBLIC_RAF=artifacts/xh1-samples .venv/bin/python -m unittest tests.test_develop -v
```

### Reduce noise in a burst on your Mac

For two to eight **X-H1 RAFs**, open them in [Burst Review](XNE%20Burst%20Review.command).
Select a sharp reference before drawing a box or after ranking.
After ranking, use **Exclude** for shots you want to leave out.
Choose **Denoise** and save to a new TIFF on your Mac. See the
[RAW workflow](docs/stacking.md#denoise-a-raw-burst-in-16-bit-color)
for requirements and limitations.

Put four to eight existing JPEGs of a mostly still scene in a folder.
Use the same focus, exposure and framing throughout. The first frame
anchors moving detail, so put your preferred shot first. With Pillow
and NumPy in the project venv, run

```sh
.venv/bin/python -m xne.stack --denoise path/to/burst/*.JPG -o cleaner.png
```

Use a new output filename. For small shifts, add `--align`. For handheld
shots with slight camera roll, use [`--handheld`](docs/stacking.md#handheld-denoising)
in place of `--align`. It checks alignment across the frame and at the
center before writing a cropped result. Check edges and faint motion at
100% for double images. See [burst denoising](docs/stacking.md#burst-denoising)
for measurements and limits. Everything runs locally on exported photos.

### Combine an X-H1 focus bracket on your Mac

To check an existing sequence before stacking, open it in
[Burst Review](XNE%20Burst%20Review.command). Draw a box on a near
detail, choose **Check focus bracket…**, then click a farther detail.
**Compare details** plots the two [detail curves](docs/stacking.md#inspect-a-focus-bracket).
Click the graph to inspect any frame or jump to a peak. This works
with X-H1 RAF previews or matching JPEG/PNG exports.

The X-H1 has a [FOCUS BKT mode](https://app.fujifilm-dsc.com/en/manual/x-h1/menu_shooting/shooting_setting/index.html).
For an existing bracket of a still subject, put just that sequence of
full-size JPEGs in one folder. From the XNE directory, run

```sh
.venv/bin/python -m xne.stack --align path/to/bracket/*.JPG -o stacked.png
```

This needs Pillow. It combines the sharpest regions into a new PNG
without changing the originals. No camera connection or firmware is
needed. Use matching exposure, color profile and dimensions. For RAF,
first export matching 8-bit RGB JPEGs or PNGs. The first image anchors
the framing. `--align` corrects small shifts and changes in magnification
and crops to the overlap. Omit it for prealigned images.

Inspect fine edges and moving objects for halos or ghosting. The output
keeps a shared RGB ICC profile and drops EXIF. See the
[synthetic tests and limitations](docs/stacking.md).

### Emulator research

Read the [firmware terms and deployment review](docs/public-hardware-research.md#x-h1-215-deployment-review)
before considering firmware work.

To run the [firmware-driven scan](docs/xh1-startup-analysis.md#scan-duration-and-sustained-af-s)
on the configured Mac, use the local long-scan fixture and private
X-H1 2.15 update. The command prints the guest position history,
requested focus result, green frame count and image contrast.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --scan-limit --travel near --scan-factor 2
```

Change `near` to `far` for the other starting position. Append
`--scene flat` for the low-detail control. With factor 2, all 17 green
frames matched the ideal rendered grating at each of three distances.
The default factor 1 takes less virtual time but missed one distance.
The two limits and the lens response are simulator assumptions.

Run the earlier timing-only X-H1 2.15 autofocus test from the
repository root. Each replay takes about three minutes and prints
the log and final PNG paths. The second run omits the virtual half-press.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late --no-press
```

Both runs require the private update and the separate native FujiMod
[scanout fixture](docs/xh1-startup-analysis.md#autofocus-replay).
The firmware issued five focus commands after the half-press and
displayed `!AF`. The control issued only the shared startup command.
The lens simulates drive timing. Optical focus and real-camera gains
remain unverified. Running without flags retains the original baseline.

### Pick a frame from a burst

To pick a sharp frame from a stationary burst, use equal-size JPEG or PNG
files with matching framing and exposure. This works without FujiMod.

```sh
.venv/bin/python -m pip install Pillow
.venv/bin/python -m xne.sharpness path/to/burst/*.JPG --preview best-edges.png
```

Highest fine-detail contrast appears first. The optional new PNG marks
strong edges in green on the winner. The default region covers the middle
half of each dimension. Use `--box LEFT TOP RIGHT BOTTOM` in oriented pixels
to isolate your subject and exclude overlays. Noise, textures, changes in
lighting and subject motion can affect the ranking. Originals stay untouched.

For a noisy burst, add `--low-light`. This reduces the effect of pixel
noise on the ranking and preview. It needs no reference photos.

```sh
.venv/bin/python -m xne.sharpness path/to/burst/*.JPG --low-light --preview best-dim.png
```

Check the first few files at full size. Green indicates local contrast.
Faint or very fine detail can be missed. See the [low-light checks](docs/burst.md#low-light-frame-selection)
for measured limits. Scores from the two modes use different scales.

### Follow a moving subject in a burst

Use `--track` with Pillow and NumPy. Supply the files in shooting order.
Replace the example coordinates with a tight box around distinctive
detail in the first oriented image, in pixels from the top left.

```sh
.venv/bin/python -m xne.sharpness path/to/burst/*.JPG --low-light \
  --track --box 2040 1440 2760 2160 --preview best-moving.png
```

Each ranked filename includes the box used to score that frame. The
preview outlines the winning box in cyan and marks edges in green.
Uncertain matches are listed separately and skipped. Check that the
box stayed on your subject. Similar subjects, rotation, sudden reversals
and changes in scale can fool the tracker. See the
[moving burst checks](docs/burst.md#following-a-moving-detail).

For a subject moving smoothly across an evenly spaced burst, add
`--steady` to `--track`. It uses earlier and later frames to skip brief
detours that may indicate a switch to another subject. It needs two
matched frames on each side. Leave it off for erratic motion. It can
drop a genuine sidestep and miss a copy on the same path. See the
[subject switch tests](docs/burst.md#checking-a-steady-path).

If your subject disappeared for several frames and came back farther
away, try `--track --reacquire` with the same first-frame box. After
two misses the picker searches farther from the last match. Check the
winning box against your subject before discarding any frames. A lone
look-alike can win after a gap. See the [recovery tests](docs/burst.md#reacquiring-a-detail-after-a-gap).

### Check how long a burst stays sharp

Use a numbered sequence and separate sharp and soft references of the
same fixed scene. The [burst guide](docs/burst.md) explains file layout,
the three-frame check and its limits.

```sh
.venv/bin/python -m xne.burst burst/*.JPG --sharp sharp/*.JPG --soft soft/*.JPG
```

See the [synthetic tracking comparison](docs/focus-comparison.md) for
FocusNet and the classical predictors.

## First camera session

Follow [docs/first-session.md](docs/first-session.md) for macOS or Windows
inventory after separate owner approval. Hardware measurements remain unverified.

## Embedded inference and emulator research

See [fixed-point runtime](docs/embedded-runtime.md) and [offline emulator port work package](docs/emulator-port.md). The C runtime runs host-side only; no camera firmware integration. On Windows run `./tools/desktop_check.ps1` to inventory local prerequisites without installing software.

## Synthetic stress evaluation

Run `python -m xne.stress --episodes 40` (optionally `--model artifacts/focusnet.pt`). See [evaluation contract](docs/evaluation.md). Results are not X-H1 measurements.
