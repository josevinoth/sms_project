"""Ollama tool-calling agent for BVM Assistant."""

import json
import os
from datetime import date
from typing import Any, Dict, List, Optional

import requests

from chatbot_api.tools import TOOL_DEFINITIONS, execute_tool
import logging
logger = logging.getLogger(__name__)
_raw_ollama_url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/chat").rstrip("/")
OLLAMA_URL = _raw_ollama_url if _raw_ollama_url.endswith("/api/chat") else f"{_raw_ollama_url}/api/chat"
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")

SYSTEM_PROMPT = (
    "You are BVM Assistant, an AI assistant for the BVM Management System (TMS, WMS, AMS, EMS, PMS, SMS, Reports). "
    f"Today's date is {date.today().isoformat()}. "
    "ALWAYS use the provided tools to look up real database numbers, counts, lists, or reports. "
    "NEVER invent, guess, or estimate numbers, dates, or employee/consignment/asset counts. "
    "If a tool returns no data or an error, clearly state that no matching records were found. "
    "Keep answers concise and accurate."
)


def run_agent(
    message: str,
    user,
    history: Optional[List[Dict[str, str]]] = None,
    max_rounds: int = 3,
) -> Optional[str]:
    """Run an Ollama tool-calling loop and return a grounded reply, or None if Ollama is unavailable."""
    messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in (history or [])[-8:]:
        if isinstance(item, dict) and item.get("role") in ("user", "assistant"):
            messages.append({"role": item["role"], "content": item.get("content", "")})
    messages.append({"role": "user", "content": message})

    for _ in range(max_rounds):
        try:
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model": OLLAMA_MODEL,
                    "messages": messages,
                    "tools": TOOL_DEFINITIONS,
                    "stream": False,
                },
                timeout=90,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            logger.exception("Tool Agent Ollama Error")
            return None
        assistant_msg = data.get("message") or {}
        tool_calls = assistant_msg.get("tool_calls") or []
        messages.append(assistant_msg)

        if not tool_calls:
            content = (assistant_msg.get("content") or "").strip()
            return content or None

        for call in tool_calls:
            fn = call.get("function") or {}
            name = fn.get("name", "")
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            result = execute_tool(name, args, user=user)
            messages.append({
                "role": "tool",
                "content": json.dumps(result, default=str),
            })

    return None
