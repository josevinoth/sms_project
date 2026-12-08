import json
import math
from pathlib import Path

import ollama

from .model_discovery import get_model_schema


# Ollama embedding model
EMBEDDING_MODEL = "nomic-embed-text"

# Location of the semantic index
INDEX_FILE = Path(__file__).resolve().parent / "semantic_index.json"


def generate_embedding(text, is_query=False):
    """
    Generate embeddings using nomic-embed-text.

    Nomic uses different prefixes for documents and queries.
    """

    if is_query:
        text = "search_query: " + text
    else:
        text = "search_document: " + text

    try:
        response = ollama.embed(
            model=EMBEDDING_MODEL,
            input=text
        )

        return response["embeddings"][0]

    except AttributeError:
        # Compatibility with older Ollama Python packages
        response = ollama.embeddings(
            model=EMBEDDING_MODEL,
            prompt=text
        )

        return response["embedding"]


def describe_model(model):
    """
    Convert Django model metadata into searchable text.
    """

    fields = []

    for field in model["fields"]:
        field_description = (
            f"{field['name']} "
            f"type {field['type']}"
        )

        if "relation" in field:
            field_description += (
                f" related to "
                f"{field['relation']['related_model']}"
            )

        fields.append(field_description)

    relationships = []

    for relation in model["relationships"]:
        relationships.append(
            f"{relation['field']} connects to "
            f"{relation['related_model']} "
            f"through {relation['relation_type']}"
        )

    description = f"""
    Model: {model['model_name']}

    Application: {model['app_label']}

    Model label: {model['label']}

    Table: {model['table_name']}

    Description: {model['verbose_name']}

    Fields: {', '.join(fields)}

    Relationships: {', '.join(relationships)}
    """

    return " ".join(description.split())


def build_semantic_index(force_refresh=False):
    """
    Generate and save embeddings for all discovered models.
    """

    if INDEX_FILE.exists() and not force_refresh:

        with open(INDEX_FILE, "r", encoding="utf-8") as file:
            return json.load(file)

    schema = get_model_schema()

    index = []

    print("Building semantic index...")

    for count, (model_name, model_info) in enumerate(
        schema.items(), start=1
    ):

        description = describe_model(model_info)

        embedding = generate_embedding(description)

        index.append({
            "model_name": model_name,
            "description": description,
            "embedding": embedding
        })

        print(
            f"Processed {count}/{len(schema)}: {model_name}"
        )

    with open(INDEX_FILE, "w", encoding="utf-8") as file:
        json.dump(index, file)

    print("Semantic index created successfully.")

    return index


def cosine_similarity(vector_a, vector_b):
    """
    Calculate cosine similarity between two embeddings.
    """

    dot_product = sum(
        a * b for a, b in zip(vector_a, vector_b)
    )

    magnitude_a = math.sqrt(sum(a * a for a in vector_a))
    magnitude_b = math.sqrt(sum(b * b for b in vector_b))

    if magnitude_a == 0 or magnitude_b == 0:
        return 0

    return dot_product / (magnitude_a * magnitude_b)


def search_models(question, top_k=8):
    """
    Find the most relevant Django models for a question.
    """

    index = build_semantic_index()

    query_embedding = generate_embedding(
        question,
        is_query=True
    )

    results = []

    for item in index:

        similarity = cosine_similarity(
            query_embedding,
            item["embedding"]
        )

        results.append({
            "model_name": item["model_name"],
            "similarity": round(similarity, 4),
            "description": item["description"]
        })

    results.sort(
        key=lambda item: item["similarity"],
        reverse=True
    )

    return results[:top_k]