# Contributing

Thanks for helping! Small contributions are welcome.

## Without writing code

- **Report a wrong pick.** Open an issue with what you typed, what the coach chose and what it should have chosen.
- **Add test prompts.** Edit `bench/cases.json`. The best ones are indirect requests in your own words, like "there is no space left on my mac". Write the prompt before you check what the coach does with it.
- **Share benchmark results.** Run `python3 bench/live.py --kind indirect --split test --modes off,use` and post the table, even if the coach does badly. It uses your plan or API credit.

Remove private information before you post. `bench/live-results.json` contains Claude's replies, so read it first.

## With code

```
git clone https://github.com/DhruvBavaliya/skill-coach
cd skill-coach
python3 -m unittest discover tests
python3 bench/run.py
claude --plugin-dir .
```

| File | Job |
|---|---|
| `scripts/library.py` | Finds installed skills, commands and agents |
| `scripts/router.py` | Offline text search |
| `scripts/coach.py` | Hook, skill list for Claude, reports |
| `skills/` | The five commands |
| `bench/` | Accuracy tests |

Please keep these rules:

1. Python standard library only, version 3.8 or later.
2. No network calls and no telemetry.
3. Never install, enable or disable anything for the user.
4. The hook must never block a prompt. On an error it prints nothing.
5. Do nothing until the user starts it.
6. If you change the router, tune on the `dev` prompts only and report both halves.

For a release, change the version in `.claude-plugin/plugin.json` and `scripts/version.py`, and add a line to `CHANGELOG.md`.

## Ideas

- Measure and improve indirect requests
- Try it on Windows and in Cowork
- Support other tools that use `SKILL.md` files, such as Codex or Cursor
- Test prompts in other languages

Be kind and assume good intent.
