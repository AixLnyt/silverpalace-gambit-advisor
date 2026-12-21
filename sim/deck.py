import random

from brain.score import Card


def fresh_deck(rng: random.Random) -> list[Card]:
    d = [Card(r, s) for s in range(4) for r in range(1, 14)]
    rng.shuffle(d)
    return d


def draw(hand, deck, n, rng, events=None):
    for _ in range(n):
        if not deck:
            held = {(c.rank, c.suit) for c in hand}
            deck.extend(c for c in fresh_deck(rng)
                        if (c.rank, c.suit) not in held)
            if events is not None:
                events.append("deck_exhausted")
        hand.append(deck.pop())


def assert_consistent(hand, rules):
    if rules["variants"]["deck_allows_duplicates"]:
        return
    keys = [(c.rank, c.suit) for c in hand]
    assert len(keys) == len(set(keys)), f"duplicate in hand: {keys}"
