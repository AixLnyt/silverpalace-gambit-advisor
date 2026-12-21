"""視覺評估框架：標註驗證、留一手牌交叉驗證、未知點數拒絕、解析度劣化掃描。
純函式；樣本以 {檔名: BGR frame} 與標註字典傳入。"""
from __future__ import annotations

import itertools
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from core.capture import Frame
from core.normalize import Normalizer
from core.vision.hand import find_cards
from core.vision.rank import RankLibrary, RANK_NAMES, extract_glyph, ncc, read_rank
from core.vision.suit import read_suit


@dataclass
class CardSample:
    hand: str
    index: int
    card: np.ndarray
    rank: int
    suit: int
    tl: object = None
    br: object = None


def canvas_of(frame_bgr: np.ndarray, os_rect=None) -> np.ndarray:
    return Normalizer().observe(Frame(frame_bgr), os_client_rect_screen=os_rect).canvas


def parse(lab: str):
    r, s = lab.split("_")
    return int(r), int(s)


def collect(frames: dict, ann: dict, canvas_fn=canvas_of) -> list:
    out = []
    for name, meta in ann.items():
        lay = find_cards(canvas_fn(frames[name]) if canvas_fn else frames[name])
        if not lay.ok or len(lay.cards) != len(meta["cards"]):
            raise ValueError(f"{name}: layout {lay.ok} {len(lay.cards)} cards, notes={lay.notes}")
        canvas = canvas_fn(frames[name]) if canvas_fn else frames[name]
        for c, lab in zip(lay.cards, meta["cards"]):
            r, s = parse(lab)
            card = c.crop(canvas)
            out.append(CardSample(name, c.index, card, r, s,
                                  extract_glyph(card), extract_glyph(card, True)))
    return out


def build_library(samples, exclude_hand=None, exclude_rank=None) -> RankLibrary:
    lib = RankLibrary()
    for s in samples:
        if s.hand == exclude_hand or s.rank == exclude_rank:
            continue
        for g in (s.tl, s.br):
            if g is not None:
                lib.add(s.rank, g)
    return lib.compact()             # 評估必須使用與正式模板庫相同的去重策略


# ---------------------------------------------------------------- 標註驗證（不使用標註分群）
def label_free_check(samples, thr: float = 0.90) -> dict:
    """以字形相似度單連結分群（不看標註），再比對標註：分群是否恰好重現標註的點數分組。"""
    n = len(samples)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    sims = {}
    for i, j in itertools.combinations(range(n), 2):
        s = ncc(samples[i].tl.ink, samples[j].tl.ink)
        sims[(i, j)] = s
        if s >= thr:
            parent[find(i)] = find(j)
    clusters = defaultdict(list)
    for i in range(n):
        clusters[find(i)].append(i)
    impure = [c for c in clusters.values() if len({samples[i].rank for i in c}) > 1]
    split = [r for r in {s.rank for s in samples}
             if len({find(i) for i in range(n) if samples[i].rank == r}) > 1]
    same = [s for (i, j), s in sims.items() if samples[i].rank == samples[j].rank]
    diff = [s for (i, j), s in sims.items() if samples[i].rank != samples[j].rank]
    br = [ncc(s.tl.ink, s.br.ink) for s in samples]
    return {"clusters": len(clusters), "ranks_labelled": len({s.rank for s in samples}),
            "impure_clusters": len(impure), "split_ranks": sorted(RANK_NAMES[r] for r in split),
            "same_rank_min": min(same), "diff_rank_max": max(diff),
            "tl_vs_own_br_min": min(br)}


# ---------------------------------------------------------------- 留一手牌 / 留一點數
def _score_readings(samples, lib_for, min_score, min_margin):
    conf, rows = Counter(), []
    for s in samples:
        lib = lib_for(s)
        rd = read_rank(s.card, lib, min_score=min_score, min_margin=min_margin)
        known = s.rank in lib.ex
        rows.append((s, rd, known))
        conf[(s.rank, rd.rank)] += 1
    return conf, rows


def summarize(rows) -> dict:
    kn = [(s, rd) for s, rd, k in rows if k]
    nov = [(s, rd) for s, rd, k in rows if not k]
    return {
        "known_n": len(kn),
        "known_correct": sum(rd.rank == s.rank for s, rd in kn),
        "known_wrong": sum(rd.rank is not None and rd.rank != s.rank for s, rd in kn),
        "known_unknown": sum(rd.rank is None for s, rd in kn),
        "novel_n": len(nov),
        "novel_rejected": sum(rd.rank is None for s, rd in nov),
        "novel_misread": sum(rd.rank is not None for s, rd in nov),
    }


