"""Web Event Search Tool for PulseGTA with Strict HTTP & Page Verification.

Runs an internal ADK sub-agent grounded with Google Search.
All candidate URLs are verified against grounding metadata and fetched over HTTP:
- Rejects non-200 responses.
- Rejects generic listing pages, directories, aggregator/roundup pages, and homepages.
- Drops client-side JS-rendered pages (e.g. TPL BiblioCommons) where the event
  title and date do not appear in the server-returned HTML text.
- Rejects ungrounded / model-invented URLs.
- Supports recurring schedules (e.g. 'Every Saturday, 9:00 AM' for parkrun).
- Returns pure JSON of 100% verified events.
"""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import urllib.parse
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

import httpx
from google.adk.agents import Agent
from google.adk.models import Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import google_search
from google.genai import types

WEB_SEARCH_AGENT_INSTRUCTION = """\
You are an expert Ontario web event researcher. Your task is to use Google Search to find real, currently scheduled upcoming events in the Greater Toronto Area (GTA) and Ontario.

Use this capability ONLY for gaps:
- Free community events, parkruns, library programs, and neighborhood festivals
- Tech meetups (Meetup.com events, community developer groups, university clubs)
- University showcases & demo days (University of Toronto, Waterloo, TMU, York)
- Local cultural gatherings and markets

STRICT MANDATORY RULES:
1. Ground every result in Google Search grounding chunks. NEVER invent dates, venues, titles, or links.
2. Every single event MUST have an authentic, direct event page URL from the search results.
3. REJECT and DROP any generic URLs: no homepages, no general directory/listing pages, no listicle or roundup sites.
4. Output ONLY a valid JSON array of event objects conforming to this schema:
[
  {
    "id": "web_<short_slug>",
    "title": "Exact Event Title",
    "start": "YYYY-MM-DD HH:MM",
    "status": null,
    "venue": "Venue Name",
    "address": "Street Address, City, ON",
    "price": "Free" or "$XX CAD" or "price not listed — see source",
    "url": "https://...",
    "image_url": null,
    "source": "Web"
  }
]
"""

# Internal sub-agent equipped with Google Search grounding
web_search_subagent = Agent(
    name="web_event_search_subagent",
    model=Gemini(model="gemini-3.8-flash"),
    instruction=WEB_SEARCH_AGENT_INSTRUCTION,
    tools=[google_search],
)


def is_specific_event_page(url_str: str) -> bool:
    """Verify that a URL points to a specific event page, not a directory, roundup, or homepage."""
    try:
        parsed = urllib.parse.urlparse(url_str)
    except Exception:
        return False

    path = parsed.path.rstrip("/")
    if not path or path in ["", "/", "/en", "/fr", "/index.html"]:
        return False

    path_lower = path.lower()
    netloc_lower = parsed.netloc.lower()

    # Reject known list-style sites and aggregators
    aggregator_domains = [
        "kidsoutandabout.com",
        "todocanada.ca",
        "curiocity.com",
        "narcity.com",
        "blogto.com",
        "overtkat.com",
        "destinationtoronto.com",
        "seetorontonow.com",
        "familyfuncanada.com",
    ]
    for dom in aggregator_domains:
        if dom in netloc_lower:
            return False

    # Generic directory, roundup, list, or search patterns
    bad_patterns = [
        r"^/events/?$",
        r"/v2/events",
        r"^/calendar/?$",
        r"^/all-events/?$",
        r"^/upcoming-events/?$",
        r"things-to-do",
        r"free-things",
        r"/content/.*weekend",
        r"/content/.*free",
        r"best-",
        r"/guide",
        r"guide/",
        r"roundup",
        r"/top-\d+",
        r"what-to-do",
        r"places-to-visit",
        r"weekend-getaway",
        r"/browse",
        r"/search",
        r"/category/",
        r"/categories/",
        r"/tag/",
        r"/tags/",
        r"/topic/",
        r"/listing",
    ]
    for pat in bad_patterns:
        if re.search(pat, path_lower):
            return False

    # Eventbrite: must have /e/<slug-id>, reject /d/ (directory/search) or /o/ (organizer profile)
    if "eventbrite" in netloc_lower:
        if "/d/" in path_lower or "/o/" in path_lower or not re.search(r"/e/[^/]+", path_lower):
            return False

    # Meetup: must have /events/<id>, reject group homepage
    if "meetup.com" in netloc_lower:
        if "/events/" not in path_lower or path_lower.endswith("/events"):
            return False

    # Luma: lu.ma/<id> where id is not explore/pricing/calendar
    if "lu.ma" in netloc_lower or "luma.com" in netloc_lower:
        parts = [p for p in path_lower.split("/") if p]
        if not parts or parts[0] in ["explore", "pricing", "create", "signin", "login", "calendar"]:
            return False

    # Toronto Public Library / BiblioCommons: reject generic event listings
    if "bibliocommons.com" in netloc_lower or "torontopubliclibrary.ca" in netloc_lower:
        if "/events" in path_lower and not re.search(r"/events/\d+", path_lower):
            return False

    return True


