"""English MiniLM retrieval. The catalog stays authoritative for eligibility."""
import asyncio
import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import ROOT_DIR, get_settings

CACHE = ROOT_DIR / ".search"
MIN_SCORE = 0.48


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").casefold()))


@lru_cache(maxsize=1)
def encoder():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(CACHE / "tokenizer.json"))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=64)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return tokenizer, ort.InferenceSession(str(CACHE / "model_quantized.onnx"), options,
                                           providers=["CPUExecutionProvider"])


def embed(texts):
    tokenizer, model = encoder()
    batch = tokenizer.encode_batch(texts)
    mask = np.array([t.attention_mask for t in batch], dtype=np.int64)
    tokens = model.run(None, {
        "input_ids": np.array([t.ids for t in batch], dtype=np.int64),
        "attention_mask": mask,
        "token_type_ids": np.zeros_like(mask),
    })[0]
    summed = (tokens * mask[:, :, None].astype(np.float32)).sum(axis=1)
    return summed / np.maximum(np.linalg.norm(summed, axis=1, keepdims=True), 1e-8)


@lru_cache(maxsize=1)
def index(dataset_dir):
    root = Path(dataset_dir)
    cuisines = {r["id"]: r["cuisine"] for r in json.loads((root / "restaurants.json").read_text("utf8"))}
    dishes = json.loads((root / "dishes.json").read_text("utf8"))
    # Identical variants across restaurants share an embedding, never a dish ID.
    rows = {}
    ids = {}
    for d in dishes:
        name = re.sub(r" \((Regular|Large|Special|Small)\)$", "", d["name"])
        text = f'{normalize(name)}. {normalize(cuisines[d["restaurant_id"]])}'
        dish_row = rows.setdefault(text, len(rows))
        cuisine_row = rows.setdefault(normalize(cuisines[d["restaurant_id"]]), len(rows))
        ids[d["id"]] = (dish_row, cuisine_row)
    texts = list(rows)
    key = hashlib.sha256(json.dumps(texts).encode()).hexdigest()
    path = CACHE / f"minilm-v1-{key}.npy"
    if path.exists():
        return ids, np.load(path, allow_pickle=False)
    vectors = np.vstack([embed(texts[i:i+32]) for i in range(0, len(texts), 32)])
    np.save(path, vectors)
    return ids, vectors


@lru_cache(maxsize=128)
def scores(query, dataset_dir):
    ids, vectors = index(dataset_dir)
    term = query.removeprefix("something ")
    broad = " " not in term
    phrase = f"something {term} to eat" if broad else query
    similarities = vectors @ embed([phrase])[0]
    hits = {}
    for key, (dish, cuisine) in ids.items():
        score = similarities[dish]
        if broad and similarities[cuisine] >= 0.52:
            score = max(score, similarities[cuisine])
        if score >= MIN_SCORE:
            hits[key] = float(score)
    return hits


async def prepare(query):
    q = normalize(query)
    q = re.sub(r" for (?:\d+|one|two|three|four|five|six)$", "", q)
    if query and query.strip() and not q:
        return "invalid query", {}
    if not q or re.fullmatch(r"[dr]\d+", q):
        return q, {}
    if not (CACHE / "model_quantized.onnx").exists() or not (CACHE / "tokenizer.json").exists():
        logging.getLogger(__name__).warning("Run backend/scripts/setup_search.py for semantic search")
        return q, {}
    try:
        return q, await asyncio.to_thread(scores, q, get_settings().dataset_dir)
    except FileNotFoundError:
        logging.getLogger(__name__).warning("Local search assets missing. Using lexical search only.")
        return q, {}


def contains(name, q):
    return f" {q} " in f" {normalize(name)} "


def match(q, similarities, dish, restaurant_match=False):
    if not q:
        return "browse"
    if q == dish.id.lower() or q == normalize(dish.name):
        return "exact"
    if contains(dish.name, q):
        return "phrase"
    if restaurant_match:
        return "restaurant"
    if dish.id in similarities:
        return "semantic"
    return None


def relevance(dish, similarities):
    kind = dish["match_type"]
    return (("exact", "phrase", "semantic", "restaurant", "browse").index(kind),
            -similarities.get(dish["id"], 0) if kind == "semantic" else 0)


def samples(dishes):
    if not dishes:
        return []
    # Keep the best hit, then expose actual cheapest and fastest matching variants.
    best = [d for d in dishes if d["match_type"] == dishes[0]["match_type"]]
    if best[0]["match_type"] == "semantic":
        distinct = {}
        for d in best:
            distinct.setdefault(d["name"].split(" (")[0], d)
        return list(distinct.values())[:3]
    chosen = [dishes[0], min(best, key=lambda d: d["price"]), min(best, key=lambda d: d["eta_minutes"])]
    return list({d["id"]: d for d in chosen + dishes}.values())[:3]



def unavailable(reason, label, location, budget=None):
    subject = f"“{label}”" if label else "matching options"
    messages = {
        "NO_MATCH": f"Couldn't find {subject} in {location}.",
        "CITY_UNAVAILABLE": f"Couldn't find {subject} in {location}. It appears in another city's catalog.",
        "ALL_CLOSED": f"All restaurants matching {subject} in {location} are currently closed.",
        "NO_ELIGIBLE_MATCH": f"No options for {subject} in {location} meet your current requirements.",
        "BUDGET_EXCEEDED": f"No options for {subject} in {location} fit " +
                           (f"your ₹{budget} budget." if budget is not None else "your budget."),
    }
    return {"reason": reason, "message": messages[reason]}


def restaurant_matches(q, name, restaurant_id, cuisine, mode):
    if not q or mode == "dish":
        return False
    if mode == "restaurant":
        return q in (restaurant_id.lower(), normalize(name))
    return q == restaurant_id.lower() or contains(name, q) or contains(cuisine, q)

