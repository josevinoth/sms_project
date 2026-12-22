
import re

from django.db.models import Count, Q
from sms_app.models import (
    ConsignmentdetailInfo,
    ConsignmentgoodsInfo,
    EnquirynoteInfo,
    SalesInfo,
    CustomerInfo,
)


# --------------------------------------------------
# CONSIGNMENT QUERYSET
# --------------------------------------------------

def get_consignment_queryset(context=None):
    queryset = ConsignmentdetailInfo.objects.select_related(
        "co_customer",
        "co_status",
        "co_fromlocaion",
        "co_tolocation",
        "co_enquirynumber",
    )

    if context and context.get("plant"):
        queryset = queryset.filter(
            co_enquirynumber__en_plant_code__icontains=context["plant"]
        )

    return queryset


# --------------------------------------------------
# IDENTIFY SMS QUERY
# --------------------------------------------------

def is_sms_query(message):
    keywords = [
        "sms",
        "shipment",
        "consignment",
        "consignments",
        "consignment goods",
        "consignee",
        "consigner",
        "enquiry",
        "enquiries",
        "shipment management",
        "goods details",
        "goods information",
        "find goods",
        "sales",
        "sale",
        "customer",
        "customers",
    ]

    return any(keyword in message.lower() for keyword in keywords)


# --------------------------------------------------
# GENERAL SMS INFORMATION
# --------------------------------------------------

def get_sms_general_info():
    return (
        "Shipment Management System (SMS) helps manage shipment "
        "and consignment operations, including customer details, "
        "goods information, shipment status and delivery locations."
    )


# --------------------------------------------------
# COUNT RECORDS
# --------------------------------------------------


def get_sms_count_reply(message, context=None):

    message = message.lower()
    context = context or {}

    if "enquiry" in message or "enquiries" in message:
        count = EnquirynoteInfo.objects.count()
        return f"Total enquiry records: {count}."

    if "goods" in message:
        count = ConsignmentgoodsInfo.objects.count()
        return f"Total consignment goods records: {count}."

    queryset = get_consignment_queryset(context)
    count = queryset.count()

    return f"Total matching consignment records: {count}."

# --------------------------------------------------
# SALES COUNT
# --------------------------------------------------

def get_sales_count_reply(message):

    message_lower = message.lower()

    queryset = SalesInfo.objects.select_related(
        "s_customer_name",
        "s_status",
    )

    # Count sales by status
    if "status" in message_lower:
        statuses = (
            queryset.values("s_status__status")
            .annotate(total=Count("id"))
            .order_by("s_status__status")
        )

        if not statuses.exists():
            return "No sales status records found."

        results = ["Sales Status Summary:"]

        for item in statuses:
            status = item["s_status__status"] or "Not Assigned"
            results.append(f"{status}: {item['total']}")

        return "\n".join(results)

    return f"Total sales records: {queryset.count()}."

def search_sales(message, is_staff=False):

    if not is_staff:
        return "Access restricted. Only Admin users can search individual sales details."

    match = re.search(
        r"(?:search|find|show|get)\s+(?:sale|sales)\s+(?:number\s+|no\.?\s*)?([A-Za-z0-9_-]+)",
        message,
        re.IGNORECASE
    )

    if not match:
        return "Please provide a sales number to search."

    sale_number = match.group(1).strip()

    record = SalesInfo.objects.select_related(
        "s_customer_name",
        "s_status"
    ).filter(
        s_sale_number__iexact=sale_number
    ).first()

    if not record:
        return f"No sales record found for {sale_number}."

    return (
        f"Sales Number: {record.s_sale_number or 'N/A'}\n"
        f"Customer: {record.s_customer_name or record.s_customer_new_name or 'N/A'}\n"
        f"Status: {record.s_status or 'N/A'}\n"
        f"Contact Person: {record.s_Person_name or 'N/A'}\n"
        f"Department: {record.s_department or 'N/A'}\n"
        f"Designation: {record.s_designation or 'N/A'}\n"
        f"Created At: {record.s_created_at or 'N/A'}\n"
        f"Expected Revenue: {record.s_expected_revenue or 'N/A'}"
    )

# --------------------------------------------------
# CUSTOMER COUNT
# --------------------------------------------------

def get_customer_count_reply():

    total = CustomerInfo.objects.count()

    return f"Total registered customers: {total}."

