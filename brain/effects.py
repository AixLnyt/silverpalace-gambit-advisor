def _match(when: dict, ctx: dict) -> bool:
    if not when:
        return True
    if "hand_in" in when and ctx["hand_type"] not in when["hand_in"]:
        return False
    if "scored_suit" in when and when["scored_suit"] not in ctx["scored_suits"]:
        return False
    if when.get("scored_person") and not ctx["scored_persons"]:
        return False
    if "scored_rank" in when and not ctx["scored_rank_counts"].get(when["scored_rank"], 0):
        return False
    if "unscored_eq" in when and ctx["unscored"] != when["unscored_eq"]:
        return False
    if "scored_eq" in when and ctx["scored_count"] != when["scored_eq"]:
        return False
    if "scored_unique_min" in when and (
        ctx["scored_count"] < when["scored_unique_min"]
        or len(ctx["scored_rank_counts"]) != ctx["scored_count"]
    ):
        return False
    if "played_same_suit_min" in when and (
        not ctx["played_suit_counts"]
        or max(ctx["played_suit_counts"].values()) < when["played_same_suit_min"]
    ):
        return False
    if "discards_left_min" in when and ctx["discards_left"] < when["discards_left_min"]:
        return False
    if "variant" in when:
        for k, v in when["variant"].items():
            if ctx["variants"].get(k) != v:
                return False
    if "plays_left_eq" in when and (ctx["plays_left"] is None
                                    or ctx["plays_left"] != when["plays_left_eq"]):
        return False
    return True


def _deltas(ef: dict, ctx: dict, n_inf: int):
    add_cw = ef.get("add_cw", 0)
    add_cw += ef.get("add_cw_per_unscored", 0) * ctx["unscored"]
    add_cw += ef.get("add_cw_per_discard_left", 0) * ctx["discards_left"]
    add_cw += ef.get("add_cw_per_scored_person", 0) * ctx["scored_persons"]
    add_cw += ef.get("add_cw_per_scored_card", 0) * ctx["scored_nonstone_count"]
    add_cw += ef.get("add_cw_per_hand_level", 0) * ctx["hand_level"]
    add_cw += ef.get("add_cw_per_scored_odd_card", 0) * ctx["scored_odd"]
    add_cr = ef.get("add_cr", 0)
    if ef.get("add_cr_per_hand_level_sum") and ctx["hand_level_sum"] is None:
        raise ValueError("total hand level is required")
    add_cr += ef.get("add_cr_per_hand_level_sum", 0) * (ctx["hand_level_sum"] or 0)
    add_cr += ef.get("add_cr_per_informant", 0) * n_inf
    add_cr += ef.get("add_cr_per_scored_person", 0) * ctx["scored_persons"]
    add_cr += ef.get("add_cr_per_scored_card", 0) * ctx["scored_nonstone_count"]
    suit = ef.get("when", {}).get("scored_suit")
    add_cr += (ef.get("add_cr_per_scored_suit_card", 0)
               * ctx["scored_suit_counts"].get(suit, 0))
    add_cr += ef.get("add_cr_per_scored_even_card", 0) * ctx["scored_even"]
    if "chance" in ef:
        c = ef["chance"]
        add_cw += c["p"] * c.get("add_cw", 0)
        add_cr += c["p"] * c.get("add_cr", 0)
    rank = ef.get("when", {}).get("scored_rank")
    mul_cr = ef.get("mul_cr", 1.0)
    mul_cr *= (ef.get("mul_cr_per_scored_rank", 1.0)
               ** ctx["scored_rank_counts"].get(rank, 0))
    return (add_cw, add_cr, ef.get("mul_cw", 1.0),
            mul_cr, ef.get("mul_total", 1.0))


def hand_size(base, informants):
    if base is None:
        return None
    return base + sum(ef.get("hand_size_bonus", 0)
                      for inf in informants for ef in inf.get("effects", []))


def apply(informants, ctx, acc, *, order="grouped", strict=False) -> None:
    for inf in informants:
        if not inf["effects"]:
            if strict:
                raise ValueError(f"unimplemented informant: {inf['id']}")
            acc["notes"].append(f"stub:{inf['id']}")
            continue
        for ef in inf["effects"]:
            if not _match(ef.get("when", {}), ctx):
                continue
            add_cw, add_cr, mul_cw, mul_cr, mul_total = _deltas(
                ef, ctx, len(informants))
            if order == "left_to_right":
                acc["chuanwen"] = (acc["chuanwen"] + add_cw) * mul_cw
                acc["credibility"] = (acc["credibility"] + add_cr) * mul_cr
            else:
                acc["add_cw"] += add_cw
                acc["add_cr"] += add_cr
                acc["mul_cw"] *= mul_cw
                acc["mul_cr"] *= mul_cr
            acc["mul_total"] *= mul_total
