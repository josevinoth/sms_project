"""Read-only tools for Warehouse Management System (WMS)."""

from chatbot_api.domain_handlers.wms_handler import handle_wms_query


def _run_wms_query(user, query):
    """Execute a WMS query using the existing handler."""

    is_staff = getattr(user, "is_staff", False)

    result = handle_wms_query(
        query,
        is_staff=is_staff
    )

    return {"result": result}


def query_warehouse(user, query):
    """Retrieve warehouse counts, stock and warehouse information."""
    return _run_wms_query(user, query)


def query_gatein(user, query):
    """Retrieve vehicle gate-in counts and information."""
    return _run_wms_query(user, query)


def query_dispatch(user, query):
    """Retrieve dispatch counts, lists and dispatch information."""
    return _run_wms_query(user, query)