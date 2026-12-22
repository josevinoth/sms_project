
import re

from django.db.models import Count, Sum

from sms_app.models import (
    TripdetailInfo,
    VehiclemasterInfo,
    Vehicle_allotmentInfo,
    ConsignmentdetailInfo,
    Trip_approval_info,
    DrivermasterInfo,
    driver_settlement_info,
    EnquirynoteInfo,
    TransInvoiceInfo,
)
from datetime import datetime
from django.utils import timezone

# --------------------------------------------------
# COMMON QUERYSETS
# --------------------------------------------------

def get_trip_queryset():
    return TripdetailInfo.objects.select_related(
        "tr_enquirynumber",
        "tr_consignmentnumber",
        "tr_vehiclesource",
        "tr_vehicletype",
        "tr_departedlocation",
        "tr_reportedlocation",
        "tr_operational_status",
        "tr_approval",
    ).all()


def get_vehicle_allotment_queryset():
    return Vehicle_allotmentInfo.objects.select_related(
        "va_enquirynumber",
        "va_vehiclesource",
        "va_vehicletype",
        "va_vehiclenumber",
        "va_vendor",
        "va_status",
    ).all()


def get_consignment_queryset():
    return ConsignmentdetailInfo.objects.select_related(
        "co_enquirynumber",
        "co_customer",
        "co_status",
        "co_fromlocaion",
        "co_tolocation",
    ).all()


# --------------------------------------------------
# QUESTION IDENTIFICATION
# --------------------------------------------------

def is_tms_query(message):
    message = message.lower()

    keywords = [
        "trip",
        "vehicle allotment",
        "vehicle allocation",
        "consignment",
        "driver settlement",
        "driver master",
        "registered driver",
        "trip approval",
        "transport management",
        "transportation",
        "tms",
    ]

    return any(word in message for word in keywords)


# --------------------------------------------------
# GENERAL TMS INFORMATION
# --------------------------------------------------

def get_tms_general_info():
    return (
        "Transport Management System (TMS) manages transportation "
        "operations such as trip creation, vehicle allocation, "
        "consignment tracking, trip approvals and driver settlements."
    )

 # --------------------------------------------------
# COUNT FUNCTIONS
# --------------------------------------------------



def get_tms_count_reply(message):

    message = message.lower()

    # Calculate vehicle availability only for vehicle questions
    if re.search(r"\bavailable vehicles?\b|\bvehicle availability\b|\b(in trip|busy vehicles?|vehicles? in trip)\b|\ballotted vehicles?\b", message):

        counts = get_vehicle_availability_counts()

        if re.search(r"\bavailable vehicles?\b", message):
            return f"Total available vehicles: {counts['available']}."

        if re.search(r"\b(in trip|busy vehicles?|vehicles? in trip)\b", message):
            return f"Total vehicles in trip / busy: {counts['busy']}."

        if re.search(r"\ballotted vehicles?\b", message):
            return f"Total allotted vehicles: {counts['allotted']}."

        return get_available_vehicle_reply()

    # Active trip count
    if re.search(r"\b(active trips?|ongoing trips?)\b", message):
        count = TripdetailInfo.objects.filter(
            tr_operational_status__status__in=[
                "Trip Started",
                "Work In Progress"
            ]
        ).count()
        return f"Total active trips: {count}."

    # Trip approval count
    if re.search(r"\btrip approvals?\b", message):
        count = Trip_approval_info.objects.count()
        return f"Total trip approval records: {count}."

    # Vehicle allocation count
    if re.search(r"\bvehicle allotments?\b|\bvehicle allocations?\b", message):
        count = Vehicle_allotmentInfo.objects.count()
        return f"Total vehicle allocation records: {count}."

    # Consignment count - only handle unfiltered total questions.
    if (
            re.search(r"\bconsignments?\b", message)
            and re.search(
        r"\b(how many|count|total|number of)\b",
        message
    )
            and not re.search(
        r"\b(attached|market)\b",
        message
    )
    ):
        count = ConsignmentdetailInfo.objects.count()
        return f"Total consignment records: {count}."

    # Registered driver count
    if re.search(r"\bregistered drivers?\b|\bdriver master\b", message):
        count = DrivermasterInfo.objects.count()
        return f"Total registered driver records: {count}."

    # Driver settlement count
    if re.search(r"\bdriver settlements?\b", message):
        count = driver_settlement_info.objects.count()
        return f"Total driver settlement records: {count}."

    # Simple total trip count only
    if re.search(
            r"^\s*(what is the )?(total|overall)\s+trips?\s*(count|records)?[?.!]*\s*$",
            message
    ):
        count = TripdetailInfo.objects.count()
        return f"Total trip records: {count}."

