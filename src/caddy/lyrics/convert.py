"""Lyrics-Fremdformate nach HTML wandeln (ohne Qt).

Genutzt vom Lyrics-Viewer (DOCX-Anzeige) und von der Migration (intern#307
L2): SqView verknuepft Lyrics auch als .mht, .docx und .pdf. Die Migration
legt davon eine HTML-Datei ab, damit der Nutzer sie anzeigen und bearbeiten
kann.

- DOCX: eigener Parser fuer word/document.xml (Fett/Kursiv/Unterstrichen,
  Groesse, Farben, Ausrichtung, Einrueckung), kein python-docx noetig.
- MHT:  Webarchiv (MIME multipart/related); der HTML-Teil wird genommen,
  eingebettete Bilder werden als data:-URI eingesetzt.
- PDF:  Textebene ueber pypdf (Lazy-Import), Formatierung geht verloren.

.doc (Word 97-2003) wird bewusst nicht gewandelt (Entscheidung David
16.12.2026): die Migration kopiert die Datei unveraendert.
"""

import base64
import email
import email.policy
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import urljoin, unquote

QT_FREE = True

# Endungen, die convert_to_html() nach HTML bringt
CONVERTIBLE_EXTS = (".docx", ".mht", ".mhtml", ".pdf")


class NoTextError(ValueError):
    """Die Datei enthaelt keinen verwertbaren Text (z. B. gescanntes PDF)."""


def _esc(s: str) -> str:
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def text_to_html(text: str) -> str:
    """Reinen Text als HTML mit erhaltenen Zeilenumbruechen."""
    return ('<html><head><style>pre { white-space: pre-wrap; '
            'font-family: inherit; margin: 0; }</style></head>'
            f'<body><pre>{_esc(text)}</pre></body></html>')


# ----------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------

def pdf_text(path: str) -> str:
    """Text aller Seiten (pypdf). ImportError, wenn pypdf fehlt."""
    from pypdf import PdfReader
    reader = PdfReader(path)
    return "\n\n".join((p.extract_text() or "") for p in reader.pages).strip()


def pdf_to_html(path: str) -> str:
    text = pdf_text(path)
    if not text:
        raise NoTextError(path)
    return text_to_html(text)


# ----------------------------------------------------------------------
# MHT (Webarchiv)
# ----------------------------------------------------------------------

_SRC_RE = re.compile(r'''(\b(?:src|href)\s*=\s*)(["'])(.*?)\2''', re.I | re.S)


def mht_to_html(path: str) -> str:
    """HTML-Teil eines Webarchivs, Bilder als data:-URI eingebettet."""
    with open(path, "rb") as fh:
        msg = email.message_from_bytes(fh.read(), policy=email.policy.default)
    html, base = None, ""
    resources = {}      # {Location (voll und Dateiname, klein): data-URI}
    for part in msg.walk():
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        loc = (part.get("Content-Location") or "").strip()
        cid = (part.get("Content-ID") or "").strip().strip("<>")
        if ctype == "text/html" and html is None:
            html = part.get_content()
            base = loc
        elif ctype.startswith("image/"):
            data = part.get_payload(decode=True) or b""
            uri = f"data:{ctype};base64,{base64.b64encode(data).decode('ascii')}"
            for key in (loc, os.path.basename(unquote(loc)),
                        f"cid:{cid}" if cid else ""):
                if key:
                    resources.setdefault(key.lower(), uri)
    if html is None:
        raise NoTextError(path)
    # Der Text ist jetzt dekodiert und wird als UTF-8 gespeichert
    html = re.sub(r'(<meta\b[^>]*?charset\s*=\s*["\']?)[\w-]+',
                  r'\1utf-8', html, flags=re.I)

    def embed(m):
        ref = m.group(3)
        if ref.lower().startswith(("data:", "http:", "https:", "mailto:", "#")):
            return m.group(0)
        full = urljoin(base, ref) if base else ref
        uri = (resources.get(full.lower()) or resources.get(ref.lower())
               or resources.get(os.path.basename(unquote(ref)).lower()))
        return f"{m.group(1)}{m.group(2)}{uri}{m.group(2)}" if uri else m.group(0)

    return _SRC_RE.sub(embed, html)


# ----------------------------------------------------------------------
# DOCX
# ----------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Word-Highlight-Namen (w:highlight) -> CSS-Farbe
DOCX_HIGHLIGHTS = {
    "yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff",
    "magenta": "#ff00ff", "blue": "#0000ff", "red": "#ff0000",
    "darkBlue": "#000080", "darkCyan": "#008080", "darkGreen": "#008000",
    "darkMagenta": "#800080", "darkRed": "#800000", "darkYellow": "#808000",
    "darkGray": "#808080", "lightGray": "#c0c0c0", "black": "#000000",
    "white": "#ffffff",
}

