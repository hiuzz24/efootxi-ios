"""Read-only O20 name lookup from the shipped Player.bin, never a save index.

Names are the native Chinese/English UTF-8 fields, keyed by full card ID. The caller keeps
its own inventory, sort and exact copy identity. This module adds no protocol
field and must not filter LOGIN/ENTRY_INFO account snapshots.
"""
from __future__ import annotations

import functools
import gzip
import hashlib
import json
from pathlib import Path
import unicodedata

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-player-names.json.gz'
CURRENT_NAMES = DATA_FILE.with_name('efootxi-player-names-current.json.gz')
EXTERNAL = Path(__file__).resolve().parents[3] / 'Download/efootxi-player-names.json.gz'
LAYOUT = dict(stride=400, id_offset=8, name_offset=88, name_width=61, name_count=5,
              search_fields=[2,3,4])
MAX_BYTES = 32 * 1024 * 1024
MAX_ROWS = 60000
MAX_QUERY = 128


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def revision(document):
    return hashlib.sha256(compact({k:v for k,v in document.items() if k != 'revision'})
                          .encode('utf8')).hexdigest()


def validate_data(document):
    if (not isinstance(document, dict) or document.get('schema') != 1
            or document.get('layout') != LAYOUT
            or not isinstance(document.get('names'), dict)
            or not 1 <= len(document['names']) <= MAX_ROWS
            or document.get('revision') != revision(document)):
        raise ValueError('invalid native player name index')
    source = document.get('source') or {}
    for field in ('cpk_sha256', 'wrapped_player_sha256', 'decoded_player_sha256'):
        value = source.get(field)
        if (not isinstance(value, str) or len(value) != 64
                or any(c not in '0123456789abcdef' for c in value)):
            raise ValueError('missing player name source identity')
    for key, names in document['names'].items():
        if (not isinstance(key, str) or not key.isascii() or not key.isdecimal()
                or str(int(key)) != key or not 0 < int(key) < 1 << 63
                or not isinstance(names, list) or not 1 <= len(names) <= len(LAYOUT['search_fields'])):
            raise ValueError('invalid player name identity/aliases')
        for name in names:
            if (not isinstance(name, str) or not name or name != name.strip()
                    or len(name.encode('utf8')) > 60
                    or any(ord(c) < 32 or ord(c) == 127 for c in name)):
                raise ValueError('invalid native player name')
        if len(set(names)) != len(names):
            raise ValueError('duplicate native name aliases')
    return document


def normalize(text):
    """Ignore punctuation/symbols; case, width and Latin accents are equivalent."""
    value = unicodedata.normalize('NFKC', text).casefold()
    value = ''.join(c for c in unicodedata.normalize('NFD', value)
                    if unicodedata.category(c) != 'Mn'
                    and unicodedata.category(c)[0] not in ('P','S'))
    return ' '.join(value.split())


def query_terms(query):
    if not isinstance(query, str) or len(query) > MAX_QUERY:
        raise ValueError('player name query must be at most 128 characters')
    if any(ord(c) < 32 and c not in '\t\n\r' for c in query):
        raise ValueError('invalid player name query')
    # None means the player actually cleared the input. Nonempty symbol-only
    # input is an active search with zero terms/results, never "show all".
    return None if not query.strip() else tuple(normalize(query).split())


