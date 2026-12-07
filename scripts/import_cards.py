"""Normalize a reviewed catalog; optional public TCGdex GET/cache workflow.

The default workflow is offline; TCGdex network access requires --online.
No price conversion, translation, name-based merging or legality inference.
The legacy input is contract JSON, not an unreviewed provider dump. Declarations of
equivalence and legality remain the curator's responsibility; see pesquisa-cartas.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import unicodedata
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler


class CatalogError(ValueError):
    """A specific input field failed validation."""


def _fail(path, message):
    raise CatalogError(f"{path}: {message}")


def _text(value, path):
    if not isinstance(value, str) or not value.strip():
        _fail(path, "texto n�o vazio obrigat�rio")
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _id(value, path):
    value = _text(value, path)
    if ":" not in value or any(char.isspace() for char in value):
        _fail(path, "ID est�vel com prefixo de origem e sem espa�os obrigat�rio")
    return value


def _url(value, path):
    value = _text(value, path)
    try:
        parsed = urlsplit(value)
        valid = parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password
    except ValueError:
        valid = False
    if not valid or any(char.isspace() for char in value):
        _fail(path, "URL HTTP(S) absoluta obrigat�ria")
    return value


def tcgdex_low_image_url(value, path):
    """Use only a TCGdex image base explicitly present in its card snapshot."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        _fail(path, "image TCGdex deve ser URL base n�o vazia ou null")
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme == "https" and parsed.hostname == "assets.tcgdex.net"
                 and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
                 and bool(parsed.path) and ".." not in parsed.path.split("/"))
    except ValueError:
        valid = False
    if not valid or any(char.isspace() for char in value):
        _fail(path, "image TCGdex deve usar base HTTPS declarada em assets.tcgdex.net")
    if parsed.path.endswith(("/low.webp", "/high.webp")) or Path(parsed.path).suffix:
        _fail(path, "esperada URL base de imagem TCGdex sem sufixo/formato")
    return value.rstrip("/") + "/low.webp"


def _date(value, path):
    if not isinstance(value, str):
        _fail(path, "data ISO obrigat�ria")
    try:
        if len(value) == 10:
            date.fromisoformat(value)
        else:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(path, "data ISO inv�lida")
    return value


def _day(value, path):
    value = _date(value, path)
    if len(value) != 10:
        _fail(path, "use YYYY-MM-DD")
    return value


def _list(payload, key):
    result = payload.get(key)
    if not isinstance(result, list):
        _fail(key, "lista obrigat�ria")
    return result


