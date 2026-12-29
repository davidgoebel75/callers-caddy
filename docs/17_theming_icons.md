# Theming: Icons & Bilder

## Grundprinzip (ab P0.106)

**Es gibt ein einziges, gemeinsames Icon-Set für alle Themes.** Alle Grafiken
liegen genau einmal zentral in `src/images/` (vorher: pro Theme dupliziert).
Geometrie und Design werden zentral gepflegt — **die Farbe kommt ausschließlich aus
den Theme-Werten** in `skins/<theme>/skin.json`.

Damit:
- keine redundanten SVG-Kopien je Theme mehr,
- ein neues/geändertes Icon-Design wirkt sofort in allen Themes,
- Anwender gestalten ein Theme rein über Farbwerte (keine Bilddateien nötig),
  auf Wunsch mit eigener Schrift (siehe unten).

## Farb-Keys (skin.json)

| Key | steuert |
|---|---|
| `icon_color` | Haupt-Iconfarbe — alle Icons auf farbiger Button-Fläche (Toolbar-Icons, check, Spinbox-/Combobox-Pfeile) |
| `title_icon` | Titelleisten-Icons (close, float) — sitzen auf `title_bg` |

Zwei Keys, weil Icons auf zwei Flächen sitzen: fast alles auf `button_bg`
(→ `icon_color`), nur die Titelleisten-Icons auf `title_bg` (→ `title_icon`).
Wichtig: Auch die Spinbox-/Combobox-Pfeile sitzen auf der farbigen Button-Fläche
(`QSpinBox::up-button`/`QComboBox::drop-down` = `button_bg`), daher `icon_color` —
nicht die Eingabefeld-Farbe. Dasselbe gilt für die Scroll-Pfeile der Reiterleiste
(`QTabBar QToolButton`). Ein Skin, der diese Flächen anders färbt, macht die Pfeile
leicht unsichtbar (Winter-is-coming, intern#313).

**Umschalt-Knöpfe** (`mark_toggle`) liegen ausgeschaltet auf einer gedimmten Fläche
statt auf `button_bg`. Ihr Icon über `ui_helpers.toggle_icon(skin_mgr, "<name>.svg")`
setzen: eingeschaltet `icon_color`, ausgeschaltet `text`. Die Regel
`QPushButton:!checked[checkable="true"]` samt `:hover` braucht deshalb eine Fläche,
auf der `text` lesbar ist. Der Kontrast-Test verlangt 3:1 für `icon_color` auf Knöpfen
und Pfeil-Flächen und für `text` auf ausgeschalteten Umschaltern. Nicht geprüft ist der
grüne An-Zustand (`activeState`, z. B. Spiegeln): `icon_color` auf `success` liegt in
Default, Fire und Light nur bei 2,1 bis 2,3:1.

**Normale Knöpfe** bekommen ihr Icon über `ui_helpers.button_icon(skin_mgr,
"<name>.svg")`: `icon_color`, deaktiviert `muted_text` wie die Schrift daneben.

**Skin-Wechsel in der laufenden App:** Ein gesetztes `QIcon` behält seine Farbe. Fenster
mit Icon-Knöpfen setzen sie deshalb über `ui_helpers.SkinIcons` und reichen den Wechsel
in `apply_skin()` weiter, aufgerufen aus `main._apply_skin()` (Lyrics- und
Sequenzen-Fenster, intern#313).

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
- Code über `button_icon()`, `toggle_icon()` oder `tinted_icon()` (siehe oben); nur
  mehrfarbige Icons direkt über `QIcon(f"{skin_mgr.icon_dir}/<name>.svg")`.

Der Cache wird bei jedem Laden neu erzeugt und nicht ausgeliefert. Praktische
Pflegehinweise direkt bei den Dateien: `src/images/README.md`.

## Eigene Titelleiste

Mit `"dock_titlebar": "on"` unter `colors` in `skin.json` bekommen alle angedockten
Widgets eine eigene Titelleiste (`caddy/docks/title_bar.py`). Herausgezogene Widgets
behalten den Windows-Rahmen. Ohne den Schlüssel gilt Qts Leiste mit
`QDockWidget::title`; die mitgelieferten Skins setzen ihn nicht.

- **Farbe je Widget:** `<objectName>_title` (z. B. `dock_player_title`), sonst `title_bg`.
- **Textfarbe:** `dock_title_text`, sonst `title_text`. Schrift: QSS-Regel
  `DockTitleBar` (Art und Größe, immer fett).
- **Form:** Standard ist ein gerader Balken. Liegt `dock_title.svg` im Skin-Ordner, gibt
  die Datei die Form vor.

Aufbau der `dock_title.svg`:
- Die Höhe der `viewBox` ist die Höhe der Leiste in Pixeln, erlaubt sind 22 bis 60.
  Sonst zeichnet die App den geraden Balken.
- Linke und rechte Hälfte bleiben unverzerrt an den Rändern, die Mitte wird gestreckt.
  Dort muss die Form also waagerecht gleich bleiben.
- `{{title_color}}` steht für die Farbe des Widgets, dazu alle Schlüssel aus `colors`.
- Ein Rechteck mit `id="text"` und `fill="none"` markiert den Bereich für Titel und Knöpfe.
  In schmalen Widgets entfällt der Knopf zum Herauslösen, Doppelklick und Ziehen gehen weiter.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 60 26">
  <rect width="60" height="26" rx="6" fill="{{title_color}}"/>
  <rect id="text" x="10" y="0" width="44" height="26" fill="none"/>
</svg>
```

## Eigene Schriften und Rundung

Ein Skin kann Schriften mitbringen: `.ttf`/`.otf` nach `skins/<theme>/fonts/` legen und
im QSS per `font-family` mit dem Familiennamen ansprechen. Die mitgelieferten Skins
nutzen das nicht. `ui_helpers.apply_skin_stylesheet()` meldet sie bei Qt an;
Skin-Stylesheets immer darüber setzen. Bei `QTabBar` und `QHeaderView` die Schrift am
Widget selbst setzen, nicht nur an `::tab`/`::section`: Qt misst mit der Widget-Schrift
und kürzt sonst den Text. Große Schriften bremsen den ersten Skin-Wechsel (gemessen:
13 MB rund 15 bis 30 ms, übliche Größen 2 ms). Kommt eine Schrift in einen
mitgelieferten Skin, braucht sie einen Eintrag in `installer/licenses/THIRD_PARTY.txt`.

`section_radius` unter `colors` in `skin.json` (z. B. `"12px"`) rundet die
Abschnittsknöpfe im Player und im Loop Finder, ohne den Schlüssel gelten `4px`.

## Build

`images/` wird wie `skins/` ausgeliefert (siehe `installer/callers_caddy.spec`
`datas` und `build.py` `move_to_root`) und landet neben der EXE.
