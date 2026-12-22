---
name: on
description: Coach every message in this session. Add 'always' for all future sessions.
disable-model-invocation: true
argument-hint: "[always]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coach.py" *)
---

Tell the user in one or two short sentences that skill-coach is now on for this session, or for every session if this says "always": "$ARGUMENTS". Mention that /skill-coach:off stops it. Don't list the skills.

If there is no "[skill-coach]" note in this message, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/coach.py" list` yourself with your shell tool and follow what it prints for the rest of this conversation, and tell the user it is on for this conversation only. If you have no shell or the command fails, say that coaching could not start here and that /skill-coach:use still helps.
