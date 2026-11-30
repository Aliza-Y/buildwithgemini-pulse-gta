"""Test the deployed Agent Runtime remotely on Agent Platform.

Runs the required tests:
1. "comedy shows in Toronto this week"
2. "save the first comedy show" (in same session)
3. "show my saved events" (in same session)
4. "AI events in Toronto this month"
5. "free events in Toronto next weekend"
6. "weather for Cavalcade of Lights"
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

RESOURCE_URL = "https://us-central1-aiplatform.googleapis.com/v1/projects/945619688700/locations/us-central1/reasoningEngines/7682838873474334720"

def run_query(prompt: str, session_id: str | None = None) -> tuple[str, str | None]:
    cmd = [
        "agents-cli", "run", prompt,
        "--url", RESOURCE_URL,
        "--mode", "a2a",
    ]
    if session_id:
        cmd.extend(["--session-id", session_id])

    print("\n" + "=" * 90)
    print(f"QUERY: '{prompt}' (session: {session_id or 'new'})")
    print("=" * 90)

    res = subprocess.run(cmd, capture_output=True, text=True)
    out = res.stdout
    print(out)
    if res.stderr:
        print("[STDERR]:", res.stderr)

    # Extract session ID from output
    m = re.search(r"Session:\s*([a-f0-9\-]+)", out)
    new_session_id = m.group(1) if m else session_id
    return out, new_session_id


def main():
    print("Starting remote tests against deployed agent...")
    print(f"Target: {RESOURCE_URL}")

    # Session 1: Comedy shows -> Save first comedy show -> Show saved events
    _, sess1 = run_query("comedy shows in Toronto this week")
    run_query("save the first comedy show", session_id=sess1)
    run_query("show my saved events", session_id=sess1)

    # Query: AI events
    run_query("AI events in Toronto this month")

    # Query: Free events
    run_query("free events in Toronto next weekend")

    # Query: Weather
    run_query("weather for Cavalcade of Lights")


if __name__ == "__main__":
    main()
