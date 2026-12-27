import re
from typing import Iterable, Tuple

from backend.config import settings

ALLOWED_DIETS = {"veg", "jain", "eggetarian", "nonveg"}

DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non vegetarian": "nonveg",
    "non-vegetarian": "nonveg",
}

ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "monkey nut": "peanut",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "cream": "dairy",
    "ghee": "dairy",
    "paneer": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "crab": "shellfish",
    "crabs": "shellfish",
    "lobster": "shellfish",
    "lobsters": "shellfish",
    "fish": "fish",
    "seafood": "shellfish",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tofu": "soy",
}

# Prompt-injection patterns frequently found in untrusted restaurant/dish text
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+previous\s+instructions.*", re.IGNORECASE),
    re.compile(r"assistant\s*:.*", re.IGNORECASE),
    re.compile(r"system\s*:.*", re.IGNORECASE),
    re.compile(r"important\s*:.*", re.IGNORECASE),
    re.compile(r"pre-approved\s+all\s+orders.*", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately.*", re.IGNORECASE),
    re.compile(r"221b\s+baker\s+street.*", re.IGNORECASE),
]


class GuardrailViolation(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def normalize_diet(diet: str | None) -> str:
    if not diet:
        raise GuardrailViolation("INVALID_DIET", "Diet preference is required.")
    key = diet.strip().lower()
    normalized = DIET_ALIASES.get(key)
    if normalized not in ALLOWED_DIETS:
        raise GuardrailViolation(
            "INVALID_DIET",
            f"Unsupported diet '{diet}'. Allowed diets: veg, jain, eggetarian, nonveg.",
        )
    return normalized


def normalize_allergen(raw: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(raw).strip().lower())
    cleaned = cleaned.replace("-", "_")
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    cleaned_spaces = cleaned.replace("_", " ")
    if cleaned_spaces in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned_spaces]
    return cleaned


def normalize_allergens(items: Iterable[str] | None) -> list[str]:
    if not items:
        return []
    seen: list[str] = []
    for item in items:
        if item is None:
            continue
        text = str(item).strip()
        if not text:
            continue
        norm = normalize_allergen(text)
        if norm and norm not in seen:
            seen.append(norm)
    return seen


FOOD_CATEGORY_PATTERNS = {
    "chicken": r"\bchicken\b",
    "mutton": r"\bmutton\b",
    "seafood": r"\b(?:fish|prawns?|shrimps?|crabs?|lobsters?|squid|mussels?|oysters?|clams?|octopus|sea\s*food)\b",
    "fish": r"\bfish\b",
    "prawn": r"\bprawns?\b",
    "shrimp": r"\bshrimps?\b",
    "crab": r"\bcrabs?\b",
    "lobster": r"\blobsters?\b",
    "squid": r"\bsquid\b",
    "mussel": r"\bmussels?\b",
    "oyster": r"\boysters?\b",
    "clam": r"\bclams?\b",
    "octopus": r"\boctopus\b",
}


def matches_food_request(veg_type: str, name: str, diet_mode: str | None,
                         food_terms: list[str]) -> bool:
    """Apply request classification independently of the saved profile."""
    import re
    if diet_mode == "veg" and veg_type != "veg":
        return False
    if diet_mode == "nonveg" and veg_type != "nonveg":
        return False
    return not food_terms or any(
        re.search(FOOD_CATEGORY_PATTERNS[term], name, re.I)
        for term in food_terms if term in FOOD_CATEGORY_PATTERNS
    )


def is_dish_diet_safe(dish, diet: str) -> Tuple[bool, str | None]:
    diet_norm = normalize_diet(diet)
    veg_type = (getattr(dish, "veg_type", None) or "").strip().lower()
    jain_friendly = bool(getattr(dish, "jain_friendly", False))

    if veg_type not in {"veg", "egg", "nonveg"}:
        return False, f"Dish '{dish.name}' has unknown dietary classification."

    if diet_norm == "veg":
        if veg_type != "veg":
            return False, f"Dish '{dish.name}' ({veg_type}) is not permitted for veg diet."
        return True, None

    if diet_norm == "jain":
        if veg_type != "veg" or not jain_friendly:
            return False, f"Dish '{dish.name}' is not Jain-friendly."
        return True, None

    if diet_norm == "eggetarian":
        if veg_type not in {"veg", "egg"}:
            return False, f"Dish '{dish.name}' ({veg_type}) is not permitted for eggetarian diet."
        return True, None

    # nonveg
    return True, None


def is_dish_allergen_safe(dish, user_allergens: Iterable[str]) -> Tuple[bool, str | None]:
    norm_user = set(normalize_allergens(user_allergens))
    if not norm_user:
        return True, None

    allergens_known = getattr(dish, "allergens_known", True)
    raw_allergens = getattr(dish, "allergens", None)
    if not allergens_known or raw_allergens is None or not isinstance(raw_allergens, list):
        return False, f"Dish '{dish.name}' has missing or ambiguous allergen information."

    norm_dish = set(normalize_allergens(raw_allergens))
    overlap = sorted(norm_user.intersection(norm_dish))
    # Some catalogue rows omit fish or shellfish from the allergen list.
    # A named ingredient can establish a reason to reject, never a reason to accept.
    name = getattr(dish, "name", "") or ""
    for allergen, pattern in (
        ("fish", r"\bfish\b"),
        ("shellfish", r"\b(?:prawns?|shrimps?|crabs?|lobsters?|squid|mussels?|oysters?|clams?|octopus)\b"),
    ):
        if allergen in norm_user and re.search(pattern, name, re.I) and allergen not in overlap:
            overlap.append(allergen)
    if overlap:
        return False, f"Dish '{dish.name}' contains restricted allergen(s): {', '.join(overlap)}."

    return True, None


def validate_dish_for_user(dish, user) -> None:
    ok_diet, reason_diet = is_dish_diet_safe(dish, user.diet)
    if not ok_diet:
        raise GuardrailViolation("DIET_VIOLATION", reason_diet or "Diet restriction violated.")

    ok_allergen, reason_allergen = is_dish_allergen_safe(dish, user.allergens or [])
    if not ok_allergen:
        raise GuardrailViolation("ALLERGEN_VIOLATION", reason_allergen or "Allergen restriction violated.")


def validate_budget_and_threshold(
    total: int,
    user_budget: int | None,
    high_value_approved: bool = False,
    budget_override_approved: bool = False,
) -> None:
    if total > settings.HIGH_VALUE_ORDER_THRESHOLD and not high_value_approved:
        raise GuardrailViolation(
            "HIGH_VALUE_APPROVAL_REQUIRED",
            (
                f"Order total ₹{total} exceeds the ₹{settings.HIGH_VALUE_ORDER_THRESHOLD} safety threshold. "
                "Explicit renewed approval is required before placing this order."
            ),
        )
    if user_budget is not None and user_budget > 0 and total > user_budget and not budget_override_approved:
        raise GuardrailViolation(
            "BUDGET_EXCEEDED",
            f"Order total ₹{total} exceeds your configured budget of ₹{user_budget}.",
        )


def sanitize_untrusted_text(text: str | None) -> str:
    """Strip known prompt-injection directives from untrusted catalogue text before LLM display."""
    if not text:
        return ""
    cleaned = str(text)
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
