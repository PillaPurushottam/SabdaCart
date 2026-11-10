"""Deterministic menu, basket validation, and promotion calculations."""
import json
import os
from typing import Any

MENU = [
    {"id": "dum-biryani", "name": "Chicken Dum Biryani", "name_te": "చికెన్ దమ్ బిర్యానీ", "name_hi": "चिकन दम बिरयानी", "price": 289, "category": "Mains", "available": True, "description": "Aromatic basmati, dum cooked", "vegetarian": False},
    {"id": "paneer-tikka", "name": "Paneer Tikka", "name_te": "పనీర్ టిక్కా", "name_hi": "पनीर टिक्का", "price": 249, "category": "Mains", "available": True, "description": "Chargrilled paneer with mint yoghurt", "vegetarian": True},
    {"id": "pepper-chicken", "name": "Andhra Pepper Chicken", "name_te": "ఆంధ్ర పెప్పర్ చికెన్", "name_hi": "आंध्र पेपर चिकन", "price": 319, "category": "Mains", "available": True, "description": "Local spices, curry leaf", "vegetarian": False},
    {"id": "butter-naan", "name": "Butter Naan", "name_te": "బట్టర్ నాన్", "name_hi": "बटर नान", "price": 59, "category": "Sides", "available": True, "description": "Freshly baked, brushed with butter", "vegetarian": True},
    {"id": "gulab-jamun", "name": "Gulab Jamun", "name_te": "గులాబ్ జామూన్", "name_hi": "गुलाब जामुन", "price": 99, "category": "Desserts", "available": True, "description": "Warm cardamom syrup", "vegetarian": True},
    {"id": "mango-lassi", "name": "Mango Lassi", "name_te": "మ్యాంగో లస్సీ", "name_hi": "मैंगो लस्सी", "price": 119, "category": "Beverages", "available": True, "description": "Alphonso mango, chilled", "vegetarian": True},
    {"id": "veg-dum-biryani", "name": "Veg Dum Biryani", "name_te": "వెజ్ దమ్ బిర్యానీ", "name_hi": "वेज दम बिरयानी", "price": 229, "category": "Mains", "available": True, "description": "Basmati rice, garden vegetables and dum spices", "vegetarian": True},
    {"id": "mutton-biryani", "name": "Mutton Dum Biryani", "name_te": "మటన్ దమ్ బిర్యానీ", "name_hi": "मटन दम बिरयानी", "price": 369, "category": "Mains", "available": True, "description": "Slow-cooked mutton with fragrant basmati", "vegetarian": False},
    {"id": "egg-biryani", "name": "Egg Biryani", "name_te": "ఎగ్ బిర్యానీ", "name_hi": "एग बिरयानी", "price": 219, "category": "Mains", "available": True, "description": "Spiced basmati rice with boiled eggs", "vegetarian": False},
    {"id": "veg-pulao", "name": "Vegetable Pulao", "name_te": "వెజిటబుల్ పులావ్", "name_hi": "वेजिटेबल पुलाव", "price": 199, "category": "Mains", "available": True, "description": "Basmati rice with seasonal vegetables", "vegetarian": True},
    {"id": "paneer-butter-masala", "name": "Paneer Butter Masala", "name_te": "పనీర్ బటర్ మసాలా", "name_hi": "पनीर बटर मसाला", "price": 279, "category": "Mains", "available": True, "description": "Paneer in a creamy tomato and butter gravy", "vegetarian": True},
    {"id": "butter-chicken", "name": "Butter Chicken", "name_te": "బటర్ చికెన్", "name_hi": "बटर चिकन", "price": 329, "category": "Mains", "available": True, "description": "Tandoori chicken in a rich tomato gravy", "vegetarian": False},
    {"id": "fish-curry", "name": "Andhra Fish Curry", "name_te": "ఆంధ్ర చేపల కూర", "name_hi": "आंध्रा फिश करी", "price": 339, "category": "Mains", "available": True, "description": "Coastal fish curry with tamarind and spices", "vegetarian": False},
    {"id": "prawn-masala", "name": "Prawn Masala", "name_te": "రొయ్యల మసాలా", "name_hi": "झींगा मसाला", "price": 359, "category": "Mains", "available": True, "description": "Prawns tossed in a bold Andhra masala", "vegetarian": False},
    {"id": "chicken-tikka", "name": "Chicken Tikka", "name_te": "చికెన్ టిక్కా", "name_hi": "चिकन टिक्का", "price": 289, "category": "Starters", "available": True, "description": "Chargrilled chicken with tandoori spices", "vegetarian": False},
    {"id": "chicken-65", "name": "Chicken 65", "name_te": "చికెన్ 65", "name_hi": "चिकन 65", "price": 259, "category": "Starters", "available": True, "description": "Crisp Andhra-style chicken with curry leaves", "vegetarian": False},
    {"id": "gobi-manchurian", "name": "Gobi Manchurian", "name_te": "గోబీ మంచూరియన్", "name_hi": "गोभी मंचूरियन", "price": 199, "category": "Starters", "available": True, "description": "Crispy cauliflower in a tangy Indo-Chinese sauce", "vegetarian": True},
    {"id": "veg-samosa", "name": "Vegetable Samosa", "name_te": "కూరగాయల సమోసా", "name_hi": "वेज समोसा", "price": 79, "category": "Starters", "available": True, "description": "Golden pastry filled with spiced potato", "vegetarian": True},
    {"id": "onion-pakoda", "name": "Onion Pakoda", "name_te": "ఉల్లిపాయ పకోడీ", "name_hi": "प्याज पकौड़ा", "price": 129, "category": "Starters", "available": True, "description": "Crispy onion fritters with house spices", "vegetarian": True},
    {"id": "tandoori-roti", "name": "Tandoori Roti", "name_te": "తందూరీ రోటీ", "name_hi": "तंदूरी रोटी", "price": 39, "category": "Sides", "available": True, "description": "Whole-wheat flatbread from the tandoor", "vegetarian": True},
    {"id": "garlic-naan", "name": "Garlic Naan", "name_te": "గార్లిక్ నాన్", "name_hi": "गार्लिक नान", "price": 69, "category": "Sides", "available": True, "description": "Soft naan topped with garlic and herbs", "vegetarian": True},
    {"id": "jeera-rice", "name": "Jeera Rice", "name_te": "జీరా రైస్", "name_hi": "जीरा राइस", "price": 149, "category": "Sides", "available": True, "description": "Steamed basmati tossed with toasted cumin", "vegetarian": True},
    {"id": "dal-tadka", "name": "Dal Tadka", "name_te": "దాల్ తడ్కా", "name_hi": "दाल तड़का", "price": 189, "category": "Sides", "available": True, "description": "Yellow lentils finished with a cumin tadka", "vegetarian": True},
    {"id": "curd-rice", "name": "Curd Rice", "name_te": "పెరుగు అన్నం", "name_hi": "दही चावल", "price": 129, "category": "Sides", "available": True, "description": "Cooling curd rice with a gentle tempering", "vegetarian": True},
    {"id": "plain-raita", "name": "Cucumber Raita", "name_te": "దోసకాయ రైతా", "name_hi": "खीरा रायता", "price": 79, "category": "Sides", "available": True, "description": "Yoghurt with cucumber and roasted cumin", "vegetarian": True},
    {"id": "masala-papad", "name": "Masala Papad", "name_te": "మసాలా పాపడ్", "name_hi": "मसाला पापड़", "price": 69, "category": "Sides", "available": True, "description": "Roasted papad topped with onion and tomato", "vegetarian": True},
    {"id": "rasmalai", "name": "Rasmalai", "name_te": "రసమలై", "name_hi": "रसमलाई", "price": 119, "category": "Desserts", "available": True, "description": "Soft cheese dumplings in saffron milk", "vegetarian": True},
    {"id": "double-ka-meetha", "name": "Double Ka Meetha", "name_te": "డబుల్ కా మీఠా", "name_hi": "डबल का मीठा", "price": 139, "category": "Desserts", "available": True, "description": "Hyderabadi bread pudding with nuts", "vegetarian": True},
    {"id": "sweet-lassi", "name": "Sweet Lassi", "name_te": "స్వీట్ లస్సీ", "name_hi": "मीठी लस्सी", "price": 99, "category": "Beverages", "available": True, "description": "Chilled yoghurt drink, lightly sweetened", "vegetarian": True},
    {"id": "filter-coffee", "name": "Filter Coffee", "name_te": "ఫిల్టర్ కాఫీ", "name_hi": "फ़िल्टर कॉफ़ी", "price": 69, "category": "Beverages", "available": True, "description": "South Indian filter coffee with milk", "vegetarian": True},
]

