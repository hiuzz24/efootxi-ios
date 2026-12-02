"""Confirmed appearance trial on one already-resolved owned-player copy.

This module is pure: callers own identity lookup, transactions and the original
editor baseline. Native definition resources are never edited. Shirt/socks/
boots do not acquire invented wire fields before their consumer is established.
"""
from __future__ import annotations

import copy
import functools
import json
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-appearance-catalog.json'
LANGUAGES = frozenset(('ara', 'bra', 'chi', 'eng', 'fra', 'ger', 'ind', 'ita',
                       'jpn', 'kor', 'mex', 'por', 'rus', 'spa', 'tha', 'tur', 'use', 'zha'))


@functools.lru_cache(maxsize=1)
def _definition():
    value = json.loads(CATALOG.read_text(encoding='utf-8'))
    if (not isinstance(value, dict) or value.get('schema') != 1 or value.get('status') != 'confirmed_trial'
            or value.get('field') != 'goal_performance' or value.get('parameter_index') != 59
            or value.get('allowed_ids') != [0, 94]
            or any(type(item) is not int for item in value.get('allowed_ids', []))
            or value.get('category_string_id') != 2294037
            or not isinstance(value.get('category_labels'), dict)
            or set(value['category_labels']) != LANGUAGES
            or any(not isinstance(text, str) or not text.strip()
                   for text in value['category_labels'].values())
            or not isinstance(value.get('language_aliases'), dict)
            or any(code not in LANGUAGES for code in value['language_aliases'].values())):
        raise ValueError('unsupported appearance option catalog')
    return value


def catalog(language='eng'):
    """Localized public fields; no unproved clothing or animation options."""
    definition = _definition()
    code = language if language in LANGUAGES else definition['language_aliases'].get(language, 'eng')
    label = definition['category_labels'][code]
    field = dict(key='goal_performance', parameter_index=59, label=label,
                 category_string_id=2294037,
                 options=[dict(value=value, label=f'{label.rstrip()} · {value}')
                          for value in definition['allowed_ids']])
    return dict(schema=1, status='confirmed_trial', language=code, fields=[field],
                provenance=copy.deepcopy(definition['provenance']))


def apply(player, changes):
    """Return a private copy changing only the confirmed parameter59 field.

    Unknown current values survive unless the caller explicitly changes this
    field. The owner records its exact pre-edit value for reset; 0 is not used
    as an invented reset baseline.
    """
    if not isinstance(player, dict) or not isinstance(changes, dict):
        raise ValueError('invalid appearance edit')
    identity = player.get('gameplayer_id')
    if (not isinstance(identity, dict)
            or any(type(identity.get(key)) is not int or identity[key] <= 0
                   for key in ('id', 'serial'))):
        raise ValueError('appearance edit requires a complete owned-player identity')
    parameters = player.get('parameters')
    if not isinstance(parameters, list) or len(parameters) != 147:
        raise ValueError('appearance edit requires native147 parameters')
    if set(changes) - {'goal_performance'}:
        raise ValueError('unsupported appearance field')
    if 'goal_performance' in changes:
        value = changes['goal_performance']
        if type(value) is not int or value not in _definition()['allowed_ids']:
            raise ValueError('unsupported goal-performance option')
    result = copy.deepcopy(player)
    if 'goal_performance' in changes:
        result['parameters'][59] = changes['goal_performance']
    return result
