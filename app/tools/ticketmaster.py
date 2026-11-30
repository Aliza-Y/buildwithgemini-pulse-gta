"""Ticketmaster Discovery API v2 tool for PulseGTA.

Fetches 100% real live events across Ontario / GTA (Sports, Music, Comedy,
Arts & Theatre, Family). Respects Ticketmaster's 5 requests/sec rate limit.
Excludes non-event items (parking, upgrades, plus-ups, packages) and cancelled events.
"""

from datetime import datetime, timezone
import os
import re
import threading
import time
from typing import Any
from zoneinfo import ZoneInfo
import requests

# Rate limiter: Maximum 5 requests per second (0.22s minimum interval)
_RATE_LIMIT_LOCK = threading.Lock()
_LAST_REQUEST_TIME = 0.0
_MIN_INTERVAL = 0.22

# Keywords in event names that identify non-event listings or add-on packages
_NON_EVENT_NAME_PATTERNS = [
    r"\bplus\s*ups?\b",
    r"\bfan\s*access\b",
    r"\bparking\b",
    r"\bupgrade\b",
    r"\bvip\s*add-?on\b",
    r"\badd-?on\b",
    r"\bgift\s*card\b",
    r"\bfast\s*lane\b",
    r"\blounge\s*access\b",
    r"\bmerchandise\b",
    r"\bshuttle\b",
    r"\btailgate\s*pass\b",
    r"\bhotel\s*package\b",
    r"\bexperience\s*pass\b",
    r"\bclub\s*access\b",
]

_TORONTO_TZ = ZoneInfo("America/Toronto")


def _rate_limit():
    global _LAST_REQUEST_TIME
    with _RATE_LIMIT_LOCK:
        now = time.time()
        elapsed = now - _LAST_REQUEST_TIME
        if elapsed < _MIN_INTERVAL:
            time.sleep(_MIN_INTERVAL - elapsed)
        _LAST_REQUEST_TIME = time.time()


def _format_iso_datetime(dt_str: str, is_end: bool = False) -> str:
    """Ensure date/time string is in Ticketmaster-compatible UTC ISO format (YYYY-MM-DDTHH:mm:ssZ)."""
    if not dt_str:
        return ""
    dt_str = dt_str.strip()
    if dt_str.endswith("Z"):
        return dt_str
    if re.match(r"^\d{4}-\d{2}-\d{2}$", dt_str):
        time_part = "23:59:59Z" if is_end else "00:00:00Z"
        return f"{dt_str}T{time_part}"
    if "T" in dt_str and not dt_str.endswith("Z"):
        return f"{dt_str}Z"
    return dt_str


def _is_non_event(ev: dict[str, Any]) -> bool:
    """Check whether a Ticketmaster entry is a non-event (parking, add-on, upgrade, etc.)."""
    # 1. Check top-level type
    top_type = str(ev.get("type", "")).lower()
    if top_type in ["parking", "upsell", "merchandise"]:
        return True

    # 2. Check classifications (segment, type, subType)
    classifications = ev.get("classifications", []) or []
    for cls in classifications:
        seg_name = cls.get("segment", {}).get("name", "").lower()
        type_name = cls.get("type", {}).get("name", "").lower()
        subtype_name = cls.get("subType", {}).get("name", "").lower()
        if type_name in ["upsell", "parking", "special entry"]:
            return True
        if subtype_name in ["special entry", "parking", "upsell"]:
            return True
        if seg_name in ["miscellaneous"] and ("entry" in subtype_name or "access" in type_name):
            return True

    # 3. Check name against non-event keyword patterns
    name = ev.get("name", "")
    for pat in _NON_EVENT_NAME_PATTERNS:
        if re.search(pat, name, re.IGNORECASE):
            return True

    return False


def _pick_best_image(images: list[dict[str, Any]]) -> str | None:
    """Select the highest quality 16:9 or primary event photo from Ticketmaster images."""
    if not images:
        return None
    sixteen_nine = [img for img in images if img.get("ratio") == "16_9" and img.get("url")]
    if sixteen_nine:
        sixteen_nine.sort(key=lambda x: x.get("width", 0), reverse=True)
        return sixteen_nine[0]["url"]
    valid = [img for img in images if img.get("url")]
    if valid:
        valid.sort(key=lambda x: x.get("width", 0), reverse=True)
        return valid[0]["url"]
    return None


def _format_price(price_ranges: list[dict[str, Any]] | None) -> str:
    """Format Ticketmaster price ranges cleanly or return 'price not listed'."""
    if not price_ranges:
        return "price not listed"
    try:
        pr = price_ranges[0]
        min_p = pr.get("min")
        max_p = pr.get("max")
        curr = pr.get("currency", "CAD")
        if min_p is not None and max_p is not None:
            if min_p == max_p:
                return f"${min_p:.2f} {curr}"
            return f"${min_p:.2f} – ${max_p:.2f} {curr}"
        elif min_p is not None:
            return f"From ${min_p:.2f} {curr}"
        elif max_p is not None:
            return f"Up to ${max_p:.2f} {curr}"
    except Exception:
        pass
    return "price not listed"


