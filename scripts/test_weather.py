"""Proof test script for Live Weather Tool (Open-Meteo) in PulseGTA.

Tests:
1. Direct get_weather_forecast tool calls:
   - Cavalcade of Lights opening night (Nathan Phillips Square, Toronto - 2026-11-28)
   - Cranberry Christmas Market (Mississauga Seniors' Centre - 2026-12-12)
2. Agent end-to-end tool calling with:
   - "Is the weather good for the Cavalcade of Lights opening night?"
   - "What's the weather for the Cranberry Christmas Market?"
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

import httpx
from app.tools.weather import get_weather_forecast
from app.agent import root_agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.memory import VertexAiMemoryBankService
from google.genai import types

GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "project-869223d4-d271-4096-be9")
MEMORY_BANK_ID = os.environ.get("MEMORY_BANK_ID", "5243243573276573696")


def test_direct_tool():
    print("=" * 80)
    print("1. DIRECT TOOL INVOCATION: get_weather_forecast")
    print("=" * 80)

    # Test 1: Cavalcade of Lights (Saturday Nov 28, 2026, within 16-day forecast horizon)
    print("\n--- Test 1A: Cavalcade of Lights (2026-11-28, Nathan Phillips Square, Toronto) ---")
    res1 = get_weather_forecast("Nathan Phillips Square, Toronto", "2026-11-28")
    print(json.dumps(res1, indent=2))
    assert res1["status"] == "available", f"Expected available, got {res1['status']}"
    assert "Open-Meteo" in res1["forecast_line"], "Expected Open-Meteo in forecast_line"
    print(f"-> SUCCESS: {res1['forecast_line']}")

    # Test 2: Cranberry Christmas Market (Saturday Dec 12, 2026, >16 days away)
    print("\n--- Test 1B: Cranberry Christmas Market (2026-12-12, Mississauga Seniors' Centre) ---")
    res2 = get_weather_forecast("Mississauga Seniors' Centre", "2026-12-12")
    print(json.dumps(res2, indent=2))
    assert res2["status"] == "unavailable", f"Expected unavailable, got {res2['status']}"
    assert "forecast not available yet" in res2["message"], "Expected 'forecast not available yet'"
    print(f"-> SUCCESS: {res2['forecast_line']}")


async def test_agent_via_api():
    print("\n" + "=" * 80)
    print("2. AGENT END-TO-END INVOCATION (via FastAPI /chat)")
    print("=" * 80)

    queries = [
        "Is the weather good for the Cavalcade of Lights opening night?",
        "What's the weather for the Cranberry Christmas Market?",
    ]

    async with httpx.AsyncClient(timeout=90.0) as client:
        for q in queries:
            print(f"\n--- USER PROMPT: '{q}' ---")
            resp = await client.post("http://localhost:8080/chat", json={"message": q, "user_id": "weather_test_user"})
            print(f"Response status: {resp.status_code}")
            data = resp.json()
            for p in data.get("parts", []):
                if p.get("kind") == "text":
                    print("\nAgent Response:")
                    print("-" * 60)
                    print(p.get("text").strip())
                    print("-" * 60)


async def main():
    test_direct_tool()
    await test_agent_via_api()


if __name__ == "__main__":
    asyncio.run(main())
