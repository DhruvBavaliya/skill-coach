"""Find every skill, command and agent Claude Code can see on this machine.

Standard library only. Read-only: nothing here changes settings or plugins.
"""
import glob
import hashlib
import json
import os
import re
import sys

SETTINGS_ORDER = ("user", "project", "local", "managed")  # lowest to highest precedence
SYNCED_PREFIX = "anthropic-skills"
LANG_SUFFIX = re.compile(r"[-_](ar|de|es|fr|hi|it|ja|ko|pt|ru|tr|vi|zh|zht|zh-cn|zh-tw|pt-br)$", re.I)


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def managed_settings_path():
    if sys.platform == "darwin":
        return "/Library/Application Support/ClaudeCode/managed-settings.json"
    if os.name == "nt":
        return r"C:\Program Files\ClaudeCode\managed-settings.json"
    return "/etc/claude-code/managed-settings.json"


def load_settings(project):
    return {
        "user": read_json(os.path.join(config_dir(), "settings.json")),
        "project": read_json(os.path.join(project, ".claude", "settings.json")),
        "local": read_json(os.path.join(project, ".claude", "settings.local.json")),
        "managed": read_json(managed_settings_path()),
    }


def as_dict(value):
    return value if isinstance(value, dict) else {}


def merged(settings, key):
    """Merge one settings map; returns {id: (value, source)}."""
    out = {}
    for source in SETTINGS_ORDER:
        for name, value in as_dict(as_dict(settings[source]).get(key)).items():
            out[name] = (value, source)
    return out


