#!/usr/bin/env python3
"""Does the coach help Claude itself? Runs real Claude Code sessions, so it USES YOUR PLAN OR API CREDIT.

    python3 bench/live.py --kind indirect --split test --modes off,use    # the question that matters
    python3 bench/live.py --limit 12                                      # a quick mix of all kinds

Modes: off (Claude alone), on (coaching on), use (/skill-coach:use <prompt>).
Each session works in a copy of bench/sample-project and stops once a skill has really
loaded, or after 4 turns. Tools that change files or run commands are blocked.
Claude's replies are saved in bench/live-results.json, so you can see why no skill was used.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import library  # noqa: E402

ACCOUNT = "anthropic-skills:"


def plain(name):
    """anthropic-skills:pdf and pdf are the same skill."""
    return name[len(ACCOUNT):] if name.startswith(ACCOUNT) else name


BLOCKED = "Bash,PowerShell,Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent,Task"


def blocks(row):
    content = (row.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def run(prompt, mode, model, cwd):
    """Return (first skill that loaded or None, reply text, finished properly)."""
    env = dict(os.environ, SKILL_COACH="on" if mode == "on" else "off")
    text = "/skill-coach:use " + prompt if mode == "use" else prompt
    cmd = ["claude", "-p", text, "--plugin-dir", ROOT, "--output-format", "stream-json", "--verbose", "--max-turns", "4",
           "--disallowedTools", BLOCKED, "--no-session-persistence"] + (["--model", model] if model else [])
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=env, cwd=cwd, text=True, encoding="utf-8")
    timer = threading.Timer(240, p.kill)
    timer.start()
    asked, reply, finished = {}, [], False
    try:
        for line in p.stdout:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type") == "result":
                finished = not row.get("is_error") or row.get("subtype") == "error_max_turns"
                if not finished:
                    print("  session failed:", str(row.get("result"))[:200])
            for b in blocks(row):
                if row.get("type") == "assistant" and b.get("type") == "text":
                    reply.append(b.get("text", ""))
                elif row.get("type") == "assistant" and b.get("type") == "tool_use" and b.get("name") == "Skill":
                    asked[b.get("id")] = (b.get("input") or {}).get("skill", "")
                elif row.get("type") == "user" and b.get("type") == "tool_result" and b.get("tool_use_id") in asked:
                    if b.get("is_error"):
                        reply.append("[skill failed to load: %s]" % asked[b["tool_use_id"]])
                    else:
                        return plain(asked[b["tool_use_id"]]), "\n".join(reply)[:1500], True
    finally:
        timer.cancel()
        p.kill()
        p.wait()
    return None, "\n".join(reply)[:1500], finished


def mix(cases, limit):
    """Take kinds in turn, so a small --limit is not all one kind."""
    queues = [[c for c in cases if c["kind"] == k] for k in ("indirect", "direct", "none")]
    out = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out[:limit]


def sample_project(tmp):
    cwd = os.path.join(tmp, "project")
    shutil.copytree(os.path.join(HERE, "sample-project"), cwd)
    git = ["git", "-c", "user.name=bench", "-c", "user.email=bench@example.com", "-c", "commit.gpgsign=false"]
    try:
        for a in (["init", "-q"], ["add", "."], ["commit", "-qm", "First version"]):
            subprocess.run(git + a, cwd=cwd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(os.path.join(cwd, "api", "auth.py"), "a", encoding="utf-8") as f:
            f.write("\n\ndef logout(token):\n    SESSIONS.pop(token, None)\n")
    except (OSError, subprocess.CalledProcessError):
        pass
    return cwd


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--kind", choices=["direct", "indirect", "none"])
    ap.add_argument("--split", choices=["dev", "test", "both"], default="both")
    ap.add_argument("--modes", default="off,on,use")
    ap.add_argument("--model")
    ap.add_argument("--yes", action="store_true", help="don't ask before starting")
    a = ap.parse_args()
    modes = [m for m in a.modes.split(",") if m in ("off", "on", "use")]
    with open(os.path.join(HERE, "cases.json"), encoding="utf-8") as f:
        data = json.load(f)
    cases = [c for s in (["dev", "test"] if a.split == "both" else [a.split]) for c in data[s] if not a.kind or c["kind"] == a.kind]
    names = {plain(i["name"]) for i in library.scan(os.getcwd()) if i["state"] == "on" and i["model_can_start"]}
    cases = [dict(c, expect=sorted({plain(e) for e in c["expect"]} & names)) for c in cases]
    cases = mix([c for c in cases if c["kind"] == "none" or c["expect"]], a.limit)
    if not a.yes and input("This starts %d Claude sessions on your account. Continue? [y/N] " % (len(cases) * len(modes))).lower() != "y":
        return
    score, rows = {}, []
    with tempfile.TemporaryDirectory() as tmp:
        cwd = sample_project(tmp)
        for c in cases:
            print("%-8s %s" % (c["kind"], c["prompt"]))
            row = dict(c, got={}, right={}, reply={})
            for m in modes:
                skill, reply, ok = run(c["prompt"], m, a.model, cwd)
                right = (skill is None if c["kind"] == "none" else skill in c["expect"]) if ok else None
                row["got"][m], row["right"][m], row["reply"][m] = skill, right, reply
                s = score.setdefault((c["kind"], m), [0, 0, 0])
                s[2 if right is None else 1] += 1
                s[0] += bool(right)
                print("    %-4s %-7s %s" % (m, {True: "right", False: "wrong", None: "FAILED"}[right], skill or "no skill"), flush=True)
            rows.append(row)
            with open(os.path.join(HERE, "live-results.json"), "w", encoding="utf-8") as f:
                json.dump(rows, f, indent=1, ensure_ascii=False)
    print("\n| kind | " + " | ".join(modes) + " |\n|---"+ "|---" * len(modes) + "|")
    for k in ("direct", "indirect", "none"):
        if (k, modes[0]) in score:
            print("| %s | %s |" % (k, " | ".join("%d/%d%s" % (score[k, m][0], score[k, m][1], " (%d failed)" % score[k, m][2] if score[k, m][2] else "") for m in modes)))
    if "off" in modes:
        for m in modes:
            if m != "off":
                pairs = [(r["right"]["off"], r["right"][m]) for r in rows]
                print("%s compared with off: %d fixed, %d made worse" % (m, pairs.count((False, True)), pairs.count((True, False))))
    print("\ndirect/indirect: the first skill that loaded was a right one. none: no skill loaded.")


if __name__ == "__main__":
    main()
