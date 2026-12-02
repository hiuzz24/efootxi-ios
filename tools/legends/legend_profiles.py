"""Per-card base abilities applied before the even boost (player_codec.boost).
Wire index -> ability, in native_overall.PARAMETERS order (verified on Pogba/CR7 base rows):
 14 Offensive Awareness 18 Ball Control 17 Dribbling 19 Tight Possession 21 Low Pass 22 Lofted Pass
 20 Finishing 27 Place Kicking 28 Curl 23 Heading 15 Defensive Awareness 24 Ball Winning
 25 Aggression 37 Kicking Power 34 Speed 38 Acceleration 35 Balance 36 Physical Contact 39 Jump
 40 Stamina 26 Defensive Engagement | 47 Height (cm) 48 Weight (kg)
The source rows were unusable as-is (R9: Finishing 80, Lofted Pass 95, Aggression 91, Stamina 40;
Henry was a byte copy of R9), so each legend gets its own profile."""
def P(oa, bc, dr, tp, lp, lo, fi, pk, cu, he, da, bw, ag, kp, sp, ac, ba, pc, ju, st, de, h=None, w=None):
    out = {14: oa, 18: bc, 17: dr, 19: tp, 21: lp, 22: lo, 20: fi, 27: pk, 28: cu, 23: he, 15: da, 24: bw,
           25: ag, 37: kp, 34: sp, 38: ac, 35: ba, 36: pc, 39: ju, 40: st, 26: de}
    if h: out[47] = h
    if w: out[48] = w
    return out
R9 = P(96, 94, 97, 93, 80, 72, 97, 75, 82, 78, 40, 40, 60, 92, 96, 96, 88, 88, 75, 82, 45)
PROFILES = {
    0x5111b00092c8: R9,                                                                    # R9 Big Time
    0x5013e00092c8: R9,                                                                    # R9 Epic
    0x5111b0971555: P(85, 97, 92, 94, 94, 92, 85, 85, 88, 82, 70, 70, 72, 88, 78, 76, 88, 88, 78, 85, 72),   # Zidane
    0x5013e000dc01: P(95, 93, 95, 90, 86, 80, 95, 80, 90, 76, 50, 48, 62, 90, 97, 95, 86, 82, 80, 88, 50, h=188, w=83),  # Henry
    0x5111b00011aa: P(95, 90, 93, 88, 82, 80, 95, 90, 88, 92, 45, 45, 65, 97, 95, 94, 82, 85, 94, 88, 45),   # CR7
    0x5111b000afdf: P(85, 90, 88, 88, 90, 91, 82, 85, 85, 82, 78, 80, 82, 94, 82, 80, 75, 92, 85, 90, 80),   # Pogba
}
# 73efootball V16 legends-v10 cards: the same player keeps the same profile (Henry's V16 row is again an R9 copy).
PROFILES[0x5111b000dc01] = PROFILES[0x5013e000dc01]                              # Henry Epic (V16), face 56321
PROFILES[0x5111b000dc02] = PROFILES[0x5111b000dc03] = PROFILES[0x5111b00011aa]  # C. Ronaldo BT (V16 A/B)
PROFILES[0x5111b000dc05] = PROFILES[0x5111b000afdf]                              # Pogba BT (V16)
# Robben, Lewandowski, Neymar, Ramos, Wu Lei keep V16's own abilities (raised evenly by player_codec.boost).
