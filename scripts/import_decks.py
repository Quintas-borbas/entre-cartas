"""Offline deck normalization; never fetches data, publishes, or infers equivalences.

The result is a review artifact, not a certificate of format legality. Only IDs
and equivalences already present in the supplied catalog may be resolved.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlparse


def _text(value):
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def _positive_integer(value):
    return type(value) is int and value > 0


def _url(value):
    return isinstance(value, str) and urlparse(value).scheme in {"https", "http"} and bool(urlparse(value).netloc)


def _iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Data deve usar YYYY-MM-DD.")
    return date.fromisoformat(value)


class Catalog:
    def __init__(self, data):
        if not isinstance(data, dict) or data.get("schemaVersion") != 1:
            raise ValueError("Cat�logo deve usar schemaVersion 1.")
        self.playables = self._index(data.get("playableCards"), "playableCards")
        self.prints = self._index(data.get("cardPrints"), "cardPrints")
        self.by_identity = defaultdict(list)
        self.by_reference = defaultdict(list)
        for card in self.prints.values():
            if not isinstance(card.get("playableId"), str) or card["playableId"] not in self.playables:
                raise ValueError("Impress�o com playableId ausente no cat�logo.")
            if any(not isinstance(card.get(key), str) or not card[key].strip() for key in ("name", "setCode", "number")):
                raise ValueError("Impress�o precisa de name, setCode e number textuais.")
            self.by_identity[card["playableId"]].append(card)
            key = tuple(_text(card[field]) for field in ("name", "setCode", "number"))
            self.by_reference[key].append(card)
        for card in self.playables.values():
            limit = card.get("copyLimit")
            if "copyLimit" not in card or (limit is not None and not _positive_integer(limit)) or not isinstance(card.get("copyLimitKey"), str) or not card["copyLimitKey"].strip():
                raise ValueError("Identidade precisa de copyLimit e copyLimitKey expl�citos.")

    @staticmethod
    def _index(rows, label):
        if not isinstance(rows, list):
            raise ValueError(f"{label} precisa ser uma lista.")
        result = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or row["id"] in result:
                raise ValueError(f"ID ausente ou duplicado em {label}.")
            result[row["id"]] = row
        return result


def _problem(code, message, **details):
    return {"code": code, "message": message, **details}


def _resolve(row, catalog, location, errors):
    if not isinstance(row, dict) or not _positive_integer(row.get("quantity")):
        errors.append(_problem("INVALID_QUANTITY", "Quantidade deve ser um inteiro positivo.", **location))
        return None
    quantity = row["quantity"]
    print_id = row.get("printId", row.get("preferredPrintId"))
    if "printId" in row and "preferredPrintId" in row and row["printId"] != row["preferredPrintId"]:
        errors.append(_problem("REFERENCE_MISMATCH", "printId e preferredPrintId divergem.", **location))
        return None
    identity = row.get("playableId")
    card = None
    if print_id is not None:
        if not isinstance(print_id, str) or print_id not in catalog.prints:
            errors.append(_problem("UNKNOWN_PRINT", "Impress�o n�o encontrada no cat�logo.", **location))
            return None
        card = catalog.prints[print_id]
    elif any(key in row for key in ("name", "setCode", "number")):
        if any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("name", "setCode", "number")):
            errors.append(_problem("INCOMPLETE_REFERENCE", "Informe nome, expans�o e n�mero.", **location))
            return None
        candidates = catalog.by_reference.get(tuple(_text(row[field]) for field in ("name", "setCode", "number")), [])
        if len(candidates) != 1:
            errors.append(_problem("AMBIGUOUS_PRINT" if candidates else "UNRESOLVED_CARD",
                                   "Refer�ncia amb�gua; use printId." if candidates else "Carta n�o resolvida; confira nome, expans�o e n�mero.",
                                   candidates=[item["id"] for item in candidates], **location))
            return None
        card = candidates[0]
    if card:
        if identity is not None and identity != card["playableId"]:
            errors.append(_problem("IDENTITY_MISMATCH", "Impress�o n�o pertence � identidade informada.", **location))
            return None
        # Even an explicit print ID must not silently override supplied reference fields.
        for field in ("name", "setCode", "number"):
            if field in row and (not isinstance(row[field], str) or _text(row[field]) != _text(card[field])):
                errors.append(_problem("REFERENCE_MISMATCH", "Refer�ncia diverge da impress�o informada.", field=field, **location))
                return None
        identity, print_id = card["playableId"], card["id"]
    if not isinstance(identity, str) or identity not in catalog.playables:
        errors.append(_problem("UNKNOWN_IDENTITY", "Identidade jog�vel n�o encontrada no cat�logo.", **location))
        return None
    return {"playableId": identity, "quantity": quantity, "preferredPrintId": print_id}


def _metadata_errors(metadata):
    errors = []
    origin = metadata.get("origin")
    if origin is not None and (not isinstance(origin, str) or origin not in {"tournament", "demo"}):
        errors.append(_problem("UNSUPPORTED_ORIGIN", "Origem deve ser tournament ou demo neste importador de pesquisa."))
    if origin == "tournament":
        tournament = metadata.get("tournament")
        if not _url(metadata.get("sourceUrl")):
            errors.append(_problem("MISSING_SOURCE", "Lista de torneio exige URL de origem."))
        if not isinstance(metadata.get("author"), str) or not metadata["author"].strip():
            errors.append(_problem("MISSING_AUTHOR", "Lista de torneio exige autoria identificada."))
        if not isinstance(tournament, dict):
            errors.append(_problem("MISSING_TOURNAMENT", "Lista de torneio exige metadados do evento."))
        else:
            if not isinstance(tournament.get("name"), str) or not tournament["name"].strip() or not _url(tournament.get("url")) or not _positive_integer(tournament.get("placement")):
                errors.append(_problem("INVALID_TOURNAMENT", "Evento exige nome, URL e coloca��o inteira positiva."))
            try:
                _iso_date(tournament.get("date", ""))
            except (ValueError, TypeError):
                errors.append(_problem("INVALID_TOURNAMENT_DATE", "Data do evento deve usar YYYY-MM-DD."))
        for field in ("id", "name", "archetype", "formatId"):
            if not isinstance(metadata.get(field), str) or not metadata[field].strip():
                errors.append(_problem("MISSING_METADATA", f"Lista de torneio exige {field}.", field=field))
    return errors


def _finish(rows, catalog, metadata, errors):
    items = []
    grouped = {}
    for row, location in rows:
        item = _resolve(row, catalog, location, errors)
        if item is None:
            continue
        key = (item["playableId"], item["preferredPrintId"])
        if key in grouped:
            grouped[key]["quantity"] += item["quantity"]
        else:
            grouped[key] = item
            items.append(item)
    mapping_valid = not errors
    errors.extend(_metadata_errors(metadata))
    total = sum(item["quantity"] for item in items)
    if total != 60:
        errors.append(_problem("DECK_SIZE", "Lista deve conter exatamente 60 cartas resolvidas.", actual=total, expected=60))
    format_id = metadata.get("formatId", "standard-br")
    if format_id != "standard-br":
        errors.append(_problem("UNSUPPORTED_FORMAT", "Somente standard-br est� no escopo deste importador."))
    counts = defaultdict(int)
    limits = defaultdict(list)
    legality_pending = False
    illegal = False
    for item in items:
        identity = catalog.playables[item["playableId"]]
        key = identity["copyLimitKey"]
        counts[key] += item["quantity"]
        if identity["copyLimit"] is not None:
            limits[key].append(identity["copyLimit"])
        candidates = ([catalog.prints[item["preferredPrintId"]]] if item["preferredPrintId"] else catalog.by_identity[item["playableId"]])
        states = []
        for candidate in candidates:
            legality = candidate.get("legality", {})
            # Never infer legal from mark, date of tournament, or a different region/format.
            state = legality.get("status") if legality.get("formatId") == format_id else "unknown"
            try:
                _iso_date(legality.get("asOf", ""))
                evidenced = _url(legality.get("sourceUrl")) and isinstance(legality.get("reason"), str) and bool(legality["reason"].strip())
            except (ValueError, TypeError):
                evidenced = False
            states.append(state if evidenced else "unknown")
        if "legal" not in states:
            is_illegal = bool(states) and all(state == "illegal" for state in states)
            illegal |= is_illegal
            legality_pending |= not is_illegal
            errors.append(_problem("ILLEGAL_CARD" if is_illegal else "LEGALITY_PENDING",
                                   "Carta sem impress�o legal conforme evid�ncia do cat�logo fornecido.", playableId=item["playableId"], preferredPrintId=item["preferredPrintId"]))
    for key, quantity in counts.items():
        if limits[key] and quantity > min(limits[key]):
            errors.append(_problem("COPY_LIMIT", "Limite de c�pias excedido para o mesmo nome/regras do cat�logo.", copyLimitKey=key, actual=quantity, limit=min(limits[key])))
    deck = deepcopy(metadata)
    deck["items"] = items
    return {"deck": deck, "errors": errors, "validation": {
        "mappingValid": mapping_valid, "totalCards": total,
        "legalityStatus": "illegal" if illegal else "unknown" if legality_pending or not items or not mapping_valid or format_id != "standard-br" else "catalog-evidence-only",
        "readyForReview": not errors, "publicationApproved": False,
        "warnings": [_problem("FORMAT_REVIEW_REQUIRED", "Normaliza��o n�o certifica legalidade atual nem valida todas as regras especiais. Rever fontes, vig�ncia e lista com o gerente antes de publicar.")],
    }}


def normalize_text(text, catalog_data, metadata=None):
    """Parse `4 Nome SET 123` or `4 <printId>`; return all line errors."""
    catalog = Catalog(catalog_data)
    if not isinstance(text, str):
        raise ValueError("Lista textual deve ser string.")
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("Metadados devem ser um objeto.")
    rows, errors = [], []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("\ufeff").strip()
        if not line or line.startswith(("#", "//")):
            continue
        if re.fullmatch(r"(?:Pok�mon|Pokemon|Pok[e�]mon|Trainer|Trainers|Treinadores|Energy|Energies|Energia|Energias)\s*:\s*[0-9]+", line, re.IGNORECASE) or re.fullmatch(r"Total (?:Cards|de cartas)\s*:\s*[0-9]+", line, re.IGNORECASE):
            continue
        match = re.fullmatch(r"([0-9]+)\s+(.+)", line)
        if not match:
            errors.append(_problem("INVALID_LINE", "Use quantidade + printId ou quantidade + nome + expans�o + n�mero.", line=number, text=raw))
            continue
        quantity, reference = int(match[1]), match[2]
        if reference in catalog.prints or ":" in reference and " " not in reference:
            row = {"quantity": quantity, "printId": reference}
        else:
            parts = reference.rsplit(None, 2)
            row = {"quantity": quantity, **(dict(zip(("name", "setCode", "number"), parts)) if len(parts) == 3 else {"name": reference})}
        rows.append((row, {"line": number, "text": raw}))
    return _finish(rows, catalog, metadata or {}, errors)


def normalize_json(payload, catalog_data):
    """Normalize one deck object; keep all metadata without fabricating provenance."""
    catalog = Catalog(catalog_data)
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("JSON deve ser um objeto de deck com items em lista.")
    metadata = deepcopy({key: value for key, value in payload.items() if key != "items"})
    rows = [(row, {"itemIndex": index}) for index, row in enumerate(payload["items"])]
    return _finish(rows, catalog, metadata, [])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--catalog", type=Path, default=Path(__file__).resolve().parents[1] / "data/cards.json")
    parser.add_argument("--format", choices=("text", "json"), default=None)
    parser.add_argument("--metadata", type=Path, help="Metadados JSON para entrada textual")
    parser.add_argument("--output", type=Path, help="Artefato de revis�o; s� � escrito se n�o houver erros")
    args = parser.parse_args(argv)
    try:
        raw = args.input.read_text(encoding="utf-8-sig")
        catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
        input_format = args.format or ("json" if args.input.suffix.lower() == ".json" else "text")
        if input_format == "json" and args.metadata:
            raise ValueError("--metadata se aplica apenas � entrada textual.")
        if args.output and args.output.resolve() in {args.input.resolve(), args.catalog.resolve(), *([args.metadata.resolve()] if args.metadata else [])}:
            raise ValueError("Sa�da n�o pode sobrescrever os arquivos de entrada.")
        if input_format == "json":
            result = normalize_json(json.loads(raw), catalog)
        else:
            metadata = json.loads(args.metadata.read_text(encoding="utf-8-sig")) if args.metadata else None
            result = normalize_text(raw, catalog, metadata)
        encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output and not result["errors"]:
            args.output.write_text(encoded, encoding="utf-8")
        print(encoded, end="")
        return 1 if result["errors"] else 0
    except (OSError, ValueError) as error:
        print(json.dumps({"error": {"code": "IMPORT_FAILED", "message": str(error)}}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

