import re
import json
from datetime import datetime
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .query_understanding import understand_question
from .query_executor import execute_query_plan

# Supported model names and their keywords
CONTEXT_NAMES = {
    "sms_app.AssetInfo": "assets",
    "sms_app.Vendor_info": "vendors",
    "sms_app.Product_info": "products",
    "sms_app.CustomerInfo": "customers",
    "sms_app.User_extInfo": "employees",
    "sms_app.Branch": "branches",
    "sms_app.Department_info": "departments",
    "sms_app.SalesInfo": "sales",
    "sms_app.Warehouse_stock_info": "warehouse",
    "sms_app.Enquiry_Info": "enquiries",
    "sms_app.Assign_asset_info": "asset assignments",
    "sms_app.TripdetailInfo": "trips",
    "sms_app.VehiclemasterInfo": "vehicles",
    "sms_app.EnquirynoteInfo": "TMS enquiries",
    "sms_app.Vehicle_allotmentInfo": "vehicle allotments",
    "sms_app.Enquirynotevehicle": "enquiry vehicles",
    "sms_app.ConsignmentdetailInfo": "consignments",
}


MODEL_KEYWORDS = [
    "asset", "assets",
    "vendor", "vendors",
    "product", "products",
    "customer", "customers",
    "employee", "employees",
    "staff",
    "user", "users",
    "branch", "branches",
    "department", "departments",
    "sales",
    "warehouse",
    "enquiry", "enquiries",

    # TMS keywords
    "trip", "trips",
    "vehicle", "vehicles",
    "fleet",
    "allotment", "allotments",
    "transport",
    "driver",
    # Consignment keywords
    "consignment", "consignments",
    "consignor", "consignors",
    "shipment", "shipments",
]


def has_unassigned_filter(query_plan):
    """
    Check whether a previous query was about unassigned assets.
    """

    if not isinstance(query_plan, dict):
        return False

    filters = query_plan.get("filters", [])

    return any(
        item.get("model") == "sms_app.AssetInfo"
        and item.get("field") == "asset_assignedto"
        and item.get("lookup") == "isnull"
        and item.get("value") is True
        for item in filters
        if isinstance(item, dict)
    )


def resolve_followup_question(request, question):
    """
    Resolve simple follow-up questions using the previous
    model and query plan stored in the Django session.
    """

    last_model = request.session.get("chatbot_last_model")
    last_plan = request.session.get("chatbot_last_plan")

    question_lower = question.lower()

    has_reference = any(
        word in question_lower.split()
        for word in [
            "their", "them", "those", "these",
            "it", "its", "ones", "one", "there"
        ]
    )
    has_filter_reference = any(
        phrase in question_lower
        for phrase in [
            "filter by",
            "in ",
            "from ",
            "at "
        ]
    )

    has_model_keyword = any(
        keyword in question_lower
        for keyword in MODEL_KEYWORDS
    )

    # Case 1: Follow-up about previously unassigned assets.
    # Example: Show me their asset numbers.
    if (
        last_model == "sms_app.AssetInfo"
        and has_unassigned_filter(last_plan)
        and has_reference
    ):
        return "unassigned assets " + question

    # Case 3: Date-range follow-up for previous consignments.
    if (
            last_model == "sms_app.ConsignmentdetailInfo"
            and isinstance(last_plan, dict)
            and re.search(
        r"\b(?:period|between|from)\b",
        question_lower
    )
            and re.search(
        r"\b\d{1,2}(?:st|nd|rd|th)?\s+"
        r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)",
        question_lower
    )
    ):
        if last_plan.get("operation") == "count":
            return "how many consignments " + question

        elif last_plan.get("operation") == "list":
            return "show consignments " + question

    # Case 2: Follow-up referring to previous TMS enquiries.
    if (
        last_model == "sms_app.EnquirynoteInfo"
        and has_reference
    ):
        return "TMS enquiries " + question

    # Case 2: Follow-up does not mention the previous model.
    # Only resolve clear follow-up questions.
    followup_starters = [
        "how many",
        "show me",
        "show only",
        "list",
        "count",
        "filter by",
        "what about",
        "and ",
    ]

    is_followup_question = (
            any(question_lower.startswith(word) for word in followup_starters)
            or has_reference
    )

    if (
            last_model
            and is_followup_question
            and not has_model_keyword
    ):
        previous_subject = CONTEXT_NAMES.get(last_model)

        if previous_subject:
            return previous_subject + " " + question
    return question

