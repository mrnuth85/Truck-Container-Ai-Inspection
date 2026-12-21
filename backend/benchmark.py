"""Offline image processing measurements. No provider traffic."""

import tempfile
import statistics
import time
import platform
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
import vision
from workflow import MODES, validate


def measure(fn):
    values = []
    for _ in range(10):
        t = time.perf_counter()
        fn()
        values.append((time.perf_counter() - t) * 1000)
    return f"median {statistics.median(values):.1f} ms, max {max(values):.1f} ms"


with tempfile.TemporaryDirectory() as root:
    vision.storage = Path(root)
    photo = SimpleNamespace(id="noise.jpg")
    file = Path(root) / photo.id
    Image.effect_noise((3200, 2400), 60).convert("RGB").save(file, quality=90)
    data = file.read_bytes()
    print(platform.system(), platform.machine(), platform.python_version())
    print("Synthetic 3200x2400 JPEG, 10 runs each, no external calls")
    print("Decode and validate", measure(lambda: validate(data)))
    for mode in MODES:
        print(mode, measure(lambda: vision.prepare(photo, mode)))
