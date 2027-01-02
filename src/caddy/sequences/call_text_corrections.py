"""Feste Zuordnungen Call-Text -> Figuren, von David einzeln entschieden (intern#129).

Der Volltreffer-Abgleich (CallMatcher) findet fuer diese Texte nichts oder das
Falsche. Bestands-DBs stehen deshalb auf Figuren-IDs, die es seit dem
MS50-Umbau nicht mehr gibt, oder auf einer aehnlich klingenden Figur.

- SongDatabase._correct_call_texts() haengt vorhandene Zuordnungen um. Einmal je
  CORRECTIONS_VERSION, damit eine spaetere eigene Wahl des Callers stehen bleibt;
  verwaiste Zeilen bei jedem Start.
- SongDatabase.backfill_auto_mappings() nimmt die Liste fuer Texte ohne Zuordnung.

Kein Qt, kein SQL.
"""
QT_FREE = True

# Hochzaehlen, wenn sich die Liste aendert: Dann laeuft die Korrektur bei
# Bestandskunden erneut. Neue Figuren brauchen dazu REFERENCE_DATA_VERSION.
# Achtung: Sie prueft dann wieder die ganze Liste, nicht nur neue Eintraege. Hat
# der Caller einen Text inzwischen selbst auf Filler Words oder die gelistete
# falsche Figur zurueckgelegt, wird das ueberschrieben. Abhilfe waere eine
# Version je Eintrag.
CORRECTIONS_VERSION = 1

FILLER = "filler_words"

# Verwaiste Zeilen dieser Texte fallen weg: Es gibt keine passende Figur, sie
# sollen im Call-Mapping unter "Nicht gemappt" stehen.
WITHOUT_FIGURE = frozenset({"Flip The Top", "Half Breed Thru"})

