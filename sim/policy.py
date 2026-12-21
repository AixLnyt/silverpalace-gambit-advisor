from sim.plays import enumerate_plays


def random_play(hand, deck, target, plays, discards, total, rng, rules=None):
    n = rng.randint(1, min(5, len(hand)))
    return ("play", rng.sample(range(len(hand)), n))


def greedy(hand, deck, target, plays, discards, total, rng, rules=None):
    best = enumerate_plays(hand, rules, top_k=1)[0]
    if best[0] * plays < target - total and discards > 0:
        keep = set(best[2])
        drop = [i for i in range(len(hand)) if i not in keep][:5]
        if drop:
            return ("discard", drop)
    return ("play", list(best[2]))
