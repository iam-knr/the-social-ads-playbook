"""Detects whether an uploaded image contains one of the book's own screenshots.

SIFT features + ratio test + RANSAC homography against a fingerprint file built
from the book's assets/shots at deploy time. Works when the book screenshot is
cropped, scaled, compressed or sits inside a larger screenshot of the page.
Measured on the shipped book: different screens score 0 to 15 inliers, the same
screen (even small, cropped or JPEG'd) scores 30 or more.
"""
import io, os, threading
import cv2, numpy as np
from PIL import Image

MAX_SIDE_QUERY = 1800
MAX_SIDE_REF = 1000
N_QUERY = 2500
N_REF = 600
_lock = threading.Lock()
_ref = None      # list of (id, kp_xy, count)
_flann = None
_owner = None
_off = None


def _gray(img: Image.Image, max_side: int):
    img = img.convert("L")
    w, h = img.size
    s = min(1.0, max_side / max(w, h))
    if s < 1.0:
        img = img.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
    return np.array(img)


def _sift(arr, n):
    kps, des = cv2.SIFT_create(nfeatures=n).detectAndCompute(arr, None)
    if des is None or not kps or len(kps) < 20:
        return None, None
    des = des / (np.linalg.norm(des, axis=1, keepdims=True) + 1e-7)
    return np.float32([k.pt for k in kps]), np.float32(des)


def fingerprint_dir(shots_dir, out_path):
    ids, pts, descs = [], [], []
    for fn in sorted(os.listdir(shots_dir)):
        if not fn.lower().endswith((".png", ".jpg", ".jpeg")):
            continue
        p, d = _sift(_gray(Image.open(os.path.join(shots_dir, fn)), MAX_SIDE_REF), N_REF)
        if d is None:
            continue
        ids.append(os.path.splitext(fn)[0]); pts.append(p); descs.append(d.astype(np.float16))
    np.savez_compressed(out_path, ids=np.array(ids),
                        **{f"p{i}": p for i, p in enumerate(pts)}, **{f"d{i}": d for i, d in enumerate(descs)})
    return len(ids)


def load(path):
    global _ref, _flann, _owner, _off
    with _lock:
        if not os.path.exists(path):
            _ref, _flann = [], None
            return 0
        z = np.load(path, allow_pickle=False)
        ids = [str(x) for x in z["ids"]]
        descs = [np.float32(z[f"d{i}"]) for i in range(len(ids))]
        _ref = [(ids[i], z[f"p{i}"], len(descs[i])) for i in range(len(ids))]
        _owner = np.concatenate([np.full(n, i, np.int32) for i, (_, _, n) in enumerate(_ref)])
        _off = np.cumsum([0] + [r[2] for r in _ref])
        fl = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=48))
        fl.add([np.vstack(descs)]); fl.train()
        _flann = fl
        return len(_ref)


def count():
    return 0 if not _ref else len(_ref)


def match(image_bytes: bytes, min_inliers: int = 28, exclude=None, top_k: int = 6):
    """Return (best_id, best_inliers); best_id is None below min_inliers."""
    if not _ref or _flann is None:
        return None, 0
    arr = _gray(Image.open(io.BytesIO(image_bytes)), MAX_SIDE_QUERY)
    qp, qd = _sift(arr, N_QUERY)
    if qd is None:
        return None, 0
    with _lock:
        m = _flann.knnMatch(qd, k=2)
    per = {}
    for x in m:
        if len(x) < 2:
            continue
        a, b = x
        if a.distance < 0.75 * b.distance:
            r = int(_owner[a.trainIdx])
            if exclude and _ref[r][0] == exclude:
                continue
            per.setdefault(r, []).append(a)
    best_id, best = None, 0
    for r, good in sorted(per.items(), key=lambda kv: -len(kv[1]))[:top_k]:
        if len(good) < 10:
            continue
        rp = _ref[r][1]
        src = np.float32([rp[g.trainIdx - _off[r]] for g in good]).reshape(-1, 1, 2)
        dst = np.float32([qp[g.queryIdx] for g in good]).reshape(-1, 1, 2)
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
        if H is None or not (0.01 < np.linalg.det(H[:2, :2]) < 100):
            continue
        n = int(mask.sum())
        if n > best:
            best, best_id = n, _ref[r][0]
    return (best_id, best) if best >= min_inliers else (None, best)