def parse_frontmatter(text):
    """Parse the simple YAML used in SKILL.md files: scalars, quoted strings, | and > blocks."""
    text = text.lstrip("\ufeff")
    m = re.match(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not m:
        return {}, text
    meta, lines, i = {}, m.group(1).splitlines(), 0
    while i < len(lines):
        km = re.match(r"([A-Za-z_][\w-]*):[ \t]*(.*)$", lines[i])
        i += 1
        if not km:
            continue
        key, value = km.group(1), km.group(2).strip()
        block = []
        while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
            block.append(lines[i].strip())
            i += 1
        if re.match(r"^[|>][+-]?\d?$", value):
            value = " ".join(b for b in block if b)
        elif block:
            value = " ".join([value] + [b for b in block if b]).strip()
        if len(value) > 1 and value[0] == value[-1] == '"':
            try:
                value = json.loads(value)
            except ValueError:
                value = value[1:-1]
        elif len(value) > 1 and value[0] == value[-1] == "'":
            value = value[1:-1].replace("''", "'")
        meta[key] = re.sub(r"\s+", " ", str(value)).strip()
    return meta, text[m.end():]


def truthy(value):
    return str(value).lower() in ("true", "yes", "1", "on")


def make_item(path, kind, plugin, plugin_id, fallback_name):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            meta, body = parse_frontmatter(f.read(400_000))
    except OSError:
        return None
    name = meta.get("name") or fallback_name
    if kind == "command":
        name = fallback_name
    full = "%s:%s" % (plugin, name) if plugin else name
    desc = " ".join(x for x in (meta.get("description", ""), meta.get("when_to_use", "")) if x)
    return {
        "name": full,
        "short": name,
        "kind": kind,
        "plugin": plugin,
        "plugin_id": plugin_id,
        "path": path,
        "description": desc,
        "body": body[:20_000],
        "body_len": len(body),
        "hash": hashlib.sha256(re.sub(r"\s+", " ", body).encode()).hexdigest()[:16],
        "model_can_start": kind == "agent" or not truthy(meta.get("disable-model-invocation", "")),
        "user_can_start": kind != "agent" and str(meta.get("user-invocable", "true")).lower() != "false",
        "state": "on",
        "disabled_by": None,
    }


def skill_files(root):
    """<root>/<name>/SKILL.md, or root itself when it is a single skill."""
    found = []
    direct = os.path.join(root, "SKILL.md")
    if os.path.isfile(direct):
        found.append((direct, os.path.basename(os.path.normpath(root))))
    for p in sorted(glob.glob(os.path.join(glob.escape(root), "*", "SKILL.md"))):
        found.append((p, os.path.basename(os.path.dirname(p))))
    return found


def as_paths(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def inside(root, rel):
    """Resolve a manifest path; None if it escapes the plugin folder (Claude Code rejects those too)."""
    full = os.path.realpath(os.path.join(root, rel))
    base = os.path.realpath(root)
    return full if full == base or full.startswith(base + os.sep) else None


def plugin_items(root, plugin_id):
    manifest = read_json(os.path.join(root, ".claude-plugin", "plugin.json"))
    manifest = as_dict(manifest)
    plugin = manifest.get("name") or plugin_id.split("@")[0]
    items, seen = [], set()

    def add(path, kind, fallback):
        real = os.path.realpath(path)
        if real in seen:
            return
        seen.add(real)
        item = make_item(path, kind, plugin, plugin_id, fallback)
        if item:
            items.append(item)

    skill_roots = [os.path.join(root, "skills")]
    skill_roots += [p for p in (inside(root, r) for r in as_paths(manifest.get("skills"))) if p]
    if not os.path.isdir(skill_roots[0]) and "skills" not in manifest:
        skill_roots = [root]
    for sr in skill_roots:
        for path, fallback in skill_files(sr):
            add(path, "skill", fallback)

    def md_files(key, default):
        declared = manifest.get(key)
        if isinstance(declared, dict):
            declared = [as_dict(v).get("source") for v in declared.values()]
        paths = [inside(root, r) for r in as_paths(declared)] if declared else [os.path.join(root, default)]
        for p in paths:
            if p and os.path.isfile(p):
                yield p
            elif p:
                for f in sorted(glob.glob(os.path.join(glob.escape(p), "*.md"))):
                    yield f

    for key, kind in (("commands", "command"), ("agents", "agent")):
        for f in md_files(key, key):
            if os.path.basename(f).lower() != "readme.md":
                add(f, kind, os.path.splitext(os.path.basename(f))[0])
    return items, manifest


def plugin_roots():
    """Yield (plugin_id, folder) for marketplace, synced and skills-directory plugins."""
    base = os.path.join(config_dir(), "plugins")
    cache = os.environ.get("CLAUDE_CODE_PLUGIN_CACHE_DIR") or base
    installed = as_dict(as_dict(read_json(os.path.join(cache, "installed_plugins.json"))).get("plugins"))
    for pid, records in installed.items():
        records = [r for r in (records if isinstance(records, list) else [records]) if isinstance(r, dict)]
        paths = [r.get("installPath") for r in records if r.get("installPath")]
        paths = [p for p in paths if os.path.isdir(p)]
        if paths:
            yield pid, paths[-1]
    for mf in sorted(glob.glob(os.path.join(glob.escape(base), "synced", "*", "*", ".claude-plugin", "plugin.json"))):
        root = os.path.dirname(os.path.dirname(mf))
        yield "%s@synced" % (as_dict(read_json(mf)).get("name") or os.path.basename(root)), root


def standalone_roots(project):
    home_skills = os.path.join(config_dir(), "skills")
    roots = [home_skills] + sorted(glob.glob(os.path.join(glob.escape(home_skills), "synced", "*")))
    here = os.path.abspath(project)
    while True:
        roots.append(os.path.join(here, ".claude", "skills"))
        parent = os.path.dirname(here)
        # Claude Code looks upward for project skills; stop at the repository root.
        if os.path.exists(os.path.join(here, ".git")) or parent == here:
            break
        here = parent
    seen, out = set(), []
    for r in roots:
        real = os.path.realpath(r)
        if real not in seen and os.path.isdir(r):
            seen.add(real)
            out.append(r)
    return out


def in_desktop_app():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-desktop"


def desktop_plugin_manifests(plugin_id="*"):
    """plugin.json of each plugin the desktop app loads: <account>/<organization>/rpm/<plugin id>/"""
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Claude")
    else:
        base = os.path.join(os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config"), "Claude")
    if plugin_id != "*":
        plugin_id = glob.escape(plugin_id)
    return sorted(glob.glob(os.path.join(glob.escape(base), "local-agent-mode-sessions", "*", "*", "rpm", plugin_id, ".claude-plugin", "plugin.json")))


def synced_prefixes(root):
    """How Claude Code names skills synced from claude.ai: returns (default prefix, {skill: other prefix}).

    None as the default means `root` is not a synced folder. Synced skills are called
    anthropic-skills:<name>, but the desktop app loads uploaded plugins under their own name.
    """
    synced = os.path.join(config_dir(), "skills", "synced")
    if os.path.dirname(os.path.abspath(root)) != os.path.abspath(synced):
        return None, {}
    if not in_desktop_app():
        return SYNCED_PREFIX, {}

    own = {}
    skills = as_dict(read_json(os.path.join(root, "manifest.json"))).get("skills")
    for s in skills if isinstance(skills, list) else []:
        plugin_id = as_dict(s).get("backingPluginId")
        if not isinstance(plugin_id, str) or not s.get("name"):
            continue
        for mf in desktop_plugin_manifests(plugin_id):
            plugin = as_dict(read_json(mf)).get("name")
            if plugin:
                own[s["name"]] = plugin
    return SYNCED_PREFIX, own


def scan(project):
    """Return every item found, with its on/off state."""
    settings = load_settings(project)
    enabled = merged(settings, "enabledPlugins")
    overrides = merged(settings, "skillOverrides")
    items = []

    def add_plugin(pid, root):
        found, manifest = plugin_items(root, pid)
        value, source = enabled.get(pid, (manifest.get("defaultEnabled", True), "default"))
        for it in found:
            if value is False:
                it["state"], it["disabled_by"] = "off", source
        items.extend(found)

    for pid, root in plugin_roots():
        add_plugin(pid, root)

    for root in standalone_roots(project):
        prefix, own_prefix = synced_prefixes(root)
        for path, fallback in skill_files(root):
            folder = os.path.dirname(path)
            if os.path.isfile(os.path.join(folder, ".claude-plugin", "plugin.json")):
                continue  # handled below as a whole plugin
            it = make_item(path, "skill", None, None, fallback)
            if not it:
                continue
            if prefix:
                it["plugin"] = own_prefix.get(it["short"], prefix)
                it["name"] = "%s:%s" % (it["plugin"], it["short"])
            value, source = overrides.get(it["short"], ("on", None))
            if value == "off":
                it["state"], it["disabled_by"] = "off", source
            elif value == "user-invocable-only":
                it["model_can_start"] = False
            items.append(it)
        for mf in sorted(glob.glob(os.path.join(glob.escape(root), "*", ".claude-plugin", "plugin.json"))):
            folder = os.path.dirname(os.path.dirname(mf))
            name = as_dict(read_json(mf)).get("name") or os.path.basename(folder)
            add_plugin("%s@skills-dir" % name, folder)

    for base in (config_dir(), os.path.join(project, ".claude")):
        for kind in ("command", "agent"):
            for f in sorted(glob.glob(os.path.join(glob.escape(base), kind + "s", "*.md"))):
                it = make_item(f, kind, None, None, os.path.splitext(os.path.basename(f))[0])
                if it:
                    items.append(it)

    # One entry per name: an enabled copy wins over a disabled one.
    unique = {}
    for it in items:
        if it["plugin"] == "skill-coach":
            continue
        key = (it["kind"] == "agent", it["name"])
        if key not in unique or (unique[key]["state"] == "off" and it["state"] == "on"):
            unique[key] = it
    out = list(unique.values())
    mark_translations(out)
    return out


def mark_translations(items):
    """planning-with-files-de next to planning-with-files is a translation, not a different skill."""
    names = {it["name"] for it in items}
    for it in items:
        base = LANG_SUFFIX.sub("", it["name"])
        it["translation_of"] = base if base != it["name"] and base in names else None


def fingerprint(project):
    """Cheap change detector: folders and settings files that decide what is installed."""
    base = config_dir()
    watch = [
        os.path.join(base, "settings.json"),
        os.path.join(project, ".claude", "settings.json"),
        os.path.join(project, ".claude", "settings.local.json"),
        managed_settings_path(),
        os.path.join(base, "plugins", "installed_plugins.json"),
        os.path.join(base, "commands"), os.path.join(base, "agents"),
        os.path.join(project, ".claude", "commands"), os.path.join(project, ".claude", "agents"),
    ]
    for _, root in plugin_roots():
        watch += [os.path.join(root, ".claude-plugin", "plugin.json"), os.path.join(root, "skills")]
    for root in standalone_roots(project):
        watch += [root, os.path.join(root, "manifest.json")]
        watch += [p for p, _ in skill_files(root)]
    if in_desktop_app():
        watch += desktop_plugin_manifests()
    parts = ["desktop" if in_desktop_app() else "terminal"]  # names differ between the two
    for p in watch:
        try:
            parts.append("%s:%d" % (p, os.stat(p).st_mtime_ns))
        except OSError:
            parts.append(p + ":-")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def mcp_servers(project):
    """Names only. Connectors from a claude.ai account are not stored on disk, so they can't be listed."""
    names = {}
    home = read_json(os.path.join(os.path.expanduser("~"), ".claude.json"))
    for n in as_dict(as_dict(home).get("mcpServers")):
        names[n] = "user"
    for n in as_dict(as_dict(as_dict(as_dict(home).get("projects")).get(os.path.abspath(project))).get("mcpServers")):
        names[n] = "this project (private)"
    for n in as_dict(as_dict(read_json(os.path.join(project, ".mcp.json"))).get("mcpServers")):
        names[n] = "this project (shared)"
    for pid, root in plugin_roots():
        manifest = as_dict(read_json(os.path.join(root, ".claude-plugin", "plugin.json")))
        for block in (read_json(os.path.join(root, ".mcp.json")), manifest):
            for n in as_dict(as_dict(block).get("mcpServers")):
                names[n] = "plugin " + pid
    return names
