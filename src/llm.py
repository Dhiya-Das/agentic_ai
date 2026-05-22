"""
LLM Configuration.
Shared LLM factory for nodes that need direct LLM access.
Uses langchain-openai ChatOpenAI with configuration from environment.
"""

import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

MODEL = os.getenv("MODEL", "gpt-4o-mini")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")


def get_llm(temperature: float = 0.3, max_tokens: int = 2000) -> ChatOpenAI:
    """
    Get a configured ChatOpenAI instance.

    Args:
        temperature: Sampling temperature
        max_tokens: Max response tokens

    Returns:
        ChatOpenAI instance ready for invocation
    """
    if not OPENAI_API_KEY or OPENAI_API_KEY == "your-openai-api-key-here":
        raise ValueError("Please set OPENAI_API_KEY in your .env file")

    return ChatOpenAI(
        model=MODEL,
        temperature=temperature,
        max_tokens=max_tokens,
        api_key=OPENAI_API_KEY,
    )