# --------------------------------------------------
# TRIP STATUS SUMMARY
# --------------------------------------------------

def get_trip_status_summary():

    summary = (
        TripdetailInfo.objects
        .values("tr_operational_status__status")
        .annotate(total=Count("id"))
        .order_by("tr_operational_status__status")
    )

    result = ["Trip status summary:"]

    for item in summary:
        status = item["tr_operational_status__status"] or "Not assigned"
        result.append(f"{status}: {item['total']}")

    return "\n".join(result)

# --------------------------------------------------
# LATEST TRIPS
# --------------------------------------------------

def get_latest_trips_reply(limit=10, export_data=None):

    trips = get_trip_queryset().order_by(
        "-tr_created_at",
        "-id"
    )[:limit]

    if not trips:
        return "No trip records found."

    result = [
        f"Latest {len(trips)} trips from database:"
    ]

    export_rows = []

    for index, trip in enumerate(trips, start=1):

        trip_number = trip.tr_tripnumber or "N/A"
        driver = trip.tr_drivername or "N/A"
        vehicle = trip.tr_vehiclenumber or "N/A"
        departure_date = trip.tr_departeddate or "N/A"
        from_location = trip.tr_departedlocation or "N/A"
        to_location = trip.tr_reportedlocation or "N/A"

        result.append(
            f"\n{index}. Trip Number: {trip_number}\n"
            f"   Driver: {driver}\n"
            f"   Vehicle: {vehicle}\n"
            f"   Departure Date: {departure_date}\n"
            f"   From: {from_location}\n"
            f"   To: {to_location}"
        )

        export_rows.append([
            index,
            str(trip_number),
            str(driver),
            str(vehicle),
            str(departure_date),
            str(from_location),
            str(to_location)
        ])

    if export_data is not None:
        export_data["headers"] = [
            "S.No.",
            "Trip Number",
            "Driver",
            "Vehicle",
            "Departure Date",
            "From",
            "To"
        ]

        export_data["rows"] = export_rows

    return "\n".join(result)
# --------------------------------------------------
# TRIP DETAILS SEARCH
# --------------------------------------------------


def search_trip(message):

    match = re.search(
        r"\bfor\s+([A-Za-z0-9_-]+)",
        message,
        re.IGNORECASE,
    )

    if not match:
        match = re.search(
            r"\btrip\s+(?:number|no|id)\s*[:#-]?\s*([A-Za-z0-9_-]+)",
            message,
            re.IGNORECASE,
        )

    if not match:
        return None

    trip_number = match.group(1).upper()

    trip = get_trip_queryset().filter(
        tr_tripnumber__iexact=trip_number
    ).first()

    if not trip:
        return f"No trip found with trip number {trip_number}."

    return (
        f"Trip Number: {trip.tr_tripnumber or 'Not available'}\n"
        f"Vehicle Number: {trip.tr_vehiclenumber or 'Not available'}\n"
        f"Vehicle Type: {trip.tr_vehicletype or 'Not available'}\n"
        f"Vehicle Source: {trip.tr_vehiclesource or 'Not available'}\n"
        f"Departure Location: {trip.tr_departedlocation or 'Not available'}\n"
        f"Reported Location: {trip.tr_reportedlocation or 'Not available'}\n"
        f"Operational Status: {trip.tr_operational_status or 'Not available'}\n"
        f"Approval Status: {trip.tr_approval or 'Not available'}\n"
        f"Remarks: {trip.tr_remarks or 'Not available'}"
    )


