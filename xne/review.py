"""Review a local burst, compare matches and correct subject switches on the Mac."""
from dataclasses import dataclass
from pathlib import Path
import re

from PIL import Image

from .burst_check import numbering_breaks, snapshot
from .photos import check_sources, is_raf, read_frame, review_frame
from .sharpness import track_frames


@dataclass(frozen=True)
class Match:
    score: float | None
    box: tuple | None
    after_gap: bool
    anchor: bool


def follow(paths, box, *, low_light=False, reacquire=False, rotate=False):
    """A gap makes every following match suspect until a person marks the subject."""
    gap = False
    for i, (score, _, region) in enumerate(track_frames(paths, box, low_light=low_light,
                                                        reacquire=reacquire, rotate=rotate)):
        gap |= region is None
        yield Match(score, region, gap, i == 0)


def suggested(matches, excluded, *, ending_at=None):
    """For a chosen moment, prefer the nearest tied match in its last four files."""
    if ending_at is None:
        indices = range(len(matches))
    else:
        if not 0 <= ending_at < len(matches):
            raise ValueError("Select a frame within the burst.")
        indices = range(ending_at, max(-1, ending_at-4), -1)
    eligible = (i for i in indices if matches[i].score is not None and i not in excluded)
    return max(eligible, key=lambda i: matches[i].score, default=None)


def detours(matches):
    """Flag brief path changes for inspection, stopping at each manual mark."""
    from .tracking import excursions

    flags = set()
    starts = [i for i, match in enumerate(matches) if match.anchor]
    for start, end in zip(starts, starts[1:] + [len(matches)]):
        flags.update(start+i for i in excursions([m.box for m in matches[start:end]]))
    return flags


def ordered(paths):
    """Sort numbered images within a single folder. Never infer capture times."""
    if len(paths) < 2 or len(set(paths)) != len(paths) or len({p.parent for p in paths}) != 1:
        raise ValueError("Select at least two distinct images from the same folder.")
    check_sources(paths)
    def key(path):
        return [int(s) if i % 2 else s.casefold()
                for i, s in enumerate(re.split(r"([0-9]+)", path.name))]
    return sorted(paths, key=key)


def oriented(path):
    image = read_frame(path, formats=("JPEG", "PNG"))
    return image if image.mode == "RGB" else image.convert("RGB")


def image_point(point, display, size):
    """Map a canvas point to oriented pixels using the actual letterboxed image."""
    left, top, w, h = display
    return tuple(round(limit*min(1, max(0, (v-origin)/span)))
                 for v, origin, span, limit in zip(point, (left, top), (w, h), size))


def selection(start, end):
    x, r = sorted((start[0], end[0]))
    y, b = sorted((start[1], end[1]))
    if x == r or y == b:
        raise ValueError("Drag a rectangle around a distinctive detail.")
    return x, y, r, b


