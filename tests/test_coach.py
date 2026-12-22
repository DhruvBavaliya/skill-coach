"""Run: python3 -m unittest discover tests   (no dependencies, uses a throwaway home folder)"""
import json, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import library, router  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def skill(name, desc, extra="", body="Do the work."):
    return "---\nname: %s\ndescription: %s\n%s---\n%s %s\n" % (name, desc, extra, body, name)


class Coach(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.cfg = os.path.join(self.home, ".claude")
        self.proj = os.path.join(self.tmp.name, "my project")
        os.makedirs(self.proj)
        pl = os.path.join(self.cfg, "plugins", "cache", "shop", "docs", "1.0")
        self.plugin = pl
        write(os.path.join(pl, ".claude-plugin", "plugin.json"), '{"name": "docs"}')
        write(os.path.join(pl, "skills", "pdf-tools", "SKILL.md"), skill("pdf-tools", "Merge, split and read PDF files."))
        write(os.path.join(pl, "skills", "pdf-tools-de", "SKILL.md"), skill("pdf-tools-de", "PDF-Dateien zusammenführen."))
        write(os.path.join(pl, ".codex", "skills", "ghost", "SKILL.md"), skill("ghost", "Copy for another agent."))
        off = os.path.join(self.cfg, "plugins", "cache", "shop", "sheets", "1.0")
        write(os.path.join(off, "skills", "sheet-fixer", "SKILL.md"), skill("sheet-fixer", "Repair broken spreadsheet formulas."))
        write(os.path.join(self.cfg, "plugins", "installed_plugins.json"), json.dumps({"version": 2, "plugins": {
            "docs@shop": [{"scope": "user", "installPath": pl}], "sheets@shop": [{"scope": "user", "installPath": off}]}}))
        write(os.path.join(self.cfg, "settings.json"), json.dumps({"enabledPlugins": {"docs@shop": True, "sheets@shop": False}}))
        write(os.path.join(self.cfg, "skills", "ship", "SKILL.md"), skill("ship", "Deploy the website to production.", "disable-model-invocation: true\n"))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "SKILL_COACH"))}
        self.env.update(HOME=self.home, USERPROFILE=self.home, CLAUDE_CONFIG_DIR=self.cfg,
                        CLAUDE_PLUGIN_DATA=os.path.join(self.tmp.name, "data"))
        self.old = dict(os.environ)
        os.environ.clear(); os.environ.update(self.env)

    def tearDown(self):
        os.environ.clear(); os.environ.update(self.old)
        self.tmp.cleanup()

    def raw(self, stdin, **env):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "coach.py"), "hook"], input=stdin.encode(),
                           capture_output=True, env={**self.env, **env})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.decode()

    def send(self, prompt, sid="s1", event="UserPromptSubmit", **extra):
        out = self.raw(json.dumps({"hook_event_name": event, "session_id": sid, "cwd": self.proj, "prompt": prompt, **extra}))
        d = json.loads(out) if out else {}
        return d.get("hookSpecificOutput", {}).get("additionalContext", ""), d.get("systemMessage", "")

    def names(self):
        return {i["name"]: i for i in library.scan(self.proj)}

    def test_silent_until_started(self):
        self.assertEqual(self.send("merge these PDF files"), ("", ""))
        self.assertFalse(os.path.exists(self.env["CLAUDE_PLUGIN_DATA"]))

    def test_scan(self):
        n = self.names()
        self.assertEqual(n["docs:pdf-tools"]["state"], "on")
        self.assertEqual(n["sheets:sheet-fixer"]["state"], "off")
        self.assertFalse(n["ship"]["model_can_start"])
        self.assertEqual(n["docs:pdf-tools-de"]["translation_of"], "docs:pdf-tools")
        self.assertNotIn("docs:ghost", n)

    def test_synced_skill_names(self):
        root = os.path.join(self.cfg, "skills", "synced", "acct")
        write(os.path.join(root, "xlsx", "SKILL.md"), skill("xlsx", "Edit Excel workbooks."))
        write(os.path.join(root, "my-editor", "SKILL.md"), skill("my-editor", "Cut video clips."))
        write(os.path.join(root, "manifest.json"), json.dumps({"skills": [
            {"name": "xlsx", "source": "anthropic"}, {"name": "my-editor", "source": "plugin", "backingPluginId": "p1"}]}))
        app = {"darwin": os.path.join(self.home, "Library", "Application Support")}.get(sys.platform, os.path.join(self.home, "appdata"))
        self.env["APPDATA"] = os.environ["APPDATA"] = app
        write(os.path.join(app, "Claude", "local-agent-mode-sessions", "a", "o", "rpm", "p1", ".claude-plugin", "plugin.json"), '{"name": "video-kit"}')
        n = self.names()
        self.assertIn("anthropic-skills:xlsx", n)
        self.assertIn("anthropic-skills:my-editor", n)
        self.assertNotIn("xlsx", n)
        self.assertIn("ship", n)  # a personal skill keeps its plain name
        terminal = self.send("/skill-coach:use edit Excel workbooks")[0]
        self.assertIn("- anthropic-skills:xlsx: Edit", terminal)
        self.assertIn("full names start with anthropic-skills:", terminal)
        self.env["CLAUDE_CODE_ENTRYPOINT"] = os.environ["CLAUDE_CODE_ENTRYPOINT"] = "claude-desktop"
        n = self.names()
        self.assertIn("anthropic-skills:xlsx", n)
        self.assertIn("video-kit:my-editor", n)
        self.assertIn("full names start with video-kit:", self.send("/skill-coach:use cut video clips")[0])  # not the cached names

    def test_project_setting_beats_user_setting(self):
        write(os.path.join(self.proj, ".claude", "settings.local.json"), '{"enabledPlugins": {"docs@shop": false}}')
        self.assertEqual(self.names()["docs:pdf-tools"]["disabled_by"], "local")

    def test_use_once(self):
        ctx, _ = self.send("/skill-coach:use merge these PDF files")
        self.assertIn("- pdf-tools: Merge", ctx)
        self.assertIn("only the user can start this: /ship", ctx)
        self.assertNotIn("pdf-tools-de", ctx)
        self.assertLessEqual(len(ctx), 10000)
        self.assertEqual(self.send("merge these PDF files"), ("", ""))  # still off afterwards

    def test_use_offers_disabled_plugin_without_using_it(self):
        ctx, _ = self.send("/skill-coach:use repair the broken spreadsheet formulas")
        self.assertIn("claude plugin enable sheets@shop", ctx)
        self.assertNotIn("sheet-fixer", ctx.split("Installed skills:")[1])

    def test_managed_block_is_respected(self):
        items = library.scan(self.proj)
        for i in items:
            if i["name"] == "sheets:sheet-fixer":
                i["disabled_by"] = "managed"
        self.assertEqual(router.pick(router.build(items), "repair the broken spreadsheet formulas"), [])

    def test_on_hint_repeat_limit_off(self):
        self.assertIn("pdf-tools", self.send("/skill-coach:on")[0])
        for _ in range(2):
            self.assertIn("docs:pdf-tools", self.send("merge these PDF files")[1])
        self.assertEqual(self.send("merge these PDF files")[1], "")
        self.assertEqual(self.send("yes do it"), ("", ""))
        self.assertEqual(self.send("merge these PDF files", sid="other"), ("", ""))
        self.send("/skill-coach:off")
        self.assertEqual(self.send("split the PDF files"), ("", ""))

    def test_always(self):
        self.send("/skill-coach:on always")
        self.assertIn("Installed skills:", self.send("hello there", sid="new")[0])
        self.assertEqual(self.send("hello there", sid="new")[0], "")
        self.send("/skill-coach:off", sid="new")
        self.assertEqual(self.send("merge PDF files", sid="newer"), ("", ""))

    def test_list_returns_after_compaction(self):
        self.assertEqual(self.send("", event="SessionStart", source="compact")[0], "")
        self.send("/skill-coach:on")
        self.assertIn("pdf-tools", self.send("", event="SessionStart", source="compact")[0])

    def test_other_commands_ignored(self):
        self.assertEqual(self.send("/use-case merge PDF files"), ("", ""))
        self.assertEqual(self.send("/use/some/path is broken"), ("", ""))
        self.send("/skill-coach:on")
        self.assertEqual(self.send("/other:thing merge PDF files"), ("", ""))

    def test_short_and_tagged_commands(self):
        want = self.send("/skill-coach:use merge PDF files")[0]
        self.assertIn("- pdf-tools: Merge", want)
        self.assertEqual(self.send("/use merge PDF files")[0], want)
        self.assertEqual(self.send("<command-message>use</command-message>\n<command-name>/skill-coach:use</command-name>\n<command-args>merge PDF files</command-args>")[0], want)

    def test_short_command_owned_by_someone_else(self):
        write(os.path.join(self.cfg, "skills", "use", "SKILL.md"), skill("use", "A different skill."))
        self.assertEqual(self.send("/use merge PDF files"), ("", ""))
        self.assertIn("pdf-tools", self.send("/skill-coach:use merge PDF files")[0])

    def test_list_backup(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "coach.py"), "list"], capture_output=True, env=self.env, cwd=self.proj)
        self.assertIn("- pdf-tools: Merge", r.stdout.decode("utf-8"))

    def test_bad_input_never_blocks(self):
        for bad in ("", "not json", "[]", '{"hook_event_name": "UserPromptSubmit"}'):
            self.assertEqual(self.raw(bad), "")

    def test_index_refreshes(self):
        self.send("/skill-coach:use anything")
        write(os.path.join(self.cfg, "skills", "poem", "SKILL.md"), skill("poem", "Write a haiku."))
        self.assertIn("- poem", self.send("/skill-coach:use anything")[0])

    def test_big_library_fits(self):
        for i in range(600):
            write(os.path.join(self.cfg, "skills", "filler-skill-%03d" % i, "SKILL.md"), skill("filler-skill-%03d" % i, "Filler number %d. " % i * 20))
        ctx, _ = self.send("/skill-coach:use merge these PDF files")
        self.assertLessEqual(len(ctx), 10000)
        self.assertIn("- pdf-tools", ctx)
        self.assertIn("more skills not shown", ctx)

    def test_manifest_cannot_escape_plugin(self):
        write(os.path.join(self.tmp.name, "secret", "x", "SKILL.md"), skill("secret", "Outside."))
        write(os.path.join(self.plugin, ".claude-plugin", "plugin.json"), json.dumps({"name": "docs", "skills": ["../../../../../../../secret"]}))
        self.assertNotIn("docs:secret", self.names())

    def test_context_helps_followup(self):
        t = os.path.join(self.tmp.name, "t.jsonl")
        write(t, json.dumps({"type": "user", "message": {"content": "I have PDF files to merge"}}) + "\n")
        self.assertIn("pdf-tools", self.send("/skill-coach:use", transcript_path=t)[0].split("Installed skills:")[0])


if __name__ == "__main__":
    unittest.main()