def search_customer(message, is_staff=False):

    if not is_staff:
        return "Access restricted. Only Admin users can search individual customer details."

    match = re.search(
        r"(?:search|find|show|get)\s+(?:customer\s+)?(.+?)(?:\s+details)?$",
        message,
        re.IGNORECASE
    )

    if not match:
        return "Please provide a customer name or customer code."

    search_term = match.group(1).strip(" ?.")

    record = CustomerInfo.objects.filter(
        Q(cu_name__icontains=search_term) |
        Q(cu_customercode__icontains=search_term)
    ).first()

    if not record:
        return f"No customer found matching '{search_term}'."

    return (
        f"Customer Name: {record.cu_name or 'N/A'}\n"
        f"Customer Code: {record.cu_customercode or 'N/A'}\n"
        f"Customer Type: {record.cu_type or 'N/A'}\n"
        f"Contact Person: {record.cu_customerperson or 'N/A'}\n"
        f"Designation: {record.cu_designation or 'N/A'}\n"
        f"Contact Number: {record.cu_contactno or 'N/A'}\n"
        f"Email: {record.cu_email or 'N/A'}\n"
        f"Address: {record.cu_address or 'N/A'}"
    )
# --------------------------------------------------
# EXTRACT RECORD NUMBER
# --------------------------------------------------

def extract_record_number(message):

    match = re.search(
        r"(?:for|number|no\.?|id)\s*[:#]?\s*([A-Za-z0-9_-]+)",
        message,
        re.IGNORECASE,
    )

    if match:
        return match.group(1)

    match = re.search(
        r"\b[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+\b",
        message,
    )

    if match:
        return match.group(0)

    return None


# --------------------------------------------------
# SEARCH CONSIGNMENT
# --------------------------------------------------

def search_consignment(message, is_staff=False, context=None):

    if not is_staff:
        return (
            "Access restricted. Only Admin users can search "
            "individual consignment details."
        )

    number = extract_record_number(message)

    if not number:
        return "Please provide a consignment number to search."
    record=get_consignment_queryset(context).filter(
        co_consignmentnumber__iexact=number
    ).first()

    if not record:
        return f"No consignment found for {number}."

    return (
        f"Consignment Number: {record.co_consignmentnumber or 'N/A'}\n"
        f"Date: {record.co_consignmentdate or 'N/A'}\n"
        f"Customer: {record.co_customer or 'N/A'}\n"
        f"Vehicle Number: {record.co_vehicelnumber or 'N/A'}\n"
        f"Vehicle Type: {record.co_vehicletype or 'N/A'}\n"
        f"From: {record.co_fromlocaion or 'N/A'}\n"
        f"To: {record.co_tolocation or 'N/A'}\n"
        f"Status: {record.co_status or 'N/A'}\n"
        f"Freight Amount: {record.co_freight_amount or 'N/A'}\n"
        f"Remarks: {record.co_remarks or 'N/A'}"
    )


# --------------------------------------------------
# CUSTOMER NAME EXTRACTION
# --------------------------------------------------

def get_customer_name(message):

    match = re.search(
        r"(?:for customer|belong to|customer)\s+(.+?)\s*$",
        message,
        re.IGNORECASE,
    )

    if match:
        return match.group(1).strip(" ?.")

    return None


# --------------------------------------------------
# CUSTOMER-WISE CONSIGNMENT SEARCH
# --------------------------------------------------

def search_customer_consignments(message, is_staff=False):

    customer_name = get_customer_name(message)

    if not customer_name:
        return "Please provide a customer name."

    records = get_consignment_queryset().filter(
        co_customer__cu_name__icontains=customer_name
    )

    total = records.count()

    if total == 0:
        return f"No consignments found for customer {customer_name}."

    message_lower = message.lower()

    count_keywords = ["how many", "count", "total number"]

    if any(word in message_lower for word in count_keywords):
        return f"Total consignments for {customer_name}: {total}."

    if not is_staff:
        return (
            f"Total consignments for {customer_name}: {total}. "
            "Only Admin users can view individual consignment details."
        )

    results = [
        f"Customer: {customer_name}",
        f"Total consignments: {total}",
        "",
    ]

    for record in records[:20]:
        results.append(
            f"Consignment Number: {record.co_consignmentnumber or 'N/A'}\n"
            f"Date: {record.co_consignmentdate or 'N/A'}\n"
            f"Customer: {record.co_customer or 'N/A'}\n"
            f"From: {record.co_fromlocaion or 'N/A'}\n"
            f"To: {record.co_tolocation or 'N/A'}\n"
            f"Status: {record.co_status or 'N/A'}"
        )

    if total > 20:
        results.append(
            f"\nShowing first 20 of {total} consignments."
        )

    return "\n\n".join(results)


