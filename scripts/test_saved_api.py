"""Test suite for direct Firestore saved events API in frontend/main.py."""

import uuid
from fastapi.testclient import TestClient
from frontend.main import app

client = TestClient(app)

def run_tests():
    test_user_1 = f"pulse-user-test1-{uuid.uuid4().hex[:8]}"
    test_user_2 = f"pulse-user-test2-{uuid.uuid4().hex[:8]}"
    print(f"Testing with test user 1: {test_user_1}")
    print(f"Testing with test user 2: {test_user_2}")

    # 1. Validation tests for POST /api/saved
    print("\n--- Testing POST /api/saved Validation ---")
    
    # 1a. Invalid user_id format
    res = client.post("/api/saved", json={
        "user_id": "bad user with spaces!",
        "title": "Test Comedy Night",
        "start": "2026-11-28 20:00",
        "url": "https://example.com/event",
        "source": "Ticketmaster"
    })
    assert res.status_code == 422, f"Expected 422, got {res.status_code}: {res.text}"
    print("✓ Caught invalid user_id format (422)")

    # 1b. Missing required field (source)
    res = client.post("/api/saved", json={
        "user_id": test_user_1,
        "title": "Test Comedy Night",
        "start": "2026-11-28 20:00",
        "url": "https://example.com/event"
    })
    assert res.status_code == 422, f"Expected 422, got {res.status_code}: {res.text}"
    print("✓ Caught missing required field 'source' (422)")

    # 1c. Invalid URL (not http/https)
    res = client.post("/api/saved", json={
        "user_id": test_user_1,
        "title": "Test Comedy Night",
        "start": "2026-11-28 20:00",
        "url": "ftp://bad-url.com",
        "source": "Ticketmaster"
    })
    assert res.status_code == 422, f"Expected 422, got {res.status_code}: {res.text}"
    print("✓ Caught non-http(s) URL (422)")

    # 2. Valid save for User 1
    print("\n--- Testing Valid POST /api/saved ---")
    event_payload_1 = {
        "user_id": test_user_1,
        "title": "The Second City Toronto: Best of The Second City",
        "start": "2026-11-28 19:30",
        "venue": "The Second City Toronto",
        "address": "1 York St, Toronto, ON",
        "url": "https://www.ticketmaster.ca/event/12345",
        "source": "Ticketmaster",
        "price": "CAD 39.00 - CAD 59.00",
        "notes": "Direct bookmark test"
    }
    res = client.post("/api/saved", json=event_payload_1)
    assert res.status_code == 200, f"Expected 200, got {res.status_code}: {res.text}"
    data1 = res.json()
    assert data1["status"] == "success"
    event_id_1 = data1["event"]["id"]
    print(f"✓ Event 1 saved successfully: doc_id = {event_id_1}")

    # Save a second event for User 1 (earlier date to test sorting)
    event_payload_2 = {
        "user_id": test_user_1,
        "title": "AI Builders Toronto Meetup",
        "start": "2026-11-25 18:00",
        "venue": "Mozilla Toronto",
        "address": "366 Adelaide St W",
        "url": "https://lu.ma/ai-builders-toronto",
        "source": "Luma",
        "price": "price not listed",
        "notes": ""
    }
    res = client.post("/api/saved", json=event_payload_2)
    assert res.status_code == 200
    data2 = res.json()
    event_id_2 = data2["event"]["id"]
    print(f"✓ Event 2 saved successfully: doc_id = {event_id_2}")

    # 3. Test GET /api/saved
    print("\n--- Testing GET /api/saved ---")
    res = client.get(f"/api/saved?user_id={test_user_1}")
    assert res.status_code == 200
    get_data = res.json()
    assert get_data["count"] == 2
    events = get_data["events"]
    # Check sorting by start date: Nov 25 must come before Nov 28
    assert events[0]["id"] == event_id_2, "Expected earlier event first"
    assert events[1]["id"] == event_id_1, "Expected later event second"
    print(f"✓ Retrieved 2 saved events for {test_user_1}, correctly sorted by date.")

    # 4. Test User 2 isolation (must see empty list)
    print("\n--- Testing User Isolation (User 2) ---")
    res2 = client.get(f"/api/saved?user_id={test_user_2}")
    assert res2.status_code == 200
    assert res2.json()["count"] == 0
    assert res2.json()["events"] == []
    print(f"✓ User 2 sees 0 events (clean isolation).")

    # 5. Test DELETE /api/saved/{event_id}
    print("\n--- Testing DELETE /api/saved/{event_id} ---")
    # 5a. User 2 trying to delete User 1's event -> 403 Forbidden
    res = client.delete(f"/api/saved/{event_id_1}?user_id={test_user_2}")
    assert res.status_code == 403, f"Expected 403, got {res.status_code}: {res.text}"
    print(f"✓ Forbidden when another user attempts to delete: {res.json()}")

    # 5b. Non-existent event -> 404
    res = client.delete(f"/api/saved/nonexistent_doc_id_999?user_id={test_user_1}")
    assert res.status_code == 404
    print("✓ 404 returned for non-existent event.")

    # 5c. User 1 deletes event 1 -> 200
    res = client.delete(f"/api/saved/{event_id_1}?user_id={test_user_1}")
    assert res.status_code == 200
    assert res.json()["status"] == "deleted"
    print(f"✓ Successfully deleted event 1: {event_id_1}")

    # 5d. Confirm only event 2 remains in GET
    res = client.get(f"/api/saved?user_id={test_user_1}")
    assert res.status_code == 200
    remaining = res.json()["events"]
    assert len(remaining) == 1
    assert remaining[0]["id"] == event_id_2
    print(f"✓ Confirmed 1 event remains after deletion.")

    # Cleanup: delete event 2
    res = client.delete(f"/api/saved/{event_id_2}?user_id={test_user_1}")
    assert res.status_code == 200
    print(f"✓ Cleanup: deleted event 2.")

    # Final check: count should be 0
    res = client.get(f"/api/saved?user_id={test_user_1}")
    assert res.json()["count"] == 0
    print(f"✓ Final count is 0. All backend API tests PASSED!\n")

if __name__ == "__main__":
    run_tests()