def normalize_catalog(payload):
    """Return a fresh contract object or raise CatalogError; never mutate input.

    Missing legality becomes unknown, even when a mark is H/I/J. Explicit legal
    or illegal declarations require their own URL, date and reason. Missing
    copyLimit is an error, not an implicit exception. No IDs are generated.
    """
    if not isinstance(payload, dict) or type(payload.get("schemaVersion")) is not int or payload["schemaVersion"] != 1:
        _fail("schemaVersion", "somente inteiro 1 � aceito")
    result = {"schemaVersion": 1, "coverage": _text(payload.get("coverage"), "coverage"),
              "sources": [], "playableCards": [], "cardPrints": []}
    for index, source in enumerate(_list(payload, "sources")):
        path = f"sources[{index}]"
        if not isinstance(source, dict):
            _fail(path, "objeto com name, url e accessedAt obrigat�rio")
        result["sources"].append({"name": _text(source.get("name"), path + ".name"),
                                  "url": _url(source.get("url"), path + ".url"),
                                  "accessedAt": _date(source.get("accessedAt"), path + ".accessedAt"),
                                  "notes": _text(source.get("notes"), path + ".notes")})
    if not result["sources"]:
        _fail("sources", "ao menos uma fonte obrigat�ria")
    identities, keys_by_name, names_by_key = {}, {}, {}
    for index, row in enumerate(_list(payload, "playableCards")):
        path = f"playableCards[{index}]"
        if not isinstance(row, dict):
            _fail(path, "objeto obrigat�rio")
        identity = {"id": _id(row.get("id"), path + ".id"),
                    "name": _text(row.get("name"), path + ".name"),
                    "category": row.get("category"), "copyLimit": row.get("copyLimit"),
                    "copyLimitKey": _text(row.get("copyLimitKey"), path + ".copyLimitKey"),
                    "rulesText": _text(row.get("rulesText"), path + ".rulesText"),
                    "equivalenceNote": None}
        if not isinstance(identity["category"], str) or identity["category"] not in {"pokemon", "trainer", "energy"}:
            _fail(path + ".category", "categoria inv�lida")
        if "isBasic" in row:
            if type(row["isBasic"]) is not bool:
                _fail(path + ".isBasic", "booleano obrigat�rio quando informado")
            identity["isBasic"] = row["isBasic"]
        if "specialRules" in row:
            if not isinstance(row["specialRules"], list):
                _fail(path + ".specialRules", "lista obrigat�ria quando informada")
            identity["specialRules"] = []
            for rule_index, rule in enumerate(row["specialRules"]):
                rule_path = f"{path}.specialRules[{rule_index}]"
                if not isinstance(rule, dict):
                    _fail(rule_path, "objeto com key, limit e sourceUrl obrigat�rio")
                normalized_rule = deepcopy(rule)
                normalized_rule["key"] = _text(rule.get("key"), rule_path + ".key")
                if type(rule.get("limit")) is not int or rule["limit"] < 1:
                    _fail(rule_path + ".limit", "inteiro positivo obrigat�rio")
                normalized_rule["sourceUrl"] = _url(rule.get("sourceUrl"), rule_path + ".sourceUrl")
                identity["specialRules"].append(normalized_rule)
        if "copyLimit" not in row or (row["copyLimit"] is not None and (type(row["copyLimit"]) is not int or row["copyLimit"] != 4)):
            _fail(path + ".copyLimit", "declare explicitamente 4 ou null para energia b�sica verificada")
        if row.get("equivalenceNote") is not None:
            identity["equivalenceNote"] = _text(row["equivalenceNote"], path + ".equivalenceNote")
        if identity["copyLimit"] is None and (identity["category"] != "energy" or not identity["equivalenceNote"]):
            _fail(path + ".copyLimit", "exce��o exige categoria energy e nota com evid�ncia de energia b�sica")
        if identity["id"] in identities:
            _fail(path + ".id", "ID de identidade duplicado")
        name, key = identity["name"].casefold(), identity["copyLimitKey"]
        if name in keys_by_name and keys_by_name[name] != key:
            _fail(path + ".copyLimitKey", "mesmo nome deve compartilhar o limite, sem unificar identidades")
        if key in names_by_key and names_by_key[key] != name:
            _fail(path + ".copyLimitKey", "chave de limite reutilizada por nomes diferentes; requer revis�o")
        if name in keys_by_name:
            previous = next(card for card in identities.values() if card["name"].casefold() == name)
            if previous["copyLimit"] != identity["copyLimit"]:
                _fail(path + ".copyLimit", "limites contradit�rios para o mesmo nome")
        keys_by_name[name], names_by_key[key] = key, name
        identities[identity["id"]] = identity
        result["playableCards"].append(identity)
    print_ids, physical_keys, identity_prints = set(), set(), {}
    for index, row in enumerate(_list(payload, "cardPrints")):
        path = f"cardPrints[{index}]"
        if not isinstance(row, dict):
            _fail(path, "objeto obrigat�rio")
        card = {"id": _id(row.get("id"), path + ".id"),
                "playableId": _id(row.get("playableId"), path + ".playableId")}
        for key in ("name", "setCode", "setName", "number", "language", "finish"):
            value = row.get(key)
            if key == "number" and type(value) is int and value >= 0:
                value = str(value)
            card[key] = _text(value, path + "." + key)
        card["setCode"] = card["setCode"].upper()
        card["language"] = card["language"].lower()
        card["finish"] = card["finish"].lower()
        card["regulationMark"] = row.get("regulationMark")
        mark = card["regulationMark"]
        if mark is not None and (not isinstance(mark, str) or len(mark) != 1 or not "A" <= mark <= "Z"):
            _fail(path + ".regulationMark", "marca deve ser uma letra A-Z ou null")
        card["imageUrl"] = None if row.get("imageUrl") is None else _url(row["imageUrl"], path + ".imageUrl")
        card["sourceUrl"] = _url(row.get("sourceUrl"), path + ".sourceUrl")
        card["verifiedAt"] = _date(row.get("verifiedAt"), path + ".verifiedAt")
        if card["playableId"] not in identities:
            _fail(path + ".playableId", "identidade n�o encontrada")
        identity = identities[card["playableId"]]
        if card["name"].casefold() != identity["name"].casefold():
            _fail(path + ".name", "nome diverge da identidade; tradu��es exigem revis�o espec�fica")
        if card["id"] in print_ids:
            _fail(path + ".id", "ID de impress�o duplicado")
        physical_key = tuple(card[key] for key in ("setCode", "number", "language", "finish"))
        if physical_key in physical_keys:
            _fail(path, "impress�o f�sica duplicada com outro ID")
        legality = row.get("legality", {})
        if not isinstance(legality, dict):
            _fail(path + ".legality", "objeto obrigat�rio quando informado")
        status = legality.get("status", "unknown")
        if not isinstance(status, str) or status not in {"legal", "illegal", "unknown"}:
            _fail(path + ".legality.status", "status inv�lido")
        if legality.get("formatId", "standard-br") != "standard-br":
            _fail(path + ".legality.formatId", "somente standard-br neste MVP")
        if status != "unknown" and any(not legality.get(key) for key in ("asOf", "sourceUrl", "reason")):
            _fail(path + ".legality", "legal/illegal exige asOf, sourceUrl e reason expl�citos")
        card["legality"] = {
            "status": status, "formatId": "standard-br",
            "asOf": _day(legality.get("asOf", card["verifiedAt"][:10]), path + ".legality.asOf"),
            "sourceUrl": _url(legality.get("sourceUrl", card["sourceUrl"]), path + ".legality.sourceUrl"),
            "reason": _text(legality.get("reason", "Verifica��o de legalidade pendente; marca e status do provedor n�o bastam."), path + ".legality.reason")}
        print_ids.add(card["id"])
        physical_keys.add(physical_key)
        identity_prints.setdefault(card["playableId"], []).append(card)
        result["cardPrints"].append(card)
    for identity_id, prints in identity_prints.items():
        if len(prints) > 1 and not identities[identity_id]["equivalenceNote"]:
            _fail(identity_id + ".equivalenceNote", "m�ltiplas impress�es exigem justificativa expl�cita")
    for identity_id in identities:
        if identity_id not in identity_prints:
            _fail(identity_id, "identidade sem impress�o no cat�logo")
    return deepcopy(result)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail(key, "chave JSON duplicada")
        result[key] = value
    return result


