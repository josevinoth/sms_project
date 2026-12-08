from collections import deque
from django.apps import apps


def get_relation_type(field):
    """Identify the type of Django relationship."""

    if field.many_to_many:
        return "ManyToMany"

    if field.one_to_one:
        return "OneToOne"

    if field.one_to_many:
        return "ReverseForeignKey"

    if field.many_to_one:
        return "ForeignKey"

    return "Unknown"


def build_relationship_graph(app_label="sms_app"):
    """
    Build a graph of all model relationships dynamically.
    Includes forward and reverse relationships.
    """

    graph = {}

    for model in apps.get_models():

        if model._meta.app_label != app_label:
            continue


        model_label = model._meta.label

        graph.setdefault(model_label, [])

        for field in model._meta.get_fields():

            if not field.is_relation:
                continue

            related_model = getattr(
                field,
                "related_model",
                None
            )

            if related_model is None:
                continue

            related_label = related_model._meta.label

            # Ignore relationships outside the application
            if related_model._meta.app_label != app_label:
                continue

            # Forward relationship
            if not field.auto_created:

                relation_field = field.name

                relation_type = get_relation_type(field)

                graph[model_label].append({
                    "from_model": model_label,
                    "to_model": related_label,
                    "field": relation_field,
                    "relation_type": relation_type,
                    "direction": "forward"
                })

            # Reverse relationship
            # Reverse relationship
            else:

                accessor = field.get_accessor_name()

                if not accessor or accessor.endswith("+"):
                    continue

                relation_type = get_relation_type(field)

                graph.setdefault(model_label, []).append({
                    "from_model": model_label,
                    "to_model": related_label,
                    "field": accessor,
                    "relation_type": relation_type,
                    "direction": "reverse"
                })

    return graph


def find_relationship_path(
    source_model,
    target_model,
    graph=None,
    max_depth=5
):
    """
    Find the shortest relationship path between two models.
    """

    if graph is None:
        graph = build_relationship_graph()

    if source_model not in graph:
        return None

    if target_model not in graph:
        return None

    if source_model == target_model:
        return []

    queue = deque([
        (source_model, [])
    ])

    visited = {source_model}

    while queue:

        current_model, path = queue.popleft()

        if len(path) >= max_depth:
            continue

        for relation in graph.get(current_model, []):

            next_model = relation["to_model"]

            if next_model in visited:
                continue

            new_path = path + [relation]

            if next_model == target_model:
                return new_path

            visited.add(next_model)

            queue.append((
                next_model,
                new_path
            ))

    return None


def get_model_relationships(model_label):
    """
    Return all direct relationships of a model.
    """

    graph = build_relationship_graph()

    return graph.get(model_label, [])


def get_all_relationships():
    """
    Return the complete relationship graph.
    """

    return build_relationship_graph()