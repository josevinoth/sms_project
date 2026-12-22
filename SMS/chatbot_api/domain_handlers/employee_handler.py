
import re

from django.db.models import Q
from sms_app.models import User_extInfo


# --------------------------------------------------
# 1. EMPLOYEE QUERYSET
# --------------------------------------------------

def get_employee_queryset():

    return User_extInfo.objects.filter(
        is_approved=True,
        is_lp_customer=False,
        user__isnull=False
    ).select_related(
        "user",
        "department",
        "emp_branch",
        "emp_designation",
        "emp_role"
    )


# --------------------------------------------------
# 2. EMPLOYEE COUNT QUESTIONS
# --------------------------------------------------


def is_employee_count_question(message):

    patterns = [
        r"\bhow many employees\b",
        r"\btotal employees?\b",
        r"\bnumber of employees\b",
        r"\bemployee count\b",
        r"\bcount of employees\b",
        r"\btotal staff\b",
        r"\bhow many staff\b",
        r"\bstaff count\b",

        # Department-wise count questions
        r"\bdepartment\s*[- ]?\s*wise\s*(employee\s*)?(count|strength|number)?\b",
        r"\b(count|number|strength)\s*(of\s*)?(employees?\s*)?(by|per|in each)\s*department\b",
        r"\b(each|every)\s*department\s*(employee\s*)?(count|strength|number)\b",
    ]

    return any(
        re.search(pattern, message, re.IGNORECASE)
        for pattern in patterns
    )

# --------------------------------------------------
# 3. EMPLOYEE COUNT
# --------------------------------------------------


def get_employee_count_reply(message):

    employees = get_employee_queryset()

    message_lower = message.lower()

    department_words = [
        "department wise",
        "department-wise",
        "departmentwise",
        "by department",
        "each department",
        "every department",
        "per department",
    ]

    if any(word in message_lower for word in department_words):

        department_counts = {}

        for employee in employees:

            department = str(
                employee.department or "Not assigned"
            )

            department_counts[department] = (
                department_counts.get(department, 0) + 1
            )

        if not department_counts:
            return "No approved employee records were found."

        result = [
            f"{department}: {count}"
            for department, count in sorted(
                department_counts.items()
            )
        ]

        return (
            "Employee count by department:\n"
            + "\n".join(result)
            + f"\n\nTotal employees: {employees.count()}"
        )

    return (
        f"The total number of approved employees is "
        f"{employees.count()}."
    )


# --------------------------------------------------
# 4. IDENTIFY EMPLOYEE SEARCH QUESTIONS
# --------------------------------------------------

def is_employee_search_question(message):

    message_lower = message.lower().strip()

    search_patterns = [
        r"\bsearch\b",
        r"\bfind\b",
        r"\bdetails?\b",
        r"\bprofile\b",
        r"\bwho is\b",
        r"\binformation about\b",
        r"\bshow employee\b",
        r"\bemployee id\b",
        r"\bemployees in\b",
        r"\bemployee in\b",
        r"^(show|get|find|search)\s+.+\s+details?$",
        r"^(show|get|find|search)\s+.+\s+profile$",
        r"\bemployee\s+contact\b",
        r"\bcontact\s+number\b",
        r"\bpersonal\s+details\b",
        r"\ball\s+employee\s+details\b",
        r"\bemployee\s+phone\b",
        r"\b(aadhaar|aadhar|pan|uan|esi|dob)\b",
    ]

    return any(
        re.search(pattern, message_lower)
        for pattern in search_patterns
    )


# --------------------------------------------------
# 5. EMPLOYEE DETAIL FORMAT
# --------------------------------------------------

def format_employee_details(employee):

    full_name = (
        f"{employee.user.first_name} "
        f"{employee.user.last_name}"
    ).strip()

    return (
        f"Name: {full_name or employee.user.username}\n"
        f"Department: {employee.department or 'Not assigned'}\n"
        f"Branch: {employee.emp_branch or 'Not assigned'}\n"
        f"Designation: {employee.emp_designation or 'Not assigned'}\n"
        f"Role: {employee.emp_role or 'Not assigned'}"
    )


# --------------------------------------------------
# 6. ADMIN EMPLOYEE SEARCH
# --------------------------------------------------

