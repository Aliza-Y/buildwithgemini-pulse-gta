"""User Saved Events Firestore tools for PulseGTA.

Allows users to bookmark, save, and retrieve real events to/from their personal
Firestore itinerary ('saved_events' collection).
"""

from datetime import datetime, timezone
from typing import Any
import google.auth
from google.cloud import firestore
from google.adk.tools import ToolContext

FIRESTORE_PROJECT = "project-869223d4-d271-4096-be9"


def _get_db():
    creds, _ = google.auth.default(
        scopes=[
            "https://www.googleapis.com/auth/datastore",
            "https://www.googleapis.com/auth/cloud-platform",
        ]
    )
    return firestore.Client(project=FIRESTORE_PROJECT, credentials=creds)


def save_event(
    title: str,
    start: str,
    venue: str,
    url: str,
    price: str = "price not listed",
    address: str = "",
    notes: str = "",
    source: str = "",
    user_id: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Save an event to the user's personal weekend plan / bookmarked events in Firestore.

    Args:
        title: Title of the event to save.
        start: Date and time of the event (e.g. '2026-11-14 19:00').
        venue: Venue name (e.g. 'Scotiabank Arena', 'Downsview Park').
        url: Direct link to the event or ticketing page.
        price: Price or admission details.
        address: Address or city of the venue.
        notes: Optional personal notes (e.g. 'Going with friends', 'Take TTC Line 1').
        source: Source of the event (e.g. 'Ticketmaster', 'Luma', 'Web').
        user_id: Optional user identifier override.
        tool_context: Injected by ADK to provide the authenticated session/visitor context.

    Returns:
        Confirmation dictionary with saved event details.
    """
    resolved_user_id = (
        (tool_context.user_id if tool_context and getattr(tool_context, "user_id", None) else None)
        or user_id
        or "web-user"
    )

    db = _get_db()
    event_slug = "".join(c for c in title.lower() if c.isalnum() or c == " ").replace(" ", "-")[:40]
    date_clean = start[:10].replace("-", "") if len(start) >= 10 else "date"
    doc_id = f"{resolved_user_id}_{date_clean}_{event_slug}"

    data = {
        "user_id": resolved_user_id,
        "title": title,
        "start": start,
        "venue": venue,
        "address": address,
        "url": url,
        "price": price,
        "notes": notes,
        "source": source,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }

    db.collection("saved_events").document(doc_id).set(data)
    return {
        "status": "success",
        "doc_id": doc_id,
        "user_id": resolved_user_id,
        "title": title,
        "message": f"Successfully saved '{title}' ({start} at {venue}) to your weekend plan.",
    }


def list_saved_events(
    user_id: str | None = None,
    tool_context: ToolContext | None = None,
) -> list[dict[str, Any]]:
    """Retrieve all events saved / bookmarked by the user in their Firestore weekend plan.

    Args:
        user_id: Optional user identifier override.
        tool_context: Injected by ADK to provide the authenticated session/visitor context.

    Returns:
        List of saved event dictionaries.
    """
    resolved_user_id = (
        (tool_context.user_id if tool_context and getattr(tool_context, "user_id", None) else None)
        or user_id
        or "web-user"
    )

    db = _get_db()
    docs = db.collection("saved_events").where("user_id", "==", resolved_user_id).stream()

    saved = []
    for d in docs:
        item = d.to_dict()
        item["id"] = d.id
        saved.append(item)

    saved.sort(key=lambda x: x.get("start", ""))
    return saved