# --------------------------------------------------
# CONSIGNMENT DETAILS SEARCH
# --------------------------------------------------


def search_consignment(message):

    match = re.search(
        r"\bfor\s+([A-Za-z0-9_-]+)",
        message,
        re.IGNORECASE,
    )

    if not match:
        match = re.search(
            r"\bconsignment\s+(?:number|no|id)\s*[:#-]?\s*([A-Za-z0-9_-]+)",
            message,
            re.IGNORECASE,
        )

    if not match:
        return None

    consignment_number = match.group(1)

    consignment = get_consignment_queryset().filter(
        co_consignmentnumber__iexact=consignment_number
    ).first()

    if not consignment:
        return f"No consignment found with number {consignment_number}."

    return (
        f"Consignment Number: {consignment.co_consignmentnumber or 'Not available'}\n"
        f"Consignment Date: {consignment.co_consignmentdate or 'Not available'}\n"
        f"Customer: {consignment.co_customer or 'Not available'}\n"
        f"Vehicle Number: {consignment.co_vehicelnumber or 'Not available'}\n"
        f"Vehicle Type: {consignment.co_vehicletype or 'Not available'}\n"
        f"From Location: {consignment.co_fromlocaion or 'Not available'}\n"
        f"To Location: {consignment.co_tolocation or 'Not available'}\n"
        f"Status: {consignment.co_status or 'Not available'}\n"
        f"Remarks: {consignment.co_remarks or 'Not available'}"
    )


# --------------------------------------------------
# VEHICLE ALLOCATION SEARCH
# --------------------------------------------------

def search_vehicle_allotment(message):

    match = re.search(
        r"\benquiry\s*(?:number|no)?\s*[:#-]?\s*([A-Za-z0-9_-]+)\b",
        message,
        re.IGNORECASE,
    )

    if not match:
        return None

    enquiry_number = match.group(1)

    records = get_vehicle_allotment_queryset().filter(
        va_enquirynumber__en_enquirynumber__iexact=enquiry_number
    )[:20]

    if not records:
        return f"No vehicle allocation found for enquiry {enquiry_number}."

    result = [
        f"Vehicle allocation details for enquiry {enquiry_number}:"
    ]

    for record in records:
        vehicle_number = (
            record.va_vehiclenumber
            or record.va_vehiclenumber_mkt
            or "Not available"
        )

        result.append(
            f"\nVehicle Type: {record.va_vehicletype or 'Not available'}\n"
            f"Vehicle Number: {vehicle_number}\n"
            f"Vehicle Source: {record.va_vehiclesource or 'Not available'}\n"
            f"Status: {record.va_status or 'Not available'}\n"
            f"Remarks: {record.va_remarks or 'Not available'}"
        )

    return "\n".join(result)


# --------------------------------------------------
# DRIVER SETTLEMENT SUMMARY
# --------------------------------------------------

def get_driver_settlement_summary():

    summary = driver_settlement_info.objects.aggregate(
        total_advance=Sum("ds_tripadvance"),
        total_expense=Sum("ds_tripexpense"),
        total_balance=Sum("ds_balance"),
    )

    return (
        "Driver settlement summary:\n"
        f"Total trip advance: {summary['total_advance'] or 0}\n"
        f"Total trip expense: {summary['total_expense'] or 0}\n"
        f"Total balance: {summary['total_balance'] or 0}"
    )


