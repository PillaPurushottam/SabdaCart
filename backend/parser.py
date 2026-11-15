"""Deterministic, menu-backed parsing for common restaurant order turns."""
import re
import unicodedata
from difflib import SequenceMatcher

from backend.business import MENU, calculate_order_total, validate_cart


NUMBER_WORDS = {
    "zero": 0, "a": 1, "an": 1, "one": 1, "single": 1, "another": 1,
    "two": 2, "couple": 2, "pair": 2,
    "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "dozen": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    # Common Tenglish and Hinglish count words.
    "oka": 1, "okati": 1, "rendu": 2, "rendu": 2, "moodu": 3,
    "naalugu": 4, "aidhu": 5, "aidu": 5, "aaru": 6,
    "ek": 1, "ekka": 1, "do": 2, "teen": 3, "char": 4,
    "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "\u090f\u0915": 1, "\u0926\u094b": 2, "\u0924\u0940\u0928": 3,
    "\u091a\u093e\u0930": 4, "\u092a\u093e\u0901\u091a": 5,
    "\u091b\u0939": 6, "\u0938\u093e\u0924": 7,
    "\u0906\u0920": 8, "\u0928\u094c": 9, "\u0926\u0938": 10,
    "\u0c12\u0c15\u0c1f\u0c3f": 1, "\u0c12\u0c15": 1,
    "\u0c30\u0c46\u0c02\u0c21\u0c41": 2, "\u0c2e\u0c42\u0c21\u0c41": 3,
    "\u0c28\u0c3e\u0c32\u0c41\u0c17\u0c41": 4,
}
NUMBER_PATTERN = r"(?:\d{1,2}|" + "|".join(
    re.escape(word) for word in sorted(NUMBER_WORDS, key=len, reverse=True)
) + r")"

ADD_WORDS = (
    "add", "order", "want", "would like", "i'd like", "id like", "i would like",
    "get me", "give me", "can i get", "could i get", "may i get", "can i have", "could i have",
    "i'll have", "i will have", "i’d like",
    "kavali", "kavala", "ivvandi", "ivvu", "chey", "cheyyi", "chahiye", "mujhe",
    "lao", "jodo", "\u091c\u094b\u0921\u093c\u094b", "\u091a\u093e\u0939\u093f\u090f",
    "\u092e\u0941\u091d\u0947", "\u0c15\u0c3e\u0c35\u0c3e\u0c32\u0c3f",
)
REMOVE_WORDS = (
    "remove", "delete", "cancel", "decrease", "reduce", "hatao", "nikalo", "mat hatao", "kam karo",
    "\u0939\u091f\u093e\u0913", "\u0928\u093f\u0915\u093e\u0932\u094b",
    "\u0c24\u0940\u0c38\u0947\u0c2f\u0c02\u0c21\u0c3f", "\u0c24\u0940\u0c38\u0c41\u0c15\u0c4b\u0c02\u0c21\u0c3f",
)
QUERY_OR_NEGATION = (
    "don't", "dont", "do not", "not ", " nahi", "nahi ", "mat ", "vaddu",
    "do you have", "is there", "available", "how much", "what is", "what are",
    "which", "what about", "how about", "tell me about", "know more", "compare", "difference", "better", "recommend", "suggest", "do you want",
    "should i", "would you recommend", "\u0928\u0939\u0940\u0902",
    "\u092e\u0924 ", "\u0915\u094d\u092f\u093e", "\u0909\u092a\u0932\u092c\u094d\u0927",
)
SET_WORDS = ("make it", "make that", "change quantity", "change the quantity", "set it", "set quantity", "update it", "update quantity", "update the quantity", "change it to", "make this")
INCREMENT_WORDS = ("one more", "one extra", "add more", "add another", "more of")
ALL_WORDS = ("all", "everything", "entire", "poora", "pura", "sab", "saare", "sare", "\u0938\u092c", "\u0938\u093e\u0930\u093e")


def _normalize(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(text or "")).casefold()).strip()


def _qty(word):
    word = _normalize(word)
    return int(word) if word.isdigit() else NUMBER_WORDS.get(word, 1)