def search_employee(message, is_staff):

    if not is_staff:
        return (
            "You do not have permission to search "
            "individual employee details."
        )

    message_lower = message.lower().strip()

    employees = get_employee_queryset()
    # Block sensitive employee information
    sensitive_patterns = [
        r"\bcontact\s*(number|no\.?|details?)\b",
        r"\bphone\s*(number|no\.?|details?)\b",
        r"\bmobile\s*(number|no\.?|details?)\b",
        r"\bpersonal\s+details\b",
        r"\bpersonal\s+information\b",
        r"\baadhaar\b",
        r"\baadhar\b",
        r"\bpan\b",
        r"\buan\b",
        r"\besi\b",
        r"\bdate\s+of\s+birth\b",
        r"\bdob\b",
        r"\bdriving\s+licen[cs]e\b",
    ]

    if any(re.search(pattern, message, re.IGNORECASE)
           for pattern in sensitive_patterns):
        return (
            "Sorry, employee personal and sensitive information "
            "such as contact numbers, Aadhaar, PAN, UAN and ESI "
            "details cannot be shared through the chatbot."
        )

    if re.search(
            r"\ball\s+employee\s+(personal\s+)?details\b",
            message,
            re.IGNORECASE
    ):
        return (
            "Sorry, bulk employee personal details cannot be shared. "
            "Only permitted non-sensitive employee information is available."
        )


    # ----------------------------------------------
    # A. SEARCH BY DEPARTMENT
    # ----------------------------------------------

    department_match = re.search(
        r"\b(?:employees?|staff)\s+in\s+(.+?)\s+department\b"
        r"|\b(?:employees?|staff)\s+in\s+(.+)$",
        message_lower
    )

    if department_match:

        department_name = (
            department_match.group(1)
            or department_match.group(2)
        ).strip()

        department_name = re.sub(
            r"\b(show|find|list|get|all|the)\b",
            "",
            department_name
        ).strip()

        if not department_name:
            return "Please provide a department name."

        department_queryset = employees.filter(
            department__dept_name__icontains=department_name
        ).order_by("user__first_name")

        total_count = department_queryset.count()

        if total_count == 0:
            return (
                f"There are no employees in the "
                f"{department_name} department."
            )

        department_employees = department_queryset[:10]

        replies = [
            f"{i}. {format_employee_details(employee)}"
            for i, employee in enumerate(department_employees, 1)
        ]

        result = (
            f"Total employees in {department_name} department: "
            f"{total_count}\n\n"
            + "\n\n".join(replies)
        )

        if total_count > 10:
            result += (
                f"\n\nShowing 10 of {total_count} employees."
            )

        return result
    # ----------------------------------------------
    # B. SEARCH BY EMPLOYEE ID
    # ----------------------------------------------

    id_match = re.search(
        r"\b(?:employee\s*)?id\s*[:#-]?\s*(\d+)\b",
        message,
        re.IGNORECASE
    )

    if id_match:

        employee_id = id_match.group(1)

        employee = employees.filter(
            pk=employee_id
        ).first()

        if not employee:
            return (
                f"No employee found with ID {employee_id}."
            )

        return format_employee_details(employee)

    # ----------------------------------------------
    # C. SEARCH BY EMPLOYEE NAME
    # ----------------------------------------------

    search_name = message_lower

    search_name = re.sub(
        r"\b(show|find|search|get|give|employee|employees|"
        r"details|detail|profile|information|about|who|is|"
        r"the|for|me|please|name|of|what|id)\b",
        " ",
        search_name
    )

    search_name = re.sub(
        r"[^a-zA-Z0-9 ]",
        " ",
        search_name
    )

    search_name = " ".join(search_name.split())

    if not search_name:
        return (
            "Please provide an employee name "
            "you want to search for."
        )

    name_parts = search_name.split()

    name_query = Q()

    for part in name_parts:

        name_query &= (
            Q(user__first_name__icontains=part)
            | Q(user__last_name__icontains=part)
            | Q(user__username__icontains=part)
        )

    matching_employees = list(
        employees.filter(name_query).distinct()[:10]
    )

    if not matching_employees:
        return (
            f"No employee found matching '{search_name}'."
        )

    replies = [
        format_employee_details(employee)
        for employee in matching_employees
    ]

    return "\n\n".join(replies)

# --------------------------------------------------
# 7. MAIN EMPLOYEE HANDLER
# --------------------------------------------------

def handle_employee_query(message, is_staff=False):

    message_lower = message.lower().strip()

    # Employee count questions
    if is_employee_count_question(message_lower):
        return get_employee_count_reply(message_lower)

    # Employee search questions
    if is_employee_search_question(message_lower):
        return search_employee(message, is_staff)

    return (
        "I can help with employee counts, department-wise employee "
        "strength and employee searches. "
        "Please ask a more specific question."
    )