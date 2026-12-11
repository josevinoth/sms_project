
import re
from django.db.models import Sum,Count,Q

from sms_app.models import (
    applicaiton_Info,
    task_Info,
    timesheet_Info,
    PMSPettyCashInfo,
    PMSExpenseTypeInfo,
    PMSVehicleInfo,
)


def is_pms_query(message):
    """Identify questions related to PMS."""

    message = message.lower()

    keywords = [
        "pms",
        "project management",
        "application",
        "task",
        "subtask",
        "timesheet",
        "logged hours",
        "petty cash",
        "voucher",
        "expense type",
        "vehicle",
    ]

    return any(keyword in message for keyword in keywords)


def format_amount(value):
    return f"{float(value or 0):,.2f}"


def get_pms_count_reply(message):
    """Counts that are available to all authenticated users."""

    message = message.lower()

    if "application" in message:
        count = applicaiton_Info.objects.count()
        return f"Total applications available: {count}."

    if any(word in message for word in ["timesheet", "time sheet"]):
        count = timesheet_Info.objects.count()
        return f"Total timesheet records: {count}."

    if any(word in message for word in ["petty cash", "voucher"]):
        count = PMSPettyCashInfo.objects.count()
        return f"Total petty cash records: {count}."

    if "task" in message or "subtask" in message:
        count = task_Info.objects.count()
        return f"Total task records: {count}."

    if "expense type" in message:
        count = PMSExpenseTypeInfo.objects.count()
        return f"Total expense types: {count}."

    if "vehicle" in message:
        count = PMSVehicleInfo.objects.filter(
            pc_is_active=True
        ).count()
        return f"Total active vehicles: {count}."

    return None

def get_application_task_count_reply():
    """Show task counts for every application."""

    task_counts = task_Info.objects.values(
        "application_id"
    ).annotate(
        total_tasks=Count("id")
    )

    # Create a dictionary: application ID -> task count
    count_map = {
        row["application_id"]: row["total_tasks"]
        for row in task_counts
    }

    applications = applicaiton_Info.objects.all().order_by("pk")

    if not applications.exists():
        return "No applications are available."

    replies = ["Task count by application:"]

    total_tasks = 0

    for application in applications:
        count = count_map.get(application.pk, 0)
        total_tasks += count

        replies.append(f"{application}: {count} tasks")

    replies.append(f"Total tasks: {total_tasks}")

    return "\n".join(replies)


def get_admin_task_timesheet_summary(message):
    """Task-wise timesheet summaries for admin/staff only."""

    message_lower = message.lower()

    # Check whether a particular task ID was requested
    task_match = re.search(
        r"task\s*id\s*[:#-]?\s*([a-zA-Z0-9_-]+)",
        message_lower
    )

    if task_match:
        task_id = task_match.group(1)

        records = timesheet_Info.objects.filter(
            ts_task_id__task_id__iexact=task_id
        )

        if not records.exists():
            return f"No timesheet records found for task ID {task_id}."

        result = records.aggregate(
            total_hours=Sum("ts_hours"),
            total_entries=Count("id")
        )

        task = task_Info.objects.filter(
            task_id__iexact=task_id
        ).first()

        return (
            f"Timesheet summary for task ID: {task_id}\n"
            f"Task: {task.main_task if task else 'Not available'}\n"
            f"Total timesheet entries: {result['total_entries']}\n"
            f"Total logged hours: {result['total_hours'] or 0:,.2f} hours"
        )

    # Summary of hours recorded for every task
    task_summaries = timesheet_Info.objects.values(
        "ts_task_id__task_id",
        "ts_task_id__main_task"
    ).annotate(
        total_hours=Sum("ts_hours"),
        total_entries=Count("id")
    ).order_by("ts_task_id__task_id")

    if not task_summaries.exists():
        return "No task-wise timesheet records are available."

    replies = ["Task-wise timesheet summary:"]

    for item in task_summaries[:30]:
        replies.append(
            f"Task ID: {item['ts_task_id__task_id'] or 'Not assigned'}\n"
            f"Task: {item['ts_task_id__main_task'] or 'Not available'}\n"
            f"Timesheet entries: {item['total_entries']}\n"
            f"Total hours: {item['total_hours'] or 0:,.2f}"
        )

    if task_summaries.count() > 30:
        replies.append("Showing the first 30 tasks only.")

    return "\n\n".join(replies)

