# My agent: PulseGTA (Ontario OffHours)
One-liner: An AI events concierge for Toronto and the Greater Toronto Area (GTA) that helps busy 9-to-5 professionals discover, verify, and plan downtime using 100% real, verified live data with zero hallucination.

## Live Data Sources & Tools:
- **Ticketmaster Discovery:** Live entertainment, arena sports (Raptors, Maple Leafs), concerts, stand-up comedy, and theatre across Ontario (`search_ticketmaster`).
- **Luma Tech Calendars:** Direct iCal feed parser covering tech meetups, AI demo nights, and developer gatherings across the GTA and Waterloo Region (`search_tech_events`).
- **Verified Web Event Search:** Async ADK sub-agent grounded in Google Search with a strict HTTP verification engine that checks for HTTP 200, confirms specific event pages (dropping directory/roundup/aggregator pages), prioritizes schema.org `Event` JSON-LD, strips sidebars/nav/ads, and extracts verified dates, times, and admission prices (`search_web_events`).
- **Live Weather via Open-Meteo:** Geocoding and daily forecast tool for outdoor events up to ~16 days ahead, reporting "forecast not available yet" beyond that horizon (`get_weather_forecast`).
- **Weekend Budget Estimator:** Transit fare and parking estimation logic for outing planning (`calculate_weekend_budget_and_transit`).

## Personalization & Persistence:
- **Long-Term Memory:** Vertex AI Memory Bank integration via `PreloadMemoryTool` and post-turn callbacks to remember home municipalities, commute styles (TTC/GO vs. driving), and event tastes across sessions.
- **Per-Visitor Saved Events:** Google Cloud Firestore (`saved_events` collection) scoped by an anonymous client-generated UUID in `localStorage`, accessible both through agent tools (`save_event`, `list_saved_events`) and fast direct REST endpoints (`/api/saved`).

## Architecture & Frontend:
- **Dark-Mode Web UI:** Responsive chat interface featuring clean event cards with direct "☆ Save" / "★ Saved" toggle buttons and an interactive "★ My Plan" sliding panel.
- **Cloud Run & Agent Platform:** FastAPI proxy communicating with the deployed ADK Agent Runtime over the A2A protocol, equipped with sliding-window rate limiting (20 req/hr) and input validation guardrails.
