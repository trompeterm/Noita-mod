"""Save a PNG of an X display: python3 shot.py :1 out.png"""
import sys

from PIL import Image
from Xlib import X, display

d = display.Display(sys.argv[1])
root = d.screen().root
g = root.get_geometry()
raw = root.get_image(0, 0, g.width, g.height, X.ZPixmap, 0xFFFFFFFF)
Image.frombytes("RGB", (g.width, g.height), raw.data, "raw", "BGRX").save(sys.argv[2])
