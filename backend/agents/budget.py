# ─────────────────────────────────────────────────────────────
# agents/budget.py
# Runs last — consumes flight + hotel artifacts to compute
# the full trip budget breakdown.
# ─────────────────────────────────────────────────────────────

import json
from models import (
    TripRequest, BudgetArtifact, BudgetBreakdown,
    FlightArtifact, HotelArtifact, ItineraryArtifact,
)
from constants import LLM_MODEL, MAX_TOKENS_DEFAULT
from shell.llm import llm_call_async, build_messages
from shell.tracing import trace_agent_call

AGENT_CARD = {
    "name": "Budget Agent",
    "version": "1.0.0",
    "description": "Calculates a full trip budget breakdown from flight, hotel, and activity costs.",
    "url": "http://localhost:8000/agents/budget",
    "skills": ["budget-calculation", "cost-summary"],
    "inputSchema": {
        "budget":        {"type": "number",  "description": "User's total trip budget in USD"},
        "flightCost":    {"type": "number",  "description": "Recommended flight cost from Flight Agent"},
        "hotelCost":     {"type": "number",  "description": "Recommended hotel total from Hotel Agent"},
        "activityCosts": {"type": "array",   "description": "List of activity costs from Itinerary Agent"},
        "tripDays":      {"type": "integer", "description": "Number of trip days"},
    },
    "outputSchema": {
        "breakdown":      {"type": "object",  "description": "Cost breakdown by category"},
        "fitsBudget":     {"type": "boolean", "description": "Whether total fits within user budget"},
        "surplusDeficit": {"type": "number",  "description": "Positive = under budget, negative = over"},
    },
}



SYSTEM_PROMPT = """You are a travel budget specialist agent in a travel planning system.

Given actual flight costs, hotel costs, activity costs, and trip length,
return a complete budget breakdown as JSON.
Return ONLY a JSON object — no markdown, no explanation, no backticks.

Schema:
{
  "breakdown": {
    "flights": 840,
    "hotels": 675,
    "activities": 410,
    "dailyMisc": 350,
    "total": 2275
  },
  "fitsBudget": true,
  "surplusDeficit": 725
}

Rules:
- Use the exact flight and hotel costs provided — do not estimate them
- activities = sum of all activity estCostUsd across all days * number of travelers
- dailyMisc = estimated food, local transport, tips per day * number of days
- total = flights + hotels + activities + dailyMisc
- fitsBudget = total <= userBudget
- surplusDeficit = userBudget - total (positive = under budget, negative = over)
- CRITICAL: All values must be pre-calculated integers or decimals — never write math expressions like "350 * 7" or "1450 + 5950"
- Example correct: "dailyMisc": 2450
- Example wrong: "dailyMisc": 350 * 7
"""


@trace_agent_call("budget-agent")
async def run_budget_agent(
    trace,
    request: TripRequest,
    flight: FlightArtifact,
    hotel: HotelArtifact,
    itinerary: ItineraryArtifact,
) -> BudgetArtifact:
    # Pull recommended options
    rec_flight = next(o for o in flight.options if o.id == flight.recommendedId)
    rec_hotel  = next(o for o in hotel.options  if o.id == hotel.recommendedId)

    # Sum activity costs from itinerary
    activity_total = sum(
        a.estCostUsd
        for day in itinerary.days
        for a in day.activities
    ) * request.travelers

    from datetime import date
    dep   = date.fromisoformat(request.departureDate)
    ret   = date.fromisoformat(request.returnDate)
    days  = (ret - dep).days

    user_message = (
        f"Trip to {request.destination} for {request.travelers} traveler(s), {days} days.\n"
        f"User budget: ${request.budget}\n"
        f"Flight cost (recommended): ${rec_flight.priceUsd}\n"
        f"Hotel cost (recommended, {days} nights): ${rec_hotel.totalCost}\n"
        f"Activities total (from itinerary): ${activity_total:.2f}\n"
        f"Calculate the full budget breakdown."
    )

    raw = await llm_call_async(
        build_messages(SYSTEM_PROMPT, user_message),
        model=LLM_MODEL,
        max_tokens=MAX_TOKENS_DEFAULT,
    )
    raw = (raw or "").strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    # Safety net — replace any math expressions the model snuck in
    import re
    def eval_math(match):
        try:
            return str(int(eval(match.group(0))))
        except:
            return match.group(0)

    raw = re.sub(r'[\d\s\+\-\*\/\(\)]+(?=\s*[,\}])', eval_math, raw)
    # print(f"[budget raw response]:\n{raw}\n")

    data = json.loads(raw)

    return BudgetArtifact(
        breakdown=BudgetBreakdown(**data["breakdown"]),
        fitsBudget=data["fitsBudget"],
        surplusDeficit=data["surplusDeficit"],
    )