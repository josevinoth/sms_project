
import re


from django.db.models import Q, Sum, Count

from sms_app.models import (
    Warehouse_goods_info,
    Warehouse_stock_info,
    Gatein_info,
    Dispatch_info,
)


# --------------------------------------------------
# 1. COUNT QUESTIONS
# Available to all authenticated employees
# --------------------------------------------------

def get_wms_count_reply(message):

    text = message.lower()

    count_words = [
        "how many", "count", "total", "number of"
    ]

    if not any(word in text for word in count_words):
        return None

    if "gate-in" in text or "gate in" in text or "gatein" in text:
        count = Gatein_info.objects.count()
        return f"Total gate-in records: {count}."

    if "dispatch" in text or "dispatched" in text:
        count = Dispatch_info.objects.count()
        return f"Total dispatch records: {count}."

    if "warehouse stock" in text or "stock records" in text:
        count = Warehouse_stock_info.objects.count()
        return f"Total warehouse stock records: {count}."

    if any(word in text for word in [
        "warehouse goods", "goods records", "total goods"
    ]):
        count = Warehouse_goods_info.objects.count()
        return f"Total warehouse goods records: {count}."

    return None


# --------------------------------------------------
# 2. IDENTIFY SEARCH REQUESTS
# --------------------------------------------------

def is_wms_search_question(message):

    text = message.lower()

    search_words = [
        "search", "find", "show", "details",
        "detail", "track", "look up", "get"
    ]

    record_words = [
        "warehouse", "goods", "stock",
        "gate-in", "gate in", "gatein",
        "dispatch", "invoice", "job"
    ]

    return (
        any(word in text for word in search_words)
        and any(word in text for word in record_words)
    )


# --------------------------------------------------
# 3. SEARCH INDIVIDUAL WMS RECORDS
# Admin/staff only
# --------------------------------------------------

def search_wms_records(message):

    text = message.strip()
    job_match = re.search(
        r"\bjob(?:\s*(?:number|no))?\s*[:#-]?\s*([A-Za-z0-9_/-]+)",
        text,
        re.IGNORECASE
    )

    invoice_match = re.search(
        r"\binvoice(?:\s*(?:number|no))?\s*[:#-]?\s*([A-Za-z0-9_/-]+)",
        text,
        re.IGNORECASE
    )

    dispatch_match = re.search(
        r"\b(Dispatch_[A-Za-z0-9_/-]+)\b",
        text,
        re.IGNORECASE
    )

    if not dispatch_match:
        dispatch_match = re.search(
            r"\bdispatch(?:\s*(?:number|no))?\s*[:#-]?\s*([A-Za-z0-9_/-]+)",
            text,
            re.IGNORECASE
        )
    results = []

    # ----------------------------------------------
    # Search by job number
    # ----------------------------------------------

    if job_match:

        job_no = job_match.group(1)

        goods_records = Warehouse_goods_info.objects.filter(
            wh_job_no__iexact=job_no
        )[:5]

        gatein_records = Gatein_info.objects.filter(
            gatein_job_no__iexact=job_no
        )[:5]

        for item in goods_records:

            results.append(
                "Warehouse Goods\n"
                f"Job Number: {item.wh_job_no}\n"
                f"Invoice: {item.wh_goods_invoice or 'N/A'}\n"
                f"Pieces: {item.wh_goods_pieces}\n"
                f"Weight: {item.wh_goods_weight}\n"
                f"CBM: {item.wh_cbm}\n"
                f"Storage Time: {item.wh_storage_time or 'N/A'}"
            )

        for item in gatein_records:

            results.append(
                "Gate-in Details\n"
                f"Job Number: {item.gatein_job_no}\n"
                f"Invoice: {item.gatein_invoice}\n"
                f"Arrival Date: {item.gatein_arrival_date or 'N/A'}\n"
                f"Packages: {item.gatein_no_of_pkg or 0}\n"
                f"Weight: {item.gatein_weight or 0}\n"
                f"Status: {item.gatein_status or 'N/A'}"
            )

    # ----------------------------------------------
    # Search by invoice number
    # ----------------------------------------------

    elif invoice_match:

        invoice_no = invoice_match.group(1)

        goods_records = Warehouse_goods_info.objects.filter(
            wh_goods_invoice__icontains=invoice_no
        )[:5]

        stock_records = Warehouse_stock_info.objects.filter(
            wh_stock_invoice__icontains=invoice_no
        )[:5]

        gatein_records = Gatein_info.objects.filter(
            gatein_invoice__icontains=invoice_no
        )[:5]

        for item in goods_records:

            results.append(
                "Warehouse Goods\n"
                f"Job Number: {item.wh_job_no}\n"
                f"Invoice: {item.wh_goods_invoice}\n"
                f"Pieces: {item.wh_goods_pieces}\n"
                f"Weight: {item.wh_goods_weight}"
            )

        for item in stock_records:

            results.append(
                "Warehouse Stock\n"
                f"Invoice: {item.wh_stock_invoice}\n"
                f"Customer: {item.wh_stock_customer_name}\n"
                f"Arrival Date: {item.wh_stock_arrival_date or 'N/A'}\n"
                f"Destination: {item.wh_stock_destination or 'N/A'}\n"
                f"Location: {item.wh_stock_location or 'N/A'}\n"
                f"Days in Warehouse: {item.wh_stock_days_in_wh or 0}"
            )

        for item in gatein_records:

            results.append(
                "Gate-in Details\n"
                f"Job Number: {item.gatein_job_no}\n"
                f"Invoice: {item.gatein_invoice}\n"
                f"Packages: {item.gatein_no_of_pkg or 0}\n"
                f"Weight: {item.gatein_weight or 0}"
            )

    # ----------------------------------------------
    # Search by dispatch number
    # ----------------------------------------------

    elif dispatch_match:

        dispatch_no = dispatch_match.group(1)

        dispatch_records = Dispatch_info.objects.filter(
            dispatch_num__iexact=dispatch_no
        )[:5]
        for item in dispatch_records:

            results.append(
                "Dispatch Details\n"
                f"Dispatch Number: {item.dispatch_num}\n"
                f"Departure Date: {item.dispatch_depature_date or 'N/A'}\n"
                f"Transporter: {item.dispatch_transporter}\n"
                f"Truck Number: {item.dispatch_truck_number}\n"
                f"Total Weight: {item.dispatch_total_weight or 0}\n"
                f"Total Goods: {item.dispatch_total_goods or 0}\n"
                f"Status: {item.dispatch_status}"
            )

    else:
        return (
            "Please provide a job number, invoice number "
            "or dispatch number to search."
        )

    if not results:
        return "No matching WMS records were found."

    return "\n\n".join(results)