def search_enquiry(message):
    match = re.search(r"\bEN_\d+\b", message, re.IGNORECASE)

    if not match:
        return None

    enquiry_number = match.group(0)

    enquiry = EnquirynoteInfo.objects.filter(
        en_enquirynumber__iexact=enquiry_number
    ).select_related(
        "en_customername",
        "en_customerdepartment",
        "en_status",
        "en_business_type",
        "en_movement_type",
        "en_trip_type",
        "en_fromlocaion",
        "en_tolocation",
    ).first()

    if not enquiry:
        return f"No enquiry found with number {enquiry_number}."

    return (
        f"Enquiry Number: {enquiry.en_enquirynumber}\n"
        f"Customer: {enquiry.en_customername or 'Not available'}\n"
        f"Department: {enquiry.en_customerdepartment or 'Not available'}\n"
        f"Status: {enquiry.en_status or 'Not available'}\n"
        f"Business Type: {enquiry.en_business_type or 'Not available'}\n"
        f"Movement Type: {enquiry.en_movement_type or 'Not available'}\n"
        f"Trip Type: {enquiry.en_trip_type or 'Not available'}\n"
        f"From: {enquiry.en_fromlocaion or 'Not available'}\n"
        f"To: {enquiry.en_tolocation or 'Not available'}\n"
        f"Number of Vehicles: {enquiry.en_no_of_vehicles}\n"
        f"Number of Pieces: {enquiry.en_no_of_pcs}\n"
        f"Weight: {enquiry.en_weight or 'Not available'}"
    )
# --------------------------------------------------
# TOP CUSTOMERS BY TRIPS THIS MONTH
# --------------------------------------------------

def get_top_customers_by_trips(limit=5):

    today = timezone.localdate()

    month_start = today.replace(day=1)

    customers = (
        TripdetailInfo.objects
        .filter(
            tr_created_at__date__gte=month_start,
            tr_created_at__date__lte=today,
            tr_enquirynumber__en_customername__isnull=False
        )
        .values(
            "tr_enquirynumber__en_customername__cu_name"
        )
        .annotate(
            trip_count=Count("id")
        )
        .order_by(
            "-trip_count",
            "tr_enquirynumber__en_customername__cu_name"
        )[:limit]
    )

    if not customers:
        return "No customer trips found for this month."

    result = [
        f"Top {limit} customers by trips this month:",
        ""
    ]

    for index, customer in enumerate(customers, start=1):

        customer_name = (
            customer["tr_enquirynumber__en_customername__cu_name"]
            or "Unknown"
        )

        result.append(
            f"{index}. {customer_name} - "
            f"{customer['trip_count']} trips"
        )

    return "\n".join(result)
# --------------------------------------------------
# MAIN TMS HANDLER
# --------------------------------------------------

def get_top_customers_by_trips_this_month():
    today = timezone.localdate()
    month_start = today.replace(day=1)

    rankings = (
        TripdetailInfo.objects
        .filter(
            tr_created_at__date__range=(month_start, today),
            tr_enquirynumber__en_customername__isnull=False,
        )
        .exclude(
            tr_enquirynumber__en_customername__cu_name=""
        )
        .values(
            "tr_enquirynumber__en_customername__cu_name"
        )
        .annotate(total_trips=Count("id"))
        .order_by("-total_trips")[:5]
    )

    if not rankings:
        return "No customer trips found for this month."

    result = ["Top 5 customers by trips this month:"]

    for index, item in enumerate(rankings, start=1):
        customer = item[
            "tr_enquirynumber__en_customername__cu_name"
        ]
        total = item["total_trips"]

        result.append(f"{index}. {customer}: {total} trips")

    return "\n".join(result)

def get_branch_pending_pod_ranking():
    rankings = (
        TransInvoiceInfo.objects
        .filter(
            ti_trip__tc_pod_attachment=""
        )
        .exclude(
            ti_branch__isnull=True
        )
        .exclude(
            ti_branch__exact=""
        )
        .values("ti_branch")
        .annotate(
            total_pending=Count("ti_trip_id", distinct=True)
        )
        .order_by("-total_pending")
    )

    if not rankings:
        return "No pending POD records found for invoice-linked trips."

    result = [
        "Branch-wise pending PODs (invoice-linked trips only):"
    ]

    for index, item in enumerate(rankings, start=1):
        result.append(
            f"{index}. {item['ti_branch']}: "
            f"{item['total_pending']} pending PODs"
        )

    return "\n".join(result)