# w:jc-Werte -> CSS text-align
DOCX_JC = {
    "center": "center", "right": "right", "end": "right",
    "both": "justify", "distribute": "justify",
    "left": "left", "start": "left",
}


def docx_parse_rpr(rpr, W=_W) -> dict:
    """Liest Run-Eigenschaften aus einem rPr-Element.

    Schluessel (nur gesetzte): size(pt), bold/italic/underline(bool),
    color(hex), highlight(name), shd(hex). Fehlt ein Attribut, fehlt der
    Key -> wird beim Mergen vom Style/Default geerbt.
    """
    out = {}
    if rpr is None:
        return out
    b = rpr.find(f"{W}b")
    if b is not None:
        out['bold'] = b.get(f"{W}val", "true") not in ("0", "false")
    i = rpr.find(f"{W}i")
    if i is not None:
        out['italic'] = i.get(f"{W}val", "true") not in ("0", "false")
    u = rpr.find(f"{W}u")
    if u is not None:
        out['underline'] = u.get(f"{W}val", "single") != "none"
    sz = rpr.find(f"{W}sz")
    if sz is not None:
        try:
            out['size'] = float(sz.get(f"{W}val", "")) / 2.0  # Halbpunkt -> pt
        except ValueError:
            pass
    color = rpr.find(f"{W}color")
    if color is not None:
        v = color.get(f"{W}val", "")
        if v and v.lower() != "auto":
            out['color'] = v
    hl = rpr.find(f"{W}highlight")
    if hl is not None:
        out['highlight'] = hl.get(f"{W}val", "")
    shd = rpr.find(f"{W}shd")
    if shd is not None:
        fill = shd.get(f"{W}fill", "")
        if fill and fill.lower() not in ("auto", "ffffff"):
            out['shd'] = fill
    return out


def docx_parse_ppr(ppr, W=_W) -> dict:
    """Liest Absatz-Eigenschaften: jc (Ausrichtung), indent_px (Einrueckung)."""
    out = {}
    if ppr is None:
        return out
    jc = ppr.find(f"{W}jc")
    if jc is not None:
        v = DOCX_JC.get(jc.get(f"{W}val", ""))
        if v:
            out['jc'] = v
    ind = ppr.find(f"{W}ind")
    if ind is not None:
        left = ind.get(f"{W}left") or ind.get(f"{W}start")
        if left:
            try:
                out['indent_px'] = max(0, round(int(left) / 15))  # Twips -> px
            except ValueError:
                pass
    return out


def docx_build_styles(styles_root, W=_W):
    """Loest styles.xml zu (default_rpr, default_ppr, style_map) auf.

    style_map[styleId] enthaelt die voll aufgeloesten rpr/ppr-Dicts
    (inkl. basedOn-Vererbung). docDefaults bilden die Basis.
    """
    default_rpr, default_ppr = {}, {}
    raw = {}
    if styles_root is not None:
        dd = styles_root.find(f"{W}docDefaults")
        if dd is not None:
            rprd = dd.find(f"{W}rPrDefault")
            if rprd is not None:
                default_rpr = docx_parse_rpr(rprd.find(f"{W}rPr"), W)
            pprd = dd.find(f"{W}pPrDefault")
            if pprd is not None:
                default_ppr = docx_parse_ppr(pprd.find(f"{W}pPr"), W)
        for st in styles_root.findall(f"{W}style"):
            sid = st.get(f"{W}styleId")
            if not sid:
                continue
            based = st.find(f"{W}basedOn")
            raw[sid] = {
                'basedOn': based.get(f"{W}val") if based is not None else None,
                'rpr': docx_parse_rpr(st.find(f"{W}rPr"), W),
                'ppr': docx_parse_ppr(st.find(f"{W}pPr"), W),
            }
    resolved = {}

    def resolve(sid, seen):
        if sid in resolved:
            return resolved[sid]
        if sid not in raw or sid in seen:
            return {'rpr': {}, 'ppr': {}}
        seen.add(sid)
        node = raw[sid]
        if node['basedOn']:
            base = resolve(node['basedOn'], seen)
            merged = {'rpr': {**base['rpr'], **node['rpr']},
                      'ppr': {**base['ppr'], **node['ppr']}}
        else:
            merged = {'rpr': dict(node['rpr']), 'ppr': dict(node['ppr'])}
        resolved[sid] = merged
        return merged

    for sid in raw:
        resolve(sid, set())
    return default_rpr, default_ppr, resolved