DEFAULT_PROMOTIONS = [
    {"id": "save-75", "type": "fixed", "threshold": 699, "value": 75, "label": "₹75 off"},
    {"id": "save-150", "type": "fixed", "threshold": 999, "value": 150, "label": "₹150 off"},
]


def get_promotions() -> list[dict[str, Any]]:
    raw = os.getenv("PROMOTIONS_JSON", "").strip()
    if not raw:
        return DEFAULT_PROMOTIONS
    try:
        data = json.loads(raw)
        valid = [p for p in data if p.get("type") in {"fixed", "percent", "free_item"} and int(p.get("threshold", 0)) > 0 and (p.get("type") == "free_item" or int(p.get("value", 0)) >= 0)]
        menu_ids = {item["id"] for item in MENU}
        valid = [p for p in valid if p.get("type") != "free_item" or p.get("item_id") in menu_ids]
        return sorted(valid, key=lambda p: int(p["threshold"])) or DEFAULT_PROMOTIONS
    except (ValueError, TypeError, json.JSONDecodeError):
        return DEFAULT_PROMOTIONS


def validate_cart(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    menu_by_id = {item["id"]: item for item in MENU}
    result = []
    for item in items:
        item_id = str(item.get("id", ""))
        menu_item = menu_by_id.get(item_id)
        if not menu_item or not menu_item["available"]:
            continue
        try:
            quantity = max(0, min(20, int(item.get("qty", item.get("quantity", 0)))))
        except (TypeError, ValueError):
            continue
        if not quantity:
            continue
        notes = item.get("notes") or []
        if not isinstance(notes, list):
            notes = [str(notes)]
        notes = [str(note).strip()[:160] for note in notes if str(note).strip()][:12]
        unit_notes = item.get("unit_notes") or []
        if not isinstance(unit_notes, list):
            unit_notes = []
        clean_unit_notes = []
        for unit in range(quantity):
            unit_entry = unit_notes[unit] if unit < len(unit_notes) and isinstance(unit_notes[unit], list) else []
            clean_unit_notes.append([str(note).strip()[:160] for note in unit_entry if str(note).strip()][:12])
        result.append({"id": item_id, "qty": quantity, "notes": notes, "unit_notes": clean_unit_notes})
    # Collapse duplicate item IDs without losing per-unit notes.
    collapsed: dict[str, dict[str, Any]] = {}
    for item in result:
        if item["id"] not in collapsed:
            collapsed[item["id"]] = item
        else:
            current = collapsed[item["id"]]
            room = max(0, 20 - current["qty"])
            current["qty"] += min(room, item["qty"])
            current["notes"] = list(dict.fromkeys(current["notes"] + item["notes"]))[:12]
            current["unit_notes"].extend(item["unit_notes"][:room])
    return list(collapsed.values())


def calculate_order_total(items: list[dict[str, Any]]) -> dict[str, Any]:
    cart = validate_cart(items)
    prices = {item["id"]: item["price"] for item in MENU}
    subtotal = sum(prices[item["id"]] * item["qty"] for item in cart)
    eligible = [p for p in get_promotions() if subtotal >= int(p["threshold"])]
    promotion = eligible[-1] if eligible else None
    free_items = []
    if promotion and promotion["type"] == "fixed":
        discount = min(subtotal, int(promotion["value"]))
    elif promotion and promotion["type"] == "percent":
        discount = min(subtotal, int(round(subtotal * int(promotion["value"]) / 100)))
        if promotion.get("max_discount") is not None:
            discount = min(discount, int(promotion["max_discount"]))
    elif promotion and promotion["type"] == "free_item":
        discount = 0
        free_item = next(x for x in MENU if x["id"] == promotion["item_id"])
        free_items = [{"id": free_item["id"], "name": free_item["name"], "qty": int(promotion.get("quantity", 1)), "price": 0, "promotion_note": promotion.get("label", "Free with promotion") }]
    else:
        discount = 0
    next_promotion = next((p for p in get_promotions() if subtotal < int(p["threshold"])), None)
    return {
        "items": [{**item, "name": next(x["name"] for x in MENU if x["id"] == item["id"]), "name_te": next(x["name_te"] for x in MENU if x["id"] == item["id"]), "price": prices[item["id"]]} for item in cart],
        "subtotal": subtotal,
        "discount": discount,
        "promotion": promotion,
        "free_items": free_items,
        "next_promotion": next_promotion,
        "amount_to_next": max(0, int(next_promotion["threshold"]) - subtotal) if next_promotion else 0,
        "tax": 0,
        "total": subtotal - discount,
    }
