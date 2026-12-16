"""Lyrics-Fremdformate nach HTML (caddy.lyrics.convert, intern#307 L2)."""
import base64
import zipfile

import pytest

from caddy.lyrics.convert import (NoTextError, convert_to_html, docx_to_html,
                                  mht_to_html)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg==")


def _mht(tmp_path, html_qp: str, name="Song.mht"):
    """Webarchiv wie Word es schreibt: HTML quoted-printable + ein Bild."""
    img = base64.encodebytes(PNG).decode("ascii")
    text = (
        'MIME-Version: 1.0\r\n'
        'Content-Type: multipart/related; boundary="----=_NextPart_X"\r\n\r\n'
        'Webarchiv-Hinweis.\r\n\r\n'
        '------=_NextPart_X\r\n'
        'Content-Location: file:///C:/ABC/Song.htm\r\n'
        'Content-Transfer-Encoding: quoted-printable\r\n'
        'Content-Type: text/html; charset="windows-1252"\r\n\r\n'
        f'{html_qp}\r\n\r\n'
        '------=_NextPart_X\r\n'
        'Content-Location: file:///C:/ABC/Song-Dateien/image001.png\r\n'
        'Content-Transfer-Encoding: base64\r\n'
        'Content-Type: image/png\r\n\r\n'
        f'{img}\r\n'
        '------=_NextPart_X--\r\n')
    p = tmp_path / name
    p.write_bytes(text.encode("ascii"))
    return p


def test_mht_decodes_text_and_embeds_images(tmp_path):
    html_qp = ('<html><head><meta http-equiv=3DContent-Type content=3D"text/html;'
               ' charset=3Dwindows-1252"></head><body><p>Heads square thru, s=\r\n'
               'ing Caf=E9</p><img src=3D"Song-Dateien/image001.png"></body></html>')
    out = mht_to_html(str(_mht(tmp_path, html_qp)))
    assert "sing Café" in out
    assert 'src="data:image/png;base64,' in out
    assert "image001.png" not in out
    assert "charset=utf-8" in out and "windows-1252" not in out


def test_mht_without_html_part_raises(tmp_path):
    p = tmp_path / "leer.mht"
    p.write_bytes(b"MIME-Version: 1.0\r\nContent-Type: text/plain\r\n\r\nnur Text\r\n")
    with pytest.raises(NoTextError):
        mht_to_html(str(p))


def _docx(tmp_path):
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    doc = (f'<w:document xmlns:w="{W}"><w:body>'
           '<w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
           '<w:r><w:rPr><w:b/></w:rPr><w:t>OPENER</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Circle left &amp; </w:t></w:r>'
           '<w:r><w:rPr><w:color w:val="FF0000"/></w:rPr><w:t>sing</w:t></w:r></w:p>'
           '</w:body></w:document>')
    p = tmp_path / "Song.docx"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("word/document.xml", doc)
    return p


def test_docx_keeps_bold_color_alignment(tmp_path):
    out = docx_to_html(str(_docx(tmp_path)))
    assert '<p style="text-align:center"><b>OPENER</b></p>' in out
    assert "Circle left &amp; " in out
    assert '<span style="color:#FF0000">sing</span>' in out


def _pdf(tmp_path, text: str):
    """Kleinstes PDF mit einer Textzeile (Helvetica)."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, xref))
    p = tmp_path / "Song.pdf"
    p.write_bytes(bytes(out))
    return p


def test_pdf_text_as_html(tmp_path):
    pytest.importorskip("pypdf")
    out = convert_to_html(str(_pdf(tmp_path, "Allemande left <x>")))
    assert "<pre>Allemande left &lt;x&gt;</pre>" in out


def test_convert_rejects_doc(tmp_path):
    p = tmp_path / "Song.doc"
    p.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ValueError):
        convert_to_html(str(p))
