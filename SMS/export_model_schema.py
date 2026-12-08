from django.apps import apps

output = []

models = apps.get_app_config('sms_app').get_models()

for model in models:
    output.append(f"\nMODEL: {model.__name__}")
    output.append(f"TABLE: {model._meta.db_table}")
    output.append("FIELDS:")

    for field in model._meta.get_fields():
        field_name = getattr(field, 'name', 'Unknown')
        field_type = field.__class__.__name__

        if field.is_relation and field.related_model:
            related_model = field.related_model.__name__
            output.append(
                f"  - {field_name} | {field_type} | Related to: {related_model}"
            )
        else:
            output.append(f"  - {field_name} | {field_type}")

with open("model_schema.txt", "w", encoding="utf-8") as file:
    file.write("\n".join(output))

print("Model schema exported successfully!")