def _quantities_in(raw):
    values = []
    for token in raw.split():
        token = token.strip(".,!?;:()[]{}\"'")
        if token.isdigit() or token in NUMBER_WORDS:
            values.append(_qty(token))
    return values


def _menu_aliases(item):
    words = item["name"].split()
    plural = " ".join(words[:-1] + [words[-1] + "s"]) if words else item["name"]
    aliases = {item["name"], plural, item.get("name_hi", ""), item.get("name_te", "")}
    # Only keep shorthand that is distinctive in this menu. Generic "naan" and
    # "biryani" stay ambiguous because the catalog contains several variants.
    shorthand = {
        "dum-biryani": ("chicken biryani", "dum biryani", "\u091a\u093f\u0915\u0928 \u092c\u093f\u0930\u092f\u093e\u0928\u0940"),
        "veg-dum-biryani": ("veg biryani", "vegetable biryani", "\u0935\u0947\u091c \u092c\u093f\u0930\u092f\u093e\u0928\u0940"),
        "mutton-biryani": ("mutton biryani", "\u092e\u091f\u0928 \u092c\u093f\u0930\u092f\u093e\u0928\u0940"),
        "egg-biryani": ("egg dum biryani", "\u090f\u0917 \u092c\u093f\u0930\u092f\u093e\u0928\u0940"),
        "pepper-chicken": ("pepper chicken",),
        "fish-curry": ("fish curry",),
        "veg-pulao": ("veg pulao",),
        "veg-samosa": ("samosa",),
        "plain-raita": ("raita",),
    }
    aliases.update(shorthand.get(item["id"], ()))
    return {a.casefold().strip() for a in aliases if a and len(a.strip()) >= 3}


def _find_mentions(raw):
    found = []
    for item in MENU:
        for alias in _menu_aliases(item):
            pattern = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.I)
            found.extend((m.start(), m.end(), item, alias) for m in pattern.finditer(raw))
    found.sort(key=lambda m: (m[0], -(m[1] - m[0])))
    selected = []
    for mention in found:
        if not any(mention[0] < old[1] and mention[1] > old[0] for old in selected):
            selected.append(mention)

    # Conservative ASR/spelling repair across English and native-script labels:
    # compare complete 2+ word menu aliases and require a clear best match.
    aliases = []
    for item in MENU:
        for alias in _menu_aliases(item):
            if len(alias.split()) >= 2:
                aliases.append((item, alias))
    tokens = list(re.finditer(r"[^\s,.;!?]+", raw))
    fuzzy = []
    for start_index in range(len(tokens)):
        for width in range(2, min(5, len(tokens) - start_index) + 1):
            window = tokens[start_index:start_index + width]
            start, end = window[0].start(), window[-1].end()
            if any(start < old[1] and end > old[0] for old in selected):
                continue
            phrase = " ".join(token.group(0).strip("\"'()[]{}\u0964\u0965") for token in window).casefold()
            if not phrase:
                continue
            scores = {}
            for item, alias in aliases:
                if abs(len(alias.split()) - width) > 1:
                    continue
                scores[item["id"]] = max(scores.get(item["id"], 0), SequenceMatcher(None, phrase, alias.casefold()).ratio())
            ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
            if ranked and ranked[0][1] >= 0.88 and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= 0.08):
                item = next(entry for entry in MENU if entry["id"] == ranked[0][0])
                fuzzy.append((ranked[0][1], start, end, item, phrase))
    for _, start, end, item, alias in sorted(fuzzy, key=lambda entry: (entry[0], entry[1], entry[2]), reverse=True):
        if not any(start < old[1] and end > old[0] for old in selected):
            selected.append((start, end, item, alias))
    return sorted(selected, key=lambda m: m[0])


def _unmatched_generic(raw, mentions):
    """Find generic dish words that did not resolve to a full catalog label."""
    for kind, pattern in (("biryani", r"(?<!\w)biryani(?:s)?(?!\w)"),
                          ("naan", r"(?<!\w)naans?(?!\w)"),
                          ("lassi", r"(?<!\w)lassis?(?!\w)"),
                          ("rice", r"(?<!\w)rice(?!\w)")):
        for match in re.finditer(pattern, raw, re.I):
            if not any(start <= match.start() and end >= match.end() for start, end, *_ in mentions):
                return kind
    return None


