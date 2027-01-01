"""SteamOS's desktop in a window on this PC, made to fit the screen. The base's window is 916 x 960 and cannot be resized:
on a laptop its lower part is cut off, and Steam's buttons are down there.

    desktop.py <the base's folder>
"""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(sys.argv[1]) / "quest3"))
import window                       # the base's window: it knows where the headset is

from PIL import Image, ImageTk

HALF = window.remote.SCALE          # the pictures are half the size of the headset's desktop


def fit(size, room):
    """How much smaller a picture has to be shown for this much room: 1 or less."""
    return min(1, room[0] / size[0], room[1] / size[1])


class Fit(window.Window):
    def __init__(self):
        super().__init__()
        self.room = self.window.winfo_screenwidth() - 40, self.window.winfo_screenheight() - 150   # the menu bar, the title, the Dock or taskbar
        self.zoom = 1
        self.window.bind("<Motion>", lambda e: self.send(f"m {round(e.x * HALF / self.zoom)} {round(e.y * HALF / self.zoom)}"))

    def show(self, _):
        image, self.new = self.new, None
        if not image:   # a later one was drawn already
            return
        self.zoom = fit(image.size, self.room)
        if self.zoom < 1:
            image = image.resize((round(image.width * self.zoom), round(image.height * self.zoom)), Image.BILINEAR)
        if not self.picture or (self.picture.width(), self.picture.height()) != image.size:
            self.picture = ImageTk.PhotoImage("RGB", image.size)
            self.label.configure(image=self.picture, width=image.width, height=image.height)
            self.window.geometry(f"{image.width}x{image.height}+20+30")   # said outright: a window that cannot be resized does not always follow its picture
        self.picture.paste(image)
        self.drawn.append(time.perf_counter())


if __name__ == "__main__":
    Fit().window.mainloop()
