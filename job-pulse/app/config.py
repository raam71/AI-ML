"""Environment-based configuration for hosted LLM extraction."""

import os

from dotenv import load_dotenv

load_dotenv(override=True)

LLM_BASE_URL = os.getenv(
    "LLM_BASE_URL",
    "https://api.groq.com/openai/v1",
).rstrip("/")
# Accept Groq's conventional variable and the generic name for other compatible APIs.
LLM_API_KEY = os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
PROMPT_VERSION = os.getenv("LLM_PROMPT_VERSION", "v1")
