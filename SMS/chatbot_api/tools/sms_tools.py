"""Read-only tools for Sales Management System (SMS)."""

from chatbot_api.domain_handlers.sms_handler import handle_sms_query


def _run_sms_query(user, query):
    """Execute an SMS query using the existing handler."""

    is_staff = getattr(user, "is_staff", False)

    result = handle_sms_query(
        query,
        is_staff=is_staff
    )

    return {"result": result}


def query_sales(user, query):
    """Retrieve sales counts, lists and sales information."""
    return _run_sms_query(user, query)


def query_sms_customers(user, query):
    """Retrieve customer-related information from SMS."""
    return _run_sms_query(user, query)