#!/usr/bin/env python3
"""Bounty Triage Agent — a small agent loop traced with Sentry Agent Tracing.

Flow per run:
  invoke_agent Bounty Triage Agent
    chat <model>            (model picks the next tool)
    execute_tool check_scope
    chat <model>            (model writes the verdict)

The model is a free hosted LLM reached over plain HTTPS (no API key).
That endpoint does not return token usage, so usage is estimated with a
chars/4 approximation and labelled as estimated in the span attributes.
No personal data or secrets are sent in prompts or spans.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.error
import urllib.request

import sentry_sdk

MODEL = os.environ.get("AGENT_MODEL", "openai")
MODEL_ENDPOINT = "https://text.pollinations.ai/"

SCOPE = {
    "app.example.com": {"in_scope": True, "max_severity": "critical"},
    "api.example.com": {"in_scope": True, "max_severity": "high"},
    "blog.example.com": {"in_scope": False, "max_severity": "none"},
}


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / 4))


def call_model(prompt: str) -> str:
    url = MODEL_ENDPOINT + urllib.parse.quote(prompt) + f"?model={MODEL}"
    req = urllib.request.Request(url, headers={"User-Agent": "bounty-triage-agent/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read().decode("utf-8", "replace").strip()
        except (urllib.error.HTTPError, ConnectionError, TimeoutError) as exc:
            if getattr(exc, 'code', None) not in (402, 429, 500, 502, 503, None) or attempt == 3:
                raise
            time.sleep(20 * (attempt + 1))


def chat_span(prompt: str) -> str:
    with sentry_sdk.start_span(name=f"chat {MODEL}", attributes={"sentry.op": "gen_ai.chat"}) as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", "pollinations")
        span.set_attribute("gen_ai.request.model", MODEL)
        span.set_attribute("gen_ai.agent.name", "Bounty Triage Agent")
        started = time.time()
        reply = call_model(prompt)
        span.set_attribute("gen_ai.response.model", MODEL)
        span.set_attribute("gen_ai.usage.input_tokens", estimate_tokens(prompt))
        span.set_attribute("gen_ai.usage.output_tokens", estimate_tokens(reply))
        span.set_attribute("gen_ai.usage.total_tokens",
                           estimate_tokens(prompt) + estimate_tokens(reply))
        span.set_attribute("app.usage.estimated", True)
        span.set_attribute("app.latency_ms", round((time.time() - started) * 1000))
        return reply


def check_scope(host: str) -> dict:
    with sentry_sdk.start_span(name="execute_tool check_scope",
                               attributes={"sentry.op": "gen_ai.execute_tool"}) as span:
        span.set_attribute("gen_ai.operation.name", "execute_tool")
        span.set_attribute("gen_ai.tool.name", "check_scope")
        span.set_attribute("gen_ai.tool.call.arguments", json.dumps({"host": host}))
        result = SCOPE.get(host, {"in_scope": False, "max_severity": "unknown"})
        span.set_attribute("gen_ai.tool.call.result", json.dumps(result))
        return result


def run(report: str, host: str) -> str:
    with sentry_sdk.start_span(name="invoke_agent Bounty Triage Agent",
                               attributes={"sentry.op": "gen_ai.invoke_agent"}) as span:
        span.set_attribute("gen_ai.operation.name", "invoke_agent")
        span.set_attribute("gen_ai.agent.name", "Bounty Triage Agent")
        plan = chat_span(
            "You are a bug bounty triage agent. A report came in: "
            f"'{report}' on host {host}. Reply with exactly one tool call "
            "in the form check_scope(host) and nothing else."
        )
        scope = check_scope(host)
        verdict = chat_span(
            "You are a bug bounty triage agent. Report: "
            f"'{report}' on host {host}. Scope check result: {json.dumps(scope)}. "
            "Write a two-sentence triage verdict: in scope or not, and the next step."
        )
        span.set_attribute("app.plan", plan[:200])
        return verdict


def main() -> int:
    dsn = os.environ.get("SENTRY_DSN")
    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=1.0,
        environment="challenge",
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    )
    cases = [
        ("IDOR on invoice download lets user A read user B invoices", "api.example.com"),
        ("Reflected XSS in search box", "app.example.com"),
        ("Outdated WordPress plugin version disclosed", "blog.example.com"),
    ]
    for report, host in cases:
        print(f"--- {host}: {report}")
        print(run(report, host))
    sentry_sdk.flush(timeout=15)
    print("traces flushed" if dsn else "no DSN set, ran untraced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
