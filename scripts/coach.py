#!/usr/bin/env python3
"""skill-coach entry point.

    coach.py hook        called by Claude Code (JSON on stdin)
    coach.py inventory   everything installed, with duplicates
    coach.py list        the skill list and rules (backup for when the hook doesn't run)
    coach.py profile     what you actually use, per plugin
    coach.py pick TEXT   try the text router from a terminal

The hook never blocks a prompt: on any error it prints nothing and exits 0.
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PLUGIN = "skill-coach"
HOOK_LIMIT = 9500  # Claude Code caps injected context at 10,000 characters
COMMAND = re.compile(r"^\s*/(%s:)?(use|on|off|inventory|profile)(?![\w:/-])[ \t]*(.*)$" % PLUGIN, re.S)
TAGGED = re.compile(r"<command-name>\s*/?([^<\s]+)\s*</command-name>")
TAGGED_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
MAX_REPEATS = 2


# ---------- state ----------

def data_dir():
    d = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not d:
        base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        d = os.path.join(base, "plugins", "data", PLUGIN)
    return d


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def session_file(session_id):
    return os.path.join(data_dir(), "sessions", re.sub(r"[^\w-]", "_", session_id or "none")[:80] + ".json")


def always_file():
    return os.path.join(data_dir(), "always.json")


def forced():
    return os.environ.get("SKILL_COACH", "").lower()  # "on" or "off", used by bench/live.py


def is_active(state):
    if forced() in ("on", "off"):
        return forced() == "on"
    if "active" in state:
        return bool(state["active"])
    return os.path.exists(always_file())


def clean_old_sessions():
    folder = os.path.join(data_dir(), "sessions")
    try:
        for name in os.listdir(folder):
            p = os.path.join(folder, name)
            if time.time() - os.path.getmtime(p) > 7 * 86400:
                os.remove(p)
    except OSError:
        pass


# ---------- index ----------

def load_index(project):
    import hashlib
    import library
    import router
    from version import VERSION
    key = hashlib.sha256(os.path.abspath(project).encode()).hexdigest()[:16]
    path = os.path.join(data_dir(), "index", key + ".json")
    mark = VERSION + library.fingerprint(project)
    cached = read_json(path)
    if cached.get("fingerprint") == mark:
        return cached["index"]
    index = router.build(library.scan(project))
    try:
        write_json(path, {"fingerprint": mark, "index": index})
    except OSError:
        pass  # read-only disk: just rebuild next time
    return index


def recent_user_text(transcript_path, turns=3):
    """The last few things the user typed. Reads only the tail of the transcript."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return ""
    found = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
            continue
        content = row.get("message", {}).get("content") if isinstance(row.get("message"), dict) else None
        if isinstance(content, list):
            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        if isinstance(content, str) and content.strip() and not content.lstrip().startswith("<"):
            found.append(content.strip()[:1500])
            if len(found) >= turns:
                break
    return "\n".join(reversed(found))


# ---------- text for Claude ----------

def shorten(text, limit):
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0] + "…"


def visible(index):
    """Skills and commands worth showing: no translations, no exact copies."""
    seen, out = set(), []
    for it in index["items"]:
        if it["kind"] == "agent" or it.get("translation_of") or it["hash"] in seen or it["disabled_by"] == "managed":
            continue
        seen.add(it["hash"])
        out.append(it)
    return out


def tag(it):
    return "" if it["model_can_start"] else " [only the user can start this: /%s]" % it["name"]


