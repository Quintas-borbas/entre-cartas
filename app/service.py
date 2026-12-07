"""Persist�ncia SQLite e autoriza��o. Todas as opera��es usam uma transa��o."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlparse

from .db import connect
from .deck_examples import compare_example, load_examples
from .domain import (APIError, allocate, compare, fail, fold, import_text, integer,
                     legal_print, normalize_items, validate_deck)

ROOT = Path(__file__).resolve().parent.parent
SESSION_SECONDS = 7 * 24 * 60 * 60
PASSWORD_ITERATIONS = 600000


def now():
    return datetime.now(timezone.utc).isoformat()


def uid(prefix):
    return prefix + secrets.token_hex(16)


def text_field(payload, name, default=None, maximum=200):
    value = payload.get(name, default)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        fail(400, "INVALID_FIELD", f"{name} deve ser texto n�o vazio de at� {maximum} caracteres.")
    return value.strip()


def source_url(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > 2048:
        fail(400, "INVALID_URL", "URL de fonte inv�lida.")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password:
        fail(400, "INVALID_URL", "A fonte deve ser uma URL HTTP(S).")
    return value


def password_hash(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def password_matches(password, encoded):
    algorithm, iterations, salt, digest = encoded.split("$")
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations)).hex()
    return algorithm == "pbkdf2_sha256" and hmac.compare_digest(actual, digest)


class Service:
    def __init__(self, db_path=None, data_dir=None):
        self.db_path = str(db_path or os.environ.get("TCG_DB_PATH") or ROOT / "var" / "tcg.sqlite3")
        self.db = connect(self.db_path)
        self.lock = threading.RLock()
        self.data_dir = Path(data_dir or os.environ.get("TCG_DATA_DIR") or ROOT / "data")
        self.fingerprints = {}
        self.playables = {r["id"]: json.loads(r["payload"]) for r in self.db.execute("SELECT * FROM playable_cards")}
        self.prints = {r["id"]: json.loads(r["payload"]) for r in self.db.execute("SELECT * FROM card_prints")}
        self.formats = {r["id"]: json.loads(r["payload"]) for r in self.db.execute("SELECT * FROM formats")}
        self.coverage = "Cat�logo amostral ainda n�o carregado; cobertura pendente."
        self.deck_coverage = "Nenhuma lista de torneio verificada carregada."
        self.sources = []
        self.diagnostics = {}
        with self.db:
            self.reload_data()

    def close(self):
        with self.lock:
            self.db.close()

    @staticmethod
    def indexed(rows, label):
        if not isinstance(rows, list):
            raise ValueError(f"{label} deve ser lista")
        result = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
                raise ValueError(f"{label}: ID ausente")
            if row["id"] in result:
                raise ValueError(f"{label}: ID duplicado {row['id']}")
            result[row["id"]] = row
        return result

    def reload_data(self):
        for filename in ("cards.json", "formats.json", "decks.json"):
            path = self.data_dir / filename
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            fingerprint = (stat.st_mtime_ns, stat.st_size)
            # Tenta novamente decks quando o cat�logo muda, mesmo sem editar decks.json.
            if filename == "decks.json":
                fingerprint += (self.fingerprints.get("cards.json"), self.fingerprints.get("formats.json"))
            if self.fingerprints.get(filename) == fingerprint:
                continue
            self.fingerprints[filename] = fingerprint
            self.db.execute("SAVEPOINT ingest")
            old = (self.playables, self.prints, self.formats, self.coverage, self.sources, self.deck_coverage)
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict) or data.get("schemaVersion") != 1:
                    raise ValueError("schemaVersion deve ser 1")
                if filename == "cards.json":
                    playables = self.indexed(data.get("playableCards"), "playableCards")
                    prints = self.indexed(data.get("cardPrints"), "cardPrints")
                    for card in playables.values():
                        if not isinstance(card.get("name"), str) or not card["name"].strip():
                            raise ValueError("Identidade sem nome")
                        if card.get("category") not in ("pokemon", "trainer", "energy"):
                            raise ValueError("Categoria desconhecida")
                    for card in prints.values():
                        if card.get("playableId") not in playables:
                            raise ValueError(f"Impress�o sem identidade: {card['id']}")
                        for key in ("name", "setCode", "number"):
                            if not isinstance(card.get(key), str):
                                raise ValueError(f"Impress�o sem {key}")
                        if card.get("legality") is not None and not isinstance(card["legality"], dict):
                            raise ValueError("Legalidade deve ser objeto")
                    for table, rows in (("playable_cards", playables), ("card_prints", prints)):
                        for key, row in rows.items():
                            payload = json.dumps(row, ensure_ascii=False)
                            if table == "playable_cards":
                                self.db.execute("INSERT INTO playable_cards VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload", (key, payload))
                            else:
                                self.db.execute("INSERT INTO card_prints VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET playable_id=excluded.playable_id,payload=excluded.payload", (key, row["playableId"], payload))
                    self.playables, self.prints = playables, prints
                    self.coverage = str(data.get("coverage", "Cobertura n�o declarada; pendente."))
                    self.sources = data.get("sources", [])
                elif filename == "formats.json":
                    formats = self.indexed(data.get("formats"), "formats")
                    for key, row in formats.items():
                        self.db.execute("INSERT INTO formats VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload", (key, json.dumps(row, ensure_ascii=False)))
                    self.formats = formats
                else:
                    decks = self.indexed(data.get("decks"), "decks")
                    normalized = []
                    for deck in decks.values():
                        if deck.get("origin") not in ("tournament", "demo") or deck.get("visibility") != "public":
                            raise ValueError("Seed exige origem tournament/demo e visibilidade p�blica")
                        if not isinstance(deck.get("name"), str) or not deck.get("name") or not isinstance(deck.get("author"), str):
                            raise ValueError("Seed sem nome/autoria")
                        if deck["origin"] == "tournament":
                            tournament = deck.get("tournament")
                            if not source_url(deck.get("sourceUrl")) or not isinstance(tournament, dict) or not all(tournament.get(k) for k in ("name", "date", "placement", "url")):
                                raise ValueError("Torneio sem fonte, data ou coloca��o")
                            datetime.fromisoformat(tournament["date"])
                            source_url(tournament["url"])
                        items = normalize_items(deck.get("items"), self.playables, self.prints)
                        validation = self.validation(items, deck.get("formatId"))
                        if not validation["valid"]:
                            raise ValueError(f"Seed {deck['id']} com valida��o pendente: {validation['errors']}")
                        collision = self.db.execute("SELECT seed FROM decks WHERE id=?", (deck["id"],)).fetchone()
                        if collision and not collision["seed"]:
                            raise ValueError("ID de seed colide com deck de usu�rio")
                        normalized.append((deck, items))
                    self.db.execute("DELETE FROM decks WHERE seed=1")
                    for deck, items in normalized:
                        self.db.execute("INSERT INTO decks(id,owner_id,name,archetype,format_id,origin,visibility,author,source_url,tournament,notes,seed) VALUES (?,NULL,?,?,?,?,?,?,?,?,?,1)",
                                        (deck["id"], deck["name"], deck.get("archetype", ""), deck["formatId"], deck["origin"], "public", deck["author"], deck.get("sourceUrl"), json.dumps(deck.get("tournament")), deck.get("notes", "")))
                        self.replace_items(deck["id"], items)
                    self.deck_coverage = str(data.get("coverage", "Cobertura n�o declarada."))
                self.db.execute("RELEASE ingest")
                self.diagnostics.pop(filename, None)
                self.db.execute("INSERT INTO imports(source,imported_at,state,detail) VALUES (?,?,?,?)", (filename, now(), "loaded", "Arquivo local validado estruturalmente; legalidade permanece expl�cita por impress�o."))
            except (ValueError, TypeError, KeyError, AttributeError, OSError, APIError, sqlite3.IntegrityError) as exc:
                self.db.execute("ROLLBACK TO ingest")
                self.db.execute("RELEASE ingest")
                (self.playables, self.prints, self.formats, self.coverage, self.sources, self.deck_coverage) = old
                self.diagnostics[filename] = str(exc)
                self.db.execute("INSERT INTO imports(source,imported_at,state,detail) VALUES (?,?,?,?)", (filename, now(), "pending", str(exc)))

    def validation(self, items, format_id):
        return validate_deck(items, self.playables, self.prints, self.formats, format_id)

    def user_for_token(self, token):
        if not token or len(token) > 512:
            return None
        row = self.db.execute("SELECT u.id,u.username FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token_hash=? AND s.expires_at>?", (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
        return dict(row) if row else None

    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        self.db.execute("DELETE FROM sessions WHERE expires_at<=?", (time.time(),))
        self.db.execute("INSERT INTO sessions VALUES (?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), user_id, time.time() + SESSION_SECONDS))
        return token

    def deck(self, deck_id, user=None, owner=False):
        if not isinstance(deck_id, str) or not deck_id or len(deck_id) > 200:
            fail(400, "INVALID_DECK_ID", "ID do deck inv�lido.")
        row = self.db.execute("SELECT * FROM decks WHERE id=?", (deck_id,)).fetchone()
        user_id = user["id"] if user else None
        if not row or (owner and (not user_id or row["owner_id"] != user_id)) or (row["visibility"] != "public" and (not user_id or row["owner_id"] != user_id)):
            fail(404, "DECK_NOT_FOUND", "Deck n�o encontrado.")
        items = [dict(playableId=r["playable_id"], quantity=r["quantity"], preferredPrintId=r["preferred_print_id"])
                 for r in self.db.execute("SELECT * FROM deck_items WHERE deck_id=? ORDER BY position", (deck_id,))]
        return dict(id=row["id"], ownerId=row["owner_id"], name=row["name"], archetype=row["archetype"],
                    formatId=row["format_id"], origin=row["origin"], visibility=row["visibility"], author=row["author"],
                    sourceUrl=row["source_url"], tournament=json.loads(row["tournament"]) if row["tournament"] else None,
                    notes=row["notes"], items=items, validation=self.validation(items, row["format_id"]))

    def replace_items(self, deck_id, items):
        self.db.execute("DELETE FROM deck_items WHERE deck_id=?", (deck_id,))
        self.db.executemany("INSERT INTO deck_items VALUES (?,?,?,?,?)", [(deck_id, i, item["playableId"], item["quantity"], item.get("preferredPrintId")) for i, item in enumerate(items)])

    def collection(self, user_id):
        return [dict(id=r["id"], printId=r["print_id"], quantity=r["quantity"], condition=r["condition"])
                for r in self.db.execute("SELECT * FROM collection_items WHERE user_id=? ORDER BY print_id,condition,id", (user_id,))]

    def reserved(self, user_id, exclude=None):
        return Counter({r["collection_item_id"]: r["qty"] for r in self.db.execute(
            "SELECT r.collection_item_id,SUM(r.quantity) qty FROM deck_reservations r JOIN decks d ON r.deck_id=d.id WHERE d.owner_id=? AND (? IS NULL OR r.deck_id<>?) GROUP BY r.collection_item_id", (user_id, exclude, exclude))})

    def reservation(self, deck_id):
        items = [dict(collectionItemId=r["collection_item_id"], quantity=r["quantity"]) for r in self.db.execute("SELECT * FROM deck_reservations WHERE deck_id=? ORDER BY collection_item_id", (deck_id,))]
        return dict(deckId=deck_id, preserved=bool(items), items=items)

    def comparison_inventory(self, user, current_id, mode):
        user_id = user["id"]
        collection = self.collection(user_id)
        current = self.deck(current_id, user, owner=True) if current_id else None
        reserved = self.reserved(user_id, exclude=current_id if mode == "dismantle" else None)
        if mode == "preserve" and current and not self.reservation(current_id)["preserved"]:
            allocations = allocate(current["items"], collection, reserved, self.prints, current["formatId"])
            for allocation in allocations:
                reserved[allocation["collectionItemId"]] += allocation["quantity"]
        return collection, reserved

    def deck_examples(self, method, parts, payload, user):
        listing = method == "GET" and len(parts) == 1
        detail = method == "GET" and len(parts) == 2
        comparison = method == "POST" and len(parts) == 3 and parts[2] == "compare"
        if not (listing or detail or comparison):
            fail(404, "ENDPOINT_NOT_FOUND", "Endpoint n�o encontrado.")
        if comparison and user is None:
            fail(401, "AUTH_REQUIRED", "Entre na sua conta para continuar.")
        examples = load_examples(self.data_dir, self.playables, self.prints)
        if listing:
            return {"examples": [{key: value for key, value in example.items() if key != "items"}
                                 for example in examples.values()]}
        example = examples.get(parts[1])
        if example is None:
            fail(404, "DECK_EXAMPLE_NOT_FOUND", "Exemplo de torneio n�o encontrado.")
        if detail:
            return {"example": example}
        mode = payload.get("mode")
        if mode not in ("preserve", "dismantle"):
            fail(400, "INVALID_MODE", "mode deve ser preserve ou dismantle.")
        current_id = payload.get("currentDeckId")
        if current_id is not None and (not isinstance(current_id, str) or not current_id):
            fail(400, "INVALID_DECK_ID", "ID do deck inv�lido.")
        collection, reserved = self.comparison_inventory(user, current_id, mode)
        return compare_example(example, collection, reserved, self.playables, self.prints, mode)

    def quote_rows(self, user_id):
        return [dict(id=r["id"], printId=r["print_id"], amountCents=r["amount_cents"], currency=r["currency"],
                     provider=r["provider"], quotedAt=r["quoted_at"], sourceUrl=r["source_url"],
                     condition=r["condition"], manual=bool(r["manual"]))
                for r in self.db.execute("SELECT * FROM price_quotes WHERE user_id=? ORDER BY rowid", (user_id,))]

    def handle(self, method, path, payload=None, token=None, query=None):
        if payload is not None and not isinstance(payload, dict):
            fail(400, "INVALID_JSON", "O corpo JSON deve ser um objeto.")
        with self.lock, self.db:
            self.reload_data()
            # Commit da ingest�o � independente da eventual rejei��o da opera��o do usu�rio.
            self.db.commit()
            self.db.execute("BEGIN IMMEDIATE")
            return self._handle(method, path.rstrip("/") or "/", payload or {}, token, query or {})

    def _handle(self, method, path, payload, token, query):
        if not isinstance(payload, dict):
            fail(400, "INVALID_JSON", "O corpo JSON deve ser um objeto.")
        user = self.user_for_token(token)
        headers = {}
        if method == "GET" and path == "/health":
            return 200, dict(status="ok", catalogPrints=len(self.prints), seedDecks=self.db.execute("SELECT count(*) FROM decks WHERE seed=1").fetchone()[0], pendingImports=self.diagnostics), headers
        if method == "GET" and path == "/catalog":
            q, set_code = fold(query.get("q", "")), fold(query.get("set", ""))
            cards = []
            for card in self.prints.values():
                haystack = " ".join(str(card.get(key, "")) for key in ("name", "setCode", "setName", "number", "id"))
                if q and q not in fold(haystack) or set_code and fold(card.get("setCode")) != set_code:
                    continue
                cards.append(dict(card, playableCard=self.playables[card["playableId"]]))
            return 200, dict(cards=cards, coverage=self.coverage, sources=self.sources, pendingImports=self.diagnostics), headers
        if method == "GET" and path == "/formats":
            return 200, {"formats": list(self.formats.values())}, headers
        if method == "POST" and path in ("/auth/register", "/auth/login"):
            username = text_field(payload, "username", maximum=40)
            password = payload.get("password")
            if len(username) < 3 or not isinstance(password, str) or not 8 <= len(password) <= 1024:
                fail(400, "INVALID_CREDENTIALS", "Username exige 3-40 caracteres; senha exige 8-1024.")
            if path.endswith("register"):
                user = dict(id=uid("user:"), username=username)
                try:
                    self.db.execute("INSERT INTO users VALUES (?,?,?,?,?)", (user["id"], username, username.casefold(), password_hash(password), now()))
                except sqlite3.IntegrityError:
                    fail(409, "USERNAME_EXISTS", "Nome de usu�rio j� cadastrado.")
            else:
                row = self.db.execute("SELECT * FROM users WHERE username_key=?", (username.casefold(),)).fetchone()
                if not row:
                    # O mesmo custo para usu�rio inexistente evita enumera��o por tempo de hash.
                    password_hash(password)
                    fail(401, "INVALID_CREDENTIALS", "Usu�rio ou senha incorretos.")
                if not password_matches(password, row["password_hash"]):
                    fail(401, "INVALID_CREDENTIALS", "Usu�rio ou senha incorretos.")
                user = dict(id=row["id"], username=row["username"])
            if token:
                self.db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
            session = self.create_session(user["id"])
            headers["Set-Cookie"] = f"tcg_session={session}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECONDS}"
            return (201 if path.endswith("register") else 200), {"user": user}, headers
        if method == "POST" and path == "/auth/logout":
            if token:
                self.db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
            headers["Set-Cookie"] = "tcg_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
            return 200, {"ok": True}, headers
        if method == "GET" and path == "/decks":
            rows = self.db.execute("SELECT id FROM decks WHERE visibility='public' OR owner_id=? ORDER BY name,id", (user["id"] if user else None,)).fetchall()
            decks = [self.deck(row["id"], user) for row in rows]
            if query.get("archetype"):
                decks = [d for d in decks if fold(query["archetype"]) in fold(d["archetype"])]
            if query.get("tournament"):
                decks = [d for d in decks if fold(query["tournament"]) in fold((d["tournament"] or {}).get("name", ""))]
            return 200, {"decks": decks, "coverage": self.deck_coverage}, headers
        parts = path.strip("/").split("/")
        if parts[0] == "deck-examples":
            return 200, self.deck_examples(method, parts, payload, user), headers
        if method == "GET" and len(parts) == 2 and parts[0] == "decks":
            return 200, {"deck": self.deck(parts[1], user)}, headers
        if user is None:
            fail(401, "AUTH_REQUIRED", "Entre na sua conta para continuar.")
        user_id = user["id"]
        if method == "GET" and path == "/auth/me":
            return 200, {"user": user}, headers
        if method == "GET" and path == "/collection":
            items, reserved = self.collection(user_id), self.reserved(user_id)
            for item in items:
                item["reserved"] = reserved[item["id"]]
            ids = [row[0] for row in self.db.execute("SELECT DISTINCT r.deck_id FROM deck_reservations r JOIN decks d ON r.deck_id=d.id WHERE d.owner_id=?", (user_id,))]
            return 200, dict(items=items, reservations=[self.reservation(i) for i in ids]), headers
        if method == "PUT" and path == "/collection":
            print_id = payload.get("printId")
            if not isinstance(print_id, str) or print_id not in self.prints:
                fail(422, "UNKNOWN_PRINT", "Impress�o n�o encontrada no cat�logo.")
            qty = integer(payload.get("quantity"), "quantity")
            condition = text_field(payload, "condition", "unspecified", 100)
            row = self.db.execute("SELECT * FROM collection_items WHERE user_id=? AND print_id=? AND condition=?", (user_id, print_id, condition)).fetchone()
            item_id = row["id"] if row else uid("lot:")
            reserved = self.reserved(user_id)[item_id]
            if qty < reserved:
                fail(409, "COLLECTION_RESERVED", "Libere as reservas antes de reduzir esta quantidade.", {"reserved": reserved})
            if not qty:
                self.db.execute("DELETE FROM collection_items WHERE id=?", (item_id,))
            elif row:
                self.db.execute("UPDATE collection_items SET quantity=? WHERE id=?", (qty, item_id))
            else:
                self.db.execute("INSERT INTO collection_items VALUES (?,?,?,?,?)", (item_id, user_id, print_id, qty, condition))
            return 200, {"item": dict(id=item_id, printId=print_id, quantity=qty, condition=condition, reserved=reserved)}, headers
        if method == "POST" and path == "/decks/import":
            return 200, import_text(payload.get("text"), self.playables, self.prints, self.formats, payload.get("formatId", "standard-br")), headers
        if method == "POST" and path == "/decks/validate":
            items = normalize_items(payload.get("items"), self.playables, self.prints)
            return 200, {"validation": self.validation(items, payload.get("formatId", "standard-br"))}, headers
        if method == "POST" and path == "/decks" or method == "PUT" and len(parts) == 2 and parts[0] == "decks":
            existing = self.deck(parts[1], user, owner=True) if method == "PUT" else None
            name = text_field(payload, "name", maximum=200)
            visibility = payload.get("visibility", "private")
            if visibility not in ("public", "private"):
                fail(400, "INVALID_VISIBILITY", "Visibilidade deve ser public ou private.")
            format_id = text_field(payload, "formatId", "standard-br", 100)
            archetype = payload.get("archetype", "")
            if not isinstance(archetype, str) or len(archetype) > 200:
                fail(400, "INVALID_FIELD", "Arqu�tipo inv�lido.")
            items = normalize_items(payload.get("items"), self.playables, self.prints)
            validation = self.validation(items, format_id)
            if visibility == "public" and not validation["valid"]:
                fail(422, "DECK_INVALID", "Resolva as pend�ncias antes de publicar.", {"validation": validation})
            if existing and (items != existing["items"] or format_id != existing["formatId"]) and self.reservation(existing["id"])["preserved"]:
                fail(409, "DECK_RESERVED", "Libere a reserva antes de editar as cartas do deck.")
            deck_id = existing["id"] if existing else uid("deck:")
            if existing:
                self.db.execute("UPDATE decks SET name=?,archetype=?,format_id=?,visibility=? WHERE id=? AND owner_id=?", (name, archetype, format_id, visibility, deck_id, user_id))
                self.replace_items(deck_id, items)
            else:
                self.db.execute("INSERT INTO decks(id,owner_id,name,archetype,format_id,origin,visibility,author) VALUES (?,?,?,?,?,'community',?,?)", (deck_id, user_id, name, archetype, format_id, visibility, user["username"]))
                self.replace_items(deck_id, items)
            return (200 if existing else 201), {"deck": self.deck(deck_id, user), "validation": validation}, headers
        if method == "DELETE" and len(parts) == 2 and parts[0] == "decks":
            self.deck(parts[1], user, owner=True)
            self.db.execute("DELETE FROM decks WHERE id=? AND owner_id=?", (parts[1], user_id))
            return 200, {"ok": True}, headers
        if method == "PUT" and len(parts) == 3 and parts[0] == "decks" and parts[2] == "reservation":
            deck = self.deck(parts[1], user, owner=True)
            preserved = payload.get("preserved")
            if type(preserved) is not bool:
                fail(400, "INVALID_FIELD", "preserved deve ser booleano.")
            if preserved:
                collection = self.collection(user_id)
                reserved = self.reserved(user_id, exclude=deck["id"])
                if "items" not in payload:
                    allocations = allocate(deck["items"], collection, reserved, self.prints, deck["formatId"])
                else:
                    allocations = payload["items"]
                    if not isinstance(allocations, list) or len(allocations) > 1000:
                        fail(400, "INVALID_ITEMS", "items deve ser uma lista de lotes.")
                    by_id = {lot["id"]: lot for lot in collection}
                    used, got, required = Counter(), Counter(), Counter()
                    for item in deck["items"]:
                        required[item["playableId"]] += item["quantity"]
                    for item in allocations:
                        if not isinstance(item, dict) or not isinstance(item.get("collectionItemId"), str):
                            fail(400, "INVALID_ITEMS", "Lote de reserva inv�lido.")
                        lot_id = item["collectionItemId"]
                        qty = integer(item.get("quantity"), "quantity", 1)
                        lot = by_id.get(lot_id)
                        if not lot:
                            fail(404, "COLLECTION_ITEM_NOT_FOUND", "Lote n�o encontrado.")
                        card = self.prints.get(lot["printId"])
                        if not card or not legal_print(card, deck["formatId"]):
                            fail(422, "LEGALITY_UNVERIFIED", "Lote sem legalidade confirmada.")
                        used[lot_id] += qty
                        got[card["playableId"]] += qty
                        if used[lot_id] + reserved[lot_id] > lot["quantity"]:
                            fail(409, "OVERALLOCATION", "Reserva excede a quantidade dispon�vel do lote.")
                    if got != required:
                        fail(422, "RESERVATION_MISMATCH", "Reserva deve corresponder exatamente �s cartas do deck.")
                    allocations = [dict(collectionItemId=lot_id, quantity=qty) for lot_id, qty in used.items()]
                if not allocations:
                    fail(422, "EMPTY_RESERVATION", "Deck vazio n�o pode ser reservado.")
                self.db.execute("DELETE FROM deck_reservations WHERE deck_id=?", (deck["id"],))
                self.db.executemany("INSERT INTO deck_reservations VALUES (?,?,?)", [(deck["id"], a["collectionItemId"], a["quantity"]) for a in allocations])
            else:
                self.db.execute("DELETE FROM deck_reservations WHERE deck_id=?", (deck["id"],))
            return 200, {"reservation": self.reservation(deck["id"])}, headers
        if method == "POST" and path == "/compare":
            if bool(payload.get("targetDeckId")) == ("items" in payload):
                fail(400, "INVALID_TARGET", "Forne�a targetDeckId ou items, exclusivamente.")
            mode = payload.get("mode")
            if mode not in ("preserve", "dismantle"):
                fail(400, "INVALID_MODE", "mode deve ser preserve ou dismantle.")
            if payload.get("targetDeckId"):
                target = self.deck(payload["targetDeckId"], user)
                items, format_id = target["items"], target["formatId"]
            else:
                items, format_id = payload["items"], payload.get("formatId", "standard-br")
            items = normalize_items(items, self.playables, self.prints)
            collection, reserved = self.comparison_inventory(user, payload.get("currentDeckId"), mode)
            result = compare(items, collection, reserved, self.quote_rows(user_id), self.playables, self.prints, format_id)
            result.update(mode=mode, validation=self.validation(items, format_id))
            return 200, result, headers
        if method == "POST" and path == "/prices":
            print_id = payload.get("printId")
            if not isinstance(print_id, str) or print_id not in self.prints:
                fail(422, "UNKNOWN_PRINT", "Impress�o n�o encontrada.")
            amount = integer(payload.get("amountCents"), "amountCents", 0, 1000000000)
            if payload.get("currency") != "BRL":
                fail(400, "INVALID_CURRENCY", "Somente pre�os locais em BRL s�o aceitos.")
            provider = text_field(payload, "provider", maximum=200)
            condition = text_field(payload, "condition", "unspecified", 100)
            value = payload.get("quotedAt")
            try:
                timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=timezone.utc)
                timestamp = timestamp.astimezone(timezone.utc)
                if timestamp > datetime.now(timezone.utc):
                    raise ValueError("Data futura")
            except (ValueError, TypeError, AttributeError):
                fail(400, "INVALID_QUOTE_DATE", "quotedAt deve ser data ISO 8601 n�o futura.")
            quote = dict(id=uid("quote:"), printId=print_id, amountCents=amount, currency="BRL", provider=provider,
                         quotedAt=timestamp.isoformat(), sourceUrl=source_url(payload.get("sourceUrl")), condition=condition, manual=True)
            self.db.execute("INSERT INTO price_quotes VALUES (?,?,?,?,?,?,?,?,?,1)",
                            (quote["id"], user_id, print_id, amount, "BRL", provider, quote["quotedAt"], quote["sourceUrl"], condition))
            return 201, {"quote": quote}, headers
        fail(404, "ENDPOINT_NOT_FOUND", "Endpoint n�o encontrado.")

