# Theming: Icons & Bilder

## Grundprinzip (ab P0.106)

**Es gibt ein einziges, gemeinsames Icon-Set für alle Themes.** Alle Grafiken
liegen genau einmal zentral in `src/images/` (vorher: pro Theme dupliziert).
Geometrie und Design werden zentral gepflegt — **die Farbe kommt ausschließlich aus
den Theme-Werten** in `skins/<theme>/skin.json`.

Damit:
- keine redundanten SVG-Kopien je Theme mehr,
- ein neues/geändertes Icon-Design wirkt sofort in allen Themes,
- Anwender gestalten ein Theme rein über Farbwerte (keine Bilddateien nötig).

## Farb-Keys (skin.json)

| Key | steuert |
|---|---|
| `icon_color` | Haupt-Iconfarbe — alle Icons auf farbiger Button-Fläche (Toolbar-Icons, check, Spinbox-/Combobox-Pfeile) |
| `title_icon` | Titelleisten-Icons (close, float) — sitzen auf `title_bg` |

Zwei Keys, weil Icons auf zwei Flächen sitzen: fast alles auf `button_bg`
(→ `icon_color`), nur die Titelleisten-Icons auf `title_bg` (→ `title_icon`).
Wichtig: Auch die Spinbox-/Combobox-Pfeile sitzen auf der farbigen Button-Fläche
(`QSpinBox::up-button`/`QComboBox::drop-down` = `button_bg`), daher `icon_color` —
nicht die Eingabefeld-Farbe.

**Flache Knöpfe** (`setAutoRaise(True)`, transparenter Hintergrund) haben keine
Button-Fläche; ihr Icon sitzt auf `widget_bg`/`window_bg`. Das Cache-Icon in
`icon_color` wäre dort je nach Theme unsichtbar (Win11/Light: weiß auf hell,
Elegant: dunkel auf dunkel). Solche Icons über `ui_helpers.tinted_icon(skin_mgr,
"<name>.svg", "text")` in Textfarbe einfärben (z. B. Pfeil und Trichter der
Filterspalte, intern#312). Links auf dem Widget-Hintergrund nutzen `focus_border`;
`tests/settings/test_skin_contrast.py` prüft für `text` und `focus_border`
mindestens 4,5:1 auf `widget_bg`.

## Semantische Akzentfarben

Farben mit fester Bedeutung bleiben literal in der SVG und werden vom Theme nicht
übersteuert: Highlight-Gelb `#fde047`, Text-Color-Rot `#ef4444`.

## Mechanik

`SkinManager._build_icon_cache()` ersetzt beim Theme-Laden die Platzhalter
(`{{icon_color}}`, `{{title_icon}}`, …) durch die Werte aus
`skin.json` und schreibt die eingefärbten SVGs in einen Temp-Cache.
- QSS referenziert sie über `url({{icon_path}}/<name>.svg)`.
- Code über `QIcon(f"{skin_mgr.icon_dir}/<name>.svg")`.

Der Cache wird bei jedem Laden neu erzeugt und nicht ausgeliefert. Praktische
Pflegehinweise direkt bei den Dateien: `src/images/README.md`.

## Eigene Schriften

Ein Skin kann Schriften mitbringen: `.ttf`/`.otf` nach `skins/<theme>/fonts/` legen und
im QSS per `font-family` mit dem Familiennamen ansprechen (Beispiel: `sternenschiff`).
`ui_helpers.apply_skin_stylesheet()` meldet sie bei Qt an; Skin-Stylesheets immer
darüber setzen. Bei `QTabBar` und `QHeaderView` die Schrift am Widget selbst setzen,
nicht nur an `::tab`/`::section`: Qt misst mit der Widget-Schrift und kürzt sonst den
Text. Mitgelieferte Schriften brauchen einen Eintrag in
`installer/licenses/THIRD_PARTY.txt`.

## Eigene Dock-Titelleiste

Mit `"dock_titlebar": "elbow"` in `skin.json` bekommen alle angedockten Docks einen
Balken mit Bogen (`caddy/docks/title_bar.py`). Abgedockte Docks behalten den
Windows-Rahmen. Ohne den Schlüssel gilt Qts Leiste mit `QDockWidget::title`.

- Farbe je Dock: `<objectName>_title` (z. B. `dock_player_title`), sonst `title_bg`.
- Textfarbe: `panel_text`, sonst `title_text`. Schrift: QSS-Regel `DockTitleBar`.
- Rundung der Abschnittsknöpfe im Player: `section_radius` (z. B. `12px`).

## Build

`images/` wird wie `skins/` ausgeliefert (siehe `installer/callers_caddy.spec`
`datas` und `build.py` `move_to_root`) und landet neben der EXE.
