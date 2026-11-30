# My agent: PulseGTA (Ontario OffHours)
One-liner: A conversational weekend concierge that helps busy 9-to-5 Ontario professionals discover, vet, and plan their downtime with a curated catalog of GTA & Ontario tech, entertainment, and seasonal events, complete with no-BS attendance verdicts, ticketing intelligence, and visual itineraries.

Tool coverage:
- Memory: Remembers your home base / GTA municipality (e.g. Downtown Toronto, Mississauga, Markham, Waterloo), commute preference (TTC/GO Transit vs. driving/parking), preferred weekend vibe (tech hackathon/networking, comedy club, food fest, seasonal haunts/markets), budget tier (free, under $30, splurge), social dynamic (solo explorer, date night, crew/friends), and past events you loved or disliked.
- Tools: Real lookups and actions including `search_events` (filter by GTA/Ontario region, date range, category, and budget), `get_event_verdict` (fetches "What to Expect", "Who Should Attend vs. Skip", "Crowd & Dress Code", and verified ticketing links/pricing), and `save_to_weekend_plan`.
- Catalog/UI: A Firestore collection of curated GTA & Ontario events rendered in rich A2UI cards with category tags, city badges, price tier, "Verdict" indicator, and direct ticket links.
- Image gen: Generates a stylized "Weekend Moodboard" or visual event vibe preview using gemini-3.1-flash-lite-image to preview the atmosphere before buying tickets.
- Sandbox: Python code execution for "Weekend Outing Math" — computes total outing cost (tickets + transit fare/parking + average food/drink) and validates commute timing between multi-stop weekend plans.

Recommended for every project: memory (Memory Bank), storage (Firestore + Cloud Storage), tools (ADK function tools), image generation (gemini-3.1-flash-lite-image), A2UI (rich event cards).
Agent-specific / stretch (pick what fits): Code sandbox for transit & budget calculations, Google Maps Platform / Places API for venue details, video teaser with Omni, and Cloud Run deployment with a futuristic dark-mode frontend.
