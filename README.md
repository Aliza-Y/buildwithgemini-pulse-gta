# PulseGTA (Ontario OffHours)

An AI events concierge for Toronto and the Greater Toronto Area (GTA) built at Google's **Build with Gemini (Track 3)** event, powered by the Agent Development Kit (ADK), Gemini 3.8 Flash, and Google Agent Platform — using only real, verified live data.

* **Live Demo:** [https://pulse-gta-945619688700.us-central1.run.app](https://pulse-gta-945619688700.us-central1.run.app) *(Note: first load may take a few seconds due to Cloud Run container cold start)*
* **Demo Video:** Coming soon

---

## Architecture

```mermaid
flowchart TD
    subgraph Client["Browser Client"]
        UI["Web UI (Vanilla JS & CSS)"]
        Storage["localStorage (Anonymous User ID)"]
    end

    subgraph CloudRun["Cloud Run (Frontend Service)"]
        Proxy["FastAPI Server & A2A Proxy (/chat)"]
        SavedAPI["Saved Events API (/api/saved)"]
        RateLimit["Rate Limiter & Input Validation"]
    end

    subgraph AgentPlatform["Google Agent Platform (Agent Runtime)"]
        ADKAgent["ADK Root Agent (Gemini 3.8 Flash)"]
        MemoryBank["Vertex AI Memory Bank"]
    end

    subgraph ToolsData["Tools & Live Data Sources"]
        TM["Ticketmaster Discovery API"]
        Luma["Luma Tech Calendars (iCal Feeds)"]
        WebSub["Web Search Sub-Agent (Google Search Grounding)"]
        Verifier["HTTP & Page Verifier (JSON-LD & Content Filter)"]
        Weather["Open-Meteo Weather API"]
        FirestoreDB[("Google Cloud Firestore (saved_events)")]
    end

    UI -->|"Chat & Saved Events Requests"| CloudRun
    Storage -.->|"Supplies user_id"| UI
    Proxy --> RateLimit
    SavedAPI --> RateLimit
    RateLimit -->|"Direct CRUD"| FirestoreDB
    Proxy -->|"A2A Protocol"| ADKAgent
    ADKAgent <-->|"Long-Term Memory"| MemoryBank
    ADKAgent -->|"search_ticketmaster"| TM
    ADKAgent -->|"search_tech_events"| Luma
    ADKAgent -->|"search_web_events"| WebSub
    WebSub --> Verifier
    ADKAgent -->|"get_weather_forecast"| Weather
    ADKAgent -->|"save_event / list_saved_events"| FirestoreDB
```

---

## Features

* **Ticketmaster Discovery:** Direct live integration for arena concerts, sports (Raptors, Maple Leafs), theatre, family shows, and stand-up comedy across Ontario (`app/tools/ticketmaster.py`).
* **Luma Tech Calendars:** Direct iCal feed parser fetching tech meetups, AI demo nights, and developer gatherings from verified public calendar feeds in the GTA and Waterloo Region (`app/tools/luma.py`, `app/config/luma_calendars.json`).
* **Google Search Grounding with Link Verification:** An internal ADK sub-agent grounded with Google Search, combined with a deterministic HTTP fetch and page verification pipeline that inspects server-rendered HTML for genuine event pages, title matches, date matches, and recurring schedules (`app/tools/web_search.py`).
* **Live Weather via Open-Meteo:** Free geocoding and daily weather forecasts (min/max temperature, precipitation probability, and weather description) for Ontario venues up to ~16 days ahead, reporting "forecast not available yet" beyond that horizon (`app/tools/weather.py`).
* **Interactive "☆ Save" & "★ My Plan":** Rendered event cards feature direct save/unsave toggle buttons wired to an interactive slide-out panel, allowing visitors to inspect their saved itinerary, link out to sources, or remove events (`frontend/static/index.html`).
* **Per-Visitor Saved Events in Firestore:** Fast, non-agent `/api/saved` REST endpoints backed by Google Cloud Firestore (`saved_events` collection), scoped by anonymous visitor IDs (`frontend/main.py`).
* **Cross-Session Memory Bank:** Vertex AI Memory Bank integration via `PreloadMemoryTool` and callback, automatically persisting the user's home municipality, commute style (TTC/GO vs. driving), and event tastes across sessions (`app/agent.py`).

---

## Data Integrity

Most AI event guides hallucinate dates, phantom venues, or outdated blog posts. PulseGTA enforces strict data integrity rules throughout the agent and data layer:

* **Zero Seeded Data:** Every recommendation is retrieved in real-time from active APIs, live iCal feeds, or verified web pages.
* **Grounding Metadata Verification:** URLs from web searches are accepted only if they originate from Google Search grounding metadata. Arbitrary model-invented URLs are immediately dropped.
* **HTTP & Page Validation:** The verification engine fetches candidate URLs over HTTP and requires:
  * HTTP 200 response.
  * Direct, specific event pages (directory pages, listicles, homepages, and roundups like "things to do this weekend" are rejected).
  * Presence of both event title keywords and scheduled dates in the server-returned HTML.
  * Dropping client-side JS-only rendered pages (such as BiblioCommons) that fail static verification.
* **Structured Data First:** Pages with `schema.org` `Event` JSON-LD use structured `startDate`, `location`, and `offers.price` as the single source of truth.
* **Main Content Isolation:** When reading raw HTML, the extractor strips `<nav>`, `<header>`, `<footer>`, `<aside>`, sidebars, advertisements, and widget areas before matching dates or admission prices.
* **Strict Price Rules:** Prices are never guessed or inferred. Free admission is only stated when explicit free-entry phrases appear near admission context. Amounts with `K`, `M`, or `B` suffixes, or amounts adjacent to grants, sponsorships, or vendor booths are strictly disqualified.

### Real Bugs Caught & Fixed During Development

1. **Price Mislabelled as Free:** When an event listing omitted ticket prices, the model originally defaulted to "Free / RSVP required". Fixed by strictly preserving the tool's exact string (`"price not listed — see source"`).
2. **Hallucinated 404 Links:** Early unverified web search attempts produced broken URLs or outdated links. Fixed by implementing deterministic HTTP verification that drops ungrounded or non-200 links.
3. **Verification Bypassed by AgentTool:** Wrapping the search sub-agent in a raw `AgentTool` caused its textual output to bypass `web_search.py` verification routines. Fixed by converting the sub-agent into an internal async function tool (`search_web_events`) that fetches and verifies every candidate before returning JSON to the root agent.
4. **$350K Sidebar Headline Parsed as Ticket Price:** On a tourism site, an unrelated sidebar widget ("*Opportunities of Up to $350K to Mississauga*") caused an event to be reported with a "$350 CAD" admission cost. Fixed with `MainContentExtractor` stripping sidebars and widgets, requiring proximity to admission keywords, and barring `K/M/B` suffixes.
5. **AI-Guessed Event Time:** Start times occasionally drifted from the actual schedule. Fixed by extracting exact times from page text (e.g., "6 to 11 p.m.") or JSON-LD `startDate` fields.
6. **Shared Visitor State:** All visitors originally shared a static `"web-user"` identity, resulting in mixed bookmarks. Fixed by generating an anonymous client UUID in `localStorage`, scoping Firestore records and ADK sessions to that unique visitor ID.

---

## Guardrails

* **Per-Visitor Isolation:** Anonymous UUIDs stored in browser `localStorage` isolate user sessions, Firestore documents, and Memory Bank profiles. Delete endpoints enforce document ownership (returning `403 Forbidden` if an ID does not match).
* **Least-Privilege Service Accounts:** The deployed agent runs under `pulse-gta-agent` restricted to `roles/datastore.user`, `roles/aiplatform.user`, `roles/logging.logWriter`, `roles/monitoring.metricWriter`, and `roles/serviceusage.serviceUsageConsumer`. The frontend runs under `pulse-gta-frontend` restricted to `roles/datastore.user` and `roles/aiplatform.user`.
* **Rate Limiting:** In-memory sliding-window rate limiting on `/chat` and `/api/saved` restricts each IP/user pair to 20 requests per hour.
* **Input Validation:** Messages over 1,000 characters are rejected. Saved event payloads are validated using Pydantic models with strict HTTP/HTTPS URL schemas, length limits, and regex checks on visitor IDs.
* **Cloud Budget Alert:** A Google Cloud Billing budget alert is set at $25 with automated email triggers at 50%, 90%, and 100% spend.

---

## Known Limitations

* **Verification Latency:** Responses containing web-grounded results can take 10–30 seconds because the agent executes live Google Search queries, downloads candidate pages, parses HTML/JSON-LD, and validates weather in real time.
* **Anonymous Identification:** Visitor IDs are tied to browser `localStorage`. Clearing browser data or opening a new browser session creates a new anonymous ID; bookmarks do not sync across devices without a traditional auth system.
* **Daily Forecast Horizon:** Open-Meteo forecasts provide daily min/max temperatures and precipitation probabilities rather than hourly breakdowns, and forecasts are capped at ~16 days out.

---

## Local Setup

### Prerequisites

* Python 3.11+
* [uv](https://docs.astral.sh/uv/) package manager
* [google-agents-cli](https://github.com/google/agents-cli)
* Google Cloud SDK (`gcloud`) with authenticated Application Default Credentials (ADC)

### Environment Variables

Configure the following variables in a `.env` file in the project root:

```bash
# Google Cloud & Agent Platform
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
GOOGLE_CLOUD_LOCATION=us-central1
GOOGLE_GENAI_USE_ENTERPRISE=true

# Memory Bank
MEMORY_BANK_ENGINE_ID=your-memory-bank-engine-id
MEMORY_BANK_ID=your-memory-bank-id

# Live Event APIs
TICKETMASTER_API_KEY=your-ticketmaster-api-key

# Deployed Proxy Mode (Optional, set when pointing frontend at deployed agent)
# AGENT_ENGINE_RESOURCE_NAME=projects/PROJECT_ID/locations/REGION/reasoningEngines/ENGINE_ID
# AGENT_DIRECTORY=app
```

### Installation & Running Locally

1. **Install Dependencies:**
   ```bash
   uv sync
   ```

2. **Run the Agent in Local Playground:**
   ```bash
   agents-cli playground
   ```

3. **Run the Full Frontend & Server Locally:**
   ```bash
   uv run python frontend/main.py
   ```

---

## Credits & Attribution

Built on the Google **[Build with Gemini](https://github.com/cszhu/build-with-gemini)** lab starter repository using **Antigravity**.
