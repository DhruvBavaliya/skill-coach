---
name: use
description: Pick the right installed skills for a task and use them now.
disable-model-invocation: true
argument-hint: "[what you want to do]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coach.py" *)
---

Task: $ARGUMENTS

The skill-coach hook has added a "[skill-coach]" note to this message with the installed skills and the rules for choosing. Follow it, then do the task.

If there is no task above, use the task from this conversation. If there isn't one either, ask what the user wants to do.

If there is no "[skill-coach]" note, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coach.py" list` yourself with your shell tool and follow what it prints. Do this quietly, without mentioning hooks. If that path is not filled in, look for `scripts/coach.py` two folders above this skill's own folder. Only if you have no shell or the command fails, choose from the skills you can already see and say in one line that the full list was not available.
