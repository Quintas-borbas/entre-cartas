"""Regras puras: identidades e legalidade nunca s�o inferidas somente pelo nome."""
from collections import Counter, defaultdict
from datetime import date
import re
import unicodedata


class APIError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def fail(status, code, message, details=None):
    raise APIError(status, code, message, details)


def integer(value, name, minimum=0, maximum=1000000):
    if type(value) is not int or not minimum <= value <= maximum:
        fail(400, "INVALID_QUANTITY", f"{name} deve ser inteiro entre {minimum} e {maximum}.")
    return value


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value)).casefold()
                   if not unicodedata.combining(c))


def legal_print(card, format_id):
    rule = card.get("legality") or {}
    try:
        observed = date.fromisoformat(rule.get("asOf", "")[:10])
        verified = date.fromisoformat(card.get("verifiedAt", "")[:10])
    except (ValueError, TypeError):
        return False
    return (rule.get("status") == "legal" and rule.get("formatId") == format_id
            and bool(rule.get("sourceUrl")) and bool(card.get("sourceUrl"))
            and observed <= date.today() and verified <= date.today())


def normalize_items(items, playables, prints):
    if not isinstance(items, list) or len(items) > 1000:
        fail(400, "INVALID_ITEMS", "items deve ser uma lista de at� 1000 entradas.")
    grouped = {}
    for row in items:
        if not isinstance(row, dict):
            fail(400, "INVALID_ITEMS", "Cada item deve ser um objeto.")
        pid = row.get("playableId")
        if not isinstance(pid, str) or pid not in playables:
            fail(422, "UNKNOWN_PLAYABLE", "Identidade jog�vel n�o encontrada.", {"playableId": pid})
        qty = integer(row.get("quantity"), "quantity", 1)
        preferred = row.get("preferredPrintId")
        if preferred is not None and (not isinstance(preferred, str) or preferred not in prints
                                      or prints[preferred]["playableId"] != pid):
            fail(422, "PRINT_MISMATCH", "Impress�o n�o pertence � identidade.", {"playableId": pid})
        key = (pid, preferred)
        grouped[key] = grouped.get(key, 0) + qty
        integer(grouped[key], "quantity", 1)
    return [{"playableId": pid, "quantity": qty, "preferredPrintId": preferred}
            for (pid, preferred), qty in grouped.items()]


