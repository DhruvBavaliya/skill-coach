---
name: profile
description: See which plugins you really use in this project and which you could turn off here.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coach.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coach.py" profile`

Look at what this project is (its top-level files are enough), then recommend which plugins to keep on here and which to turn off for this project only. Give a reason for each and the exact command. Respect the notes in the report about weak evidence. Don't run any of the commands: the user decides.