def handle_tms_query(message, is_staff=False, export_data=None):

    message_lower = message.lower().strip()
    # Top customers by trips this month
    if (
            "customer" in message_lower
            and "trip" in message_lower
            and "month" in message_lower
            and ("top" in message_lower or "highest" in message_lower)
    ):
        return get_top_customers_by_trips_this_month()

    # Branch-wise pending POD ranking
    if (
            ("branch" in message_lower or "branches" in message_lower)
            and "pod" in message_lower
            and any(
        word in message_lower
        for word in ["pending", "most", "highest"]
    )
    ):
        return get_branch_pending_pod_ranking()

    # Allow POD pending/missing queries to reach the database chatbot
    pod_pending_terms = [
        "pending",
        "missing",
        "without",
        "not uploaded",
        "not available",
        "no pod",
        "not recorded",
    ]

    if (
        ("pod" in message_lower or "proof of delivery" in message_lower)
        and any(term in message_lower for term in pod_pending_terms)
    ):
        print("POD PENDING QUERY: Bypassing TMS handler")
        return None
    # Top customers by trips this month
    if (
            "top" in message_lower
            and "customer" in message_lower
            and "trip" in message_lower
            and "month" in message_lower
    ):
        return get_top_customers_by_trips(limit=5)

    # General TMS information
    if any(word in message_lower for word in [
        "what is tms",
        "about tms",
        "general information about tms",
        "explain tms",
        "transport management system",
    ]):
        return get_tms_general_info()

    # Sensitive information protection
    sensitive_keywords = [
        "driver contact",
        "driver phone",
        "driver mobile",
        "driver number",
        "drivernumber",
        "driving licence",
        "driving license",
        "driver licence",
        "driver license",
        "driver personal details",
        "driver personal information",
        "licence expiry",
        "license expiry",
        "driver aadhaar",
        "driver aadhar",
        "driver pan",
    ]

    if any(word in message_lower for word in sensitive_keywords):
        return (
            "Sorry, driver personal and sensitive information such as "
            "contact numbers, phone numbers and driving licence details "
            "cannot be shared through the chatbot."
        )

    # Individual vehicle allocation search - BEFORE enquiry counts
    if any(word in message_lower for word in [
        "vehicle allocation",
        "vehicle allotment",
        "show vehicle",
        "find vehicle",
        "search vehicle",
    ]):
        print("VEHICLE ALLOCATION SEARCH HIT:", message_lower)

        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual vehicle allocation records."
            )

        reply = search_vehicle_allotment(message)

        print("VEHICLE ALLOCATION SEARCH RESULT:", reply)

        if reply:
            return reply


    # Driver source summary - check BEFORE driver list
    if any(word in message_lower for word in [
        "driver source summary",
        "drivers by vehicle source",
        "driver ownership summary",
    ]):
        return get_driver_source_summary()

    # Driver list
    if any(word in message_lower for word in [
        "driver list",
        "show all drivers",
        "show drivers",
        "list drivers",
        "registered drivers list",
    ]):
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual driver records."
            )

        return get_driver_list()


    # Driver management

    if any(word in message_lower for word in [
        "driver list",
        "show all drivers",
        "show drivers",
        "list drivers",
        "registered drivers list",
    ]):
        if not is_staff:
            return "Sorry, you do not have permission to view individual driver records."

        return get_driver_list()

    if any(word in message_lower for word in [
        "driver source summary",
        "drivers by vehicle source",
        "driver ownership summary",
    ]):
        return get_driver_source_summary()

    if any(word in message_lower for word in [
        "driver details",
        "find driver",
        "search driver",
        "driver id",
    ]):
        if not is_staff:
            return "Sorry, you do not have permission to view individual driver records."

        reply = search_driver(message)
        if reply:
            return reply

    if any(word in message_lower for word in [
        "how many drivers",
        "total drivers",
        "driver count",
        "registered drivers",
    ]):
        return get_driver_count_reply()

    # Enquiry query debugging
    print("BEFORE ENQUIRY COUNT:", message_lower)

    enquiry_reply = get_enquiry_count_reply(message_lower)

    print("ENQUIRY COUNT RESULT:", enquiry_reply)

    if enquiry_reply:
        return enquiry_reply
    # Individual enquiry search - BEFORE enquiry counts
    if any(word in message_lower for word in [
        "enquiry details",
        "show enquiry",
        "find enquiry",
        "search enquiry",
    ]):
        print("INDIVIDUAL ENQUIRY SEARCH HIT:", message_lower)

        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual enquiry records."
            )

        reply = search_enquiry(message)

        print("INDIVIDUAL ENQUIRY SEARCH RESULT:", reply)

        if reply:
            return reply

    # Trip status summary and individual status counts
    trip_statuses = [
        "Awaiting Trip Approval",
        "Awaiting Trip Settlement",
        "Cancellation with Billing",
        "Cancellation without Billing",
        "Ready for Invoice",
        "Trip Cancelled",
        "Trip Closed",
        "Trip Settled",
        "Trip Started",
        "Work In Progress",
    ]

    # Individual trip status count
    for status in trip_statuses:
        if (
            "trip" in message_lower
            and status.lower() in message_lower
            and any(word in message_lower for word in [
                "how many", "count", "number of"
            ])
        ):
            total = TripdetailInfo.objects.filter(
                tr_operational_status__status__iexact=status
            ).count()

            return f"Total trips with status '{status}': {total}."

    # Overall trip status summary
    if (
        "trip status" in message_lower
        or "status of trips" in message_lower
        or "trips by operational status" in message_lower
        or "operational status summary" in message_lower
        or "trips by status" in message_lower
    ):
        return get_trip_status_summary()
    print("TMS HANDLER HIT:", message_lower)


    # Active trip and vehicle availability queries
    if re.search(r"\b(active trips?|ongoing trips?)\b", message_lower):
        return get_tms_count_reply(message_lower)

    if (
        "available vehicle" in message_lower
        or "vehicle availability" in message_lower
        or "in trip" in message_lower
        or "busy vehicle" in message_lower
        or "allotted vehicle" in message_lower
    ):
        return get_tms_count_reply(message_lower)

    # Admin-only individual searches
    if not is_staff:
        restricted_keywords = [
            "show trip",
            "find trip",
            "trip details",
            "consignment details",
            "show consignment",
            "find consignment",
            "vehicle allocation details",
            "show vehicle allocation",
            "find vehicle allocation",
            "show vehicle allotment",
            "find vehicle allotment",
            "driver settlement details",
            "settlement summary",
        ]

        if any(word in message_lower for word in restricted_keywords):
            return (
                "Sorry, you do not have permission to view "
                "individual TMS records."
            )

    # Trips between date range
    date_match = re.search(
        r"trips?\s+from\s+([a-z]+\s+\d{1,2})"
        r"(?:,?\s*(\d{4}))?\s+to\s+"
        r"([a-z]+\s+\d{1,2})(?:,?\s*(\d{4}))?",
        message_lower
    )

    if date_match:
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual trip records."
            )

        from datetime import datetime

        start_text = date_match.group(1)
        start_year = date_match.group(2)

        end_text = date_match.group(3)
        end_year = date_match.group(4)

        if not start_year or not end_year:
            return "Which year would you like to check?"

        try:
            start_date = datetime.strptime(
                f"{start_text} {start_year}",
                "%B %d %Y"
            ).date()

            end_date = datetime.strptime(
                f"{end_text} {end_year}",
                "%B %d %Y"
            ).date()

        except ValueError:
            return "Please provide valid dates."

        if start_date > end_date:
            return "Start date should not be after end date."

        trips = get_trip_queryset().filter(
            tr_departeddate__date__range=(start_date, end_date)
        ).order_by("-tr_departeddate")

        total = trips.count()

        if total == 0:
            return "No trips found for the given date range."

        result = [
            f"Trips from {start_date} to {end_date}:"
        ]

        for index, trip in enumerate(trips[:50], start=1):
            result.append(
                f"\n{index}. Trip Number: {trip.tr_tripnumber or 'N/A'}"
                f"\n   Departure Date: {trip.tr_departeddate or 'N/A'}"
            )

        result.append(
            f"\nFound {total} matching records. "
            f"Showing up to 50 records."
        )

        return "\n".join(result)
    # Individual trip search - BEFORE counts
    if any(word in message_lower for word in [
        "trip details",
        "show trip",
        "find trip",
        "search trip",
    ]):
        reply = search_trip(message)
        if reply:
            return reply

    # Individual consignment search
    if any(word in message_lower for word in [
        "consignment details",
        "show consignment",
        "find consignment",
        "search consignment",
    ]):
        reply = search_consignment(message)
        if reply:
            return reply

    if (
            "available vehicles" in message_lower
            or "which vehicles are available" in message_lower
            or "vehicle availability" in message_lower
    ):
        return get_available_vehicle_reply()

    # Vehicles by status
    if (
            "vehicles by status" in message_lower
            or "vehicle status" in message_lower
            or "active vehicles" in message_lower
            or "inactive vehicles" in message_lower
    ):
        reply = get_vehicles_by_status(message_lower)
        if reply:
            return reply


    # Latest trips list
    if re.search(
        r"\b(last|latest|recent)\s+\d*\s*trips?\b",
        message_lower
    ):
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual trip records."
            )

        match = re.search(r"\b(\d+)\s+trips?\b", message_lower)
        limit = int(match.group(1)) if match else 10
        limit = min(limit, 50)

        return get_latest_trips_reply(limit, export_data=export_data)
    # Individual vehicle allocation search
    if any(word in message_lower for word in [
        "vehicle allocation",
        "vehicle allotment",
        "show vehicle",
        "find vehicle",
        "search vehicle",
    ]):
        reply = search_vehicle_allotment(message)
        if reply:
            return reply

    # Driver settlement summary
    if (
        "settlement summary" in message_lower
        or "total driver settlement" in message_lower
    ):
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "driver settlement summaries."
            )

        return get_driver_settlement_summary()

    # General count questions - AFTER individual searches
    count_reply = get_tms_count_reply(message_lower)

    if count_reply:
        return count_reply

    return None