def get_admin_petty_cash_status_summary():
    """Petty cash approval and verification summary."""

    total = PMSPettyCashInfo.objects.count()

    approved = PMSPettyCashInfo.objects.filter(
        ppc_is_approved=True
    ).count()

    pending_approval = PMSPettyCashInfo.objects.filter(
        ppc_is_approved=False
    ).count()

    verified = PMSPettyCashInfo.objects.filter(
        ppc_is_verified=True
    ).count()

    pending_verification = PMSPettyCashInfo.objects.filter(
        ppc_is_verified=False
    ).count()

    return (
        "Petty Cash Approval and Verification Summary:\n"
        f"Total records: {total}\n"
        f"Approved: {approved}\n"
        f"Pending approval: {pending_approval}\n"
        f"Verified: {verified}\n"
        f"Pending verification: {pending_verification}"
    )

def get_application_timesheet_summary():
    """Show total timesheet hours for each application."""

    summaries = timesheet_Info.objects.values(
        "ts_task_id__application__id",
        "ts_task_id__application__app_name"
    ).annotate(
        total_hours=Sum("ts_hours"),
        total_entries=Count("id")
    ).order_by("ts_task_id__application__id")

    if not summaries.exists():
        return "No application-wise timesheet records are available."

    replies = ["Application-wise timesheet summary:"]

    for item in summaries:
        replies.append(
            f"Application: {item['ts_task_id__application__app_name']}\n"
            f"Timesheet entries: {item['total_entries']}\n"
            f"Total logged hours: {item['total_hours'] or 0:,.2f}"
        )

    return "\n\n".join(replies)

def get_admin_pms_summary(message):
    """Financial and timesheet summaries for admin/staff only."""

    message = message.lower()

    # Total logged hours
    if any(word in message for word in [
        "logged hours",
        "total hours",
        "timesheet hours",
        "working hours",
    ]):
        result = timesheet_Info.objects.aggregate(
            total_hours=Sum("ts_hours")
        )

        total_hours = result["total_hours"] or 0

        return f"Total logged timesheet hours: {total_hours:,.2f} hours."

    # Total petty cash amount
    if any(word in message for word in [
        "petty cash amount",
        "total petty cash",
        "expense amount",
        "total expense",
    ]):
        result = PMSPettyCashInfo.objects.aggregate(
            total_amount=Sum("ppc_total_amount")
        )

        amount = result["total_amount"] or 0

        return (
            "Total petty cash amount: "
            f"{format_amount(amount)}."
        )

    # Approval summary
    if "approval" in message or "approved" in message or "pending" in message:
        total = PMSPettyCashInfo.objects.count()

        approved = PMSPettyCashInfo.objects.filter(
            ppc_is_approved=True
        ).count()

        pending = PMSPettyCashInfo.objects.filter(
            ppc_is_approved=False
        ).count()

        return (
            f"Total petty cash records: {total}\n"
            f"Approved vouchers: {approved}\n"
            f"Pending approval: {pending}"
        )

    # Verification summary
    if "verification" in message or "verified" in message:
        verified = PMSPettyCashInfo.objects.filter(
            ppc_is_verified=True
        ).count()

        not_verified = PMSPettyCashInfo.objects.filter(
            ppc_is_verified=False
        ).count()

        return (
            f"Verified vouchers: {verified}\n"
            f"Not verified vouchers: {not_verified}"
        )

    return None



