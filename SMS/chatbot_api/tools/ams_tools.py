"""Read-only tools for Asset Management System (AMS)."""

from chatbot_api.domain_handlers.ams_handler import handle_ams_query


def _run_ams_query(user, query):
    """Execute an AMS query using the existing handler."""

    is_staff = getattr(user, "is_staff", False)

    result = handle_ams_query(
        query,
        is_staff=is_staff
    )

    return {"result": result}


def query_assets(user, query):
    """Retrieve asset counts, lists or information."""
    return _run_ams_query(user, query)


def query_vendors(user, query):
    """Retrieve vendor counts, lists or information."""
    return _run_ams_query(user, query)


def query_customers(user, query):
    """Retrieve customer counts, lists or information."""
    return _run_ams_query(user, query)