def check_is_aggregator_html(html_raw: str, netloc: str) -> bool:
    """Check if the page HTML lists multiple unrelated events (e.g. roundup/aggregator)."""
    # Allow dedicated ticketing/event platforms that have recommendations in footer
    if any(plat in netloc for plat in ["eventbrite", "ticketmaster", "lu.ma", "luma.com", "ticketweb"]):
        return False

    html_lower = html_raw.lower()

    # Look for listicle / roundup headings like '1. ', '2. ', '3. ' or multiple event sections
    roundup_phrases = [
        "things to do this weekend",
        "things to do in toronto this weekend",
        "free things to do",
        "weekend roundup",
        "here are the top events",
        "events happening this weekend",
        "events across the city",
        "events in the gta this weekend",
        "upcoming events in toronto",
        "annual holiday guide",
        "family fun this weekend",
    ]
    for phrase in roundup_phrases:
        if phrase in html_lower:
            return True

    # Count distinct event blocks or numbered items in headings
    date_headers = re.findall(
        r"<(?:h[2-4]|strong|b)[^>]*>\s*(?:[1-9]\d?[\.\)]\s+|(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2})",
        html_lower,
    )
    if len(date_headers) >= 3:
        return True

    return False


def check_is_grounded_url(
    url: str,
    grounding_redirects: set[str],
    web_queries: list[str],
    rendered_html: str,
) -> bool:
    """Verify that a candidate URL comes from Google Search grounding metadata."""
    if url.startswith("https://vertexaisearch.cloud.google.com/grounding-api-redirect/"):
        return True
    if url in grounding_redirects:
        return True

    try:
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc.lower().replace("www.", "")
    except Exception:
        return False

    if not domain:
        return False

    domain_stem = domain.split(".")[0]
    stopwords = {"event", "events", "toronto", "weekend", "free", "ontario", "city", "canada", "content", "news", "html"}
    path_words = [w for w in re.split(r"[^a-z0-9]", parsed.path.lower()) if len(w) > 3 and w not in stopwords]

    # Check if domain appears in grounding rendered content or web queries
    if domain in rendered_html.lower() or (len(domain_stem) > 3 and domain_stem in rendered_html.lower()):
        return True

    for q in web_queries:
        q_lower = q.lower()
        if domain in q_lower or (len(domain_stem) > 3 and domain_stem in q_lower):
            return True
        for pw in path_words:
            if pw in q_lower:
                return True

    return False


def clean_html_text(html: str) -> str:
    """Strip script, style, and HTML tags to get searchable text."""
    text = re.sub(r"<(script|style)[^>]*>[\s\S]*?</\1>", " ", html, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text)