def search_ticketmaster(
    keyword: str = "",
    classificationName: str = "",
    city: str = "Toronto",
    stateCode: str = "ON",
    countryCode: str = "CA",
    startDateTime: str = "",
    endDateTime: str = "",
    size: int = 10,
) -> list[dict[str, Any]]:
    """Search for real, live upcoming events via Ticketmaster Discovery API v2.

    Automatically filters out past events, cancelled events, and non-event add-ons
    (parking, Plus-Ups, upgrades, VIP packages).

    Args:
        keyword: Optional search keyword (e.g. 'Raptors', 'comedy', 'Matt Rife').
        classificationName: Optional category filter. Common values:
                            'Music', 'Sports', 'Arts & Theatre', 'Comedy', 'Family'.
        city: City name, defaults to 'Toronto'. Can be empty if searching by stateCode.
        stateCode: Province/state code, defaults to 'ON' (Ontario).
        countryCode: Country code, defaults to 'CA' (Canada).
        startDateTime: Filter events on or after this date/time. Defaults to current time
                       so past or already-started events are automatically excluded.
        endDateTime: Optional filter for events on or before this date/time.
        size: Number of valid events to return (default 10, max 20).

    Returns:
        A list of normalized event dictionaries adhering to the unified schema:
        id, title, start (local time in America/Toronto), status, venue, address,
        price, url, image_url, source.
    """
    api_key = os.getenv("TICKETMASTER_API_KEY")
    if not api_key:
        return [{"error": "TICKETMASTER_API_KEY environment variable is not set."}]

    # 1. Default startDateTime to current UTC time if not specified
    if not startDateTime.strip():
        start_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        start_iso = _format_iso_datetime(startDateTime, is_end=False)

    params: dict[str, Any] = {
        "apikey": api_key,
        "countryCode": countryCode,
        "startDateTime": start_iso,
        "sort": "date,asc",
        "size": min(max(size * 2, 10), 50),  # Fetch extra to account for filtered add-ons
    }

    if city.strip():
        params["city"] = city.strip()
    elif stateCode.strip():
        params["stateCode"] = stateCode.strip()

    if keyword.strip():
        params["keyword"] = keyword.strip()

    if classificationName.strip():
        params["classificationName"] = classificationName.strip()

    end_iso = _format_iso_datetime(endDateTime, is_end=True)
    if end_iso:
        params["endDateTime"] = end_iso

    _rate_limit()

    try:
        resp = requests.get(
            "https://app.ticketmaster.com/discovery/v2/events.json",
            params=params,
            timeout=10,
        )
        if resp.status_code != 200:
            return [{
                "error": f"Ticketmaster API returned HTTP {resp.status_code}: {resp.text[:200]}"
            }]

        data = resp.json()
        events_raw = data.get("_embedded", {}).get("events", [])
        if not events_raw:
            return []

        results: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str, str]] = set()

        for ev in events_raw:
            # 2. Exclude non-event listings (parking, upgrades, plus-ups, add-ons)
            if _is_non_event(ev):
                continue

            # 3. Check status and exclude cancelled events
            dates = ev.get("dates", {})
            status_code = dates.get("status", {}).get("code", "onsale").lower()
            if status_code in ["cancelled", "canceled"]:
                continue

            # 4. Extract local start time (America/Toronto)
            start_info = dates.get("start", {})
            local_date = start_info.get("localDate", "")
            local_time = start_info.get("localTime", "")

            # If UTC dateTime is provided, verify local time in America/Toronto
            utc_datetime_str = start_info.get("dateTime")
            if utc_datetime_str:
                try:
                    utc_dt = datetime.fromisoformat(utc_datetime_str.replace("Z", "+00:00"))
                    local_dt = utc_dt.astimezone(_TORONTO_TZ)
                    start_str = local_dt.strftime("%Y-%m-%d %H:%M")
                    local_date = local_dt.strftime("%Y-%m-%d")
                except Exception:
                    start_str = f"{local_date} {local_time[:5]}" if local_time else local_date
            else:
                start_str = f"{local_date} {local_time[:5]}" if local_time else local_date

            venues = ev.get("_embedded", {}).get("venues", [])
            venue_obj = venues[0] if venues else {}
            venue_name = venue_obj.get("name", "Venue TBA")

            addr_line1 = venue_obj.get("address", {}).get("line1", "")
            venue_city = venue_obj.get("city", {}).get("name", "")
            venue_state = venue_obj.get("state", {}).get("stateCode", "")
            addr_parts = [p for p in [addr_line1, venue_city, venue_state] if p]
            address_str = ", ".join(addr_parts) if addr_parts else "Address TBA"

            # 5. Deduplicate by (normalized_title, local_date, venue)
            title = ev.get("name", "Untitled Event").strip()
            norm_title = re.sub(r"[^a-z0-9]", "", title.lower())
            dedup_key = (norm_title, local_date, venue_name.lower().strip())
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            price_str = _format_price(ev.get("priceRanges"))
            image_url = _pick_best_image(ev.get("images", []))

            results.append({
                "id": f"tm_{ev.get('id')}",
                "title": title,
                "start": start_str,
                "status": status_code,
                "venue": venue_name,
                "address": address_str,
                "price": price_str,
                "url": ev.get("url", ""),
                "image_url": image_url,
                "source": "Ticketmaster",
                "description": ev.get("info") or ev.get("pleaseNote") or "",
            })

            if len(results) >= size:
                break

        return results

    except Exception as e:
        return [{"error": f"Failed to query Ticketmaster API: {str(e)}"}]
