#!/usr/bin/env python3
"""Measure the router on YOUR installed skills. No model calls, nothing leaves your machine.

    python3 bench/run.py            # both splits
    python3 bench/run.py --misses   # also show what it got wrong
"""
import argparse, json, os, statistics, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import library, router  # noqa: E402


def evaluate(index, cases, installed, misses=False, **kw):
    res = {k: {"n": 0, "top1": 0, "top3": 0, "silent": 0} for k in ("direct", "indirect", "none")}
    skipped, times = 0, []
    for c in cases:
        expect = [e for e in c["expect"] if e in installed]
        if c["kind"] != "none" and not expect:
            skipped += 1
            continue
        t = time.perf_counter()
        got = [it["name"] for it, _, _ in router.pick(index, c["prompt"], **kw)]
        times.append((time.perf_counter() - t) * 1000)
        r = res[c["kind"]]
        r["n"] += 1
        r["silent"] += not got
        r["top1"] += bool(got and got[0] in expect)
        r["top3"] += any(g in expect for g in got)
        bad = bool(got) if c["kind"] == "none" else not any(g in expect for g in got)
        if misses and bad:
            print("  MISS [%s] %s\n       got %s, wanted %s" % (c["kind"], c["prompt"], got or "silence", expect or "silence"))
    return res, skipped, times


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--misses", action="store_true")
    ap.add_argument("--split", choices=["dev", "test"])
    a = ap.parse_args()
    cases = json.load(open(os.path.join(HERE, "cases.json"), encoding="utf-8"))
    items = library.scan(os.getcwd())
    index = router.build(items)
    installed = {it["name"] for it in items}
    print("%d skills, commands and agents found" % len(items))
    for split in ([a.split] if a.split else ["dev", "test"]):
        for label, kw in (("name+description only", {"body": False}), ("full text (default)", {})):
            res, skipped, times = evaluate(index, cases[split], installed, a.misses and not kw, **kw)
            d, i, z = res["direct"], res["indirect"], res["none"]
            print("%-4s | %-21s | direct top3 %d/%d | indirect top1 %d/%d, top3 %d/%d | stayed silent %d/%d | skipped %d | median %.1f ms" % (
                split, label, d["top3"], d["n"], i["top1"], i["n"], i["top3"], i["n"], z["silent"], z["n"], skipped, statistics.median(times)))


if __name__ == "__main__":
    main()
