"""Fixtures SINT�TICAS: n�o representam cartas, torneios ou pre�os reais."""
import copy
import unittest
from app.domain import APIError, allocate, compare, import_text, legal_print, normalize_items, validate_deck


def synthetic_catalog():
    playables = {
        "test:a": dict(id="test:a", name="Synthetic Basic", category="pokemon", isBasic=True, copyLimit=4, copyLimitKey="test:basic", rulesText="TEST ONLY", equivalenceNote="Equival�ncia sint�tica de teste."),
        "test:b": dict(id="test:b", name="Synthetic Basic", category="pokemon", isBasic=True, copyLimit=4, copyLimitKey="test:basic", rulesText="TEST DIFFERENT EFFECT", equivalenceNote=None),
        "test:e": dict(id="test:e", name="Synthetic Energy", category="energy", isBasic=False, copyLimit=None, copyLimitKey="test:energy", rulesText="TEST ONLY", equivalenceNote=None),
    }
    prints = {}
    for key, pid, number in (("test:p1", "test:a", "1"), ("test:p2", "test:a", "2"), ("test:p3", "test:b", "3"), ("test:pe", "test:e", "4")):
        prints[key] = dict(id=key, playableId=pid, name=playables[pid]["name"], setCode="TST", setName="SYNTHETIC TEST SET", number=number, language="en", finish="normal", regulationMark="H", sourceUrl="https://example.invalid/fixture", verifiedAt="2026-01-01", legality=dict(status="legal", formatId="standard-br", asOf="2026-01-01", sourceUrl="https://example.invalid/rules"))
    return playables, prints, {"standard-br": dict(id="standard-br", name="SYNTHETIC TEST FORMAT")}


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.playables, self.prints, self.formats = synthetic_catalog()
        self.items = [dict(playableId="test:a", quantity=4)]
        self.collection = [dict(id="lot:1", printId="test:p1", quantity=3, condition="unspecified")]
        self.quotes = [dict(id="test:q", printId="test:p1", amountCents=800, quotedAt="2026-01-01T00:00:00+00:00", provider="SYNTHETIC TEST PRICE", sourceUrl=None, condition="unspecified", manual=True)]

    def comparison(self, items=None, collection=None, reserved=None, quotes=None):
        return compare(self.items if items is None else items, self.collection if collection is None else collection, {} if reserved is None else reserved, self.quotes if quotes is None else quotes, self.playables, self.prints, "standard-br")

    def test_four_required_three_owned_two_reserved(self):
        preserved, dismantled = self.comparison(reserved={"lot:1": 2}), self.comparison()
        self.assertEqual((preserved["rows"][0]["missing"], preserved["summary"]["knownCostCents"]), (3, 2400))
        self.assertEqual((dismantled["rows"][0]["missing"], dismantled["summary"]["knownCostCents"]), (1, 800))

    def test_equivalent_variants_not_same_name_different_effect(self):
        collection = self.collection + [dict(id="lot:2", printId="test:p2", quantity=1, condition="good"), dict(id="lot:3", printId="test:p3", quantity=4, condition="good")]
        row = self.comparison(collection=collection)["rows"][0]
        self.assertEqual((row["owned"], row["missing"]), (4, 0))
        self.assertTrue(row["equivalenceNotes"])

    def test_missing_quote_is_not_zero(self):
        result = self.comparison(quotes=[])
        self.assertIsNone(result["rows"][0]["unitPriceCents"])
        self.assertIsNone(result["rows"][0]["subtotalCents"])
        self.assertEqual(result["summary"]["unpricedCopies"], 1)
        self.assertEqual(result["summary"]["knownCostCents"], 0)
        self.assertFalse(result["summary"]["complete"])

    def test_latest_quote_then_cheapest_equivalent(self):
        quotes = self.quotes + [dict(self.quotes[0], id="test:q2", amountCents=900, quotedAt="2026-02-01T00:00:00+00:00"), dict(self.quotes[0], id="test:q3", printId="test:p2", amountCents=850)]
        row = self.comparison(quotes=quotes)["rows"][0]
        self.assertEqual((row["unitPriceCents"], row["priceSource"]["printId"]), (850, "test:p2"))

    def test_allocation_complete_deterministic_and_pure(self):
        before = copy.deepcopy(self.collection)
        result = allocate([dict(playableId="test:a", quantity=2)], self.collection, {}, self.prints, "standard-br")
        self.assertEqual(result, [dict(collectionItemId="lot:1", quantity=2)])
        with self.assertRaises(APIError) as caught:
            allocate(self.items, self.collection, {}, self.prints, "standard-br")
        self.assertEqual(caught.exception.code, "INSUFFICIENT_COLLECTION")
        self.assertEqual(self.collection, before)

    def test_unknown_legality_never_grants_playability(self):
        self.prints["test:p1"]["legality"]["status"] = "unknown"
        row = self.comparison()["rows"][0]
        self.assertEqual((row["owned"], row["excludedOwned"], row["missing"]), (0, 3, 4))
        self.assertIsNone(row["unitPriceCents"])
        card = copy.deepcopy(self.prints["test:p2"])
        card["legality"].pop("sourceUrl")
        self.assertFalse(legal_print(card, "standard-br"))
        card["legality"]["sourceUrl"] = "https://example.invalid/test"
        card["legality"]["asOf"] = "2999-01-01"
        self.assertFalse(legal_print(card, "standard-br"))

    def test_sixty_copy_limits_basic_requirement_and_energy_exception(self):
        valid = self.items + [dict(playableId="test:e", quantity=56)]
        self.assertTrue(validate_deck(valid, self.playables, self.prints, self.formats)["valid"])
        too_many = [dict(playableId="test:a", quantity=3), dict(playableId="test:b", quantity=2), dict(playableId="test:e", quantity=55)]
        self.assertIn("COPY_LIMIT", [e["code"] for e in validate_deck(too_many, self.playables, self.prints, self.formats)["errors"]])
        self.assertIn("BASIC_POKEMON_REQUIRED", [e["code"] for e in validate_deck([dict(playableId="test:e", quantity=60)], self.playables, self.prints, self.formats)["errors"]])
        self.playables["test:a"].pop("copyLimit")
        self.assertIn("COPY_RULE_UNKNOWN", [e["code"] for e in validate_deck(valid, self.playables, self.prints, self.formats)["errors"]])

    def test_import_text_explicit_id_ambiguity_and_line_errors(self):
        result = import_text("Pok�mon: 4\n4 Synthetic Basic TST 1\nEnergy: 56\n56 test:pe\nTotal: 60", self.playables, self.prints, self.formats)
        self.assertEqual(result["errors"], [])
        self.assertTrue(result["validation"]["valid"])
        self.prints["test:duplicate"] = dict(self.prints["test:p1"], id="test:duplicate", finish="reverse")
        result = import_text("4 Synthetic Basic TST 1\n1 NOT FOUND\ninvalid", self.playables, self.prints, self.formats)
        self.assertEqual([e["code"] for e in result["errors"]], ["AMBIGUOUS_CARD", "UNRESOLVED_CARD", "INVALID_LINE"])
        self.assertEqual([e["line"] for e in result["errors"]], [1, 2, 3])
        self.assertFalse(result["validation"]["valid"])

    def test_malformed_quantities_and_mismatched_print(self):
        for quantity in (True, -1, 0, 1.5, "4"):
            with self.assertRaises(APIError):
                normalize_items([dict(playableId="test:a", quantity=quantity)], self.playables, self.prints)
        with self.assertRaises(APIError) as caught:
            normalize_items([dict(playableId="test:a", quantity=1, preferredPrintId="test:p3")], self.playables, self.prints)
        self.assertEqual(caught.exception.code, "PRINT_MISMATCH")

    def test_size_59_61_and_pending_legality_block_publication(self):
        for energy in (55, 57):
            result = validate_deck(self.items + [dict(playableId="test:e", quantity=energy)], self.playables, self.prints, self.formats)
            self.assertIn("DECK_SIZE", [e["code"] for e in result["errors"]])
        self.prints["test:p1"]["legality"]["status"] = "unknown"
        self.prints["test:p2"]["legality"]["status"] = "unknown"
        result = validate_deck(self.items + [dict(playableId="test:e", quantity=56)], self.playables, self.prints, self.formats)
        self.assertIn("LEGALITY_UNVERIFIED", [e["code"] for e in result["errors"]])

    def test_basic_flag_requires_pokemon_category(self):
        self.playables["test:e"]["isBasic"] = True
        result = validate_deck([dict(playableId="test:e", quantity=60)], self.playables, self.prints, self.formats)
        self.assertIn("BASIC_POKEMON_REQUIRED", [e["code"] for e in result["errors"]])

    def test_configured_shared_special_limit_and_unverified_rule(self):
        rule = dict(key="synthetic-special", limit=1, sourceUrl="https://example.invalid/TEST-ONLY")
        self.playables["test:a"]["specialRules"] = [rule]
        self.playables["test:b"]["specialRules"] = [rule]
        items = [dict(playableId="test:a", quantity=1), dict(playableId="test:b", quantity=1), dict(playableId="test:e", quantity=58)]
        result = validate_deck(items, self.playables, self.prints, self.formats)
        error = next(e for e in result["errors"] if e["code"] == "SPECIAL_RULE_LIMIT")
        self.assertEqual((error["quantity"], error["limit"]), (2, 1))
        self.playables["test:a"]["specialRules"] = [dict(key="unverified", limit=1)]
        self.assertIn("SPECIAL_RULE_PENDING", [e["code"] for e in validate_deck(items, self.playables, self.prints, self.formats)["errors"]])

