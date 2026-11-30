"""Luma Tech Events tool for PulseGTA.

Parses public iCal feeds for active Toronto and Ontario tech communities
(AI, machine learning, startups, developers, hackathons).
Normalizes all events into the unified PulseGTA schema with source="Luma".
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo
import requests

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "luma_calendars.json"
_TORONTO_TZ = ZoneInfo("America/Toronto")


def _load_calendars() -> list[dict[str, Any]]:
    """Load verified Luma calendars from config file."""
    if not _CONFIG_PATH.exists():
        return []
    try:
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _parse_dt(dt_str: str) -> datetime | None:
    """Parse iCal DTSTART/DTEND string to UTC datetime."""
    if not dt_str:
        return None
    clean = dt_str.replace("Z", "").strip()
    try:
        if "T" in clean:
            dt = datetime.strptime(clean[:15], "%Y%m%dT%H%M%S")
        else:
            dt = datetime.strptime(clean[:8], "%Y%m%d")
        return dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _clean_ical_text(text: str) -> str:
    """Unescape iCal escaped characters and unfold folded lines."""
    text = re.sub(r"\r?\n[ \t]", "", text)
    text = text.replace(r"\,", ",").replace(r"\;", ";").replace(r"\\", "\\")
    return text


def _extract_price(desc: str) -> str:
    """Extract price from event description if explicitly stated, otherwise state price not listed."""
    if not desc:
        return "price not listed — see Luma page"
    desc_lower = desc.lower()
    if re.search(r"\b(free admission|free event|free to attend|tickets?:\s*free|cost:\s*free|100%\s*free|complimentary)\b", desc_lower):
        return "Free"
    m_price = re.search(r"(\$\s*\d+(?:\.\d{2})?(?:\s*[-–]\s*\$?\s*\d+(?:\.\d{2})?)?(?:\s*cad|\s*usd)?)", desc, re.I)
    if m_price:
        return m_price.group(1).strip()
    return "price not listed — see Luma page"


def _extract_venue_and_address(location: str) -> tuple[str, str]:
    """Extract clean venue name and address from iCal LOCATION.

    Marks virtual or link-only locations as 'Online'.
    """
    if not location:
        return "Online", "Online"

    loc_lower = location.lower()
    # Check if purely an online meeting or bare event URL
    if any(k in loc_lower for k in ["zoom.us", "meet.google", "teams.microsoft", "youtube.com", "online", "virtual"]):
        return "Online", "Online"
    if loc_lower.startswith("http://") or loc_lower.startswith("https://"):
        return "Online", "Online"

    parts = [p.strip() for p in location.split(",") if p.strip()]
    if not parts:
        return "Venue TBA", "Address TBA"

    venue = parts[0]
    address = location.strip()
    return venue, address


def search_tech_events(
    keyword: str = "",
    city_or_region: str = "GTA",
    start_date: str = "",
    end_date: str = "",
    size: int = 10,
) -> list[dict[str, Any]]:
    """Search for real, upcoming tech, AI, startup, and developer events from public Luma community calendars.

    Args:
        keyword: Optional search filter (e.g. 'AI', 'agents', 'founders', 'hackathon', 'demo').
        city_or_region: Region to search. Defaults to 'GTA'.
                        Pass 'Waterloo', 'Kitchener', or 'Ontario' to include or target Waterloo Region.
        start_date: Filter events starting on or after YYYY-MM-DD. Defaults to current local date.
        end_date: Filter events starting on or before YYYY-MM-DD.
        size: Maximum number of events to return (default 10, max 20).

    Returns:
        A list of normalized event dictionaries adhering to the unified schema:
        id, title, start (local time in America/Toronto), status, venue, address,
        price, url, image_url, source.
    """
    calendars = _load_calendars()
    if not calendars:
        return [{"error": "No Luma calendars configured in app/config/luma_calendars.json"}]

    now_utc = datetime.now(timezone.utc)
    target_region_lower = city_or_region.strip().lower()

    # Determine region filter
    # Default to GTA. Only include Waterloo if specifically asked for Waterloo/Kitchener/Ontario/all.
    include_gta = True
    include_waterloo = False

    if any(k in target_region_lower for k in ["waterloo", "kitchener", "kw", "cambridge"]):
        include_waterloo = True
        include_gta = False  # target specifically Waterloo
    elif any(k in target_region_lower for k in ["ontario", "all"]):
        include_waterloo = True
        include_gta = True

    # Filter calendar list by target regions
    active_cals = []
    for cal in calendars:
        c_reg = cal.get("region", "")
        if c_reg == "GTA" and include_gta:
            active_cals.append(cal)
        elif c_reg == "Waterloo Region" and include_waterloo:
            active_cals.append(cal)

    if not active_cals:
        active_cals = [c for c in calendars if c.get("region") == "GTA"]

    # Date bounds
    filter_start_utc = None
    if start_date.strip():
        try:
            filter_start_utc = datetime.strptime(start_date.strip()[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            pass

    filter_end_utc = None
    if end_date.strip():
        try:
            # End of day 23:59:59
            filter_end_utc = datetime.strptime(end_date.strip()[:10] + " 23:59:59", "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            pass

    results: list[dict[str, Any]] = []
    seen_uids: set[str] = set()
    seen_titles_dates: set[tuple[str, str]] = set()
    kw_lower = keyword.strip().lower()

    for cal in active_cals:
        feed_url = cal.get("ical_url")
        if not feed_url:
            continue

        try:
            resp = requests.get(feed_url, timeout=8)
            if resp.status_code != 200:
                continue

            unfolded = _clean_ical_text(resp.text)
            event_blocks = unfolded.split("BEGIN:VEVENT")

            for block in event_blocks[1:]:
                def get_field(name: str) -> str:
                    m = re.search(rf"^{name}(?:;[^:]+)?:(.*)$", block, re.M)
                    return m.group(1).strip() if m else ""

                uid = get_field("UID")
                # Deduplicate by event UID
                uid_clean = uid.split("@")[0] if "@" in uid else uid
                if uid_clean and uid_clean in seen_uids:
                    continue

                dtstart_raw = get_field("DTSTART")
                event_utc = _parse_dt(dtstart_raw)
                if not event_utc:
                    continue

                # Rule: ONLY future events
                if event_utc < now_utc:
                    continue

                # Apply date filters
                if filter_start_utc and event_utc < filter_start_utc:
                    continue
                if filter_end_utc and event_utc > filter_end_utc:
                    continue

                summary = get_field("SUMMARY")
                if not summary:
                    continue

                desc = get_field("DESCRIPTION")
                location = get_field("LOCATION")

                # Keyword search across title, description, and location
                if kw_lower:
                    search_corpus = f"{summary} {desc} {location}".lower()
                    if kw_lower not in search_corpus:
                        continue

                # Local time in America/Toronto
                local_dt = event_utc.astimezone(_TORONTO_TZ)
                start_str = local_dt.strftime("%Y-%m-%d %H:%M")
                date_str = local_dt.strftime("%Y-%m-%d")

                # Deduplicate by (normalized title, date) across different calendars
                norm_title = re.sub(r"[^a-z0-9]", "", summary.lower())
                title_date_key = (norm_title, date_str)
                if title_date_key in seen_titles_dates:
                    continue

                if uid_clean:
                    seen_uids.add(uid_clean)
                seen_titles_dates.add(title_date_key)

                # Extract event URL from description (Luma includes 'https://luma.com/...') or construct from UID
                m_url = re.search(r"https?://(?:lu\.ma|luma\.com)/[a-zA-Z0-9_\-]+", desc)
                if m_url:
                    url = m_url.group(0)
                elif uid_clean.startswith("evt-"):
                    url = f"https://lu.ma/event/{uid_clean}"
                else:
                    url = cal.get("page_url", "https://lu.ma")

                venue, address = _extract_venue_and_address(location)
                price_str = _extract_price(desc)

                results.append({
                    "id": f"luma_{uid_clean}" if uid_clean else f"luma_{hash(summary)}",
                    "title": summary,
                    "start": start_str,
                    "status": "confirmed",
                    "venue": venue,
                    "address": address,
                    "price": price_str,
                    "url": url,
                    "image_url": None,  # iCal feeds have no authentic image URLs; do not invent fake ones
                    "source": "Luma",
                    "description": desc.strip(),
                })

        except Exception:
            continue

    # Sort upcoming events chronologically
    results.sort(key=lambda x: x.get("start", ""))
    return results[:size]
