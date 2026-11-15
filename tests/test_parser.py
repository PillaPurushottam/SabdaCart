import asyncio
import importlib
import unittest
from unittest.mock import patch

from backend.business import MENU
from backend.parser import parse_order


def quantities(cart):
    return {item["id"]: item["qty"] for item in cart}


class DeterministicParserTests(unittest.TestCase):
    def test_chat_updates_basket_without_calling_an_llm(self):
        main = importlib.import_module("backend.main")
        request = main.ChatRequest(message="2 Butter Chicken", conversation_id="parser-test", language_mode="hinglish", cart=[])
        with patch.object(main, "load_conversation", return_value=([], [])), \
             patch.object(main, "save_conversation"), \
             patch.object(main, "create_router", side_effect=AssertionError("LLM must not be called")):
            result = asyncio.run(main.chat(request))
        self.assertEqual(result["provider"], "deterministic-parser")
        self.assertEqual(quantities(result["order"]["items"]), {"butter-chicken": 2})

    def test_telugu_script_menu_name_and_natural_phrase(self):
        cart, reply = parse_order("I want a plate of \u0c06\u0c02\u0c27\u0c4d\u0c30 \u0c2a\u0c46\u0c2a\u0c4d\u0c2a\u0c30\u0c4d \u0c1a\u0c3f\u0c15\u0c46\u0c28\u0c4d", [])
        self.assertEqual(quantities(cart), {"pepper-chicken": 1})
        self.assertIn("₹319", reply)

    def test_bare_quantity_led_order_from_screenshot(self):
        cart, _ = parse_order("2 Butter Chicken", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})

    def test_quantity_with_articles_and_quantity_after_item(self):
        cart, _ = parse_order("Add 2 of the Butter Chicken", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})
        cart, _ = parse_order("Butter Chicken qty 3", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 3})

    def test_speech_spelling_variation_and_quantity_after_name(self):
        cart, _ = parse_order("Butter Chiken 2", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})

    def test_plate_quantity_phrase(self):
        cart, _ = parse_order("I want two plates of Andhra Pepper Chicken", [])
        self.assertEqual(quantities(cart), {"pepper-chicken": 2})

    def test_tenglish_repeated_mentions_add_each_quantity(self):
        cart, _ = parse_order("Rendu Butter Chicken and naku oka Butter Chicken kavali", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 3})

    def test_hinglish_romanized_quantity(self):
        cart, _ = parse_order("Mujhe do Butter Chicken chahiye", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})

    def test_multiple_english_items_and_plural_names(self):
        cart, _ = parse_order("Add 2 Paneer Tikkas and 1 Mango Lassi", [])
        self.assertEqual(quantities(cart), {"paneer-tikka": 2, "mango-lassi": 1})

    def test_shared_quantity_applies_to_each_requested_item(self):
        cart, _ = parse_order("Add 2 each Paneer Tikka and Mango Lassi", [])
        self.assertEqual(quantities(cart), {"paneer-tikka": 2, "mango-lassi": 2})

    def test_unmatched_item_prevents_partial_basket_update(self):
        cart, reply = parse_order("Add 2 Paneer Tikka and 1 Coke", [])
        self.assertEqual(cart, [])
        self.assertIn("couldn't match", reply)

    def test_unrecognized_list_item_prevents_partial_update(self):
        cart, reply = parse_order("Add Paneer Tikka and fries", [])
        self.assertEqual(cart, [])
        self.assertIn("couldn't match every item", reply)

    def test_hindi_script_menu_names_and_numbers(self):
        utterance = "\u0926\u094b \u092c\u091f\u0930 \u091a\u093f\u0915\u0928 \u0914\u0930 \u090f\u0915 \u092a\u0928\u0940\u0930 \u091f\u093f\u0915\u094d\u0915\u093e \u091c\u094b\u0921\u093c\u094b"
        cart, _ = parse_order(utterance, [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2, "paneer-tikka": 1})

    def test_hindi_common_chicken_biryani_shorthand(self):
        cart, _ = parse_order("\u0926\u094b \u091a\u093f\u0915\u0928 \u092c\u093f\u0930\u092f\u093e\u0928\u0940", [])
        self.assertEqual(quantities(cart), {"dum-biryani": 2})

    def test_telugu_script_number_word(self):
        utterance = "\u0c30\u0c46\u0c02\u0c21\u0c41 Butter Chicken \u0c15\u0c3e\u0c35\u0c3e\u0c32\u0c3f"
        cart, _ = parse_order(utterance, [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})

    def test_native_telugu_menu_label_and_quantity(self):
        butter_chicken = next(item for item in MENU if item["id"] == "butter-chicken")
        utterance = "\u0c30\u0c46\u0c02\u0c21\u0c41 " + butter_chicken["name_te"] + " \u0c15\u0c3e\u0c35\u0c3e\u0c32\u0c3f"
        cart, _ = parse_order(utterance, [])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})

    def test_telugu_stt_spelling_variant_matches_catalog_menu_name(self):
        utterance = "\u0c28\u0c3e\u0c15\u0c41 \u0c2a\u0c28\u0c4d\u0c28\u0c40\u0c30\u0c4d \u0c1f\u0c3f\u0c15\u0c4d\u0c15\u0c3e \u0c15\u0c3e\u0c35\u0c3e\u0c32\u0c3f"
        cart, _ = parse_order(utterance, [])
        self.assertEqual(quantities(cart), {"paneer-tikka": 1})

    def test_followup_set_more_and_remove_that(self):
        cart, _ = parse_order("Add two Butter Chicken", [])
        history = [{"role": "user", "content": "Add two Butter Chicken"}]
        cart, _ = parse_order("Change quantity to three", cart, history)
        self.assertEqual(quantities(cart), {"butter-chicken": 3})
        cart, _ = parse_order("Make that two", cart, history)
        self.assertEqual(quantities(cart), {"butter-chicken": 2})
        cart, _ = parse_order("Add one more", cart, history)
        self.assertEqual(quantities(cart), {"butter-chicken": 3})
        cart, _ = parse_order("Remove that", cart, history)
        self.assertEqual(quantities(cart), {})

    def test_named_quantity_change(self):
        cart, _ = parse_order("Add one Butter Chicken", [])
        cart, _ = parse_order("Change Butter Chicken to three", cart)
        self.assertEqual(quantities(cart), {"butter-chicken": 3})

    def test_remove_all_and_remove_one(self):
        cart, _ = parse_order("Remove one Butter Chicken", [{"id": "butter-chicken", "qty": 3}])
        self.assertEqual(quantities(cart), {"butter-chicken": 2})
        cart, _ = parse_order("Remove all Butter Chicken", cart)
        self.assertEqual(quantities(cart), {})

    def test_generic_followup_resolves_only_when_basket_has_one_matching_item(self):
        cart, _ = parse_order("Remove one naan", [{"id": "butter-naan", "qty": 2}])
        self.assertEqual(quantities(cart), {"butter-naan": 1})
        cart = [{"id": "butter-naan", "qty": 2}, {"id": "garlic-naan", "qty": 1}]
        updated, reply = parse_order("Remove one naan", cart)
        self.assertEqual(quantities(updated), quantities(cart))
        self.assertIn("Which basket item", reply)

    def test_generic_item_does_not_partially_modify_a_mixed_order(self):
        cart, reply = parse_order("Add two Paneer Tikka and one naan", [])
        self.assertEqual(cart, [])
        self.assertIn("Which naan", reply)

    def test_negation_question_and_uncertain_intent_are_safe(self):
        self.assertIsNone(parse_order("I don't want Chicken Dum Biryani", []))
        self.assertIsNone(parse_order("Do you have Paneer Tikka?", []))
        self.assertIsNone(parse_order("Is Butter Chicken spicy?", []))
        cart, reply = parse_order("Maybe add Butter Chicken", [])
        self.assertEqual(cart, [])
        self.assertIn("Would you like me to add", reply)

    def test_question_form_order_is_still_a_clear_add(self):
        cart, _ = parse_order("Can I get Butter Chicken?", [])
        self.assertEqual(quantities(cart), {"butter-chicken": 1})

    def test_menu_mention_alone_requests_confirmation(self):
        cart, reply = parse_order("Butter Chicken", [])
        self.assertEqual(cart, [])
        self.assertIn("Would you like me to add", reply)

    def test_ambiguous_followup_asks_instead_of_guessing(self):
        cart = [{"id": "butter-chicken", "qty": 1}, {"id": "mango-lassi", "qty": 1}]
        updated, reply = parse_order("Make it two", cart)
        self.assertEqual(quantities(updated), quantities(cart))
        self.assertIn("Which basket item", reply)


if __name__ == "__main__":
    unittest.main()
