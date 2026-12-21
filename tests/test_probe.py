import json
import subprocess
import sys

import cv2
import numpy as np
import pytest

from core import capture
from core.normalize import Rect
from tests.test_normalize import barred
from tools import probe_capture
from tools.probe_capture import main

ROOT = __import__("brain.rules", fromlist=["ROOT"]).ROOT


def test_probe_image_mode_pillarbox(tmp_path):
    shot = tmp_path / "shot.png"
    cv2.imwrite(str(shot), barred(2560, 1080, 320, 0, 1920, 1080))
    out = tmp_path / "out"
    main(["--image", str(shot), "--out", str(out)])
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert rep["content"]["source"] == "pixels"
    assert rep["content"]["rect"] == {"x": 320.0, "y": 0.0, "w": 1920.0, "h": 1080.0}
    assert rep["hdr_checked"] is False and rep["frame_is_black"] is False
    canvas = cv2.imread(str(out / "canvas.png"))
    assert canvas.shape == (1080, 1920, 3)
    center = [s for s in rep["canvas_samples"] if s["canvas"] == [960, 540]][0]
    assert center["screen"] == [1280.0, 540.0] and center["inside_content"]


def test_probe_image_mode_missing_file(tmp_path):
    with pytest.raises(SystemExit):
        main(["--image", str(tmp_path / "nope.png"), "--out", str(tmp_path / "o")])


@pytest.mark.skipif(capture.IS_WINDOWS, reason="Windows 上會真的去找視窗")
def test_probe_live_mode_refuses_on_non_windows(tmp_path):
    r = subprocess.run([sys.executable, "-m", "tools.probe_capture", "--title", "x",
                        "--out", str(tmp_path)], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "needs Windows" in r.stderr
