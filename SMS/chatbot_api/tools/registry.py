"""Tool schemas and dispatcher for Ollama /api/chat tool calling."""

from typing import Any, Dict, List

from .domain_tools import query_domain_module
from .tms_tools import count_consignments, get_pending_pods, list_consignments

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "count_consignments",
            "description": "Count consignment notes/shipments in the database, optionally filtered by date range (YYYY-MM-DD), vehicle type (e.g. attached, market), or consignor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date in YYYY-MM-DD format"},
                    "end_date": {"type": "string", "description": "End date in YYYY-MM-DD format"},
                    "vehicle_type": {"type": "string", "description": "Vehicle type filter, e.g. 'attached' or 'market'"},
                    "consignor": {"type": "string", "description": "Consignor name filter"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_consignments",
            "description": "List recent consignment numbers and dates, optionally filtered by date range (YYYY-MM-DD).",
            "parameters": {
                "type": "object",
                "properties": {
                    "start_date": {"type": "string", "description": "Start date in YYYY-MM-DD format"},
                    "end_date": {"type": "string", "description": "End date in YYYY-MM-DD format"},
                    "limit": {"type": "integer", "description": "Max records to return (1-50)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pending_pods",
            "description": "Get count and sample of trips with pending/missing Proof of Delivery (POD).",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max sample records to return (1-50)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_domain_module",
            "description": "Query any BVM ERP module (ams, ems, pms, sms, tms, wms, reports) for counts, lists, or summaries.",
            "parameters": {
                "type": "object",
                "properties": {
                    "domain": {
                        "type": "string",
                        "enum": ["ams", "ems", "pms", "sms", "tms", "wms", "reports"],
                        "description": "Target module",
                    },
                    "query": {"type": "string", "description": "Natural language query for that module"},
                },
                "required": ["domain", "query"],
            },
        },
    },
]

_TOOL_MAP = {
    "count_consignments": count_consignments,
    "list_consignments": list_consignments,
    "get_pending_pods": get_pending_pods,
    "query_domain_module": query_domain_module,
}


def execute_tool(name: str, args: Dict[str, Any], user) -> Dict[str, Any]:
    """Execute a registered tool by name with user permission context."""
    fn = _TOOL_MAP.get(name)
    if not fn:
        return {"error": f"Unknown tool '{name}'."}
    try:
        return fn(user=user, **(args or {}))
    except Exception as exc:
        return {"error": str(exc)}