def search_pms_records(message):
    """Search individual PMS records. Called only for admin/staff."""

    message_lower = message.lower()


    # 1. Search timesheet records by task ID FIRST

    timesheet_match = re.search(
        r"\b(Task_[A-Za-z0-9_-]+)\b",
        message,
        re.IGNORECASE
    )

    if timesheet_match and "timesheet" in message_lower:

        task_id = timesheet_match.group(1).strip()

        records = timesheet_Info.objects.filter(
            ts_task_id__task_id__iexact=task_id
        ).select_related("ts_task_id")

        if not records.exists():
            return f"No timesheet records found for task ID {task_id}."

        replies = []

        for record in records[:10]:
            replies.append(
                f"Task ID: {record.ts_task_id.task_id}\n"
                f"Main task: {record.ts_task_id.main_task}\n"
                f"Start date: {record.ts_start_date.strftime('%d-%m-%Y %I:%M %p') if record.ts_start_date else 'Not available'}\n"
                f"End date: {record.ts_end_date.strftime('%d-%m-%Y %I:%M %p') if record.ts_end_date else 'Not available'}\n"
                f"Hours: {record.ts_hours}\n"
                f"Remarks: {record.ts_remarks or 'Not available'}"
            )

        return "\n\n".join(replies)

    # 2. Search task by task ID
    task_match = re.search(
        r"task\s*id\s*[:#-]?\s*([a-zA-Z0-9_-]+)",
        message_lower
    )

    if task_match:
        task_id = task_match.group(1)

        tasks = task_Info.objects.filter(
            task_id__icontains=task_id
        ).select_related("application")

        if not tasks.exists():
            return f"No task found with task ID {task_id}."

        replies = []

        for task in tasks[:10]:
            replies.append(
                f"Task ID: {task.task_id}\n"
                f"Application: {task.application}\n"
                f"Main task: {task.main_task}\n"
                f"Subtask: {task.sub_task}\n"
                f"Requirement: {task.t_requirement_description or 'Not available'}"
            )

        return "\n\n".join(replies)

    # 3. Search task by main task or subtask name
    name_match = re.search(
        r"(?:task name|main task|subtask name|subtask|task named|task called)"
        r"\s*(?:is|:)?\s*(.+)",
        message_lower
    )

    if name_match:
        search_text = name_match.group(1).strip().strip('"').strip("'")

        if len(search_text) < 2:
            return "Please provide a task or subtask name to search."

        tasks = task_Info.objects.filter(
            Q(main_task__icontains=search_text) |
            Q(sub_task__icontains=search_text)
        ).select_related("application")

        if not tasks.exists():
            return f"No tasks found matching '{search_text}'."

        replies = []

        for task in tasks[:10]:
            replies.append(
                f"Task ID: {task.task_id or 'Not assigned'}\n"
                f"Application: {task.application}\n"
                f"Main task: {task.main_task}\n"
                f"Subtask: {task.sub_task}"
            )

        if tasks.count() > 10:
            replies.append("Showing the first 10 matching tasks only.")

        return "\n\n".join(replies)

    # 4. Search petty cash voucher by voucher number
    voucher_match = re.search(
        r"voucher(?:\s*(?:number|no|id))?\s*[:#-]\s*([a-zA-Z0-9_-]+)"
        r"|(?:voucher\s+(?:number|no|id)\s+)([a-zA-Z0-9_-]+)",
        message_lower
    )

    if voucher_match:
        voucher_no = voucher_match.group(1) or voucher_match.group(2)

        records = PMSPettyCashInfo.objects.filter(
            ppc_number__icontains=voucher_no
        ).select_related(
            "ppc_expense_type",
            "ppc_vehicle_number",
        )

        if not records.exists():
            return f"No petty cash voucher found with number {voucher_no}."

        replies = []

        for record in records[:10]:
            replies.append(
                f"Voucher number: {record.ppc_number}\n"
                f"Date: {record.ppc_date}\n"
                f"Expense type: {record.ppc_expense_type}\n"
                f"Amount: {format_amount(record.ppc_total_amount)}\n"
                f"Job number: {record.ppc_job_no or 'Not available'}\n"
                f"Vehicle: {record.ppc_vehicle_number or 'Not available'}\n"
                f"Approved: {'Yes' if record.ppc_is_approved else 'No'}"
            )

        return "\n\n".join(replies)

    return None

