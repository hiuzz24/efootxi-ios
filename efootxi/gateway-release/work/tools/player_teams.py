"""Native card affiliation IDs, independent of country/filter ID numbering."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path


OFFICIAL_REVIEW = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-official-player-affiliations.json'

# Official LiveData 2026110502, Team.bin/1600 byte 2 bit 6. This also
# covers licensed and tournament variants whose full team IDs exceed 100.
NATIONAL_TEAM_IDS = (frozenset(range(1, 60)) - {25, 58}) | frozenset({
    1002, 1010, 1011, 1012, 1013, 1015, 1022, 1026, 1029, 1031, 1032,
    1040, 1041, 1044, 1046, 1051, 1055, 1058, 1059, 1067, 1081, 1083,
    1087, 1099, 1113, 1128, 1129, 1141, *range(1164, 1185), 1550, 1551,
    5439, 5440, *range(5743, 5765), 5976, 5986, 5987, 5988, 6051, 6052,
    *range(6061, 6066), *range(6121, 6189), *range(49204, 49210), 50154,
    50162, 50163, 50164, 50165, 50174, 50178, 50184, 50336, 54902, 54903,
    54909, *range(81952, 81959), 82960, 82961, 82964, 82971, 82987, 83003,
    *range(87981, 87985), 88041, 88045, 88047, 88059, 88067, 88068, 88069,
})

DIY_KANE_ID = 89037893318839
DIY_KANE_TEAMS = (127, 5)  # Detail affiliation: Bayern; native card theme remains England.

RODRI_SPAIN_SHOW_TIME = 106732621770975
RODRI_SPAIN_TEAMS = (173, 7)

# Exact authored card themes reviewed against the supplied/local originals.
# Team IDs are independent of Country IDs. Historical club affiliation stays
# available in the payload even when the native card's emblem is national.
DIY_NATIONAL_THEMES = {
    89037893318839: 5,   # Kane, England kit
    89136409345004: 6,   # Eusebio, Portugal kit
    89136409345906: 50,  # Redondo, Argentina kit
    89136409345910: 5,   # Bobby Moore, England/1966 trophy
    89136409345913: 7,   # Ramos, Spain/2010 trophy
    90033789803313: 54,  # Fan Zhiyi, China kit
    90034058238770: 54,  # Sun Jihai, China kit
    90034326674227: 44,  # Valderrama, Colombia kit
    90034863545140: 50,  # Kempes, Argentina kit
}

# POTW 5 Nov '26: the original importer omitted affiliation and Country fields
# when only a public listing was cached. Exact official Player/400 records,
# hash-checked against each catalogue entry, supply (club Team, Country).
# These are separate numbering spaces; Country must never fill national Team.
_MISSING_WEEKLY_METADATA = {
    52904870384358: (250, 224),   # Wout Weghorst
    52904870390175: (101, 204),   # Declan Rice
    52904870395176: (114, 76),    # Achraf Hakimi
    52904870401051: (108, 204),   # Anthony Gordon
    52904870408141: (102, 204),   # Morgan Rogers
    52904870408433: (179, 224),   # Jan Paul van Hecke
    52904870409986: (4183, 13),   # Sakamoto Tatsuhiro
    52904870417884: (377, 224),   # Bart Verbruggen
    52904870434359: (121, 197),   # Diego Moreira
    52904870440802: (109, 236),   # Dean Huijsen
    52904870454853: (120, 198),   # Kerim Alajbegovic
}

# Full official card IDs with the old exact (club, national) pair and its
# reviewed replacement. Country.bin IDs are a separate numbering space.
_TEAM_CORRECTIONS = {
    # Same exact 400-byte Liverpool record in formal r1525 and current official
    # Player.bin; do not replace this historical card with a current transfer.
    87961735641853: ((109, 0), (103, 0)),
    52904065017404: ((194, 236), (194, 7)),
    52904065015143: ((102, 204), (102, 5)),
    52904065082917: ((119, 208), (119, 8)),
    52904065083048: ((108, 146), (108, 45)),
    52904065086128: ((172, 144), (172, 50)),
    52904065091897: ((101, 146), (101, 45)),
    52904065101526: ((118, 202), (118, 13)),
    52904065101813: ((382, 13), (382, 52)),
    52904065102364: ((173, 197), (173, 9)),
    52904065107464: ((122, 228), (122, 6)),
    52904065150952: ((109, 56), (109, 1051)),
    88046292698013: ((121, 224), (121, 10)),
    88046292727298: ((108, 56), (108, 1051)),
    88046292831741: ((109, 236), (109, 7)),
    105849200712620: ((102, 0), (0, 5)),
    105895640018201: ((327, 152), (327, 49)),
    105895640023032: ((192, 115), (192, 6162)),
    105895640026060: ((4183, 122), (4183, 41)),
    105895640034532: ((112, 224), (112, 10)),
    105895640038861: ((110, 224), (110, 10)),
    105895640039002: ((132, 204), (132, 5)),
    105895640046646: ((117, 236), (117, 7)),
    105895640052973: ((217, 83), (217, 38)),
    106746899114039: ((5741, 53), (0, 49205)),
    106797935502918: ((107, 0), (0, 81958)),
    106800535874911: ((109, 197), (109, 9)),
    106800535966712: ((179, 224), (179, 10)),
    106800535982322: ((125, 146), (125, 45)),
}

_COUNTRY_CORRECTIONS = {
    89062052470103: (None, 144),
    # Reviewed DIY records: fill the missing Country ID for display only.
    # Their historical club and zero national-team affiliation stay intact.
    89138019701162: (None, 228),
    89064468641700: (None, 146),
    106771293203810: (146, 21),
}


def split_base_teams(team_id: int, national_id: int) -> tuple[int, int]:
    """Move a known national affiliation out of the club-emblem field.

    Local record +16 stores the card's affiliation, which can be a club OR a
    national team. Existing cards imported using that word need the same repair
    at response time. An explicit national field takes precedence; countryId
    and _nation_id belong to another numbering space and must never be used here.
    """
    if type(team_id) is int and team_id in NATIONAL_TEAM_IDS:
        return 0, national_id or team_id
    return team_id, national_id


def _card_id(player):
    identity = player.get('gameplayer_id')
    value = identity.get('id') if isinstance(identity, dict) else None
    return value if type(value) is int else None


@lru_cache(maxsize=1)
def _official_review():
    try:
        data = json.loads(OFFICIAL_REVIEW.read_text(encoding='utf8'))
    except FileNotFoundError:
        return {}, {}, {}, {}, {}
    if data.get('schema') not in (1, 2):
        raise ValueError('Unrecognized official card affiliation review')
    entries = {int(cid): {tuple(row['old']): tuple(row['new']) for row in rows}
               for cid, rows in data['entries'].items()}
    nations = {int(team): country for team, country in data['historical_nations'].items()}
    countries = {int(cid): country for cid, country in data.get('official_countries', {}).items()}
    # Schema 1 could supply the current base player's club for a historical card.
    national_clubs = {}
    if data['schema'] == 2:
        national_clubs = {int(cid): tuple(pair) for cid, pair in data['national_club_assignments'].items()}
    leagues = {int(team): league for team, league in data.get('club_leagues', {}).items()}
    return entries, nations, countries, national_clubs, leagues


def card_base_teams(player):
    current = player.get('initial_base_team_id', 0), player.get('initial_base_national_team_id', 0)
    reviewed, _, _, national_clubs, _ = _official_review()
    cid = _card_id(player)
    assignment = national_clubs.get(cid)
    if assignment is not None:
        national, club = assignment
        return club, national
    corrections = reviewed.get(cid)
    if corrections is not None and all(type(team) is int for team in current):
        fixed = corrections.get(current)
        if fixed is not None:
            return fixed
    return _legacy_card_base_teams(player)


def card_club_league_id(player):
    """Look up the club's official league using the same affiliation as the detail badge."""
    club, _ = card_base_teams(player)
    return _official_review()[4].get(club)


