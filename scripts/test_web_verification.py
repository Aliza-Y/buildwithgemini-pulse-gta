"""Proof Test Script for Web Event Verification in PulseGTA.

Directly calls search_web_events and verify_candidate_event for:
1. 'free events in Toronto this weekend'
2. 'Christmas markets in Mississauga'

Prints the verification table for each candidate with:
title | URL | from grounding (y/n) | HTTP status | specific event page (y/n) | title found (y/n) | date found (y/n) | kept/dropped + reason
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
from app.tools.web_search import (
    run_subagent_search,
    verify_candidate_event,
    search_web_events,
)


def print_table(rows: list[dict[str, str]]):
    headers = [
        "Title",
        "URL",
        "Grounding",
        "HTTP",
        "Specific",
        "Title OK",
        "Date OK",
        "Data Source",
        "Price Evidence",
        "Status & Reason",
    ]
    table_rows = []
    for r in rows:
        title = r["title"][:32] + ("..." if len(r["title"]) > 32 else "")
        url = r["url"][:36] + ("..." if len(r["url"]) > 36 else "")
        data_source = r.get("data_source", "N/A")
        price_evidence = r.get("price_evidence", "N/A")
        if len(price_evidence) > 45:
            price_evidence = price_evidence[:42] + "..."
        status_reason = f"{r['status'].upper()}: {r['reason']}"
        table_rows.append([
            title,
            url,
            r["from_grounding"],
            r["http_status"],
            r["specific_event_page"],
            r["title_found"],
            r["date_found"],
            data_source,
            price_evidence,
            status_reason,
        ])

    col_widths = [len(h) for h in headers]
    for row in table_rows:
        for i, val in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(val)))

    header_line = "| " + " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers)) + " |"
    sep_line = "| " + " | ".join("-" * col_widths[i] for i in range(len(headers))) + " |"
    print(header_line)
    print(sep_line)
    for row in table_rows:
        print("| " + " | ".join(str(val).ljust(col_widths[i]) for i, val in enumerate(row)) + " |")


async def test_query(query: str):
    print(f"\n{'='*95}")
    print(f"RUNNING VERIFICATION PROOF FOR: '{query}'")
    print(f"{'='*95}\n")

    candidates, grounding_redirects, web_queries, rendered_html = await run_subagent_search(query)
    print(f"Sub-agent returned {len(candidates)} candidates.")
    print(f"Captured {len(grounding_redirects)} grounding redirects & {len(web_queries)} search queries.")

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    verified_events = []
    table_records = []

    async with httpx.AsyncClient(headers=headers, timeout=12.0) as client:
        for cand in candidates:
            verified, record = await verify_candidate_event(
                client=client,
                candidate=cand,
                grounding_redirects=grounding_redirects,
                web_queries=web_queries,
                rendered_html=rendered_html,
            )
            table_records.append(record)
            if verified:
                verified_events.append(verified)

    print("\n--- VERIFICATION CANDIDATE TABLE ---")
    if table_records:
        print_table(table_records)
    else:
        print("No candidates were returned by the search sub-agent.")

    print(f"\n--- FINAL JSON RESULT (Kept: {len(verified_events)}) ---")
    print(json.dumps(verified_events, indent=2))
    return verified_events, table_records


async def main():
    # Test 1: Free events in Toronto this weekend
    await test_query("free events in Toronto this weekend")

    # Test 2: Christmas markets in Mississauga
    await test_query("Christmas markets in Mississauga")


if __name__ == "__main__":
    asyncio.run(main())
