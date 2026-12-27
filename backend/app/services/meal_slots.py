"""Culinary suggestions only. Never infer availability, safety or nutrition here."""
from datetime import datetime, timedelta, timezone
from typing import Literal, get_args

MealSlot = Literal["breakfast", "lunch", "evening_snacks", "dinner", "late_night"]
MealPreference = Literal["light", "heavy"]
IST = timezone(timedelta(hours=5, minutes=30))


def current_slot(now: datetime | None = None) -> MealSlot:
    hour = (now or datetime.now(IST)).astimezone(IST).hour
    if 6 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "evening_snacks"
    if 19 <= hour < 23:
        return "dinner"
    return "late_night"


def normalize_meal_slot(value: str | None) -> MealSlot | None:
    if value is None:
        return None
    key = "_".join(value.lower().replace("-", " ").split())
    key = {"snack": "evening_snacks", "snacks": "evening_snacks", "evening": "evening_snacks",
           "afternoon": "lunch", "night": "dinner", "munchies": "late_night",
           "late_night_munchies": "late_night"}.get(key, key)
    if key not in get_args(MealSlot):
        raise ValueError("Unknown meal slot")
    return key


DISH_MEAL_SLOTS: dict[str, tuple[MealSlot, ...]] = {
    "Aloo Paratha": ("breakfast", "lunch", "dinner"),
    "Bhel Puri": ("evening_snacks", "late_night"),
    "Butter Chicken": ("lunch", "dinner"),
    "Chettinad Chicken": ("lunch", "dinner"),
    "Chicken Kathi Roll": ("lunch", "evening_snacks", "dinner", "late_night"),
    "Chilli Paneer": ("evening_snacks", "dinner", "late_night"),
    "Chocolate Brownie": ("evening_snacks", "late_night"),
    "Chole Bhature": ("breakfast", "lunch", "dinner"),
    "Crab Masala": ("lunch", "dinner"),
    "Dabeli": ("evening_snacks", "late_night"),
    "Dal Makhani": ("lunch", "dinner"),
    "Egg Biryani": ("lunch", "dinner", "late_night"),
    "Egg Fried Rice": ("lunch", "dinner", "late_night"),
    "Fish Fry": ("lunch", "evening_snacks", "dinner"),
    "Fruit Custard": ("evening_snacks", "late_night"),
    "Grilled Chicken Bowl": ("lunch", "dinner"),
    "Gulab Jamun": ("evening_snacks", "late_night"),
    "Hyderabadi Chicken Biryani": ("lunch", "dinner", "late_night"),
    "Idli Sambar": ("breakfast", "lunch", "evening_snacks", "dinner"),
    "Jeera Rice": ("lunch", "dinner"),
    "Kadai Paneer": ("lunch", "dinner"),
    "Kung Pao Chicken": ("lunch", "dinner"),
    "Lemon Rice": ("breakfast", "lunch", "dinner"),
    "Masala Dosa": ("breakfast", "lunch", "evening_snacks", "dinner"),
    "Medu Vada": ("breakfast", "evening_snacks"),
    "Millet Khichdi": ("lunch", "dinner"),
    "Mutton Biryani": ("lunch", "dinner", "late_night"),
    "Mysore Masala Dosa": ("breakfast", "lunch", "evening_snacks", "dinner"),
    "Paneer Biryani": ("lunch", "dinner", "late_night"),
    "Paneer Butter Masala": ("lunch", "dinner"),
    "Paneer Tikka Salad": ("lunch", "evening_snacks", "dinner"),
    "Pani Puri": ("evening_snacks",),
    "Pav Bhaji": ("lunch", "evening_snacks", "dinner", "late_night"),
    "Peanut Chikki": ("evening_snacks", "late_night"),
    "Prawn Curry": ("lunch", "dinner"),
    "Quinoa Salad": ("lunch", "evening_snacks", "dinner"),
    "Rasmalai": ("evening_snacks", "late_night"),
    "Rava Upma": ("breakfast", "evening_snacks"),
    "Rogan Josh": ("lunch", "dinner"),
    "Schezwan Fried Rice": ("lunch", "dinner", "late_night"),
    "Sprouts Chaat": ("breakfast", "evening_snacks"),
    "Vada Pav": ("breakfast", "evening_snacks", "late_night"),
    "Veg Dum Biryani": ("lunch", "dinner", "late_night"),
    "Veg Hakka Noodles": ("lunch", "evening_snacks", "dinner", "late_night"),
    "Veg Manchurian": ("lunch", "evening_snacks", "dinner", "late_night"),
    "Veg Thali": ("lunch", "dinner"),
}

LIGHT = {"Idli Sambar", "Millet Khichdi", "Paneer Tikka Salad", "Quinoa Salad",
         "Rava Upma", "Sprouts Chaat"}
HEAVY = {"Chole Bhature", "Butter Chicken", "Dal Makhani", "Hyderabadi Chicken Biryani",
         "Mutton Biryani", "Paneer Biryani", "Paneer Butter Masala", "Veg Dum Biryani", "Veg Thali"}


def meal_labels(name: str) -> dict:
    base = name.partition(" (")[0]
    return {"meal_slots": list(DISH_MEAL_SLOTS.get(base, ())),
            "meal_preference": "light" if base in LIGHT else "heavy" if base in HEAVY else None}
