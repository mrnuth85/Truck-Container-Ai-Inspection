"""Read a video frame by frame and keep the sharpest frame from each part of it."""
import os
import tempfile

import cv2

MAX_FRAMES = 6
MAX_BYTES = 20 * 1024**2  # Telegram's standard bot download limit
MAX_DECODED = 5400  # about 3 minutes at 30 fps
MAX_SIDE = 1920


def sharpness(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    scale = 640 / max(gray.shape)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale)
    return cv2.Laplacian(gray, cv2.CV_64F).var()


def extract_frames(data, limit=MAX_FRAMES):
    """Return up to `limit` JPEG frames in time order, or [] if unreadable."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "video")
        with open(path, "wb") as f:
            f.write(data)
        capture = cv2.VideoCapture(path)
        # Each entry is (score, position, frame) for `span` consecutive frames.
        best, span = [], 1
        try:
            for index in range(MAX_DECODED):
                ok, frame = capture.read()
                if not ok:
                    break
                scale = MAX_SIDE / max(frame.shape[:2])
                if scale < 1:
                    frame = cv2.resize(frame, None, fx=scale, fy=scale)
                entry = (sharpness(frame), index, frame)
                part = index // span
                if part == len(best):
                    best.append(entry)
                elif entry[0] > best[part][0]:
                    best[part] = entry
                if len(best) > limit * 2:
                    best = [
                        max(best[i : i + 2], key=lambda e: e[0])
                        for i in range(0, len(best), 2)
                    ]
                    span *= 2
        finally:
            capture.release()
    count = min(limit, len(best))
    chosen = [
        max(best[len(best) * i // count : len(best) * (i + 1) // count], key=lambda e: e[0])
        for i in range(count)
    ]
    return [
        cv2.imencode(".jpg", e[2], [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
        for e in chosen
    ]