def get_vehicle_availability_counts():

    COMPLETED_STATUS_IDS = [2, 3, 4, 5, 6, 7, 9, 10]

    vehicles = VehiclemasterInfo.objects.all()

    counts = {
        "total": 0,
        "available": 0,
        "busy": 0,
        "allotted": 0,
    }

    for vehicle in vehicles:
        reg_num = vehicle.vm_registrationnumber

        latest_trip = TripdetailInfo.objects.filter(
            tr_vehiclenumber=reg_num
        ).order_by("-tr_created_at", "-id").first()

        latest_allotment = Vehicle_allotmentInfo.objects.filter(
            va_vehiclenumber=vehicle
        ).order_by("-id").first()

        if latest_trip:
            status_id = (
                latest_trip.tc_financestatus.id
                if latest_trip.tc_financestatus else None
            )

            if status_id in COMPLETED_STATUS_IDS:

                if (
                    latest_allotment
                    and latest_allotment.va_enquirynumber_id
                    != latest_trip.tr_enquirynumber_id
                ):
                    newer_trip = TripdetailInfo.objects.filter(
                        tr_enquirynumber=latest_allotment.va_enquirynumber,
                        tr_vehiclenumber=reg_num
                    ).first()

                    if (
                        not newer_trip
                        or newer_trip.tc_financestatus_id
                        not in COMPLETED_STATUS_IDS
                    ):
                        counts["allotted"] += 1
                    else:
                        counts["available"] += 1
                else:
                    counts["available"] += 1

            else:
                counts["busy"] += 1

        else:
            if latest_allotment:
                counts["allotted"] += 1
            else:
                counts["available"] += 1

        counts["total"] += 1

    return counts