def _generic_options(kind):
    return [item["name"] for item in MENU if kind in item["name"].casefold()]


def _has_unmatched_list_clause(raw):
    clauses = re.split(r"\s+(?:and|plus|also)\s+|[,;]", raw)
    if len(clauses) < 2:
        return False
    non_item_words = set(NUMBER_WORDS) | {
        "add", "order", "want", "would", "like", "i", "me", "get", "give", "have",
        "please", "of", "the", "a", "an", "plate", "plates", "serving", "portion",
    }
    for clause in clauses:
        if _find_mentions(clause):
            continue
        remaining = [word for word in re.findall(r"[a-z]+", clause) if word not in non_item_words]
        if remaining:
            return True
    return False


def _quantity_near(raw, start, end):
    before = raw[max(0, start - 60):start]
    after = raw[end:min(len(raw), end + 40)]
    # Both number-before-item and number-after-item forms occur in speech.
    prefix = re.search(
        r"(?:^|\s)(" + NUMBER_PATTERN + r")\s*(?:(?:x|each|plates?|servings?|portions?|orders?|pieces?|pcs?|items?)\s*)?(?:of\s+)?(?:the\s*)?$",
        before,
        re.I,
    )
    suffix = re.match(r"\s*(?:(?:x|qty|quantity)\s*(?:to\s*)?)?(" + NUMBER_PATTERN + r")(?=\s|$|[,.;!?])", after, re.I)
    match = prefix or suffix
    return (_qty(match.group(1)), True) if match else (1, False)


def _has_any(raw, phrases):
    return any(phrase in raw for phrase in phrases)


def _recent_item(history, cart):
    cart_ids = {item["id"] for item in cart}
    for entry in reversed(history or []):
        if entry.get("role") != "user":
            continue
        mentions = _find_mentions(_normalize(entry.get("content", "")))
        for _, _, item, _ in reversed(mentions):
            if item["id"] in cart_ids:
                return item["id"]
    return cart[0]["id"] if len(cart) == 1 else None


def _target(cart, history, mentions):
    if len(mentions) == 1:
        return mentions[0][2]["id"]
    return _recent_item(history, cart)


def _say(cart, changes, question=None):
    summary = calculate_order_total(cart)
    rupee = chr(0x20B9)
    if question:
        return f"{question} Your basket total is {rupee}{summary['total']}."
    return f"Done: {', '.join(changes)}. Your basket total is {rupee}{summary['total']}."


def _clarify(cart, question):
    return validate_cart(cart), _say(validate_cart(cart), [], question)


def _pending_add_confirmation(history):
    """Return menu mentions from the immediately preceding add confirmation."""
    if not history or history[-1].get("role") != "assistant":
        return None
    previous = _normalize(history[-1].get("content", ""))
    match = re.match(r"^would you like me to add\s+(.+?)(?:\?|$)", previous)
    if not match:
        return None
    mentions = _find_mentions(match.group(1))
    return mentions or None


