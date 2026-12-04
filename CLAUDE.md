# CLAUDE.md

Guidance for AI coding agents working in this repository.

## Project overview

PulseGTA (Ontario OffHours) is an AI events concierge for Toronto and the GTA. A Google ADK root agent (Gemini) runs on Google Agent Platform and answers event questions using **only real, verified live data**: Ticketmaster, Luma iCal feeds, Google Search grounding with page verification, and Open-Meteo weather. A FastAPI frontend on Cloud Run proxies chat to the agent (A2A) and serves a per-visitor saved-events API backed by Firestore.

Data integrity is the core product promise. Treat every rule in "Data integrity rules" below as non-negotiable.

## Commands

- Install dependencies: `uv sync`
- Run the agent in the local playground: `agents-cli playground`
- Run the full frontend and server locally: `uv run python frontend/main.py`

Environment variables live in a `.env` file in the project root (see README). Never print, log or commit their values.

## Project structure

- `app/agent.py`: ADK root agent, tools wiring, Vertex AI Memory Bank (`PreloadMemoryTool` and callback)
- `app/tools/ticketmaster.py`: Ticketmaster Discovery API integration
- `app/tools/luma.py`: Luma iCal feed parser for tech events
- `app/config/luma_calendars.json`: list of verified public Luma calendar feeds
- `app/tools/web_search.py`: Google Search-grounded sub-agent, HTTP fetch and page verification (`MainContentExtractor`, JSON-LD parsing)
- `app/tools/weather.py`: Open-Meteo geocoding and daily forecasts
- `frontend/main.py`: FastAPI server, `/chat` A2A proxy, `/api/saved` endpoints, rate limiting and input validation
- `frontend/static/index.html`: web UI, event cards, Save / My Plan panel

## Data integrity rules (never break these)

- **No seeded, mock or demo data**, ever, including in examples, fallbacks or tests that touch production paths. Every recommendation must come from a live API, live iCal feed or verified web page.
- **Web URLs must come from Google Search grounding metadata.** Drop any URL the model invents.
- **Every web result must pass verification** in `web_search.py`: HTTP 200, a specific event page (not a directory, listicle, homepage or roundup), and both the event title and date present in server-rendered HTML. Drop JS-only pages that fail static verification.
- **Never bypass verification.** Do not wrap the search sub-agent in a raw `AgentTool`. Its output must go through the `search_web_events` function tool, which verifies every candidate before returning JSON.
- **Structured data first:** when a page has schema.org `Event` JSON-LD, use its `startDate`, `location` and `offers.price` as the source of truth.
- **Strip non-content HTML** (`nav`, `header`, `footer`, `aside`, sidebars, ads, widgets) before matching dates or prices.
- **Prices are never guessed.** If no price is found, pass through exactly `"price not listed — see source"`. Only say "free" when explicit free-entry wording appears near admission context. Reject amounts with `K`, `M` or `B` suffixes or near grants, sponsorships or vendor booths.
- **Times come from the source** (page text or JSON-LD), never from the model's guess.
- **Weather:** forecasts exist only ~16 days out. Beyond that, say "forecast not available yet".

## Security and privacy rules

- Keep per-visitor isolation: every Firestore record, ADK session and Memory Bank profile is scoped to the anonymous visitor UUID. Delete endpoints must enforce ownership and return `403` on mismatch. Never reintroduce a shared user ID.
- Keep secrets in environment variables only. Never hardcode API keys or project IDs.
- Do not widen service account permissions (`pulse-gta-agent`, `pulse-gta-frontend`) without asking first.
- Keep rate limiting (20 requests per hour per IP/user on `/chat` and `/api/saved`) and input validation (1,000-character message limit, Pydantic models with strict URL schemas, length limits and visitor-ID regex) in place. Do not loosen them.
- Be mindful of cost: the project has a $25 Google Cloud budget alert. Avoid changes that add unbounded API calls or loops.

## How to work in this repo

1. Read the relevant files and propose a short plan before editing.
2. Make small, focused changes. Do not refactor unrelated code.
3. When you fix a data bug, add a regression check for it (with pytest, under `tests/`) and note it in the README's "Real Bugs Caught & Fixed" list.
4. Run the agent locally (`agents-cli playground`) and the frontend (`uv run python frontend/main.py`) to confirm the change works with real data.
5. Ask before adding new dependencies, new data sources or new Google Cloud services.
6. Finish with a short summary of what changed, why, and how it was verified.
