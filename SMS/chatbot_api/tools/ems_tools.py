"""Read-only tools for Employee Management System (EMS)."""

from chatbot_api.domain_handlers.employee_handler import handle_employee_query


def query_employees(user, query):
    """
    Retrieve employee counts and employee search information.
    """
    is_staff = getattr(user, "is_staff", False)

    result = handle_employee_query(
        query,
        is_staff=is_staff
    )

    return {"result": result}