def leave_one_hand_out(samples, min_score=0.85, min_margin=0.08):
    libs = {h: build_library(samples, exclude_hand=h) for h in {s.hand for s in samples}}
    return _score_readings(samples, lambda s: libs[s.hand], min_score, min_margin)


def leave_one_rank_out(samples, min_score=0.85, min_margin=0.08):
    libs = {r: build_library(samples, exclude_rank=r) for r in {s.rank for s in samples}}
    return _score_readings(samples, lambda s: libs[s.rank], min_score, min_margin)


# ---------------------------------------------------------------- 劣化掃描
def degrade(canvas: np.ndarray, factor: float = 1.0, jpeg_q: Optional[int] = None,
            blur: float = 0.0) -> np.ndarray:
    h, w = canvas.shape[:2]
    out = canvas
    if factor < 1.0:
        small = cv2.resize(out, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
        out = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if blur > 0:
        out = cv2.GaussianBlur(out, (0, 0), blur)
    if jpeg_q:
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, jpeg_q])
        out = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    return out


def degradation_sweep(frames, ann, samples, settings, min_score=0.85, min_margin=0.08,
                      canvas_fn=canvas_of):
    """模板取自「其他手牌」的原始（未劣化）畫面，輸入畫面套用劣化後分類，含完整切牌管線。
    回傳 [(label, summary_dict, Counter{(真點數, 讀數或 None): 次數})]。"""
    libs = {h: build_library(samples, exclude_hand=h) for h in ann}
    out = []
    for label, kw in settings:
        conf, layout_fail, suit_ok, total = Counter(), 0, 0, 0
        known = Counter()
        for name, meta in ann.items():
            canvas = degrade(canvas_fn(frames[name]), **kw)
            lay = find_cards(canvas)
            total += len(meta["cards"])
            if not lay.ok or len(lay.cards) != len(meta["cards"]):
                layout_fail += 1
                continue
            for c, lab in zip(lay.cards, meta["cards"]):
                r, sidx = parse(lab)
                card = c.crop(canvas)
                rd = read_rank(card, libs[name], min_score=min_score, min_margin=min_margin)
                conf[(r, rd.rank)] += 1
                suit_ok += read_suit(card).suit == sidx
                kind = "known" if r in libs[name].ex else "novel"
                if rd.rank is None:
                    known[kind + "_unknown"] += 1
                elif rd.rank == r:
                    known[kind + "_correct"] += 1
                else:
                    known[kind + "_wrong"] += 1
        out.append((label, {"cards": total, "layout_fail_hands": layout_fail,
                            "suit_correct": suit_ok, **known}, conf))
    return out


def pair_stats(conf: Counter, a: int, b: int) -> dict:
    g = lambda t, p: conf.get((t, p), 0)       # noqa: E731
    return {f"{RANK_NAMES[a]}->{RANK_NAMES[a]}": g(a, a), f"{RANK_NAMES[a]}->{RANK_NAMES[b]}": g(a, b),
            f"{RANK_NAMES[a]}->?": g(a, None), f"{RANK_NAMES[b]}->{RANK_NAMES[b]}": g(b, b),
            f"{RANK_NAMES[b]}->{RANK_NAMES[a]}": g(b, a), f"{RANK_NAMES[b]}->?": g(b, None)}


def pair_margin(samples, a: int, b: int) -> dict:
    """留一張牌：排除該牌自身字形，比較其對本點數與對方點數的最高相似度。
    margin = 同點數最高 - 對方點數最高；越大越安全。"""
    out = {}
    for x, y in ((a, b), (b, a)):
        ms = []
        for i, s in enumerate(samples):
            if s.rank != x:
                continue
            own = [t.tl.ink for j, t in enumerate(samples) if t.rank == x and j != i] + \
                  [t.br.ink for t in samples if t.rank == x]
            oth = [t.tl.ink for t in samples if t.rank == y] + [t.br.ink for t in samples if t.rank == y]
            own = [e for e in own if e is not s.tl.ink and e is not s.br.ink]
            if not own or not oth:
                continue
            ms.append(max(ncc(s.tl.ink, e) for e in own) - max(ncc(s.tl.ink, e) for e in oth))
        out[f"{RANK_NAMES[x]} vs {RANK_NAMES[y]}"] = (min(ms), len(ms)) if ms else (None, 0)
    return out