def get_available_vehicle_reply():

    counts = get_vehicle_availability_counts()

    return (
        f"Vehicle Availability Summary:\n"
        f"Total Vehicles: {counts['total']}\n"
        f"Available: {counts['available']}\n"
        f"In Trip / Busy: {counts['busy']}\n"
        f"Allotted: {counts['allotted']}"
    )


def get_vehicles_by_status(message):

    message = message.lower()

    if "inactive" in message:
        status = "Inactive"
    elif "active" in message:
        status = "Active"
    else:
        vehicles = (
            VehiclemasterInfo.objects
            .values("vm_status__active_inactive")
            .annotate(total=Count("id"))
            .order_by("vm_status__active_inactive")
        )

        result = ["Vehicle status summary:"]

        for vehicle in vehicles:
            status_name = (
                vehicle["vm_status__active_inactive"] or "Not assigned"
            )
            result.append(
                f"{status_name}: {vehicle['total']}"
            )

        return "\n".join(result)

    count = VehiclemasterInfo.objects.filter(
        vm_status__active_inactive__iexact=status
    ).count()

    return f"Total {status.lower()} vehicles: {count}."


def get_enquiry_count_reply(message):
    message = message.lower()

    if "enquir" not in message:
        return None

    # Enquiries grouped by status
    if "by status" in message or "status wise" in message:
        statuses = (
            EnquirynoteInfo.objects
            .values("en_status__status_title")
            .annotate(total=Count("id"))
            .order_by("en_status__status_title")
        )

        result = ["Enquiry status summary:"]
        for item in statuses:
            status = item["en_status__status_title"] or "Not assigned"
            result.append(f"- {status}: {item['total']}")

        return "\n".join(result)

    # Total enquiry count - only count questions
    if any(word in message for word in [
        "total enquiries",
        "how many enquiries",
        "enquiry count",
        "enquiries are there",
    ]):
        count = EnquirynoteInfo.objects.count()
        return f"Total enquiry records: {count}."

    return None