def _confirmation_response(raw):
    """Recognize short yes/no replies in English, Hinglish, Hindi and Telugu."""
    cleaned = " ".join(re.sub(r"[^\w\s]", " ", _normalize(raw), flags=re.UNICODE).split())
    if not cleaned:
        return None

    no_phrases = {
        "no", "nope", "nah", "no thanks", "no thank you", "not now", "cancel",
        "nahi", "nahin", "nahi chahiye", "nahin chahiye", "mat karo", "nako",
        "haan nahi", "नहीं", "नही", "नहीं चाहिए", "नही चाहिए", "मत करो", "नको",
        "వద్దు", "వద్దు వద్దు", "అక్కర్లేదు", "అవసరం లేదు", "చేయొద్దు",
    }
    if cleaned in no_phrases:
        return ("decline", None)
    no_words = {"no", "nope", "nah", "nahi", "nahin", "नहीं", "नही", "వద్దు", "నకో", "नको", "thanks", "thank", "you"}
    if all(word in no_words for word in cleaned.split()) and any(word in no_words for word in cleaned.split()):
        return ("decline", None)

    yes_phrases = {
        "yes please", "yeah please", "sure please", "please do", "go ahead", "do it", "add it",
        "haan kar do", "han kar do", "haan ji", "ji haan", "theek hai", "thik hai", "kar do",
        "हाँ जी", "जी हाँ", "जी हां", "ठीक है", "कर दो",
        "అవును చేయండి", "అవును సరే", "చేయండి", "అలాగే చేయండి",
    }
    if cleaned in yes_phrases:
        return ("accept", None)

    tokens = cleaned.split()
    count_tokens = [token for token in tokens if token.isdigit() or token in NUMBER_WORDS]
    other_tokens = [token for token in tokens if token not in count_tokens]
    yes_words = {
        "yes", "yeah", "yep", "yup", "sure", "okay", "ok", "please", "avunu", "avunandi",
        "sare", "alage", "haa", "han", "haan", "ji", "हाँ", "हां", "जी", "ठीक",
        "అవును", "అవునండి", "సరే", "అలాగే",
    }
    is_yes = (not other_tokens and bool(count_tokens)) or (
        bool(other_tokens) and all(token in yes_words for token in other_tokens)
    )
    if is_yes:
        if len(count_tokens) > 1:
            return ("ambiguous", None)
        return ("accept", _qty(count_tokens[0]) if count_tokens else None)
    return None


def _confirm_pending_add(raw, cart, pending_mentions):
    response = _confirmation_response(raw)
    if response is None:
        return None
    intent, quantity = response
    if intent == "decline":
        return validate_cart(cart), _say(cart, [], "No problem.")
    if intent == "ambiguous":
        return _clarify(cart, "What quantity should I add?")
    if quantity is not None and len(pending_mentions) != 1:
        return _clarify(cart, "Please confirm each item and quantity separately.")
    quantity = quantity or 1
    if quantity < 1 or quantity > 20:
        return _clarify(cart, "Please choose a quantity from 1 to 20.")

    updated = [dict(item, unit_notes=[list(notes) for notes in item.get("unit_notes", [])]) for item in cart]
    changes = []
    for _, _, menu_item, _ in pending_mentions:
        if not menu_item.get("available", False):
            return _clarify(cart, f"{menu_item['name']} is currently unavailable. Please choose another menu item.")
        current = next((line for line in updated if line["id"] == menu_item["id"]), None)
        current_qty = current["qty"] if current else 0
        if current_qty + quantity > 20:
            return _clarify(cart, f"You can have up to 20 {menu_item['name']} in the basket.")
        if current:
            current["qty"] += quantity
            while len(current.get("unit_notes", [])) < current["qty"]:
                current.setdefault("unit_notes", []).append([])
        else:
            updated.append({"id": menu_item["id"], "qty": quantity})
        changes.append(f"added {quantity} {menu_item['name']}")
    updated = validate_cart(updated)
    return updated, _say(updated, changes)


