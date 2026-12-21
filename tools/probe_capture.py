"""P0 探針：擷取（或讀入截圖）→ 正規化 → 輸出 raw.png / canvas.png / report.json。

離線：  python -m tools.probe_capture --image shot.png --out probe_out
實機：  python -m tools.probe_capture --title "遊戲視窗標題片段" --out probe_out   （Windows，未驗證）

只讀：不送任何輸入。報告裡的 hdr_checked 恆為 false（HDR 偵測尚未實作）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from core.capture import (AllBackendsBlack, BackendError, CaptureChain, DxcamBackend,
                          Frame, MssBackend, WgcBackend, is_black)
from core.normalize import Normalizer, Observation, Rect

SAMPLE_POINTS = [(0, 0), (960, 540), (1919, 1079), (100, 100), (1820, 980)]


def _rect(r) -> dict:
    return {k: float(getattr(r, k)) for k in ("x", "y", "w", "h")}


def build_report(obs: Observation, frame: Frame, extra: dict | None = None) -> dict:
    samples = []
    for c in SAMPLE_POINTS:
        sx, sy = obs.canvas_to_screen(*c, strict=False)
        fx, fy = obs.transform.to_frame(*c)
        samples.append({"canvas": c, "screen": [round(sx, 2), round(sy, 2)],
                        "inside_content": obs.content.rect.contains(fx, fy)})
    rep = {
        "backend": obs.backend,
        "frame_size": list(obs.frame_size),
        "canvas_size": [obs.canvas.shape[1], obs.canvas.shape[0]],
        "screen_origin": list(obs.screen_origin),
        "frame_is_black": bool(is_black(frame.image)),
        "content": {"rect": _rect(obs.content.rect), "source": obs.content.source,
                    "notes": list(obs.content.notes)},
        "transform": {"scale": obs.transform.scale, "ox": obs.transform.ox,
                      "oy": obs.transform.oy},
        "canvas_samples": samples,
        "hdr_checked": False,
    }
    rep.update(extra or {})
    return rep


def _save(out: Path, frame: Frame, obs: Observation, rep: dict):
    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / "raw.png"), frame.image)
    cv2.imwrite(str(out / "canvas.png"), obs.canvas)
    (out / "report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False),
                                     encoding="utf-8")


def run_image(path: str, out: Path, h_align: str) -> dict:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"cannot read image: {path}")
    frame = Frame(img, (0, 0), "image")
    obs = Normalizer(h_align).observe(frame)
    rep = build_report(obs, frame, {"mode": "image"})
    _save(out, frame, obs, rep)
    return rep


def run_live(args, out: Path) -> dict:
    from core import winapi
    if not winapi.IS_WINDOWS:
        raise SystemExit("live capture needs Windows; use --image on this platform")
    dpi_set = winapi.enable_dpi_awareness()
    wins = winapi.find_windows(args.title)
    if not wins:
        raise SystemExit(f"no visible window title contains {args.title!r}")
    hwnd, title = max(wins, key=lambda w: winapi.client_rect_screen(w[0])[2]
                      * winapi.client_rect_screen(w[0])[3])

    def client_region():                 # 每次呼叫都重查，不快取
        x, y, w, h = winapi.client_rect_screen(hwnd)
        return {"left": x, "top": y, "width": w, "height": h}

    makers = {
        "wgc": lambda: WgcBackend(window_name=title,
                                  origin_provider=lambda: winapi.window_frame_screen(hwnd)[:2]),
        "dxcam": lambda: DxcamBackend(
            output_origin_provider=lambda: winapi.monitor_rect_of_window(hwnd)[:2]),
        "mss": lambda: MssBackend(region_provider=client_region),
    }
    order = ["wgc", "dxcam", "mss"] if args.backend == "auto" else [args.backend]
    chain = CaptureChain([makers[n]() for n in order])
    history, frame, err = [], None, None
    try:
        for _ in range(args.frames):
            frame = chain.grab()
            history.append(frame.image)
        history = history[:-1]
    except AllBackendsBlack as e:
        frame, err = e.frame, "all backends black"
    except BackendError as e:
        err = str(e)
    finally:
        events = [vars(e) for e in chain.events]
        chain.close()
    if frame is None:
        raise SystemExit(f"capture failed: {err}; events={events}")
    geom = winapi.query(hwnd)
    os_rect = Rect(*geom.client)
    obs = Normalizer(args.h_align).observe(frame, os_client_rect_screen=os_rect,
                                           history=history)
    rep = build_report(obs, frame, {
        "mode": "live", "window_title": title, "dpi_awareness_newly_set": dpi_set,
        "geometry": {"frame": geom.frame, "client": geom.client,
                     "monitor": geom.monitor, "virtual_desktop": geom.virtual_desktop,
                     "fullscreen_like": geom.fullscreen_like},
        "foreground_is_game": winapi.foreground_hwnd() == hwnd,
        "capture_events": events, "capture_error": err,
    })
    _save(out, frame, obs, rep)
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--image")
    g.add_argument("--title")
    ap.add_argument("--out", default="probe_out")
    ap.add_argument("--backend", default="auto", choices=["auto", "wgc", "dxcam", "mss"])
    ap.add_argument("--frames", type=int, default=3)
    ap.add_argument("--h-align", default="center", choices=["left", "center", "right"])
    a = ap.parse_args(argv)
    out = Path(a.out)
    rep = run_image(a.image, out, a.h_align) if a.image else run_live(a, out)
    print(json.dumps({k: rep[k] for k in ("backend", "frame_size", "frame_is_black",
                                          "content", "transform")},
                     indent=2, ensure_ascii=False))
    print(f"-> {out}/raw.png, canvas.png, report.json")


if __name__ == "__main__":
    sys.exit(main())