# --------------------------------------------------
# SEARCH CONSIGNMENT GOODS
# --------------------------------------------------

def search_consignment_goods(message, is_staff=False):

    if not is_staff:
        return (
            "Access restricted. Only Admin users can search "
            "individual consignment goods details."
        )

    number = extract_record_number(message)

    if not number:
        return "Please provide a consignment number to search."

    records = ConsignmentgoodsInfo.objects.select_related(
        "cg_consignmentnumber",
        "cg_currency_type",
        "cg_consigner",
        "cg_consignee",
        "cg_description",
        "cg_consignmenttype",
    ).filter(
        cg_consignmentnumber__co_consignmentnumber__iexact=number
    )

    if not records.exists():
        return f"No consignment goods found for {number}."

    results = []

    for index, record in enumerate(records, start=1):
        results.append(
            f"Goods Record {index}\n"
            f"Consignment Number: {record.cg_consignmentnumber or 'N/A'}\n"
            f"Description: {record.cg_description or 'N/A'}\n"
            f"Consignor: {record.cg_consigner or 'N/A'}\n"
            f"Consignee: {record.cg_consignee or 'N/A'}\n"
            f"Invoice Number: {record.cg_consignerinvoice or 'N/A'}\n"
            f"Quantity: {record.cg_qty if record.cg_qty is not None else 'N/A'}\n"
            f"Loaded Quantity: {record.cg_loaded_qty if record.cg_loaded_qty is not None else 'N/A'}\n"
            f"Weight: {record.cg_weight if record.cg_weight is not None else 'N/A'}\n"
            f"Height: {record.cg_height or 'N/A'}\n"
            f"Width: {record.cg_width or 'N/A'}\n"
            f"Length: {record.cg_length or 'N/A'}\n"
            f"CBM: {record.cg_cbm if record.cg_cbm is not None else 'N/A'}\n"
            f"Currency: {record.cg_currency_type or 'N/A'}\n"
            f"Goods Value: {record.cg_consignervalue if record.cg_consignervalue is not None else 'N/A'}\n"
            f"Arrival Date: {record.cg_arrival_date or 'N/A'}\n"
            f"Unloading Date: {record.cg_unloading_date or 'N/A'}"
        )

    return "\n\n".join(results)


# --------------------------------------------------
# SEARCH ENQUIRY
# --------------------------------------------------

def search_enquiry(message, is_staff=False):

    if not is_staff:
        return (
            "Access restricted. Only Admin users can search "
            "individual enquiry details."
        )

    enquiry_number = extract_record_number(message)

    if not enquiry_number:
        return "Please provide an enquiry number to search."

    record = EnquirynoteInfo.objects.select_related(
        "en_customername",
        "en_status",
        "en_fromlocaion",
        "en_tolocation",
    ).filter(
        en_enquirynumber__iexact=enquiry_number
    ).first()

    if not record:
        return f"No enquiry found for {enquiry_number}."

    return (
        f"Enquiry Number: {record.en_enquirynumber or 'N/A'}\n"
        f"Customer: {record.en_customername or 'N/A'}\n"
        f"Status: {record.en_status or 'N/A'}\n"
        f"From: {record.en_fromlocaion or 'N/A'}\n"
        f"To: {record.en_tolocation or 'N/A'}\n"
        f"Pickup Date: {record.en_pickupdatetime or 'N/A'}\n"
        f"Business Type: {record.en_business_type or 'N/A'}\n"
        f"Movement Type: {record.en_movement_type or 'N/A'}\n"
        f"Trip Type: {record.en_trip_type or 'N/A'}\n"
        f"Number of Vehicles: {record.en_no_of_vehicles or 'N/A'}\n"
        f"Number of Pieces: {record.en_no_of_pcs or 'N/A'}\n"
        f"Weight: {record.en_weight or 'N/A'}"
    )


# --------------------------------------------------
# CONSIGNMENT STATUS SUMMARY
# --------------------------------------------------

def get_consignment_status_summary():

    status_data = (
        ConsignmentdetailInfo.objects
        .values("co_status__status_title")
        .annotate(total=Count("id"))
        .order_by("co_status__status_title")
    )

    if not status_data.exists():
        return "No consignment status records found."

    results = ["Consignment Status Summary:"]

    for item in status_data:
        status = item["co_status__status_title"] or "Not Assigned"
        results.append(f"{status}: {item['total']}")

    return "\n".join(results)