def _resolve_followup(raw, cart, history, mentions):
    """Handle basket references such as 'make it two' and 'remove that'."""
    is_set = _has_any(raw, SET_WORDS) or bool(re.search(r"\b(make|set|change|increase|decrease)\b.*\b(to|at)\b", raw))
    is_remove = _has_any(raw, REMOVE_WORDS)
    is_more = _has_any(raw, INCREMENT_WORDS) or bool(re.search(r"\b(?:" + NUMBER_PATTERN + r")\s+more\b", raw, re.I)) or bool(re.search(r"\bincrease\b.*\bby\b", raw))
    is_reference = bool(re.search(r"\b(it|that|this|them|those)\b", raw))
    if not (is_set or is_remove or is_more) or mentions and not is_reference:
        return None
    generic = _unmatched_generic(raw, mentions)
    if generic:
        candidates = [line["id"] for line in cart if generic in next(item["name"].casefold() for item in MENU if item["id"] == line["id"])]
        target_id = candidates[0] if len(candidates) == 1 else None
    else:
        target_id = _target(cart, history, mentions)
    if target_id is None:
        return _clarify(cart, "Which basket item do you mean?")
    current = next((entry for entry in cart if entry["id"] == target_id), None)
    if current is None:
        return _clarify(cart, "That item is not in your basket. Which menu item should I update?")
    quantity_words = _quantities_in(raw)
    quantity = quantity_words[-1] if quantity_words else None
    updated = [dict(item, unit_notes=[list(notes) for notes in item.get("unit_notes", [])]) for item in cart]
    line = next(entry for entry in updated if entry["id"] == target_id)
    name = next(item["name"] for item in MENU if item["id"] == target_id)
    if is_set:
        if quantity is None or quantity > 20:
            return _clarify(cart, "What quantity should I set?")
        line["qty"] = quantity
        if quantity == 0:
            updated.remove(line)
        else:
            while len(line.get("unit_notes", [])) < quantity:
                line.setdefault("unit_notes", []).append([])
            line["unit_notes"] = line.get("unit_notes", [])[:quantity]
        change = f"set {name} to {quantity}"
    elif is_remove:
        if _has_any(raw, ALL_WORDS) or is_reference and not quantity:
            updated.remove(line)
            change = f"removed {name}"
        else:
            amount = quantity or 1
            line["qty"] = max(0, line["qty"] - amount)
            if line["qty"] == 0:
                updated.remove(line)
            change = f"removed {amount} {name}"
    else:
        amount = quantity or 1
        if line["qty"] + amount > 20:
            return _clarify(cart, f"I can add up to 20 {name}. What quantity would you like?")
        line["qty"] += amount
        while len(line.get("unit_notes", [])) < line["qty"]:
            line.setdefault("unit_notes", []).append([])
        change = f"added {amount} more {name}"
    updated = validate_cart(updated)
    return updated, _say(updated, [change])


