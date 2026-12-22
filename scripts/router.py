"""Rank installed skills against a prompt. Offline, deterministic, standard library only.

BM25F over three fields (name, description, full text). A second check on the share
of the prompt that the skill explains decides whether to speak at all.
"""
import math
import re
from collections import Counter

FIELD_WEIGHT = {"name": 3.0, "description": 2.0, "body": 0.6}
FIELD_B = {"name": 0.3, "description": 0.5, "body": 0.75}
K1 = 1.2
SYNONYM_WEIGHT = 0.6
CONTEXT_WEIGHT = 0.25
MIN_CONFIDENCE = 2.0  # score x coverage; below this, stay silent
STRONG_SCORE = 6.0    # ...unless the text match is very strong
STRONG_COVERAGE = 0.2 # and at least this share of the prompt is in the name/description
KEEP_RATIO = 0.6      # drop candidates much weaker than the best one
MAX_SUGGESTIONS = 3
MIN_LIBRARY = 120     # rarity is judged as if at least this many skills exist, so the cut-off also works for small libraries

STOP = set("""a about after again all also always am an and any are as at back be because been before being
both but by can cannot can't could did do does doing done don't down each else even ever every few for from
get gets getting give go goes going good got had has have he help her here hey hi him his how i i'm if in into is
isn't it it's its just keep know last let let's like little lot make makes making many may maybe me mine more
most much must my need needs never new next no none not now of off oh ok okay on once one only or other our
out over own please put really right same say see she should show so some something still such take tell than thank
thanks that that's the their them then there these they thing things think this those through time to today
too try two under until up us use used using very want wants was way we well were what what's when where
which while who whole why will with without won't work works would yes yesterday yet you your
line lines great perfect sure continue lately later soon every actually many main idea long
claude skill skills user users asks ask says trigger triggers invoke""".split())

# Everyday words -> words skill authors tend to use. General by design: no skill names here.
SYNONYMS = {
    "folder": "codebase project directory", "repo": "codebase repository", "repository": "codebase",
    "project": "codebase", "codebase": "project repository", "unfamiliar": "onboard learn",
    "laptop": "computer", "pc": "computer", "mac": "computer", "slow": "speed laggy performance",
    "fan": "cpu computer", "loud": "fan", "storage": "disk space", "space": "disk", "ram": "memory",
    "bug": "debug solve error", "fixed": "solve", "solved": "solve", "already": "previous",
    "blind": "accessibility screen reader", "contrast": "accessibility", "readable": "accessibility contrast",
    "wcag": "accessibility", "port": "address process terminal", "terminal": "shell command",
    "scared": "risk", "break": "risk impact affected", "breaking": "risk impact affected", "broke": "risk impact affected",
    "changed": "diff change", "changes": "diff", "track": "progress plan", "steps": "plan", "roadmap": "plan",
    "tomorrow": "resume session", "chat": "session conversation", "pause": "resume handoff",
    "generic": "templated distinctive", "ugly": "design visual", "beautiful": "design visual",
    "website": "frontend web page ui", "site": "frontend web page ui", "landing": "frontend page ui",
    "interviewed": "interview research", "interviews": "interview research", "talked": "interview",
    "students": "user", "customers": "user", "feedback": "research review",
    "tools": "mcp", "tool": "mcp", "connect": "mcp server",
    "present": "presentation slides deck", "presentation": "slides deck pptx", "slides": "presentation deck pptx",
    "powerpoint": "pptx slides", "excel": "xlsx spreadsheet", "word": "docx document", "csv": "spreadsheet",
    "duplicate": "dedupe duplicated consolidate", "issues": "issue backlog triage",
    "explain": "explanation understand", "understand": "explain analyze",
    "colours": "tokens color design", "colors": "tokens color design", "spacing": "layout tokens",
    "developer": "engineering developer", "screen": "ui page design", "screens": "ui design",
    "button": "cta ui", "text": "copy", "wording": "copy microcopy", "message": "copy",
    "remember": "memory persistent", "forget": "memory persistent", "forgot": "memory",
    "notes": "note knowledge markdown", "chart": "visualization graph", "graph": "visualization chart",
    "scan": "scanned ocr", "scanned": "ocr scan", "cost": "usage tokens spend", "money": "cost",
    "tokens": "usage token", "inconsistent": "consistency system", "different": "inconsistency",
    "automate": "workflow", "repeat": "workflow recurring", "test": "testing", "tests": "testing",
    "deploy": "release deployment", "publish": "release", "pr": "pull request", "clip": "video", "shorts": "video short",
}

TOKEN = re.compile(r"[^\W_]+(?:'[a-z]+)?", re.U)