# --------------------------------------------------
# CONSIGNMENT COUNT BY STATUS
# --------------------------------------------------

def get_consignment_count_by_status(status):

    total = ConsignmentdetailInfo.objects.filter(
        co_status__status_title__icontains=status
    ).count()

    if total == 0:
        return f"No consignments found with status '{status}'."

    return f"Total consignments with status {status}: {total}."


# --------------------------------------------------
# MAIN SMS HANDLER
# --------------------------------------------------

def handle_sms_query(message, is_staff=False, context=None, conversation=None):

    # IMPORTANT: Initialize before using message_lower
    message_lower = message.lower().strip()

    if context is None:
        context = {}

    # Detect Brandix filter
    if "brandix" in message_lower:
        context["plant"] = "Brandix"
    print("SMS MESSAGE:", message_lower)
    print("SMS CONTEXT BEFORE SAVE:", context)
    print("CONVERSATION ID:", conversation.id if conversation else None)

    if context is not None and conversation:
        conversation.context = context
        conversation.save(update_fields=["context"])
        print("SAVED CONTEXT:", conversation.context)

    if not is_sms_query(message_lower) and not context:
        return None

    # General SMS information
    if any(word in message_lower for word in [
        "what is sms",
        "about sms",
        "shipment management system",
        "explain sms",
    ]):
        return get_sms_general_info()

    # Status-wise summary
    if any(word in message_lower for word in [
        "consignments by status",
        "consignment status summary",
        "shipment status summary",
        "status wise consignments",
    ]):
        return get_consignment_status_summary()

    # Completed consignments
    if (
        "completed" in message_lower
        and any(word in message_lower for word in ["consignment", "shipment"])
    ):
        return get_consignment_count_by_status("Completed")

    # In-progress consignments
    if (
        any(word in message_lower for word in ["in progress", "work in progress"])
        and any(word in message_lower for word in ["consignment", "shipment"])
    ):
        return get_consignment_count_by_status("Work In Progress")

    # Enquiry search
    if any(word in message_lower for word in [
        "enquiry details",
        "show enquiry",
        "find enquiry",
        "search enquiry",
    ]):
        return search_enquiry(message, is_staff)
    # Plant-wise shipment search
    if (
            context.get("plant")
            and any(word in message_lower for word in ["show", "list", "find", "display"])
            and any(word in message_lower for word in ["shipment", "consignment"])
    ):
        queryset = get_consignment_queryset(context)
        count = queryset.count()

        return (
            f"Brandix Shipments Found: {count}\n"
            "Use a follow-up question to filter these shipments further."
        )

    # Customer-wise consignment search and count
    if (
        ("customer" in message_lower or "belong to" in message_lower)
        and any(word in message_lower for word in ["consignment", "shipment"])
    ):
        return search_customer_consignments(message, is_staff)

    # Consignment goods search
    if any(word in message_lower for word in [
        "consignment goods",
        "goods details",
        "shipment goods",
        "goods information",
        "find goods",
    ]):
        return search_consignment_goods(message, is_staff)

    # Individual consignment search
    if any(word in message_lower for word in [
        "consignment details",
        "show consignment",
        "find consignment",
        "search consignment",
    ]):
        return search_consignment(
            message,
            is_staff,
            context=context
        )

    # Sales search, count and status summary
    if "sales" in message_lower or "sale" in message_lower:

        # Individual sales search
        if any(word in message_lower for word in [
            "search", "find", "show", "get",
        ]):
            return search_sales(message, is_staff)

        # Sales count and status summary
        if any(word in message_lower for word in [
            "how many", "total", "count", "status", "summary",
        ]):
            return get_sales_count_reply(message)

    # Customer search and count
    if "customer" in message_lower:

        # Individual customer search
        if any(word in message_lower for word in [
            "search", "find", "show", "get",
        ]):
            return search_customer(message, is_staff)

        # Customer count
        if any(word in message_lower for word in [
            "how many", "total", "count", "registered",
        ]):
            return get_customer_count_reply()
    # General record counts
    if any(word in message_lower for word in [
        "how many",
        "total",
        "count",
    ]):
        return get_sms_count_reply(message, context=context)

    return (
        "I can help with shipment information, consignment details, "
        "consignment goods, enquiry records and shipment status. "
        "Please ask a specific question."
    )