def parse_order(text, cart, history=None):
    """Return (updated cart, reply) for a safe parse; return None for conversation."""
    raw = _normalize(text)
    if not raw:
        return None
    cart = validate_cart(cart)
    pending = _pending_add_confirmation(history or [])
    if pending:
        confirmation = _confirm_pending_add(raw, cart, pending)
        if confirmation is not None:
            return confirmation
    if _has_any(raw, QUERY_OR_NEGATION):
        return None
    mentions = _find_mentions(raw)

    explicit_order = _has_any(raw, ADD_WORDS) or _has_any(raw, REMOVE_WORDS)
    if raw.endswith("?") and not explicit_order:
        return None

    if _has_any(raw, ("maybe", "perhaps")) and mentions:
        names = ", ".join(dict.fromkeys(item[2]["name"] for item in mentions))
        return _clarify(cart, f"Would you like me to add {names}?")

    followup = _resolve_followup(raw, cart, history or [], mentions)
    if followup is not None:
        return followup

    generic = _unmatched_generic(raw, mentions)
    has_count = bool(_quantities_in(raw))
    if generic and (_has_any(raw, ADD_WORDS) or _has_any(raw, REMOVE_WORDS) or _has_any(raw, ("maybe", "perhaps")) or has_count):
        options = ", ".join(_generic_options(generic))
        return _clarify(cart, f"Which {generic} do you mean: {options}?")

    removing = _has_any(raw, REMOVE_WORDS)
    replacing = any(cue in raw for cue in ("replace", "instead of", "swap"))
    setting = _has_any(raw, SET_WORDS) or bool(re.search(r"\b(make|set|change|increase|decrease)\b.*\b(to|at|as)\b", raw))
    if replacing:
        if len(mentions) != 2:
            return _clarify(cart, "Which current item should I replace, and what should replace it?")
        old, new = mentions[0][2], mentions[1][2]
        if not new.get("available", False):
            return _clarify(cart, f"{new['name']} is currently unavailable. Please choose another menu item.")
        existing = next((line for line in cart if line["id"] == old["id"]), None)
        if not existing:
            return _clarify(cart, f"{old['name']} is not in your basket. Which item should I replace?")
        quantity = existing["qty"]
        updated = [line for line in cart if line["id"] != old["id"]]
        target = next((line for line in updated if line["id"] == new["id"]), None)
        if target:
            target["qty"] = min(20, target["qty"] + quantity)
        else:
            updated.append({"id": new["id"], "qty": quantity})
        updated = validate_cart(updated)
        return updated, _say(updated, [f"replaced {old['name']} with {new['name']}"])

    if not mentions:
        # Generic dishes are intentionally clarified because several catalog
        # variants may match and the parser must not guess a menu item.
        generic = next((kind for kind in ("biryani", "naan", "lassi", "rice") if re.search(r"(?<!\w)" + kind + r"s?(?!\w)", raw)), None)
        if generic and (_has_any(raw, ADD_WORDS) or removing or _has_any(raw, ("maybe", "perhaps")) or has_count):
            return _clarify(cart, f"Which {generic} do you mean: {', '.join(_generic_options(generic))}?")
        if _has_any(raw, ADD_WORDS) or has_count:
            return _clarify(cart, "I couldn't confidently match that to a menu item. Please use the item name shown in the menu.")
        return None

    if _has_unmatched_list_clause(raw):
        return _clarify(cart, "I couldn't match every item in that list. Please repeat each full menu name.")

    quantities = [_quantity_near(raw, start, end) for start, end, _, _ in mentions]
    shared = re.search(r"(" + NUMBER_PATTERN + r")\s+(?:of\s+)?each\b", raw, re.I)
    if shared and len(mentions) > 1:
        shared_quantity = _qty(shared.group(1))
        quantities = [(shared_quantity, True) if not explicit else (quantity, explicit) for quantity, explicit in quantities]
    spoken_counts = _quantities_in(raw)
    if not setting and len(spoken_counts) > len(mentions):
        return _clarify(cart, "I couldn't match every quantity to a menu item. Please repeat the full item names and quantities.")
    if setting and len(mentions) == 1:
        start, end, _, _ = mentions[0]
        after = raw[end:]
        update_quantity = re.search(r"\b(?:to|at|as)\s+(" + NUMBER_PATTERN + r")", after, re.I)
        if update_quantity:
            quantities[0] = (_qty(update_quantity.group(1)), True)
    has_add_intent = _has_any(raw, ADD_WORDS) or all(explicit for _, explicit in quantities)
    if not removing and not setting and not has_add_intent:
        names = ", ".join(dict.fromkeys(item[2]["name"] for item in mentions))
        return _clarify(cart, f"Would you like me to add {names}?")
    if removing and len(mentions) > 1:
        # Multiple explicit removals can be applied independently.
        pass

    updated = [dict(item, unit_notes=[list(notes) for notes in item.get("unit_notes", [])]) for item in cart]
    changes = []
    for (start, end, menu_item, _alias), (quantity, explicit) in zip(mentions, quantities):
        current = next((line for line in updated if line["id"] == menu_item["id"]), None)
        if not menu_item.get("available", False) and not removing and (not setting or current is None or quantity > current["qty"]):
            return _clarify(cart, f"{menu_item['name']} is currently unavailable. Please choose another menu item.")
        all_requested = _has_any(raw[max(0, start - 20):end + 20], ALL_WORDS)
        if removing:
            if current is None:
                return _clarify(cart, f"{menu_item['name']} is not in your basket yet.")
            if all_requested:
                updated.remove(current)
                changes.append(f"removed {menu_item['name']}")
            else:
                amount = quantity if explicit else 1
                current["qty"] = max(0, current["qty"] - amount)
                if current["qty"] == 0:
                    updated.remove(current)
                changes.append(f"removed {amount} {menu_item['name']}")
        elif setting:
            if not explicit or current is None:
                return _clarify(cart, f"What quantity of {menu_item['name']} should I set?")
            current["qty"] = quantity
            changes.append(f"set {menu_item['name']} to {quantity}")
        else:
            if quantity < 1 or quantity > 20:
                return _clarify(cart, f"How many {menu_item['name']} would you like? Please choose 1 to 20.")
            if current:
                if current["qty"] + quantity > 20:
                    return _clarify(cart, f"You can have up to 20 {menu_item['name']} in the basket.")
                current["qty"] += quantity
                while len(current.get("unit_notes", [])) < current["qty"]:
                    current.setdefault("unit_notes", []).append([])
            else:
                updated.append({"id": menu_item["id"], "qty": quantity})
            changes.append(f"added {quantity} {menu_item['name']}")

    updated = validate_cart(updated)
    return updated, _say(updated, changes)