def check_title_in_text(title: str, text_lower: str) -> bool:
    """Verify that the event title or its core keywords appear in the page text."""
    title_clean = re.sub(r"[^a-z0-9\s]", " ", title.lower()).strip()
    stopwords = {"with", "from", "this", "that", "your", "about", "toronto", "ontario", "annual", "free", "expo"}
    words = [w for w in title_clean.split() if len(w) > 3 and w not in stopwords]
    if not words:
        words = [w for w in title_clean.split() if len(w) > 2]
    if not words:
        return title_clean in text_lower

    if title_clean in text_lower:
        return True

    found_count = sum(1 for w in words if w in text_lower)
    return (found_count / len(words)) >= 0.70


def check_date_in_text(date_str: str, text_lower: str) -> bool:
    """Verify that the date appears in the page text."""
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
    except Exception:
        return False

    year = str(dt.year)
    month_name = dt.strftime("%B").lower()
    month_short = dt.strftime("%b").lower()
    day = str(dt.day)
    day_pad = f"{dt.day:02d}"

    if year not in text_lower:
        return False

    date_patterns = [
        f"{month_name} {day}",
        f"{month_name} {day_pad}",
        f"{month_short} {day}",
        f"{month_short} {day_pad}",
        f"{month_short}. {day}",
        f"{day} {month_name}",
        f"{day} {month_short}",
        f"{dt.month}/{day}",
        f"{dt.month:02d}/{day_pad}",
        f"{dt.month:02d}-{day_pad}",
    ]
    return any(p in text_lower for p in date_patterns)


def extract_recurring_schedule(text_raw: str) -> str | None:
    """Extract recurring schedule from text (e.g. 'Every Saturday at 9:00am')."""
    m = re.search(
        r"\bevery\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?(?:\s+(?:at|,)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?))?\b",
        text_raw,
        re.I,
    )
    if m:
        day = m.group(1).capitalize()
        time_part = m.group(2)
        if time_part:
            time_clean = time_part.strip().upper()
            if "AM" in time_clean and not time_clean.endswith(" AM"):
                time_clean = time_clean.replace("AM", " AM").strip()
            elif "PM" in time_clean and not time_clean.endswith(" PM"):
                time_clean = time_clean.replace("PM", " PM").strip()
            return f"Every {day}, {time_clean}"
        return f"Every {day}"

    m2 = re.search(
        r"\bweekly\s+(?:on\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?(?:\s+(?:at|,)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?))?\b",
        text_raw,
        re.I,
    )
    if m2:
        day = m2.group(1).capitalize()
        time_part = m2.group(2)
        if time_part:
            time_clean = time_part.strip().upper()
            if "AM" in time_clean and not time_clean.endswith(" AM"):
                time_clean = time_clean.replace("AM", " AM").strip()
            elif "PM" in time_clean and not time_clean.endswith(" PM"):
                time_clean = time_clean.replace("PM", " PM").strip()
            return f"Every {day}, {time_clean}"
        return f"Every {day}"

    return None


def extract_page_start_time(text: str, default_start: str) -> str:
    """Extract actual start time from page content if explicitly stated (e.g. '6 to 11 p.m.')."""
    m = re.search(
        r'\b(?:from\s+)?(\d{1,2})(?::(\d{2}))?\s*(?:to\s*\d{1,2}(?::\d{2})?\s*)?(a\.m\.|p\.m\.|am|pm)(?!\w)',
        text,
        re.I,
    )
    if m:
        hr = int(m.group(1))
        mn = int(m.group(2) or 0)
        ampm = m.group(3).lower().replace(".", "")
        if ampm == "pm" and hr < 12:
            hr += 12
        elif ampm == "am" and hr == 12:
            hr = 0
        date_part = default_start[:10] if len(default_start) >= 10 else ""
        if date_part:
            return f"{date_part} {hr:02d}:{mn:02d}"
    return default_start


