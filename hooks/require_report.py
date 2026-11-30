#!/usr/bin/env python3
"""Stop hook for headless runs: do not let a run end without its run report.

launch.py attaches this hook to every run with --settings. When the lead tries to stop and its final
message has no run report (a ```yaml block with `status: done | needs_decision | failed`), the hook
blocks the stop once and tells the lead to write it. On the second attempt (`stop_hook_active`) it lets
the run end, so a stuck run can never loop here; `launch.py collect` then handles the missing report.
Standard library only.
"""
import json
import re
import sys

REPORT = re.compile(r"```(?:ya?ml)?\s*\n(?:.*\n)*?\s*status:\s*(done|needs_decision|failed)\b.*?```", re.S)
REASON = (
    "Your final message has no run report. End with the run report as a ```yaml fenced block "
    "(status: done | needs_decision | failed, project, lane, slug, stage_reached, branch, pr, output, checks, "
    "qa_rounds, decision_cards) and write nothing after it. If the work is unfinished, use needs_decision with a "
    "decision card saying where it stopped."
)


def last_assistant_text(transcript_path):
    """Text of the assistant's final turn: every assistant text block after the last real user message."""
    texts = []
    try:
        with open(transcript_path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return None
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        kind = entry.get("type")
        content = (entry.get("message") or {}).get("content")
        if kind == "user":
            is_tool_result = isinstance(content, list) and any(
                isinstance(c, dict) and c.get("type") == "tool_result" for c in content)
            if not is_tool_result:
                texts = []
        elif kind == "assistant" and not entry.get("isSidechain"):
            if isinstance(content, str):
                texts.append(content)
            elif isinstance(content, list):
                texts += [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
    return "\n".join(t for t in texts if t) if texts else ""


def has_report(text):
    return bool(text) and bool(REPORT.search(text))


def main():
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0                       # never trap a run because the payload is unreadable
    if payload.get("stop_hook_active"):
        return 0
    text = payload.get("last_assistant_message")
    if text is None and payload.get("transcript_path"):
        text = last_assistant_text(payload["transcript_path"])
    if text is None or has_report(text):
        return 0
    print(json.dumps({"decision": "block", "reason": REASON}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