def load_catalog(path):
    with Path(path).open(encoding="utf-8-sig") as source:
        payload = json.load(source, object_pairs_hook=_unique_object,
                            parse_constant=lambda value: _fail("JSON", f"constante inv�lida {value}"))
    return normalize_catalog(payload)


TCGDEX_BASE = "https://api.tcgdex.net/v2/en"
# Narrow, manager-reviewed exception. Do not classify other cards by name.
ACE_SPEC_SOURCE = "https://press.pokemon.com/en/MEDIA-ALERT-New-Pokemon-TCG-Scarlet-VioletTemporal-Force"
REVIEWED_SPECIAL_RULES = {
    "sv06-163": {"name": "Secret Box", "category": "Trainer", "rarity": "ACE SPEC Rare",
                 "rules": [{"key": "ace-spec", "limit": 1, "sourceUrl": ACE_SPEC_SOURCE}]},
}
# Candidates from the source transcribed in docs/pesquisa-decks.md. A candidate
# set ID is NOT a card match. Only set briefs + card details can resolve a row.
LIMITLESS_31359 = [
    (4, "N's Zorua", "JTG", "97", "sv09"),
    (4, "N's Zoroark ex", "JTG", "98", "sv09"),
    (2, "Munkidori", "TWM", "95", "sv06"),
    (2, "N's Zekrom", "ASC", "155", "me02.5"),
    (2, "Pecharunt ex", "SFA", "39", "sv06.5"),
    (1, "Meowth ex", "POR", "62", "me03"),
    (1, "Fezandipiti ex", "ASC", "142", "me02.5"),
    (1, "Budew", "ASC", "16", "me02.5"),
    (4, "Lillie's Determination", "MEG", "119", "me01"),
    (3, "Boss's Orders", "MEG", "114", "me01"),
    (2, "Judge", "POR", "76", "me03"),
    (1, "Cyrano", "SSP", "170", "sv08"),
    (1, "Black Belt's Training", "JTG", "143", "sv09"),
    (4, "Buddy-Buddy Poffin", "TEF", "144", "sv05"),
    (4, "Ultra Ball", "MEG", "131", "me01"),
    (4, "N's PP Up", "JTG", "153", "sv09"),
    (2, "Pok� Pad", "POR", "81", "me03"),
    (2, "Night Stretcher", "ASC", "196", "me02.5"),
    (1, "Special Red Card", "CRI", "82", "me04"),
    (1, "Secret Box", "TWM", "163", "sv06"),
    (2, "Binding Mochi", "PRE", "95", "sv08.5"),
    (2, "Team Rocket's Watchtower", "DRI", "180", "sv10"),
    (1, "Gravity Mountain", "SSP", "177", "sv08"),
    (1, "N's Castle", "JTG", "152", "sv09"),
    (8, "Darkness Energy", "MEE", "15", "mee"),
]


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".tmp", delete=False) as target:
            temp_name = target.name
            json.dump(data, target, ensure_ascii=False, indent=2, allow_nan=False)
            target.write("\n")
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CatalogError("Redirecionamento recusado: somente GET no endpoint p�blico TCGdex EN.")


def _public_get(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "pokemon-tcg-decks-local/1.0"}, method="GET")
    with build_opener(_NoRedirect).open(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=lambda value: _fail("JSON", f"constante inv�lida {value}"))


class TCGdexCache:
    """Immutable JSON snapshots; cache first, offline default, no hidden retries.

    403/429 stop the caller; a later explicitly authorized run resumes from cache.
    refresh is deliberate: successful GET replaces that resource's snapshot.
    Injected transport/clock/sleep let tests exercise this without network.
    """
    def __init__(self, directory, *, online=False, refresh=False, interval=1.0,
                 transport=None, clock=None, sleep=None, now=None):
        if not isinstance(interval, (int, float)) or isinstance(interval, bool) or not math.isfinite(interval) or not 0.5 <= interval <= 60:
            _fail("interval", "use 0.5-60 segundos; padr�o conservador de 1 segundo")
        if refresh and not online:
            _fail("refresh", "exige --online expl�cito")
        self.directory, self.online, self.refresh = Path(directory), online, refresh
        self.interval, self.transport = interval, transport or _public_get
        self.clock, self.sleep = clock or time.monotonic, sleep or time.sleep
        self.now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self.last_get = None
        self.network_gets = 0
        self.used = {}

    def get(self, resource):
        if not re.fullmatch(r"sets(?:/[A-Za-z0-9._-]+)?|cards/[A-Za-z0-9._-]+", resource):
            _fail("resource", "somente sets, sets/<id> ou cards/<id> p�blicos EN")
        url = TCGDEX_BASE + "/" + resource
        if url in self.used:
            return deepcopy(self.used[url])
        path = self.directory / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".json")
        if path.exists() and not self.refresh:
            snapshot = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
            if (not isinstance(snapshot, dict) or snapshot.get("schemaVersion") != 1 or snapshot.get("url") != url
                    or snapshot.get("sha256") != _digest(snapshot.get("data"))):
                _fail(str(path), "snapshot inconsistente; n�o usar nem renovar silenciosamente")
            _date(snapshot.get("fetchedAt"), "cache.fetchedAt")
        else:
            if not self.online:
                _fail(url, "CACHE_MISS: GET n�o autorizado nesta execu��o offline")
            if self.last_get is not None:
                delay = self.interval - (self.clock() - self.last_get)
                if delay > 0:
                    self.sleep(delay)
            self.last_get = self.clock()
            try:
                data = self.transport(url)
            except HTTPError as exc:
                _fail(url, f"HTTP {exc.code}; coleta interrompida, sem bypass/retry autom�tico; Retry-After={exc.headers.get('Retry-After') if exc.headers else None}")
            except (URLError, TimeoutError) as exc:
                _fail(url, f"falha de GET; retomar depois pelo cache: {exc}")
            snapshot = {"schemaVersion": 1, "url": url, "fetchedAt": self.now(), "data": data, "sha256": _digest(data)}
            _atomic_json(path, snapshot)
            self.network_gets += 1
        self.used[url] = snapshot
        return deepcopy(snapshot)


