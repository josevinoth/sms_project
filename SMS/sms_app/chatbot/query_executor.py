from django.contrib.auth import get_user_model
from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
import json

from .query_validator import (
    validate_query_plan,
    is_sensitive_field
)


# Models allowed for chatbot queries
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

    # TMS models
    "sms_app.TripdetailInfo",
    "sms_app.VehiclemasterInfo",
    "sms_app.EnquirynoteInfo",
    "sms_app.Vehicle_allotmentInfo",
    "sms_app.Enquirynotevehicle",
"sms_app.Warehouse_goods_info",
"sms_app.Location_info",
"sms_app.ConsignmentdetailInfo",
}

MAX_RESULTS = 100


def execute_query_plan(query_plan, user=None):

    # Step 1: Validate query plan
    validation = validate_query_plan(query_plan, user=user)

    if not validation["valid"]:
        return {
            "success": False,
            "error": validation["errors"]
        }

    plan = validation["sanitized_plan"]

    # Step 2: Get operation
    operation = plan["operation"]

    # Step 3: Get models
    models = plan["models"]

    # Only one model at a time
    if len(models) != 1:
        return {
            "success": False,
            "error": "Only one model can be queried at a time."
        }

    model_label = models[0]

    # Step 4: Check allowed model
    if model_label not in ALLOWED_MODELS:
        return {
            "success": False,
            "error": "This model is not enabled for chatbot queries."
        }

    # Step 5: Retrieve Django model
    model = apps.get_model(model_label)

    queryset = model.objects.all()

    # Step 6: Apply filters
    filters = plan.get("filters", [])

    filter_operator = plan.get(
        "filter_operator", "AND"
    ).upper()

    if filter_operator == "OR":

        query_conditions = Q()

        for filter_item in filters:

            if filter_item["model"] != model_label:
                continue

            field = filter_item["field"]
            lookup = filter_item.get("lookup", "exact")
            value = filter_item.get("value")

            if is_sensitive_field(field):
                return {
                    "success": False,
                    "error": "Sensitive fields cannot be queried."
                }

            if lookup == "isnull":
                value = bool(value)

            filter_expression = (
                field if lookup == "exact"
                else f"{field}__{lookup}"
            )

            query_conditions |= Q(
                **{filter_expression: value}
            )

        if filters:
            queryset = queryset.filter(query_conditions)

    else:

        for filter_item in filters:

            if filter_item["model"] != model_label:
                continue

            field = filter_item["field"]
            lookup = filter_item.get("lookup", "exact")
            value = filter_item.get("value")

            if is_sensitive_field(field):
                return {
                    "success": False,
                    "error": "Sensitive fields cannot be queried."
                }

            if lookup == "isnull":
                value = bool(value)

            filter_expression = (
                field if lookup == "exact"
                else f"{field}__{lookup}"
            )

            queryset = queryset.filter(
                **{filter_expression: value}
            )

    # Remove duplicate consignment records caused by related-field joins
    if model_label == "sms_app.ConsignmentdetailInfo":
        queryset = queryset.distinct()

    # Step 7: Execute COUNT
    if operation == "count":

        # Match the dashboard's employee-counting logic
        if model_label == "sms_app.User_extInfo" and not filters:
            User = get_user_model()
            result = User.objects.all().count()
        elif model_label == "sms_app.ConsignmentdetailInfo":
            result = queryset.values("co_consignmentnumber").distinct().count()
        else:
            result = queryset.count()

        return {
            "success": True,
            "operation": "count",
            "model": model_label,
            "result": result
        }

    # Step 8: Execute LIST
    if operation == "list":

        requested_fields = plan.get(
            "fields", {}
        ).get(model_label, [])

        if not requested_fields:
            return {
                "success": False,
                "error": "No fields were selected."
            }

        # Final sensitive-field check
        for field in requested_fields:

            if is_sensitive_field(field):
                return {
                    "success": False,
                    "error": "Sensitive fields cannot be retrieved."
                }

        # Apply sorting if specified in the query plan
        order_by = plan.get("order_by", [])

        order_fields = []

        for order_item in order_by:

            if order_item["model"] != model_label:
                continue

            field = order_item["field"]

            if is_sensitive_field(field):
                return {
                    "success": False,
                    "error": "Sensitive fields cannot be used for sorting."
                }

            direction = order_item.get(
                "direction", "ascending"
            ).lower()

            if direction == "descending":
                field = f"-{field}"

            order_fields.append(field)

        if order_fields:
            queryset = queryset.order_by(*order_fields)

        # Get total matching records before applying the limit
        total_count = queryset.count()

        # Consignment shipments: display all matching records
        if model_label == "sms_app.ConsignmentdetailInfo":
            records = list(
                queryset.values(*requested_fields)
            )

        else:
            # Other models retain their existing display limit
            limit = min(
                plan.get("limit", 20),
                MAX_RESULTS
            )

            records = list(
                queryset.values(*requested_fields)[:limit]
            )

        # Convert dates and special values to JSON-safe values
        records = json.loads(
            json.dumps(
                records,
                cls=DjangoJSONEncoder
            )
        )

        return {
            "success": True,
            "operation": "list",
            "model": model_label,
            "count": total_count,
            "returned_count": len(records),
            "results": records
        }

    return {
        "success": False,
        "error": "Unsupported operation."
    }