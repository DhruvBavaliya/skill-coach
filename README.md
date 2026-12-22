# Skill Coach

[![tests](https://github.com/DhruvBavaliya/skill-coach/actions/workflows/tests.yml/badge.svg)](https://github.com/DhruvBavaliya/skill-coach/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**You installed the skills. Skill Coach helps you actually use them.**

A Claude Code plugin for people with more plugins than they can remember. You describe the task; it finds the right skills you *already have*, has Claude use them, and tells you what they are so you learn your own toolbox.

It stays asleep until you start it. It never installs anything, never changes your settings, and nothing it does leaves your computer except the note it adds to your own Claude conversation.

## Install

**Claude Code** (needs Python 3.8+, no other packages):

```
/plugin marketplace add DhruvBavaliya/skill-coach
/plugin install skill-coach@skill-coach
/reload-plugins
```

**Claude app and Cowork:** open [claude.ai/plugins](https://claude.ai/plugins), choose **Add**, then **Add marketplace**, enter `DhruvBavaliya/skill-coach`, and add Skill Coach from the list. Then start a new task.

### Where it works

| | `use` | `on` | `inventory`, `profile` |
|---|---|---|---|
| Claude Code | Yes | Yes | Yes |
| Cowork | Yes (tried in a cloud task) | Not tested. If the hook doesn't run there, Claude loads the skill list once and you get no per-message hints | Not tested |
| Regular Claude chat | Partly: Claude chooses from the skills it can already see | No | No |

## Use

In the Claude app the commands may appear in their short form, such as `/use`.

| Command | What it does |
|---|---|
| `/skill-coach:use <task>` | Picks the right skills for this one task, uses them, and says why. Without a task, it uses the conversation so far. |
| `/skill-coach:on` | Coaches every message in this session. `on always` does it in every session. |
| `/skill-coach:off` | Stops it. |
| `/skill-coach:inventory` | Everything you have installed, in plain English, plus duplicates. |
| `/skill-coach:profile` | Which plugins you really use in this project, and which you could turn off here. |

Example:

```
/skill-coach:use a classmate gave me this project folder and I don't know which part does what
```

## How it works

1. **Scan.** Reads the skills, commands and agents of your plugins (from marketplaces, synced from claude.ai, or in a skills folder) plus your personal and project skills. It respects what you turned off, skips translated copies, and never suggests a plugin your administrator blocked.
2. **Choose by meaning.** On `use` and `on`, a hook gives Claude a compact list of everything installed (under 10,000 characters) and rules for choosing. Claude makes the choice, so your wording doesn't have to match the skill's.
3. **Quick hints.** While coaching is on, an offline text search looks at each message and names up to 3 likely skills. If it isn't confident, it says nothing.

Some skills can only be started by you, not by Claude. For those you get the exact command to type. If the best match belongs to a plugin you turned off, you get the command to turn it on.

## Measured results

**Text search only**, on one setup with 105 skills, commands and agents. The 70 prompts were written before the router. Half were used for tuning; these are the other half, where 34 of 35 apply to this setup:

| Held-out prompts | Right skill in its top 3 |
|---|---|
| Direct ("check the health of my computer") | 9 / 9 |
| Indirect ("there is no space left on my mac") | 4 / 15 |
| Unrelated ("recipe for dal"): correctly silent | 10 / 10 |

**Text search is not enough for indirect requests.** That is why Claude makes the choice in step 2.

**Claude itself**, an early run on 9 direct prompts:

| | Without the coach | `on` | `use` |
|---|---|---|---|
| Right skill started first | 4 / 9 | 5 / 9 | 7 / 9 |

Read this one with care: 9 prompts, one run, in an empty folder, using prompts from the tuning half, and recounted by hand because the script scored `pdf` and `anthropic-skills:pdf` as different skills. The script is fixed and now uses a sample project. **The benefit on indirect requests is not measured yet.** If you run it, please [share your results](https://github.com/DhruvBavaliya/skill-coach/issues/new/choose).

Time added per message, measured on Linux: about 30 ms when off, 60 ms when on, 280 ms the first time (building the index).

All prompts and expected answers were written by the project's authors, not by independent users.

### Run it yourself

```
python3 -m unittest discover tests     # unit tests
python3 bench/run.py --misses          # text search on YOUR skills, free
python3 bench/live.py --kind indirect --split test --modes off,use   # Claude with and without the coach; about 30 sessions on your plan
```

Prompts whose skills you don't have are skipped.

## Limits

- Used on Linux and macOS. The automatic tests also run on Windows, but nobody has tried it there with Claude yet.
- Connectors added in your claude.ai account aren't stored on disk, so they aren't listed.
- With several hundred skills, the least relevant names are left out of the list, and the note says how many.
- `on` adds roughly 2,500 tokens to the conversation once, and again after compaction. `use` adds about the same each time.
- `profile` counts skill and command starts in local session files. It can't see plugins that work through hooks or MCP servers.

## Contributing

Help is welcome, and you don't need to write code: new test prompts and benchmark results are the most useful things right now. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Privacy

Everything runs locally: no network calls, no telemetry. It reads your skill files and recent local session files, and stores a skill index and the names of suggested skills in the plugin's data folder. It doesn't store your prompts. The exception is `bench/live.py`, which you run yourself: it saves the test prompts and Claude's replies in `bench/live-results.json`.

## Similar projects

[skill-issue](https://github.com/SahilBachu/skill-issue), [hussi9/skill-router](https://github.com/hussi9/skill-router) and [skillrouter](https://github.com/404kidwiz/skillrouter) route every prompt automatically. Skill Coach starts on demand, lets Claude judge meaning, and explains your library to *you*.

## License

MIT
