# Travel Planner A2A

FastAPI backend (/backend, deployed on Railway) + Next.js frontend (Vercel).
Uses the `shelly-ai` package (github.com/cherylfernandes07/shelly-ai, pinned by
commit SHA in backend/requirements.txt) for guardrails, tracing (Langfuse v2,
pinned <3.0.0), structured logging, and LLM calls (LiteLLM).

## Rules
- Never hardcode model names. Read the model from the LLM_MODEL env var.
- Never commit secrets or .env files.
- Redis is optional: the rate limiter fails open and logs a warning.
- Run the backend locally with: cd backend && uvicorn main:app --reload --port 8000
- Make small changes and show me the diff before committing.