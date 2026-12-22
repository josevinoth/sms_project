"""Tool schemas and dispatcher for Ollama /api/chat tool calling."""

from typing import Any, Dict, List

from .domain_tools import query_domain_module
from .tms_tools import count_consignments, get_pending_pods, list_consignments
from .ams_tools import query_assets, query_vendors, query_customers
from .wms_tools import query_warehouse, query_gatein, query_dispatch
from .sms_tools import query_sales, query_sms_customers
from .ems_tools import query_employees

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
            "name": "query_assets",
            "description": "Get asset counts, asset lists and asset information from AMS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language asset query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_vendors",
            "description": "Get vendor counts, vendor lists and vendor information from AMS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language vendor query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_customers",
            "description": "Get customer counts, customer lists and customer information from AMS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language customer query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_warehouse",
            "description": "Get warehouse goods, stock counts and warehouse information.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language warehouse query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_gatein",
            "description": "Get gate-in counts and gate-in record information.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language gate-in query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_dispatch",
            "description": "Get dispatch counts, records and dispatch status information.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language dispatch query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_sales",
            "description": "Retrieve sales counts, sales records and sales status summaries.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language sales query."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_sms_customers",
            "description": "Retrieve customer counts and customer information from SMS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language customer query."
                    }
                },
                "required": ["query"]
            }
        }
    },
{
    "type": "function",
    "function": {
        "name": "query_employees",
        "description": "Retrieve employee counts, search employee records and get department-wise employee information from EMS.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language employee query."
                }
            },
            "required": ["query"]
        }
    }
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
    "query_assets": query_assets,
    "query_vendors": query_vendors,
    "query_customers": query_customers,
    "query_warehouse": query_warehouse,
    "query_gatein": query_gatein,
    "query_dispatch": query_dispatch,
    "query_sales": query_sales,
    "query_sms_customers": query_sms_customers,
    "query_employees": query_employees,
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
