from django.apps import apps
from copy import deepcopy

from .relationship_resolver import build_relationship_graph


# Allowed database operations
ALLOWED_OPERATIONS = {
    "list",
    "count",
    "aggregate",
    "pod_pending",
    "invoice_pending"
}

# Allowed filter lookups
ALLOWED_LOOKUPS = {
    "exact",
    "icontains",
    "contains",
    "startswith",
    "istartswith",
    "endswith",
    "iendswith",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "isnull"
}

# Fields that must never be exposed
SENSITIVE_KEYWORDS = [
    "password",
    "password_conf",
    "token",
    "secret",
    "api_key",
    "access_key",
    "refresh",
    "otp",
    "aadhaar",
    "aadhar",
    "pan",
    "uan",
    "esi",
    "passport",
    "bank",
    "ifsc",
    "salary",
    "driver_lic",
    "license",
    "licence",

    # Personal contact information
    "phone",
    "mobile",
    "contactno",
    "contact_no",
    "email",
]

MAX_RESULT_LIMIT = 100

# Models reserved for staff-only access.
# Currently empty until specific restrictions are defined.
STAFF_ONLY_MODELS = set()
def is_staff_user(user):
    """
    Check whether the logged-in user has staff permissions.
    """
    return bool(
        user
        and user.is_authenticated
        and user.is_staff
    )

def is_sensitive_field(field_name):
    """
    Check whether a field contains sensitive information.
    """

    name = field_name.lower()

    return any(
        keyword in name
        for keyword in SENSITIVE_KEYWORDS
    )


def get_registered_model(model_label):
    """
    Retrieve a registered Django model using its exact label.
    """

    if not isinstance(model_label, str):
        return None

    for model in apps.get_models():

        if model._meta.label == model_label:
            return model

    return None


def validate_model(model_label):
    """
    Check whether a model exists and belongs to sms_app.
    """

    model = get_registered_model(model_label)

    if model is None:
        return False, None, f"Invalid model: {model_label}"

    if model._meta.app_label != "sms_app":
        return False, None, "Models outside sms_app are not allowed."

    return True, model, None


def validate_field(model, field_name):
    """
    Validate a normal field or an explicitly approved related field.
    """

    if not isinstance(field_name, str):
        return False, "Field name must be a string."

    if is_sensitive_field(field_name):
        return False, f"Sensitive field is not allowed: {field_name}"

    # Existing employee-name support
    if model._meta.label == "sms_app.User_extInfo":
        if field_name in ["user__first_name", "user__last_name"]:
            return True, None

    # Explicitly approved TMS related fields
    allowed_related_fields = {
        "sms_app.TripdetailInfo": [
            "tr_operational_status__status",
            "tc_financestatus__status",
        ],

        "sms_app.VehiclemasterInfo": [
            "vm_status__active_inactive",
        ],

        "sms_app.Vehicle_allotmentInfo": [
            "va_status__replacement_status",
        ],

        "sms_app.EnquirynoteInfo": [
            "en_status__status_title",
            "en_customername__cu_name",
        ],

        "sms_app.Warehouse_goods_info": [
            "wh_goods_status__status_title",
            "wh_check_in_out__check_in_out_name",
            "wh_branch__loc_name",
            "wh_customer_name__cu_name",
        ],
        "sms_app.Location_info": [
            "loc_city__city_name",
            "loc_state__state_name",
            "loc_country__country_name",
            "loc_status__active_inactive",
        ],
        "sms_app.ConsignmentdetailInfo": [
            "cg_consignmentnumber__cg_consigner__consigner_name",
            "co_customer__cu_name",
            "co_status__status_title",
            "co_enquirynumber__en_fromlocaion__city__city_name",
            "co_enquirynumber__en_tolocation__city__city_name",
        ],
    }

    model_label = model._meta.label

    if "__" in field_name:
        if field_name in allowed_related_fields.get(model_label, []):
            return True, None

        return False, f"Related field is not allowed: {field_name}"

    try:
        field = model._meta.get_field(field_name)

    except Exception:
        return False, (
            f"Field '{field_name}' does not exist "
            f"in model '{model_label}'."
        )

    if not field.concrete:
        return False, f"Non-concrete field is not allowed: {field_name}"

    return True, None

