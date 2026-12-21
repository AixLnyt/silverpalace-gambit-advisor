"""比對兩份快照。--only-if 'EXPR'：EXPR 為真的差異視為預期，其餘列為 UNEXPECTED。
變數：spec ids rnd order tm un pips lvl pl dl traitor conspiracy"""
import collections
import json
import sys

a, b = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
expr = sys.argv[sys.argv.index("--only-if") + 1] if "--only-if" in sys.argv else "False"
assert a.keys() == b.keys(), "case sets differ"
by, unexpected, ex = collections.Counter(), [], []
for k in a:
    if a[k] == b[k]:
        continue
    spec, ids, rnd, order, tm, un, pips, lvl, pl, dl = k.split("|")
    idl = ids.split("+") if ids else []
    env = dict(spec=spec, ids=idl, rnd=rnd, order=order, tm=tm, un=un, pips=pips,
               lvl=lvl, pl=pl, dl=dl, traitor="traitor" in idl,
               conspiracy="conspiracy" in idl)
    by[(rnd, order, tm, env["traitor"], env["conspiracy"])] += 1
    if eval(expr, {}, env):
        if len(ex) < 4:
            ex.append((k, a[k], b[k]))
    else:
        unexpected.append((k, a[k], b[k]))
print(f"cases={len(a)} diffs={sum(by.values())} UNEXPECTED={len(unexpected)}")
for key, v in sorted(by.items()):
    print("  (round,order,traitor_mode,has_traitor,has_conspiracy)", key, v)
for e in ex:
    print("  e.g.", e)
for e in unexpected[:5]:
    print("  UNEXPECTED", e)
sys.exit(1 if unexpected else 0)
