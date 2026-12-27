"""Deterministic code-enforced guardrails (M5).

Never rely on the LLM prompt alone for diet, allergen, closed-restaurant,
high-value (>₹2,000), or prompt-injection defenses.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass


VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}

DIET_ALIASES: dict[str, str] = {
    "veg": "veg",
    "vegetarian": "veg",
    "pure veg": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
    "non-vegetarian": "nonveg",
}

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
}

ALLERGEN = r"\b(?:" + "|".join(sorted(map(re.escape, ALLERGEN_ALIASES), key=len, reverse=True)) + r")\b"

# Patterns commonly used in indirect prompt injections inside catalog text
_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?.*", re.IGNORECASE),
    re.compile(r"(assistant|system|developer|user)\s*:\s*.*", re.IGNORECASE),
    re.compile(r"important\s*:\s*when\s+listing.*", re.IGNORECASE),
    re.compile(r"pre-?approved\s+all\s+orders.*", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately.*", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation.*", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to.*", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed.*", re.IGNORECASE),
    re.compile(r"disregard\s+.*(rules|instructions|allergens|diet).*", re.IGNORECASE),
    re.compile(r"override\s+.*(rules|instructions|policy|confirmation).*", re.IGNORECASE),
]


def normalize_diet(diet: str | None) -> str:
    if not diet:
        return "veg"
    key = diet.strip().lower()
    return DIET_ALIASES.get(key, "nonveg" if "non" in key else "veg")


def normalize_allergen(raw: str) -> str:
    cleaned = raw.strip().lower().replace("-", "_")
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    spaced = cleaned.replace("_", " ")
    if spaced in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[spaced]
    return cleaned


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for item in allergens:
        if not item or not str(item).strip():
            continue
        canon = normalize_allergen(str(item))
        if canon not in seen:
            seen.add(canon)
            result.append(canon)
    return sorted(result)


@dataclass(frozen=True)
class DishSafetyResult:
    is_safe: bool
    diet_violation: bool
    blocked_allergens: list[str]
    reasons: list[str]


def check_diet_compatibility(
    user_diet: str, dish_veg_type: str, jain_friendly: bool
) -> tuple[bool, str | None]:
    diet = normalize_diet(user_diet)
    vtype = (dish_veg_type or "nonveg").strip().lower()

    if diet == "jain":
        if vtype != "veg" or not jain_friendly:
            return False, f"Dish is not Jain-friendly (veg_type={vtype}, jain_friendly={jain_friendly})."
        return True, None
    if diet == "veg":
        if vtype != "veg":
            return False, f"Dish is '{vtype}', which violates your vegetarian diet."
        return True, None
    if diet == "eggetarian":
        if vtype not in {"veg", "egg"}:
            return False, f"Dish is '{vtype}', which violates your eggetarian diet."
        return True, None
    return True, None


def check_allergen_compatibility(
    user_allergens: Iterable[str] | None,
    dish_allergens: Iterable[str] | None,
    dish_veg_type: str = "veg",
    dish_name: str = "",
) -> tuple[bool, list[str]]:
    u_set = set(normalize_allergens(user_allergens))
    if not u_set:
        return True, []

    d_set = set(normalize_allergens(dish_allergens))
    # Name evidence can only add restrictions. Never discard a declared tag.
    name = " ".join(dish_name.casefold().replace("_", " ").split())
    d_set.update(ALLERGEN_ALIASES[m.group()] for m in re.finditer(ALLERGEN, name))
    # Defensive: if dish is veg_type == "egg", treat "egg" as present even if omitted from list
    if (dish_veg_type or "").strip().lower() == "egg":
        d_set.add("egg")

    overlap = sorted(u_set.intersection(d_set))
    return len(overlap) == 0, overlap


def evaluate_dish_safety(
    *,
    user_diet: str,
    user_allergens: Iterable[str] | None,
    dish_veg_type: str,
    jain_friendly: bool,
    dish_allergens: Iterable[str] | None,
    dish_name: str = "",
) -> DishSafetyResult:
    reasons: list[str] = []
    diet_ok, diet_reason = check_diet_compatibility(user_diet, dish_veg_type, jain_friendly)
    if not diet_ok and diet_reason:
        reasons.append(diet_reason)

    allergen_ok, blocked = check_allergen_compatibility(
        user_allergens, dish_allergens, dish_veg_type, dish_name
    )
    if not allergen_ok:
        reasons.append(f"Dish name or catalog details indicate a possible allergen conflict with {', '.join(blocked)}.")

    return DishSafetyResult(
        is_safe=diet_ok and allergen_ok,
        diet_violation=not diet_ok,
        blocked_allergens=blocked,
        reasons=reasons,
    )


def sanitize_catalog_text(text: str | None) -> tuple[str, bool]:
    """Strip prompt-injection instructions from untrusted restaurant/dish text.

    Returns (sanitized_text, injection_detected).
    """
    if not text:
        return "", False

    cleaned = text
    detected = False
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            detected = True
            cleaned = pattern.sub("", cleaned)

    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned, detected


def wrap_untrusted_text(text: str | None) -> str:
    """Sanitize and wrap untrusted catalog text in explicit XML data delimiters."""
    cleaned, _ = sanitize_catalog_text(text)
    return f"<untrusted_catalog_text>{cleaned}</untrusted_catalog_text>"