def recenter(box, point, size):
    """Retain the scoring area when marking the same subject after a switch."""
    w, h = box[2]-box[0], box[3]-box[1]
    x = min(size[0]-w, max(0, point[0]-w//2))
    y = min(size[1]-h, max(0, point[1]-h//2))
    return x, y, x+w, y+h


def draw_photo(canvas, image, box, zoom):
    from PIL import ImageTk
    canvas.delete("all")
    width, height = canvas.winfo_width(), canvas.winfo_height()
    if image is None:
        canvas.create_text(width//2, height//2, fill="#c9d4dc", font=("Helvetica", 18),
                           text="Open a burst to select your subject")
        return
    if zoom and box:
        # Crop before transferring to Tk so only visible pixels are copied.
        w, h = min(width, image.width), min(height, image.height)
        x, y, r, b = box
        region = recenter((0, 0, w, h), ((x+r)//2, (y+b)//2), image.size)
        preview = image.crop(region)
    else:
        ratio = min(width/image.width, height/image.height)
        w, h = max(1, round(image.width*ratio)), max(1, round(image.height*ratio))
        preview = image.resize((w, h), Image.Resampling.BILINEAR)
    left, top = (width-w)//2, (height-h)//2
    canvas.photo = ImageTk.PhotoImage(preview)
    canvas.create_image(left, top, image=canvas.photo, anchor="nw")
    if box and not zoom:
        x, y, r, b = box
        canvas.create_rectangle(left+x*w/image.width, top+y*h/image.height,
                                left+r*w/image.width, top+b*h/image.height,
                                outline="#17d4ff", width=2, tags="box")
    return left, top, w, h


class Review:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        root.title("XNE  •  Burst Review")
        root.geometry("1120x720")
        root.minsize(920, 620)
        self.paths = []
        self.breaks = {}
        self.revealed = False
        self.image = self.point = self.box = self.drag = self.job = None
        self.show_point = tk.BooleanVar()
        self.matches, self.excluded = [], set()
        self.index = 0
        self.fixing = self.zoom = False
        self.low, self.wide = tk.BooleanVar(), tk.BooleanVar()
        self.rotate = tk.BooleanVar()

        main = ttk.Frame(root, padding=14)
        main.pack(expand=True, fill="both")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        bar = ttk.Frame(main)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        self.choose = ttk.Button(bar, text="Open burst…", command=self.open)
        self.new = ttk.Button(bar, text="New selection", command=self.reset)
        self.dark = ttk.Checkbutton(bar, text="Low light", variable=self.low)
        self.search = ttk.Checkbutton(bar, text="Wider search", variable=self.wide)
        self.run = ttk.Button(bar, text="Rank burst", command=self.rank)
        for widget in (self.choose, self.new, self.dark, self.search, self.run):
            widget.pack(side="left", padx=(0, 12))
        self.best = ttk.Button(bar, text="Suggested pick", command=self.pick)
        self.best.pack(side="right")
        self.detail = ttk.Button(bar, text="100% crop", command=self.zoom_mode)
        self.detail.pack(side="right", padx=6)
        self.view = tk.Canvas(main, bg="#14191e", highlightthickness=0, width=400, height=300)
        self.view.grid(row=1, column=0, sticky="nsew")
        self.view.bind("<Configure>", lambda event: self.draw())
        self.view.bind("<ButtonPress-1>", self.press)
        self.view.bind("<B1-Motion>", self.outline)
        self.view.bind("<ButtonRelease-1>", self.release)

        side = ttk.Frame(main)
        side.grid(row=1, column=1, sticky="ns", padx=(14, 0))
        side.rowconfigure(3, weight=1)
        side.columnconfigure((0, 1), weight=1)
        self.crops = []
        for col, title in enumerate(("Original detail", "Current match")):
            ttk.Label(side, text=title).grid(row=0, column=col, pady=(0, 6))
            crop = tk.Canvas(side, width=154, height=132, bg="#14191e", highlightthickness=0)
            crop.grid(row=1, column=col, padx=3)
            self.crops.append(crop)
        self.caption = ttk.Label(side, text="Shooting order", width=34)
        self.caption.grid(row=2, column=0, columnspan=2, sticky="w", pady=(14, 6))
        self.list = ttk.Treeview(side, columns=("frame", "detail", "check"),
                                 show="headings", selectmode="browse", height=6)
        for name, title, width in (("frame", "File", 149), ("detail", "Detail", 63),
                                    ("check", "Status", 91)):
            self.list.column(name, width=width, stretch=False)
            self.list.heading(name, text=title)
        self.list.grid(row=3, column=0, columnspan=2, sticky="nsew")
        scroll = ttk.Scrollbar(side, orient="vertical", command=self.list.yview)
        scroll.grid(row=3, column=2, sticky="ns")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.bind("<<TreeviewSelect>>", self.select)
        self.exclude = ttk.Button(side, text="Exclude", command=self.toggle)
        self.fix = ttk.Button(side, text="Mark subject here", command=self.fix_mode)
        for col, button in enumerate((self.exclude, self.fix)):
            button.grid(row=4, column=col, sticky="ew", pady=(10, 0))
        self.bracket = ttk.Button(side, text="Check focus bracket…", command=self.check_bracket)
        self.bracket.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.check = ttk.Button(side, text="Check picks before ranking…", command=self.check_picks)
        self.check.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.recent = ttk.Button(side, command=self.pick_recent)
        self.recent.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.marker = ttk.Checkbutton(side, text="Show RAF point", variable=self.show_point,
                                      command=self.draw)
        self.use_point = ttk.Button(side, text="Start at RAF point", command=self.select_point)
        for col, widget in enumerate((self.marker, self.use_point)):
            widget.grid(row=6, column=col, sticky="ew", pady=(6, 0))
        self.turns = ttk.Checkbutton(side, text="Match rotated details", variable=self.rotate,
                                     command=self.controls)
        self.turns.grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.exporting = False
        self.raw = ttk.Frame(main)
        self.raw.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Label(self.raw, text="Exposure (EV)").pack(side="left")
        self.ev = ttk.Combobox(self.raw, width=5, state="readonly",
                               values=[f"{i/2:g}" for i in range(-10, 11)])
        self.ev.set("0")
        self.ev.pack(side="left", padx=(6, 14))
        self.highlights = tk.BooleanVar()
        self.rolloff = ttk.Checkbutton(self.raw, text="Compress highlights", variable=self.highlights)
        self.rolloff.pack(side="left")
        self.proof = ttk.Button(self.raw, text="Preview…", command=self.preview_raw)
        self.proof.pack(side="left", padx=6)
        self.denoise = ttk.Button(self.raw, command=lambda: self.save_raw(burst=True))
        self.develop = ttk.Button(self.raw, command=self.save_raw)
        self.develop.pack(side="right", padx=6)
        self.note = ttk.Label(main, text="", wraplength=870)
        self.note.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        root.bind("<Escape>", lambda event: self.cancel())
        self.controls()
        self.draw()

    def controls(self, message=None):
        busy, reviewed = self.job is not None, bool(self.matches)
        can_edit = reviewed and not busy and not self.fixing
        raf = self.paths and is_raf(self.paths[0])
        burst = len(self.paths) > 1
        anchor = burst and self.index == 0 and not reviewed and not busy
        if raf:
            self.raw.grid()
            if burst:
                self.denoise.pack(side="right", before=self.develop)
            else:
                self.denoise.pack_forget()
            count = len(self.paths)-len(self.excluded)
            label = f"Denoise {count} RAFs using frame {self.index+1}…"
            if not 2 <= count <= 8:
                label = "Keep 2–8 RAFs to denoise"
            elif self.index in self.excluded:
                label = "Choose an included reference"
            self.denoise.configure(text=label)
            self.develop.configure(text=f"Export frame {self.index+1}…")
            ready = not busy and not self.exporting and not self.fixing
            for widget in (self.ev, self.rolloff, self.proof, self.develop):
                widget.state(["!disabled" if ready else "disabled"])
            enabled = ready and 2 <= count <= 8 and self.index not in self.excluded
            self.denoise.state(["!disabled" if enabled else "disabled"])
        else:
            self.raw.grid_remove()
        for widget in (self.marker, self.use_point):
            if raf or self.point is not None:
                widget.grid()
            else:
                widget.grid_remove()
        kind = "RAF" if raf else "JPEG"
        self.marker.configure(text=f"Show {kind} point" if self.point else f"No {kind} point")
        self.use_point.configure(text=f"Start at {kind} point")
        if reviewed:
            self.bracket.grid_remove()
            self.exclude.grid()
            self.fix.grid()
            self.check.grid_remove()
            self.recent.grid()
            start = max(1, self.index-2)
            recent = suggested(self.matches, self.excluded, ending_at=self.index)
            result = "No pick" if recent is None else f"Best is {recent+1}"
            if recent is not None and (recent in self.detours or self.matches[recent].after_gap):
                result += "  •  Check ID"
            scope = f"Frames {start}–{self.index+1}" if self.index else "Frame 1"
            self.recent.configure(text=f"{scope}  •  {result}")
        else:
            self.exclude.grid_remove()
            self.fix.grid_remove()
            self.bracket.grid()
            self.recent.grid_remove()
            self.check.grid()
            recent = None
        for widget, enabled in (
            (self.choose, not busy and not self.exporting),
            (self.bracket, not busy and not reviewed and self.box is not None and len(self.paths) >= 3),
            (self.marker, not busy and self.point is not None and not self.zoom),
            (self.use_point, anchor and self.point is not None),
            (self.check, anchor and not self.revealed and self.box is not None),
            (self.new, not busy and burst),
            (self.dark, anchor), (self.search, anchor), (self.turns, anchor),
            (self.run, busy or (anchor and self.box is not None)),
            (self.best, can_edit and suggested(self.matches, self.excluded) is not None),
            (self.recent, can_edit and recent is not None and recent != self.index),
            (self.detail, can_edit and self.box is not None),
            (self.exclude, can_edit and (raf or self.matches[self.index].box is not None)),
            (self.fix, reviewed and not busy and self.index > 0),
        ):
            widget.state(["!disabled" if enabled else "disabled"])
        self.run.configure(text="Cancel" if busy else "Rank burst")
        self.detail.configure(text="Fit frame" if self.zoom and self.box else "100% crop")
        self.fix.configure(text="Cancel mark" if self.fixing else "Mark subject here")
        self.exclude.configure(text="Restore" if self.index in self.excluded else "Exclude")
        if not message:
            if not self.paths:
                message = "Open one X-H1 RAF or a burst of RAFs or JPEG/PNG exports. Originals stay untouched."
            elif self.fixing:
                message = "Click the subject center. This replaces tracking from this frame onward and keeps your exclusions."
            elif not burst:
                message = "Choose Preview to check RAW exposure and clipping before saving a new TIFF."
            elif not reviewed and self.index:
                message = "Export this frame or use it as the denoising reference. Select frame 1 to start tracking."
            elif not reviewed:
                if self.breaks:
                    message = "Check numbering in the list. Select one burst and one copy of each shot. Drag a box around your subject."
                elif self.rotate.get():
                    message = "Drag a box around one distinctive detail. Check for look-alikes when matching turns."
                else:
                    message = "Check filename order. Drag a box around a distinctive detail in the first photo, then rank the burst."
            elif self.matches[self.index].box is None:
                message = "No confident match. Mark the subject here if it is visible."
            elif self.matches[self.index].after_gap:
                message = "Check identity after a gap. A look-alike can win. Mark the subject again to correct later frames."
            elif self.index in self.detours:
                message = "Brief path change. Compare the crops for a look-alike. A real sidestep or uneven timing can also cause this warning."
            else:
                message = "Compare the crops. Excluded frames are skipped for picks and RAW denoising. New selection clears this review."
        self.note.configure(text=message)

    def preview_raw(self):
        from .exposure_window import ExposureWindow
        return ExposureWindow(self)

    def save_raw(self, *, burst=False):
        from concurrent.futures import ThreadPoolExecutor
        from tkinter import filedialog
        from .raw_burst import denoise, develop

        indices = [self.index]
        if burst:
            indices.extend(i for i in range(len(self.paths)) if i != self.index and i not in self.excluded)
        paths = [self.paths[i] for i in indices]
        original = tuple(self.sources[i] for i in indices)
        ev, highlights = float(self.ev.get()), self.highlights.get()
        suffix = "-denoised.tif" if burst else "-developed.tif"
        name = filedialog.asksaveasfilename(
            parent=self.root, title="Save a new 16-bit TIFF on your Mac",
            initialdir=str(Path.home()/"Pictures"), initialfile=paths[0].stem+suffix,
            defaultextension=".tif", filetypes=[("TIFF", "*.tif *.tiff")])
        if not name:
            return
        self.exporting = True
        self.controls(f"Combining {len(paths)} full-resolution RAFs with frame {self.index+1} as reference."
                      if burst else f"Developing frame {self.index+1} from full-resolution RAW data…")
        worker = ThreadPoolExecutor(max_workers=1)
        result = worker.submit(denoise if burst else develop, paths if burst else paths[0],
                               Path(name), ev=ev, highlights=highlights, original=original)
        worker.shutdown(wait=False)

        def poll():
            if not result.done():
                self.root.after(150, poll)
                return
            self.exporting = False
            try:
                coverage = result.result()
            except (ValueError, OSError) as error:
                self.controls(f"Could not export the TIFF. {error}")
            else:
                message = f"Saved {Path(name).name} in 16-bit Display P3."
                if burst:
                    message += f" Multiple frames contributed to {coverage:.1%} of pixels."
                self.controls(message)

        poll()

    def open(self):
        from tkinter import filedialog
        paths = filedialog.askopenfilenames(parent=self.root, title="Choose one X-H1 RAF or a numbered burst",
                                            filetypes=[("Photos", "*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG *.RAF *.raf"),
                                                       ("X-H1 RAF previews", "*.RAF *.raf")])
        if paths:
            self.load([Path(p) for p in paths])

    def load(self, paths):
        try:
            if len(paths) != 1 or not is_raf(paths[0]):
                paths = ordered(paths)
            sources = snapshot(paths)
            image, point = review_frame(paths[0])
        except (OSError, ValueError) as error:
            self.controls(str(error))
            return
        self.paths = paths
        self.breaks = numbering_breaks(paths)
        title = "XNE  •  Burst Review"
        if is_raf(paths[0]):
            title += f"  •  RAF previews  {image.width} × {image.height}"
        self.root.title(title)
        self.sources = sources
        self.ev.set("0")
        self.highlights.set(False)
        self.revealed = False
        self.reset(image, point)

    def reset(self, image=None, point=None):
        if image is None:
            try:
                image, point = review_frame(self.paths[0])
            except (OSError, ValueError) as error:
                self.controls(str(error))
                return
        self.image, self.point = image, point
        self.show_point.set(False)
        self.matches, self.excluded = [], set()
        self.box = self.drag = None
        self.fixing = self.zoom = False
        self.index = 0
        self.refresh()
        self.draw()
        self.crop(0, None)
        self.crop(1, None)
        self.controls()

    def draw(self):
        self.display = draw_photo(self.view, self.image, self.box, self.zoom)
        if self.point and self.show_point.get() and not self.zoom:
            left, top, w, h = self.display
            x = left+(self.point[0]+.5)*w/self.image.width
            y = top+(self.point[1]+.5)*h/self.image.height
            for color, width in (("#151515", 4), ("#ffbf47", 2)):
                self.view.create_oval(x-7, y-7, x+7, y+7, outline=color, width=width, tags="raf_point")

    def select_point(self):
        if self.point is None or self.matches or self.job or self.index or len(self.paths) < 2:
            return
        # Cover the same fraction on a 4000 px JPEG as on a 1280 px RAF preview.
        short = min(self.image.size)
        side = min(short, max(128, round(short/10)))
        self.box = recenter(self.box or (0, 0, side, side), self.point, self.image.size)
        self.show_point.set(True)
        self.draw()
        self.crop(0, self.box)
        self.controls("Amber marks the recorded point. Check the blue tracking box before ranking. "
                      "The point alone cannot confirm focus.")

    def check_bracket(self):
        from .bracket_window import BracketWindow
        return BracketWindow(self)

    def check_picks(self):
        from .label_window import LabelWindow
        try:
            from .tracking import Tracker
            Tracker(self.image, self.box)
        except (ImportError, ValueError) as error:
            self.controls(str(error))
            return
        return LabelWindow(self, self.paths, self.box, self.low.get())

    def crop(self, col, box):
        from PIL import ImageTk
        canvas = self.crops[col]
        canvas.delete("all")
        canvas.photo = None
        if box:
            patch = self.image.crop(box)
            scale = min(154/patch.width, 132/patch.height)
            size = max(1, round(patch.width*scale)), max(1, round(patch.height*scale))
            canvas.photo = ImageTk.PhotoImage(patch.resize(size, Image.Resampling.LANCZOS))
            canvas.create_image(77, 66, image=canvas.photo)
        elif self.matches:
            canvas.create_text(77, 66, fill="white", text="No match")

    def press(self, event):
        if self.job or len(self.paths) < 2 or (not self.matches and self.index):
            return
        left, top, w, h = self.display
        if not (left <= event.x < left+w and top <= event.y < top+h):
            return
        if self.fixing:
            point = image_point((event.x, event.y), self.display, self.image.size)
            self.start(self.index, recenter(self.matches[0].box, point, self.image.size))
        elif not self.matches:
            self.drag = (event.x, event.y)

    def outline(self, event):
        if self.drag:
            self.view.delete("box")
            self.view.create_rectangle(*self.drag, event.x, event.y,
                                       outline="#17d4ff", width=2, tags="box")

    def release(self, event):
        if self.drag is None:
            return
        start, self.drag = self.drag, None
        try:
            self.box = selection(image_point(start, self.display, self.image.size),
                                 image_point((event.x, event.y), self.display, self.image.size))
            self.crop(0, self.box)
            self.controls()
        except ValueError as error:
            self.controls(str(error))
        self.draw()

    def rank(self):
        if self.job:
            self.cancel()
        else:
            self.start(0, self.box)

    def start(self, index, box):
        self.fixing = False
        self.job = follow(self.paths[index:], box, low_light=self.low.get(),
                          reacquire=self.wide.get(), rotate=self.rotate.get())
        self.pending = self.matches[:index]
        self.controls("Tracking subject…")
        self.timer = self.root.after(1, self.advance)

    def advance(self):
        try:
            self.pending.append(next(self.job))
        except StopIteration:
            self.revealed = True
            self.matches, self.job = self.pending, None
            self.refresh()
            self.show(self.index)
        except (OSError, ValueError, ImportError) as error:
            self.job = None
            self.controls(f"Could not track frame {len(self.pending)+1}. {error}")
        else:
            self.note.configure(text=f"Checked {len(self.pending)} of {len(self.paths)} frames")
            self.timer = self.root.after(1, self.advance)

    def cancel(self):
        if self.job:
            self.root.after_cancel(self.timer)
            self.job.close()
            self.job = None
        self.fixing = False
        self.controls()

    def refresh(self):
        self.detours = detours(self.matches) if self.matches else set()
        best = suggested(self.matches, self.excluded)
        self.caption.configure(text="Single RAF" if len(self.paths) == 1
                               else f"{len(self.paths)} frames  •  Filename order" if not self.matches
                               else "No eligible pick" if best is None else f"Suggested pick  •  Frame {best+1}")
        self.list.delete(*self.list.get_children())
        for i, path in enumerate(self.paths):
            score, status = "", self.breaks.get(i, "")
            if self.matches:
                m = self.matches[i]
                score = "—" if m.score is None else f"{m.score:.2f}"
                if i in self.excluded:
                    status = "Excluded"
                elif m.box is None:
                    status = "Missed"
                elif m.after_gap or i in self.detours:
                    status = "Check ID"
                elif m.anchor:
                    status = "Marked"
            self.list.insert("", "end", iid=str(i), values=(path.name, score, status))
        self.highlight()

    def highlight(self):
        key = str(self.index)
        self.list.selection_set(key)
        self.list.focus(key)
        self.list.see(key)

    def select(self, event):
        keys = self.list.selection()
        if keys and int(keys[0]) != self.index:
            browse = is_raf(self.paths[0]) and self.box is None and self.drag is None
            if (self.matches or browse) and not self.job and not self.fixing:
                self.show(int(keys[0]))
            else:
                self.highlight()

    def show(self, index):
        try:
            image, point = review_frame(self.paths[index])
            if image.size != self.image.size:
                raise ValueError("The photo size changed. Reopen the burst.")
        except (OSError, ValueError) as error:
            self.highlight()
            self.controls(str(error))
            return
        self.image, self.point = image, point
        self.index, self.box = index, self.matches[index].box if self.matches else None
        self.highlight()
        self.draw()
        self.crop(1, self.box)
        self.controls()

    def pick(self):
        self.show(suggested(self.matches, self.excluded))

    def pick_recent(self):
        self.show(suggested(self.matches, self.excluded, ending_at=self.index))

    def toggle(self):
        self.excluded.symmetric_difference_update({self.index})
        self.refresh()
        self.controls()

    def fix_mode(self):
        if self.zoom:
            self.zoom_mode()
        self.fixing = not self.fixing
        self.controls()

    def zoom_mode(self):
        self.zoom = not self.zoom
        self.draw()
        self.controls()


def main():
    import tkinter as tk
    import sys
    root = tk.Tk()
    app = Review(root)
    if sys.argv[1:]:
        app.load([Path(p) for p in sys.argv[1:]])
    root.mainloop()


if __name__ == "__main__":
    main()
