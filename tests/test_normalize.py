import math

import numpy as np
import pytest

from core.capture import Frame
from core.normalize import (CANVAS_H, CANVAS_W, AnchorMismatch, GeometryError,
                            Normalizer, OutOfContent, Rect, Transform,
                            build_transform, content_rect_from_os,
                            detect_content_rect_pixels, is_16x9, max_residual,
                            render_canvas, resolve_content_rect,
                            solve_from_anchors, verify_transform)

RNG = np.random.default_rng(7)


def noise(w, h, lo=40):
    return RNG.integers(lo, 255, (h, w, 3), dtype=np.uint8)


def barred(fw, fh, cx, cy, cw, ch):
    img = np.zeros((fh, fw, 3), np.uint8)
    img[cy:cy + ch, cx:cx + cw] = noise(cw, ch)
    return img


def test_identity_is_exact():
    img = noise(1920, 1080)
    obs = Normalizer().observe(Frame(img))
    assert np.array_equal(obs.canvas, img)
    assert obs.transform == Transform(1.0, 0.0, 0.0)


def test_pillarbox_detected_and_cropped_exactly():
    img = barred(2560, 1080, 320, 0, 1920, 1080)
    obs = Normalizer().observe(Frame(img))
    assert obs.content.source == "pixels"
    assert obs.content.rect == Rect(320, 0, 1920, 1080)
    assert np.array_equal(obs.canvas, img[:, 320:2240])


def test_letterbox_detected():
    img = barred(1920, 1200, 0, 60, 1920, 1080)
    obs = Normalizer().observe(Frame(img))
    assert obs.content.rect == Rect(0, 60, 1920, 1080)
    assert np.array_equal(obs.canvas, img[60:1140])


def test_4k_marker_maps_to_canvas():
    img = np.full((2160, 3840, 3), 5, np.uint8)
    img[1000:1020, 2000:2020] = 255
    obs = Normalizer().observe(Frame(img), os_client_rect_screen=Rect(0, 0, 3840, 2160))
    assert obs.transform.scale == pytest.approx(2.0)
    ys, xs = np.nonzero(obs.canvas[:, :, 0] > 200)
    assert xs.mean() == pytest.approx(1005, abs=1.0)
    assert ys.mean() == pytest.approx(505, abs=1.0)


def test_720p_upscale():
    img = noise(1280, 720)
    obs = Normalizer().observe(Frame(img))
    assert obs.transform.scale == pytest.approx(720 / 1080)
    assert obs.canvas.shape == (CANVAS_H, CANVAS_W, 3)


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_ultrawide_native_preserves_height_scale_and_full_width(align):
    tf = build_transform(Rect(0, 0, 3440, 1440), align)
    assert tf.scale == pytest.approx(1440 / 1080)
    assert tf.ox == pytest.approx(0)
    assert tf.oy == pytest.approx(0)


def test_ultrawide_native_extends_canvas_without_padding():
    img = noise(3440, 1440)
    obs = Normalizer().observe(Frame(img))
    assert obs.canvas.shape == (1080, 2580, 3)
    assert obs.canvas_to_screen(1290, 540) == pytest.approx((1720, 720))
    assert obs.canvas_to_screen(0, 540) == pytest.approx((0, 720))
    assert obs.canvas_to_screen(2579, 1079) == pytest.approx((3438.666667, 1438.666667))
    with pytest.raises(OutOfContent):
        obs.canvas_to_screen(2580, 10)


def test_narrow_aspect_pads_black_and_blocks_clicks_there():
    img = noise(1920, 1200)
    obs = Normalizer().observe(Frame(img), os_client_rect_screen=Rect(0, 0, 1920, 1200))
    assert obs.content.source == "os"
    assert obs.canvas[:, :90].max() == 0                 # 左側補黑
    with pytest.raises(OutOfContent):
        obs.canvas_to_screen(10, 500)
    assert obs.canvas_to_screen(960, 540)[0] == pytest.approx(960)


def test_roundtrip_property():
    tf = Transform(1.37, -55.5, 12.25)
    for _ in range(200):
        cx, cy = RNG.uniform(0, 1920), RNG.uniform(0, 1080)
        back = tf.to_canvas(*tf.to_frame(cx, cy))
        assert math.dist(back, (cx, cy)) < 1e-9


def test_screen_mapping_with_negative_multimonitor_origin():
    img = noise(1920, 1080)
    obs = Normalizer().observe(Frame(img, screen_origin=(-1920, 0)))
    assert obs.canvas_to_screen(100, 50) == pytest.approx((-1820, 50))
    assert obs.screen_to_canvas(-1820, 50) == pytest.approx((100, 50))