class NameIndex:
    def __init__(self, document, *, additional=None):
        document = validate_data(document)
        self.revision = document['revision']
        self._names = {} if additional is None else dict(additional._names)
        self._display = {} if additional is None else dict(additional._display)
        if additional is not None:
            self.revision = hashlib.sha256((self.revision + additional.revision).encode('ascii')).hexdigest()
        for key, aliases in document['names'].items():
            self._display[key] = aliases
            folded = [normalize(name) for name in aliases]
            # Allow either spelling with or without internal spaces, while
            # retaining token-based partial queries such as "ric qua".
            self._names[key] = tuple(dict.fromkeys(folded + [n.replace(' ','') for n in folded]))

    def display_name(self, card_id, language):
        aliases = self._display.get(str(card_id), ())
        if language in ('zha', 'chi', 'zh-CN', 'zh-TW', ''):
            for name in aliases:
                if any('\u3400' <= c <= '\u9fff' for c in name):
                    return name
        return aliases[-1] if aliases else None

    def matching_ids(self, query, *, candidate_ids=None):
        """None means no active search; otherwise full card IDs as strings.

        candidate_ids narrows the view, not the name corpus. No inventory is
        cached: new purchases, releases and duplicate copies remain up to date.
        """
        terms = query_terms(query)
        if terms is None:
            return None
        if not terms:
            return frozenset()
        candidates = (self._names if candidate_ids is None
                      else dict.fromkeys(str(value) for value in candidate_ids))
        return frozenset(key for key in candidates
                         if any(all(term in name for term in terms)
                                for name in self._names.get(key, ())))


@functools.lru_cache(maxsize=4)
def _load(path, mtime_ns, size, *, additional=None):
    # Keyed by the installed data file, so a weekly replacement invalidates the
    # normalized index. Never retain the full inventory or a database connection.
    with gzip.open(path, 'rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('player name index decompression limit exceeded')
    return NameIndex(json.loads(raw), additional=additional)


def load_index(path=None):
    selected = (EXTERNAL if EXTERNAL.is_file() else DATA_FILE) if path is None else Path(path)
    stat = selected.stat()
    additional = None
    if path is None and CURRENT_NAMES.is_file():
        additional = load_index(CURRENT_NAMES)
    return _load(str(selected.resolve()), stat.st_mtime_ns, stat.st_size, additional=additional)


def reviewed_definition_rows():
    import diy_cards
    import selected_weekly
    import argentina_2022
    import diy_nov08
    import weekly_card_catalog
    documents = (diy_cards.load_data(), selected_weekly.load_data(), argentina_2022.load_data(),
                 *weekly_card_catalog.documents(), diy_nov08.load_data())
    for document in documents:
        if document is not None:
            yield from document['cards'].items()
            yield from document.get('standard_cards', {}).items()


def matching_ids(query, *, candidate_ids=None, index=None, include_diy=None):
    # A cleared search must restore the unfiltered view even before an optional
    # resource has been read. Nonempty searches do not silently return all rows
    # if the name index is missing/corrupt: surface the failure to the UI.
    terms = query_terms(query)
    if terms is None:
        return None
    if not terms:
        return frozenset()
    candidates = None if candidate_ids is None else tuple(str(v) for v in candidate_ids)
    matches = (load_index() if index is None else index).matching_ids(
        query, candidate_ids=candidates)
    if include_diy is False or (include_diy is None and index is not None):
        return matches
    # The reviewed definitions supply aliases for cards added after the native index.
    result = set(matches)
    allowed = None if candidates is None else set(candidates)
    for cid, row in reviewed_definition_rows():
        if allowed is not None and cid not in allowed:
            continue
        names = (row['label'][0], row.get('zh_name', ''))
        for name in names:
            normalized = normalize(name)
            if any(all(term in alias for term in terms)
                   for alias in (normalized, normalized.replace(' ', ''))):
                result.add(cid)
                break
    return frozenset(result)


def filter_players(players, query, *, index=None):
    """Filter raw gameplayer objects without cloning, mutation or deduplication.

    Call before GP pagination, or on a dedicated owned-list response only.
    Existing sorting/filtering can be applied before or after this operation.
    """
    terms = query_terms(query)
    if terms is None:
        return players
    if not terms:
        return []
    matches = matching_ids(query, candidate_ids=(
        (player.get('gameplayer_id') or {}).get('id') for player in players), index=index)
    return [player for player in players
            if str((player.get('gameplayer_id') or {}).get('id')) in matches]