def validate_deck(items, playables, prints, formats, format_id="standard-br"):
    errors = []
    def error(code, message, **extra):
        errors.append(dict(code=code, message=message, **extra))
    if not isinstance(format_id, str) or format_id not in formats:
        error("UNKNOWN_FORMAT", "Formato n�o verificado.", formatId=format_id)
    total = sum(row["quantity"] for row in items)
    if total != 60:
        error("DECK_SIZE", "O deck deve conter exatamente 60 cartas.", total=total, required=60)
    if not any(playables.get(row["playableId"], {}).get("category") == "pokemon"
               and playables[row["playableId"]].get("isBasic") is True for row in items):
        error("BASIC_POKEMON_REQUIRED", "� necess�rio ao menos um Pok�mon B�sico confirmado no cat�logo.")
    counts, limits, special_counts, special_limits = Counter(), {}, Counter(), {}
    by_playable = defaultdict(list)
    for card in prints.values():
        by_playable[card["playableId"]].append(card)
    for row in items:
        pid = row["playableId"]
        identity = playables.get(pid)
        if identity is None:
            error("UNKNOWN_PLAYABLE", "Identidade desconhecida.", playableId=pid)
            continue
        key = identity.get("copyLimitKey")
        limit = identity.get("copyLimit")
        if not isinstance(key, str) or not key or "copyLimit" not in identity or (limit is not None and
                (type(limit) is not int or limit < 1)) or (limit is None and identity.get("category") != "energy"):
            error("COPY_RULE_UNKNOWN", "Limite de c�pias sem verifica��o.", playableId=pid)
        else:
            counts[key] += row["quantity"]
            if limit is not None:
                limits[key] = min(limits.get(key, limit), limit)
        preferred = row.get("preferredPrintId")
        if preferred is not None and (preferred not in prints or prints[preferred]["playableId"] != pid):
            error("PRINT_MISMATCH", "Impress�o n�o pertence � identidade.", playableId=pid)
            candidates = []
        else:
            candidates = [prints[preferred]] if preferred is not None else by_playable[pid]
        if not any(legal_print(card, format_id) for card in candidates):
            error("LEGALITY_UNVERIFIED", "Sem impress�o com legalidade confirmada para o formato.",
                  playableId=pid, preferredPrintId=preferred)
        rules = identity.get("specialRules", [])
        if not isinstance(rules, list):
            error("SPECIAL_RULE_PENDING", "Regras especiais sem estrutura verificada.", playableId=pid)
            rules = []
        seen = set()
        for rule in rules:
            if (not isinstance(rule, dict) or not isinstance(rule.get("key"), str) or not rule["key"]
                    or type(rule.get("limit")) is not int or rule["limit"] < 1
                    or not isinstance(rule.get("sourceUrl"), str)
                    or not rule["sourceUrl"].startswith(("https://", "http://"))):
                error("SPECIAL_RULE_PENDING", "Regra especial requer key, limit e sourceUrl verific�vel.", playableId=pid)
                continue
            rule_key = rule["key"]
            if rule_key in seen:
                continue
            seen.add(rule_key)
            special_counts[rule_key] += row["quantity"]
            special_limits[rule_key] = min(special_limits.get(rule_key, rule["limit"]), rule["limit"])
    for key, limit in limits.items():
        if counts[key] > limit:
            error("COPY_LIMIT", "Limite de c�pias por nome excedido.", copyLimitKey=key,
                  quantity=counts[key], limit=limit)
    for key, limit in special_limits.items():
        if special_counts[key] > limit:
            error("SPECIAL_RULE_LIMIT", "Limite compartilhado de regra especial excedido.",
                  ruleKey=key, quantity=special_counts[key], limit=limit)
    return {"valid": not errors, "errors": errors, "warnings": []}


def import_text(text, playables, prints, formats, format_id="standard-br"):
    if not isinstance(text, str) or len(text) > 100000:
        fail(400, "INVALID_TEXT", "Forne�a texto de at� 100000 caracteres.")
    items, errors = [], []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith(("#", "//")) or re.match(
                r"^(?:pokemon|pok�mon|trainer|trainers|treinador|treinadores|energy|energies|energias?|total|deck list|cartas no total)(?:\s*[:(]|\s*$)",
                line, re.IGNORECASE):
            continue
        match = re.fullmatch(r"(\d+)\s+(.+)", line)
        code, message = None, None
        candidates = []
        if not match or len(match[1]) > 7 or not 1 <= int(match[1]) <= 1000000:
            code, message = "INVALID_LINE", "Use quantidade seguida de ID ou de Nome SET n�mero."
        else:
            body = match[2].strip()
            if body in prints:
                candidates = [prints[body]]
            else:
                parts = body.rsplit(None, 2)
                if len(parts) == 3:
                    name, set_code, card_number = parts
                    candidates = [c for c in prints.values() if fold(c["name"]) == fold(name)
                                  and fold(c.get("setCode")) == fold(set_code)
                                  and fold(c.get("number")) == fold(card_number)]
            if not candidates:
                code, message = "UNRESOLVED_CARD", "Carta n�o resolvida no cat�logo amostral."
            elif len(candidates) != 1:
                code, message = "AMBIGUOUS_CARD", "Mais de uma impress�o corresponde; use o ID exato."
        if code:
            errors.append({"line": number, "code": code, "message": message, "text": raw})
        else:
            card = candidates[0]
            items.append({"playableId": card["playableId"], "quantity": int(match[1]),
                          "preferredPrintId": card["id"]})
    items = normalize_items(items, playables, prints)
    validation = validate_deck(items, playables, prints, formats, format_id)
    if errors:
        validation["valid"] = False
        validation["errors"].append({"code": "IMPORT_ERRORS", "message": "Existem linhas n�o resolvidas.",
                                     "count": len(errors)})
    return {"items": items, "validation": validation, "errors": errors}


