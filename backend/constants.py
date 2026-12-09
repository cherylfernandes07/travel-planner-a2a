# backend/constants.py
import os

# LiteLLM model string ("<provider>/<model>"), e.g. anthropic/claude-haiku-5-5.
# Required: set LLM_MODEL in .env (locally) and in Railway's variables.
# There is deliberately no default, so model names never live in code.
LLM_MODEL = os.environ.get("LLM_MODEL", "").strip()
if not LLM_MODEL:
    raise RuntimeError(
        "LLM_MODEL is not set. Add it to backend/.env (see .env.example), "
        "e.g. LLM_MODEL=anthropic/claude-haiku-5-5"
    )

# Ceilings, not targets: you pay only for tokens generated. Reasoning models
# (Claude, gpt-oss) count thinking tokens toward this, so keep headroom.
MAX_TOKENS_DEFAULT = 16000
MAX_TOKENS_ITINERARY = 16000
AGENT_TIMEOUT_SECONDS = 60