def stem(w):
    if len(w) <= 3 or not w.isascii():
        return w
    for suffix, repl in (("ies", "y"), ("ations", "ate"), ("ation", "ate"), ("izing", "ize"), ("sses", "ss")):
        if w.endswith(suffix) and len(w) > len(suffix) + 2:
            return w[: -len(suffix)] + repl
    if w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    elif w.endswith("ed") and len(w) > 4:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "lsz":
        w = w[:-1]
    if w.endswith("e") and len(w) > 4:
        w = w[:-1]
    return w


def words(text):
    return [w for w in (m.group(0).lower() for m in TOKEN.finditer(text)) if w not in STOP and (len(w) > 1 or not w.isascii())]


def tokens(text):
    return [stem(w) for w in words(text)]


def build(items):
    """Turn scanned items into a compact, JSON-friendly index."""
    postings, lengths, meta = {}, [], []
    for i, it in enumerate(items):
        fields = {
            "name": tokens(re.sub(r"[-_:]", " ", it["short"])),
            "description": tokens(it["description"]),
            "body": tokens(it["body"]),
        }
        lengths.append([len(fields[f]) for f in FIELD_WEIGHT])
        counts = [Counter(fields[f]) for f in FIELD_WEIGHT]
        for t in set().union(*counts):
            postings.setdefault(t, []).append([i] + [c[t] for c in counts])
        meta.append({k: v for k, v in it.items() if k != "body"})
    n = max(1, len(items))
    avg = [max(1.0, sum(l[f] for l in lengths) / n) for f in range(3)]
    return {"items": meta, "postings": postings, "lengths": lengths, "avg": avg}


def query_terms(prompt, context=""):
    """Weighted terms: the user's own words, then synonyms, then recent conversation."""
    own = {}
    q = {}
    for w in words(prompt):
        s = stem(w)
        own[s] = 1.0
        q[s] = 1.0
    for w in words(prompt):
        for syn in SYNONYMS.get(w, "").split():
            q.setdefault(stem(syn), SYNONYM_WEIGHT)
    if own:
        for s in tokens(context)[-60:]:
            q.setdefault(s, CONTEXT_WEIGHT)
    return own, q


def rank(index, prompt, context="", body=True):
    own, q = query_terms(prompt, context)
    if not own:
        return []  # "yes do it", "thanks": nothing to route on
    n = len(index["items"])
    weights = list(FIELD_WEIGHT.values())
    bs = list(FIELD_B.values())
    if not body:
        weights[2] = 0.0
    scores = [0.0] * n
    explained = [0.0] * n
    total = 0.0

    size = max(n, MIN_LIBRARY)

    def idf(t):
        df = len(index["postings"].get(t, ()))
        return math.log(1 + (size - df + 0.5) / (df + 0.5))

    # Coverage: how much of what the user said shows up in the name or description,
    # directly or through a synonym. Unknown words count against it.
    groups = []
    seen = set()
    for w in words(prompt):
        s = stem(w)
        if s not in seen:
            seen.add(s)
            groups.append([(s, 1.0)] + [(stem(x), SYNONYM_WEIGHT) for x in SYNONYMS.get(w, "").split()])
    for group in groups:
        gw = min(idf(group[0][0]), 4.0)
        total += gw
        best = {}
        for t, w in group:
            for p in index["postings"].get(t, ()):
                if p[1] or p[2]:
                    best[p[0]] = max(best.get(p[0], 0.0), w)
        for i, w in best.items():
            explained[i] += gw * w

    for t, qw in q.items():
        plist = index["postings"].get(t)
        if not plist:
            continue
        w_idf = idf(t)
        for p in plist:
            i, tf = p[0], 0.0
            for f in range(3):
                if p[1 + f]:
                    norm = 1 - bs[f] + bs[f] * index["lengths"][i][f] / index["avg"][f]
                    tf += weights[f] * p[1 + f] / norm
            scores[i] += qw * w_idf * tf / (K1 + tf)

    out = []
    for i in range(n):
        if scores[i] > 0:
            out.append((scores[i], explained[i] / total if total else 0.0, i))
    out.sort(key=lambda r: (-r[0], index["items"][r[2]]["name"]))
    return out


def confident(score, coverage):
    return score * coverage >= MIN_CONFIDENCE or (score >= STRONG_SCORE and coverage >= STRONG_COVERAGE)


def pick(index, prompt, context="", limit=MAX_SUGGESTIONS, strict=True, body=True, skip=()):
    """Return up to `limit` (item, score, coverage). Empty means: say nothing."""
    chosen, seen_hash, top = [], set(), None
    for score, coverage, i in rank(index, prompt, context, body):
        it = index["items"][i]
        if it["kind"] == "agent" or it.get("translation_of") or it["name"] in skip:
            continue
        if it["disabled_by"] == "managed":
            continue  # an administrator turned it off: never suggest it
        if strict and not confident(score, coverage):
            continue
        if top is None:
            top = score
        if score < top * KEEP_RATIO or len(chosen) >= limit:
            break
        if it["hash"] in seen_hash:
            continue
        seen_hash.add(it["hash"])
        chosen.append((it, score, coverage))
    return chosen