def extract_json_ld_event(html: str, target_title: str) -> dict[str, Any] | None:
    """Extract schema.org Event structured data if present and matching target title."""
    scripts = re.findall(r'<script\s+type=[\"\']application/ld\+json[\"\'][^>]*>([\s\S]*?)</script>', html, re.I)
    for s in scripts:
        s_clean = s.strip()
        if not s_clean:
            continue
        try:
            data = json.loads(s_clean)
        except Exception:
            continue

        nodes: list[dict[str, Any]] = []

        def collect_nodes(n: Any):
            if isinstance(n, list):
                for x in n:
                    collect_nodes(x)
            elif isinstance(n, dict):
                if "@graph" in n and isinstance(n["@graph"], list):
                    for x in n["@graph"]:
                        collect_nodes(x)
                nodes.append(n)

        collect_nodes(data)

        for node in nodes:
            t = node.get("@type", "")
            types = [t] if isinstance(t, str) else (t if isinstance(t, list) else [])
            is_event = any(isinstance(x, str) and (x == "Festival" or x.endswith("Event") or "Event" in x or "Festival" in x) for x in types)
            if not is_event:
                continue

            name = html_lib.unescape(str(node.get("name", ""))).strip()
            if not name:
                continue

            # Title matching check against target_title
            if not (check_title_in_text(target_title, name.lower()) or check_title_in_text(name, target_title.lower())):
                continue

            # Start date
            start_date_raw = str(node.get("startDate", "")).strip()

            # Location / Address
            loc = node.get("location")
            venue_name = ""
            address_str = ""
            if isinstance(loc, dict):
                venue_name = str(loc.get("name", "")).strip()
                addr = loc.get("address", "")
                if isinstance(addr, dict):
                    parts = [addr.get("streetAddress"), addr.get("addressLocality"), addr.get("addressRegion"), addr.get("postalCode")]
                    address_str = ", ".join(str(p).strip() for p in parts if p)
                elif isinstance(addr, str):
                    address_str = addr.strip()
            elif isinstance(loc, str):
                venue_name = loc.strip()

            # Offers / Price
            price_str = None
            price_evidence = None
            offers = node.get("offers")
            if offers:
                offer_list = offers if isinstance(offers, list) else [offers]
                for off in offer_list:
                    if isinstance(off, dict):
                        p = off.get("price")
                        curr = off.get("priceCurrency") or "CAD"
                        if p is not None:
                            p_s = str(p).strip().lower()
                            if p_s in ("0", "0.0", "0.00", "free"):
                                price_str = "Free"
                                price_evidence = f"JSON-LD offers.price: {p}"
                                break
                            else:
                                try:
                                    p_num = float(p_s)
                                    price_str = f"${p_num:.2f} {curr}"
                                except ValueError:
                                    price_str = f"${p_s} {curr}"
                                price_evidence = f"JSON-LD offers.price: {price_str}"
                                break
                        elif off.get("lowPrice") is not None:
                            lp = str(off.get("lowPrice")).strip().lower()
                            if lp in ("0", "0.0", "0.00", "free"):
                                price_str = "Free"
                                price_evidence = f"JSON-LD offers.lowPrice: {lp}"
                                break
                            else:
                                price_str = f"${lp} {curr}"
                                price_evidence = f"JSON-LD offers.lowPrice: {price_str}"
                                break

            return {
                "name": name,
                "startDate": start_date_raw,
                "venue": venue_name,
                "address": address_str,
                "price": price_str,
                "price_evidence": price_evidence,
                "description": node.get("description", ""),
            }

    return None


VOID_HTML_ELEMENTS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr"
}


