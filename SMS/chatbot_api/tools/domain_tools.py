"""Domain tools wrapping existing domain_handlers for WMS, AMS, EMS, PMS, SMS, and Reports."""

from typing import Any, Dict


def query_domain_module(user, domain: str, query: str) -> Dict[str, Any]:
    """Delegate a natural-language query to an existing domain handler."""
    from chatbot_api.domain_handlers.ams_handler import handle_ams_query
    from chatbot_api.domain_handlers.employee_handler import handle_employee_query
    from chatbot_api.domain_handlers.pms_handler import handle_pms_query
    from chatbot_api.domain_handlers.report_handler import handle_report_query
    from chatbot_api.domain_handlers.sms_handler import handle_sms_query
    from chatbot_api.domain_handlers.tms_handler import handle_tms_query
    from chatbot_api.domain_handlers.wms_handler import handle_wms_query

    is_staff = getattr(user, "is_staff", False)
    handlers = {
        "ams": lambda q: handle_ams_query(q, is_staff=is_staff),
        "ems": lambda q: handle_employee_query(q, is_staff=is_staff),
        "pms": lambda q: handle_pms_query(q, is_staff=is_staff),
        "sms": lambda q: handle_sms_query(q, is_staff=is_staff),
        "tms": lambda q: handle_tms_query(q, is_staff=is_staff),
        "wms": lambda q: handle_wms_query(q, is_staff=is_staff),
        "reports": lambda q: handle_report_query(q, is_staff=is_staff),
    }

    handler = handlers.get((domain or "").lower())
    if not handler:
        return {"error": f"Unknown domain '{domain}'."}

    result = handler(query)
    if result is None:
        return {"result": None, "message": "No matching records found in this module."}
    return {"result": result}
