"""Inspect the order of detail peaks without modifying the burst review."""
from tkinter import Canvas, Toplevel, ttk

from .bracket import analyze
from .review import draw_photo, image_point, oriented, recenter

BLUE, AMBER = "#17d4ff", "#ffbf47"
RESULT = {"near_first": "Near detail peaked first", "far_first": "Far detail peaked first",
          "unclear": "No clear order"}


class BracketWindow:
    def __init__(self, owner):
        self.owner = owner
        self.paths = tuple(owner.paths)
        self.near, self.far = owner.box, None
        self.image = owner.image
        self.index = 0
        self.job = self.timer = self.report = None
        self.window = win = Toplevel(owner.root)
        win.title("XNE  •  Focus bracket")
        win.geometry("940x690")
        win.minsize(720, 520)
        win.transient(owner.root)
        win.grab_set()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda event: self.close())
        self.note = ttk.Label(win, wraplength=670,
                              text="Blue marks the near detail. Click a farther detail to place the amber box.")
        self.note.pack(pady=10)
        self.view = Canvas(win, width=480, height=280, bg="#14191e", highlightthickness=0)
        self.view.pack(fill="both", expand=True, padx=12)
        self.view.bind("<Configure>", lambda event: self.draw())
        self.view.bind("<Button-1>", self.place)
        self.plot = Canvas(win, width=480, height=96, bg="#14191e", highlightthickness=0)
        self.plot.pack(fill="x", padx=12, pady=(2, 6))
        self.plot.bind("<Configure>", lambda event: self.chart())
        self.plot.bind("<Button-1>", self.inspect)
        bar = ttk.Frame(win)
        bar.pack(pady=(0, 10))
        self.buttons = {}
        for key, title in (("near", "Near peak"), ("far", "Far peak")):
            button = ttk.Button(bar, text=title, command=lambda k=key: self.show(self.report[k]["best_frame"]-1))
            button.pack(side="left", padx=3)
            button.state(["disabled"])
            self.buttons[key] = button
        self.run = ttk.Button(bar, text="Compare details", command=self.start)
        self.run.pack(side="left", padx=6)
        self.run.state(["disabled"])
        ttk.Button(bar, text="Close", command=self.close).pack(side="left")
        self.draw()

    def draw(self):
        self.display = draw_photo(self.view, self.image, self.near, False)
        if self.far:
            left, top, w, h = self.display
            x, y, r, b = self.far
            self.view.create_rectangle(left+x*w/self.image.width, top+y*h/self.image.height,
                                       left+r*w/self.image.width, top+b*h/self.image.height,
                                       outline=AMBER, width=2)

    def place(self, event):
        left, top, w, h = self.display
        if self.job or self.report or not (left <= event.x < left+w and top <= event.y < top+h):
            return
        center = image_point((event.x, event.y), self.display, self.image.size)
        self.far = recenter(self.near, center, self.image.size)
        self.draw()
        self.note.configure(text="Check both boxes on a stationary scene. Click again to move the far box.")
        self.run.state(["!disabled"])

    def start(self):
        self.run.state(["disabled"])
        self.job = analyze(self.paths, self.near, self.far, original=self.owner.sources)
        self.advance()

    def advance(self):
        self.timer = None
        try:
            i = next(self.job)
        except (ValueError, OSError) as error:
            self.job = None
            self.note.configure(text=str(error))
            self.run.state(["!disabled"])
        except StopIteration as done:
            self.job, self.report = None, done.value
            self.owner.revealed = True
            self.owner.controls()
            for key, button in self.buttons.items():
                best = self.report[key]["best_frame"]
                button.configure(text=f"{key.title()} peak  •  {best or 'unclear'}")
                if best:
                    button.state(["!disabled"])
            self.show(0)
        else:
            self.note.configure(text=f"Measuring frame {i} of {len(self.paths)}")
            self.timer = self.window.after(1, self.advance)

    def chart(self):
        c = self.plot
        c.delete("all")
        if not self.report:
            c.create_text(18, 48, anchor="w", fill="#c9d4dc",
                          text="Relative detail in the two fixed boxes will appear here.")
            return
        dx = (c.winfo_width()-32)/(len(self.paths)-1)
        c.create_line(16, 83, c.winfo_width()-16, 83, fill="#54616c")
        for key, color in (("near", BLUE), ("far", AMBER)):
            scores = self.report[key]["scores"]
            peak = max(scores) or 1
            points = [(16+dx*i, 83-70*s/peak) for i, s in enumerate(scores)]
            c.create_line(*points, width=2, fill=color)
        x = 16+dx*self.index
        c.create_line(x, 6, x, 90, fill="white", dash=(3, 3))

    def inspect(self, event):
        if self.report:
            t = (event.x-16)/max(1, self.plot.winfo_width()-32)
            self.show(round(max(0., min(1., t))*(len(self.paths)-1)))

    def show(self, index):
        try:
            image = oriented(self.paths[index])
            if image.size != self.image.size:
                raise ValueError("The image dimensions changed. Reopen this sequence.")
        except (ValueError, OSError) as error:
            self.note.configure(text=str(error))
            return
        self.image, self.index = image, index
        result = RESULT[self.report["detail_order"]]
        if any(self.report[k]["issue"] == "brightness_change" for k in ("near", "far")):
            result = "Brightness changed too much"
        self.note.configure(text=f"{result}  •  Frame {index+1} of {len(self.paths)}  •  "
                            "Click either curve to inspect a frame. Each curve uses its own peak.")
        self.draw()
        self.chart()

    def close(self):
        if self.timer:
            self.window.after_cancel(self.timer)
        if self.job:
            self.job.close()
        self.window.destroy()
