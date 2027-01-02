"""Read a video frame by frame and keep the sharpest frame from each part of it."""
import os
import tempfile

import cv2
import numpy as np

MAX_FRAMES = 6
MAX_BYTES = 20 * 1024**2  # Telegram's standard bot download limit
MAX_DECODED = 5400  # about 3 minutes at 30 fps
MAX_SIDE = 1920
SAME_VIEW = 0.3  # shared part of the picture above which two frames repeat


def features(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=640 / gray.shape[1], fy=640 / gray.shape[1])
    points, marks = cv2.ORB_create(1500).detectAndCompute(gray, None)
    return gray.shape, points, marks


def same_view(a, b):
    """True when two frames show mostly the same area at a similar distance."""
    (shape, pa, da), (_, pb, db) = a, b
    if da is None or db is None:
        return False
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db)
    if len(matches) < 25:
        return False
    src = np.float32([pa[m.queryIdx].pt for m in matches])
    dst = np.float32([pb[m.trainIdx].pt for m in matches])
    move, used = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=6)
    if move is None or used.sum() < 20:
        return False
    # A close-up is not a repeat of a wide shot: it shows more detail.
    if not 0.65 < np.hypot(move[0, 0], move[1, 0]) < 1.55:
        return False
    height, width = shape
    corners = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    moved = cv2.transform(corners[None], move)[0]
    shared, _ = cv2.intersectConvexConvex(corners, moved)
    return shared / (width * height) > SAME_VIEW


def different_views(entries, limit):
    """Drop repeated views (keeping the sharpest), then return at most `limit`."""
    kept = []
    for entry in sorted(entries, key=lambda e: e[0], reverse=True):
        view = features(entry[2])
        if not any(same_view(view, other) for _, other in kept):
            kept.append((entry, view))
    ordered = sorted((entry for entry, _ in kept), key=lambda e: e[1])
    count = min(limit, len(ordered))
    return [
        max(ordered[len(ordered) * i // count : len(ordered) * (i + 1) // count], key=lambda e: e[0])
        for i in range(count)
    ]


def sharpness(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    scale = 640 / max(gray.shape)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale)
    return cv2.Laplacian(gray, cv2.CV_64F).var()


def extract_frames(data, limit=MAX_FRAMES):
    """Return at most `limit` different JPEG frames in time order, or [] if unreadable."""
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
                if len(best) > max(limit, 30) * 2:
                    best = [
                        max(best[i : i + 2], key=lambda e: e[0])
                        for i in range(0, len(best), 2)
                    ]
                    span *= 2
        finally:
            capture.release()
    chosen = different_views(best, limit)
    return [
        cv2.imencode(".jpg", e[2], [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
        for e in chosen
    ]