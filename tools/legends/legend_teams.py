"""Club shown as the emblem on each legend card (initial_base_team_id; ids from Team.bin of this game).
Chosen from the card art: 100 Manchester United, 101 Arsenal, 109 Real Madrid (Madrid Chamartin B),
114 Paris Saint-Germain, 119 Internazionale, 120 Juventus (Piemonte BN), 127 Bayern (Muenchen RW),
20478 Shanghai Port FC (Espanyol is not in the game)."""
import json, os

TEAMS = {
    89136409121480: 119,   # R9 Big Time
    89136418985301: 109,   # Zidane Big Time
    88046292734664: 119,   # R9 Epic
    88046292753409: 101,   # Henry Epic
    89136409088426: 100,   # CR7 Big Time
    89136409128927: 120,   # Pogba Big Time
    89136409140225: 101,   # Henry Epic (V16)
    89136409140226: 100,   # C. Ronaldo Big Time (V16 A, Man Utd art)
    89136409140227: 109,   # C. Ronaldo Big Time (V16 B, Real Madrid art)
    89136409140229: 120,   # Paul Pogba Big Time (V16)
    89136409140230: 127,   # Arjen Robben Big Time
    89136409123906: 127,   # Robert Lewandowski Big Time
    580542676376992: 114,  # Neymar Jr Big Time
    89136409091233: 109,   # Sergio Ramos Big Time
    89136418985309: 20478, # Wu Lei Big Time
    # v1.4.0 DIY Big Time cards
    89064468641700: 119,   # Big Time Ronaldo 1997/98 (Inter Milan)
    89138019701162: 109,   # Big Time Cristiano Ronaldo 3 Apr 2018 (Real Madrid)
    89138019736642: 127,   # Big Time Lewandowski 22 Sep 2015 (Bayern Munich)
    89138019956641: 109,   # Big Time Zidane 15 May 2002 (Real Madrid)
    89138019956642: 101,   # Big Time Henry 21 Feb 2006 (Arsenal)
    89138019956741: 0,     # Big Time Yashin 23 Oct 1963
    89138019956841: 108,   # Big Time Messi 1 May 2019 (Barcelona)
    89138019957041: 109,   # Big Time Di Stefano 18 March 1959 (Real Madrid)
    89327535389177: 1247,  # Big Time Internacional 14 Dec 1975
    89327803698671: 327,   # Big Time Maradona 22 Jun 1986
    90133915245911: 108,   # Big Time Messi 27 Apr 2011 (Barcelona)
    # v1.4.0 Highlight/Featured cards with known teams
    52904333527391: 102, 52904333532168: 196, 52904333543847: 173, 52904333551882: 109,
    52904333576000: 108, 52912655014117: 109, 52912655024346: 101, 52912655044507: 114,
    52912655053878: 126, 52912655057395: 114, 53991228698710: 274, 53991228723165: 137,
    88045755960823: 168, 105891076607840: 126, 105891076647837: 126, 105896176839655: 273,
    105896176917926: 173, 106800804376628: 108, 106800804418912: 114, 106802146570881: 126,
    # 73efootball V17 legends-v10 Big Time cards (club from the card art; national-team art -> team 0 + NATIONS)
    0x5111b000ad5b: 173,   # Kevin De Bruyne (Manchester City)
    0x5111b000af28: 103,   # Virgil van Dijk (Liverpool)
    0x5111b0008532: 0,     # Luka Modric (Croatia)
    0x5111b00090f2: 0,     # Angel Di Maria (Argentina)
    0x2513e40020def: 0,    # Diego Maradona (Argentina)
    0x250101000f884: 119,  # Marco Materazzi (Internazionale)
}
# National team shown instead of a club (initial_base_national_team_id, as official national-team cards: 24 Croatia, 50 Argentina)
NATIONS = {0x5111b0008532: 24, 0x5111b00090f2: 50, 0x2513e40020def: 50}
