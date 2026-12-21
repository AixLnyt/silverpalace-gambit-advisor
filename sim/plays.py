"""sim 使用候選資料，直接呼叫 brain.score.score，不經 brain.decision 閘門。"""
from itertools import combinations

from brain.score import detect_hand, score


def enumerate_plays(hand, rules, top_k=40):
    cands = []
    for n in range(1, rules["limits"]["max_play_cards"] + 1):
        for combo in combinations(range(len(hand)), n):
            played = [hand[i] for i in combo]
            ht, sc = detect_hand(played, rules)
            cands.append((score(played, sc, ht, 1, [], rules).total, ht, combo))
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[:top_k]
