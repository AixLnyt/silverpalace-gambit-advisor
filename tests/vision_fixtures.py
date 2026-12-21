"""測試用固定樣本：把手牌帶裁切圖貼回 3440x1440 全黑畫面的原位置，走完整正規化管線。"""
import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "vision"
ANN = json.loads((ROOT / "data" / "vision" / "annotations_v2.json").read_text(encoding="utf-8"))
META = json.loads((FIX / "fixtures.json").read_text(encoding="utf-8"))
HANDS = list(ANN["hands"])                       # 4 手未選取
SELECTION = "two_pair_base40.jpg"
SELECTION_SINGLE = "live_q_single_raise.jpg"
SELECTION_EDGE = "live_aq_raise.jpg"


def frame(name: str) -> np.ndarray:
    m = META[name]
    f = np.zeros((m["frame"][1], m["frame"][0], 3), np.uint8)
    strip = cv2.imread(str(FIX / m["file"]))
    f[m["y"]:m["y"] + strip.shape[0], m["x"]:m["x"] + strip.shape[1]] = strip
    return f


def labels(name: str):
    key = ANN["selection_frames"][name]["same_hand_as"] if name in ANN["selection_frames"] else name
    return [tuple(int(x) for x in c.split("_")) for c in ANN["hands"][key]["cards"]]
