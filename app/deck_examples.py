"""Refer�ncias de torneio, em separado dos decks public�veis."""
from collections import Counter
import json
from urllib.parse import urlsplit

from .domain import fail


COVERAGE_FIELDS = ("listedCopies", "matchedCopies", "unmappedCopies", "coverageComplete")


def _text(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} deve ser texto n�o vazio")
    return value


def _url(row, key):
    value = _text(row, key)
    parsed = urlsplit(value)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or any(char.isspace() for char in value)):
        raise ValueError(f"{key} deve ser URL HTTP(S)")
    return value


def _image_url(value):
    if (not isinstance(value, str) or "\\" in value
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == "https" and parsed.hostname and parsed.port != 0
                and parsed.username is None and parsed.password is None):
            return value
    except ValueError:
        pass
    return None


def _cover_card(source_card_url, items):
    matches = [item for item in items if item["sourceCardUrl"] == source_card_url]
    if len(matches) != 1 or matches[0]["imageUrl"] is None:
        return None
    return {key: matches[0][key] for key in
            ("sourceName", "setCode", "number", "sourceCardUrl", "imageUrl")}


def _source_item(item, playables, prints):
    if not isinstance(item, dict):
        raise ValueError("Linha do exemplo deve ser objeto")
    quantity = item.get("quantity")
    if type(quantity) is not int or quantity < 1:
        raise ValueError("Quantidade deve ser inteira e positiva")
    mapping = item.get("mappingStatus")
    legality = item.get("legalityStatus")
    if mapping not in ("matched", "pending") or legality not in ("legal", "illegal", "unknown"):
        raise ValueError("Estado da refer�ncia inv�lido")
    playable_id = item.get("playableId")
    matched = mapping == "matched" and isinstance(playable_id, str) and playable_id in playables
    preferred = item.get("preferredPrintId")
    card = prints.get(preferred) if isinstance(preferred, str) else None
    return dict(sourceName=_text(item, "sourceName"), quantity=quantity,
                setCode=_text(item, "setCode"), number=_text(item, "number"),
                sourceCardUrl=_url(item, "sourceCardUrl"),
                imageUrl=_image_url(item.get("imageUrl")),
                playableId=playable_id if matched else None,
                preferredPrintId=preferred if matched and card and card["playableId"] == playable_id else None,
                mappingStatus="matched" if matched else "pending", legalityStatus=legality)


def _example(row, playables, prints):
    if not isinstance(row, dict):
        raise ValueError("Exemplo deve ser objeto")
    tournament = row.get("tournament")
    source_items = row.get("items")
    if not isinstance(tournament, dict) or not isinstance(source_items, list) or not source_items:
        raise ValueError("Exemplo exige torneio e linhas de origem")
    placement = tournament.get("placement")
    if not (type(placement) is int and placement > 0):
        placement = _text(tournament, "placement")
    date = _text(tournament, "date") if tournament.get("date") is not None else None
    items = [_source_item(item, playables, prints) for item in source_items]
    listed = sum(item["quantity"] for item in items)
    matched = sum(item["quantity"] for item in items if item["mappingStatus"] == "matched")
    result = dict(id=_text(row, "id"), name=_text(row, "name"), archetype=_text(row, "archetype"),
                  sourceName=_text(row, "sourceName"), sourceUrl=_url(row, "sourceUrl"),
                  formatLabel=_text(row, "formatLabel"),
                  tournament=dict(name=_text(tournament, "name"), date=date,
                                  placement=placement, url=_url(tournament, "url")),
                  coverCard=_cover_card(row.get("coverCardSourceUrl"), items),
                  items=items, listedCopies=listed, matchedCopies=matched,
                  unmappedCopies=listed - matched, coverageComplete=listed == matched,
                  coverageStatus="complete" if listed == matched else "partial")
    if row.get("player") is not None:
        result["player"] = _text(row, "player")
    return result


def load_examples(data_dir, playables, prints):
    """L� o arquivo isolado s� quando uma rota D012 � consultada."""
    try:
        path = data_dir / "deck_examples.json"
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if (not isinstance(data, dict) or type(data.get("schemaVersion")) is not int
                or data["schemaVersion"] != 1 or not isinstance(data.get("examples"), list)):
            raise ValueError("Formato de exemplos inv�lido")
        examples = {}
        for row in data["examples"]:
            example = _example(row, playables, prints)
            if example["id"] in examples:
                raise ValueError("ID de exemplo duplicado")
            examples[example["id"]] = example
        return examples
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        fail(503, "DECK_EXAMPLES_UNAVAILABLE", "Arquivo de exemplos de torneio indispon�vel ou inv�lido.")


def compare_example(example, collection, reserved, playables, prints, mode):
    """Compara posse f�sica por identidade confirmada, com reservas por lote."""
    required, owned, unavailable = Counter(), Counter(), Counter()
    for item in example["items"]:
        if item["mappingStatus"] == "matched":
            required[item["playableId"]] += item["quantity"]
    for lot in collection:
        card = prints.get(lot["printId"])
        if card and card["playableId"] in required:
            playable_id = card["playableId"]
            owned[playable_id] += lot["quantity"]
            unavailable[playable_id] += reserved.get(lot["id"], 0)
    rows = []
    for playable_id, quantity in required.items():
        available = max(0, owned[playable_id] - unavailable[playable_id])
        rows.append(dict(playableId=playable_id, name=playables[playable_id]["name"],
                         required=quantity, owned=owned[playable_id], reserved=unavailable[playable_id],
                         available=available, missing=max(0, quantity - available)))
    summary = {key: example[key] for key in COVERAGE_FIELDS}
    summary["knownMissingCopies"] = sum(row["missing"] for row in rows)
    return dict(example=example, rows=rows, summary=summary, mode=mode)

