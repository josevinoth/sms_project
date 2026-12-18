import json
from pathlib import Path

from django.apps import apps


# Fields that should not be exposed to the chatbot
SENSITIVE_KEYWORDS = [
    "password",
    "token",
    "secret",
    "api_key",
    "access_key",
    "refresh",
    "otp",
    "aadhaar",
    "pan_number",
    "passport",
    "bank_account",
    "account_number",
    "ifsc",
    "salary",
]


def is_sensitive_field(field_name):
    """
    Check whether a field contains sensitive information.
    """
    field_name = field_name.lower()

    return any(
        keyword in field_name
        for keyword in SENSITIVE_KEYWORDS
    )


def get_field_type(field):
    """
    Return a readable Django field type.
    """
    return field.get_internal_type()


def get_relation_info(field):
    """
    Extract information about a model relationship.
    """
    if not field.is_relation:
        return None

    related_model = getattr(field, "related_model", None)

    if related_model is None:
        return None

    return {
        "related_model": related_model._meta.label,
        "relation_type": (
            "ManyToMany"
            if field.many_to_many
            else "OneToOne"
            if field.one_to_one
            else "ForeignKey"
            if field.many_to_one
            else "ReverseRelation"
        )
    }


def discover_model(model):
    """
    Discover fields and relationships of one Django model.
    """

    model_info = {
        "model_name": model.__name__,
        "app_label": model._meta.app_label,
        "label": model._meta.label,
        "table_name": model._meta.db_table,
        "verbose_name": str(model._meta.verbose_name),
        "fields": [],
        "relationships": []
    }

    for field in model._meta.get_fields():

        # Skip hidden or automatically generated fields
        if field.auto_created and not field.concrete:
            continue

        field_name = getattr(field, "name", None)

        if not field_name:
            continue

        # Handle sensitive fields separately
        if is_sensitive_field(field_name):
            continue

        relation_info = get_relation_info(field)

        if relation_info:
            model_info["relationships"].append({
                "field": field_name,
                **relation_info
            })

        # Include only actual database fields
        if not field.concrete:
            continue

        field_info = {
            "name": field.name,
            "type": get_field_type(field),
            "nullable": field.null,
            "blank": field.blank,
            "primary_key": field.primary_key,
        }

        if relation_info:
            field_info["relation"] = relation_info

        model_info["fields"].append(field_info)

    return model_info


def build_model_schema(app_label="sms_app"):
    """
    Dynamically discover all models belonging to the application.
    """

    schema = {}

    for model in apps.get_models():

        if model._meta.app_label != app_label:
            continue

        # Skip proxy models
        if model._meta.proxy:
            continue

        model_info = discover_model(model)

        schema[model._meta.label] = model_info

    return schema


def save_model_schema(schema):
    """
    Save discovered model information as JSON.
    """

    output_file = Path(__file__).resolve().parent / "model_schema_cache.json"

    with open(output_file, "w", encoding="utf-8") as file:
        json.dump(
            schema,
            file,
            indent=4,
            ensure_ascii=False
        )

    return output_file


def get_model_schema(refresh=False):
    """
    Load cached schema or generate a new one.
    """

    cache_file = Path(__file__).resolve().parent / "model_schema_cache.json"

    if cache_file.exists() and not refresh:

        with open(cache_file, "r", encoding="utf-8") as file:
            return json.load(file)

    schema = build_model_schema()

    save_model_schema(schema)

    return schema