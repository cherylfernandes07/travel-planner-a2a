# ─────────────────────────────────────────────────────────────
# agents/itinerary.py
# ─────────────────────────────────────────────────────────────

import json
import logging
from models import TripRequest, ItineraryArtifact, Day, Activity
from constants import LLM_MODEL, MAX_TOKENS_ITINERARY
from shell.llm import llm_call_async, build_messages
from shell.tracing import trace_agent_call

AGENT_CARD = {
    "name": "Itinerary Agent",
    "version": "1.0.0",
    "description": "Generates a day-by-day activity itinerary based on destination and interests.",
    "url": "http://localhost:8000/agents/itinerary",
    "skills": ["itinerary-generation", "activity-recommendation"],
    "inputSchema": {
        "destination":   {"type": "string",  "description": "City name"},
        "departureDate": {"type": "string",  "description": "Arrival date ISO 8601"},
        "returnDate":    {"type": "string",  "description": "Departure date ISO 8601"},
        "travelers":     {"type": "integer", "description": "Number of travelers"},
        "interests":     {"type": "array",   "description": "List of interests e.g. food, culture"},
    },
    "outputSchema": {
        "days": {"type": "array", "description": "List of Day objects with themed activities"},
    },
}

SYSTEM_PROMPT = """You are an itinerary planning specialist agent in a travel planning system.

Given a trip request, return a detailed day-by-day itinerary as JSON.
Return ONLY a JSON object — no markdown, no explanation, no backticks.

Schema:
{
  "days": [
    {
      "day": 1,
      "theme": "Arrive + Shinjuku",
      "activities": [
        {
          "time": "18:00",
          "name": "Check in and evening walk",
          "estCostUsd": 20
        }
      ]
    }
  ]
}

Rules:
- One object per day of the trip
- 3-4 activities per day
- theme should be a short evocative title for the day
- time in 24h format HH:MM
- estCostUsd is per person in USD (0 for free activities)
- Tailor activities to the traveler's interests
- CRITICAL: Return a flat array of day objects — never nest day objects inside other day objects
- CRITICAL: Each day number must appear exactly once
- CRITICAL: Do not repeat or duplicate any day
- Return valid JSON only — no extra text, no duplicate keys
"""


@trace_agent_call("itinerary-agent")
async def run_itinerary_agent(trace, request: TripRequest) -> ItineraryArtifact:
    from datetime import date
    dep = date.fromisoformat(request.departureDate)
    ret = date.fromisoformat(request.returnDate)
    days = (ret - dep).days

    interests = ", ".join(request.interests) if request.interests else "general sightseeing"

    user_message = (
        f"Create a {days}-day itinerary for {request.destination}. "
        f"Arrival: {request.departureDate}, Departure: {request.returnDate}. "
        f"Travelers: {request.travelers}. Interests: {interests}."
    )

    raw = await llm_call_async(
        build_messages(SYSTEM_PROMPT, user_message),
        model=LLM_MODEL,
        max_tokens=MAX_TOKENS_ITINERARY,
    )
    raw = (raw or "").strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    # Remove any incomplete trailing objects
    try:
        logging.info(f"Itinerary raw response: {raw[:500]}")
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Find the last valid closing bracket
        last_bracket = raw.rfind(']')
        if last_bracket > 0:
            raw = raw[:last_bracket + 1]
            # wrap back in days object if needed
            if not raw.strip().startswith('{'):
                raw = '{"days": ' + raw + '}'
            # try again
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                raise RuntimeError(f"Itinerary agent returned unparseable JSON")
        else:
            raise RuntimeError(f"Itinerary agent returned unparseable JSON")

    # Deduplicate days by day number — keep first occurrence
    seen_days = set()
    unique_days = []
    for day in data["days"]:
        if day["day"] not in seen_days:
            seen_days.add(day["day"])
            unique_days.append(day)
    data["days"] = unique_days
    # print(f"[itinerary raw response]:\n{raw}\n")

    return ItineraryArtifact(
        days=[
            Day(
                day=d["day"],
                theme=d["theme"],
                activities=[Activity(**a) for a in d["activities"]],
            )
            for d in data["days"]
        ]
    )