# Call-Text: (Figuren, bisherige falsche Zuordnung). " + " verbindet die Figuren
# einer Menge, " | " trennt mehrere bisherige Zuordnungen, "" = keine bekannt.
_TABLE = {
    # Reine Face-Befehle, bisher verwaist, auf Filler Words oder ohne Zuordnung
    "Face In": ("call_face", ""),
    "Face Right": ("call_face", ""),
    "Face Your Partner": ("call_face", ""),
    "Girls Face In": ("call_face", ""),
    "All Face In": ("call_face", ""),
    "All Face Out": ("call_face", ""),
    "Face LEFT": ("call_face", ""),
    "Face Left (or Zag-Zag)": ("call_face", ""),
    "Face your Corner": ("call_face", ""),
    "Face Left": ("call_face", ""),
    "Face The Caller": ("call_face", ""),
    "Boys Face In": ("call_face", ""),
    "Heads Face": ("call_face", ""),
    "Face Your Corner": ("call_face", ""),
    "Sides Face": ("call_face", ""),
    "Others Face": ("call_face", ""),
    "Outsides Face": ("call_face", ""),
    "#1 Boy Face Right": ("call_face", ""),
    "#1 Position Face Your Corner (original partner)": ("call_face", ""),
    "#2 Boy Face Right": ("call_face", ""),
    "Center 4 Face The Caller": ("call_face", ""),
    "Centers Face": ("call_face", ""),
    "Centers Face Your Original Partner": ("call_face", ""),
    "Ends Face": ("call_face", ""),
    "Face The Back Of The Hall": ("call_face", ""),
    "Face The Fourth Position": ("call_face", ""),
    "Face Your Original Partner": ("call_face", ""),
    "Heads Face The Back Of The Hall": ("call_face", ""),
    "Inside Four Face Your Partner": ("call_face", ""),
    "Just The Ends Face In": ("call_face", ""),
    "Ladies Face Each Other": ("call_face", ""),
    "Leaders Face": ("call_face", ""),
    "Lonesome Boys Face In": ("call_face", ""),
    "Men Face Each Other": ("call_face", ""),
    "New Centers Face": ("call_face", ""),
    "Other Girl Face In": ("call_face", ""),
    "Outsides Face Your Partner": ("call_face", ""),
    "Siamese Boys Face Left": ("call_face", ""),
    "Sides Face (Check Diamonds)": ("call_face", ""),
    "Sides Face Your Corner": ("call_face", ""),
    # Reine Face-Befehle, bisher auf einer falschen Figur
    "Ends Face In": ("call_face", "call_centers_in"),
    "Others Face In": ("call_face", "call_centers_in"),
    "Face Out": ("call_face", "call_reach_out"),
    "Girls Face Right": ("call_face", "call_chase_right"),
    "Points Face In": ("call_face", "call_centers_in"),
    "Boys Face Right": ("call_face", "call_chase_right"),
    "Centers Face In": ("call_face", "call_centers_in"),
    "Everybody Face In": ("call_face", "call_centers_in"),
    "Girls Face Left": ("call_face", "call_circle_left"),
    "Outsides Face In": ("call_face", "call_centers_in"),
    "All Face Right": ("call_face", "call_chase_right"),
    "All Face Your Partner": ("call_face", "concept_tag_your_leader"),
    "Centers Face Out": ("call_face", "call_reach_out"),
    "Ends Face Out": ("call_face", "call_reach_out"),
    "Ends Face Right": ("call_face", "call_chase_right"),
    "Girls Face Out": ("call_face", "call_reach_out"),
    "Ladies Face Right": ("call_face", "call_chase_right"),
    "(All) Face Left": ("call_face", "call_allemande_left"),
    "*Face Your Partner": ("call_face", "concept_tag_your_leader"),
    "Centers Face The Caller": ("call_face", "call_pass_the_axle"),
    "Face In (square up)": ("call_face", "call_centers_in"),
    "Face Partner": ("call_face", "call_partner_tag"),
    "Face The Stage": ("call_face", "call_chase_the_tag"),
    "Heads Face In": ("call_face", "call_centers_in"),
    "Ladies Face In": ("call_face", "call_centers_in"),
    "Others Face Left (check L-H Diamonds)": ("call_face", "call_circle_left"),
    "Side Position Face In": ("call_face", "call_centers_in"),
    "Sides Face In": ("call_face", "call_centers_in"),
    "Sides Face In (check Lines)": ("call_face", "call_centers_in"),
    "Sides Face Out (you corner)": ("call_face", "call_reach_out"),
    "Sides Face Your Partner": ("call_face", "concept_tag_your_leader"),
    # Bewegungen ohne eigene Figur, allein oder mit einem Call
    "Backaway": ("filler_words", ""),
    "Back Out At Home": ("filler_words", ""),
    "Drop your hands": ("filler_words", ""),
    "Join Hands": ("filler_words", ""),
    "BOY go Right": ("filler_words", ""),
    "Boys go Right": ("filler_words", ""),
    "GIRL go Left": ("filler_words", ""),
    "Girls go Left": ("filler_words", ""),
    "Ladies go LEFT": ("filler_words", ""),
    "Heads Right & Left Thru & Backaway": ("call_right_and_left_thru + filler_words", ""),
    "Girls Face In & Square Thru 3": ("call_face + call_square_thru", ""),
    "Join Hands and Circle Left": ("filler_words + call_circle_left", ""),
    "boys move up & do the Right & Left Thru": ("filler_words + call_right_and_left_thru", ""),
    "boys move up - Recycle": ("filler_words + call_recycle", ""),
    "boys move up and Spin the Top once more": ("filler_words + call_spin_the_top", ""),
    # Varianten vorhandener Figuren (Explode, Roll, Spread, Remake ...)
    "Vertical 1/2 Tag": ("call_vertical_tag", ""),
    "Pull By": ("filler_words", ""),
    "Centers Pull By": ("filler_words", ""),
    "Boys go Twice": ("filler_words", ""),
    "Boys go 3 spots": ("filler_words", ""),
    "As Couples Hinge": ("call_couples_hinge", ""),
    "Explode Square The Bases": ("call_square_the_bases", ""),
    "Explode Square Thru 3": ("concept_explode_and_anything + call_square_thru", ""),
    "Explode Star Thru": ("concept_explode_and_anything + call_star_thru", ""),
    "Explode Right & Left Thru": ("concept_explode_and_anything + call_right_and_left_thru", ""),
    "Magic Circulate": ("formation_magic_column", ""),
    "Boys Roll": ("concept_anything_and_roll", ""),
    "Girls Roll": ("concept_anything_and_roll", ""),
    "Centers Roll": ("concept_anything_and_roll", ""),
    "Ends Roll": ("concept_anything_and_roll", ""),
    "Boys Roll Twice": ("concept_anything_and_roll", ""),
    "Roll to face &": ("concept_anything_and_roll", ""),
    "1/2 Spread": ("concept_anything_and_spread", ""),
    "now Spread": ("concept_anything_and_spread", ""),
    "Remake The Wave": ("call_remake", ""),
    "Girls Left Remake": ("call_remake", ""),
    "Interlocked Scoot & Ramble": ("concept_interlocked_anything + call_scoot_and_ramble", ""),
    "then Veer Left": ("call_veer_left", ""),
    "Face Left & Promenade Home": ("call_couples_promenade", ""),
    # Calls, die erst mit der Referenz v5 im Katalog stehen (C3B)
    "Lift Off": ("call_lift_off", ""),
    "Criss Cross The Deucey": ("call_criss_cross_the_deucey", ""),
    "Strut Right": ("call_strut_right_left", ""),
    "Change The Wave": ("call_change_the_wave", ""),
    "Reactivate": ("call_reactivate", ""),
    "Cross Reactivate": ("call_cross_reactivate", ""),
    "Reverse The Pass": ("call_reverse_the_pass", ""),
    "Stretch Reverse The Pass": (
        "concept_stretch + call_reverse_the_pass",
        "call_reverse_the_pass"),
    "Reverse The Top": ("call_reverse_the_top", ""),
    "Boomerang": ("call_boomerang", ""),
    "Flip Your Lid": ("call_flip_your_lid", ""),
    "Divide The Ocean Right": ("call_divide_the_ocean_sea", ""),
    "Scramble": ("call_scramble", ""),
    "Shake & Rattle": ("call_shake_and_rattle", ""),
    "Busy Cross Fire": ("concept_busy_anything + call_crossfire", ""),
    # Varianten der C3B-Calls, bisher von Hand auf eine aehnliche Figur gelegt
    "Shake And Rattle": ("call_shake_and_rattle", "call_alter_and_circulate"),
    "Single Shake And Rattle": ("call_shake_and_rattle", "call_single_shakedown"),
    "Single Strut Right": ("call_strut_right_left", "call_circle_right"),
    "Strut Right And Left": ("call_strut_right_left", "call_right_and_left_grand"),
    "Vertical Strut Right": (
        "concept_vertical_anything + call_strut_right_left",
        "call_vertical_tag"),
    "Strut Right Along": ("call_strut_right_left + call_along", "call_swing_along"),
    "Heads Change The Wave": ("call_change_the_wave", "call_trade_the_wave"),
    "Catch Change The Wave 3": (
        "concept_catch_anything + call_change_the_wave",
        "call_alter_the_wave"),
    "Reactivate To A Diamond": ("call_reactivate", "call_switch_to_a_diamond"),
    "Reactivate To A Diamond Chain Thru (or reactivate to a diamond; finish diamond chain thru)": (
        "call_reactivate + call_diamond_chain_thru",
        "call_diamond_chain_thru"),
    "Double Pass Reactivate": ("call_reactivate", "call_double_pass_thru"),
    "Lift Off But Fan Chain The Star": (
        "call_lift_off + concept_but_anything",
        "call_split_square_chain_the_top"),
    "Divide The Ocean Left": ("call_divide_the_ocean_sea", "call_pass_the_ocean"),
    "Divide The Sea In": ("call_divide_the_ocean_sea", "call_pass_the_sea"),
    "2/3 Reverse The Pass": ("call_reverse_the_pass", "call_reverse_swap_the_top"),
    "Z 2/3 Reverse The Pass": ("call_reverse_the_pass", "call_reverse_swap_the_top"),
    "Heads Reverse The Top": ("call_reverse_the_top", "call_reverse_swap_the_top"),
    "Stable Reverse The Top": (
        "concept_stable + call_reverse_the_top",
        "call_reverse_swap_the_top"),
    "Jay Reverse The Top": ("concept_jay + call_reverse_the_top", "call_reverse_swap_the_top"),
    "Mirror Reverse The Top": (
        "concept_mirror + call_reverse_the_top",
        "call_reverse_swap_the_top"),
    "Heads Finally Generous Reverse The Top": (
        "concept_finally + call_reverse_the_top",
        "call_reverse_swap_the_top"),
    "Siamese Twosome Reverse The Top": (
        "concept_siamese + concept_twosome + call_reverse_the_top",
        "call_reverse_swap_the_top"),
    "Reverse The Top Along": ("call_reverse_the_top + call_along", "call_reverse_swap_the_top"),
    "Make A Pass But Reverse The Top": (
        "concept_but_anything + call_reverse_the_top",
        "call_reverse_swap_the_top"),
    "Sandwich Sashay Thru Around Reverse The Top": (
        "call_reverse_the_top",
        "call_reverse_swap_the_top"),
    "Busy Run Wild 1/4": ("concept_busy_anything", "call_run"),
    "Busy Reflected Cross Flip To A Diamond": (
        "concept_busy_anything",
        "call_switch_to_a_diamond"),
    "Split Phantom Columns Strut Right": (
        "concept_split_phantom_columns + call_strut_right_left",
        "concept_split_phantom_columns"),
    "Cross Concentric Single Strut Right": (
        "concept_cross_concentric + call_strut_right_left",
        "concept_cross_concentric"),
    "Mirror Lift Off": ("concept_mirror + call_lift_off", "concept_mirror"),
    "Thirdly Once Removed Change The Wave": (
        "concept_once_removed + call_change_the_wave",
        "concept_once_removed"),
    "Once Removed Reverse The Pass": (
        "concept_once_removed + call_reverse_the_pass",
        "concept_once_removed"),
    "Echo Once Removed Shake And Rattle": (
        "concept_once_removed + call_shake_and_rattle",
        "concept_once_removed"),
    "Split Phantom 1/4 Tag Reactivate": (
        "concept_split_phantom_waves + call_reactivate",
        "concept_split_phantom_waves"),
    "Split Phantom 1/4 Tags Reactivate": (
        "concept_split_phantom_waves + call_reactivate",
        "concept_split_phantom_waves"),
    "Triple Play Reactivate": ("call_triple_play + call_reactivate", "call_triple_play"),
    "Loop And Tag Chain Thru And Scatter Reactivate": (
        "concept_tag_chain_thru + call_reactivate",
        "concept_tag_chain_thru"),
    "Parallelogram Transactivate": (
        "concept_parallelogram + call_reactivate",
        "concept_parallelogram"),
    "Butterfly Magic Transactivate": (
        "formation_butterfly + call_reactivate",
        "formation_butterfly"),
    "Lines Boomerang Thru": (
        "concept_lines_anything_thru + call_boomerang",
        "concept_lines_anything_thru"),
    "Split Phantom Columns Boomerang": (
        "concept_split_phantom_columns + call_boomerang",
        "concept_split_phantom_columns"),
    "Central Scramble": ("concept_central + call_scramble", "concept_central"),
    "Clover And Central Scramble": (
        "concept_central + concept_clover_and_anything + call_scramble",
        "concept_central | concept_central + concept_clover_and_anything"),
    "Interlocked Scoot And Counter": (
        "concept_interlocked_anything + call_scoot_and_counter",
        "call_scoot_and_counter"),
    "Interlocked Scoot And Rally": (
        "concept_interlocked_anything + call_scoot_and_rally",
        "call_scoot_and_rally"),
    "Interlocked Scoot And Ramble": (
        "concept_interlocked_anything + call_scoot_and_ramble",
        "call_scoot_and_ramble"),
    "Interlocked Scoot The Diamond": (
        "concept_interlocked_anything + call_scoot_the_diamond",
        "call_scoot_the_diamond"),
    "Interlocked Rally": (
        "concept_interlocked_anything + call_rally",
        "formation_interlocked_triangle"),
    "Interlocked Ramble": (
        "concept_interlocked_anything + call_ramble",
        "formation_interlocked_triangle"),
    "Central Interlocked Rally": (
        "concept_central + concept_interlocked_anything + call_rally",
        "formation_inpoint_interlocked_triangle"),
    "Central Interlocked Ramble": (
        "concept_central + concept_interlocked_anything + call_ramble",
        "formation_inpoint_interlocked_triangle"),
    "Central Interlocked Counter": (
        "concept_central + concept_interlocked_anything + call_counter",
        "call_counter"),
    # Varianten der C3B-Calls, bisher ohne Zuordnung
    "Lift Off But Presto": ("call_lift_off + concept_but_anything", ""),
    "Lift Off But Stretch Stack The Wheel": (
        "call_lift_off + concept_but_anything + concept_stretch",
        ""),
    "Lift Off But Step Lively": ("call_lift_off + concept_but_anything", ""),
    "Lift Off But Crossfire": ("call_lift_off + concept_but_anything + call_crossfire", ""),
    "Tandem 1/4 Twosome Single Strut Right": (
        "concept_tandem + concept_twosome + call_strut_right_left",
        ""),
    "Own The Near Wave Change The Centers By Change The Wave": (
        "concept_own_the_anyone + call_change_the_wave",
        ""),
    "Change The Wave, Boys Roll": ("call_change_the_wave + concept_anything_and_roll", ""),
    "Finally Magic Wave Change The Wave": ("concept_finally + call_change_the_wave", ""),
    "Oddly Once Removed Two-Faced Change The Wave": (
        "concept_once_removed + call_change_the_wave",
        ""),
    "Secondly 1/2 Crazy Change The Wave": ("concept_crazy + call_change_the_wave", ""),
    "Initially Checkerbox Stingy Change The Wave": (
        "concept_initially + concept_checker_box_anything + call_change_the_wave",
        ""),
    "Magic Transactivate": ("call_reactivate", ""),
    "Trans Reactivate": ("call_reactivate", ""),
    "Back Jay Reverse The Pass": ("concept_jay + call_reverse_the_pass", ""),
    "Offset Waves Once Removed Reverse The Pass": (
        "concept_offset + concept_once_removed + call_reverse_the_pass",
        ""),
    "Reverse Checkpoint Reverse The Top By 3/4 Run Wild": (
        "concept_checkpoint + call_reverse_the_top",
        ""),
    "Echo Couples Twosome Boomerang": ("concept_twosome + call_boomerang", ""),
    "Split Phantom 1/4 Tags Flip Your Lid": (
        "concept_split_phantom_waves + call_flip_your_lid",
        ""),
    "Couples Twosome Central Scramble": ("concept_twosome + concept_central + call_scramble", ""),
    "Quadruple Boxes Shake And Rattle": ("call_shake_and_rattle", ""),
    "Triple Boxes Shake & Rattle": ("concept_triple_box + call_shake_and_rattle", ""),
    "Triple Boxes Shake And Rattle": ("concept_triple_box + call_shake_and_rattle", ""),
    "Echo Triple Boxes Shake And Rattle": ("concept_triple_box + call_shake_and_rattle", ""),
    "3x1 Shake And Rattle": ("call_shake_and_rattle", ""),
    "3x1 Mirror Shake And Rattle": ("concept_mirror + call_shake_and_rattle", ""),
    "Parallelogram Eight By Shake And Rattle": (
        "concept_parallelogram + concept_eight_by_anything + call_shake_and_rattle",
        ""),
    "Echo Eight By Shake And Rattle": ("concept_eight_by_anything + call_shake_and_rattle", ""),
    "Skewsome Shake And Rattle": ("call_shake_and_rattle", ""),
    "12-Matrix Twice Removed Shake And Rattle": (
        "concept_once_removed + call_shake_and_rattle",
        ""),
    "Heads Work Mirror All Cross Concentric Shake & Rattle": (
        "concept_mirror + concept_cross_concentric + call_shake_and_rattle",
        ""),
    "Busy Cross Cycle": ("concept_busy_anything", ""),
    "Tandem Twosome, Central Interlocked Counter": (
        "concept_tandem + concept_twosome + concept_central + concept_interlocked_anything + call_counter",
        ""),
}


def _figure_set(text: str) -> frozenset:
    return frozenset(text.split(" + "))


# Call-Text -> Figuren-Menge
FIGURES = {text: _figure_set(new) for text, (new, _old) in _TABLE.items()}
# Call-Text -> bisherige Zuordnungen, die ersetzt werden duerfen
_REPLACEABLE = {
    text: {frozenset({FILLER})} | {_figure_set(o) for o in old.split(" | ") if o}
    for text, (_new, old) in _TABLE.items()}


def corrected_figures(call_text: str, current: frozenset):
    """Neue Figuren-Menge fuer eine vorhandene, gueltige Zuordnung, sonst None.

    Geaendert wird nur, was auf Filler Words oder genau auf der gelisteten
    falschen Figur steht. Alles andere hat der Caller selbst gewaehlt.
    """
    new = FIGURES.get(call_text)
    if new is None or current == new or current not in _REPLACEABLE[call_text]:
        return None
    return new