def get_driver_count_reply():
    total = DrivermasterInfo.objects.count()
    return f"Total registered drivers: {total}."


def get_driver_list():
    drivers = DrivermasterInfo.objects.all().order_by("dm_name")
    total = drivers.count()

    if total == 0:
        return "No registered drivers found."

    result = [
        "REGISTERED DRIVERS",
        "=" * 35,
        f"Total drivers: {total}",
        ""
    ]

    for index, driver in enumerate(drivers[:10], start=1):
        source = (
            str(driver.dm_vehiclesource)
            if driver.dm_vehiclesource else "N/A"
        )

        result.append(
            f"{index}. Driver Name: {driver.dm_name or 'N/A'}\n"
            f"   Driver ID: {driver.dm_id or 'N/A'}\n"
            f"   Vehicle Source: {source}\n"
        )

    result.append(f"Showing {min(total, 10)} of {total} drivers.")
    return "\n".join(result)



def search_driver(message):
    # Example: Show driver details for DR001
    match = re.search(
        r"\b(?:for|id)\s*[:#-]?\s*([A-Za-z0-9_-]+)\s*$",
        message,
        re.IGNORECASE
    )

    # Example: Search driver DR001
    if not match:
        match = re.search(
            r"\b(?:search|find)\s+driver\s+([A-Za-z0-9_-]+)\b",
            message,
            re.IGNORECASE
        )

    if not match:
        return "Please provide a valid Driver ID."

    driver_id = match.group(1)

    driver = DrivermasterInfo.objects.filter(
        dm_id__iexact=driver_id
    ).first()

    if not driver:
        return f"No driver found with ID: {driver_id}."

    source = (
        str(driver.dm_vehiclesource)
        if driver.dm_vehiclesource else "N/A"
    )

    return (
        "DRIVER DETAILS\n"
        "==============================\n"
        f"Driver Name: {driver.dm_name or 'N/A'}\n"
        f"Driver ID: {driver.dm_id or 'N/A'}\n"
        f"Vehicle Source: {source}"
    )


def get_driver_source_summary():
    sources = (
        DrivermasterInfo.objects
        .values("dm_vehiclesource__ow_ownership")
        .annotate(total=Count("id"))
        .order_by("-total")
    )

    result = ["DRIVERS BY VEHICLE SOURCE", "=" * 35]

    for item in sources:
        source = item["dm_vehiclesource__ow_ownership"] or "Not assigned"
        result.append(f"{source}: {item['total']}")

    return "\n".join(result)

