"""Check a single full-resolution TIFF rendering without changing burst review."""
from concurrent.futures import ThreadPoolExecutor
from tkinter import BooleanVar, Canvas, Toplevel, ttk

from .burst_check import snapshot
from .raw_burst import preview
from .review import draw_photo


class ExposureWindow:
    def __init__(self, owner):
        self.owner = owner
        self.index = owner.index
        self.path = owner.paths[self.index]
        self.original = (owner.sources[self.index],)
        self.image = self.mask = None
        self.window = win = Toplevel(owner.root)
        win.title(f"XNE  •  TIFF preview  •  Frame {self.index+1}  •  {self.path.name}")
        win.geometry("920x650")
        win.minsize(740, 420)
        win.transient(owner.root)
        win.grab_set()
        win.bind("<Escape>", lambda event: win.destroy())

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=12, pady=10)
        ttk.Label(bar, text="Exposure (EV)").pack(side="left")
        self.ev = ttk.Combobox(bar, state="readonly", width=5, values=owner.ev.cget("values"))
        self.ev.set(owner.ev.get())
        self.ev.pack(side="left", padx=6)
        self.ev.bind("<<ComboboxSelected>>", self.render)
        self.highlights = BooleanVar(win, value=owner.highlights.get())
        self.rolloff = ttk.Checkbutton(bar, text="Compress highlights", variable=self.highlights,
                                      command=self.render)
        self.rolloff.pack(side="left", padx=6)
        self.mark = BooleanVar(win)
        self.overlay = ttk.Checkbutton(bar, text="Mark clipping in pink", variable=self.mark,
                                      command=self.draw)
        self.overlay.pack(side="left")
        self.apply = ttk.Button(bar, text="Use settings", command=self.accept)
        self.apply.pack(side="right")
        ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=6)
        self.note = ttk.Label(win, wraplength=700)
        self.note.pack(side="bottom", pady=10)
        self.view = Canvas(win, width=480, height=280, bg="#14191e", highlightthickness=0)
        self.view.pack(fill="both", expand=True, padx=12)
        self.view.bind("<Configure>", lambda event: self.draw())
        self.render()

    def draw(self):
        self.view.delete("all")
        if self.image is None:
            return
        image = self.image
        if self.mark.get():
            image = image.copy()
            image.paste("#ff0080", mask=self.mask)
        draw_photo(self.view, image, None, False)

    def render(self, event=None):
        if self.owner.exporting:
            return
        self.image = self.mask = None
        self.draw()
        self.owner.exporting = True
        self.owner.controls()
        for widget in (self.apply, self.ev, self.rolloff, self.overlay):
            widget.state(["disabled"])
        self.note.configure(text="Rendering a temporary 16-bit TIFF from this frame…")
        worker = ThreadPoolExecutor(max_workers=1)
        result = worker.submit(preview, self.path, float(self.ev.get()),
                               highlights=self.highlights.get(), original=self.original)
        worker.shutdown(wait=False)

        def poll():
            if not result.done():
                self.owner.root.after(100, poll)
                return
            self.owner.exporting = False
            self.owner.controls()
            if not self.window.winfo_exists():
                return
            self.ev.state(["!disabled"])
            self.rolloff.state(["!disabled"])
            try:
                self.image, self.mask, count, total = result.result()
            except (OSError, ValueError) as error:
                self.note.configure(text=f"Preview unavailable. {error}")
                return
            self.note.configure(text=f"{count:,} pixels ({count/total:.2%}) reach the limit in one or "
                                "more TIFF channels. Single frame shown in sRGB.")
            self.overlay.state(["!disabled" if count else "disabled"])
            self.apply.state(["!disabled"])
            self.draw()

        poll()

    def accept(self):
        try:
            if (self.owner.index != self.index or self.owner.paths[self.index] != self.path
                    or snapshot([self.path]) != self.original):
                raise ValueError("Reopen the photos to preview this frame again.")
        except (ValueError, OSError) as error:
            self.note.configure(text=f"Frame changed. {error}")
            self.apply.state(["disabled"])
            return
        self.owner.ev.set(self.ev.get())
        self.owner.highlights.set(self.highlights.get())
        self.window.destroy()
        self.owner.controls("Settings ready for export or denoising. The main view shows the camera JPEG.")