def _provider_set(snapshot, expected_id):
    row = snapshot["data"]
    if not isinstance(row, dict) or row.get("id") != expected_id or not isinstance(row.get("cards"), list):
        _fail(snapshot["url"], "detalhe do set precisa corresponder ao ID e conter cards briefs")
    _text(row.get("name"), "set.name")
    seen = set()
    for brief in row["cards"]:
        if not isinstance(brief, dict):
            _fail(snapshot["url"], "brief de carta inv�lido")
        card_id = _text(brief.get("id"), "brief.id")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", card_id) or card_id in seen:
            _fail(snapshot["url"], "ID de brief inv�lido ou duplicado")
        _text(brief.get("localId"), "brief.localId")
        _text(brief.get("name"), "brief.name")
        seen.add(card_id)
    return row


def plan_tcgdex(cache, set_ids=None, *, standard_scope=False, prioritize=True):
    """Measure briefs, never infer physical finish or Standard-BR legality."""
    index = cache.get("sets")
    if not isinstance(index["data"], list):
        _fail(index["url"], "�ndice de sets n�o � lista")
    available = {}
    for row in index["data"]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] in available:
            _fail(index["url"], "�ndice com ID ausente/duplicado")
        available[row["id"]] = row
    requested = sorted(set(set_ids or available))
    unknown = sorted(set(requested) - available.keys())
    if unknown:
        _fail("sets", f"IDs n�o encontrados no �ndice EN: {unknown}")
    priority_sets = {ref[4] for ref in LIMITLESS_31359} if prioritize else set()
    report = {"schemaVersion": 1, "language": "en", "indexSetCount": len(available),
              "requestedSetCount": len(requested), "standardIsScopeOnly": True,
              "sets": [], "candidateCards": 0, "candidatePrints": None,
              "candidateIdentities": None, "references": [], "pending": []}
    details, refs_by_set = [], {}
    for ref in LIMITLESS_31359 if prioritize else []:
        refs_by_set.setdefault(ref[4], []).append(ref)
    for set_id in requested:
        snapshot = cache.get("sets/" + set_id)
        row = _provider_set(snapshot, set_id)
        standard = isinstance(row.get("legal"), dict) and row["legal"].get("standard") is True
        selected = not standard_scope or standard or set_id in priority_sets
        report["sets"].append({"id": set_id, "name": row["name"], "tcgOnline": row.get("tcgOnline"),
                               "briefCount": len(row["cards"]), "declaredCardCount": row.get("cardCount"),
                               "providerStandard": standard, "selected": selected,
                               "priority": set_id in priority_sets, "sha256": snapshot["sha256"],
                               "sourceUrl": snapshot["url"], "fetchedAt": snapshot["fetchedAt"]})
        if selected:
            details.append(snapshot)
            report["candidateCards"] += len(row["cards"])
        for qty, name, code, number, native_set in refs_by_set.get(set_id, []):
            number_key = number.lstrip("0") or "0"
            candidates = [brief for brief in row["cards"] if (brief["localId"].lstrip("0") or "0") == number_key]
            match = len(candidates) == 1 and candidates[0]["name"] == name
            report["references"].append({"sourceUrl": f"https://limitlesstcg.com/cards/{code}/{number}",
                                         "quantity": qty, "name": name, "setCode": code, "number": number,
                                         "candidateSetId": native_set, "cardId": candidates[0]["id"] if match else None,
                                         "status": "brief_matched_detail_pending" if match else "pending",
                                         "candidates": candidates, "language": "en", "finish": None,
                                         "legality": "unknown"})
    report["selectedSetCount"] = len(details)
    report["unmeasuredPrioritySets"] = sorted(priority_sets - set(requested))
    report["snapshots"] = [{key: snapshot[key] for key in ("url", "fetchedAt", "sha256")} for snapshot in cache.used.values()]
    report["networkGets"] = cache.network_gets
    return details, report


def _gameplay(data):
    fields = ("category", "hp", "types", "stage", "evolveFrom", "abilities", "attacks", "effect", "trainerType",
              "energyType", "weaknesses", "resistances", "retreat", "suffix", "level", "rarity", "rules")
    return {key: data[key] for key in fields if key in data}


