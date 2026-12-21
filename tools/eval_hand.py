"""手牌視覺評估。用法：
  python -m tools.eval_hand --samples DIR [--ann data/vision/annotations_v2.json] [--out reports/eval_hand.md]
DIR 內放原始整幀（標註所列檔名）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2

from core.vision import evaluate as E
from core.vision.rank import RANK_NAMES

SETTINGS = [("nominal", {}),
            ("x0.75", {"factor": 0.75}), ("x0.5", {"factor": 0.5}),
            ("x0.35", {"factor": 0.35}), ("x0.25", {"factor": 0.25}),
            ("jpeg50", {"jpeg_q": 50}), ("jpeg25", {"jpeg_q": 25}),
            ("blur1.5", {"blur": 1.5}), ("x0.5+jpeg50", {"factor": 0.5, "jpeg_q": 50})]


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")      # Windows cp950 主控台
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--ann", default="data/vision/annotations_v2.json")
    ap.add_argument("--out", default="reports/eval_hand.md")
    ap.add_argument("--min-score", type=float, default=0.85)
    ap.add_argument("--min-margin", type=float, default=0.08)
    a = ap.parse_args(argv)
    ann = json.loads(Path(a.ann).read_text(encoding="utf-8"))["hands"]
    frames = {n: cv2.imread(str(Path(a.samples) / n), cv2.IMREAD_COLOR) for n in ann}
    missing = [n for n, f in frames.items() if f is None]
    if missing:
        raise SystemExit(f"missing frames: {missing}")
    samples = E.collect(frames, ann)
    L = [f"# 手牌視覺評估\n\n樣本：{len(ann)} 手、{len(samples)} 張牌；標註 `{a.ann}`；"
         f"門檻 min_score={a.min_score} min_margin={a.min_margin}\n"]
    lf = E.label_free_check(samples)
    L += ["## 1. 標註自洽性（不使用標註分群）\n",
          f"- 分群數 {lf['clusters']}，標註的點數種類 {lf['ranks_labelled']}；混雜群 {lf['impure_clusters']}；被拆開的點數 {lf['split_ranks']}",
          f"- 同點數字形相似度最小 {lf['same_rank_min']:.3f}；異點數最大 {lf['diff_rank_max']:.3f}",
          f"- 左上字形 vs 同牌右下轉正字形，最小 {lf['tl_vs_own_br_min']:.3f}\n"]
    cnt = {}
    for s in samples:
        cnt.setdefault(s.rank, set()).add(s.hand)
    L.append("## 2. 資料覆蓋\n")
    L.append("| 點數 | 張數 | 出現手牌數 |\n|---|---:|---:|")
    for r in range(1, 14):
        n = sum(s.rank == r for s in samples)
        L.append(f"| {RANK_NAMES[r]} | {n} | {len(cnt.get(r, ()))} |")
    miss = [RANK_NAMES[r] for r in range(1, 14) if r not in cnt]
    L.append(f"\n**完全沒有樣本的點數：{miss}**；只出現在單一手牌（留一手牌時視為未見）：{[RANK_NAMES[r] for r, h in cnt.items() if len(h) == 1]}\n")
    conf, rows = E.leave_one_hand_out(samples, a.min_score, a.min_margin)
    sm = E.summarize(rows)
    L += ["## 3. 留一手牌交叉驗證\n",
          f"- 已見點數：{sm['known_correct']}/{sm['known_n']} 正確，錯讀 {sm['known_wrong']}，unknown {sm['known_unknown']}",
          f"- 未見點數（該手牌以外沒有樣本）：{sm['novel_rejected']}/{sm['novel_n']} 被拒絕為 unknown，**誤讀 {sm['novel_misread']}**\n"]
    wrong = [(s.hand, s.index, RANK_NAMES[s.rank], RANK_NAMES.get(rd.rank), rd.status) for s, rd, k in rows if k and rd.rank != s.rank]
    L.append(f"已見點數的非正確讀數：{wrong or '無'}\n")
    conf2, rows2 = E.leave_one_rank_out(samples, a.min_score, a.min_margin)
    sm2 = E.summarize(rows2)
    L += ["## 4. 留一點數：未見點數是否被拒絕\n",
          f"- {sm2['novel_rejected']}/{sm2['novel_n']} 被拒絕，**誤讀 {sm2['novel_misread']}**\n"]
    mis = [(s.hand, s.index, RANK_NAMES[s.rank], RANK_NAMES.get(rd.rank), round(rd.tl.score, 3) if rd.tl else None)
           for s, rd, k in rows2 if not k and rd.rank is not None]
    L.append(f"被誤讀的未見點數：{mis or '無'}\n")
    L += ["## 5. 易混淆組\n"]
    PAIRS = [(6, 9), (10, 11), (7, 8)]
    L += ["### 5a. 字形相似度餘裕（留一張牌；margin = 對本點數最高相似度 − 對方點數最高相似度）\n",
          "| 組別 | 方向 | 最小 margin | 張數 |", "|---|---|---:|---:|"]
    for a_, b_ in PAIRS:
        for k, (m, n) in E.pair_margin(samples, a_, b_).items():
            L.append(f"| {RANK_NAMES[a_]}/{RANK_NAMES[b_]} | {k} | {m:.3f} | {n} |" if m is not None else f"| {RANK_NAMES[a_]}/{RANK_NAMES[b_]} | {k} | n/a | 0 |")
    L.append("")
    sweep = E.degradation_sweep(frames, ann, samples, SETTINGS, a.min_score, a.min_margin)
    L += ["## 6. 解析度／壓縮劣化\n",
          "模板取自**其他手牌**的未劣化畫面；輸入套用劣化後走完整管線（含切牌）。\n",
          "| 條件 | 牌數 | 已見·正確 | 已見·錯讀 | 已見·unknown | 未見·拒絕 | 未見·誤讀 | 切牌失敗手數 | 花色正確 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label, r, _ in sweep:
        L.append(f"| {label} | {r['cards']} | {r.get('known_correct',0)} | {r.get('known_wrong',0)} | {r.get('known_unknown',0)} | {r.get('novel_unknown',0)} | {r.get('novel_correct',0)+r.get('novel_wrong',0)} | {r['layout_fail_hands']} | {r['suit_correct']} |")
    L += ["\n### 6a. 易混淆組的實際讀數（各劣化條件；x→y 表示真點數 x 被讀成 y，? 表示 unknown）\n",
          "| 條件 | " + " | ".join(f"{RANK_NAMES[a_]}/{RANK_NAMES[b_]}" for a_, b_ in PAIRS) + " |", "|---|" + "---|" * len(PAIRS)]
    for label, r, conf in sweep:
        cells = []
        for a_, b_ in PAIRS:
            ps = E.pair_stats(conf, a_, b_)
            cells.append(", ".join(f"{k}:{v}" for k, v in ps.items() if v))
        L.append(f"| {label} | " + " | ".join(cells) + " |")
    L.append("\n> 未見點數（目前樣本只有 3、Q 完全沒有；2、5、7 在留一手牌時視為未見）的拒絕仰賴 min_score；已知最像的異點數相似度 0.818，與預設門檻 0.85 的餘裕僅 0.03。")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
