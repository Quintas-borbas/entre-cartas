"""Offline tests; fixture:* objects are SYNTHETIC and never production seed."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts.import_cards import (CatalogError, TCGdexCache, TCGDEX_BASE, LIMITLESS_31359,
                                  ACE_SPEC_SOURCE, import_tcgdex, load_catalog, normalize_catalog, plan_tcgdex, tcgdex_main)


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "import_cards.py"




def synthetic_catalog():
    return {
        "schemaVersion": 1, "coverage": "SYNTHETIC TEST ONLY",
        "sources": [{"name": "Synthetic test evidence", "url": "https://example.test/source",
                     "accessedAt": "2026-11-29", "notes": "Synthetic test only; no real card claims."}],
        "playableCards": [{"id": "fixture:play-a", "name": "Synthetic Test Card", "category": "pokemon",
                           "copyLimit": 4, "copyLimitKey": "synthetic-test-card", "rulesText": "Synthetic Basic Pok�mon for tests only.",
                           "equivalenceNote": None}],
        "cardPrints": [{"id": "fixture:print-a", "playableId": "fixture:play-a", "name": "Synthetic Test Card",
                        "setCode": "TST", "setName": "SYNTHETIC TEST ONLY", "number": "001", "language": "en",
                        "finish": "normal", "regulationMark": "H", "imageUrl": None,
                        "sourceUrl": "https://example.test/card", "verifiedAt": "2026-11-29"}]}


class CardNormalizerTests(unittest.TestCase):
    def setUp(self):
        self.payload = synthetic_catalog()

    def test_h_mark_and_provider_flag_do_not_imply_legality(self):
        self.payload["cardPrints"][0]["legal"] = {"standard": True}
        card = normalize_catalog(self.payload)["cardPrints"][0]
        self.assertEqual(card["legality"]["status"], "unknown")
        self.assertIn("pendente", card["legality"]["reason"])
        self.assertNotIn("legal", card)

    def test_normalizes_metadata_without_mutating_or_regenerating_ids(self):
        row = self.payload["cardPrints"][0]
        row.update(setCode=" tst ", language=" EN ", finish=" NORMAL ", number=1)
        row["name"] = "  Synthetic\tTest Card  "
        original = deepcopy(self.payload)
        result = normalize_catalog(self.payload)
        self.assertEqual(self.payload, original)
        self.assertEqual(result["cardPrints"][0]["id"], "fixture:print-a")
        self.assertEqual(result["cardPrints"][0]["number"], "1")
        self.assertEqual(result["cardPrints"][0]["setCode"], "TST")
        self.assertEqual(result["cardPrints"][0]["language"], "en")
        self.assertEqual(normalize_catalog(result), result)

    def test_keeps_leading_zeroes_in_text_numbers(self):
        self.assertEqual(normalize_catalog(self.payload)["cardPrints"][0]["number"], "001")

    def test_optional_construction_fields_are_not_inferred(self):
        identity = normalize_catalog(self.payload)["playableCards"][0]
        self.assertNotIn("isBasic", identity)
        self.assertNotIn("specialRules", identity)

    def test_is_basic_preserves_true_and_false_but_rejects_non_booleans(self):
        for flag in (True, False):
            self.payload["playableCards"][0]["isBasic"] = flag
            self.assertIs(normalize_catalog(self.payload)["playableCards"][0]["isBasic"], flag)
        for value in (0, 1, "true", None, [], {}):
            with self.subTest(value=value):
                self.payload["playableCards"][0]["isBasic"] = value
                with self.assertRaisesRegex(CatalogError, "isBasic"):
                    normalize_catalog(self.payload)

    def test_special_rules_preserve_empty_list_and_reviewed_metadata(self):
        identity = self.payload["playableCards"][0]
        identity["specialRules"] = []
        self.assertEqual(normalize_catalog(self.payload)["playableCards"][0]["specialRules"], [])
        identity["specialRules"] = [{"key": "synthetic-special", "limit": 1,
                                     "sourceUrl": "https://example.test/TEST-ONLY-rule",
                                     "evidence": {"note": "SYNTHETIC TEST ONLY"}}]
        original = deepcopy(self.payload)
        result = normalize_catalog(self.payload)
        self.assertEqual(result["playableCards"][0]["specialRules"], identity["specialRules"])
        self.assertEqual(normalize_catalog(result), result)
        result["playableCards"][0]["specialRules"][0]["evidence"]["note"] = "changed output"
        self.assertEqual(self.payload, original)

    def test_special_rules_reject_invalid_structure_limit_and_source(self):
        valid = {"key": "synthetic-special", "limit": 1, "sourceUrl": "https://example.test/TEST-ONLY"}
        invalid = [None, {}, "synthetic-special", [None], [{}]]
        for field, value in (("key", ""), ("limit", True), ("limit", 0), ("limit", "1"),
                             ("sourceUrl", None), ("sourceUrl", "javascript:alert(1)")):
            invalid.append([{**valid, field: value}])
        for value in invalid:
            with self.subTest(value=value):
                self.payload["playableCards"][0]["specialRules"] = value
                with self.assertRaisesRegex(CatalogError, "specialRules"):
                    normalize_catalog(self.payload)

    def test_rejects_orphan_and_duplicate_ids(self):
        for collection in ("playableCards", "cardPrints"):
            with self.subTest(collection=collection):
                payload = deepcopy(self.payload)
                payload[collection].append(deepcopy(payload[collection][0]))
                with self.assertRaisesRegex(CatalogError, "duplicado"):
                    normalize_catalog(payload)
        self.payload["cardPrints"][0]["playableId"] = "fixture:missing"
        with self.assertRaisesRegex(CatalogError, "n�o encontrada"):
            normalize_catalog(self.payload)

    def test_rejects_physical_duplicate_under_another_id(self):
        another = deepcopy(self.payload["cardPrints"][0])
        another["id"] = "fixture:print-b"
        self.payload["cardPrints"].append(another)
        with self.assertRaisesRegex(CatalogError, "f�sica duplicada"):
            normalize_catalog(self.payload)

    def test_does_not_merge_distinct_effects_with_same_name(self):
        second = deepcopy(self.payload["playableCards"][0])
        second.update(id="fixture:play-b", rulesText="Synthetic different attack.")
        self.payload["playableCards"].append(second)
        another = deepcopy(self.payload["cardPrints"][0])
        another.update(id="fixture:print-b", playableId=second["id"], number="002")
        self.payload["cardPrints"].append(another)
        result = normalize_catalog(self.payload)
        self.assertEqual(len(result["playableCards"]), 2)
        self.assertNotEqual(result["cardPrints"][0]["playableId"], result["cardPrints"][1]["playableId"])
        second["copyLimitKey"] = "a-different-limit"
        with self.assertRaisesRegex(CatalogError, "mesmo nome"):
            normalize_catalog(self.payload)

    def test_equivalent_variants_require_explicit_note(self):
        another = deepcopy(self.payload["cardPrints"][0])
        another.update(id="fixture:print-reverse", finish="reverse")
        self.payload["cardPrints"].append(another)
        with self.assertRaisesRegex(CatalogError, "justificativa"):
            normalize_catalog(self.payload)
        self.payload["playableCards"][0]["equivalenceNote"] = "SYNTHETIC test equivalence evidence only."
        self.assertEqual(len(normalize_catalog(self.payload)["cardPrints"]), 2)

    def test_missing_or_boolean_copy_limit_is_never_unlimited(self):
        for value in ("missing", True, 0, "4", 5):
            with self.subTest(value=value):
                payload = deepcopy(self.payload)
                if value == "missing":
                    del payload["playableCards"][0]["copyLimit"]
                else:
                    payload["playableCards"][0]["copyLimit"] = value
                with self.assertRaisesRegex(CatalogError, "copyLimit"):
                    normalize_catalog(payload)

    def test_only_explicit_energy_exception_with_evidence_accepts_null_limit(self):
        identity = self.payload["playableCards"][0]
        identity["copyLimit"] = None
        with self.assertRaisesRegex(CatalogError, "energia b�sica"):
            normalize_catalog(self.payload)
        identity["category"] = "energy"
        with self.assertRaisesRegex(CatalogError, "evid�ncia"):
            normalize_catalog(self.payload)
        identity["equivalenceNote"] = "SYNTHETIC reviewed Basic Energy evidence for tests only."
        self.assertIsNone(normalize_catalog(self.payload)["playableCards"][0]["copyLimit"])

    def test_explicit_legal_and_illegal_need_full_provenance(self):
        for status in ("legal", "illegal"):
            with self.subTest(status=status):
                payload = deepcopy(self.payload)
                row = payload["cardPrints"][0]
                row["legality"] = {"status": status}
                with self.assertRaisesRegex(CatalogError, "expl�citos"):
                    normalize_catalog(payload)
                row["legality"].update(asOf="2026-11-29", sourceUrl="https://example.test/rule",
                                       reason="SYNTHETIC test reviewed decision, not a real legal card.")
                self.assertEqual(normalize_catalog(payload)["cardPrints"][0]["legality"]["status"], status)

    def test_invalid_dates_urls_status_and_types_have_field_errors(self):
        cases = [("imageUrl", "javascript:alert(1)"), ("verifiedAt", "2026-02-30"),
                 ("regulationMark", "HH"), ("number", True), ("sourceUrl", "https://user:secret@example.test/x"),
                 ("name", "Unrelated Synthetic Card")]
        for field, value in cases:
            with self.subTest(field=field):
                payload = deepcopy(self.payload)
                payload["cardPrints"][0][field] = value
                with self.assertRaises(CatalogError):
                    normalize_catalog(payload)
        self.payload["cardPrints"][0]["legality"] = {"status": []}
        with self.assertRaisesRegex(CatalogError, "status"):
            normalize_catalog(self.payload)

    def test_schema_bool_is_not_version_one(self):
        self.payload["schemaVersion"] = True
        with self.assertRaisesRegex(CatalogError, "schemaVersion"):
            normalize_catalog(self.payload)

    def test_provider_prices_are_not_carried_to_output(self):
        self.payload["cardPrints"][0]["pricing"] = {"unit": "USD", "price": 123}
        self.payload["priceQuotes"] = [{"currency": "EUR", "amount": 456}]
        result = normalize_catalog(self.payload)
        self.assertNotIn("priceQuotes", result)
        self.assertNotIn("pricing", result["cardPrints"][0])


class OfflineCliTests(unittest.TestCase):
    def test_invalid_input_cannot_replace_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "input.json", Path(directory) / "output.json"
            source.write_text('{"schemaVersion":1}', encoding="utf-8")
            target.write_text("do not replace", encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), str(source), "--output", str(target)],
                                       capture_output=True, text=True)
            self.assertEqual(completed.returncode, 2)
            self.assertEqual(target.read_text(encoding="utf-8"), "do not replace")
            self.assertEqual(json.loads(completed.stderr)["error"]["code"], "INVALID_CATALOG")

    def test_output_and_check_round_trip_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "input.json", Path(directory) / "output.json"
            payload = synthetic_catalog()
            payload["playableCards"][0].update(isBasic=True, specialRules=[
                {"key": "synthetic-special", "limit": 1, "sourceUrl": "https://example.test/TEST-ONLY-rule"}])
            source.write_text(json.dumps(payload), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), str(source), "--output", str(target)],
                                       capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(json.loads(completed.stdout)["pendingLegality"], 1)
            self.assertEqual(load_catalog(target), normalize_catalog(payload))
            self.assertIs(load_catalog(target)["playableCards"][0]["isBasic"], True)
            self.assertEqual(load_catalog(target)["playableCards"][0]["specialRules"], payload["playableCards"][0]["specialRules"])
            check = subprocess.run([sys.executable, str(SCRIPT), str(target), "--check"], capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(json.loads(check.stdout)["prints"], 1)

    def test_rejects_duplicate_json_keys_and_nonstandard_constants(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            for raw in ('{"schemaVersion":1,"schemaVersion":2}', '{"schemaVersion":NaN}'):
                with self.subTest(raw=raw):
                    source.write_text(raw, encoding="utf-8")
                    with self.assertRaises(CatalogError):
                        load_catalog(source)


class RealSampleTests(unittest.TestCase):
    """Check curated seed relationships; no live fetch or new legal claims."""

    def test_seed_conforms_to_contract_and_has_no_prices(self):
        catalog = load_catalog(ROOT / "data" / "cards.json")
        original_identities = {"play:twm-135", "play:obf-166", "play:tef-144", "play:tef-159", "play:sve-001", "play:sve-002", "play:sve-005"}
        original_prints = {"sample:twm:135:en:normal", "sample:twm:135:en:reverse", "sample:twm:188:en:holo",
                           "sample:obf:166:en:normal", "sample:tef:144:en:normal", "sample:tef:159:en:normal",
                           "sample:sve:001:en:normal", "sample:sve:002:en:normal", "sample:sve:005:en:normal"}
        self.assertTrue(original_identities <= {row["id"] for row in catalog["playableCards"]})
        self.assertTrue(original_prints <= {row["id"] for row in catalog["cardPrints"]})
        self.assertEqual({row["language"] for row in catalog["cardPrints"]}, {"en"})
        self.assertEqual({row["legality"]["status"] for row in catalog["cardPrints"]}, {"unknown"})
        self.assertNotIn("price", " ".join(catalog.keys()).lower())
        for row in catalog["cardPrints"]:
            self.assertEqual(set(row), {"id", "playableId", "name", "setCode", "setName", "number", "language", "finish",
                                       "regulationMark", "imageUrl", "sourceUrl", "verifiedAt", "legality"})

    def test_same_name_distinct_identity_and_reviewed_art_equivalence(self):
        catalog = load_catalog(ROOT / "data" / "cards.json")
        identities = {card["id"]: card for card in catalog["playableCards"]}
        prints = {card["id"]: card for card in catalog["cardPrints"]}
        twm, obf = identities["play:twm-135"], identities["play:obf-166"]
        self.assertIs(twm["isBasic"], True)
        self.assertIs(obf["isBasic"], True)
        self.assertEqual(twm["copyLimitKey"], obf["copyLimitKey"])
        self.assertNotEqual(twm["rulesText"], obf["rulesText"])
        self.assertEqual(prints["sample:twm:135:en:normal"]["playableId"], prints["sample:twm:188:en:holo"]["playableId"])
        self.assertNotEqual(prints["sample:twm:135:en:normal"]["playableId"], prints["sample:obf:166:en:normal"]["playableId"])
        self.assertTrue(twm["equivalenceNote"])

    def test_basic_energies_and_physical_format_have_sources(self):
        catalog = load_catalog(ROOT / "data" / "cards.json")
        energies = [card for card in catalog["playableCards"] if card["category"] == "energy"]
        original_energies = [card for card in energies if card["id"] in {"play:sve-001", "play:sve-002", "play:sve-005"}]
        self.assertEqual(len(original_energies), 3)
        self.assertTrue(all(card["copyLimit"] is None and "https://" in card["equivalenceNote"] for card in original_energies))
        formats = json.loads((ROOT / "data" / "formats.json").read_text(encoding="utf-8"))
        standard = formats["formats"][0]
        self.assertEqual(standard["id"], "standard-br")
        self.assertEqual(standard["regulationMarks"], ["H", "I", "J"])
        self.assertIn("tournament-handbook", standard["sourceUrl"])


def synthetic_provider():
    """All records below are SYNTHETIC API fixtures; never live catalog data."""
    detail = {"id": "test1", "name": "SYNTHETIC TEST SET", "tcgOnline": "TS1",
              "legal": {"standard": True}, "cardCount": {"total": 2, "official": 2},
              "cards": [{"id": "test1-001", "localId": "001", "name": "Synthetic New Basic"},
                        {"id": "test1-002", "localId": "002", "name": "Synthetic New Basic"}]}
    data = {"sets": [{"id": "test1", "name": detail["name"], "cardCount": detail["cardCount"]}],
            "sets/test1": detail}
    for number in ("001", "002"):
        data["cards/test1-" + number] = {"id": "test1-" + number, "localId": number,
            "name": "Synthetic New Basic", "category": "Pokemon", "stage": "Basic", "hp": 50,
            "attacks": [{"name": "SYNTHETIC attack " + number, "cost": ["Colorless"], "damage": 10}],
            "set": {"id": "test1", "name": detail["name"]}, "regulationMark": "H",
            "legal": {"standard": True}, "variants": {"normal": True, "reverse": True, "holo": False},
            "variants_detailed": [{"type": "normal", "size": "standard", "variantId": "TEST-ONLY-" + number}],
            "pricing": {"TEST_ONLY": {"currency": "USD", "amount": 999}}}
    return data


class MultiSetImporterTests(unittest.TestCase):
    def cache(self, directory, provider=None, **kwargs):
        provider = provider or synthetic_provider()
        return TCGdexCache(directory, online=True, transport=lambda url: deepcopy(provider[url.removeprefix(TCGDEX_BASE + "/")]),
                           sleep=lambda seconds: None, now=lambda: "2026-11-29T22:00:00+00:00", **kwargs)

    def test_cache_offline_replay_checksum_and_no_implicit_get(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(CatalogError, "CACHE_MISS"):
                TCGdexCache(directory).get("sets")
            online = self.cache(directory)
            expected = online.get("sets")
            self.assertEqual(online.get("sets"), expected)
            self.assertEqual(online.network_gets, 1)
            offline = TCGdexCache(directory, transport=lambda url: self.fail("network forbidden"))
            self.assertEqual(offline.get("sets"), expected)
            path = next(Path(directory).glob("*.json"))
            corrupted = json.loads(path.read_text(encoding="utf-8"))
            corrupted["data"] = []
            path.write_text(json.dumps(corrupted), encoding="utf-8")
            with self.assertRaisesRegex(CatalogError, "inconsistente"):
                TCGdexCache(directory).get("sets")

    def test_throttle_uses_clock_and_waits_between_public_gets(self):
        with tempfile.TemporaryDirectory() as directory:
            ticks, waits = [0.0], []
            def wait(seconds):
                waits.append(seconds)
                ticks[0] += seconds
            provider = synthetic_provider()
            cache = TCGdexCache(directory, online=True, transport=lambda url: provider[url.removeprefix(TCGDEX_BASE + "/")],
                                clock=lambda: ticks[0], sleep=wait, interval=1.5)
            cache.get("sets")
            cache.get("sets/test1")
            cache.get("sets/test1")
            self.assertEqual(waits, [1.5])
            self.assertEqual(cache.network_gets, 2)

    def test_403_and_429_stop_without_retry_or_error_cache(self):
        for status in (403, 429):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                calls = []
                def fail(url):
                    calls.append(url)
                    raise HTTPError(url, status, "TEST ONLY", {"Retry-After": "90"}, None)
                cache = TCGdexCache(directory, online=True, transport=fail)
                with self.assertRaisesRegex(CatalogError, f"HTTP {status}"):
                    cache.get("sets")
                self.assertEqual(len(calls), 1)
                self.assertEqual(list(Path(directory).glob("*.json")), [])

    def test_refuses_external_resources_and_invalid_throttle(self):
        with tempfile.TemporaryDirectory() as directory:
            for resource in ("https://example.test", "sets/../private", "cards/a?token=x", "pt/sets"):
                with self.subTest(resource=resource), self.assertRaises(CatalogError):
                    TCGdexCache(directory).get(resource)
            for interval in (0, -1, True, float("nan"), 0.1):
                with self.subTest(interval=interval), self.assertRaises(CatalogError):
                    TCGdexCache(directory, interval=interval)

    def test_measure_counts_briefs_not_finishes_and_requires_real_scope_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            _, report = plan_tcgdex(self.cache(directory, provider), ["test1"], standard_scope=True, prioritize=False)
            self.assertEqual((report["indexSetCount"], report["selectedSetCount"], report["candidateCards"]), (1, 1, 2))
            self.assertIsNone(report["candidatePrints"])
            provider["sets/test1"]["legal"]["standard"] = "true"
            _, excluded = plan_tcgdex(self.cache(directory, provider, refresh=True), ["test1"], standard_scope=True, prioritize=False)
            self.assertEqual(excluded["selectedSetCount"], 0)

    def test_two_sets_share_pipeline_but_standard_only_controls_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            provider["sets"].append({"id": "test2", "name": "SYNTHETIC SECOND SET"})
            provider["sets/test2"] = {"id": "test2", "name": "SYNTHETIC SECOND SET", "tcgOnline": "TS2",
                "legal": {"standard": False}, "cards": [{"id": "test2-003", "localId": "003", "name": "Synthetic Trainer"}]}
            provider["cards/test2-003"] = {"id": "test2-003", "localId": "003", "name": "Synthetic Trainer",
                "category": "Trainer", "effect": "SYNTHETIC TEST ONLY effect.",
                "set": {"id": "test2", "name": "SYNTHETIC SECOND SET"}, "variants": {"normal": True},
                "legal": {"standard": False}}
            _, scoped = plan_tcgdex(self.cache(directory, provider), standard_scope=True, prioritize=False)
            self.assertEqual((scoped["indexSetCount"], scoped["selectedSetCount"]), (2, 1))
            imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), prioritize=False)
            self.assertEqual((report["selectedSetCount"], report["addedPrints"], report["addedIdentities"]), (2, 5, 3))
            self.assertEqual({row["setCode"] for row in imported["cardPrints"]}, {"TST", "TS1", "TS2"})
            self.assertEqual({row["legality"]["status"] for row in imported["cardPrints"]}, {"unknown"})

    def test_batch_import_idempotent_and_lossless_raw_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            base = synthetic_catalog()
            imported, report = import_tcgdex(self.cache(directory, provider), base, ["test1"], standard_scope=True, prioritize=False)
            self.assertEqual((report["addedPrints"], report["addedIdentities"]), (4, 2))
            self.assertEqual(imported["cardPrints"][0], normalize_catalog(base)["cardPrints"][0])
            first, second = imported["playableCards"][1:]
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(first["copyLimitKey"], second["copyLimitKey"])
            self.assertTrue(first["isBasic"])
            self.assertEqual({row["legality"]["status"] for row in imported["cardPrints"]}, {"unknown"})
            self.assertFalse(any("pricing" in row for row in imported["cardPrints"]))
            raw = TCGdexCache(directory).get("cards/test1-001")
            self.assertEqual(raw["data"], provider["cards/test1-001"])
            self.assertEqual(report["cards"][0]["nativeVariantIds"], ["TEST-ONLY-001"])
            replay, replay_report = import_tcgdex(TCGdexCache(directory), imported, ["test1"], standard_scope=True, prioritize=False)
            self.assertEqual(replay, imported)
            self.assertEqual((replay_report["addedPrints"], replay_report["addedIdentities"], replay_report["networkGets"]), (0, 0, 0))

    def test_batch_offsets_resume_into_previous_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            first, report = import_tcgdex(self.cache(directory), synthetic_catalog(), ["test1"], prioritize=False, max_cards=1)
            self.assertEqual((report["remainingCards"], report["nextOffset"]), (1, 1))
            second, report2 = import_tcgdex(self.cache(directory), first, ["test1"], prioritize=False, max_cards=1, offset=1)
            self.assertEqual((report2["addedPrints"], report2["remainingCards"]), (2, 0))
            full, _ = import_tcgdex(TCGdexCache(directory), synthetic_catalog(), ["test1"], prioritize=False)
            self.assertEqual(second, full)

    def test_missing_variants_or_metadata_and_mismatched_names_remain_pending(self):
        for field, value in (("variants", {}), ("name", "Different SYNTHETIC card"), ("stage", None)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                provider = synthetic_provider()
                provider["cards/test1-001"][field] = value
                imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], prioritize=False)
                self.assertEqual(report["addedIdentities"], 1)
                self.assertEqual(report["pending"][0]["cardId"], "test1-001")
                self.assertNotIn("play:tcgdex:test1-001", {row["id"] for row in imported["playableCards"]})

    def test_missing_printed_set_code_is_not_invented(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            _, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], prioritize=False)
            self.assertEqual(report["addedPrints"], 0)
            self.assertTrue(all("SET_CODE_MISSING" in row["reason"] for row in report["pending"]))

    def test_uses_only_declared_tcgdex_image_base_for_low_image(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            provider["cards/test1-001"]["image"] = "https://assets.tcgdex.net/en/sv/test1/001"
            imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(),
                                              ["test1"], prioritize=False)
            self.assertEqual(report["addedPrints"], 4)
            image_rows = [row for row in imported["cardPrints"] if row["sourceUrl"].endswith("test1-001")]
            self.assertEqual({row["imageUrl"] for row in image_rows},
                             {"https://assets.tcgdex.net/en/sv/test1/001/low.webp"})
            missing_rows = [row for row in imported["cardPrints"] if row["sourceUrl"].endswith("test1-002")]
            self.assertTrue(all(row["imageUrl"] is None for row in missing_rows))
            self.assertFalse(any("pricing" in row for row in imported["cardPrints"]))

    def test_rejects_undeclared_or_malformed_tcgdex_image_base(self):
        for image in ("https://limitlesstcg.com/cards/TS1/001.png",
                      "http://assets.tcgdex.net/en/sv/test1/001",
                      "https://assets.tcgdex.net/en/../private"):
            with self.subTest(image=image), tempfile.TemporaryDirectory() as directory:
                provider = synthetic_provider()
                provider["cards/test1-001"]["image"] = image
                imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(),
                                                  ["test1"], prioritize=False)
                self.assertEqual(report["addedPrints"], 2)
                self.assertIn("test1-001", report["pending"][0]["cardId"])
                self.assertFalse(any(row["sourceUrl"].endswith("test1-001") for row in imported["cardPrints"]))

    def test_offline_allow_cache_misses_records_missing_detail_and_continues(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            online = self.cache(directory, provider)
            online.get("sets")
            online.get("sets/test1")
            online.get("cards/test1-002")
            offline = TCGdexCache(directory, transport=lambda url: self.fail("network forbidden"))
            with self.assertRaisesRegex(CatalogError, "CACHE_MISS"):
                import_tcgdex(offline, synthetic_catalog(), ["test1"], prioritize=False)
            imported, report = import_tcgdex(offline, synthetic_catalog(), ["test1"], prioritize=False,
                                              allow_cache_misses=True)
            self.assertEqual(report["processedCards"], 2)
            self.assertEqual(report["addedPrints"], 2)
            self.assertEqual([row["cardId"] for row in report["cacheMisses"]], ["test1-001"])
            self.assertEqual(report["cacheMisses"][0]["status"], "cache_miss")
            added = [row for row in imported["cardPrints"] if row["id"].startswith("tcgdex:")]
            self.assertTrue(added)
            self.assertTrue(all(row["sourceUrl"].endswith("test1-002") for row in added))

    def test_shared_source_preserves_existing_ids_and_curated_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            base = synthetic_catalog()
            old = base["cardPrints"][0]
            old.update(sourceUrl=TCGDEX_BASE + "/cards/test1-001", setCode="TS1", setName="SYNTHETIC TEST SET", name="Synthetic New Basic")
            base["playableCards"][0]["name"] = "Synthetic New Basic"
            base["playableCards"][0]["equivalenceNote"] = "SYNTHETIC previous reviewed note."
            imported, _ = import_tcgdex(self.cache(directory), base, ["test1"], prioritize=False, max_cards=1)
            self.assertEqual(imported["cardPrints"][0], normalize_catalog(base)["cardPrints"][0])
            self.assertEqual(imported["playableCards"][0], base["playableCards"][0])
            added = next(row for row in imported["cardPrints"] if row["finish"] == "reverse")
            self.assertEqual(added["playableId"], "fixture:play-a")

    def test_cli_offline_import_roundtrip_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            self.cache(directory / "cache").get("sets")
            import_tcgdex(self.cache(directory / "cache"), synthetic_catalog(), ["test1"], prioritize=False)
            base = directory / "base.json"
            base.write_text(json.dumps(synthetic_catalog()), encoding="utf-8")
            output, report = directory / "candidate.json", directory / "report.json"
            with redirect_stdout(StringIO()):
                code = tcgdex_main(["import", "--sets", "test1", "--cache", str(directory / "cache"), "--no-priority",
                                    "--base", str(base), "--output", str(output), "--report", str(report)])
            self.assertEqual(code, 0)
            self.assertEqual(len(load_catalog(output)["cardPrints"]), 5)
            self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["networkGets"], 0)

    def test_limitless_reference_transcription_is_complete_without_implied_ids(self):
        self.assertEqual(len(LIMITLESS_31359), 25)
        self.assertEqual(sum(row[0] for row in LIMITLESS_31359), 60)
        self.assertEqual(len({row[4] for row in LIMITLESS_31359}), 12)

    def test_limitless_only_filters_non_targets_and_records_exact_alias_evidence(self):
        references = [(1, "Synthetic New Basic", "TSX", "1", "test1")]
        with tempfile.TemporaryDirectory() as directory, patch("scripts.import_cards.LIMITLESS_31359", references):
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            provider["sets/test1"]["abbreviation"] = {"official": "TSX"}
            del provider["cards/test1-002"]  # A GET for an arbitrary brief would fail this test.
            imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"],
                                              limitless_only=True, max_cards=25)
            self.assertEqual((report["workCards"], report["processedCards"], report["addedPrints"]), (1, 1, 2))
            evidence = report["cards"][0]["setCodeEvidence"]
            self.assertEqual(evidence["sourceUrl"], TCGDEX_BASE + "/sets/test1")
            self.assertEqual(evidence["field"], "abbreviation.official")
            self.assertEqual(evidence["sha256"], report["sets"][0]["sha256"])
            self.assertEqual(report["cards"][0]["setCode"], "TSX")
            self.assertEqual({row["legality"]["status"] for row in imported["cardPrints"]}, {"unknown"})

    def test_limitless_url_alone_never_supplies_an_official_code(self):
        references = [(1, "Synthetic New Basic", "TSX", "1", "test1")]
        with tempfile.TemporaryDirectory() as directory, patch("scripts.import_cards.LIMITLESS_31359", references):
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            _, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"])
            self.assertEqual(report["addedIdentities"], 0)
            self.assertEqual({row["cardId"] for row in report["pending"]}, {"test1-001", "test1-002"})
            self.assertTrue(all("SET_CODE_MISSING" in row["reason"] for row in report["pending"]))

    def test_limitless_existing_source_preserved_without_reprojecting_dimensions(self):
        references = [(1, "Synthetic New Basic", "TS1", "1", "test1")]
        with tempfile.TemporaryDirectory() as directory, patch("scripts.import_cards.LIMITLESS_31359", references):
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            provider["sets/test1"]["abbreviation"] = {"official": "TS1"}
            provider["cards/test1-001"]["variants_detailed"].append({"type": "normal", "size": "standard", "stamp": ["TEST_ONLY"]})
            base = synthetic_catalog()
            base["cardPrints"][0].update(sourceUrl=TCGDEX_BASE + "/cards/test1-001", setCode="TS1",
                setName="SYNTHETIC TEST SET", name="Synthetic New Basic")
            base["playableCards"][0]["name"] = "Synthetic New Basic"
            imported, report = import_tcgdex(self.cache(directory, provider), base, ["test1"], limitless_only=True)
            self.assertEqual(imported["cardPrints"], normalize_catalog(base)["cardPrints"])
            self.assertEqual(imported["playableCards"], base["playableCards"])
            self.assertEqual((report["preservedCards"], report["addedPrints"]), (1, 0))
            self.assertEqual(report["cards"][0]["printIds"], ["fixture:print-a"])
            self.assertEqual(report["cards"][0]["status"], "preserved_existing")

    def test_limitless_name_mismatch_is_pending_without_fetching_candidate(self):
        references = [(1, "Different SYNTHETIC Name", "TSX", "1", "test1")]
        with tempfile.TemporaryDirectory() as directory, patch("scripts.import_cards.LIMITLESS_31359", references):
            provider = synthetic_provider()
            del provider["cards/test1-001"]
            del provider["cards/test1-002"]
            _, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], limitless_only=True)
            self.assertEqual(report["processedCards"], 0)
            self.assertEqual(report["addedPrints"], 0)
            self.assertIn("REFERENCE_NAME_OR_NUMBER_PENDING", report["pending"][0]["reason"])

    def test_limitless_offline_replay_is_idempotent(self):
        references = [(1, "Synthetic New Basic", "TSX", "1", "test1")]
        with tempfile.TemporaryDirectory() as directory, patch("scripts.import_cards.LIMITLESS_31359", references):
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            provider["sets/test1"]["abbreviation"] = {"official": "TSX"}
            first, _ = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], limitless_only=True)
            replay, report = import_tcgdex(TCGdexCache(directory), first, ["test1"], limitless_only=True)
            self.assertEqual(replay, first)
            self.assertEqual((report["networkGets"], report["addedPrints"], report["preservedCards"]), (0, 0, 1))

    def test_generic_official_abbreviation_projects_all_verified_set_briefs(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            provider["sets/test1"]["abbreviation"] = {"official": "TS1"}
            imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], prioritize=False)
            self.assertEqual((report["addedIdentities"], report["addedPrints"]), (2, 4))
            self.assertEqual({row["setCode"] for row in imported["cardPrints"][1:]}, {"TS1"})
            for row in report["cards"]:
                self.assertEqual(row["setCodeEvidence"], {"sourceUrl": TCGDEX_BASE + "/sets/test1",
                    "sha256": report["sets"][0]["sha256"], "field": "abbreviation.official"})
            self.assertEqual({row["legality"]["status"] for row in imported["cardPrints"]}, {"unknown"})

    def test_official_abbreviation_does_not_leak_to_a_set_without_that_field(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = synthetic_provider()
            del provider["sets/test1"]["tcgOnline"]
            provider["sets/test1"]["abbreviation"] = {"official": "TS1"}
            provider["sets"].append({"id": "test2", "name": "SYNTHETIC SECOND SET"})
            provider["sets/test2"] = {"id": "test2", "name": "SYNTHETIC SECOND SET",
                "legal": {"standard": True}, "cards": [{"id": "test2-003", "localId": "003", "name": "Synthetic Trainer"}]}
            provider["cards/test2-003"] = {"id": "test2-003", "localId": "003", "name": "Synthetic Trainer",
                "category": "Trainer", "effect": "SYNTHETIC TEST ONLY effect.",
                "set": {"id": "test2", "name": "SYNTHETIC SECOND SET"}, "variants": {"normal": True}}
            _, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), prioritize=False)
            self.assertEqual(report["addedIdentities"], 2)
            self.assertEqual(report["pending"][0]["cardId"], "test2-003")
            self.assertIn("SET_CODE_MISSING", report["pending"][0]["reason"])
            self.assertIsNone(report["pending"][0]["setCodeEvidence"])

    def test_limitless_requires_official_code_matching_the_exact_reference(self):
        references = [(1, "Synthetic New Basic", "TSX", "1", "test1")]
        for official in (None, "DIFFERENT"):
            with self.subTest(official=official), tempfile.TemporaryDirectory() as directory, patch("scripts.import_cards.LIMITLESS_31359", references):
                provider = synthetic_provider()
                provider["sets/test1"]["tcgOnline"] = "TSX"
                if official:
                    provider["sets/test1"]["abbreviation"] = {"official": official}
                _, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], limitless_only=True)
                self.assertEqual(report["addedPrints"], 0)
                self.assertTrue(report["pending"])

    def test_reviewed_secret_box_gets_shared_ace_spec_rule_without_legal_promotion(self):
        # SYNTHETIC transport response with observed identity/classification only.
        with tempfile.TemporaryDirectory() as directory:
            provider = {"sets": [{"id": "sv06", "name": "Twilight Masquerade"}],
                "sets/sv06": {"id": "sv06", "name": "Twilight Masquerade", "abbreviation": {"official": "TWM"},
                    "cards": [{"id": "sv06-163", "localId": "163", "name": "Secret Box"}]},
                "cards/sv06-163": {"id": "sv06-163", "localId": "163", "name": "Secret Box", "category": "Trainer",
                    "rarity": "ACE SPEC Rare", "effect": "SYNTHETIC TRANSPORT TEST ONLY, not card text.",
                    "set": {"id": "sv06", "name": "Twilight Masquerade"}, "variants": {"holo": True},
                    "legal": {"standard": True}}}
            imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["sv06"], limitless_only=True)
            identity = next(row for row in imported["playableCards"] if row["id"] == "play:tcgdex:sv06-163")
            expected = [{"key": "ace-spec", "limit": 1, "sourceUrl": ACE_SPEC_SOURCE}]
            self.assertEqual(identity["specialRules"], expected)
            self.assertEqual(identity["copyLimit"], 4)
            self.assertEqual(report["cards"][0]["specialRules"], expected)
            self.assertEqual(imported["cardPrints"][-1]["legality"]["status"], "unknown")
            self.assertEqual(normalize_catalog(imported), imported)

    def test_unreviewed_ace_spec_rarity_or_suffix_remains_pending(self):
        for field in ("rarity", "suffix"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                provider = synthetic_provider()
                provider["cards/test1-001"][field] = "ACE SPEC Rare" if field == "rarity" else "ACE SPEC"
                imported, report = import_tcgdex(self.cache(directory, provider), synthetic_catalog(), ["test1"], prioritize=False)
                self.assertNotIn("play:tcgdex:test1-001", {row["id"] for row in imported["playableCards"]})
                self.assertEqual(report["addedIdentities"], 1)
                self.assertIn("SPECIAL_RULE_REVIEW_REQUIRED", report["pending"][0]["reason"])

    def test_ace_spec_limit_is_shared_across_distinct_fixture_identities(self):
        from app.domain import validate_deck
        rule = {"key": "ace-spec", "limit": 1, "sourceUrl": ACE_SPEC_SOURCE}
        # Entire deck below is a SYNTHETIC rules-engine fixture, never seed.
        playables = {
            "fixture:ace-a": {"id": "fixture:ace-a", "name": "Synthetic ACE A", "category": "trainer", "copyLimit": 4,
                              "copyLimitKey": "synthetic-ace-a", "specialRules": [deepcopy(rule)]},
            "fixture:ace-b": {"id": "fixture:ace-b", "name": "Synthetic ACE B", "category": "trainer", "copyLimit": 4,
                              "copyLimitKey": "synthetic-ace-b", "specialRules": [deepcopy(rule)]},
            "fixture:basic": {"id": "fixture:basic", "name": "Synthetic Basic", "category": "pokemon", "isBasic": True,
                              "copyLimit": 4, "copyLimitKey": "synthetic-basic"},
            "fixture:energy": {"id": "fixture:energy", "name": "Synthetic Basic Energy", "category": "energy",
                               "copyLimit": None, "copyLimitKey": "synthetic-energy"},
        }
        prints = {pid + ":print": {"id": pid + ":print", "playableId": pid,
                  "legality": {"status": "legal", "formatId": "standard-br", "asOf": "2026-11-29",
                               "sourceUrl": "https://example.test/SYNTHETIC-ONLY"}} for pid in playables}
        items = [{"playableId": "fixture:ace-a", "quantity": 1}, {"playableId": "fixture:ace-b", "quantity": 1},
                 {"playableId": "fixture:basic", "quantity": 1}, {"playableId": "fixture:energy", "quantity": 57}]
        validation = validate_deck(items, playables, prints, {"standard-br": {"id": "standard-br"}})
        limit = next(error for error in validation["errors"] if error["code"] == "SPECIAL_RULE_LIMIT")
        self.assertEqual((limit["ruleKey"], limit["quantity"], limit["limit"]), ("ace-spec", 2, 1))
        self.assertNotIn("COPY_LIMIT", {error["code"] for error in validation["errors"]})


if __name__ == "__main__":
    unittest.main()