def handle_pms_query(message, is_staff=False):
    """Main PMS chatbot handler."""

    if not is_pms_query(message):
        return None

    message_lower = message.lower()

    # General PMS information
    if any(word in message_lower for word in [
        "what is pms",
        "explain pms",
        "about pms",
        "project management system",
    ]):
        return (
            "PMS stands for Project Management System. "
            "Based on the available database models, it manages "
            "applications, tasks, timesheets, petty cash, expense types "
            "and vehicle information."
        )
    # Application-wise timesheet summary - Admin/staff only
    application_timesheet_keywords = [
        "application wise timesheet",
        "application-wise timesheet",
        "timesheet by application",
        "hours by application",
        "hours for each application",
    ]

    if any(keyword in message_lower for keyword in application_timesheet_keywords):

        if not is_staff:
            return (
                "Access restricted. Application-wise timesheet summaries "
                "are available only to admin/staff users."
            )

        return get_application_timesheet_summary()
    # Application-wise task count
    if (
            "application" in message_lower
            and any(word in message_lower for word in [
        "task",
        "tasks",
        "count",
        "each",
        "wise",
        "by",
    ])
    ):
        return get_application_task_count_reply()

    # Application-wise timesheet summary - Admin/staff only
    application_timesheet_keywords = [
        "application wise timesheet",
        "application-wise timesheet",
        "timesheet by application",
        "hours by application",
        "hours for each application",
    ]

    if any(keyword in message_lower for keyword in application_timesheet_keywords):

        if not is_staff:
            return (
                "Access restricted. Application-wise timesheet summaries "
                "are available only to admin/staff users."
            )

        return get_application_timesheet_summary()

    # Task-wise timesheet summaries - Admin/staff only
    timesheet_summary_keywords = [
        "hours for each task",
        "hours by task",
        "task wise hours",
        "task-wise hours",
        "timesheet summary",
        "timesheet summaries",
        "hours recorded for each task",
        "total hours for task",
        "hours for task id",
    ]

    if any(keyword in message_lower for keyword in timesheet_summary_keywords):

        if not is_staff:
            return (
                "Access restricted. Task-wise timesheet summaries "
                "are available only to admin/staff users."
            )

        result = get_admin_task_timesheet_summary(message)

        if result:
            return result
    # Petty cash approval and verification summary

    # Petty cash approval and verification summary
    petty_cash_status_keywords = [
        "petty cash approval summary",
        "petty cash verification summary",
        "petty cash approval report",
        "petty cash verification report",
        "approval wise petty cash",
        "verification wise petty cash",
        "petty cash status summary",
        "status of petty cash",
        "petty cash status",
    ]

    if any(keyword in message_lower for keyword in petty_cash_status_keywords):

        if not is_staff:
            return (
                "Access restricted. Petty cash approval and "
                "verification reports are available only to admin/staff users."
            )

        return get_admin_petty_cash_status_summary()

    # Individual record searches are admin/staff only

    if any(word in message_lower for word in [
            "task id",
            "voucher number",
            "voucher no",
            "voucher id",
            "timesheet details",
            "task name",
            "main task",
            "subtask name",
            "task named",
            "task called",
    ]):
        if not is_staff:
            return (
                "Access restricted. Individual PMS record details "
                "are available only to admin/staff users."
            )

        result = search_pms_records(message)

        if result:
            return result

    # Admin-only summaries
    if any(word in message_lower for word in [
        "logged hours",
        "total hours",
        "timesheet hours",
        "working hours",
        "petty cash amount",
        "total petty cash",
        "expense amount",
        "total expense",
        "approval",
        "approved",
        "pending",
        "verification",
        "verified",
    ]):
        if not is_staff:
            return (
                "Access restricted. Financial and timesheet summaries "
                "are available only to admin/staff users."
            )

        result = get_admin_pms_summary(message)

        if result:
            return result

    # General counts available to authenticated users
    result = get_pms_count_reply(message)

    if result:
        return result

    return (
        "I can help with PMS applications, tasks, timesheets, "
        "petty cash, expense types and vehicles. "
        "Please ask a more specific question."
    )
