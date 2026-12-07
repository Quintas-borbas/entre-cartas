"""Test the importer with synthetic fixtures and verify the real D012 examples."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts.import_decks import main, normalize_json, normalize_text




def synthetic_catalog():
    """Names, IDs and evidence URLs below are deliberately synthetic test data."""
    identities = [
        {"id": "test:one", "name": "Test Creature", "category": "pokemon", "copyLimit": 4, "copyLimitKey": "test:same-name"},
        {"id": "test:other-effect", "name": "Test Creature", "category": "pokemon", "copyLimit": 4, "copyLimitKey": "test:same-name"},
        {"id": "test:energy", "name": "Test Basic Energy", "category": "energy", "copyLimit": None, "copyLimitKey": "test:energy"},
    ]
    prints = []
    for identity, number in (("test:one", "1"), ("test:other-effect", "2"), ("test:energy", "3")):
        prints.append({"id": f"test:print:{number}", "playableId": identity,
                       "name": identities[len(prints)]["name"], "setCode": "TST", "number": number,
                       "language": "en", "finish": "normal", "regulationMark": "H",
                       "legality": {"status": "legal", "formatId": "standard-br", "asOf": "2026-11-29",
                                    "sourceUrl": "https://example.invalid/test-rule", "reason": "Synthetic test fixture only"}})
    return {"schemaVersion": 1, "playableCards": identities, "cardPrints": prints}


class DeckImportTests(unittest.TestCase):
    def setUp(self):
        self.catalog = synthetic_catalog()
        self.text = "Pok�mon: 4\n4 Test Creature TST 1\nEnergy: 56\n56 Test Basic Energy TST 3\nTotal Cards: 60\n"

    @staticmethod
    def codes(result):
        return {error["code"] for error in result["errors"]}

    def test_text_normalizes_without_claiming_publication(self):
        result = normalize_text(self.text, self.catalog)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["deck"]["items"][0], {"playableId": "test:one", "quantity": 4, "preferredPrintId": "test:print:1"})
        self.assertEqual(result["validation"]["totalCards"], 60)
        self.assertEqual(result["validation"]["legalityStatus"], "catalog-evidence-only")
        self.assertFalse(result["validation"]["publicationApproved"])

    def test_explicit_id_comments_and_duplicate_rows(self):
        result = normalize_text("# Synthetic test\n2 test:print:1\n2 test:print:1\n// comment\n56 test:print:3", self.catalog)
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["deck"]["items"]), 2)
        self.assertEqual(result["deck"]["items"][0]["quantity"], 4)

    def test_case_and_whitespace_only_no_translation_or_alias(self):
        result = normalize_text("4 test   creature tst 1\n56 TEST BASIC ENERGY tst 3", self.catalog)
        self.assertEqual(result["errors"], [])
        bad = normalize_text(self.text.replace("TST 1", "OTHER 1"), self.catalog)
        self.assertIn("UNRESOLVED_CARD", self.codes(bad))

    def test_all_unresolved_lines_have_locations(self):
        result = normalize_text("4 Test Creature\n2 test:missing\ngarbage\n4 Wrong TST 1", self.catalog)
        self.assertFalse(result["validation"]["mappingValid"])
        self.assertEqual(sorted(error["line"] for error in result["errors"] if "line" in error), [1, 2, 3, 4])
        self.assertEqual(result["deck"]["items"], [])

    def test_ambiguous_print_never_chooses_finish_or_language(self):
        duplicate = deepcopy(self.catalog["cardPrints"][0])
        duplicate.update(id="test:print:foil", finish="foil")
        self.catalog["cardPrints"].append(duplicate)
        result = normalize_text(self.text, self.catalog)
        error = next(error for error in result["errors"] if error["code"] == "AMBIGUOUS_PRINT")
        self.assertEqual(error["candidates"], ["test:print:1", "test:print:foil"])
        self.assertEqual(normalize_text("4 test:print:1\n56 test:print:3", self.catalog)["errors"], [])

    def test_json_metadata_preserved_and_input_not_mutated(self):
        payload = {"id": "test:deck", "name": "Synthetic test deck", "origin": "tournament", "author": "Synthetic fixture author",
                   "archetype": "Synthetic only", "formatId": "standard-br", "visibility": "public",
                   "sourceUrl": "https://example.invalid/synthetic-list", "notes": "NOT a real event",
                   "tournament": {"name": "Synthetic test event", "date": "2026-11-29", "placement": 1, "url": "https://example.invalid/synthetic-event"},
                   "extraProvenance": {"synthetic": True},
                   "items": [{"playableId": "test:one", "preferredPrintId": "test:print:1", "quantity": 4},
                             {"playableId": "test:energy", "quantity": 56}]}
        original = deepcopy(payload)
        result = normalize_json(payload, self.catalog)
        self.assertEqual(result["errors"], [])
        for key in payload.keys() - {"items"}:
            self.assertEqual(result["deck"][key], payload[key])
        self.assertEqual(payload, original)
        self.assertIsNone(result["deck"]["items"][1]["preferredPrintId"])

    def test_same_name_different_effects_not_merged_but_share_copy_limit(self):
        result = normalize_text("3 test:print:1\n2 test:print:2\n55 test:print:3", self.catalog)
        self.assertEqual(len(result["deck"]["items"]), 3)
        error = next(error for error in result["errors"] if error["code"] == "COPY_LIMIT")
        self.assertEqual(error["actual"], 5)

    def test_identity_mismatch_rejected(self):
        result = normalize_json({"items": [{"playableId": "test:other-effect", "preferredPrintId": "test:print:1", "quantity": 4}]}, self.catalog)
        self.assertIn("IDENTITY_MISMATCH", self.codes(result))
        self.assertEqual(result["deck"]["items"], [])

    def test_supplied_reference_mismatch_rejected(self):
        result = normalize_json({"items": [{"printId": "test:print:1", "name": "Not the name", "quantity": 4}]}, self.catalog)
        self.assertIn("REFERENCE_MISMATCH", self.codes(result))

    def test_conflicting_print_ids_rejected(self):
        result = normalize_json({"items": [{"printId": "test:print:1", "preferredPrintId": "test:print:2", "quantity": 4}]}, self.catalog)
        self.assertIn("REFERENCE_MISMATCH", self.codes(result))
        self.assertEqual(result["deck"]["items"], [])

    def test_tournament_invalid_date_and_placement_are_errors(self):
        metadata = {"origin": "tournament", "tournament": {"name": "Synthetic", "url": "https://example.invalid/test", "date": "20261129", "placement": True}}
        result = normalize_text(self.text, self.catalog, metadata)
        self.assertTrue({"INVALID_TOURNAMENT_DATE", "INVALID_TOURNAMENT"}.issubset(self.codes(result)))

    def test_json_unknown_identity_and_invalid_quantities(self):
        for value in (True, 0, -1, 1.5, "4", None):
            with self.subTest(value=value):
                result = normalize_json({"items": [{"playableId": "test:one", "quantity": value}]}, self.catalog)
                self.assertIn("INVALID_QUANTITY", self.codes(result))
        result = normalize_json({"items": [{"playableId": "test:missing", "quantity": 60}]}, self.catalog)
        self.assertIn("UNKNOWN_IDENTITY", self.codes(result))

    def test_deck_size_uses_resolved_rows_not_header(self):
        result = normalize_text("Pok�mon: 60\n4 test:print:1\nTotal Cards: 60", self.catalog)
        self.assertIn("DECK_SIZE", self.codes(result))
        self.assertEqual(result["validation"]["totalCards"], 4)

    def test_missing_or_unknown_legality_not_valid_by_mark(self):
        for legality in ({}, {"status": "unknown"}, {"status": "legal", "formatId": "standard-jp"}):
            with self.subTest(legality=legality):
                self.catalog["cardPrints"][0]["legality"] = legality
                result = normalize_text(self.text, self.catalog)
                self.assertIn("LEGALITY_PENDING", self.codes(result))
                self.assertEqual(result["validation"]["legalityStatus"], "unknown")

    def test_legal_without_source_or_date_is_pending(self):
        for key in ("sourceUrl", "asOf", "reason"):
            catalog = synthetic_catalog()
            del catalog["cardPrints"][0]["legality"][key]
            self.assertIn("LEGALITY_PENDING", self.codes(normalize_text(self.text, catalog)))

    def test_illegal_preferred_print_not_replaced_with_legal_alternative(self):
        self.catalog["cardPrints"][0]["legality"]["status"] = "illegal"
        legal_alternative = deepcopy(self.catalog["cardPrints"][0])
        legal_alternative["id"] = "test:print:alternative"
        legal_alternative["legality"]["status"] = "legal"
        self.catalog["cardPrints"].append(legal_alternative)
        self.assertIn("ILLEGAL_CARD", self.codes(normalize_text("4 test:print:1\n56 test:print:3", self.catalog)))
        result = normalize_json({"items": [{"playableId": "test:one", "quantity": 4}, {"playableId": "test:energy", "quantity": 56}]}, self.catalog)
        self.assertEqual(result["errors"], [])

    def test_tournament_provenance_required_no_default_event(self):
        result = normalize_text(self.text, self.catalog, {"origin": "tournament"})
        self.assertTrue({"MISSING_SOURCE", "MISSING_AUTHOR", "MISSING_TOURNAMENT", "MISSING_METADATA"}.issubset(self.codes(result)))
        self.assertNotIn("tournament", result["deck"])

    def test_format_is_never_silently_relabelled(self):
        result = normalize_text(self.text, self.catalog, {"formatId": "standard-jp"})
        self.assertIn("UNSUPPORTED_FORMAT", self.codes(result))
        self.assertEqual(result["deck"]["formatId"], "standard-jp")
        self.assertEqual(result["validation"]["legalityStatus"], "unknown")

    def test_invalid_catalog_rejected(self):
        for change in ("duplicate", "dangling", "missing-limit"):
            catalog = synthetic_catalog()
            if change == "duplicate":
                catalog["cardPrints"].append(deepcopy(catalog["cardPrints"][0]))
            elif change == "dangling":
                catalog["cardPrints"][0]["playableId"] = "test:absent"
            else:
                del catalog["playableCards"][0]["copyLimit"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                normalize_text(self.text, catalog)

    def test_cli_failure_keeps_existing_output_and_reports_line(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            catalog, source, output = (folder / name for name in ("cards.json", "deck.txt", "review.json"))
            catalog.write_text(json.dumps(self.catalog), encoding="utf-8")
            source.write_text("60 test:missing", encoding="utf-8")
            output.write_text("keep existing review", encoding="utf-8")
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main([str(source), "--catalog", str(catalog), "--output", str(output)])
            self.assertEqual(code, 1)
            self.assertEqual(output.read_text(), "keep existing review")
            self.assertIn("UNKNOWN_PRINT", self.codes(json.loads(stdout.getvalue())))

    def test_cli_success_and_malformed_json(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            catalog, source, output = (folder / name for name in ("cards.json", "deck.txt", "review.json"))
            catalog.write_text(json.dumps(self.catalog), encoding="utf-8")
            source.write_text(self.text, encoding="utf-8-sig")
            with redirect_stdout(io.StringIO()):
                code = main([str(source), "--catalog", str(catalog), "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertFalse(json.loads(output.read_text(encoding="utf-8"))["validation"]["publicationApproved"])
            source.write_text("{not-json", encoding="utf-8")
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main([str(source), "--catalog", str(catalog), "--format", "json"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stderr.getvalue())["error"]["code"], "IMPORT_FAILED")

    def test_cli_refuses_overwriting_input(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            catalog, source = folder / "cards.json", folder / "deck.txt"
            catalog.write_text(json.dumps(self.catalog), encoding="utf-8")
            source.write_text(self.text, encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                code = main([str(source), "--catalog", str(catalog), "--output", str(source)])
            self.assertEqual(code, 2)
            self.assertEqual(source.read_text(encoding="utf-8"), self.text)


if __name__ == "__main__":
    unittest.main()