def _legacy_card_base_teams(player):
    current = player.get('initial_base_team_id', 0), player.get('initial_base_national_team_id', 0)
    card_id = _card_id(player)
    # Exact Spain-themed Show Time row. Official base APK assigns Rodri to
    # Manchester B and Spain. Later LiveData's Barcelona and the temporary
    # Event Team 2 roster are not the historical card's club.
    if card_id == RODRI_SPAIN_SHOW_TIME:
        return RODRI_SPAIN_TEAMS
    missing = _MISSING_WEEKLY_METADATA.get(card_id)
    if missing is not None and current == (0, 0):
        return missing[0], 0
    correction = _TEAM_CORRECTIONS.get(card_id)
    if correction is not None and current == correction[0]:
        return correction[1]
    teams = split_base_teams(*current)
    if card_id == DIY_KANE_ID and teams in ((0, 5), DIY_KANE_TEAMS):
        return DIY_KANE_TEAMS
    national = DIY_NATIONAL_THEMES.get(card_id)
    if national is not None and teams[1] == 0:
        return teams[0], national
    return teams


def card_country_id(player):
    """Project reviewed Country IDs without modifying a definition or save."""
    cid = _card_id(player)
    verified = _official_review()[2].get(cid)
    if verified is not None:
        return verified
    current = player.get('_nation_id')
    missing = _MISSING_WEEKLY_METADATA.get(cid)
    if current in (None, 0) and missing is not None:
        return missing[1]
    correction = _COUNTRY_CORRECTIONS.get(cid)
    if correction is not None and current == correction[0]:
        return correction[1]
    if current in (None, 0):
        from official_player_defaults import definitions
        official = definitions().get(cid, {}).get('country')
        if official is not None:
            return official
        return _official_review()[1].get(card_base_teams(player)[1], current)
    return current
