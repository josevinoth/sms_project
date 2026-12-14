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
    "driver"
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
        for word in ["their", "them", "those", "these", "it", "its"]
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

    # Case 2: Follow-up does not mention the previous model.
    # Example: How many are unassigned?
    if last_model and not has_model_keyword:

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
    }

    name = readable_names.get(model_name, model_name)

    return f"There are {count} {name}."


def format_list_answer(results):
    if not results:
        return "No matching records were found."

    lines = []

    for index, record in enumerate(results, start=1):
        values = [
            str(value)
            for value in record.values()
            if value is not None and str(value).strip()
        ]

        if values:
            lines.append(f"{index}. " + " | ".join(values))

    return "\n".join(lines)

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

        has_reference = any(
            word in original_question.lower().split()
            for word in ["their", "them", "those", "these", "it", "its"]
        )

        if (
                has_reference
                and isinstance(previous_plan, dict)
                and previous_plan.get("operation") == "list"
                and query_plan.get("operation") == "list"
                and previous_plan.get("models") == query_plan.get("models")
        ):
            # Preserve the previous query conditions.
            query_plan["filters"] = previous_plan.get("filters", [])

            query_plan["filter_operator"] = previous_plan.get(
                "filter_operator", "AND"
            )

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

        print("GENERATED QUERY PLAN:", query_plan)

        # -------------------------------------------------
        # 5. Execute database query
        # -------------------------------------------------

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

        # Save only after successful database execution.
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
        # 8. Format count response
        # -------------------------------------------------

        if operation == "count":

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
            }

            readable_name = readable_names.get(
                model_name,
                model_name.replace("_", " ").lower()
            )

            # Special wording for different query types
            if (
                    model_name == "ConsignmentdetailInfo"
                    and "consignor" in question.lower()
            ):
                answer = f"There are {count} matching consignor shipments."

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

            else:
                answer = f"There are {count} {readable_name} in the database."

        # -------------------------------------------------
        # 9. Format list response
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

                for index, record in enumerate(display_results, start=1):
                    details = ", ".join(
                        f"{friendly_labels.get(key, key.replace('__', ' ').replace('_', ' ').title())}: {format_display_value(key, value)}"
                        for key, value in record.items()
                        if value is not None
                    )

                    answer += f"• {details}\n"

                total_count = database_result.get("count", len(result))
                returned_count = len(display_results)

                if total_count > returned_count:
                    answer += (
                        f"\n\nFound {total_count} matching records. "
                        f"Showing the first {returned_count} records."
                    )
                else:
                    answer += f"\n\nTotal records found: {total_count}."
        # -------------------------------------------------
        # 10. Return chatbot response
        # -------------------------------------------------

        return JsonResponse({
            "answer": answer
        })

    except Exception as error:

        print("CHATBOT ERROR:", str(error))

        return JsonResponse({
            "answer": "Something went wrong. Please try again."
        }, status=500)