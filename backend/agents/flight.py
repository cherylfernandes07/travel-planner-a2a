# ─────────────────────────────────────────────────────────────
# agents/flight.py
# Calls the LLM (via shell.llm / LiteLLM) with a flight-specialist system prompt.
# Returns a FlightArtifact matching the data contract.
# ─────────────────────────────────────────────────────────────

import json
from models import TripRequest, FlightArtifact, FlightOption
from constants import LLM_MODEL, MAX_TOKENS_DEFAULT
from shell.llm import llm_call_async, build_messages
from shell.tracing import trace_agent_call

AGENT_CARD = {
    "name": "Flight Agent",
    "version": "1.0.0",
    "description": "Searches for flight options given origin, destination, dates, and budget.",
    "url": "http://localhost:8000/agents/flight",
    "skills": ["flight-search", "price-lookup"],
    "inputSchema": {
        "origin":        {"type": "string",  "description": "IATA airport code e.g. SFO"},
        "destination":   {"type": "string",  "description": "City or IATA code e.g. Tokyo"},
        "departureDate": {"type": "string",  "description": "ISO 8601 date e.g. 2025-10-15"},
        "returnDate":    {"type": "string",  "description": "ISO 8601 date"},
        "budget":        {"type": "number",  "description": "Total trip budget in USD"},
        "travelers":     {"type": "integer", "description": "Number of travelers"},
    },
    "outputSchema": {
        "options":       {"type": "array",  "description": "List of FlightOption objects"},
        "recommendedId": {"type": "string", "description": "ID of the best value option"},
    },
}


SYSTEM_PROMPT = """You are a flight search specialist agent in a travel planning system.

Given a trip request, return realistic flight options as JSON.
Return ONLY a JSON object — no markdown, no explanation, no backticks.

Schema:
{
  "options": [
    {
      "id": "f1",
      "airline": "ANA NH006",
      "priceUsd": 840,
      "durationMins": 690,
      "stops": 0,
      "bookingUrl": "https://example.com/book"
    }
  ],
  "recommendedId": "f1"
}

Rules:
- Return 3 options: one budget, one recommended, one premium
- recommendedId should be the best value option
- Use realistic airline names, prices, and durations for the route
- nonstop flights have stops: 0
"""


@trace_agent_call("flight-agent")
async def run_flight_agent(trace, request: TripRequest) -> FlightArtifact:
    user_message = (
        f"Find flights from {request.origin} to {request.destination}. "
        f"Departure: {request.departureDate}, Return: {request.returnDate}. "
        f"Travelers: {request.travelers}. Budget: ${request.budget} total trip."
    )

    raw = await llm_call_async(
        build_messages(SYSTEM_PROMPT, user_message),
        model=LLM_MODEL,
        max_tokens=MAX_TOKENS_DEFAULT,
    )
    raw = (raw or "").strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    # print(f"[flight raw response]:\n{raw}\n")
    data = json.loads(raw)

    return FlightArtifact(
        options=[FlightOption(**o) for o in data["options"]],
        recommendedId=data["recommendedId"],
    )