def validate_relationship(relationship, graph):
    """
    Verify that a relationship exists in the Django relationship graph.
    """

    if not isinstance(relationship, dict):
        return False, "Relationship must be a dictionary."

    from_model = relationship.get("from_model")
    to_model = relationship.get("to_model")
    field_name = relationship.get("field")

    if not all([from_model, to_model, field_name]):
        return False, "Relationship information is incomplete."

    if not get_registered_model(from_model):
        return False, f"Invalid relationship source: {from_model}"

    if not get_registered_model(to_model):
        return False, f"Invalid relationship target: {to_model}"

    edges = graph.get(from_model, [])

    for edge in edges:

        if (
            edge.get("to_model") == to_model
            and edge.get("field") == field_name
        ):
            return True, None

    return False, (
        f"Invalid relationship: "
        f"{from_model} -> {field_name} -> {to_model}"
    )


def validate_query_plan(query_plan, user=None):
    """
    Validate the complete query plan generated by the LLM.

    Returns:
    {
        "valid": True/False,
        "errors": [],
        "sanitized_plan": {}
    }
    """

    errors = []

    if not isinstance(query_plan, dict):
        return {
            "valid": False,
            "errors": ["Query plan must be a dictionary."],
            "sanitized_plan": None
        }

    plan = deepcopy(query_plan)

    # -------------------------------------------------
    # 1. Validate operation
    # -------------------------------------------------

    operation = plan.get("operation")

    if operation not in ALLOWED_OPERATIONS:
        errors.append(
            f"Invalid operation: {operation}"
        )

    # -------------------------------------------------
    # 2. Validate models
    # -------------------------------------------------

    models = plan.get("models")

    valid_models = {}

    if not isinstance(models, list) or not models:
        errors.append("At least one model must be provided.")

    else:
        for model_label in models:

            is_valid, model, error = validate_model(model_label)

            if not is_valid:
                errors.append(error)

            else:
                valid_models[model_label] = model
    # 2A. Validate staff permissions
    if not is_staff_user(user) and isinstance(models, list):
        for model_label in models:
            if model_label in STAFF_ONLY_MODELS:
                errors.append(
                    "You do not have permission to access this data. "
                    "Staff access is required."
                )
    # -------------------------------------------------
    # 3. Validate requested fields
    # -------------------------------------------------

    fields = plan.get("fields", {})

    if not isinstance(fields, dict):
        errors.append("Fields must be a dictionary.")

    else:
        for model_label, field_list in fields.items():

            if model_label not in valid_models:
                errors.append(
                    f"Fields refer to an unselected model: {model_label}"
                )
                continue

            if not isinstance(field_list, list):
                errors.append(
                    f"Fields for {model_label} must be a list."
                )
                continue

            model = valid_models[model_label]

            for field_name in field_list:

                is_valid, error = validate_field(
                    model,
                    field_name
                )

                if not is_valid:
                    errors.append(error)


    # -------------------------------------------------
    # 4. Validate filters
    # -------------------------------------------------

    filters = plan.get("filters", [])
    filter_operator = plan.get("filter_operator", "AND")

    if not isinstance(filter_operator, str):
        errors.append("Filter operator must be a string.")

    else:
        filter_operator = filter_operator.upper()

        if filter_operator not in ["AND", "OR"]:
            errors.append("Invalid filter operator.")
        else:
            plan["filter_operator"] = filter_operator

    if not isinstance(filters, list):
        errors.append("Filters must be a list.")

    else:
        for filter_item in filters:

            if not isinstance(filter_item, dict):
                errors.append("Each filter must be a dictionary.")
                continue

            model_label = filter_item.get("model")

            if model_label not in valid_models:
                errors.append(
                    f"Invalid filter model: {model_label}"
                )
                continue

            model = valid_models[model_label]

            # Validate nested OR conditions
            if "any_of" in filter_item:

                any_of = filter_item.get("any_of")

                if not isinstance(any_of, list) or not any_of:
                    errors.append(
                        "any_of must be a non-empty list."
                    )
                    continue

                for condition in any_of:

                    if not isinstance(condition, dict):
                        errors.append(
                            "Each any_of condition must be a dictionary."
                        )
                        continue

                    field_name = condition.get("field")
                    lookup = condition.get("lookup", "exact")

                    if lookup not in ALLOWED_LOOKUPS:
                        errors.append(
                            f"Invalid filter lookup: {lookup}"
                        )
                        continue

                    is_valid, error = validate_field(
                        model,
                        field_name
                    )

                    if not is_valid:
                        errors.append(error)

                continue

            # Validate normal filters
            field_name = filter_item.get("field")
            lookup = filter_item.get("lookup", "exact")

            if lookup not in ALLOWED_LOOKUPS:
                errors.append(
                    f"Invalid filter lookup: {lookup}"
                )
                continue

            is_valid, error = validate_field(
                model,
                field_name
            )

            if not is_valid:
                errors.append(error)

    # -------------------------------------------------
    # 5. Validate relationships
    # -------------------------------------------------

    relationships = plan.get("relationships", [])

    if not isinstance(relationships, list):
        errors.append("Relationships must be a list.")


    else:

        if relationships:

            graph = build_relationship_graph()

            for relationship in relationships:

                is_valid, error = validate_relationship(

                    relationship,

                    graph

                )

                if not is_valid:
                    errors.append(error)

    # -------------------------------------------------
    # 6. Validate group_by
    # -------------------------------------------------

    group_by = plan.get("group_by", [])

    if not isinstance(group_by, list):
        errors.append("group_by must be a list.")

    else:
        for item in group_by:

            if not isinstance(item, dict):
                errors.append(
                    "Each group_by item must contain model and field."
                )
                continue

            model_label = item.get("model")
            field_name = item.get("field")

            if model_label not in valid_models:
                errors.append(
                    f"Invalid group_by model: {model_label}"
                )
                continue

            is_valid, error = validate_field(
                valid_models[model_label],
                field_name
            )

            if not is_valid:
                errors.append(error)

    # -------------------------------------------------
    # 7. Validate order_by
    # -------------------------------------------------

    order_by = plan.get("order_by", [])

    if not isinstance(order_by, list):
        errors.append("order_by must be a list.")

    else:
        for item in order_by:

            if not isinstance(item, dict):
                errors.append(
                    "Each order_by item must contain model and field."
                )
                continue

            model_label = item.get("model")
            field_name = item.get("field")
            direction = item.get("direction", "ascending")

            if model_label not in valid_models:
                errors.append(
                    f"Invalid order_by model: {model_label}"
                )
                continue

            if direction not in ["ascending", "descending"]:
                errors.append(
                    f"Invalid sorting direction: {direction}"
                )
                continue

            is_valid, error = validate_field(
                valid_models[model_label],
                field_name
            )

            if not is_valid:
                errors.append(error)

    # -------------------------------------------------
    # 8. Validate result limit
    # -------------------------------------------------

    limit = plan.get("limit", 20)

    if not isinstance(limit, int) or isinstance(limit, bool):
        errors.append("Result limit must be an integer.")

    elif limit < 1:
        errors.append("Result limit must be at least 1.")

    else:
        plan["limit"] = min(limit, MAX_RESULT_LIMIT)

    # -------------------------------------------------
    # Final result
    # -------------------------------------------------

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "sanitized_plan": plan if not errors else None
    }