def format_count_answer(model_name, count, question):
    question_lower = question.lower()

    if model_name == "AssetInfo":
        if "unassigned" in question_lower:
            return f"There are {count} unassigned assets."
        return f"There are {count} assets."

    readable_names = {
        "User_extInfo": "user profiles",
        "Vendor_info": "vendors",
        "Product_info": "products",
        "CustomerInfo": "customers",
        "Warehouse_stock_info": "warehouse stock records",
        "SalesInfo": "sales records",
        "Branch": "branches",
        "Department_info": "departments",
        "Enquiry_Info": "enquiries",
        "TransInvoiceInfo": "invoices",
    }

    name = readable_names.get(model_name, model_name)

    return f"There are {count} {name}."


def format_table_answer(results, friendly_labels=None):
    if not results:
        return "No matching records were found."

    friendly_labels = friendly_labels or {}

    fields = list(results[0].keys())

    headers = ["S.No."] + [
        format_field_label(field, friendly_labels)
        for field in fields
    ]

    table = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |"
    ]

    for index, record in enumerate(results, start=1):

        values = [str(index)]

        for field in fields:
            value = record.get(field)

            if value is None or str(value).strip() == "":
                value = "N/A"
            else:
                value = format_display_value(field, value)

            value = str(value).replace("|", "\\|").replace("\n", " ")

            values.append(value)

        table.append("| " + " | ".join(values) + " |")

    return "\n".join(table)

def format_consignor_name(name):
    if not name:
        return ""

    name = str(name).strip()

    # Shorten Brandix company names
    if "brandix" in name.lower():
        unit_match = re.search(
            r"\bUnit\s*[-–]?\s*([IVX]+|\d+)\b",
            name,
            re.IGNORECASE
        )

        if unit_match:
            unit = unit_match.group(1).upper()
            return f"Brandix (Unit-{unit})"

        return "Brandix"

    return name

def format_field_label(key, friendly_labels):
    """
    Convert database field names into clean, readable labels.
    """

    # Use predefined friendly labels whenever available.
    if key in friendly_labels:
        return friendly_labels[key]

    # Remove common database prefixes from individual field segments.
    prefixes = [
        "tr_", "vm_", "en_", "env_", "va_",
        "asset_", "vend_", "prod_", "cu_",
        "user_", "s_", "loc_", "co_", "cg_"
    ]

    parts = key.split("__")
    cleaned_parts = []

    for part in parts:
        for prefix in prefixes:
            if part.startswith(prefix):
                part = part[len(prefix):]
                break

        cleaned_parts.append(
            part.replace("_", " ").title()
        )

    return " ".join(cleaned_parts)

def format_display_value(key, value):

    date_fields = [
        # Trips
        "tr_departeddate",
        "tr_reporteddate",
        "tr_updated_at",
        "tr_created_at",
        "tr_loading_time",
        "tr_unloading_time",
        "tr_dock_in_time",
        "tr_dock_out_time",
        "tr_departeddate_pickup",
        "tr_departeddate_delivery",
        "tr_reporteddate_pickup",
        "tr_reporteddate_delivery",

        # Vendors
        "vend_start_date",
        "vend_expiry_date",
        "vend_created_at",
        "vend_updated_at",

        # TMS Enquiries
        "en_updatedon",
        "en_created_at",
        "en_pickupdatetime",

        # Enquiry Vehicles
        "env_created_at",
        "env_updated_at",

        # Sales
        "s_yesdate_business",
        "s_next_meet_schd_date",
        "s_created_at",
        "s_updated_at",

        # Customers
        "cu_created_at",
        "cu_updated_at",

        # Vehicles
        "vm_registrationdate",
        "vm_batterywarrantydate",
        "vm_fireextexpirydate",
        "vm_fakexpirydate",
        "vm_policyexpirydate",
        "vm_fcdate",
        "vm_fcexpirydate",
        "vm_roadtaxexpirydate",
        "vm_permitexpirydate",
        "vm_roadtaxreceiptdate",
        "vm_permitdate",
        "vm_pollutioncertificatedate",

        # Vehicle Allotments
        "va_updated_at",
        "va_created_at",
        "va_replacement_date",

        # Assets
        "asset_purchase_date",
        "asset_created_at",
        "asset_updated_at",
        "asset_audit_date",
    ]

    if key in date_fields and isinstance(value, str):
        try:
            date_value = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

            if key.endswith("_at") or "time" in key.lower() or key in [
                "en_pickupdatetime",
                "tr_departeddate",
                "tr_reporteddate",
            ]:
                return date_value.strftime("%d %b %Y, %I:%M %p")

            return date_value.strftime("%d %b %Y")

        except ValueError:
            return value

    return value