def test_canvas_edge_is_strictly_checked():
    obs = Normalizer().observe(Frame(noise(1920, 1080)))
    with pytest.raises(OutOfContent):
        obs.canvas_to_screen(1920, 10)
    with pytest.raises(OutOfContent):
        obs.canvas_to_screen(-1, 10)
    assert obs.canvas_to_screen(1920, 10, strict=False)[0] == 1920


def test_no_cached_geometry_between_observations():
    n = Normalizer()
    a = n.observe(Frame(noise(1920, 1080)))
    b = n.observe(Frame(noise(3840, 2160)))
    c = n.observe(Frame(noise(1920, 1080)))
    assert a.transform.scale == 1.0 and b.transform.scale == 2.0
    assert c.transform == a.transform


def test_content_rect_from_os_clips_and_offsets():
    r = content_rect_from_os((100, 200), Rect(110, 230, 1920, 1080), (1920, 1120))
    assert r == Rect(10, 30, 1910, 1080)   # 只有右側超出 frame 被裁
    assert content_rect_from_os((0, 0), Rect(5000, 0, 100, 100), (1920, 1080)) is None


def test_dark_scene_falls_back_to_os_rect():
    img = np.full((1080, 2560, 3), 3, np.uint8)
    cr = resolve_content_rect([img], Rect(320, 0, 1920, 1080), (2560, 1080))
    assert cr.source == "os" and cr.rect == Rect(320, 0, 1920, 1080)
    assert any("inconclusive" in n for n in cr.notes)


def test_partial_bright_region_rejected_then_union_recovers():
    a = np.zeros((1080, 2560, 3), np.uint8)
    b = np.zeros_like(a)
    a[:, 320:1280] = 200                    # 只有左半亮
    b[:, 1280:2240] = 200                   # 只有右半亮
    only_a = resolve_content_rect([a], None, (2560, 1080))
    assert only_a.source == "frame"          # 非 16:9 → 不採用
    both = resolve_content_rect([a, b], None, (2560, 1080))
    assert both.source == "pixels" and both.rect == Rect(320, 0, 1920, 1080)


def test_native_ultrawide_without_bars_is_kept():
    img = noise(3440, 1440)
    cr = resolve_content_rect([img], None, (3440, 1440))
    assert cr.rect == Rect(0, 0, 3440, 1440) and cr.source == "frame"


def test_history_size_mismatch_rejected():
    with pytest.raises(GeometryError):
        detect_content_rect_pixels([noise(100, 100), noise(120, 100)])


def test_is_16x9():
    assert is_16x9(1920, 1080) and is_16x9(2560, 1440)
    assert not is_16x9(2560, 1080) and not is_16x9(1920, 1200)


# ---- 錨點
PAIRS_TF = Transform(2.0, 100.0, 50.0)


def _pairs(tf, pts):
    return [(p, tf.to_frame(*p)) for p in pts]


def test_anchor_solver_recovers_transform():
    got = solve_from_anchors(_pairs(PAIRS_TF, [(100, 100), (1800, 900), (960, 540)]))
    assert (got.scale, got.ox, got.oy) == pytest.approx((2.0, 100.0, 50.0))


def test_anchor_solver_tolerates_noise_and_reports_residual():
    pr = [((c), (f[0] + dx, f[1] + dy)) for (c, f), (dx, dy) in zip(
        _pairs(PAIRS_TF, [(100, 100), (1800, 900), (960, 540)]),
        [(0.3, -0.2), (-0.25, 0.3), (0.1, 0.1)])]
    tf = solve_from_anchors(pr)
    assert max_residual(tf, pr) < 0.6
    verify_transform(tf, pr, tol_px=1.0)
    with pytest.raises(AnchorMismatch):
        verify_transform(Transform(2.0, 110.0, 50.0), pr, tol_px=2.0)


def test_anchor_solver_rejects_stretched_mapping():
    pr = [((100, 100), (100, 100)), ((1800, 900), (1800 * 1.2, 900))]
    with pytest.raises(AnchorMismatch, match="non-uniform"):
        solve_from_anchors(pr)


def test_anchor_solver_needs_two_distinct_points():
    with pytest.raises(AnchorMismatch):
        solve_from_anchors([((1, 1), (2, 2))])
    with pytest.raises(AnchorMismatch):
        solve_from_anchors([((1, 1), (2, 2)), ((1, 1), (2, 2))])
