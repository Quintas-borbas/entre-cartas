"""HTTP loopback e SQLite com cat�logo/contas SINT�TICOS isolados em tempor�rio."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from app.server import LocalServer, create_server
from app.service import Service
from test_domain import synthetic_catalog


EXAMPLE_ID = "test:example"
EXAMPLE_PATH = f"/deck-examples/{EXAMPLE_ID}"


def synthetic_deck_example():
    item = dict(sourceName="SYNTHETIC TEST CARD", quantity=2, setCode="TST",
                number="01", sourceCardUrl="https://example.invalid/test/card/01",
                playableId="test:a", preferredPrintId=None,
                mappingStatus="matched", legalityStatus="unknown")
    return dict(id=EXAMPLE_ID, name="SYNTHETIC TEST EXAMPLE", archetype="SYNTHETIC TEST",
                sourceName="SYNTHETIC TEST SOURCE", sourceUrl="https://example.invalid/test/list",
                player="SYNTHETIC TEST PLAYER", formatLabel="SYNTHETIC TEST FORMAT",
                tournament=dict(name="SYNTHETIC TEST EVENT", date=None, placement=1,
                                url="https://example.invalid/test/event"),
                listedCopies=60, coverageStatus="partial", items=[
                    item,
                    dict(item, number="02", sourceCardUrl="https://example.invalid/test/card/02",
                         preferredPrintId="test:p2"),
                    dict(item, quantity=56, number="00", sourceCardUrl="https://example.invalid/test/card/00",
                         playableId=None, mappingStatus="pending"),
                ])


class APITests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parent.parent / "var" / "test-tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.root = Path(self.temp.name)
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        playables, prints, formats = synthetic_catalog()
        self.write("cards.json", dict(schemaVersion=1, coverage="SYNTHETIC TEST ONLY", sources=[], playableCards=list(playables.values()), cardPrints=list(prints.values())))
        self.write("formats.json", dict(schemaVersion=1, formats=list(formats.values())))
        self.write("decks.json", dict(schemaVersion=1, coverage="TEST ONLY", decks=[]))
        self.web = self.root / "web"
        self.web.mkdir()
        (self.web / "index.html").write_text("<!doctype html><title>SYNTHETIC TEST</title>", encoding="utf-8")
        self.db_path = self.root / "test.sqlite3"
        self.start()

    def write(self, filename, data):
        (self.data_dir / filename).write_text(json.dumps(data), encoding="utf-8")

    def write_example(self, example):
        self.write("deck_examples.json", dict(schemaVersion=1, examples=[example]))

    def start(self):
        self.service = Service(self.db_path, self.data_dir)
        self.server = LocalServer(("127.0.0.1", 0), self.service, self.web)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs=dict(poll_interval=0.02), daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.service.close()

    def tearDown(self):
        self.stop()
        self.temp.cleanup()

    def request(self, method, path, body=None, cookie=None, headers=None, raw=False):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        sent = {"Content-Type": "application/json"}
        if cookie:
            sent["Cookie"] = cookie
        sent.update(headers or {})
        data = body if raw else json.dumps(body if body is not None else {})
        connection.request(method, "/api/v1" + path, data if method != "GET" else None, sent)
        response = connection.getresponse()
        result = response.read()
        status, returned_headers = response.status, dict(response.getheaders())
        connection.close()
        return status, json.loads(result), returned_headers

    def register(self, username="owner"):
        status, body, headers = self.request("POST", "/auth/register", dict(username=username, password="test-only-password"))
        self.assertEqual(status, 201, body)
        return headers["Set-Cookie"].split(";", 1)[0], body["user"]

    def put_collection(self, cookie, quantity=3, print_id="test:p1", condition=None):
        payload = dict(printId=print_id, quantity=quantity)
        if condition:
            payload["condition"] = condition
        status, result, _ = self.request("PUT", "/collection", payload, cookie)
        self.assertEqual(status, 200, result)
        return result["item"]

    def create_deck(self, cookie, qty=2, public=False):
        items = [dict(playableId="test:a", quantity=qty)]
        if public:
            items.append(dict(playableId="test:e", quantity=60-qty))
        payload = dict(name="SYNTHETIC TEST DECK", formatId="standard-br", visibility="public" if public else "private", items=items)
        status, body, _ = self.request("POST", "/decks", payload, cookie)
        self.assertEqual(status, 201, body)
        return body["deck"], payload

    def test_auth_hash_sessions_logout_and_no_client_userid(self):
        cookie, user = self.register()
        self.assertEqual(self.request("GET", "/auth/me", cookie=cookie)[1]["user"], user)
        self.assertEqual(self.request("GET", "/collection?userId=" + user["id"])[0], 401)
        stored = self.service.db.execute("SELECT password_hash FROM users").fetchone()[0]
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertNotIn(cookie.split("=", 1)[1], self.service.db.execute("SELECT token_hash FROM sessions").fetchone()[0])
        self.request("POST", "/auth/logout", {}, cookie)
        self.assertEqual(self.request("GET", "/auth/me", cookie=cookie)[0], 401)
        self.assertEqual(self.request("POST", "/auth/login", dict(username="owner", password="wrong-password"))[0], 401)
        status, _, headers = self.request("POST", "/auth/login", dict(username="OWNER", password="test-only-password"))
        self.assertEqual(status, 200)
        for flag in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, headers["Set-Cookie"])

    def test_four_three_two_and_virtual_preserve_is_pure(self):
        cookie, _ = self.register()
        self.put_collection(cookie)
        current, _ = self.create_deck(cookie)
        self.request("POST", "/prices", dict(printId="test:p1", amountCents=800, currency="BRL", provider="SYNTHETIC TEST ONLY", quotedAt="2026-01-01"), cookie)
        payload = dict(items=[dict(playableId="test:a", quantity=4)], currentDeckId=current["id"], mode="preserve")
        result = self.request("POST", "/compare", payload, cookie)[1]
        self.assertEqual((result["rows"][0]["missing"], result["summary"]["knownCostCents"]), (3, 2400))
        self.assertEqual(self.request("GET", "/collection", cookie=cookie)[1]["reservations"], [])
        self.request("PUT", f"/decks/{current['id']}/reservation", dict(preserved=True), cookie)
        before = self.request("GET", "/collection", cookie=cookie)[1]
        payload["mode"] = "dismantle"
        result = self.request("POST", "/compare", payload, cookie)[1]
        self.assertEqual((result["rows"][0]["missing"], result["summary"]["knownCostCents"]), (1, 800))
        self.assertEqual(before, self.request("GET", "/collection", cookie=cookie)[1])

    def test_dismantle_keeps_other_decks_reserved(self):
        cookie, _ = self.register()
        self.put_collection(cookie)
        current, _ = self.create_deck(cookie, qty=2)
        other, _ = self.create_deck(cookie, qty=1)
        for deck in (current, other):
            self.assertEqual(self.request("PUT", f"/decks/{deck['id']}/reservation", dict(preserved=True), cookie)[0], 200)
        result = self.request("POST", "/compare", dict(items=[dict(playableId="test:a", quantity=4)], currentDeckId=current["id"], mode="dismantle"), cookie)[1]
        self.assertEqual((result["rows"][0]["reserved"], result["rows"][0]["missing"]), (1, 2))

    def test_deck_examples_public_provenance_and_effective_coverage(self):
        self.assertEqual(self.request("GET", "/deck-examples")[1], {"examples": []})
        self.assertEqual(self.request("GET", EXAMPLE_PATH)[0], 404)
        example = synthetic_deck_example()
        example.update(listedCopies=61, coverageStatus="complete", unitPriceCents=999)
        example["items"][1]["playableId"] = "test:not-in-catalog"
        example["items"][2]["playableId"] = "test:a"
        self.write_example(example)

        status, body, _ = self.request("GET", EXAMPLE_PATH)
        self.assertEqual(status, 200, body)
        detail = body["example"]
        self.assertEqual((detail["listedCopies"], detail["matchedCopies"], detail["unmappedCopies"]), (60, 2, 58))
        self.assertFalse(detail["coverageComplete"])
        self.assertEqual(detail["coverageStatus"], "partial")
        self.assertEqual(detail["tournament"], example["tournament"])
        self.assertEqual(detail["player"], example["player"])
        self.assertNotIn("unitPriceCents", detail)
        self.assertEqual([item["number"] for item in detail["items"]], ["01", "02", "00"])
        self.assertEqual([item["sourceCardUrl"] for item in detail["items"]],
                         [item["sourceCardUrl"] for item in example["items"]])
        for item in detail["items"][1:]:
            self.assertEqual((item["mappingStatus"], item["legalityStatus"]), ("pending", "unknown"))
            self.assertIsNone(item["playableId"])
            self.assertIsNone(item["preferredPrintId"])
        self.assertEqual(self.request("GET", "/deck-examples")[1]["examples"],
                         [{key: value for key, value in detail.items() if key != "items"}])
        self.assertEqual(self.request("GET", "/decks")[1]["decks"], [])
        self.assertEqual(self.request("GET", f"/decks/{EXAMPLE_ID}")[0], 404)

    def test_deck_example_cover_and_gallery_are_available_on_all_read_paths(self):
        example = synthetic_deck_example()
        example["items"][0]["imageUrl"] = "https://images.example.invalid/test/01.png"
        cover = example["items"][2]
        cover["imageUrl"] = "https://images.example.invalid/test/00.webp?size=large&locale=en"
        example["coverCardSourceUrl"] = cover["sourceCardUrl"]
        self.write_example(example)
        expected_cover = {key: cover[key] for key in
                          ("sourceName", "setCode", "number", "sourceCardUrl", "imageUrl")}

        status, body, _ = self.request("GET", "/deck-examples")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["examples"][0]["coverCard"], expected_cover)
        self.assertNotIn("items", body["examples"][0])

        status, body, _ = self.request("GET", EXAMPLE_PATH)
        self.assertEqual(status, 200, body)
        detail = body["example"]
        self.assertEqual(detail["coverCard"], expected_cover)
        self.assertEqual([item["imageUrl"] for item in detail["items"]],
                         [example["items"][0]["imageUrl"], None, cover["imageUrl"]])
        self.assertEqual(detail["items"][2]["mappingStatus"], "pending")
        self.assertEqual(detail["items"][2]["legalityStatus"], "unknown")
        self.assertIsNone(detail["items"][2]["preferredPrintId"])

        cookie, _ = self.register()
        status, body, _ = self.request("POST", EXAMPLE_PATH + "/compare", {"mode": "preserve"}, cookie)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["example"], detail)
        self.assertEqual(body["summary"], dict(listedCopies=60, matchedCopies=4, unmappedCopies=56,
                         knownMissingCopies=4, coverageComplete=False))
        self.assertEqual(body["rows"], [
            dict(playableId="test:a", name="Synthetic Basic", required=4,
                 owned=0, reserved=0, available=0, missing=4),
        ])

    def test_deck_example_invalid_optional_images_do_not_hide_lines(self):
        example = synthetic_deck_example()
        item = example["items"][0]
        bad_urls = (
            None, 42, "", "/card.png", "//images.example.invalid/card.png",
            "http://images.example.invalid/card.png", "data:image/png;base64,test",
            "javascript:alert(1)", "https:///card.png",
            "https://viewer:password@images.example.invalid/card.png",
            "https://[broken/card.png", "https://images.example.invalid:wrong/card.png",
            "https://images.example.invalid\\card.png",
            "https://images.example.invalid/card name.png",
            "\x00https://images.example.invalid/card.png",
        )
        example["items"] = [
            dict(item, quantity=1, imageUrl=url, number=str(index),
                 sourceCardUrl=f"https://example.invalid/test/card/{index}")
            for index, url in enumerate(bad_urls)
        ]
        example["coverCardSourceUrl"] = example["items"][-1]["sourceCardUrl"]
        self.write_example(example)

        status, body, _ = self.request("GET", EXAMPLE_PATH)
        self.assertEqual(status, 200, body)
        detail = body["example"]
        self.assertIsNone(detail["coverCard"])
        self.assertEqual([item["imageUrl"] for item in detail["items"]], [None] * len(bad_urls))
        self.assertEqual(detail["matchedCopies"], len(bad_urls))

    def test_deck_example_cover_requires_a_unique_reference_in_its_own_list(self):
        example = synthetic_deck_example()
        item = example["items"][0]
        item["imageUrl"] = "https://images.example.invalid/test/01.png"
        other = synthetic_deck_example()
        other["id"] = "test:other-example"
        other_item = other["items"][0]
        other_item.update(sourceCardUrl="https://example.invalid/test/card/other",
                          imageUrl="https://images.example.invalid/test/other.png")
        for reference in (None, other_item["sourceCardUrl"], item["sourceCardUrl"] + "/"):
            with self.subTest(reference=reference):
                example["coverCardSourceUrl"] = reference
                self.write("deck_examples.json", dict(schemaVersion=1, examples=[example, other]))
                status, body, _ = self.request("GET", EXAMPLE_PATH)
                self.assertEqual(status, 200, body)
                self.assertIsNone(body["example"]["coverCard"])
                self.assertEqual(body["example"]["items"][0]["imageUrl"], item["imageUrl"])
        example["coverCardSourceUrl"] = item["sourceCardUrl"]
        example["items"].append(dict(item, imageUrl="https://images.example.invalid/test/second.png"))
        self.write_example(example)
        status, body, _ = self.request("GET", EXAMPLE_PATH)
        self.assertEqual(status, 200, body)
        self.assertIsNone(body["example"]["coverCard"])

    def test_deck_example_compare_aggregates_physical_copies_and_simulates_reservations(self):
        self.write_example(synthetic_deck_example())
        catalog = json.loads((self.data_dir / "cards.json").read_text(encoding="utf-8"))
        next(card for card in catalog["cardPrints"] if card["id"] == "test:p2")["legality"]["status"] = "unknown"
        self.write("cards.json", catalog)
        cookie, _ = self.register()
        self.put_collection(cookie)
        self.put_collection(cookie, quantity=1, print_id="test:p2")
        self.put_collection(cookie, quantity=4, print_id="test:p3")
        current, _ = self.create_deck(cookie, qty=2)
        other, _ = self.create_deck(cookie, qty=1)
        other_reservation = f"/decks/{other['id']}/reservation"
        self.assertEqual(self.request("PUT", other_reservation, {"preserved": True}, cookie)[0], 200)
        before = self.request("GET", "/collection", cookie=cookie)[1]

        payload = dict(currentDeckId=current["id"], mode="preserve")
        path = EXAMPLE_PATH + "/compare"
        status, preserved, _ = self.request("POST", path, payload, cookie)
        self.assertEqual(status, 200, preserved)
        self.assertEqual(preserved["mode"], "preserve")
        self.assertEqual(preserved["rows"], [
            dict(playableId="test:a", name="Synthetic Basic", required=4,
                 owned=4, reserved=3, available=1, missing=3),
        ])
        self.assertEqual(preserved["summary"], dict(listedCopies=60, matchedCopies=4,
                         unmappedCopies=56, knownMissingCopies=3, coverageComplete=False))
        self.assertEqual(preserved["example"], self.request("GET", EXAMPLE_PATH)[1]["example"])
        self.assertEqual(self.request("GET", "/collection", cookie=cookie)[1], before)

        current_reservation = f"/decks/{current['id']}/reservation"
        self.assertEqual(self.request("PUT", current_reservation, {"preserved": True}, cookie)[0], 200)
        before = self.request("GET", "/collection", cookie=cookie)[1]
        self.assertEqual(self.request("POST", path, payload, cookie)[1], preserved)
        payload["mode"] = "dismantle"
        status, dismantled, _ = self.request("POST", path, payload, cookie)
        self.assertEqual(status, 200, dismantled)
        self.assertEqual(dismantled["mode"], "dismantle")
        row = dismantled["rows"][0]
        self.assertEqual((row["reserved"], row["available"], row["missing"]), (1, 3, 1))
        self.assertEqual(dismantled["summary"]["knownMissingCopies"], 1)
        self.assertEqual(self.request("GET", "/collection", cookie=cookie)[1], before)

    def test_deck_example_compare_auth_target_and_inventory_are_scoped(self):
        self.write_example(synthetic_deck_example())
        path = EXAMPLE_PATH + "/compare"
        cookie, owner = self.register()
        foreign, _ = self.register("other")
        self.put_collection(cookie)
        deck, _ = self.create_deck(cookie, qty=4)
        payload = dict(mode="preserve", userId=owner["id"], currentDeckId=deck["id"])
        for session, body, expected in (
            (None, payload, (401, "AUTH_REQUIRED")),
            (foreign, payload, (404, "DECK_NOT_FOUND")),
            (cookie, payload, (409, "INSUFFICIENT_COLLECTION")),
            (cookie, {"mode": "invalid"}, (400, "INVALID_MODE")),
            (cookie, {"mode": "preserve", "currentDeckId": False}, (400, "INVALID_DECK_ID")),
        ):
            status, response, _ = self.request("POST", path, body, session)
            self.assertEqual((status, response["error"]["code"]), expected)
        self.assertEqual(self.request("POST", "/deck-examples/absent/compare", payload, cookie)[0], 404)
        result = self.request("POST", path, dict(mode="dismantle", userId=owner["id"]), foreign)[1]
        self.assertEqual((result["rows"][0]["owned"], result["summary"]["knownMissingCopies"]), (0, 4))
        self.assertEqual(self.request("PUT", EXAMPLE_PATH, {}, cookie)[0], 404)

    def test_deck_examples_reload_and_report_only_real_coverage(self):
        example = synthetic_deck_example()
        for item in example["items"]:
            item.update(mappingStatus="pending")
        self.write_example(example)
        cookie, _ = self.register()
        path = EXAMPLE_PATH + "/compare"
        result = self.request("POST", path, {"mode": "preserve"}, cookie)[1]
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["summary"], dict(listedCopies=60, matchedCopies=0,
                         unmappedCopies=60, knownMissingCopies=0, coverageComplete=False))

        example["items"] = [dict(example["items"][0], quantity=60, mappingStatus="matched")]
        self.write_example(example)
        complete = self.request("POST", path, {"mode": "preserve"}, cookie)[1]
        self.assertEqual(complete["summary"], dict(listedCopies=60, matchedCopies=60,
                         unmappedCopies=0, knownMissingCopies=60, coverageComplete=True))
        self.assertEqual(complete["example"]["items"][0]["legalityStatus"], "unknown")

        source = self.data_dir / "deck_examples.json"
        source.write_text("{invalid", encoding="utf-8")
        status, result, _ = self.request("GET", "/deck-examples")
        self.assertEqual((status, result["error"]["code"]), (503, "DECK_EXAMPLES_UNAVAILABLE"))
        self.assertEqual(self.request("GET", "/decks")[0], 200)
        source.unlink()
        self.assertEqual(self.request("GET", "/deck-examples")[1], {"examples": []})
        self.assertEqual(self.request("GET", EXAMPLE_PATH)[0], 404)

    def test_concurrent_reservations_atomic_and_collection_floor(self):
        cookie, _ = self.register()
        lot = self.put_collection(cookie)
        deck1, _ = self.create_deck(cookie)
        deck2, _ = self.create_deck(cookie)
        def reserve(deck):
            return self.request("PUT", f"/decks/{deck['id']}/reservation", dict(preserved=True), cookie)[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(reserve, (deck1, deck2)))
        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(self.request("GET", "/collection", cookie=cookie)[1]["items"][0]["reserved"], 2)
        self.assertEqual(self.request("PUT", "/collection", dict(printId="test:p1", quantity=1), cookie)[0], 409)
        selected = deck1 if statuses[0] == 200 else deck2
        status = self.request("PUT", f"/decks/{selected['id']}/reservation", dict(preserved=True, items=[dict(collectionItemId=lot["id"], quantity=4)]), cookie)[0]
        self.assertEqual(status, 409)
        self.assertEqual(self.request("GET", "/collection", cookie=cookie)[1]["items"][0]["reserved"], 2)
        self.request("DELETE", f"/decks/{selected['id']}", {}, cookie)
        self.assertEqual(self.request("PUT", "/collection", dict(printId="test:p1", quantity=0), cookie)[0], 200)

    def test_privacy_publication_revocation_and_owner_authorization(self):
        cookie, _ = self.register()
        foreign, _ = self.register("other")
        deck, payload = self.create_deck(cookie, qty=4, public=True)
        path = f"/decks/{deck['id']}"
        self.assertEqual(self.request("GET", path)[0], 200)
        self.assertEqual(self.request("PUT", path, payload, foreign)[0], 404)
        self.assertEqual(self.request("DELETE", path, {}, foreign)[0], 404)
        self.assertEqual(self.request("PUT", path + "/reservation", dict(preserved=True), foreign)[0], 404)
        payload["visibility"] = "private"
        self.assertEqual(self.request("PUT", path, payload, cookie)[0], 200)
        self.assertEqual(self.request("GET", path, cookie=foreign)[0], 404)
        self.assertEqual(self.request("GET", path)[0], 404)
        self.assertEqual(self.request("GET", "/decks", cookie=foreign)[1]["decks"], [])
        self.assertEqual(self.request("POST", "/compare", dict(targetDeckId=deck["id"], mode="preserve"), foreign)[0], 404)

    def test_invalid_private_draft_publication_and_reserved_edit(self):
        cookie, _ = self.register()
        deck, payload = self.create_deck(cookie)
        payload["visibility"] = "public"
        status, error, _ = self.request("PUT", f"/decks/{deck['id']}", payload, cookie)
        self.assertEqual(status, 422)
        self.assertFalse(error["error"]["details"]["validation"]["valid"])
        self.put_collection(cookie)
        self.request("PUT", f"/decks/{deck['id']}/reservation", dict(preserved=True), cookie)
        payload["visibility"] = "private"
        payload["items"][0]["quantity"] = 3
        self.assertEqual(self.request("PUT", f"/decks/{deck['id']}", payload, cookie)[0], 409)

    def test_quotes_private_and_validated(self):
        cookie, _ = self.register()
        other, _ = self.register("other")
        payload = dict(printId="test:p1", amountCents=800, currency="BRL", provider="SYNTHETIC TEST ONLY", quotedAt="2026-01-01")
        self.assertEqual(self.request("POST", "/prices", payload, cookie)[0], 201)
        comparison = dict(items=[dict(playableId="test:a", quantity=4)], mode="dismantle")
        self.assertEqual(self.request("POST", "/compare", comparison, cookie)[1]["summary"]["knownCostCents"], 3200)
        result = self.request("POST", "/compare", comparison, other)[1]
        self.assertIsNone(result["rows"][0]["priceSource"])
        self.assertFalse(result["summary"]["complete"])
        for key, value in (("currency", "USD"), ("amountCents", -1), ("amountCents", True), ("quotedAt", "2999-01-01"), ("sourceUrl", "javascript:alert(1)")):
            self.assertEqual(self.request("POST", "/prices", dict(payload, **{key: value}), cookie)[0], 400)

    def test_persistence_across_server_restart(self):
        cookie, _ = self.register()
        self.put_collection(cookie)
        deck, _ = self.create_deck(cookie)
        self.request("PUT", f"/decks/{deck['id']}/reservation", dict(preserved=True), cookie)
        self.stop()
        self.start()
        self.assertEqual(self.request("GET", "/auth/me", cookie=cookie)[0], 200)
        self.assertEqual(self.request("GET", "/collection", cookie=cookie)[1]["items"][0]["reserved"], 2)
        self.assertEqual(self.request("GET", f"/decks/{deck['id']}", cookie=cookie)[0], 200)

    def test_import_errors_validation_and_no_implicit_save(self):
        cookie, _ = self.register()
        result = self.request("POST", "/decks/import", dict(text="4 test:p1\n56 test:pe"), cookie)
        self.assertTrue(result[1]["validation"]["valid"])
        result = self.request("POST", "/decks/import", dict(text="4 Missing TST 999"), cookie)
        self.assertEqual(result[1]["errors"][0]["line"], 1)
        self.assertFalse(result[1]["validation"]["valid"])
        self.assertEqual(self.request("GET", "/decks", cookie=cookie)[1]["decks"], [])

    def test_reload_invalid_catalog_keeps_previous_and_signals_pending(self):
        self.assertEqual(len(self.request("GET", "/catalog?q=synthetic&set=TST")[1]["cards"]), 4)
        self.write("cards.json", dict(schemaVersion=1, playableCards=[], cardPrints=[dict(id="bad", playableId="unknown")]))
        result = self.request("GET", "/catalog")[1]
        self.assertEqual(len(result["cards"]), 4)
        self.assertIn("cards.json", result["pendingImports"])

    def test_seed_ingest_rejects_unmapped_and_keeps_previous(self):
        seed = dict(id="test:seed", name="SYNTHETIC DEMO", author="TEST ONLY", archetype="Synthetic", formatId="standard-br", origin="demo", visibility="public", sourceUrl=None, tournament=None, notes="TEST ONLY", items=[dict(playableId="test:a", quantity=4), dict(playableId="test:e", quantity=56)])
        self.write("decks.json", dict(schemaVersion=1, coverage="SYNTHETIC ONLY", decks=[seed]))
        result = self.request("GET", "/decks")[1]["decks"][0]
        self.assertEqual((result["id"], result["ownerId"], result["origin"]), ("test:seed", None, "demo"))
        seed["items"][0]["playableId"] = "missing"
        self.write("decks.json", dict(schemaVersion=1, coverage="INVALID", decks=[seed]))
        self.assertEqual(self.request("GET", "/decks")[1]["decks"][0]["items"][0]["playableId"], "test:a")

    def test_csrf_json_content_type_and_static_traversal(self):
        self.assertEqual(self.request("POST", "/auth/register", {}, headers={"Origin": "https://evil.invalid"})[0], 403)
        self.assertEqual(self.request("GET", "/health", headers={"Host": "evil.invalid"})[0], 403)
        self.assertEqual(self.request("POST", "/auth/register", "{", raw=True)[0], 400)
        self.assertEqual(self.request("POST", "/auth/register", "[]", raw=True)[0], 400)
        self.assertEqual(self.request("POST", "/auth/register", {}, headers={"Content-Type": "text/plain"})[0], 415)
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        for path, expected in (("/?deck=test", 200), ("/../test.sqlite3", 404), ("/%2e%2e/test.sqlite3", 404), ("/app/service.py", 404)):
            connection.request("GET", path)
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, expected, path)
        connection.close()

    def test_factory_ephemeral_port_and_missing_catalog(self):
        server = create_server(port=0, db_path=self.root / 'empty.sqlite3', data_dir=self.root / 'absent', web_dir=self.web)
        try:
            self.assertGreater(server.server_port, 0)
            status, body, _ = server.service.handle('GET', '/catalog')
            self.assertEqual((status, body['cards']), (200, []))
            self.assertEqual(server.service.handle('GET', '/decks')[1]['decks'], [])
        finally:
            server.server_close()
            server.service.close()

    def test_malformed_ids_quantities_and_owner_injection_are_controlled(self):
        cookie, user = self.register()
        for payload in (dict(items=[dict(playableId='test:a', quantity=True)], mode='preserve'),
                        dict(targetDeckId=['not-an-id'], mode='preserve'),
                        dict(items=[], currentDeckId={'bad': 'id'}, mode='preserve')):
            self.assertEqual(self.request('POST', '/compare', payload, cookie)[0], 400)
        self.assertEqual(self.request('POST', '/decks/validate', dict(items=[dict(playableId='missing', quantity=1)]), cookie)[0], 422)
        payload = dict(name='SYNTHETIC INJECTION TEST', visibility='private', items=[], ownerId='other', origin='tournament', author='forged')
        result = self.request('POST', '/decks', payload, cookie)
        self.assertEqual(result[0], 201)
        self.assertEqual((result[1]['deck']['ownerId'], result[1]['deck']['origin'], result[1]['deck']['author']), (user['id'], 'community', user['username']))
        self.assertEqual(self.request('GET', '/health')[0], 200)

    def test_two_service_connections_cannot_overallocate(self):
        cookie, _ = self.register()
        self.put_collection(cookie)
        first, _ = self.create_deck(cookie)
        second, _ = self.create_deck(cookie)
        independent = Service(self.db_path, self.data_dir)
        token = cookie.split('=', 1)[1]
        def reserve(pair):
            service, deck = pair
            try:
                return service.handle('PUT', '/decks/' + deck['id'] + '/reservation', dict(preserved=True), token)[0]
            except Exception as exc:
                from app.domain import APIError
                if isinstance(exc, APIError):
                    return exc.status
                raise
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(reserve, [(self.service, first), (independent, second)]))
            self.assertEqual(sorted(statuses), [200, 409])
            self.assertEqual(self.request('GET', '/collection', cookie=cookie)[1]['items'][0]['reserved'], 2)
        finally:
            independent.close()

