# Fraud Alert Triage Agents on AWS

Multi-agent assistant for card fraud analysts. A scoring model raises alerts on a replayed transaction stream, agents investigate each alert and recommend `escalate` or `clear`, and the analyst decides.

Status: design stage.

## Setup

Needs Python 3.12 (pinned in `.python-version`) and [uv](https://docs.astral.sh/uv/).

```bash
make init
source .venv/bin/activate
```

`make init` creates `.venv`, installs `requirements/dev.txt` and downloads the datasets into `datasets/` (ignored by git).