# --------------------------------------------------
# 4. MAIN WMS HANDLER
# --------------------------------------------------
def get_wms_summary_reply(message):

    text = message.lower()

    # Warehouse stock summary
    if "warehouse stock summary" in text:
        total = Warehouse_stock_info.objects.count()

        return (
            f"Warehouse Stock Summary\n"
            f"Total stock records: {total}"
        )

    # Total warehouse goods weight
    if "warehouse goods weight" in text or "total goods weight" in text:
        total_weight = (
            Warehouse_goods_info.objects.aggregate(
                total=Sum("wh_goods_weight")
            )["total"] or 0
        )

        return f"Total warehouse goods weight: {total_weight}"

    # Dispatch status summary
    if "dispatch status summary" in text:
        records = (
            Dispatch_info.objects
            .values("dispatch_status")
            .annotate(total=Count("id"))
            .order_by("dispatch_status")
        )

        if not records:
            return "No dispatch records found."

        result = ["Dispatch Status Summary"]

        for item in records:
            result.append(
                f"{item['dispatch_status'] or 'Not assigned'}: "
                f"{item['total']}"
            )

        return "\n".join(result)

    return None
def is_wms_sensitive_question(message):

    text = message.lower()

    sensitive_patterns = [
        r"\bdriver\s+contact\b",
        r"\bdriver\s+phone\b",
        r"\bdriver\s+mobile\b",
        r"\bdriver\s+licen[cs]e\b",
        r"\bdriver\s+personal\s+details\b",
        r"\bcontact\s+number\b",
        r"\bphone\s+number\b",
        r"\bdriving\s+licen[cs]e\b",
        r"\bpersonal\s+details\b",
        r"\bpersonal\s+information\b",
    ]

    return any(
        re.search(pattern, text)
        for pattern in sensitive_patterns
    )
def handle_wms_query(message, is_staff=False):

    # 1. Block sensitive information for everyone
    if is_wms_sensitive_question(message):
        return (
            "Sorry, driver personal and sensitive information "
            "such as contact numbers, phone numbers and "
            "driving licence details cannot be shared "
            "through the chatbot."
        )

    # 2. Summary questions
    summary_reply = get_wms_summary_reply(message)

    if summary_reply is not None:
        return summary_reply

    # 3. Count questions
    count_reply = get_wms_count_reply(message)

    if count_reply:
        return count_reply

    # 4. Individual record searches
    if is_wms_search_question(message):

        if not is_staff:
            return (
                "Access restricted. Only admin or staff users "
                "can search individual WMS records."
            )

        return search_wms_records(message)

    return None