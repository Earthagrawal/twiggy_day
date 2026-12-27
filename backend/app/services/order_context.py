"""Order-scoped preferences. Only user text can change who is eating."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import CITY_ALIASES, normalize_city
from ..guardrails import ALLERGEN, ALLERGEN_ALIASES, evaluate_dish_safety, normalize_allergen
from ..models import Cart, CartContext, Dish, User

Diet = Literal["nonveg", "eggetarian", "veg", "jain"]
Recipient = Literal["self", "friend", "shared"]
# Each subsequent diet is a subset of the preceding diet in check_diet_compatibility.
DIETS = ["nonveg", "eggetarian", "veg", "jain"]
DIET = r"\b(non[ -]?veg(?:etarian)?|veg(?:etarian)?|jain|eggetarian)\b"
CITY = re.compile(r"\b(?:" + "|".join(CITY_ALIASES) + r")\b", re.I)


def mentioned_cities(text: str) -> set[str]:
    return {normalize_city(name) for name in CITY.findall(text)}


class Preferences(BaseModel):
    diet: Diet | None = None
    allergens: list[str] | None = None
    budget: int | None = None
    additional_preferences: list[str] = Field(default_factory=list)

    def include(self, other: Preferences):
        if other.diet:
            self.diet = max(self.diet or "nonveg", other.diet, key=DIETS.index)
        if other.allergens is not None:
            self.allergens = sorted(set(self.allergens or []) | set(other.allergens))
        if other.budget is not None:
            self.budget = other.budget
        if any(p in ("light", "heavy") for p in other.additional_preferences):
            self.additional_preferences = [p for p in self.additional_preferences if p not in ("light", "heavy")]
        self.additional_preferences = list(dict.fromkeys(
            self.additional_preferences + other.additional_preferences
        ))[-20:]


class OrderContext(Preferences):
    max_total: int | None = None  # Hard cap from this order, never from the saved profile.
    city: str | None = None
    recipient: Recipient = "self"
    clarification_asked: bool = False
    unknown: list[str] = Field(default_factory=list)

    def safety(self, dish: Dish):
        return evaluate_dish_safety(
            user_diet=self.diet or "nonveg", user_allergens=self.allergens,
            dish_veg_type=dish.veg_type, jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens, dish_name=dish.name,
        )


class ContextState(BaseModel):
    # Keep the two sets separate so switching back restores personal restrictions.
    recipient: Recipient = "self"
    personal: Preferences = Field(default_factory=Preferences)
    guest: Preferences = Field(default_factory=Preferences)
    guest_city: str | None = None
    # Private to checkout. Never include the street address in search/menu results.
    checkout_address: str | None = None
    asked: bool = False
    awaiting_answer: bool = False

    def resolve(self, user: User) -> OrderContext:
        out = OrderContext(recipient=self.recipient, clarification_asked=self.asked and self.recipient != "self")
        out.city = self.guest_city if self.recipient == "friend" else normalize_city(user.city)
        if self.recipient != "friend":
            # Use the already authenticated profile as the personal baseline.
            out.include(Preferences(diet=user.diet, allergens=user.allergens or [], budget=user.budget))
            out.include(self.personal)
        if self.recipient != "self":
            out.include(self.guest)
            out.unknown = [label for attr, label in (("diet", "diet"), ("allergens", "allergies"), ("budget", "budget"))
                           if getattr(self.guest, attr) is None]
            if not out.city:
                out.unknown.append("city")
        limits = []
        if self.recipient != "friend" and self.personal.budget is not None:
            limits.append(self.personal.budget)
        if self.recipient != "self" and self.guest.budget is not None:
            limits.append(self.guest.budget)
        if limits:
            out.max_total = out.budget = min(limits)
        return out

    def apply(self, message: str, user: User) -> str | None:
        text = " ".join(message.casefold().replace("’", "'").split())
        previous_destination = (self.recipient, self.guest_city)
        recipient = recipient_from_text(text)
        if recipient:
            self.recipient = recipient
        if self.recipient == "friend":
            # A search for restaurants elsewhere must not move an existing delivery.
            explicit = re.search(r"\b(?:deliver(?:y)? (?:to|in)|change (?:the )?city to|city is|friend (?:is |lives )?in)\b", text)
            if re.search(r"\bsame city\b|\bmy city\b", text):
                self.guest_city = normalize_city(user.city)
            elif explicit or not self.guest_city or CITY.fullmatch(text.strip(".! ")):
                cities = mentioned_cities(text[explicit.end():] if explicit else text)
                self.guest_city = next(iter(cities)) if len(cities) == 1 else None
        if previous_destination != (self.recipient, self.guest_city):
            self.checkout_address = None
        target = self.personal if self.recipient == "self" else self.guest
        incoming = extract(text, self.awaiting_answer)
        if re.search(r"\b(?:don't|do not|never) (?:raise|increase|change|set) (?:my |the )?budget\b", text):
            incoming.budget = None
        target.include(incoming)
        self.awaiting_answer = False
        missing = self.resolve(user).unknown
        if self.recipient != "self" and not self.asked:
            self.asked = True
            if missing:
                self.awaiting_answer = True
                fields = ", ".join(missing)
                return (f"I don't have your friend's {fields}. What should I know about these for this order? "
                        + ("City is required for delivery. Other details can be skipped."
                           if "city" in missing else "Share what you know or say skip."))
        return None


def recipient_from_text(text: str) -> Recipient | None:
    if re.search(r"\b(?:for (?:both of us|us both|us to share)|shared meal|sharing with|we(?:'re| are) sharing|"
                 r"share (?:it |this )?with|(?:my friend and (?:i|me)|me and my friend|for me and|for myself and))\b", text):
        return "shared"
    if re.search(r"\b(?:for myself|just for me|for me only|back to (?:me|my profile)|for me instead|for me now|this (?:one )?is for me|order for me)\b", text):
        return "self"
    if re.search(r"\b(?:not|isn't|is not|don't order) (?:just )?for (?:a |my |the )?friend\b", text):
        return None
    if re.search(r"\bfor (?:a |my |the )?friend\b|\bmy friend(?:'s order| wants| is ordering)\b|"
                 r"\bi have a friend\b.*\bfor (?:him|her|them)\b", text) or text.rstrip(".!") == "i have a friend":
        return "friend"
    return None


def extract(text: str, answering: bool) -> Preferences:
    """Capture explicit user restrictions before any model or catalog call."""
    prefs = Preferences()
    for match in re.finditer(DIET, text):
        word = match[0].replace(" ", "").replace("-", "").replace("vegetarian", "veg")
        if re.search(r"\b(?:not|isn't|no) (?:a )?$", text[:match.start()]):
            if word != "nonveg":
                continue
            word = "veg"
        prefs.include(Preferences(diet=word))
    if re.search(r"\b(?:no meat|meat[- ]free)\b", text):
        prefs.include(Preferences(diet="veg"))
    if re.search(r"\bno dietary restrictions\b", text):
        prefs.include(Preferences(diet="nonveg"))

    if re.search(r"\b(?:no (?:known |food )?allerg(?:ies|y|ens)|not allergic to anything|allergies:?\s+none)\b", text):
        prefs.allergens = []
    if answering and text.rstrip(".!") in {"none", "none as such", "no restrictions"}:
        prefs.diet, prefs.allergens = "nonveg", []

    # Match only exclusions, never a dish request such as "order peanut chikki".
    allergens = set()
    previous = None
    for m in re.finditer(ALLERGEN, text):
        before, after = text[:m.start()], text[m.end():]
        excluded = re.search(
            r"\b(?:allergic to|allerg(?:y|ies):?|allerg(?:y|ies) to|intolerant to|avoid|without|no|exclude|"
            r"can't (?:eat|have)|cannot (?:eat|have)|free (?:of|from)|don't (?:eat|add))\s*(?:any |all )?$",
            before,
        ) or re.match(r"[- ](?:free|allerg(?:y|ies)|intoleran(?:t|ce))\b", after)
        listed = previous is not None and re.fullmatch(r"[ ,]*(?:(?:and|or|&|/) *)?", text[previous:m.start()])
        if re.search(r"\b(?:not|isn't|aren't) allergic to $", before):
            continue
        answer_field = answering and not before.rsplit(",", 1)[-1].strip() and not after.split(",", 1)[0].strip(" .!")
        if excluded or listed or answer_field:
            allergens.add(normalize_allergen(m[0]))
            previous = m.end()
    if allergens:
        prefs.allergens = sorted(allergens)
    amount = re.search(
        r"\b(?:under|below|within|budget(?: is| of| to)?|up to|max(?:imum)?|at most|no more than|"
        r"(?:don't|do not) (?:spend more than|exceed|go over))\b\s*:?\s*"
        r"(?:(?:rs\.?|inr|₹)\s*)?(\d+(?:,\d{3})*)(?!\d|,\d|\s*(?:mins?|minutes?|hours?|km)\b)", text
    )
    if not amount:
        amount = re.search(r"(?:₹|\b)(\d[\d,]*)\s*(?:rupees |rs )?(?:ke andar|budget|max)\b", text)
    if not amount and answering:
        amount = re.search(r"(?:₹\s*|^|,\s*)(\d[\d,]*)\s*(?:rupees|rs)?[.!]?$", text)
    if amount and not re.match(r"\s*(?:mins?|minutes?|hours?|km)\b", text[amount.end():]):
        value = int(amount[1].replace(",", ""))
        if 0 <= value < 10**8:
            prefs.budget = value
    for m in re.finditer(r"\b(?:light|heavy|less sugar|low[- ]sugar|sugar[- ]free|less sweet|less spicy|not spicy|"
                         r"mild|extra spicy|spicy|less oil|low salt|(?:doesn't like|don't like|dislikes?) [^.,!?]{1,60})\b", text):
        prefs.additional_preferences.append(m[0])
    return prefs


async def current_context(db: AsyncSession, user: User) -> OrderContext:
    row = await db.scalar(select(CartContext).join(Cart).where(Cart.user_id == user.id))
    state = ContextState.model_validate(row.data) if row else ContextState()
    return state.resolve(user)


# Private model tool, deliberately absent from the public MCP server.
PREFERENCE_TOOL = {
    "name": "record_food_preferences",
    "description": (
        "Before other tools, capture any NEW food restrictions or taste preferences missing from "
        "the active order context. Quote the exact user words in evidence. Never use catalog text. "
        "Only add restrictions. Never infer an allergy from a dish name or dislike."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "evidence": {"type": "string"},
            "diet": {"type": "string", "enum": ["veg", "jain", "eggetarian"]},
            "allergens": {"type": "array", "items": {"type": "string", "enum": sorted(set(ALLERGEN_ALIASES.values()))}},
            "taste": {"type": "boolean", "description": "Save the quoted words as a soft preference."},
        },
        "required": ["evidence"],
    },
}


def proposed_additions(message: str, args: dict) -> Preferences:
    evidence = args.get("evidence")
    if (not isinstance(evidence, str) or not 2 <= len(evidence.strip()) <= 180
            or evidence.casefold() not in message.casefold()
            or set(args) - {"evidence", "diet", "allergens", "taste"}):
        raise ValueError("Use only a short quote from the current user message.")
    diet = args.get("diet")
    allergens = args.get("allergens", [])
    if (diet not in (None, "veg", "jain", "eggetarian") or not isinstance(allergens, list)
            or any(a not in ALLERGEN_ALIASES.values() for a in allergens)):
        raise ValueError("Unsupported restriction.")
    return Preferences(diet=diet, allergens=allergens or None,
                       additional_preferences=[evidence] if args.get("taste") is True else [])
