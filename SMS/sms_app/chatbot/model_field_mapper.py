from itertools import combinations
import re

from .model_discovery import get_model_schema
from .semantic_search import search_models
from .relationship_resolver import find_relationship_path


# Fields that should not be exposed by the chatbot
SENSITIVE_KEYWORDS = [
    "password", "token", "secret", "api_key", "access_key",
    "refresh", "otp", "aadhaar", "aadhar", "pan", "gstin",
    "uan", "esi", "passport", "bank", "ifsc", "salary",
    "contact", "email", "phone", "mobile"
]

STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were",
    "of", "to", "for", "in", "on", "and", "with",
    "show", "list", "get", "give", "me", "all",
    "how", "many", "what", "which", "currently"
}


def normalize_word(word):
    word = word.lower().strip()

    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"

    if len(word) > 4 and word.endswith("es"):
        return word[:-2]

    if len(word) > 3 and word.endswith("s"):
        return word[:-1]

    if len(word) > 5 and word.endswith("ed"):
        return word[:-2]

    return word


def extract_question_terms(question):

    words = re.findall(r"[a-zA-Z0-9_]+", question.lower())

    return {
        normalize_word(word)
        for word in words
        if word not in STOP_WORDS
    }


def is_sensitive_field(field_name):

    name = field_name.lower()

    return any(
        keyword in name
        for keyword in SENSITIVE_KEYWORDS
    )


def get_model_information(model_label):

    schema = get_model_schema()

    return schema.get(model_label)


def get_safe_fields(model_label):

    model_info = get_model_information(model_label)

    if not model_info:
        return []

    return [
        field["name"]
        for field in model_info["fields"]
        if not is_sensitive_field(field["name"])
    ]


def find_matching_fields(model_label, search_terms):

    model_info = get_model_information(model_label)

    if not model_info:
        return []

    matching_fields = []

    for field in model_info["fields"]:

        field_name = field["name"]

        if is_sensitive_field(field_name):
            continue

        field_words = {
            normalize_word(word)
            for word in field_name.replace("_", " ").split()
        }

        for term in search_terms:

            normalized_term = normalize_word(term)

            if normalized_term in field_words:

                matching_fields.append({
                    "field_name": field_name,
                    "field_type": field["type"],
                    "matched_term": term
                })

                break

    return matching_fields


def get_related_models(model_label):

    model_info = get_model_information(model_label)

    if not model_info:
        return []

    return [
        {
            "field": relation["field"],
            "related_model": relation["related_model"],
            "relation_type": relation["relation_type"]
        }
        for relation in model_info["relationships"]
    ]


def calculate_lexical_score(model_label, model_info, question_terms):

    model_words = {
        normalize_word(word)
        for word in model_info["model_name"].replace("_", " ").split()
    }

    field_words = set()

    for field in model_info["fields"]:

        field_words.update(
            normalize_word(word)
            for word in field["name"].replace("_", " ").split()
        )

    model_matches = question_terms.intersection(model_words)
    field_matches = question_terms.intersection(field_words)

    return (len(model_matches) * 3) + len(field_matches)


def select_relevant_models(question, search_results, max_models=6):

    schema = get_model_schema()

    question_terms = extract_question_terms(question)

    candidates = {}

    # Add semantic search candidates.
    for result in search_results:

        model_label = result["model_name"]

        model_info = schema.get(model_label)

        if not model_info:
            continue

        candidates[model_label] = {
            "model_name": model_label,
            "similarity": result["similarity"],
            "lexical_score": calculate_lexical_score(
                model_label,
                model_info,
                question_terms
            )
        }

    # Also consider models with direct lexical matches.
    for model_label, model_info in schema.items():

        lexical_score = calculate_lexical_score(
            model_label,
            model_info,
            question_terms
        )

        if lexical_score > 0 and model_label not in candidates:

            candidates[model_label] = {
                "model_name": model_label,
                "similarity": 0,
                "lexical_score": lexical_score
            }

    ranked_candidates = sorted(
        candidates.values(),
        key=lambda item: (
            item["lexical_score"],
            item["similarity"]
        ),
        reverse=True
    )

    selected = []

    for candidate in ranked_candidates[:max_models]:

        model_label = candidate["model_name"]

        selected.append({
            "model_name": model_label,
            "similarity": candidate["similarity"],
            "safe_fields": get_safe_fields(model_label),
            "relationships": get_related_models(model_label)
        })

    return selected


def expand_related_models(initial_models, max_depth=2):

    discovered = {
        item["model_name"]: item
        for item in initial_models
    }

    candidate_models = list(discovered.keys())

    # Add only intermediate models connecting selected candidates.
    for source_model, target_model in combinations(
        candidate_models, 2
    ):

        path = find_relationship_path(
            source_model,
            target_model,
            max_depth=max_depth
        )

        if not path:
            continue

        if len(path) > max_depth:
            continue

        for edge in path[:-1]:

            related_model = edge["to_model"]

            if related_model in discovered:
                continue

            model_info = get_model_information(related_model)

            if not model_info:
                continue

            discovered[related_model] = {
                "model_name": related_model,
                "similarity": 0,
                "safe_fields": get_safe_fields(related_model),
                "relationships": get_related_models(related_model)
            }

    return list(discovered.values())


def map_question_to_models(question, top_k=10):

    search_results = search_models(
        question,
        top_k=top_k
    )

    selected_models = select_relevant_models(
        question,
        search_results
    )

    return expand_related_models(
        selected_models,
        max_depth=2
    )