def import_tcgdex(cache, base, set_ids=None, *, standard_scope=False, prioritize=True, max_cards=None, offset=0,
                  limitless_only=False, allow_cache_misses=False):
    """Project source snapshots into v1, additively; old prints never overwritten.

    New identities are native-card-specific: no cross-card/art equivalence guessed.
    Provider variants share their native record, with evidence retained in cache.
    Records requiring unsupported variant dimensions are reported, not invented.
    """
    if limitless_only and not prioritize:
        _fail("limitless_only", "n�o pode ser combinado com prioridade desativada")
    base = normalize_catalog(base)
    result = deepcopy(base)
    sets, report = plan_tcgdex(cache, set_ids, standard_scope=standard_scope, prioritize=prioritize)
    identities = {row["id"]: row for row in result["playableCards"]}
    names = {row["name"].casefold(): row for row in result["playableCards"]}
    existing_sources = {}
    for row in result["cardPrints"]:
        existing_sources.setdefault(row["sourceUrl"], []).append(row)
    existing_ids = {row["id"] for row in result["cardPrints"]}
    physical = {(row["setCode"], row["number"], row["language"], row["finish"]): row for row in result["cardPrints"]}
    priority_ids = {ref["cardId"] for ref in report["references"] if ref["cardId"]}
    reference_by_id = {ref["cardId"]: ref for ref in report["references"] if ref["cardId"]}
    work = [(snapshot, brief) for snapshot in sets for brief in snapshot["data"]["cards"]]
    if limitless_only:
        work = [(snapshot, brief) for snapshot, brief in work if brief["id"] in reference_by_id
                and reference_by_id[brief["id"]]["candidateSetId"] == snapshot["data"]["id"]]
    work.sort(key=lambda pair: (pair[1]["id"] not in priority_ids, pair[0]["data"]["id"], pair[1]["id"]))
    report.update(processedCards=0, detailedCards=0, addedPrints=0, addedIdentities=0, cards=[],
                  limitlessOnly=limitless_only, workCards=len(work), preservedCards=0, cacheMisses=[])
    report["unresolvedReferences"] = [deepcopy(ref) for ref in report["references"] if not ref["cardId"]]
    if limitless_only:
        report["pending"].extend({"sourceUrl": ref["sourceUrl"], "name": ref["name"],
                                  "reason": "REFERENCE_NAME_OR_NUMBER_PENDING: sem ID alvo corroborado; n�o buscar/substituir por nome",
                                  "candidates": ref["candidates"]} for ref in report["unresolvedReferences"])
    if max_cards is not None and (type(max_cards) is not int or max_cards < 1):
        _fail("max_cards", "inteiro positivo obrigat�rio")
    if type(offset) is not int or offset < 0 or offset > len(work):
        _fail("offset", "inteiro entre zero e o total de cartas obrigat�rio")
    report["offset"] = offset
    for set_snapshot, brief in work[offset:][:max_cards]:
        native_id = brief["id"]
        try:
            snapshot = cache.get("cards/" + native_id)
        except CatalogError as exc:
            if not allow_cache_misses or "CACHE_MISS" not in str(exc):
                raise
            report["processedCards"] += 1
            missing = {"cardId": native_id, "setId": set_snapshot["data"]["id"],
                       "name": brief["name"], "reason": str(exc), "status": "cache_miss"}
            report["cacheMisses"].append(missing)
            report["pending"].append(missing)
            continue
        data, set_row = snapshot["data"], set_snapshot["data"]
        report["processedCards"] += 1
        code, code_evidence = None, None
        try:
            if (not isinstance(data, dict) or data.get("id") != native_id or data.get("name") != brief["name"]
                    or data.get("localId") != brief["localId"] or not isinstance(data.get("set"), dict)
                    or data["set"].get("id") != set_row["id"] or data["set"].get("name") != set_row["name"]):
                _fail(native_id, "detalhe diverge de id/nome/n�mero/set do brief")
            source = snapshot["url"]
            old_prints = existing_sources.get(source, [])
            old_pids = {row["playableId"] for row in old_prints}
            if len(old_pids) > 1:
                _fail(native_id, "fonte j� ligada a m�ltiplas identidades; revis�o necess�ria")
            category = {"Pokemon": "pokemon", "Trainer": "trainer", "Energy": "energy"}.get(data.get("category"))
            if not category:
                _fail(native_id, "categoria ausente/n�o suportada")
            if category == "pokemon" and (not data.get("stage") or not isinstance(data.get("attacks"), list)):
                _fail(native_id, "Pok�mon sem est�gio/ataques; n�o inventar texto")
            if category == "trainer" and not data.get("effect"):
                _fail(native_id, "treinador sem efeito")
            if category == "energy" and data.get("energyType") not in {"Normal", "Special"}:
                _fail(native_id, "tipo de energia n�o verificado")
            if category == "energy" and data.get("energyType") == "Special" and not data.get("effect"):
                _fail(native_id, "energia especial sem efeito")
            name, number = data["name"], data["localId"]
            reference = reference_by_id.get(native_id)
            if reference and not (reference["candidateSetId"] == set_row["id"] and reference["name"] == name
                                  and (reference["number"].lstrip("0") or "0") == (number.lstrip("0") or "0")):
                reference = None
            abbreviation = set_row.get("abbreviation")
            if abbreviation is not None and not isinstance(abbreviation, dict):
                _fail(native_id, "set.abbreviation inv�lido")
            official_code = abbreviation.get("official") if abbreviation else None
            if official_code is not None:
                official_code = _text(official_code, "set.abbreviation.official").upper()
            code = set_row.get("tcgOnline")
            if code:
                code = _text(code, "set.tcgOnline").upper()
                if official_code and code != official_code:
                    _fail(native_id, "tcgOnline diverge de abbreviation.official; revis�o necess�ria")
            field = "tcgOnline" if code else "abbreviation.official"
            if not code:
                code = official_code
            if code:
                code_evidence = {"sourceUrl": set_snapshot["url"], "sha256": set_snapshot["sha256"], "field": field}
            if not code and old_prints:
                codes = {row["setCode"] for row in old_prints}
                code = next(iter(codes)) if len(codes) == 1 else None
                code_evidence = {"sourceUrl": source, "sha256": _digest(old_prints), "field": "existingPrint.setCode"} if code else None
            if not code:
                _fail(native_id, "SET_CODE_MISSING: n�o inventar c�digo de expans�o")
            code = _text(code, "set.tcgOnline").upper()
            if limitless_only and (not reference or not official_code or code != official_code or code != reference["setCode"]):
                _fail(native_id, "c�digo oficial/set/nome/n�mero n�o corroborados pela refer�ncia Limitless exata")
            if any(row["name"] != name or row["number"] != number or row["setCode"] != code or row["language"] != "en"
                   for row in old_prints):
                _fail(native_id, "metadados divergem do registro atual; preservado para revis�o")
            special = REVIEWED_SPECIAL_RULES.get(native_id)
            ace_spec = bool(re.search(r"\bACE[\s_-]*SPEC\b", str(data.get("rarity", "")) + " " + str(data.get("suffix", "")), re.IGNORECASE))
            if special and any(data.get(key) != special[key] for key in ("name", "category", "rarity")):
                _fail(native_id, "SPECIAL_RULE_REVIEW_REQUIRED: metadados divergem da exce��o curada")
            if ace_spec and not special:
                _fail(native_id, "SPECIAL_RULE_REVIEW_REQUIRED: ACE SPEC sem exce��o individual documentada; n�o projetar copyLimit 4 isolado")
            if limitless_only and old_prints:
                pid = next(iter(old_pids))
                if identities[pid]["category"] != category:
                    _fail(native_id, "categoria diverge da identidade existente; preservar sem substituir")
                if special and identities[pid].get("specialRules") != special["rules"]:
                    _fail(native_id, "SPECIAL_RULE_REVIEW_REQUIRED: registro base sem regra curada; gerar candidato a partir do cat�logo ativo revisado")
                # Existing curated records are authoritative. Do not reproject
                # newer stamp/dimension variants onto TEF/144 or its stable IDs.
                report["detailedCards"] += 1
                report["preservedCards"] += 1
                report["cards"].append({"cardId": native_id, "setId": set_row["id"], "setCode": code,
                    "setCodeEvidence": code_evidence, "number": number, "name": name, "playableId": pid,
                    "language": "en", "finishes": sorted({row["finish"] for row in old_prints}),
                    "printIds": [row["id"] for row in old_prints], "status": "preserved_existing",
                    "variants": data.get("variants"), "sha256": snapshot["sha256"],
                    "specialRules": deepcopy(identities[pid].get("specialRules", [])),
                    "sourceUrl": source, "fetchedAt": snapshot["fetchedAt"],
                    "legalityStatuses": sorted({row["legality"]["status"] for row in old_prints}),
                    "note": "ID/sourceUrl existentes preservados; variantes/dimens�es novas n�o reprojetadas."})
                continue
            variants = data.get("variants")
            if not isinstance(variants, dict):
                _fail(native_id, "variantes ausentes; n�o presumir normal")
            finishes = [key for key in ("normal", "reverse", "holo") if variants.get(key) is True]
            if any(value is not False and value is not True for value in variants.values()):
                _fail(native_id, "flags de variante n�o booleanas")
            extra = [key for key, value in variants.items() if value is True and key not in finishes]
            detailed = data.get("variants_detailed", [])
            if not isinstance(detailed, list):
                _fail(native_id, "variants_detailed inv�lido")
            # Native variant IDs/dimensions remain lossless in the snapshot. V1
            # cannot distinguish two standard variants with the same finish.
            for finish in finishes:
                same = [row for row in detailed if isinstance(row, dict) and row.get("type") == finish
                        and row.get("size", "standard") == "standard"]
                if len(same) > 1:
                    _fail(native_id, f"variante {finish} com dimens�es m�ltiplas fora do contrato v1")
            if not finishes:
                _fail(native_id, "nenhum acabamento normal/reverse/holo confirmado")
            pid = next(iter(old_pids)) if old_pids else "play:tcgdex:" + native_id
            evidence = (f"TCGdex EN {native_id}: variantes do mesmo registro, sem equival�ncia entre IDs/artes diferentes. "
                        f"Fonte {source}; snapshot SHA-256 {snapshot['sha256']}; metadados/variants_detailed preservados no cache. "
                        f"Evid�ncia do c�digo de cole��o: {json.dumps(code_evidence, sort_keys=True, ensure_ascii=False)}. "
                        "Legalidade Standard BR pendente de auditoria individual.")
            if category == "energy" and data["energyType"] == "Normal":
                evidence += " Energia b�sica declarada por energyType=Normal; exce��o de c�pias: https://assets.pokemon.com/assets/cms2/pdf/trading-card-game/rulebook/par_rulebook_en.pdf p.22."
            candidate = {"id": pid, "name": name, "category": category,
                         "copyLimit": None if category == "energy" and data["energyType"] == "Normal" else 4,
                         "copyLimitKey": names[name.casefold()]["copyLimitKey"] if name.casefold() in names else "name:en:" + name.casefold(),
                         "rulesText": json.dumps(_gameplay(data), ensure_ascii=False, sort_keys=True), "equivalenceNote": evidence}
            if name.casefold() in names and names[name.casefold()]["copyLimit"] != candidate["copyLimit"]:
                _fail(native_id, "limite por nome contradit�rio; requer curadoria")
            if category == "pokemon":
                candidate["isBasic"] = data["stage"] == "Basic"
            if special:
                candidate["specialRules"] = deepcopy(special["rules"])
            if pid in identities and (identities[pid]["name"] != name or identities[pid]["category"] != category
                                      or identities[pid]["copyLimit"] != candidate["copyLimit"]):
                _fail(native_id, "identidade existente diverge; n�o sobrescrever")
            additions = []
            for finish in finishes:
                key = (code, number, "en", finish)
                if key in physical:
                    if physical[key]["sourceUrl"] != source or physical[key]["playableId"] != pid:
                        _fail(native_id, "colis�o de impress�o f�sica com outra fonte/identidade")
                    continue
                print_id = f"tcgdex:{native_id}:en:{finish}"
                if print_id in existing_ids:
                    _fail(native_id, "ID j� usado por outra impress�o; n�o sobrescrever")
                additions.append({"id": print_id, "playableId": pid, "name": name, "setCode": code,
                                  "setName": set_row["name"], "number": number, "language": "en", "finish": finish,
                                  "regulationMark": data.get("regulationMark"),
                                  "imageUrl": tcgdex_low_image_url(data.get("image"), native_id + ".image"),
                                  "sourceUrl": source, "verifiedAt": snapshot["fetchedAt"],
                                  "legality": {"status": "unknown", "formatId": "standard-br", "asOf": snapshot["fetchedAt"][:10],
                                               "sourceUrl": source, "reason": "Metadados do provedor importados; legal.standard � filtro de escopo, n�o legalidade f�sica brasileira. Auditoria de regras/especiais, banimentos, erratas e lan�amentos pendente."}})
            # Validate a tentative isolated addition before mutating the result.
            if additions:
                trial_identity = deepcopy(identities.get(pid, candidate))
                if not trial_identity["equivalenceNote"]:
                    trial_identity["equivalenceNote"] = evidence
                normalize_catalog({"schemaVersion": 1, "coverage": "Valida��o isolada do lote candidato",
                                   "sources": base["sources"], "playableCards": [trial_identity], "cardPrints": additions})
            if pid not in identities:
                result["playableCards"].append(candidate)
                identities[pid], names[name.casefold()] = candidate, candidate
                report["addedIdentities"] += 1
            elif additions and not identities[pid]["equivalenceNote"]:
                identities[pid]["equivalenceNote"] = evidence
            result["cardPrints"].extend(additions)
            for row in additions:
                physical[(code, number, "en", row["finish"])] = row
                existing_ids.add(row["id"])
            report["addedPrints"] += len(additions)
            report["detailedCards"] += 1
            all_prints = [row for row in result["cardPrints"] if row["sourceUrl"] == source]
            report["cards"].append({"cardId": native_id, "setId": set_row["id"], "setCode": code, "number": number,
                                    "setCodeEvidence": code_evidence,
                                    "specialRules": deepcopy(identities[pid].get("specialRules", [])),
                                    "name": name, "playableId": pid, "language": "en", "finishes": finishes,
                                    "printIds": [row["id"] for row in all_prints], "variants": variants,
                                    "nativeVariantIds": [row.get("variantId") for row in detailed if isinstance(row, dict)],
                                    "unsupportedVariantFlags": extra, "sha256": snapshot["sha256"],
                                    "sourceUrl": source, "fetchedAt": snapshot["fetchedAt"], "legality": "unknown"})
            if extra:
                report["pending"].append({"cardId": native_id, "reason": "flags/dimens�es fora de finish v1", "variants": extra})
        except (CatalogError, TypeError) as exc:
            report["pending"].append({"cardId": native_id, "sourceUrl": snapshot["url"], "reason": str(exc),
                                      "setCode": code, "setCodeEvidence": code_evidence})
    report["remainingCards"] = len(work) - offset - report["processedCards"]
    report["nextOffset"] = offset + report["processedCards"]
    source_keys = {(row["url"], row["accessedAt"]) for row in result["sources"]}
    for snapshot in sets:
        if (snapshot["url"], snapshot["fetchedAt"]) not in source_keys:
            result["sources"].append({"name": "TCGdex EN - expans�o em snapshot", "url": snapshot["url"],
                                      "accessedAt": snapshot["fetchedAt"], "notes": "Snapshot can�nico SHA-256 " + snapshot["sha256"] + "; dados brutos no cache; pre�os estrangeiros n�o projetados no cat�logo. Cat�logo pendente de auditoria individual."})
    report["totalPrints"], report["totalIdentities"] = len(result["cardPrints"]), len(result["playableCards"])
    report["pendingLegalityPrints"] = sum(row["legality"]["status"] == "unknown" for row in result["cardPrints"])
    report["pendingLegalityIdentities"] = len({row["playableId"] for row in result["cardPrints"] if row["legality"]["status"] == "unknown"})
    if report["addedPrints"] or any(row["id"].startswith("tcgdex:") for row in result["cardPrints"]):
        result["coverage"] = (f"Cat�logo EN parcial TCGdex: {report['totalPrints']} impress�es/{report['totalIdentities']} identidades. "
                              f"{report['pendingLegalityPrints']} impress�es/{report['pendingLegalityIdentities']} identidades com legalidade pendente. "
                              "Importa��o por snapshots, sem cobertura PT ou garantia competitiva; detalhes e pend�ncias no relat�rio do lote. Sem pre�os. Registros curados anteriores preservados.")
    for ref in report["references"]:
        matched = next((row for row in report["cards"] if row["cardId"] == ref["cardId"]
                        and row["name"] == ref["name"] and row["setCode"] == ref["setCode"]), None)
        if matched:
            ref.update(status="catalog_candidate_player_print_unknown", playableId=matched["playableId"],
                       printIds=matched["printIds"], finishes=matched["finishes"],
                       setCodeEvidence=matched["setCodeEvidence"], resolution=matched.get("status", "projected_candidate"),
                       specialRules=deepcopy(matched.get("specialRules", [])))
        else:
            pending = next((row for row in report["pending"] if
                            (ref["cardId"] and row.get("cardId") == ref["cardId"])
                            or (not ref["cardId"] and row.get("sourceUrl") == ref["sourceUrl"])), None)
            if pending:
                ref.update(status="detail_review_pending" if ref["cardId"] else "reference_review_pending",
                           reason=pending["reason"], setCodeEvidence=pending.get("setCodeEvidence"))
    report["networkGets"] = cache.network_gets
    report["snapshots"] = [{key: snapshot[key] for key in ("url", "fetchedAt", "sha256")} for snapshot in cache.used.values()]
    return normalize_catalog(result), report


