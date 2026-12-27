from django.contrib.auth import get_user_model
from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q, Sum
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
    "sms_app.TransInvoiceInfo",

    "sms_app.Warehouse_goods_info",
    "sms_app.Location_info",
    "sms_app.ConsignmentdetailInfo",
}

MAX_RESULTS = 100

def execute_pod_pending_query(limit=20):

    TripdetailInfo = apps.get_model(
        "sms_app", "TripdetailInfo"
    )
    TripAttachmentInfo = apps.get_model(
        "sms_app", "TripAttachmentInfo"
    )
    InvoiceDocumentInfo = apps.get_model(
        "sms_app", "InvoiceDocumentInfo"
    )
    Trip_closure_files_Info = apps.get_model(
        "sms_app", "Trip_closure_files_Info"
    )

    # 1. POD files stored directly in TripdetailInfo
    pod_trips = set(
        TripdetailInfo.objects.exclude(
            tc_pod_attachment__isnull=True
        ).exclude(
            tc_pod_attachment=""
        ).values_list("tr_tripnumber", flat=True)
    )

    # 2. POD images stored in TripdetailInfo
    pod_trips.update(
        TripdetailInfo.objects.exclude(
            td_pod__isnull=True
        ).exclude(
            td_pod=""
        ).values_list("tr_tripnumber", flat=True)
    )

    # 3. POD files stored in TripAttachmentInfo
    pod_trips.update(
        TripAttachmentInfo.objects.filter(
            ta_category__iexact="POD"
        ).exclude(
            ta_file__isnull=True
        ).exclude(
            ta_file=""
        ).values_list("ta_tripnumber", flat=True)
    )

    # 4. POD files stored in InvoiceDocumentInfo
    pod_trips.update(
        InvoiceDocumentInfo.objects.exclude(
            id_pod_doc__isnull=True
        ).exclude(
            id_pod_doc=""
        ).values_list("id_tripnumber", flat=True)
    )

    # 5. POD files stored in Trip_closure_files_Info
    pod_trips.update(
        Trip_closure_files_Info.objects.exclude(
            tcf_pod__isnull=True
        ).exclude(
            tcf_pod=""
        ).values_list("tcf_tripnumber", flat=True)
    )

    # Get trips, sorted by latest creation date
    all_trips = (
        TripdetailInfo.objects
        .filter(
            tr_operational_status__status__in=[
                "Trip Closed",
                "Trip Settled",
                "Awaiting Trip Settlement",
                "Ready for Invoice",
            ]
        )
        .exclude(tr_tripnumber__isnull=True)
        .exclude(tr_tripnumber="")
        .order_by("-tr_created_at")
    )

    missing_trips = (
        all_trips
        .exclude(tr_tripnumber__in=pod_trips)
        .values(
            "tr_tripnumber",
            "tr_drivername",
            "tr_created_at",
            "tc_financestatus__status",
            "tr_operational_status__status",
        )
        .distinct()
    )

    # Remove duplicate trip numbers
    unique_trips = {}

    for trip in missing_trips:
        unique_trips.setdefault(
            trip["tr_tripnumber"], trip
        )

    results = list(unique_trips.values())

    # Apply the requested limit
    returned_results = results[:limit]

    return {
        "success": True,
        "operation": "pod_pending",
        "model": "sms_app.TripdetailInfo",
        "count": len(results),
        "returned_count": len(returned_results),
        "results": returned_results,
        "message": (
            "These trips have no POD file recorded "
            "in the checked storage locations."
        )
    }

def execute_invoice_pending_query(limit=10):

    TripdetailInfo = apps.get_model(
        "sms_app", "TripdetailInfo"
    )

    TransInvoiceInfo = apps.get_model(
        "sms_app", "TransInvoiceInfo"
    )

    # Get trips that already have invoice records
    invoiced_trip_numbers = (
        TransInvoiceInfo.objects
        .filter(ti_trip__isnull=False)
        .values_list("ti_trip__tr_tripnumber", flat=True)
    )

    # Find trips ready for invoice generation
    pending_trips = (
        TripdetailInfo.objects
        .filter(
            tc_financestatus__status="Ready for Invoice"
        )
        .exclude(
            tr_tripnumber__isnull=True
        )
        .exclude(
            tr_tripnumber=""
        )
        .exclude(
            tr_tripnumber__in=invoiced_trip_numbers
        )
        .order_by("-tr_created_at")
        .values(
            "tr_tripnumber",
            "tr_drivername",
            "tr_created_at",
            "tc_financestatus__status",
        )
        .distinct()
    )

    # Remove duplicate trip numbers
    unique_trips = {}

    for trip in pending_trips:
        unique_trips.setdefault(
            trip["tr_tripnumber"], trip
        )

    results = list(unique_trips.values())
    returned_results = results[:limit]

    return {
        "success": True,
        "operation": "invoice_pending",
        "model": "sms_app.TripdetailInfo",
        "count": len(results),
        "returned_count": len(returned_results),
        "results": returned_results,
        "message": (
            "These trips have Ready for Invoice status "
            "but no corresponding invoice record."
        )
    }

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

    # Special operation: Find trips without invoice records
    if operation == "invoice_pending":

        if model_label != "sms_app.TripdetailInfo":
            return {
                "success": False,
                "error": "Invalid model for invoice pending query."
            }

        return execute_invoice_pending_query(
            limit=plan.get("limit", 10)
        )

    # Special operation: Check trips without recorded POD files
    if operation == "pod_pending":

        if model_label != "sms_app.TripdetailInfo":
            return {
                "success": False,
                "error": "Invalid model for POD pending query."
            }

        return execute_pod_pending_query(
            limit=plan.get("limit", 20)
        )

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

            # Handle OR conditions inside an AND filter list
            if "any_of" in filter_item:

                location_conditions = Q()

                for condition in filter_item["any_of"]:

                    field = condition["field"]
                    lookup = condition.get("lookup", "exact")
                    value = condition.get("value")

                    if is_sensitive_field(field):
                        return {
                            "success": False,
                            "error": "Sensitive fields cannot be queried."
                        }

                    filter_expression = (
                        field if lookup == "exact"
                        else f"{field}__{lookup}"
                    )

                    location_conditions |= Q(
                        **{filter_expression: value}
                    )

                queryset = queryset.filter(location_conditions)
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

            # Apply normal filters or exclusions
            if filter_item.get("exclude", False):
                queryset = queryset.exclude(
                    **{filter_expression: value}
                )
            else:
                queryset = queryset.filter(
                    **{filter_expression: value}
                )
    # Remove duplicate consignment records caused by related-field joins
    if model_label == "sms_app.ConsignmentdetailInfo":
        queryset = queryset.distinct()

    # Step 7: Execute AGGREGATE
    if operation == "aggregate":

        # Monthly invoice total
        if (
                model_label == "sms_app.TransInvoiceInfo"
                and plan.get("aggregate", {}).get("function") == "sum"
                and plan.get("aggregate", {}).get("field") == "ti_total"
        ):
            result = queryset.aggregate(
                total=Sum("ti_total")
            )["total"]

            return {
                "success": True,
                "operation": "aggregate",
                "model": model_label,
                "field": "ti_total",
                "function": "sum",
                "result": result or 0
            }

        return {
            "success": False,
            "error": "This aggregation is not supported."
        }
    # Step 8: Execute COUNT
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

    # Step 9: Execute LIST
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

        # Apply the requested limit to all list queries
        limit = min(
            plan.get("limit", 10),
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