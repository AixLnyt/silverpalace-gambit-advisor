"""固定畫布正規化與座標映射。純函式／不可變資料，無快取、無 I/O。

座標系：
  canvas  1920x1080 標準畫布（下游辨識與決策一律使用）
  frame   擷取到的影像像素
  screen  虛擬桌面實體像素（可為負值）

內容矩形的來源優先序：OS 幾何（client rect／輸出範圍）為主，像素去黑邊只用來
修正「OS 不知道的黑邊」，且必須得到 16:9 矩形才採用。之後再用錨點驗證。
畫布高度固定 1080，寬度隨內容比例延伸且不低於 1920；實機證明遊戲 UI 按高度
縮放，因此超寬必須保留完整寬度，左右 UI 由下游以 left／right 錨點定位。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import cv2
import numpy as np

CANVAS_W, CANVAS_H = 1920, 1080
ASPECT = CANVAS_W / CANVAS_H


class GeometryError(ValueError):
    pass


class OutOfContent(GeometryError):
    """點擊目標落在內容矩形之外（黑邊／畫布補黑區）。"""


class AnchorMismatch(GeometryError):
    pass


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    def intersect(self, o: "Rect") -> Optional["Rect"]:
        x0, y0 = max(self.x, o.x), max(self.y, o.y)
        x1, y1 = min(self.right, o.right), min(self.bottom, o.bottom)
        return Rect(x0, y0, x1 - x0, y1 - y0) if x1 > x0 and y1 > y0 else None

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.right and self.y <= y < self.bottom

    def close_to(self, o: "Rect", px: float) -> bool:
        return all(abs(a - b) <= px for a, b in
                   ((self.x, o.x), (self.y, o.y), (self.w, o.w), (self.h, o.h)))


def is_16x9(w: float, h: float, tol: float = 0.015) -> bool:
    return h > 0 and abs(w / h - ASPECT) / ASPECT <= tol


@dataclass(frozen=True)
class Transform:
    """frame = origin + scale * canvas"""
    scale: float
    ox: float
    oy: float

    def to_frame(self, cx: float, cy: float):
        return (self.ox + cx * self.scale, self.oy + cy * self.scale)

    def to_canvas(self, fx: float, fy: float):
        return ((fx - self.ox) / self.scale, (fy - self.oy) / self.scale)


@dataclass(frozen=True)
class ContentRect:
    rect: Rect
    source: str                 # "os" | "frame" | "pixels"
    notes: tuple = ()


# ---------------------------------------------------------------- 內容矩形
def content_rect_from_os(frame_screen_origin, client_screen_rect: Rect,
                         frame_size) -> Optional[Rect]:
    """OS 回報的 client rect（螢幕座標）→ frame 像素座標，並裁到 frame 範圍內。"""
    fw, fh = frame_size
    local = Rect(client_screen_rect.x - frame_screen_origin[0],
                 client_screen_rect.y - frame_screen_origin[1],
                 client_screen_rect.w, client_screen_rect.h)
    return local.intersect(Rect(0, 0, fw, fh))


def detect_content_rect_pixels(images: Sequence[np.ndarray], thr: int = 12,
                               min_frac: float = 0.02) -> Optional[Rect]:
    """多幀逐像素取最大亮度後找非黑範圍。多幀聯集可避開單一暗場景造成的誤判。"""
    peak = None
    for im in images:
        g = im.max(axis=2) if im.ndim == 3 else im
        if peak is not None and g.shape != peak.shape:
            raise GeometryError("history frames differ in size")
        peak = g if peak is None else np.maximum(peak, g)
    if peak is None:
        return None
    act = peak > thr
    rows = np.flatnonzero(act.mean(axis=1) >= min_frac)
    cols = np.flatnonzero(act.mean(axis=0) >= min_frac)
    if rows.size == 0 or cols.size == 0:
        return None
    return Rect(int(cols[0]), int(rows[0]),
                int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))


def resolve_content_rect(images: Sequence[np.ndarray], os_rect: Optional[Rect],
                         frame_size, aspect_tol: float = 0.015,
                         snap_px: float = 2.0) -> ContentRect:
    fw, fh = frame_size
    full = Rect(0, 0, fw, fh)
    base = os_rect.intersect(full) if os_rect else full
    if base is None:
        raise GeometryError("OS client rect lies outside the captured frame")
    src = "os" if os_rect else "frame"
    notes = []
    x0, y0, x1, y1 = (int(base.x), int(base.y), int(math.ceil(base.right)),
                      int(math.ceil(base.bottom)))
    sub = [im[y0:y1, x0:x1] for im in images]
    px = detect_content_rect_pixels(sub) if sub else None
    if px is None:
        notes.append("pixel detection inconclusive (dark or no history); kept OS/frame rect")
        return ContentRect(base, src, tuple(notes))
    px = Rect(px.x + x0, px.y + y0, px.w, px.h)
    if px.close_to(base, snap_px):
        return ContentRect(base, src, tuple(notes))
    if is_16x9(px.w, px.h, aspect_tol) and px.w >= 0.25 * base.w:
        notes.append(f"black bars detected; using 16:9 pixel rect over {src} rect")
        return ContentRect(px, "pixels", tuple(notes))
    notes.append(f"pixel rect {px.w:.0f}x{px.h:.0f} is not 16:9; kept {src} rect")
    return ContentRect(base, src, tuple(notes))


# ---------------------------------------------------------------- 變換
def canvas_width(content: Rect) -> int:
    """高度固定 1080；超寬延伸畫布寬度，避免縮小高度縮放的 UI。"""
    if content.w <= 0 or content.h <= 0:
        raise GeometryError("empty content rect")
    return max(CANVAS_W, round(content.w * CANVAS_H / content.h))


def build_transform(content: Rect, h_align: str = "center") -> Transform:
    """按高度縮放；超寬使用延伸畫布，窄於 16:9 時左右補黑。"""
    if content.w <= 0 or content.h <= 0:
        raise GeometryError("empty content rect")
    if h_align not in ("left", "center", "right"):
        raise ValueError(f"bad h_align {h_align!r}")
    s = content.h / CANVAS_H
    slack_x = content.w - canvas_width(content) * s
    off_x = {"left": 0.0, "center": slack_x / 2, "right": slack_x}[h_align]
    return Transform(s, content.x + off_x, content.y)


def render_canvas(img: np.ndarray, tf: Transform,
                  content: Optional[Rect] = None) -> np.ndarray:
    if img.ndim != 3 or img.shape[2] != 3:
        raise ValueError("render_canvas expects HxWx3")
    H, W = img.shape[:2]
    cw = canvas_width(content) if content is not None else CANVAS_W
    out = np.zeros((CANVAS_H, cw, 3), np.uint8)
    s = tf.scale
    clip = Rect(0, 0, W, H)
    if content is not None:
        clip = clip.intersect(content)
    vis = clip.intersect(Rect(tf.ox, tf.oy, cw * s, CANVAS_H * s)) if clip else None
    if vis is None:
        return out
    eps = 1e-6
    sx0, sy0 = max(0, math.floor(vis.x + eps)), max(0, math.floor(vis.y + eps))
    sx1, sy1 = min(W, math.ceil(vis.right - eps)), min(H, math.ceil(vis.bottom - eps))
    dx0 = min(cw, max(0, round((sx0 - tf.ox) / s)))
    dy0 = min(CANVAS_H, max(0, round((sy0 - tf.oy) / s)))
    dx1 = min(cw, max(0, round((sx1 - tf.ox) / s)))
    dy1 = min(CANVAS_H, max(0, round((sy1 - tf.oy) / s)))
    if dx1 <= dx0 or dy1 <= dy0 or sx1 <= sx0 or sy1 <= sy0:
        return out
    crop = img[sy0:sy1, sx0:sx1]
    size = (dx1 - dx0, dy1 - dy0)
    if (crop.shape[1], crop.shape[0]) != size:
        crop = cv2.resize(crop, size,
                          interpolation=cv2.INTER_AREA if s > 1 else cv2.INTER_LINEAR)
    out[dy0:dy1, dx0:dx1] = crop
    return out


# ---------------------------------------------------------------- 錨點
def solve_from_anchors(pairs: Sequence[tuple], aniso_tol: float = 0.01) -> Transform:
    """pairs: [((canvas_x, canvas_y), (frame_x, frame_y)), ...]，至少兩組。
    最小平方求等比縮放與位移；兩軸縮放不一致 → 假設的 16:9 映射不成立。"""
    if len(pairs) < 2:
        raise AnchorMismatch("need at least 2 anchors")
    c = np.array([p[0] for p in pairs], float)
    f = np.array([p[1] for p in pairs], float)
    dc, df = c - c.mean(0), f - f.mean(0)
    denom = (dc ** 2).sum()
    if denom < 1e-9:
        raise AnchorMismatch("anchors coincide")
    s = float((dc * df).sum() / denom)
    if s <= 0:
        raise AnchorMismatch("non-positive scale")
    sx = sy = None
    if (dc[:, 0] ** 2).sum() > 1e-9:
        sx = float((dc[:, 0] * df[:, 0]).sum() / (dc[:, 0] ** 2).sum())
    if (dc[:, 1] ** 2).sum() > 1e-9:
        sy = float((dc[:, 1] * df[:, 1]).sum() / (dc[:, 1] ** 2).sum())
    if sx is not None and sy is not None and abs(sx - sy) / s > aniso_tol:
        raise AnchorMismatch(f"non-uniform scale sx={sx:.4f} sy={sy:.4f}")
    o = f.mean(0) - s * c.mean(0)
    return Transform(s, float(o[0]), float(o[1]))


def max_residual(tf: Transform, pairs: Sequence[tuple]) -> float:
    return max(math.dist(tf.to_frame(*c), f) for c, f in pairs)


def verify_transform(tf: Transform, pairs: Sequence[tuple], tol_px: float = 2.0) -> float:
    r = max_residual(tf, pairs)
    if r > tol_px:
        raise AnchorMismatch(f"anchor residual {r:.2f}px > {tol_px}px")
    return r


# ---------------------------------------------------------------- 觀測
@dataclass(frozen=True)
class Observation:
    canvas: np.ndarray
    transform: Transform
    content: ContentRect
    frame_size: tuple
    screen_origin: tuple
    backend: str = ""

    def canvas_to_frame(self, cx: float, cy: float, strict: bool = True):
        canvas_w = self.canvas.shape[1]
        if strict and not (0 <= cx < canvas_w and 0 <= cy < CANVAS_H):
            raise OutOfContent(f"canvas point ({cx:.1f},{cy:.1f}) outside canvas")
        fx, fy = self.transform.to_frame(cx, cy)
        if strict and not self.content.rect.contains(fx, fy):
            raise OutOfContent(f"canvas point ({cx:.1f},{cy:.1f}) maps outside content rect")
        return fx, fy

    def canvas_to_screen(self, cx: float, cy: float, strict: bool = True):
        fx, fy = self.canvas_to_frame(cx, cy, strict)
        return (self.screen_origin[0] + fx, self.screen_origin[1] + fy)

    def screen_to_canvas(self, sx: float, sy: float):
        return self.transform.to_canvas(sx - self.screen_origin[0],
                                        sy - self.screen_origin[1])


class Normalizer:
    """無狀態：每次 observe 都由當下輸入重算內容矩形（規格 §4.2 第 5 點）。"""

    def __init__(self, h_align: str = "center", aspect_tol: float = 0.015):
        self._h_align = h_align
        self._aspect_tol = aspect_tol

    def observe(self, frame, *, os_client_rect_screen: Optional[Rect] = None,
                history: Sequence[np.ndarray] = ()) -> Observation:
        w, h = frame.size
        os_rect = None
        if os_client_rect_screen is not None:
            os_rect = content_rect_from_os(frame.screen_origin,
                                           os_client_rect_screen, (w, h))
            if os_rect is None:
                raise GeometryError("OS client rect does not overlap the frame")
        imgs = [*history, frame.image]
        cr = resolve_content_rect(imgs, os_rect, (w, h), self._aspect_tol)
        tf = build_transform(cr.rect, self._h_align)
        canvas = render_canvas(frame.image, tf, cr.rect)
        return Observation(canvas, tf, cr, (w, h), tuple(frame.screen_origin),
                           frame.backend)