def tcgdex_main(argv):
    parser = argparse.ArgumentParser(description="TCGdex EN: medir/coletar por GET autorizado; offline por padr�o.")
    parser.add_argument("action", choices=("measure", "import"))
    parser.add_argument("--cache", type=Path, default=Path("var/tcgdex-cache"))
    parser.add_argument("--sets", help="IDs EN separados por v�rgula; aus�ncia mede todos os sets do �ndice")
    parser.add_argument("--standard-scope", action="store_true", help="legal.standard=true OU sets candidatos Limitless 31359")
    parser.add_argument("--no-priority", action="store_true", help="n�o priorizar refer�ncias 31359")
    parser.add_argument("--limitless-only", action="store_true", help="somente IDs alvo corroborados de 31359; sem briefs arbitr�rios")
    parser.add_argument("--online", action="store_true", help="autorizar GET p�blico; sem este flag exige cache completo")
    parser.add_argument("--refresh", action="store_true", help="renovar deliberadamente snapshots, exige --online")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--base", type=Path, default=Path("data/cards.json"))
    parser.add_argument("--output", type=Path, help="cat�logo candidato; s� para import, nunca impl�cito")
    parser.add_argument("--report", type=Path, help="relat�rio de medi��o/lote, inclui hashes e pend�ncias")
    parser.add_argument("--max-cards", type=int, help="tamanho do lote de detalhes; cache permite retomada")
    parser.add_argument("--offset", type=int, default=0, help="posi��o inicial na ordem determin�stica; usar nextOffset do lote anterior")
    parser.add_argument("--allow-cache-misses", action="store_true",
                        help="no import offline, registrar detalhes sem snapshot como pend�ncias e continuar")
    args = parser.parse_args(argv)
    if args.action == "measure" and (args.output or args.max_cards or args.offset):
        parser.error("measure n�o grava cat�logo nem consulta detalhes de cartas")
    if args.action == "import" and not args.output:
        parser.error("import exige --output expl�cito para artefato revis�vel")
    if args.limitless_only and (args.action != "import" or args.no_priority):
        parser.error("--limitless-only exige import e prioridade de 31359")
    try:
        cache = TCGdexCache(args.cache, online=args.online, refresh=args.refresh, interval=args.interval)
        sets = [item.strip() for item in args.sets.split(",")] if args.sets else None
        if args.action == "measure":
            _, report = plan_tcgdex(cache, sets, standard_scope=args.standard_scope, prioritize=not args.no_priority)
        else:
            candidate, report = import_tcgdex(cache, load_catalog(args.base), sets, standard_scope=args.standard_scope,
                                              prioritize=not args.no_priority, max_cards=args.max_cards, offset=args.offset,
                                              limitless_only=args.limitless_only,
                                              allow_cache_misses=args.allow_cache_misses and not args.online)
            _atomic_json(args.output, candidate)
        if args.report:
            _atomic_json(args.report, report)
        print(json.dumps({key: report[key] for key in ("indexSetCount", "selectedSetCount", "candidateCards", "networkGets")}
                         | {key: report[key] for key in ("totalPrints", "totalIdentities", "addedPrints", "addedIdentities", "pendingLegalityPrints", "remainingCards") if key in report}
                         | {"pending": len(report["pending"]), "report": str(args.report) if args.report else None}))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": {"code": "TCGDEX_IMPORT_FAILED", "message": str(exc)}}, ensure_ascii=True), file=sys.stderr)
        return 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON v1 curado, offline")
    parser.add_argument("--output", type=Path, help="salvar normalizado; escrita at�mica ap�s valida��o")
    parser.add_argument("--check", action="store_true", help="validar sem escrever")
    args = parser.parse_args(argv)
    if args.check and args.output:
        parser.error("--check e --output s�o mutuamente exclusivos")
    try:
        catalog = load_catalog(args.input)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            temp_name = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent,
                                                 suffix=".tmp", delete=False) as target:
                    temp_name = target.name
                    json.dump(catalog, target, ensure_ascii=False, indent=2)
                    target.write("\n")
                os.replace(temp_name, args.output)
            finally:
                if temp_name and os.path.exists(temp_name):
                    os.unlink(temp_name)
        elif not args.check:
            print(json.dumps(catalog, ensure_ascii=True, indent=2))
        if args.check or args.output:
            print(json.dumps({"status": "ok", "prints": len(catalog["cardPrints"]),
                              "identities": len(catalog["playableCards"]),
                              "pendingLegality": sum(card["legality"]["status"] == "unknown" for card in catalog["cardPrints"])}))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": {"code": "INVALID_CATALOG", "message": str(exc)}}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(tcgdex_main(sys.argv[2:]) if sys.argv[1:2] == ["tcgdex"] else main())

