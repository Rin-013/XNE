"""Label an exported burst without showing tracker boxes, scores or winners."""
from tkinter import Canvas, Toplevel, filedialog, ttk
from pathlib import Path

from .burst_check import Label, compare, save_report
from .photos import is_raf
from .review import draw_photo, image_point, oriented, recenter


class LabelWindow:
    def __init__(self, owner, paths, box, low_light):
        self.owner = owner
        self.paths = tuple(paths)
        self.first = box
        self.low_light = low_light
        self.labels = [None]*len(paths)
        self.job = self.report = self.timer = None
        self.window = win = Toplevel(owner.root)
        win.title("XNE  •  Check automatic picks" + ("  •  RAF previews" if is_raf(paths[0]) else ""))
        win.transient(owner.root)
        win.geometry("960x680")
        win.minsize(790, 520)
        win.grab_set()
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.header = ttk.Label(win)
        self.header.pack(pady=10)
        self.canvas = Canvas(win, width=500, height=300, bg="#14191e", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=14)
        self.canvas.bind("<Configure>", lambda event: self.draw())
        self.canvas.bind("<Button-1>", self.center)
        self.note = ttk.Label(win, wraplength=750)
        self.note.pack(pady=8)
        bar = ttk.Frame(win)
        bar.pack(pady=(0, 12))

        def button(title, action):
            widget = ttk.Button(bar, text=title, command=action)
            widget.pack(side="left", padx=2)
            return widget

        self.previous = button("Back", lambda: self.show(self.index-1))
        self.zoom_button = button("100% crop", self.toggle_zoom)
        self.grades = {name: button(name.capitalize(), lambda name=name: self.grade(name))
                       for name in ("sharp", "soft", "absent", "unsure")}
        self.next = button("Next", lambda: self.show(self.index+1))
        self.run = button("Compare", self.start)
        self.index = 0
        self.image = owner.image
        self.box = self.first
        self.zoom = False
        self.draw()

    def show(self, index):
        try:
            image = oriented(self.paths[index])
            if image.size != self.image.size:
                raise ValueError("Use images with equal dimensions after orientation.")
        except (ValueError, OSError) as error:
            self.note.configure(text=str(error))
            return
        self.image, self.index = image, index
        label = self.labels[index]
        self.box = self.first if not index else label.box if label else None
        self.zoom = False
        self.draw()

    def draw(self):
        self.display = draw_photo(self.canvas, self.image, self.box, self.zoom)
        label = self.labels[self.index]
        title = label.grade.capitalize() if label else "Unlabeled"
        self.header.configure(text=f"Frame {self.index+1} of {len(self.paths)}    •    {title}")
        self.zoom_button.configure(text="Fit frame" if self.zoom else "100% crop")
        visible = self.box is not None
        for widget, ready in ((self.previous, self.index > 0), (self.next, self.index+1 < len(self.paths)),
                              (self.zoom_button, visible), (self.grades["sharp"], visible),
                              (self.grades["soft"], visible), (self.grades["absent"], self.index > 0),
                              (self.grades["unsure"], self.index > 0)):
            widget.state(["!disabled" if ready and not self.job else "disabled"])
        self.run.state(["!disabled" if all(self.labels) and not self.job else "disabled"])
        if not self.job:
            self.note.configure(text="Judge the marked detail at full size. Compare locks all labels."
                                if visible else "Click the same detail, or choose Absent or Unsure.")

    def center(self, event):
        x, y, w, h = self.display
        if self.job or self.zoom or not self.index or not (x <= event.x < x+w and y <= event.y < y+h):
            return
        point = image_point((event.x, event.y), self.display, self.image.size)
        self.box = recenter(self.first, point, self.image.size)
        self.labels[self.index] = None
        self.draw()

    def toggle_zoom(self):
        self.zoom = not self.zoom
        self.draw()

    def grade(self, name):
        self.labels[self.index] = Label(name, self.box if name in ("sharp", "soft") else None)
        if self.index+1 < len(self.paths):
            self.show(self.index+1)
        elif None in self.labels:
            self.show(self.labels.index(None))
        else:
            self.show(self.index)

    def start(self):
        self.job = compare(self.paths, tuple(self.labels), low_light=self.low_light,
                           original=self.owner.sources, rotate=self.owner.rotate.get())
        self.draw()
        self.advance()

    def advance(self):
        self.timer = None
        try:
            done, total = next(self.job)
        except StopIteration as result:
            self.report = result.value
            self.owner.revealed = True
            self.owner.controls()
            self.results()
        except (OSError, ValueError, ImportError) as error:
            self.job = None
            self.draw()
            self.note.configure(text=str(error))
        else:
            self.note.configure(text=f"Comparing picks   {done} / {total}   •   Close to cancel")
            self.timer = self.window.after(1, self.advance)

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.job.close()
        self.window.destroy()

    def results(self):
        for widget in self.window.winfo_children():
            widget.destroy()
        panel = ttk.Frame(self.window, padding=22)
        panel.pack(expand=True, fill="both")
        labels = self.report["labels"]
        ttk.Label(panel, text="Automatic picks", font=("Helvetica", 19, "bold")).pack(anchor="w")
        title = f"{len(labels)} frames    •    {labels.count('sharp')} sharp    •    {labels.count('soft')} soft"
        title += f"    •    {labels.count('absent')} absent    •    {labels.count('unsure')} unsure"
        if self.report.get("numbering_breaks"):
            title += "    •    Returns across numbering breaks excluded"
        ttk.Label(panel, text=title).pack(anchor="w", pady=12)
        table = ttk.Frame(panel)
        table.pack(anchor="w")
        def row(i, values):
            for col, text in enumerate(values):
                ttk.Label(table, text=text).grid(row=i, column=col, sticky="w", padx=(0, 16), pady=6)
        row(0, ("Method", "Frame", "Pick", "On target", "Missed", "Off target", "Absent hits", "Clean returns"))
        for i, (key, method) in enumerate(self.report["methods"].items(), 1):
            visible = self.report["visible_after_first"]
            outcome = method["outcome"].replace("_", " ")
            events = method["returns"]
            clean = sum(event["clean"] for event in events)
            row(i, (key.capitalize(), method["pick"], outcome, f"{method['matched']} / {visible}",
                    method["missed"], method["off_target"], method["false_matches"],
                    f"{clean} / {len(events)}" if events else "—"))
        for text in (
            "A sharp pick matches your subject and your sharp label. Unknown means you marked the winning frame unsure.",
            "The first box is supplied to every method. Counts exclude frame one. Absent hits count boxes placed while the subject was absent.",
            "A clean return means no box during an absence and a match on the first visible photo back. Only selected files count.",
            "This checks saved photos against your judgments. It cannot measure camera AF lock or acquisition speed.",
            "The optional report saves grades, frame numbers, match results and timing. It omits names, coordinates, photos and camera metadata.",
        ):
            ttk.Label(panel, text=text, wraplength=700).pack(anchor="w", pady=7)
        self.note = ttk.Label(panel)
        self.note.pack(anchor="w", pady=6)
        ttk.Button(panel, text="Save report…", command=self.save).pack(side="left")
        ttk.Button(panel, text="Close", command=self.close).pack(side="right")

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".json",
                                            initialfile="burst-check.json", title="Create a new report")
        if path:
            try:
                save_report(Path(path), self.report)
            except FileExistsError:
                self.note.configure(text="Choose a new filename. No file was replaced.")
            except OSError as error:
                self.note.configure(text=str(error))
            else:
                self.note.configure(text="Report saved locally.")
