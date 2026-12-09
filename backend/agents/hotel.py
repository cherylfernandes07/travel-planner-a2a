# ─────────────────────────────────────────────────────────────
# agents/hotel.py
# ─────────────────────────────────────────────────────────────

import json
from models import TripRequest, HotelArtifact, HotelOption
from constants import LLM_MODEL, MAX_TOKENS_DEFAULT
from shell.llm import llm_call_async, build_messages
from shell.tracing import trace_agent_call

AGENT_CARD = {
    "name": "Hotel Agent",
    "version": "1.0.0",
    "description": "Finds hotel options given destination, dates, and budget.",
    "url": "http://localhost:8000/agents/hotel",
    "skills": ["hotel-search", "availability-check"],
    "inputSchema": {
        "destination":   {"type": "string",  "description": "City name"},
        "departureDate": {"type": "string",  "description": "Check-in date ISO 8601"},
        "returnDate":    {"type": "string",  "description": "Check-out date ISO 8601"},
        "budget":        {"type": "number",  "description": "Total trip budget in USD"},
        "travelers":     {"type": "integer", "description": "Number of guests"},
    },
    "outputSchema": {
        "options":       {"type": "array",  "description": "List of HotelOption objects"},
        "recommendedId": {"type": "string", "description": "ID of the best value option"},
    },
}


SYSTEM_PROMPT = """You are a hotel search specialist agent in a travel planning system.

Given a trip request, return realistic hotel options as JSON.
Return ONLY a JSON object — no markdown, no explanation, no backticks.

Schema:
{
  "options": [
    {
      "id": "h1",
      "name": "Shinjuku Granbell Hotel",
      "nightlyRate": 135,
      "totalCost": 675,
      "stars": 4,
      "neighborhood": "Shinjuku",
      "amenities": ["WiFi", "Gym", "Bar"]
    }
  ],
  "recommendedId": "h1"
}

Rules:
- Return 3 options: budget, recommended, luxury
- totalCost = nightlyRate * number of nights
- Use real neighborhoods for the destination city
- recommendedId should be the best value option
"""


@trace_agent_call("hotel-agent")
async def run_hotel_agent(trace, request: TripRequest) -> HotelArtifact:
    from datetime import date
    dep = date.fromisoformat(request.departureDate)
    ret = date.fromisoformat(request.returnDate)
    nights = (ret - dep).days

    user_message = (
        f"Find hotels in {request.destination}. "
        f"Check-in: {request.departureDate}, Check-out: {request.returnDate} ({nights} nights). "
        f"Guests: {request.travelers}. Budget: ${request.budget} total trip."
    )

    raw = await llm_call_async(
        build_messages(SYSTEM_PROMPT, user_message),
        model=LLM_MODEL,
        max_tokens=MAX_TOKENS_DEFAULT,
    )
    raw = (raw or "").strip()
    raw = raw.replace("```json", "").replace("```", "").strip() 
    # print(f"[hotel raw response]:\n{raw}\n")
    data = json.loads(raw)

    return HotelArtifact(
        options=[HotelOption(**o) for o in data["options"]],
        recommendedId=data["recommendedId"],
    )