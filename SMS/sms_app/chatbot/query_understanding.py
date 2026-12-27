import re
from datetime import datetime, timedelta
from .model_discovery import get_model_schema
from .query_validator import is_sensitive_field


LLM_MODEL = "gemma3:1b"

def extract_requested_limit(question, default=10):
    patterns = [
        r"\b(?:latest|newest|recent)\s+(\d+)\b",
        r"\b(\d+)\s+(?:latest|newest|most recent|most recently created|recently created|recent)\b",
        r"\blast\s+(\d+)\b",
        r"\b(?:show|list|display|get)\s+(\d+)\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, question, re.IGNORECASE)

        if match:
            return min(int(match.group(1)), 100)

    return default

def extract_consignment_date_filter(question):
    """
    Extract date filters for consignment queries.

    Supports:
    - 01st Dec to 05th Dec
    - 1 Dec to 5 Dec
    - Dec 1 to Dec 5
    - December 1, 2026 to December 5, 2026
    """

    question_lower = question.lower()

    if any(term in question_lower for term in [
        "created",
        "creation date",
        "record creation"
    ]):
        date_field = "co_created_at"
    else:
        date_field = "co_consignmentdate"

    filters = []

    month_pattern = (
        r"January|February|March|April|May|June|July|August|"
        r"September|October|November|December|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
    )

    date_pattern = re.compile(
        rf"\b(?:"
        rf"(?P<day_first>\d{{1,2}})(?:st|nd|rd|th)?\s+"
        rf"(?P<month_first>{month_pattern})"
        rf"|"
        rf"(?P<month_second>{month_pattern})\s+"
        rf"(?P<day_second>\d{{1,2}})(?:st|nd|rd|th)?"
        rf")"
        rf"(?:,?\s*(?P<year>20\d{{2}}))?\b",
        re.IGNORECASE
    )

    dates = []

    for match in date_pattern.finditer(question):
        month = match.group("month_first") or match.group("month_second")
        day = match.group("day_first") or match.group("day_second")
        year = match.group("year") or datetime.now().year

        try:
            parsed_date = datetime.strptime(
                f"{day} {month} {year}",
                "%d %b %Y"
            )
        except ValueError:
            try:
                parsed_date = datetime.strptime(
                    f"{day} {month} {year}",
                    "%d %B %Y"
                )
            except ValueError:
                continue

        dates.append(parsed_date.date())

    if not dates:
        return filters

    is_date_range = (
        len(dates) >= 2
        and re.search(r"\b(to|between|until|till)\b", question_lower)
    )

    if is_date_range:
        start_date = dates[0]
        end_date = dates[1]

        # Handle a date range crossing December and January.
        if end_date < start_date:
            if start_date.month == 12 and end_date.month == 1:
                end_date = end_date.replace(year=end_date.year + 1)

        filters.extend([
            {
                "model": "sms_app.ConsignmentdetailInfo",
                "field": date_field,
                "lookup": "gte",
                "value": start_date.isoformat()
            },
            {
                "model": "sms_app.ConsignmentdetailInfo",
                "field": date_field,
                "lookup": "lte",
                "value": end_date.isoformat()
            }
        ])

    elif any(term in question_lower for term in [
        "from", "after", "since"
    ]):
        filters.append({
            "model": "sms_app.ConsignmentdetailInfo",
            "field": date_field,
            "lookup": "gte",
            "value": dates[0].isoformat()
        })

    elif any(term in question_lower for term in [
        "before", "until", "till"
    ]):
        filters.append({
            "model": "sms_app.ConsignmentdetailInfo",
            "field": date_field,
            "lookup": "lte",
            "value": dates[0].isoformat()
        })

    else:
        filters.append({
            "model": "sms_app.ConsignmentdetailInfo",
            "field": date_field,
            "lookup": "exact",
            "value": dates[0].isoformat()
        })

    return filters

ALLOWED_MODELS = {
    "sms_app.AssetInfo",
    "sms_app.Employee",
    "sms_app.Vendor_info",
    "sms_app.Product_info",
    "sms_app.Branch",
    "sms_app.Department_info",
    "sms_app.CustomerInfo",
    "sms_app.Warehouse_stock_info",
    "sms_app.Assign_asset_info",
    "sms_app.User_extInfo",
    "sms_app.SalesInfo",
    "sms_app.Enquiry_Info",
    "sms_app.TripdetailInfo",
    "sms_app.VehiclemasterInfo",
    "sms_app.EnquirynoteInfo",
    "sms_app.Vehicle_allotmentInfo",
    "sms_app.Enquirynotevehicle",
    "sms_app.Warehouse_goods_info",
    "sms_app.Location_info",
    "sms_app.ConsignmentdetailInfo",
    "sms_app.TransInvoiceInfo",
}


MODEL_KEYWORDS = {
    "sms_app.AssetInfo": ["asset", "assets"],

    "sms_app.User_extInfo": [
        "employee", "employees", "staff",
        "user", "users", "user profile", "user profiles"
    ],

    "sms_app.Vendor_info": [
        "vendor", "vendors", "supplier", "suppliers"
    ],

    "sms_app.Product_info": ["product", "products"],

    "sms_app.Branch": ["branch", "branches"],

    "sms_app.Department_info": ["department", "departments"],

    "sms_app.CustomerInfo": ["customer", "customers"],

    "sms_app.Warehouse_stock_info": [
        "warehouse stock", "warehouse", "stock records"
    ],

    "sms_app.Assign_asset_info": [
        "asset assignment", "asset assignments"
    ],

    "sms_app.SalesInfo": ["sales", "sale records"],

    # Existing enquiry module
    "sms_app.Enquiry_Info": [
        "sales enquiry", "sales enquiries"
    ],

    # TMS modules
    "sms_app.TripdetailInfo": [
        "trip", "trips", "trip details", "trip records"
    ],

    "sms_app.VehiclemasterInfo": [
        "vehicle", "vehicles", "registered vehicle",
        "registered vehicles", "fleet"
    ],

    "sms_app.EnquirynoteInfo": [
        "tms enquiry", "tms enquiries",
        "enquiry note", "enquiry notes",
        "transport enquiry", "transport enquiries"
    ],

    "sms_app.Vehicle_allotmentInfo": [
        "vehicle allotment", "vehicle allotments",
        "allotment", "allotments"
    ],

    "sms_app.Enquirynotevehicle": [
        "enquiry vehicle", "enquiry vehicles",
        "requested vehicles", "vehicle requirements"
    ],
"sms_app.Warehouse_goods_info": [
    "warehouse",
    "warehouses",
    "warehouse goods",
    "warehouse stock",
    "stock records",
    "goods records",
    "stored goods"
],

"sms_app.Location_info": [
    "location",
    "locations",
    "registered location",
    "registered locations",
    "business location",
    "business locations"
],
"sms_app.ConsignmentdetailInfo": [
    "consignment",
    "consignments",
    "shipment",
    "shipments",
    "consigner shipment",
    "consigner shipments",
    "consignor shipment",
    "consignor shipments",
],
"sms_app.TransInvoiceInfo": [
    "invoice",
    "invoices",
    "invoiced",
    "billing",
    "billings",
],
}


TRIP_STATUS_FIELD = "tr_operational_status__status"

TRIP_STATUSES = {
    "started": "Trip Started",
    "trip started": "Trip Started",
    "work in progress": "Work In Progress",
    "awaiting approval": "Awaiting Trip Approval",
    "awaiting trip approval": "Awaiting Trip Approval",
    "awaiting settlement": "Awaiting Trip Settlement",
    "awaiting trip settlement": "Awaiting Trip Settlement",
    "closed": "Trip Closed",
    "trip closed": "Trip Closed",
    "settled": "Trip Settled",
    "trip settled": "Trip Settled",
    "cancelled": "Trip Cancelled",
    "trip cancelled": "Trip Cancelled",
    "ready for invoice": "Ready for Invoice",
    "cancellation with billing": "Cancellation with Billing",
    "cancellation without billing": "Cancellation without Billing",
}

VEHICLE_STATUS_FIELD = "vm_status__active_inactive"

ENQUIRY_STATUS_FIELD = "en_status__status_title"

ALLOTMENT_STATUS_FIELD = "va_status__replacement_status"

def extract_vehicle_ownership_filter(question, model_label):
    question_lower = question.lower()

    if re.search(r"\battached\b", question_lower):
        ownership = "ATTACHED"

    elif re.search(r"\bmarket\b", question_lower):
        ownership = "MARKET"

    else:
        return []

    if model_label == "sms_app.TripdetailInfo":
        field = "tr_vehiclesource__ow_ownership"

    elif model_label == "sms_app.ConsignmentdetailInfo":
        field = "tripdetailinfo__tr_vehiclesource__ow_ownership"

    else:
        return []

    return [{
        "model": model_label,
        "field": field,
        "lookup": "exact",
        "value": ownership
    }]

def get_relevant_schema(question, top_k=10):

    schema = get_model_schema()
    question_lower = question.lower()

    # Invoice and billing questions
    if any(term in question_lower for term in [
        "invoice",
        "invoices",
        "invoiced",
        "billing",
    ]):
        selected_labels = ["sms_app.TransInvoiceInfo"]

    # 1. Give priority to trip-related questions
    elif "trip" in question_lower and (
        "vehicle" in question_lower
        or "registration number" in question_lower
    ):
        selected_labels = ["sms_app.TripdetailInfo"]

    # 2. TMS enquiries
    elif (
        any(term in question_lower for term in [
            "tms enquiry", "tms enquiries",
            "enquiry note", "enquiry notes",
            "transport enquiry", "transport enquiries"
        ])
        or re.search(
            r"\b\d{2}-\d{2}_[A-Z]{3}_EN_\d+\b",
            question,
            re.IGNORECASE
        )
    ):
        selected_labels = ["sms_app.EnquirynoteInfo"]

    # 3. Sales enquiries
    elif any(term in question_lower for term in [
        "sales enquiry", "sales enquiries"
    ]):
        selected_labels = ["sms_app.Enquiry_Info"]

    # 4. Specific location codes (BVM MAA, BVM BLR, MC MAA, etc.)
    elif re.search(
        r"\b(?:BVM|MC)\s+[A-Z]{3}\b",
        question,
        re.IGNORECASE
    ):
        selected_labels = ["sms_app.Location_info"]

    # 4. Warehouse questions
    elif any(term in question_lower for term in [
        "warehouse",
        "warehouses",
        "stock records",
        "goods records",
        "stored goods",
        "goods",
        "checked-in",
        "checked in",
        "checked-out",
        "checked out",
        "partially checked-out",
        "partially checked out"
    ]):
        selected_labels = ["sms_app.Warehouse_goods_info"]

    # 5. Location questions
    elif any(term in question_lower for term in [
        "location",
        "locations",
        "registered location",
        "registered locations"
    ]):
        selected_labels = ["sms_app.Location_info"]

    else:

        selected_labels = []
        matched_keywords = []

        # Match the most specific keywords first
        for model_label, keywords in MODEL_KEYWORDS.items():

            for keyword in keywords:

                if keyword in question_lower:
                    matched_keywords.append(
                        (model_label, keyword)
                    )

        if matched_keywords:

            matched_keywords.sort(
                key=lambda item: len(item[1]),
                reverse=True
            )

            selected_labels = [
                matched_keywords[0][0]
            ]

        # Vehicle assignment and allotment questions
        vehicle_allotment_terms = [
            "assigned",
            "replaced",
            "cancelled",
            "canceled",
            "allotment",
            "allotments",
        ]

        if (
            (
                any(word in question_lower for word in [
                    "vehicle", "vehicles"
                ])
                and any(term in question_lower for term in
                        vehicle_allotment_terms)
            )
            or (
                "driver" in question_lower
                and "replaced" in question_lower
            )
        ):
            selected_labels = [
                "sms_app.Vehicle_allotmentInfo"
            ]

    # Build selected model information
    selected_models = []

    for model_label in selected_labels:

        if model_label not in ALLOWED_MODELS:
            continue

        model_info = schema.get(model_label)

        if not model_info:
            continue

        safe_fields = [
            {
                "name": field["name"],
                "type": field["type"]
            }
            for field in model_info["fields"]
            if not is_sensitive_field(field["name"])
        ]

        selected_models.append({
            "model_name": model_label,
            "fields": safe_fields
        })

    return selected_models

def build_count_plan(model_label, question):

    question_lower = question.lower()
    filters = []
    # Invoice date filters
    if model_label == "sms_app.TransInvoiceInfo":
        if "this month" in question_lower:
            today = datetime.now().date()
            month_start = today.replace(day=1)

            if today.month == 12:
                next_month = today.replace(
                    year=today.year + 1,
                    month=1,
                    day=1
                )
            else:
                next_month = today.replace(
                    month=today.month + 1,
                    day=1
                )

            month_end = next_month - timedelta(days=1)

            filters.extend([
                {
                    "model": model_label,
                    "field": "ti_inv_date",
                    "lookup": "gte",
                    "value": month_start.isoformat()
                },
                {
                    "model": model_label,
                    "field": "ti_inv_date",
                    "lookup": "lte",
                    "value": month_end.isoformat()
                }
            ])

    # Asset assignment
    if model_label == "sms_app.AssetInfo":

        if "unassigned" in question_lower:
            filters.append({
                "model": model_label,
                "field": "asset_assignedto",
                "lookup": "isnull",
                "value": True
            })

        elif "assigned" in question_lower:
            filters.append({
                "model": model_label,
                "field": "asset_assignedto",
                "lookup": "isnull",
                "value": False
            })

    # Trip operational status
    elif model_label == "sms_app.TripdetailInfo":
        # Attached / Market vehicle filter
        filters.extend(
            extract_vehicle_ownership_filter(
                question,
                model_label
            )
        )

        if "no status" in question_lower or "without status" in question_lower:
            filters.append({
                "model": model_label,
                "field": TRIP_STATUS_FIELD,
                "lookup": "isnull",
                "value": True
            })

        elif "active" in question_lower:
            filters = [
                {
                    "model": model_label,
                    "field": TRIP_STATUS_FIELD,
                    "lookup": "exact",
                    "value": "Trip Started"
                },
                {
                    "model": model_label,
                    "field": TRIP_STATUS_FIELD,
                    "lookup": "exact",
                    "value": "Work In Progress"
                }
            ]

        else:
            matched_status = None

            for phrase, status in TRIP_STATUSES.items():
                if phrase in question_lower:
                    matched_status = status
                    break

            if matched_status:
                filters.append({
                    "model": model_label,
                    "field": TRIP_STATUS_FIELD,
                    "lookup": "exact",
                    "value": matched_status
                })

    # Vehicle status
    elif model_label == "sms_app.VehiclemasterInfo":

        if "inactive" in question_lower:
            filters.append({
                "model": model_label,
                "field": VEHICLE_STATUS_FIELD,
                "lookup": "exact",
                "value": "Inactive"
            })

        elif "active" in question_lower:
            filters.append({
                "model": model_label,
                "field": VEHICLE_STATUS_FIELD,
                "lookup": "exact",
                "value": "Active"
            })

    # TMS enquiry status
    elif model_label == "sms_app.EnquirynoteInfo":

        enquiry_statuses = {
            "cancellation without billing": "Cancellation without Billing",
            "cancellation with billing": "Cancellation with Billing",
            "work in progress": "Work In Progress",
            "completed": "Completed",
            "on hold": "Hold",
            "hold": "Hold",
            "cancelled": "Cancelled",
            "canceled": "Cancelled",
        }

        # Match longer phrases before shorter phrases
        for phrase, status in enquiry_statuses.items():

            if phrase in question_lower:
                filters.append({
                    "model": model_label,
                    "field": ENQUIRY_STATUS_FIELD,
                    "lookup": "exact",
                    "value": status
                })
                break
    # Warehouse goods status and check-in/check-out
    elif model_label == "sms_app.Warehouse_goods_info":

        warehouse_status_field = "wh_goods_status__status_title"
        check_in_out_field = "wh_check_in_out__check_in_out_name"

        if "partially checked-out" in question_lower or \
           "partially checked out" in question_lower:

            filters.append({
                "model": model_label,
                "field": check_in_out_field,
                "lookup": "exact",
                "value": "Partially Check-Out"
            })

        elif "checked-in" in question_lower or \
             "checked in" in question_lower:

            filters.append({
                "model": model_label,
                "field": check_in_out_field,
                "lookup": "exact",
                "value": "Checked-In"
            })

        elif "checked-out" in question_lower or \
             "checked out" in question_lower:

            filters.append({
                "model": model_label,
                "field": check_in_out_field,
                "lookup": "exact",
                "value": "Checked-Out"
            })

        elif "completed" in question_lower:
            filters.append({
                "model": model_label,
                "field": warehouse_status_field,
                "lookup": "exact",
                "value": "Completed"
            })

    # Location active/inactive status
    elif model_label == "sms_app.Location_info":

        if "inactive" in question_lower:
            filters.append({
                "model": model_label,
                "field": "loc_status__active_inactive",
                "lookup": "exact",
                "value": "Inactive"
            })

        elif "active" in question_lower:
            filters.append({
                "model": model_label,
                "field": "loc_status__active_inactive",
                "lookup": "exact",
                "value": "Active"
            })

    # Vehicle allotment status
    elif model_label == "sms_app.Vehicle_allotmentInfo":

        if "driver" in question_lower and "replaced" in question_lower:
            matched_status = "Driver Replaced"

        elif "replaced" in question_lower:
            matched_status = "Vehicle Replaced"

        elif "assigned" in question_lower:
            matched_status = "Vehicle Assigned"

        elif "cancelled" in question_lower or "canceled" in question_lower:
            matched_status = "Vehicle Cancelled"

        elif "trip completed" in question_lower:
            matched_status = "Trip Completed"

        elif "rate approval" in question_lower:
            matched_status = "Rate Approval Needed"

        else:
            matched_status = None

        if matched_status:
            filters.append({
                "model": model_label,
                "field": ALLOTMENT_STATUS_FIELD,
                "lookup": "exact",
                "value": matched_status
            })

    # Consignment filters
    elif model_label == "sms_app.ConsignmentdetailInfo":
        # Attached / Market vehicle filter
        filters.extend(
            extract_vehicle_ownership_filter(
                question,
                model_label
            )
        )


        # Date filters
        date_filters = extract_consignment_date_filter(question)
        filters.extend(date_filters)

        # Fallback: month name (e.g. "for december month" or "this month")
        if not date_filters:
            q_lower = question.lower()
            month_map = {
                "january": 1, "jan": 1, "february": 2, "feb": 2,
                "march": 3, "mar": 3, "april": 4, "apr": 4,
                "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
                "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
                "october": 10, "oct": 10, "november": 11, "nov": 11,
                "december": 12, "dec": 12,
            }
            matched_month = None
            if "this month" in q_lower:
                matched_month = datetime.now().month
            else:
                for m_name, m_num in month_map.items():
                    if re.search(rf"\b{m_name}\b", q_lower):
                        matched_month = m_num
                        break
            if matched_month:
                import calendar
                year_match = re.search(r"\b(20\d{2})\b", q_lower)
                target_year = int(year_match.group(1)) if year_match else datetime.now().year
                last_day = calendar.monthrange(target_year, matched_month)[1]
                filters.append({
                    "model": model_label,
                    "field": "co_consignmentdate",
                    "lookup": "gte",
                    "value": f"{target_year}-{matched_month:02d}-01",
                })
                filters.append({
                    "model": model_label,
                    "field": "co_consignmentdate",
                    "lookup": "lte",
                    "value": f"{target_year}-{matched_month:02d}-{last_day:02d}",
                })

        # Consignor name
        consignor_match = re.search(
            r"\b(?!(?:how|many)\b)([A-Za-z0-9&.'-]+)\s+consignor\b",
            question,
            re.IGNORECASE
        )

        # Also support: consignor shipments for Brandix
        if not consignor_match:
            consignor_match = re.search(
                r"\bconsignor\s+(?:shipments?|consignments?)\s+"
                r"(?:for|of)\s+([A-Za-z0-9&.'-]+)",
                question,
                re.IGNORECASE
            )

        if consignor_match:
            filters.append({
                "model": model_label,
                "field": "cg_consignmentnumber__cg_consigner__consigner_name",
                "lookup": "icontains",
                "value": consignor_match.group(1).strip()
            })

        # Customer name
        customer_match = re.search(
            r"\b([A-Za-z0-9&.'-]+)\s+customer\b",
            question,
            re.IGNORECASE
        )

        if not customer_match:
            customer_match = re.search(
                r"\bcustomer\s+(?:shipments?|consignments?)\s+"
                r"(?:for|of)\s+([A-Za-z0-9&.'-]+)",
                question,
                re.IGNORECASE
            )

        if customer_match:
            filters.append({
                "model": model_label,
                "field": "co_customer__cu_name",
                "lookup": "icontains",
                "value": customer_match.group(1).strip()
            })

    return {
        "understood": True,
        "operation": "count",
        "models": [model_label],
        "fields": {},
        "filters": filters,
        "filter_operator": (
            "OR"
            if model_label == "sms_app.TripdetailInfo"
            and "active" in question_lower
            else "AND"
        ),
        "relationships": [],
        "group_by": [],
        "order_by": [],
        "limit": 20

    }


def build_search_plan(model_label, question):

    question_lower = question.lower()

    match = re.search(
        r"(?:named|called|containing|number|for|at)\s+(.+)",
        question,
        re.IGNORECASE
    )

    search_term = (
        match.group(1).strip().strip("?. ")
        if match else None
    )

    # Extract warehouse branch separately
    warehouse_branch_match = re.search(
        r"\b(?:at|in|from|for)\s+(BVM\s+[A-Z]{3})\b",
        question,
        re.IGNORECASE
    )

    # Do not treat the branch name as a general search term
    if model_label == "sms_app.Warehouse_goods_info" and warehouse_branch_match:
        search_term = None

    searchable_fields = {
        "sms_app.Product_info": ["prod_name"],
        "sms_app.Vendor_info": ["vend_name"],
        "sms_app.CustomerInfo": ["cu_name"],
        "sms_app.AssetInfo": [
            "asset_number", "asset_serial_num1"
        ],
        "sms_app.TripdetailInfo": ["tr_tripnumber"],
        "sms_app.VehiclemasterInfo": ["vm_registrationnumber"],
        "sms_app.EnquirynoteInfo": [
            "en_enquirynumber",
            "en_customername__cu_name"
        ],
        "sms_app.Warehouse_goods_info": [
            "wh_branch__loc_name",
            "wh_customer_name__cu_name"
        ],
        "sms_app.Location_info": [
            "loc_name",
            "loc_city__city_name",
            "loc_state__state_name",
            "loc_country__country_name"
        ],
    }

    display_fields = {
        "sms_app.Product_info": ["prod_name"],
        "sms_app.Vendor_info": ["vend_name"],
        "sms_app.CustomerInfo": ["cu_name"],
        "sms_app.AssetInfo": ["asset_number"],
        "sms_app.TripdetailInfo": [
            "tr_tripnumber",
            "tr_vehiclenumber",
            "tr_operational_status__status"
        ],
        "sms_app.VehiclemasterInfo": [
            "vm_registrationnumber",
            "vm_status__active_inactive"
        ],
        "sms_app.EnquirynoteInfo": [
            "en_enquirynumber",
            "en_customername__cu_name",
            "en_status__status_title",
            "en_created_at"
        ],
        "sms_app.Warehouse_goods_info": [
            "wh_goods_status__status_title",
            "wh_check_in_out__check_in_out_name",
            "wh_branch__loc_name",
            "wh_customer_name__cu_name"
        ],
        "sms_app.Location_info": [
            "loc_name",
            "loc_city__city_name",
            "loc_state__state_name",
            "loc_country__country_name",
            "loc_status__active_inactive"
        ],
    }

    fields = searchable_fields.get(model_label)

    if not fields:
        return None

    filters = []

    # General search
    if search_term and model_label != "sms_app.Location_info":

        if model_label == "sms_app.EnquirynoteInfo":

            if re.search(
                r"\b\d{2}-\d{2}_[A-Z]{3}_EN_\d+\b",
                search_term,
                re.IGNORECASE
            ):
                selected_fields = ["en_enquirynumber"]
            else:
                selected_fields = ["en_customername__cu_name"]

        else:
            selected_fields = fields

        for field in selected_fields:
            filters.append({
                "model": model_label,
                "field": field,
                "lookup": "icontains",
                "value": search_term
            })

    # TMS enquiry status filter
    if model_label == "sms_app.EnquirynoteInfo":

        enquiry_statuses = {
            "cancellation without billing": "Cancellation without Billing",
            "cancellation with billing": "Cancellation with Billing",
            "work in progress": "Work In Progress",
            "completed": "Completed",
            "on hold": "Hold",
            "hold": "Hold",
            "cancelled": "Cancelled",
            "canceled": "Cancelled",
        }

        for phrase, status in enquiry_statuses.items():

            if phrase in question_lower:
                filters.append({
                    "model": model_label,
                    "field": "en_status__status_title",
                    "lookup": "exact",
                    "value": status
                })
                break

    # Warehouse goods filters
    elif model_label == "sms_app.Warehouse_goods_info":

        check_in_out_field = "wh_check_in_out__check_in_out_name"
        warehouse_status_field = "wh_goods_status__status_title"

        if (
                "partially checked-out" in question_lower
                or "partially checked out" in question_lower
        ):
            filters.append({
                "model": model_label,
                "field": check_in_out_field,
                "lookup": "exact",
                "value": "Partially Check-Out"
            })

        elif "checked-in" in question_lower or "checked in" in question_lower:
            filters.append({
                "model": model_label,
                "field": check_in_out_field,
                "lookup": "exact",
                "value": "Checked-In"
            })

        elif "checked-out" in question_lower or "checked out" in question_lower:
            filters.append({
                "model": model_label,
                "field": check_in_out_field,
                "lookup": "exact",
                "value": "Checked-Out"
            })

        if "completed" in question_lower:
            filters.append({
                "model": model_label,
                "field": warehouse_status_field,
                "lookup": "exact",
                "value": "Completed"
            })

        # Warehouse branch filter
        if warehouse_branch_match:
            filters.append({
                "model": model_label,
                "field": "wh_branch__loc_name",
                "lookup": "exact",
                "value": warehouse_branch_match.group(1).upper()
            })

    # Location filters
    elif model_label == "sms_app.Location_info":

        # Active / inactive status
        if "inactive" in question_lower:
            filters.append({
                "model": model_label,
                "field": "loc_status__active_inactive",
                "lookup": "exact",
                "value": "Inactive"
            })

        elif "active" in question_lower or "available" in question_lower:
            filters.append({
                "model": model_label,
                "field": "loc_status__active_inactive",
                "lookup": "exact",
                "value": "Active"
            })

        # Specific location name, e.g. BVM MAA
        location_match = re.search(
            r"\b(?:BVM|MC)\s+[A-Z]{3}\b",
            question,
            re.IGNORECASE
        )

        if location_match:
            filters.append({
                "model": model_label,
                "field": "loc_name",
                "lookup": "exact",
                "value": location_match.group(0).upper()
            })

        else:
            # City filter
            cities = [
                "Bengaluru",
                "Coimbatore",
                "Hyderabad",
                "Chennai",
                "Pondichery"
            ]

            for city in cities:
                if city.lower() in question_lower:
                    filters.append({
                        "model": model_label,
                        "field": "loc_city__city_name",
                        "lookup": "icontains",
                        "value": city
                    })
                    break

            # State filter
            states = [
                "Karnataka",
                "Tamil Nadu",
                "Telangana"
            ]

            for state in states:
                if state.lower() in question_lower:
                    filters.append({
                        "model": model_label,
                        "field": "loc_state__state_name",
                        "lookup": "icontains",
                        "value": state
                    })
                    break
    return {
        "understood": True,
        "operation": "list",
        "models": [model_label],
        "fields": {
            model_label: display_fields[model_label]
        },
        "filters": filters,
        "filter_operator": (
    "AND"
    if model_label in [
        "sms_app.EnquirynoteInfo",
        "sms_app.Warehouse_goods_info",
        "sms_app.Location_info"
    ]
    else "OR"
),
        "relationships": [],
        "group_by": [],
        "order_by": [],
        "limit": 20
    }
def understand_question(question):

    # Typo correction
    question = re.sub(
        r"\bvehcile\b",
        "vehicle",
        question,
        flags=re.IGNORECASE
    )

    question = re.sub(
        r"\b(consinger|consigner|consingor)\b",
        "consignor",
        question,
        flags=re.IGNORECASE
    )

    question = re.sub(
        r"\bvehciles?\b",
        lambda match: "vehicles" if match.group().lower().endswith("s") else "vehicle",
        question,
        flags=re.IGNORECASE
    )

    # POD pending / missing document queries
    question_lower = question.lower()

    pod_terms = [
        "pod",
        "proof of delivery"
    ]

    pod_pending_terms = [
        "pending",
        "missing",
        "without",
        "not uploaded",
        "not available",
        "no pod",
        "not recorded"
    ]

    if (
            any(term in question_lower for term in pod_terms)
            and any(term in question_lower for term in pod_pending_terms)
    ):
        query_plan = {
            "understood": True,
            "operation": "pod_pending",
            "models": ["sms_app.TripdetailInfo"],
            "fields": {},
            "filters": [],
            "filter_operator": "AND",
            "relationships": [],
            "group_by": [],
            "order_by": [],
            "limit": extract_requested_limit(question)
        }

        return {
            "query_plan": query_plan,
            "relevant_models": []
        }

    # Pending invoice queries
    invoice_pending_terms = [
        "pending",
        "not generated",
        "not created",
        "missing",
        "awaiting invoice",
        "without invoice"
    ]

    if (
            "invoice" in question_lower
            and any(term in question_lower for term in invoice_pending_terms)
    ):
        query_plan = {
            "understood": True,
            "operation": "invoice_pending",
            "models": ["sms_app.TripdetailInfo"],
            "fields": {},
            "filters": [],
            "filter_operator": "AND",
            "relationships": [],
            "group_by": [],
            "order_by": [],
            "limit": extract_requested_limit(question)
        }

        return {
            "query_plan": query_plan,
            "relevant_models": []
        }

    # Pending TMS enquiries
    if re.search(r"\bpending\s+(?:tms\s+)?enquir(?:y|ies)\b", question_lower):
        model_label = "sms_app.EnquirynoteInfo"

        query_plan = {
            "understood": True,
            "operation": "list",
            "models": [model_label],
            "fields": {
                model_label: [
                    "en_enquirynumber",
                    "en_status__status_title",
                    "en_created_at"
                ]
            },
            "filters": [
                {
                    "model": model_label,
                    "field": "en_status__status_title",
                    "lookup": "exact",
                    "value": "YTS"
                },
                {
                    "model": model_label,
                    "field": "en_status__status_title",
                    "lookup": "exact",
                    "value": "Work In Progress"
                }
            ],
            "filter_operator": "OR",
            "relationships": [],
            "group_by": [],
            "order_by": [
                {
                    "model": model_label,
                    "field": "en_created_at",
                    "direction": "descending"
                }
            ],
            "limit": extract_requested_limit(question, default=20)
        }

        return {
            "query_plan": query_plan,
            "relevant_models": [model_label]
        }

    relevant_models = get_relevant_schema(question)

    if not relevant_models:
        return {
            "query_plan": None,
            "relevant_models": [],
            "error": "No supported database model was found."
        }

    model_label = relevant_models[0]["model_name"]
    question_lower = question.lower()

    # Invoice amount aggregation
    if (
            model_label == "sms_app.TransInvoiceInfo"
            and any(term in question_lower for term in [
        "how much",
        "total amount",
        "total value",
        "total invoiced amount",
        "invoiced amount",
        "invoice amount",
        "total invoice amount",
        "sum",
    ])
    ):
        filters = []

        # Apply current-month filter when requested
        if "this month" in question_lower:
            today = datetime.now().date()
            month_start = today.replace(day=1)

            if today.month == 12:
                next_month = today.replace(
                    year=today.year + 1,
                    month=1,
                    day=1
                )
            else:
                next_month = today.replace(
                    month=today.month + 1,
                    day=1
                )

            month_end = next_month - timedelta(days=1)

            filters = [
                {
                    "model": model_label,
                    "field": "ti_inv_date",
                    "lookup": "gte",
                    "value": month_start.isoformat()
                },
                {
                    "model": model_label,
                    "field": "ti_inv_date",
                    "lookup": "lte",
                    "value": month_end.isoformat()
                }
            ]

        query_plan = {
            "understood": True,
            "operation": "aggregate",
            "models": [model_label],
            "fields": {},
            "filters": filters,
            "filter_operator": "AND",
            "aggregate": {
                "function": "sum",
                "field": "ti_total"
            },
            "relationships": [],
            "group_by": [],
            "order_by": [],
            "limit": 100
        }

        return {
            "query_plan": query_plan,
            "relevant_models": relevant_models
        }

    # Count questions
    count_phrases = [
        "how many",
        "count",
        "number of",
        "total number",
        "total count"
    ]

    is_count_question = any(
        phrase in question_lower
        for phrase in count_phrases
    )

    # List questions
    list_phrases = [
        "show",
        "list",
        "display",
        "what are",
        "give me",
        "names of",
        "latest",
        "newest",
        "recent",
        "most recent",
        "filter by",
    ]

    is_list_question = any(
        phrase in question_lower
        for phrase in list_phrases
    )

    if is_count_question:

        return {
            "query_plan": build_count_plan(
                model_label,
                question
            ),
            "relevant_models": relevant_models
        }

    # Search questions
    search_phrases = [
        "find",
        "search for",
        "look for"
    ]

    is_search_question = any(
        phrase in question_lower
        for phrase in search_phrases
    )

    if is_search_question:

        query_plan = build_search_plan(
            model_label,
            question
        )

        if query_plan:
            return {
                "query_plan": query_plan,
                "relevant_models": relevant_models
            }

    # Listing questions
    if is_list_question:

        schema_fields = relevant_models[0]["fields"]

        safe_fields = [
            field["name"]
            for field in schema_fields
            if field["type"] not in [
                "ForeignKey",
                "OneToOneField"
            ]
            and field["name"] != "id"
        ]

        # Existing modules
        if model_label == "sms_app.Vendor_info":
            safe_fields = ["vend_name"]

        elif model_label == "sms_app.CustomerInfo":
            safe_fields = ["cu_name"]

        elif model_label == "sms_app.SalesInfo":
            safe_fields = [
                "s_customer_new_name",
                "s_customer_type",
                "s_industry_type",
                "s_department",
                "s_status",
                "s_sale_number"
            ]

        elif model_label == "sms_app.User_extInfo":
            safe_fields = [
                "user__first_name",
                "user__last_name"
            ]

        elif model_label == "sms_app.AssetInfo":
            safe_fields = ["asset_number"]

        elif model_label == "sms_app.Location_info":
            safe_fields = [
                "loc_name",
                "loc_city__city_name",
                "loc_state__state_name",
                "loc_country__country_name",
                "loc_status__active_inactive"
            ]

        # TMS modules
        elif model_label == "sms_app.TripdetailInfo":

            # Default: Trip Number only
            safe_fields = ["tr_tripnumber"]

            # Trip number and vehicle number
            if (
                    "trip number" in question_lower
                    and "vehicle number" in question_lower
                    and "trip details" not in question_lower
            ):
                safe_fields = [
                    "tr_tripnumber",
                    "tr_vehiclenumber"
                ]

            # Complete trip details
            elif any(keyword in question_lower for keyword in [
                "trip details",
                "trip detail",
                "full details",
                "complete details"
            ]):
                safe_fields = [
                    "tr_tripnumber",
                    "tr_vehiclenumber",
                    "tr_operational_status__status",
                    "tr_created_at"
                ]

        elif model_label == "sms_app.VehiclemasterInfo":
            safe_fields = [
                "vm_registrationnumber",
                "vm_status__active_inactive"
            ]



        elif model_label == "sms_app.EnquirynoteInfo":

            if "enquiry number" in question_lower:

                safe_fields = ["en_enquirynumber"]


            else:

                safe_fields = [

                    "en_enquirynumber",

                    "en_status__status_title",

                    "en_created_at"

                ]

        elif model_label == "sms_app.Vehicle_allotmentInfo":
            safe_fields = [
                "va_status__replacement_status"
            ]

        elif model_label == "sms_app.Enquirynotevehicle":
            safe_fields = [
                "env_quantity"
            ]

        elif model_label == "sms_app.ConsignmentdetailInfo":
            safe_fields = [
                "co_consignmentnumber",
                "co_consignmentdate",
                "co_customer__cu_name",
                "cg_consignmentnumber__cg_consigner__consigner_name",
                "co_vehicelnumber",
            ]

        filters = []
        filter_operator = "AND"

        # Asset unassigned filter
        if (
            model_label == "sms_app.AssetInfo"
            and "unassigned" in question_lower
        ):
            filters.append({
                "model": model_label,
                "field": "asset_assignedto",
                "lookup": "isnull",
                "value": True
            })

        # Trip status filters
        elif model_label == "sms_app.TripdetailInfo":
            # Attached / Market vehicle filter
            filters.extend(
                extract_vehicle_ownership_filter(
                    question,
                    model_label
                )
            )

            if "no status" in question_lower or "without status" in question_lower:
                filters.append({
                    "model": model_label,
                    "field": TRIP_STATUS_FIELD,
                    "lookup": "isnull",
                    "value": True
                })

            elif "active" in question_lower:
                filters = [
                    {
                        "model": model_label,
                        "field": TRIP_STATUS_FIELD,
                        "lookup": "exact",
                        "value": "Trip Started"
                    },
                    {
                        "model": model_label,
                        "field": TRIP_STATUS_FIELD,
                        "lookup": "exact",
                        "value": "Work In Progress"
                    }
                ]
                filter_operator = "OR"

            else:
                for phrase, status in TRIP_STATUSES.items():
                    if phrase in question_lower:
                        filters.append({
                            "model": model_label,
                            "field": TRIP_STATUS_FIELD,
                            "lookup": "exact",
                            "value": status
                        })
                        break

        # Vehicle status filters
        elif model_label == "sms_app.VehiclemasterInfo":

            if "inactive" in question_lower:
                filters.append({
                    "model": model_label,
                    "field": VEHICLE_STATUS_FIELD,
                    "lookup": "exact",
                    "value": "Inactive"
                })

            elif "active" in question_lower:
                filters.append({
                    "model": model_label,
                    "field": VEHICLE_STATUS_FIELD,
                    "lookup": "exact",
                    "value": "Active"
                })

        # Enquiry status filters
        elif model_label == "sms_app.EnquirynoteInfo":

            enquiry_statuses = {
                "completed": "Completed",
                "on hold": "Hold",
                "hold": "Hold",
                "work in progress": "Work In Progress",
                "yts": "YTS",
                "cancelled": "Cancelled",
            }

            for phrase, status in enquiry_statuses.items():
                if phrase in question_lower:
                    filters.append({
                        "model": model_label,
                        "field": ENQUIRY_STATUS_FIELD,
                        "lookup": "exact",
                        "value": status
                    })
                    break

        # Allotment status filters
        elif model_label == "sms_app.Vehicle_allotmentInfo":

            allotment_statuses = {
                "vehicle assigned": "Vehicle Assigned",
                "vehicle replaced": "Vehicle Replaced",
                "driver replaced": "Driver Replaced",
                "vehicle cancelled": "Vehicle Cancelled",
                "trip completed": "Trip Completed",
                "rate approval": "Rate Approval Needed",
            }

            for phrase, status in allotment_statuses.items():
                if phrase in question_lower:
                    filters.append({
                        "model": model_label,
                        "field": ALLOTMENT_STATUS_FIELD,
                        "lookup": "exact",
                        "value": status
                    })
                    break

        # Location-specific search and filters
        if model_label == "sms_app.Location_info":

            location_plan = build_search_plan(
                model_label,
                question
            )

            if location_plan:
                filters = location_plan["filters"]
                filter_operator = location_plan["filter_operator"]
                safe_fields = location_plan["fields"][model_label]

        # Consignment filters
        elif model_label == "sms_app.ConsignmentdetailInfo":
            # Attached / Market vehicle filter
            filters.extend(
                extract_vehicle_ownership_filter(
                    question,
                    model_label
                )
            )

            # Date filters
            filters.extend(
                extract_consignment_date_filter(question)
            )

            # Consignment status filters
            if "completed" in question_lower:
                filters.append({
                    "model": model_label,
                    "field": "co_status__status_title",
                    "lookup": "exact",
                    "value": "Completed"
                })

            elif "pending" in question_lower:
                filters.append({
                    "model": model_label,
                    "field": "co_status__status_title",
                    "lookup": "exact",
                    "value": "Work In Progress"
                })
            # Consignor name
            consignor_match = re.search(
                r"\b(?!(?:how|many)\b)([A-Za-z0-9&.'-]+)\s+consignor\b",
                question,
                re.IGNORECASE
            )

            # Support: consignor shipments for Brandix
            if not consignor_match:
                consignor_match = re.search(
                    r"\bconsignor\s+(?:shipments?|consignments?)\s+"
                    r"(?:for|of)\s+([A-Za-z0-9&.'-]+)",
                    question,
                    re.IGNORECASE
                )

            # Support: Brandix shipments / Brandix shipments from a date
                if (
                        not consignor_match
                        and not re.search(
                    r"\b(?:from|to|in|filter by)\s+[A-Za-z]+\b",
                    question,
                    re.IGNORECASE
                )
                        and not re.search(
                    r"\b(?:all|completed|pending|cancelled|approved|rejected)\s+shipments?\b",
                    question,
                    re.IGNORECASE
                )
                ):
                    consignor_match = re.search(
                    r"\b([A-Za-z0-9&.'-]+)\s+shipments?\b",
                    question,
                    re.IGNORECASE
                )

            if consignor_match:
                filters.append({
                    "model": model_label,
                    "field": "cg_consignmentnumber__cg_consigner__consigner_name",
                    "lookup": "icontains",
                    "value": consignor_match.group(1).strip()
                })

            # Customer name
            customer_match = re.search(
                r"\b([A-Za-z0-9&.'-]+)\s+customer\b",
                question,
                re.IGNORECASE
            )

            # Support: customer shipments for Brandix
            if not customer_match:
                customer_match = re.search(
                    r"\bcustomer\s+(?:shipments?|consignments?)\s+"
                    r"(?:for|of)\s+([A-Za-z0-9&.'-]+)",
                    question,
                    re.IGNORECASE
                )

            if customer_match:
                filters.append({
                    "model": model_label,
                    "field": "co_customer__cu_name",
                    "lookup": "icontains",
                    "value": customer_match.group(1).strip()
                })
        # Location / City filter
        location_match = re.search(
            r"\b(?:filter by|from|to|in)\s+([A-Za-z]+)\b",
            question,
            re.IGNORECASE
        )
        if location_match:
            city_name = location_match.group(1).strip()

            filters.append({
                "model": model_label,
                "any_of": [
                    {
                        "field": "co_enquirynumber__en_fromlocaion__city__city_name",
                        "lookup": "icontains",
                        "value": city_name
                    },
                    {
                        "field": "co_enquirynumber__en_tolocation__city__city_name",
                        "lookup": "icontains",
                        "value": city_name
                    }
                ]
            })
        # Default sorting
        order_by = []

        # Latest trips = recently created trips
        if (
                model_label == "sms_app.TripdetailInfo"
                and any(term in question_lower for term in [
            "latest",
            "newest",
            "recent",
            "most recent",
            "recently created",
            "last"
        ])
        ):
            order_by = [
                {
                    "model": model_label,
                    "field": "tr_created_at",
                    "direction": "descending"
                }
            ]

        # Latest TMS enquiries = recently created enquiries
        elif (
                model_label == "sms_app.EnquirynoteInfo"
                and any(term in question_lower for term in [
            "latest",
            "newest",
            "recent",
            "most recent",
            "recently created",
            "last"
        ])
        ):
            order_by = [
                {
                    "model": model_label,
                    "field": "en_created_at",
                    "direction": "descending"
                }
            ]
        # Extract requested number of records
        result_limit = extract_requested_limit(question)

        query_plan = {
            "understood": True,
            "operation": "list",
            "models": [model_label],
            "fields": {
                model_label: safe_fields[:5]
            },
            "filters": filters,
            "filter_operator": filter_operator,
            "relationships": [],
            "group_by": [],
            "order_by": order_by,
            "limit": result_limit
        }

        return {
            "query_plan": query_plan,
            "relevant_models": relevant_models
        }

    return {
        "query_plan": None,
        "relevant_models": relevant_models,
        "error": "This question type is not supported yet."
    }