class MainContentExtractor(HTMLParser):
    """HTML parser that strips nav, header, footer, sidebars, widgets, recent posts, and ads."""

    def __init__(self):
        super().__init__()
        self.ignore_depth = 0
        self.text_parts: list[str] = []
        self.ignored_tags = {
            "script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "form"
        }
        self.bad_pattern = re.compile(
            r"(?<!has-)(?<!with-)\b(?:sidebar|widget-area|widget_recent|widget_post|widget_calendar|recent-posts?|related-posts?|related-events?|menu|navbar|comments?|advertisement|ad-banner|breadcrumbs?|share-buttons?)\b",
            re.I,
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        tag_lower = tag.lower()
        if tag_lower in VOID_HTML_ELEMENTS:
            return

        if self.ignore_depth > 0:
            self.ignore_depth += 1
            return

        attr_dict = {k.lower(): v for k, v in attrs if v is not None}
        if tag_lower in self.ignored_tags:
            self.ignore_depth += 1
            return

        role = attr_dict.get("role", "").lower()
        if role in ("complementary", "navigation", "banner", "contentinfo"):
            self.ignore_depth += 1
            return

        cls = attr_dict.get("class", "")
        elem_id = attr_dict.get("id", "")
        if tag_lower not in ("html", "body", "main", "article", "section"):
            if "content" not in cls.lower() and "content" not in elem_id.lower() and "main" not in cls.lower():
                if self.bad_pattern.search(cls) or self.bad_pattern.search(elem_id):
                    self.ignore_depth += 1
                    return

        # Preserve event price/cost tag context
        if any(k in cls.lower() for k in ["event-price", "event-cost", "ticket-cost", "tribe-block__event-price"]):
            self.text_parts.append("\nEvent Price: ")

    def handle_endtag(self, tag: str):
        tag_lower = tag.lower()
        if tag_lower in VOID_HTML_ELEMENTS:
            return

        if self.ignore_depth > 0:
            self.ignore_depth -= 1
        else:
            if tag_lower in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "section", "article"):
                self.text_parts.append("\n")

    def handle_data(self, data: str):
        if self.ignore_depth == 0:
            self.text_parts.append(data)


def extract_main_content(html: str) -> str:
    """Extract clean text strictly from the main event content, removing sidebars, nav, footers, etc."""
    parser = MainContentExtractor()
    parser.feed(html)
    return "".join(parser.text_parts)


def extract_price_and_evidence(clean_content: str) -> tuple[str, str]:
    """Extract admission price and exact evidence sentence strictly adhering to user rules:
    - Only accept amount near admission words (admission, tickets, entry, general admission, adults, per person, event price).
    - Never accept amounts with K/M/B suffixes.
    - Never accept amounts near vendor/booth/sponsor/funding/grant words.
    - "Free" only for free admission/entry/event.
    - Otherwise "price not listed — see source".
    """
    admission_kw = re.compile(
        r"\b(admission|tickets?|entry|general admission|adults?|per person|entrance|event price)\b",
        re.I,
    )
    disqualify_kw = re.compile(
        r"\b(vendor|booth|sponsor|sponsorship|funding|grant|capital|scholarship|prize|budget|fundraiser|donation)\b",
        re.I,
    )
    free_kw = re.compile(
        r"\b(?:free\s+admission|admission\s+is\s+free|admission:\s*free|free\s+entry|entry\s+is\s+free|entry:\s*free|free[,\s]+(?:\w+[,\s]+){0,6}event|event\s+is\s+free|event\s+price:\s*free|free\s+to\s+(?:attend|join)|free\s+and\s+open|free\s+tickets?|nothing\s*-\s*it\'s\s*free)\b",
        re.I,
    )

    lines = [line.strip() for line in clean_content.split("\n") if line.strip()]

    # 1. Check for free admission
    for line in lines:
        if free_kw.search(line):
            if not disqualify_kw.search(line):
                clean_line = " ".join(line.split())
                return "Free", clean_line

    # 2. Check for dollar amounts
    for line in lines:
        for m in re.finditer(r"\$\s?(\d+(?:\.\d{2})?)\s*([a-zA-Z])?", line):
            suffix = m.group(2)
            if suffix and suffix.lower() in ("k", "m", "b"):
                continue

            amt = m.group(1)
            start_idx = max(0, m.start() - 75)
            end_idx = min(len(line), m.end() + 75)
            window = line[start_idx:end_idx]

            if disqualify_kw.search(window):
                continue
            if admission_kw.search(window):
                clean_line = " ".join(line.split())
                return f"${amt} CAD", clean_line

    return "price not listed — see source", "None"


