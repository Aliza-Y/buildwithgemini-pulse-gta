"""Test per-visitor data isolation and guardrails against the deployed Cloud Run service."""

import json
import httpx

CLOUD_RUN_URL = "https://pulse-gta-945619688700.us-central1.run.app"


def test_guardrails():
    print("\n--- 1. Testing Guardrails ---")
    long_msg = "A" * 1005
    res = httpx.post(
        f"{CLOUD_RUN_URL}/chat",
        json={"message": long_msg, "user_id": "test-guardrail-user"},
        timeout=30,
    )
    print(f"Max length test status: {res.status_code}")
    print(f"Max length test response: {res.json()}")
    assert res.status_code == 400, f"Expected 400, got {res.status_code}"


def test_visitor_alpha():
    print("\n--- 2. Testing Visitor Alpha (First Browser) ---")
    alpha_id = "visitor-alpha-492"

    # Save an event for Alpha
    payload = {
        "user_id": alpha_id,
        "message": "Please save the comedy show Sami Landri's Sami Party on 2026-11-25 19:00 at Rivoli, 334 Queen St. W., Toronto, ON (link: https://www.ticketmaster.ca/sami-landris-sami-party-toronto-ontario-11-25-2026/event/1000650B487AFB64) to my saved events.",
    }
    res = httpx.post(f"{CLOUD_RUN_URL}/chat", json=payload, timeout=90)
    print("Alpha Save Status:", res.status_code)
    for part in res.json().get("parts", []):
        if part.get("kind") == "text":
            print("Alpha Save Reply:", part.get("text", "")[:300])

    # List Alpha's saved events
    list_payload = {
        "user_id": alpha_id,
        "message": "show my saved events",
    }
    res2 = httpx.post(f"{CLOUD_RUN_URL}/chat", json=list_payload, timeout=90)
    print("Alpha List Status:", res2.status_code)
    alpha_reply = ""
    for part in res2.json().get("parts", []):
        if part.get("kind") == "text":
            alpha_reply += part.get("text", "")
    print("Alpha Saved Events List:\n", alpha_reply)
    assert "Sami Landri" in alpha_reply, "Visitor Alpha should have Sami Landri saved"
    return alpha_id


def test_visitor_beta(alpha_id: str):
    print("\n--- 3. Testing Visitor Beta (Second/Incognito Browser) ---")
    beta_id = "visitor-beta-817"

    # Beta checks saved events BEFORE saving anything
    list_payload = {
        "user_id": beta_id,
        "message": "show my saved events",
    }
    res = httpx.post(f"{CLOUD_RUN_URL}/chat", json=list_payload, timeout=90)
    print("Beta Initial List Status:", res.status_code)
    beta_initial = ""
    for part in res.json().get("parts", []):
        if part.get("kind") == "text":
            beta_initial += part.get("text", "")
    print("Beta Initial Saved Events List:\n", beta_initial)
    assert "Sami Landri" not in beta_initial, "Visitor Beta must NOT see Visitor Alpha's events!"

    # Save an event for Beta
    payload = {
        "user_id": beta_id,
        "message": "Please save the tech meetup LIMITLESS AI on 2026-11-27 10:30 at IBM Innovation Space, 16 York Street, Toronto, ON (link: https://luma.com/77qyfebw) to my saved events.",
    }
    res_save = httpx.post(f"{CLOUD_RUN_URL}/chat", json=payload, timeout=90)
    print("Beta Save Status:", res_save.status_code)
    for part in res_save.json().get("parts", []):
        if part.get("kind") == "text":
            print("Beta Save Reply:", part.get("text", "")[:300])

    # List Beta's saved events now
    res_list = httpx.post(f"{CLOUD_RUN_URL}/chat", json=list_payload, timeout=90)
    print("Beta List Status:", res_list.status_code)
    beta_saved = ""
    for part in res_list.json().get("parts", []):
        if part.get("kind") == "text":
            beta_saved += part.get("text", "")
    print("Beta Saved Events List:\n", beta_saved)
    assert "LIMITLESS AI" in beta_saved, "Visitor Beta should have LIMITLESS AI saved"
    assert "Sami Landri" not in beta_saved, "Visitor Beta must NOT have Sami Landri!"

    # Re-verify Alpha's events haven't been affected by Beta
    print("\n--- 4. Re-verifying Visitor Alpha Isolation ---")
    alpha_payload = {
        "user_id": alpha_id,
        "message": "show my saved events",
    }
    res_alpha = httpx.post(f"{CLOUD_RUN_URL}/chat", json=alpha_payload, timeout=90)
    alpha_recheck = ""
    for part in res_alpha.json().get("parts", []):
        if part.get("kind") == "text":
            alpha_recheck += part.get("text", "")
    print("Alpha Re-check List:\n", alpha_recheck)
    assert "Sami Landri" in alpha_recheck, "Visitor Alpha should still have Sami Landri"
    assert "LIMITLESS AI" not in alpha_recheck, "Visitor Alpha must NOT have Visitor Beta's LIMITLESS AI"

    print("\n✅ ISOLATION VERIFIED 100%: Each browser/visitor has independent saved events and memory!")


if __name__ == "__main__":
    test_guardrails()
    alpha_id = test_visitor_alpha()
    test_visitor_beta(alpha_id)