def allocate(items, collection, reserved, prints, format_id):
    """Aloca��o integral determin�stica por lote; n�o altera entrada nem banco."""
    need = Counter()
    for item in items:
        need[item["playableId"]] += item["quantity"]
    result = []
    for lot in sorted(collection, key=lambda lot: (lot["printId"], lot["condition"], lot["id"])):
        card = prints.get(lot["printId"])
        if not card or not legal_print(card, format_id):
            continue
        pid = card["playableId"]
        qty = min(need[pid], max(0, lot["quantity"] - reserved.get(lot["id"], 0)))
        if qty:
            result.append({"collectionItemId": lot["id"], "quantity": qty})
            need[pid] -= qty
    remaining = {pid: qty for pid, qty in need.items() if qty}
    if remaining:
        fail(409, "INSUFFICIENT_COLLECTION", "Cole��o dispon�vel insuficiente para manter o deck montado.",
             {"missing": remaining})
    return result


def compare(items, collection, reserved, quotes, playables, prints, format_id):
    required, owned, unavailable, excluded = Counter(), Counter(), Counter(), Counter()
    for row in items:
        required[row["playableId"]] += row["quantity"]
    for lot in collection:
        card = prints.get(lot["printId"])
        if not card:
            continue
        pid = card["playableId"]
        if not legal_print(card, format_id):
            excluded[pid] += lot["quantity"]
            continue
        owned[pid] += lot["quantity"]
        unavailable[pid] += reserved.get(lot["id"], 0)
    latest = {}
    for quote in quotes:
        key = (quote["printId"], quote.get("condition", "unspecified"))
        if key not in latest or quote["quotedAt"] >= latest[key]["quotedAt"]:
            latest[key] = quote
    cheapest = {}
    for quote in latest.values():
        card = prints.get(quote["printId"])
        if not card or not legal_print(card, format_id):
            continue
        pid = card["playableId"]
        if pid not in cheapest or (quote["amountCents"], quote["printId"]) < (cheapest[pid]["amountCents"], cheapest[pid]["printId"]):
            cheapest[pid] = quote
    rows = []
    summary = dict(missingCopies=0, knownCostCents=0, unpricedCopies=0, unpricedItems=0, complete=True, currency="BRL")
    for pid, qty in required.items():
        available = max(0, owned[pid] - unavailable[pid])
        missing = max(0, qty - available)
        quote = cheapest.get(pid)
        price = quote["amountCents"] if quote else None
        subtotal = missing * price if price is not None else (None if missing else 0)
        source = ({key: quote.get(key) for key in
                   ("provider", "quotedAt", "sourceUrl", "printId", "condition", "manual")} if quote else None)
        if source is not None:
            source["currency"] = "BRL"
        notes = set()
        if playables[pid].get("equivalenceNote"):
            notes.add(playables[pid]["equivalenceNote"])
        for card in prints.values():
            if card["playableId"] == pid and card.get("equivalenceNote"):
                notes.add(card["equivalenceNote"])
        rows.append(dict(playableId=pid, name=playables[pid]["name"], required=qty, owned=owned[pid],
                         reserved=unavailable[pid], available=available, missing=missing,
                         unitPriceCents=price, subtotalCents=subtotal, priceSource=source,
                         equivalenceNotes=sorted(notes), excludedOwned=excluded[pid]))
        summary["missingCopies"] += missing
        if subtotal is not None:
            summary["knownCostCents"] += subtotal
        elif missing:
            summary["unpricedCopies"] += missing
            summary["unpricedItems"] += 1
    summary["complete"] = summary["unpricedCopies"] == 0
    return {"rows": rows, "summary": summary}