def extract_meta_description(html: str) -> str:
    """Extract official meta description or og:description from HTML."""
    m = re.search(r'<meta\s+(?:property="og:description"|name="description")\s+content="([^"]+)"', html, re.I)
    if not m:
        m = re.search(r'content="([^"]+)"\s+(?:property="og:description"|name="description")', html, re.I)
    if m:
        desc = m.group(1).strip()
        return desc.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    return ""


def extract_page_price(html_lower: str) -> str:
    """Determine price from verified page text (legacy fallback)."""
    price, _ = extract_price_and_evidence(html_lower)
    return price


async def verify_candidate_event(
    client: httpx.AsyncClient,
    candidate: dict[str, Any],
    grounding_redirects: set[str],
    web_queries: list[str] | None = None,
    rendered_html: str = "",
    start_date: str = "",
    end_date: str = "",
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Verify a single candidate event and produce verification log data.

    Returns:
        (verified_event_or_none, log_record)
    """
    title = candidate.get("title", "Untitled")
    raw_url = candidate.get("url", "").strip()
    start_time = candidate.get("start", "")

    log_entry: dict[str, Any] = {
        "title": title,
        "url": raw_url,
        "from_grounding": "n",
        "http_status": "N/A",
        "specific_event_page": "n",
        "title_found": "n",
        "date_found": "n",
        "data_source": "N/A",
        "price_evidence": "N/A",
        "status": "dropped",
        "reason": "",
    }

    # 1. Grounding check
    is_grounded = check_is_grounded_url(
        url=raw_url,
        grounding_redirects=grounding_redirects,
        web_queries=web_queries or [],
        rendered_html=rendered_html,
    )

    if not is_grounded:
        log_entry["reason"] = "URL not found in search grounding metadata"
        return None, log_entry

    log_entry["from_grounding"] = "y"

    # 2. Fetch URL and follow redirects
    try:
        resp = await client.get(raw_url, follow_redirects=True, timeout=12.0)
        final_url = str(resp.url)
        log_entry["url"] = final_url
        log_entry["http_status"] = str(resp.status_code)

        if resp.status_code != 200:
            log_entry["reason"] = f"HTTP status {resp.status_code}"
            return None, log_entry
    except Exception as exc:
        log_entry["http_status"] = "ERR"
        log_entry["reason"] = f"Network fetch failed ({type(exc).__name__})"
        return None, log_entry

    # 3. Specific event page check
    if not is_specific_event_page(final_url):
        log_entry["specific_event_page"] = "n"
        log_entry["reason"] = "Generic listing, search, roundup, or directory page"
        return None, log_entry

    html_raw = resp.text
    parsed_final = urllib.parse.urlparse(final_url)
    if check_is_aggregator_html(html_raw, parsed_final.netloc.lower()):
        log_entry["specific_event_page"] = "n"
        log_entry["reason"] = "Aggregator or roundup page listing multiple events"
        return None, log_entry

    log_entry["specific_event_page"] = "y"

    # 4. Structured data (JSON-LD) or Main Content verification
    json_ld_event = extract_json_ld_event(html_raw, title)
    main_content = extract_main_content(html_raw)
    clean_main_lower = " ".join(main_content.split()).lower()

    if json_ld_event:
        data_source = "JSON-LD"
        log_entry["data_source"] = data_source
        title_ok = True
        log_entry["title_found"] = "y"

        json_ld_start = json_ld_event.get("startDate", "")
        date_ok = False
        recurring_schedule = None
        is_recurring = False

        if json_ld_start:
            if start_time and (json_ld_start[:10] == start_time[:10] or check_date_in_text(start_time, json_ld_start.lower())):
                date_ok = True
            elif start_date or end_date:
                event_day = json_ld_start[:10]
                if (not start_date or event_day >= start_date) and (not end_date or event_day <= end_date):
                    date_ok = True
            else:
                date_ok = True

        if not date_ok:
            date_ok = check_date_in_text(start_time, clean_main_lower)
            if not date_ok:
                recurring_schedule = extract_recurring_schedule(main_content)
                if recurring_schedule:
                    date_ok = True
                    is_recurring = True

        log_entry["date_found"] = "y" if date_ok else "n"

        verified_venue = json_ld_event.get("venue") or candidate.get("venue") or "Venue TBA"
        verified_address = json_ld_event.get("address") or candidate.get("address") or "Ontario, CA"

        if json_ld_event.get("price"):
            verified_price = json_ld_event["price"]
            price_evidence = json_ld_event.get("price_evidence") or "JSON-LD offers"
        else:
            verified_price, price_evidence = extract_price_and_evidence(main_content)
            if verified_price == "price not listed — see source":
                price_evidence = "JSON-LD offers: price not specified"

        if json_ld_start and len(json_ld_start) >= 16 and "T" in json_ld_start:
            verified_start = f"{json_ld_start[:10]} {json_ld_start[11:16]}"
        elif json_ld_start and len(json_ld_start) >= 10:
            verified_start = json_ld_start[:10]
        else:
            verified_start = start_time

    else:
        data_source = "main content"
        log_entry["data_source"] = data_source

        title_ok = check_title_in_text(title, clean_main_lower)
        log_entry["title_found"] = "y" if title_ok else "n"

        date_ok = check_date_in_text(start_time, clean_main_lower)
        recurring_schedule = extract_recurring_schedule(main_content)
        is_recurring = False

        if not date_ok and recurring_schedule:
            date_ok = True
            is_recurring = True
        elif recurring_schedule and ("parkrun" in title.lower() or "every" in candidate.get("start", "").lower() or "weekly" in candidate.get("start", "").lower()):
            is_recurring = True

        log_entry["date_found"] = "y" if date_ok else "n"

        verified_venue = candidate.get("venue") or "Venue TBA"
        verified_address = candidate.get("address") or "Ontario, CA"
        verified_price, price_evidence = extract_price_and_evidence(main_content)
        if is_recurring:
            verified_start = recurring_schedule
        else:
            verified_start = extract_page_start_time(main_content, start_time)

    log_entry["price_evidence"] = price_evidence

    if not title_ok or not date_ok:
        missing = []
        if not title_ok:
            missing.append("title not found in main content or JSON-LD")
        if not date_ok:
            missing.append("date not found in main content or JSON-LD")
        log_entry["reason"] = "; ".join(missing)
        return None, log_entry

    # 5. Date bounds check (only for non-recurring events)
    if not is_recurring:
        event_day = verified_start[:10]
        if start_date and event_day < start_date:
            log_entry["reason"] = f"Event date {event_day} is before start_date {start_date}"
            return None, log_entry
        if end_date and event_day > end_date:
            log_entry["reason"] = f"Event date {event_day} is after end_date {end_date}"
            return None, log_entry

    meta_desc = extract_meta_description(html_raw)

    verified_event = {
        "id": candidate.get("id") or f"web_{re.sub(r'[^a-z0-9]', '', title.lower())[:16]}",
        "title": title,
        "start": verified_start,
        "status": None,
        "venue": verified_venue,
        "address": verified_address,
        "price": verified_price,
        "url": final_url,
        "image_url": None,
        "source": "Web",
        "description": meta_desc,
    }

    log_entry["status"] = "kept"
    log_entry["reason"] = f"Verified on direct event page ({data_source}: HTTP 200 + title & date matched)"
    return verified_event, log_entry


async def run_subagent_search(query: str, start_date: str = "", end_date: str = "") -> tuple[list[dict[str, Any]], set[str], list[str], str]:
    """Run the search sub-agent internally via ADK Runner and extract candidates and grounding metadata."""
    session_service = InMemorySessionService()
    runner = Runner(
        agent=web_search_subagent,
        session_service=session_service,
        app_name="web_event_search",
    )
    sess = await session_service.create_session(app_name="web_event_search", user_id="pulse_search")

    prompt = f"Find real, scheduled upcoming events for: {query}."
    if start_date or end_date:
        prompt += f" Date range: from {start_date or 'today'} to {end_date or 'upcoming'}."

    content = types.Content(
        role="user",
        parts=[types.Part.from_text(text=prompt)],
    )

    accumulated_text = ""
    grounding_redirects: set[str] = set()
    web_queries: list[str] = []
    rendered_html: str = ""

    async for event in runner.run_async(session_id=sess.id, user_id="pulse_search", new_message=content):
        if getattr(event, "grounding_metadata", None):
            gm = event.grounding_metadata
            if getattr(gm, "web_search_queries", None):
                web_queries.extend(gm.web_search_queries)
            # Extract from search_entry_point
            if getattr(gm, "search_entry_point", None) and gm.search_entry_point.rendered_content:
                rendered_html += gm.search_entry_point.rendered_content
                for u in re.findall(r'href=[\"\'](https://vertexaisearch\.cloud\.google\.com/grounding-api-redirect/[^\"\']+)[\"\']', gm.search_entry_point.rendered_content):
                    grounding_redirects.add(u)
            # Extract from grounding_chunks if present
            if getattr(gm, "grounding_chunks", None):
                for ch in gm.grounding_chunks:
                    if getattr(ch, "web", None) and ch.web.uri:
                        grounding_redirects.add(ch.web.uri)

        if event.content and event.content.parts:
            for p in event.content.parts:
                if p.text:
                    accumulated_text += p.text

    # Parse candidates from JSON in text
    candidates: list[dict[str, Any]] = []
    json_match = re.search(r"```(?:json)?\s*(\[\s*\{[\s\S]*?\}\s*\])\s*```", accumulated_text)
    if not json_match:
        json_match = re.search(r"(\[\s*\{[\s\S]*?\}\s*\])", accumulated_text)

    if json_match:
        try:
            candidates = json.loads(json_match.group(1))
        except Exception:
            candidates = []

    return candidates, grounding_redirects, web_queries, rendered_html


async def search_web_events(
    query: str,
    start_date: str = "",
    end_date: str = "",
) -> str:
    """Search the web for real upcoming Ontario community, free, and gap events grounded in Google Search.

    Fetches and verifies each candidate event URL over HTTP. Only keeps an event if:
    1. The URL comes directly from Google Search grounding metadata.
    2. The URL returns HTTP 200.
    3. The URL points to a specific event page (rejects directory, listing, and roundup pages).
    4. The server-returned HTML text contains the event title and date (or recurring schedule).
       Client-side JS-rendered pages (e.g. TPL BiblioCommons) that cannot be verified are dropped.

    Args:
        query: Specific search query (e.g. 'free events in Toronto this weekend', 'Christmas markets in Mississauga').
        start_date: Optional start date filter in 'YYYY-MM-DD' format.
        end_date: Optional end date filter in 'YYYY-MM-DD' format.

    Returns:
        JSON string of verified event objects conforming to the PulseGTA schema.
    """
    candidates, grounding_redirects, web_queries, rendered_html = await run_subagent_search(query, start_date, end_date)

    verified_events: list[dict[str, Any]] = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    async with httpx.AsyncClient(headers=headers, timeout=12.0) as client:
        for cand in candidates:
            verified, _ = await verify_candidate_event(
                client=client,
                candidate=cand,
                grounding_redirects=grounding_redirects,
                web_queries=web_queries,
                rendered_html=rendered_html,
                start_date=start_date,
                end_date=end_date,
            )
            if verified:
                verified_events.append(verified)

    return json.dumps(verified_events, indent=2)