def catalogue(index, budget, ranked=()):
    """Every active skill in at most `budget` characters, grouped by plugin.

    Space left by short descriptions goes to long ones. If even the names don't fit,
    the skills ranked lowest for this task are dropped first, and the text says so.
    """
    items = [it for it in visible(index) if it["state"] == "on"]
    if not items:
        return "(none found)"
    order = {n: i for i, n in enumerate(ranked)}

    def head(plugin):
        return "%s (full names start with %s:)" % (plugin, plugin) if plugin else "No plugin (use the name as is)"

    def base(it):
        return len("- %s%s\n" % (it["short"], tag(it))) + 2

    kept, used, plugins = [], 60, set()
    for it in sorted(items, key=lambda i: order.get(i["name"], len(order))):
        cost = base(it) + (0 if it["plugin"] in plugins else len(head(it["plugin"])) + 1)
        if used + cost > budget:
            continue
        used += cost
        plugins.add(it["plugin"])
        kept.append(it)
    if not kept:
        return "(list too long to show)"

    left, share = budget - used, {}
    pending = sorted(kept, key=lambda i: len(i["description"]))
    for n, it in enumerate(pending):
        width = min(len(it["description"]), left // (len(pending) - n), 220)
        share[it["name"]] = width
        left -= width
    groups = {}
    for it in kept:
        groups.setdefault(it["plugin"] or "", []).append(it)
    lines = []
    for plugin, group in groups.items():
        lines.append(head(plugin))
        for it in group:
            desc = shorten(it["description"], share[it["name"]]) if share[it["name"]] >= 20 else ""
            lines.append("- %s%s%s" % (it["short"], tag(it), ": " + desc if desc else ""))
    if len(kept) < len(items):
        lines.append("(%d more skills not shown)" % (len(items) - len(kept)))
    return "\n".join(lines)


def off_matches(index, text, context):
    import router
    picks = router.pick(index, text, context, limit=8)
    return [it for it, _, _ in picks if it["state"] == "off"][:3]


RULES = """How to choose:
1. Judge by meaning, not by shared words. "Every page feels cramped" can mean a design-review skill even though it never says "design" or "review".
2. Use at most 3 skills, usually 1. If two do the same job, take the more specific one.
3. Load each chosen skill with the Skill tool BEFORE starting the work, then follow it.
4. If the best fit is marked "only the user can start this", don't imitate it: give the user the exact command to type.
5. If nothing really fits, say so in one line and do the task normally. A wrong skill is worse than none.
The list below can miss some: also consider any other skills you can already see."""


def use_text(index, task, context):
    import router
    what = "the task below" if task else "the task the user has been discussing in this conversation"
    query = task or context
    parts = ["[skill-coach] The user asked you to pick the right installed skills for %s and use them." % what, RULES,
             "Start your reply with one short line per chosen skill: its name, what it does, and why it fits, so the user learns what they have."]
    top = [it for it, _, _ in router.pick(index, query, context if task else "") if it["state"] == "on"]
    if top:
        parts.append("Closest text matches (a hint only, often incomplete):\n" + "\n".join(
            "- %s%s: %s" % (it["name"], tag(it), shorten(it["description"], 260)) for it in top))
    off = off_matches(index, query, context if task else "")
    if off:
        parts.append("Installed but turned OFF. Mention one only if it fits clearly better; the user decides whether to turn it on:\n" + "\n".join(
            "- %s: %s (turn on: %s)" % (it["name"], shorten(it["description"], 120), enable_hint(it)) for it in off))
    head = "\n\n".join(parts)
    return head + "\n\nInstalled skills:\n" + catalogue(
        index, HOOK_LIMIT - len(head) - 40, [index["items"][i]["name"] for _, _, i in router.rank(index, query)])


def on_text(index):
    head = "[skill-coach] Coaching is ON for this session. Before each new task, check the list below. " + RULES + \
        "\nWhen you use one, name it in a few words. Don't mention this list when nothing fits.\n\nInstalled skills:\n"
    return head + catalogue(index, HOOK_LIMIT - len(head))


def enable_hint(it):
    if it["plugin_id"]:
        return "`claude plugin enable %s`, then /reload-plugins" % it["plugin_id"]
    return "/skills, then select %s" % it["name"]


# ---------- hook ----------

def parse_command(prompt, project):
    """Return (verb, arguments) when the prompt starts one of our commands, else None.

    The terminal sends "/skill-coach:use ..."; the Claude app shows and may send "/use ...".
    The short form is ours only if nothing else installed has that name.
    """
    named = TAGGED.search(prompt[:2000])
    if named:
        args = TAGGED_ARGS.search(prompt)
        prompt = "/%s %s" % (named.group(1), args.group(1) if args else "")
    m = COMMAND.match(prompt)
    if not m:
        return None
    prefix, verb, args = m.groups()
    if not prefix and any(it["short"] == verb and it["kind"] != "agent" for it in load_index(project)["items"]):
        return None
    return verb, args.strip()


def emit(event, context=None, message=None):
    out = {}
    if context:
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": context[:9990]}
    if message:
        out["systemMessage"] = message
    if out:
        sys.stdout.write(json.dumps(out))


def hook():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    event = data.get("hook_event_name", "")
    project = data.get("cwd") or os.getcwd()
    sid = data.get("session_id", "")
    path = session_file(sid)
    state = read_json(path)

    if event == "SessionStart":  # after compaction the list is gone from context: put it back
        if is_active(state) and data.get("source") == "compact":
            emit(event, on_text(load_index(project)))
        return
    if event != "UserPromptSubmit":
        return

    prompt = data.get("prompt") or ""
    command = parse_command(prompt, project)
    if command:
        verb, args = command
        if verb == "on":
            if args.lower() == "always":
                write_json(always_file(), {"since": int(time.time())})
            clean_old_sessions()
            write_json(path, {"active": True, "listed": True, "suggested": {}})
            index = load_index(project)
            emit(event, on_text(index), "skill-coach is on: %d skills ready" % len([i for i in visible(index) if i["state"] == "on"]))
        elif verb == "off":
            try:
                os.remove(always_file())
            except OSError:
                pass
            write_json(path, {"active": False})
            emit(event, "[skill-coach] Coaching is now OFF. Ignore the earlier skill-coach list and rules.", "skill-coach is off")
        elif verb == "use":
            emit(event, use_text(load_index(project), args, recent_user_text(data.get("transcript_path"))))
        return

    if not is_active(state) or prompt.lstrip().startswith("/"):
        return

    import router
    index = load_index(project)
    context = []
    if not state.get("listed"):  # "always" mode: first prompt of a new session
        context.append(on_text(index))
        state["listed"] = True
    counts = state.setdefault("suggested", {})
    tired = [n for n, c in counts.items() if c >= MAX_REPEATS]
    picks = [it for it, _, _ in router.pick(index, prompt, recent_user_text(data.get("transcript_path")), skip=tired) if it["state"] == "on"]
    if picks:
        for it in picks:
            counts[it["name"]] = counts.get(it["name"], 0) + 1
        hint = "[skill-coach] Likely useful for this message: %s. Load what truly fits with the Skill tool first; ignore the rest." % ", ".join(
            it["name"] + tag(it) for it in picks)
        context.append(hint)
    state["active"] = True
    write_json(path, state)
    text = "\n\n".join(context)
    if len(text) > 9990:
        text = context[0]
    emit(event, text, "skill-coach suggests: " + ", ".join(it["name"] for it in picks) if picks else None)


# ---------- reports ----------

def overlaps(index, threshold=0.42):
    """Pairs whose name+description are close enough to confuse Claude."""
    import math
    import router
    items = [it for it in visible(index) if it["state"] == "on"]
    vecs, df = [], {}
    for it in items:
        ts = set(router.tokens(it["short"].replace("-", " ") + " " + it["description"]))
        vecs.append(ts)
        for t in ts:
            df[t] = df.get(t, 0) + 1
    n = len(items)
    w = {t: math.log(1 + n / d) for t, d in df.items()}
    norm = [math.sqrt(sum(w[t] ** 2 for t in v)) or 1 for v in vecs]
    pairs = []
    for a in range(n):
        for b in range(a + 1, n):
            s = sum(w[t] ** 2 for t in vecs[a] & vecs[b]) / (norm[a] * norm[b])
            if s >= threshold:
                pairs.append((s, items[a]["name"], items[b]["name"]))
    return sorted(pairs, reverse=True)[:12]


def inventory(project):
    import library
    index = load_index(project)
    items = index["items"]
    groups = {}
    for it in items:
        groups.setdefault(it["plugin_id"] or "your own skills (no plugin)", []).append(it)
    on = [i for i in items if i["state"] == "on"]
    kinds = lambda k: sum(1 for i in on if i["kind"] == k)
    print("# Installed: %d skills, %d commands, %d agents (%d turned off)\n" % (kinds("skill"), kinds("command"), kinds("agent"), len(items) - len(on)))
    for pid in sorted(groups, key=lambda g: -len(groups[g])):
        g = groups[pid]
        print("## %s%s" % (pid, " (OFF)" if all(i["state"] == "off" for i in g) else ""))
        hidden = 0
        for it in g:
            if it.get("translation_of"):
                hidden += 1
            elif it["kind"] != "agent":
                print("- /%s%s: %s" % (it["name"], "" if it["model_can_start"] else " [only you can start it]", shorten(it["description"], 110) or "(no description)"))
        agents = [i["short"] for i in g if i["kind"] == "agent"]
        if agents:
            print("- agents: " + ", ".join(agents))
        if hidden:
            print("- plus %d translated copies" % hidden)
        print()
    by_hash = {}
    for it in on:
        if it["kind"] != "agent" and it["body_len"] > 200:
            by_hash.setdefault(it["hash"], []).append(it["name"])
    same = [v for v in by_hash.values() if len(v) > 1]
    print("## Clutter")
    for v in same:
        print("- identical copies: " + " = ".join(v))
    for _, a, b in overlaps(index):
        print("- similar descriptions: %s / %s" % (a, b))
    tr = sum(1 for i in on if i.get("translation_of"))
    if tr:
        print("- %d translated copies" % tr)
    if not same and not tr and not overlaps(index):
        print("- none found")
    servers = library.mcp_servers(project)
    print("\n## MCP servers on this computer\n" + ("\n".join("- %s (%s)" % kv for kv in sorted(servers.items())) or "- none found"))
    print("\nConnectors added in your claude.ai account are not stored on disk, so they are not listed here.")


def usage(days=30):
    """Count skill starts in local transcripts. Returns ({name: {project_folder: count}}, files read)."""
    import glob
    import library
    root = os.path.join(library.config_dir(), "projects")
    counts, files, since = {}, 0, time.time() - days * 86400
    for p in glob.glob(os.path.join(glob.escape(root), "*", "*.jsonl")):
        try:
            if os.path.getmtime(p) < since:
                continue
            files += 1
            folder = os.path.basename(os.path.dirname(p))
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    names = []
                    if '"Skill"' in line:
                        try:
                            content = json.loads(line).get("message", {}).get("content", [])
                            names = [b["input"].get("skill", "") for b in content
                                     if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Skill" and isinstance(b.get("input"), dict)]
                        except (ValueError, AttributeError, KeyError):
                            pass
                    elif "<command-name>" in line and '"type":"user"' in line.replace(" ", ""):
                        names = re.findall(r"<command-name>/?([^<]+)</command-name>", line)[:1]
                    for n in names:
                        n = n.strip().lstrip("/")
                        c = counts.setdefault(n, {})
                        c[folder] = c.get(folder, 0) + 1
        except OSError:
            continue
    return counts, files


def profile(project, days=30):
    index = load_index(project)
    counts, files = usage(days)
    here = re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(project))
    print("# Use in the last %d days (%d local sessions read)\n" % (days, files))
    if files < 5:
        print("NOTE: too few sessions to judge. Don't recommend turning anything off on this evidence.\n")
    groups = {}
    for it in index["items"]:
        if it["state"] == "on" and it["plugin_id"]:
            groups.setdefault(it["plugin_id"], []).append(it)
    print("| plugin | skills | list cost (tokens, approx.) | starts, this project | starts, all projects |\n|---|---|---|---|---|")
    rows = []
    for pid, g in groups.items():
        cost = sum(len(i["name"]) + min(len(i["description"]), 1536) for i in g if i["model_can_start"]) // 4
        mine = sum(counts.get(i["name"], {}).get(here, 0) for i in g)
        total = sum(sum(counts.get(i["name"], {}).values()) for i in g)
        rows.append((mine, total, -cost, pid, len(g)))
    for mine, total, cost, pid, n in sorted(rows):
        print("| %s | %d | %d | %d | %d |" % (pid, n, -cost, mine, total))
    print("\nOnly skill and command starts are counted. A plugin can also work through hooks, agents or MCP servers,"
          " which don't show up here, so 0 starts does not prove it is unused.")
    print("\nTurn a plugin off for this project only:  claude plugin disable <plugin> --scope local")
    print("Turn it back on:                          claude plugin enable <plugin> --scope local")


def main(argv):
    verb = argv[0] if argv else "help"
    if verb == "hook":
        try:
            hook()
        except Exception as e:  # never get in the way of the user's prompt
            if os.environ.get("SKILL_COACH_DEBUG"):
                sys.stderr.write("skill-coach: %r\n" % e)
        return
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if verb == "inventory":
        inventory(os.getcwd())
    elif verb == "profile":
        profile(os.getcwd())
    elif verb == "list":
        print("[skill-coach] " + RULES + "\nTell the user in one short line per chosen skill what it does and why it fits.\n\nInstalled skills:\n"
              + catalogue(load_index(os.getcwd()), 18000))
    elif verb == "pick":
        import router
        picks = router.pick(load_index(os.getcwd()), " ".join(argv[1:]))
        for it, score, cov in picks:
            print("%-45s score %.1f  coverage %.0f%%" % (it["name"], score, cov * 100))
        if not picks:
            print("(no confident text match)")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
