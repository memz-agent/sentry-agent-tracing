# Bounty Triage Agent — Sentry Agent Tracing

A tiny agent loop for bug bounty report triage, traced with Sentry Agent Tracing.
Submission for the Sentry Agent Tracing Challenge on DEV.

```text
invoke_agent Bounty Triage Agent
├── chat <model>              model picks the next tool
├── execute_tool check_scope  tool checks the program scope
└── chat <model>              model writes the verdict
```

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install sentry-sdk
SENTRY_DSN=<your project DSN> .venv/bin/python agent.py
```

The model is a free hosted LLM over plain HTTPS (no API key). That endpoint
does not return token usage, so usage is estimated with a chars/4
approximation and labelled `app.usage.estimated = True` on each chat span.

## What the traces showed

- 5 agent runs, 10 LLM calls, 609 total tokens, 5 tool calls (first session)
- Tool spans: 0.07–0.10 ms. Model spans: 1.2–5.3 s.
- Two failures pinned to the exact span: HTTP 402 from the model endpoint,
  then a 21.44 s connection drop. Retry with backoff added afterwards.

![Trace waterfall](trace-waterfall.png)

Demo video: `demo.mp4` in this repo.