@require_POST
def chatbot_response(request):

    # -------------------------------------------------
    # 1. Check authentication
    # -------------------------------------------------

    user_id = request.session.get("ses_userID")

    if not user_id and not request.user.is_authenticated:
        return JsonResponse({
            "answer": "Please log in to use the chatbot."
        }, status=401)

    # -------------------------------------------------
    # 2. Read user question
    # -------------------------------------------------

    try:
        data = json.loads(request.body)

        question = data.get("message", "").strip()

    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return JsonResponse({
            "answer": "Invalid request."
        }, status=400)

    if not question:
        return JsonResponse({
            "answer": "Please enter a question."
        }, status=400)

    try:

        # -------------------------------------------------
        # 3. Resolve conversation context
        # -------------------------------------------------

        original_question = question

        question = resolve_followup_question(
            request,
            question
        )

        print("BVM CHATBOT VIEW CALLED")
        print("ORIGINAL QUESTION:", original_question)
        print("PROCESSED QUESTION:", question)

        print(
            "PREVIOUS MODEL:",
            request.session.get("chatbot_last_model")
        )

        print(
            "PREVIOUS PLAN:",
            request.session.get("chatbot_last_plan")
        )

        # -------------------------------------------------
        # 4. Understand the question
        # -------------------------------------------------

        understanding = understand_question(question)
        print("UNDERSTANDING RESULT:", understanding)

        query_plan = understanding.get("query_plan")

        if not query_plan or not query_plan.get("understood", False):
            return JsonResponse({
                "answer": (
                    "I'm sorry, I couldn't understand your question. "
                    "Please try asking about assets, vendors, products, "
                    "customers, employees, locations, warehouse records, "
                    "trips or enquiries."
                )
            })

        # -------------------------------------------------
        # Preserve previous query context for follow-ups
        # -------------------------------------------------
        previous_plan = request.session.get("chatbot_last_plan")
        # Preserve previous consignment filters for date-range follow-ups.
        is_consignment_date_followup = (
                request.session.get("chatbot_last_model")
                == "sms_app.ConsignmentdetailInfo"
                and isinstance(previous_plan, dict)
                and re.search(
            r"\b(?:period|between|from)\b",
            original_question.lower()
        )
                and re.search(
            r"\b\d{1,2}(?:st|nd|rd|th)?\s+"
            r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)",
            original_question.lower()
        )
        )

        if (
                is_consignment_date_followup
                and previous_plan.get("models") == query_plan.get("models")
        ):
            previous_filters = previous_plan.get("filters", [])
            current_filters = query_plan.get("filters", [])

            date_filters = [
                condition for condition in current_filters
                if condition.get("field") in [
                    "co_consignmentdate",
                    "co_created_at"
                ]
            ]

            non_date_filters = [
                condition for condition in previous_filters
                if condition.get("field") not in [
                    "co_consignmentdate",
                    "co_created_at"
                ]
            ]

            query_plan["filters"] = non_date_filters + date_filters

            # Preserve the original query operation and settings.
            query_plan["operation"] = previous_plan.get(
                "operation",
                query_plan.get("operation")
            )

            query_plan["filter_operator"] = previous_plan.get(
                "filter_operator", "AND"
            )

            query_plan["fields"] = previous_plan.get(
                "fields", query_plan.get("fields", {})
            )

            query_plan["order_by"] = previous_plan.get(
                "order_by", []
            )

            query_plan["limit"] = previous_plan.get(
                "limit", query_plan.get("limit", 20)
            )

            query_plan["relationships"] = previous_plan.get(
                "relationships", []
            )

            query_plan["group_by"] = previous_plan.get(
                "group_by", []
            )

            print("DATE FOLLOW-UP CONTEXT APPLIED:", query_plan)

        question_lower = original_question.lower()

        has_reference = any(
            word in question_lower.split()
            for word in [
                "their", "them", "those", "these",
                "it", "its", "ones", "one", "there"
            ]
        ) or any(
            phrase in question_lower
            for phrase in [
                "filter by",
                "how many of those",
                "how many of them",
                "count them",
                "count those",
                "among those",
                "how many are there",
            ]
        )
        print("HAS REFERENCE:", has_reference)
        print("PREVIOUS OPERATION:", previous_plan.get("operation") if previous_plan else None)
        print("CURRENT OPERATION:", query_plan.get("operation"))
        print("PREVIOUS MODELS:", previous_plan.get("models") if previous_plan else None)
        print("CURRENT MODELS:", query_plan.get("models"))
        if (
                has_reference
                and isinstance(previous_plan, dict)
                and previous_plan.get("operation") == "list"
                and query_plan.get("operation") == "list"
                and previous_plan.get("models") == query_plan.get("models")
        ):

            # Preserve the previous query conditions.
            # Preserve previous filters and append new follow-up filters.
            query_plan["filters"] = (
                    list(previous_plan.get("filters", []))
                    + list(query_plan.get("filters", []))
            )

            query_plan["filter_operator"] = "AND"

            query_plan["relationships"] = previous_plan.get(
                "relationships", []
            )

            query_plan["group_by"] = previous_plan.get(
                "group_by", []
            )

            # Preserve sorting and result limit.
            query_plan["order_by"] = previous_plan.get(
                "order_by", []
            )

            query_plan["limit"] = previous_plan.get(
                "limit", query_plan.get("limit", 20)
            )

            print("FOLLOW-UP CONTEXT APPLIED:", query_plan)

        # Handle count follow-ups on the previously displayed list.
        if (
                has_reference
                and isinstance(previous_plan, dict)
                and previous_plan.get("operation") == "list"
                and query_plan.get("operation") == "count"
                and previous_plan.get("models") == query_plan.get("models")
        ):
            # Preserve the previous query filters
            query_plan["filters"] = list(
                previous_plan.get("filters", [])
            )
            # Add previous list filters to the count query
            followup_filters = list(query_plan.get("filters", []))

            if has_reference and isinstance(previous_plan, dict):
                previous_filters = previous_plan.get("filters", [])

                query_plan["filters"] = list(followup_filters)

                for previous_filter in previous_filters:
                    if previous_filter not in query_plan["filters"]:
                        query_plan["filters"].append(previous_filter)
            # Exclude Completed shipments
            if (
                    query_plan["models"][0] == "sms_app.ConsignmentdetailInfo"
                    and "pending" in original_question.lower()
            ):
                query_plan["filters"].append({
                    "model": "sms_app.ConsignmentdetailInfo",
                    "field": "co_status__status_title",
                    "lookup": "exact",
                    "value": "Work In Progress"
                })
            query_plan["filter_operator"] = "AND"

            print("COMBINED COUNT PLAN:", query_plan)
            print("PREVIOUS LIST PLAN:", previous_plan)
            print("FOLLOW-UP QUESTION:", original_question)
            print("HAS REFERENCE:", has_reference)
            print("FINAL COUNT PLAN:", query_plan)
        # -------------------------------------------------
        # 5. Execute database query
        # -------------------------------------------------

        if "_followup_count" in query_plan:
            database_result = {
                "success": True,
                "operation": "count",
                "model": query_plan["models"][0],
                "result": query_plan["_followup_count"]
            }

            query_plan.pop("_followup_count", None)

        else:
            database_result = execute_query_plan(
                query_plan,
                user=request.user
            )

        print("DATABASE RESULT:", database_result)

        if not database_result.get("success"):

            return JsonResponse({
                "answer": (
                    "I couldn't retrieve that information. "
                    "Please try asking in a different way."
                )
            })
        # -------------------------------------------------
        # 6. Save conversation context
        # -------------------------------------------------

        # Preserve and update previous list context after a count follow-up.
        if (
                has_reference
                and isinstance(previous_plan, dict)
                and previous_plan.get("operation") == "list"
                and query_plan.get("operation") == "count"
                and previous_plan.get("models") == query_plan.get("models")
                and database_result.get("success")
        ):
            updated_plan = previous_plan.copy()

            updated_plan["filters"] = list(
                query_plan.get("filters", [])
            )

            updated_plan["filter_operator"] = query_plan.get(
                "filter_operator", "AND"
            )

            request.session["chatbot_last_model"] = (
                database_result.get("model")
            )

            request.session["chatbot_last_plan"] = updated_plan

        else:
            request.session["chatbot_last_model"] = (
                database_result.get("model")
            )

            request.session["chatbot_last_plan"] = query_plan

        request.session.modified = True

        print(
            "SAVED MODEL:",
            request.session.get("chatbot_last_model")
        )

        print(
            "SAVED PLAN:",
            request.session.get("chatbot_last_plan")
        )
        # -------------------------------------------------
        # 7. Prepare response
        # -------------------------------------------------

        operation = database_result.get("operation")

        model_name = database_result.get(
            "model", ""
        ).split(".")[-1]

        if operation == "list":
            result = database_result.get("results", [])
        else:
            result = database_result.get("result")

        # -------------------------------------------------
        # POD pending response
        # -------------------------------------------------

        if operation == "pod_pending":

            total_count = database_result.get("count", 0)
            pod_results = database_result.get("results", [])

            if any(term in question.lower() for term in [
                "how many", "count", "number of", "total number"
            ]):

                answer = (
                    f"There are {total_count:,} trips "
                    "without a POD file recorded."
                )

            elif not pod_results:

                answer = "No trips without recorded POD files were found."


            else:

                answer = (

                    f"Found {total_count:,} trips without recorded POD files.\n\n"

                    "Here are the matching trips:\n\n"

                )

                # Create Markdown table

                answer += (

                    "| S.No. | Trip Number | Driver | Financial Status |\n"

                    "| --- | --- | --- | --- |\n"

                )

                for index, trip in enumerate(pod_results, start=1):
                    trip_number = (

                            trip.get("tr_tripnumber") or "N/A"

                    )

                    driver = (

                            trip.get("tr_drivername") or "N/A"

                    )

                    financial_status = (

                            trip.get("tc_financestatus__status") or "N/A"

                    )

                    # Escape pipe characters

                    trip_number = str(trip_number).replace("|", "\\|")

                    driver = str(driver).replace("|", "\\|")

                    financial_status = str(financial_status).replace("|", "\\|")

                    answer += (

                        f"| {index} | {trip_number} | "

                        f"{driver} | {financial_status} |\n"

                    )

                if total_count > len(pod_results):
                    answer += (

                        f"\nShowing {len(pod_results)} of "

                        f"{total_count:,} matching trips."

                    )
        # -------------------------------------------------
        # Invoice pending response
        # -------------------------------------------------

        elif operation == "invoice_pending":

            total_count = database_result.get("count", 0)
            invoice_results = database_result.get("results", [])

            if any(term in question.lower() for term in [
                "how many", "count", "number of", "total number"
            ]):

                answer = (
                    f"There are {total_count:,} trips with "
                    "Ready for Invoice status but no corresponding "
                    "invoice records."
                )

            elif not invoice_results:

                answer = (
                    "No trips awaiting potential invoice generation were found."
                )

            else:

                answer = (
                    f"Found {total_count:,} trips with Ready for Invoice "
                    "status but no corresponding invoice records.\n\n"
                    "Here are the matching trips:\n\n"
                )

                for index, trip in enumerate(invoice_results, start=1):
                    answer += (
                        f"{index}. Trip Number: "
                        f"{trip.get('tr_tripnumber', '')} | "
                        f"Driver: {trip.get('tr_drivername') or 'N/A'} | "
                        f"Financial Status: "
                        f"{trip.get('tc_financestatus__status') or 'N/A'}\n"
                    )

                if total_count > len(invoice_results):
                    answer += (
                        f"\nShowing {len(invoice_results)} of "
                        f"{total_count:,} matching trips."
                    )
        # -------------------------------------------------
        # 8. Format aggregate response
        # -------------------------------------------------

        if operation == "aggregate":

            if model_name == "TransInvoiceInfo":

                has_month_filter = any(
                    item.get("field") == "ti_inv_date"
                    for item in query_plan.get("filters", [])
                )

                if has_month_filter:
                    answer = (
                        f"Total invoiced this month: ₹{result:,.2f}."
                    )
                else:
                    answer = (
                        f"Total invoiced amount: ₹{result:,.2f}."
                    )

            else:
                answer = f"Aggregate result: {result}"
        # -------------------------------------------------
        # 9. Format count response
        # -------------------------------------------------

        elif operation == "count":
            count = result
            readable_names = {
                "AssetInfo": "assets",
                "Vendor_info": "vendors",
                "Product_info": "products",
                "CustomerInfo": "customers",
                "User_extInfo": "employees",
                "Branch": "branches",
                "Department_info": "departments",
                "SalesInfo": "sales records",
                "Warehouse_stock_info": "warehouse records",
                "Enquiry_Info": "enquiries",
                "Assign_asset_info": "asset assignments",
                "TripdetailInfo": "trips",
                "VehiclemasterInfo": "vehicles",
                "EnquirynoteInfo": "TMS enquiries",
                "Vehicle_allotmentInfo": "vehicle allotments",
                "Enquirynotevehicle": "enquiry vehicles",
                "Location_info": "locations",
                "ConsignmentdetailInfo": "consignment shipments",
                "TransInvoiceInfo": "invoices",
            }

            readable_name = readable_names.get(
                model_name,
                model_name.replace("_", " ").lower()
            )

            if (
                    model_name == "EnquirynoteInfo"
                    and has_reference
                    and previous_plan.get("operation") == "list"
            ):
                displayed_count = previous_plan.get("limit", 10)
                answer = (
                    f"Among the {displayed_count} displayed TMS enquiries, "
                    f"{count} are completed."
                )

            elif (
                    model_name == "ConsignmentdetailInfo"
                    and "consignor" in question.lower()
            ):
                answer = f"There are {count} matching consignor shipments."
            elif (
                    model_name == "ConsignmentdetailInfo"
                    and has_reference
                    and any(term in original_question.lower() for term in [
                "pending", "not completed"
            ])
            ):
                location_name = None

                for filter_item in query_plan.get("filters", []):
                    if filter_item.get("any_of"):
                        for location_filter in filter_item["any_of"]:
                            if "city__city_name" in location_filter.get("field", ""):
                                location_name = location_filter.get("value")
                                break

                    if location_name:
                        break

                if location_name:
                    answer = (
                        f"There are {count:,} pending shipments from {location_name}."
                    )
                else:
                    answer = (
                        f"There are {count:,} pending shipments matching your previous search."
                    )
            elif (
                    model_name == "AssetInfo"
                    and "unassigned" in question.lower()
            ):
                answer = f"There are {count} unassigned assets."

            elif (
                    model_name == "TripdetailInfo"
                    and "active" in question.lower()
            ):
                answer = f"There are {count} active trips."

            elif (
                    model_name == "VehiclemasterInfo"
                    and "active" in question.lower()
            ):
                answer = f"There are {count} active vehicles."
            elif (
                    model_name == "ConsignmentdetailInfo"
                    and has_reference
                    and previous_plan.get("operation") == "list"
            ):
                filters = previous_plan.get("filters", [])

                location_name = None
                is_pending = False

                for filter_item in filters:
                    if filter_item.get("any_of"):
                        for location_filter in filter_item["any_of"]:
                            if "city__city_name" in location_filter.get("field", ""):
                                location_name = location_filter.get("value")

                    if (
                            filter_item.get("field") == "co_status__status_title"
                            and filter_item.get("value") == "Work In Progress"
                    ):
                        is_pending = True

                if location_name and is_pending:
                    answer = f"There are {count:,} pending shipments from {location_name}."
                elif is_pending:
                    answer = f"There are {count:,} pending shipments matching your previous search."
                elif location_name:
                    answer = f"There are {count:,} shipments from {location_name}."
                else:
                    answer = f"There are {count:,} matching consignment shipments."

            elif (
                    model_name == "TransInvoiceInfo"
                    and "this month" in original_question.lower()
            ):
                answer = f"There are {count:,} invoices this month."

            else:
                answer = f"There are {count:,} {readable_name} in the database."
        # -------------------------------------------------
        # 10. Format list response
        # -------------------------------------------------

        elif operation == "list":

            if not result:

                answer = "No matching records were found."

            else:

                answer = "Here are the matching records:\n\n"

                # Friendly labels for database fields
                friendly_labels = {
                    # Trips
                    "tr_tripnumber": "Trip Number",
                    "tr_vehiclenumber": "Vehicle Number",
                    "tr_operational_status__status": "Operational Status",
                    "tr_created_at": "Created Date",

                    # Vehicles
                    "vm_registrationnumber": "Vehicle Registration Number",
                    "vm_status__active_inactive": "Vehicle Status",

                    # TMS Enquiries
                    "en_enquirynumber": "Enquiry Number",
                    "en_customername__cu_name": "Customer Name",
                    "en_status__status_title": "Enquiry Status",
                    "en_created_at": "Created Date",

                    # Assets
                    "asset_number": "Asset Number",
                    "asset_serial_num1": "Asset Serial Number",

                    # Vendors
                    "vend_name": "Vendor Name",

                    # Products
                    "prod_name": "Product Name",

                    # Customers
                    "cu_name": "Customer Name",

                    # Employees / Users
                    "user__first_name": "First Name",
                    "user__last_name": "Last Name",

                    # Vehicle Allotments
                    "va_status__replacement_status": "Allotment Status",

                    # Sales
                    "s_customer_new_name": "Customer Name",
                    "s_customer_type": "Customer Type",
                    "s_industry_type": "Industry Type",
                    "s_department": "Department",
                    "s_status": "Sales Status",
                    "s_sale_number": "Sales Number",

                    # Consignment Shipments
                    "co_consignmentnumber": "Consignment Number",
                    "co_consignmentdate": "Consignment Date",
                    "co_customer__cu_name": "Customer Name",
                    "cg_consignmentnumber__cg_consigner__consigner_name": "Consignor Name",
                    "co_vehicelnumber": "Vehicle Number",

                    # Locations
                    "loc_name": "Location Name",
                    "loc_city__city_name": "City",
                    "loc_state__state_name": "State",
                    "loc_country__country_name": "Country",
                    "loc_status__active_inactive": "Location Status",
                }

                # Display all consignment records; retain the 10-record
                # limit for all other chatbot modules.
                if model_name == "ConsignmentdetailInfo":
                    display_results = result
                else:
                    display_results = result[:10]

                if model_name == "ConsignmentdetailInfo":

                    consignor_field = (
                        "cg_consignmentnumber__cg_consigner__consigner_name"
                    )

                    table_results = []

                    for record in display_results:
                        formatted_record = record.copy()

                        formatted_record[consignor_field] = format_consignor_name(
                            formatted_record.get(consignor_field)
                        )

                        table_results.append(formatted_record)

                    answer += format_table_answer(
                        table_results,
                        friendly_labels
                    )

                    answer += "\n"

                else:

                    answer += format_table_answer(
                        display_results,
                        friendly_labels
                    )

                    answer += "\n"

                total_count = database_result.get("count", len(result))
                returned_count = len(display_results)

                if total_count > returned_count:
                    answer += (
                        f"\nFound {total_count} matching records. "
                        f"Showing the first {returned_count} records."
                    )
                else:
                    answer += f"\nTotal records found: {total_count}."

        export_data = None

        if operation == "list" and result:
            export_fields = list(result[0].keys())

            export_headers = ["S.No."] + [
                format_field_label(field, friendly_labels)
                for field in export_fields
            ]

            export_rows = []

            for index, record in enumerate(display_results, start=1):

                row = [index]

                for field in export_fields:
                    value = record.get(field)

                    if value is None or str(value).strip() == "":
                        value = "N/A"
                    else:
                        value = format_display_value(field, value)

                    row.append(str(value))

                export_rows.append(row)

            export_data = {
                "headers": export_headers,
                "rows": export_rows
            }

        # -------------------------------------------------
        # 10. Return chatbot response
        # -------------------------------------------------

        return JsonResponse({
            "answer": answer,
            "export_data": export_data
        })

    except Exception as error:

        print("CHATBOT ERROR:", str(error))

        return JsonResponse({
            "answer": "Something went wrong. Please try again."
        }, status=500)
