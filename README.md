# Fraud Alert Triage Agents on AWS

Multi-agent assistant for card fraud analysts. A scoring model raises alerts on a replayed transaction stream, agents investigate each alert and recommend `escalate` or `clear`, and the analyst decides.

Status: design stage.

## Setup

Python 3.12 (pinned in `.python-version`) with [uv](https://docs.astral.sh/uv/):

```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements/dev.txt
```