def docx_to_html(path: str) -> str:
    """Konvertiert eine DOCX-Datei zu HTML.

    Beruecksichtigt Run-Format (Fett/Kursiv/Unterstrichen, Schriftgroesse,
    Schrift-/Hintergrundfarben) sowie Absatz-Format (Ausrichtung,
    Einrueckung). Absatz-Styles aus styles.xml werden inkl. basedOn-
    Vererbung aufgeloest (z.B. der grosse zentrierte Titel-Style).
    Word-Tabstopp-Spalten werden NICHT nachgebildet (BL-146).
    """
    W = _W
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")
        try:
            styles_root = ET.fromstring(zf.read("word/styles.xml"))
        except (KeyError, ET.ParseError):
            styles_root = None
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{W}body")
    if body is None:
        return "<html><body></body></html>"

    default_rpr, default_ppr, style_map = docx_build_styles(styles_root, W)

    def fmt_size(pt: float) -> str:
        return f"{int(pt)}" if pt == int(pt) else f"{pt:g}"

    parts = ['<html><head><style>p { margin: 2px 0; }</style></head><body>']
    for para in body.iter(f"{W}p"):
        ppr_el = para.find(f"{W}pPr")
        style_id = None
        if ppr_el is not None:
            ps = ppr_el.find(f"{W}pStyle")
            if ps is not None:
                style_id = ps.get(f"{W}val")
        style = style_map.get(style_id, {'rpr': {}, 'ppr': {}})
        # Effektives Absatz-Format: docDefault <- Style <- direkter pPr
        eff_ppr = {**default_ppr, **style['ppr'], **docx_parse_ppr(ppr_el, W)}
        # Basis-Run-Format des Absatzes: docDefault <- Style-rPr
        base_rpr = {**default_rpr, **style['rpr']}

        run_html = []
        for run in para.findall(f"{W}r"):
            eff = {**base_rpr, **docx_parse_rpr(run.find(f"{W}rPr"), W)}
            styles = []
            if eff.get('size'):
                styles.append(f"font-size:{fmt_size(eff['size'])}pt")
            if eff.get('color'):
                styles.append(f"color:#{eff['color']}")
            if eff.get('highlight'):
                css = DOCX_HIGHLIGHTS.get(eff['highlight'])
                if css:
                    styles.append(f"background-color:{css}")
            if eff.get('shd'):
                styles.append(f"background-color:#{eff['shd']}")
            # Text + Umbrueche/Tabs des Runs einsammeln
            seg = []
            for node in run:
                tag = node.tag
                if tag == f"{W}t":
                    seg.append(_esc(node.text or ""))
                elif tag == f"{W}br":
                    seg.append("<br>")
                elif tag == f"{W}tab":
                    seg.append("&nbsp;&nbsp;&nbsp;&nbsp;")
            text = "".join(seg)
            if not text:
                continue
            if eff.get('bold') is True:
                text = f"<b>{text}</b>"
            if eff.get('italic') is True:
                text = f"<i>{text}</i>"
            if eff.get('underline') is True:
                text = f"<u>{text}</u>"
            if styles:
                text = f'<span style="{";".join(styles)}">{text}</span>'
            run_html.append(text)

        pstyle = []
        if eff_ppr.get('jc'):
            pstyle.append(f"text-align:{eff_ppr['jc']}")
        if eff_ppr.get('indent_px'):
            pstyle.append(f"margin-left:{eff_ppr['indent_px']}px")
        attr = f' style="{";".join(pstyle)}"' if pstyle else ''
        parts.append(f"<p{attr}>{''.join(run_html) if run_html else '&nbsp;'}</p>")
    parts.append("</body></html>")
    return "".join(parts)


# ----------------------------------------------------------------------
# Verteiler
# ----------------------------------------------------------------------

def convert_to_html(path: str) -> str:
    """Wandelt eine Datei mit Endung aus CONVERTIBLE_EXTS nach HTML.

    Raises ValueError bei nicht unterstuetzter Endung, NoTextError ohne
    verwertbaren Inhalt, sonst die Fehler des jeweiligen Parsers.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return docx_to_html(path)
    if ext in (".mht", ".mhtml"):
        return mht_to_html(path)
    if ext == ".pdf":
        return pdf_to_html(path)
    raise ValueError(f"nicht wandelbar: {ext}")
