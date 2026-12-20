#!/usr/bin/env python3
"""RAPOR.md -> DOCX (ve isteğe bağlı PDF) rapor üreticisi.

Özellikler:
  - Kapak sayfası, içindekiler (sayfa numaralı), üstbilgi/altbilgi, sayfa numaraları
  - Başlık stilleri (Word gezinme bölmesiyle uyumlu), tablolar, formül kutuları,
    vurgu (callout) kutuları, şekiller ve altyazılar
  - RAPOR.md'deki özel işaretler:
      $$formül$$                     -> ortalanmış formül kutusu (basit LaTeX -> Unicode)
      ![Şekil N — altyazı](yol.png)  -> ortalanmış görsel + altyazı
      **Tablo N — başlık**           -> tablo altyazısı (tablodan hemen önce)
      > metin                        -> vurgu kutusu
      <!-- pagebreak -->             -> sayfa sonu
  - PDF dönüşümü LibreOffice (soffice) ile yapılır; içindekiler sayfa numaraları
    PyMuPDF ile PDF'ten okunur ve 2 geçişte sabitlenir.

Kullanım:
    python3 tools/build_report_docx.py            # DOCX + PDF
    python3 tools/build_report_docx.py --no-pdf   # yalnızca DOCX
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MD_PATH = os.path.join(BASE, "RAPOR.md")
OUT_DOCX = os.path.join(BASE, "docs", "BMT317_Proje_Raporu.docx")
OUT_PDF = os.path.join(BASE, "docs", "BMT317_Proje_Raporu.pdf")

# Renk paleti
NAVY = RGBColor(0x0B, 0x25, 0x45)
BLUE = RGBColor(0x12, 0x35, 0x5B)
MID_BLUE = RGBColor(0x1F, 0x4E, 0x79)
ACCENT = RGBColor(0x0E, 0x74, 0x90)
TEXT = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x5B, 0x6B, 0x82)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CODE_COLOR = RGBColor(0x1E, 0x3A, 0x5F)
HEX_HEADER = "12355B"
HEX_ALT = "F3F6FB"
HEX_BORDER = "C9D3E0"
HEX_CODE = "EEF2F7"
HEX_CALLOUT = "EAF4FB"
HEX_FORMULA = "F1F5FB"

BODY_FONT = "Calibri"
CODE_FONT = "Consolas"
MATH_FONT = "Cambria Math"
CONTENT_W = 16.6  # cm


# --------------------------------------------------------------------------
# Düşük seviye OOXML yardımcıları
# --------------------------------------------------------------------------
def _shd(fill):
    el = OxmlElement("w:shd")
    el.set(qn("w:val"), "clear")
    el.set(qn("w:color"), "auto")
    el.set(qn("w:fill"), fill)
    return el


def shade_cell(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    tcPr.append(_shd(fill))


def shade_paragraph(p, fill):
    pPr = p._p.get_or_add_pPr()
    for old in pPr.findall(qn("w:shd")):
        pPr.remove(old)
    pPr.append(_shd(fill))


def shade_run(run, fill):
    rPr = run._element.get_or_add_rPr()
    rPr.append(_shd(fill))


def para_border(p, edge="bottom", color="0EA5E9", sz=12, space=6):
    pPr = p._p.get_or_add_pPr()
    pBdr = pPr.find(qn("w:pBdr"))
    if pBdr is None:
        pBdr = OxmlElement("w:pBdr")
        pPr.append(pBdr)
    el = OxmlElement("w:" + edge)
    el.set(qn("w:val"), "single")
    el.set(qn("w:sz"), str(sz))
    el.set(qn("w:space"), str(space))
    el.set(qn("w:color"), color)
    pBdr.append(el)


def set_cell_margins(cell, top=50, bottom=50, left=85, right=85):
    tcPr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement("w:" + side)
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tcPr.append(mar)


def set_table_borders(table, color=HEX_BORDER, sz=4):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:" + edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tblPr.append(borders)


def no_table_borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:" + edge)
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)


def set_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def set_row_cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def add_field(paragraph, instr, size=8.5, color=MUTED):
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = " %s " % instr
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    t = OxmlElement("w:t")
    t.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(it)
    run._r.append(fld_sep)
    run._r.append(t)
    run._r.append(fld_end)
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.name = BODY_FONT
    return run


def set_run_font(run, name):
    run.font.name = name
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(attr), name)


# --------------------------------------------------------------------------
# Satır içi (inline) markdown -> run'lar
# --------------------------------------------------------------------------
TOKEN_RE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*)")


def add_inline(paragraph, text, size=10.5, color=TEXT, bold=False, italic=False):
    pos = 0
    for m in TOKEN_RE.finditer(text):
        if m.start() > pos:
            r = paragraph.add_run(text[pos:m.start()])
            r.font.size = Pt(size)
            r.font.color.rgb = color
            r.bold = bold or None
            r.italic = italic or None
            r.font.name = BODY_FONT
        tok = m.group(0)
        if tok.startswith("`") and tok.endswith("`") and len(tok) >= 2:
            inner = tok[1:-1]
            r = paragraph.add_run(inner)
            r.font.size = Pt(max(7.0, size - 1.0))
            r.font.color.rgb = CODE_COLOR
            r.bold = bold or None
            r.italic = italic or None
            set_run_font(r, CODE_FONT)
            shade_run(r, HEX_CODE)
        elif tok.startswith("**") and tok.endswith("**"):
            add_inline(paragraph, tok[2:-2], size=size, color=color, bold=True, italic=italic)
        elif tok.startswith("*") and tok.endswith("*"):
            add_inline(paragraph, tok[1:-1], size=size, color=color, bold=bold, italic=True)
        else:
            r = paragraph.add_run(tok)
            r.font.size = Pt(size)
            r.font.color.rgb = color
            r.font.name = BODY_FONT
        pos = m.end()
    if pos < len(text):
        r = paragraph.add_run(text[pos:])
        r.font.size = Pt(size)
        r.font.color.rgb = color
        r.bold = bold or None
        r.italic = italic or None
        r.font.name = BODY_FONT


# --------------------------------------------------------------------------
# LaTeX-benzeri formül -> okunabilir Unicode metin
# --------------------------------------------------------------------------
def _read_group(s, i):
    # s[i] == '{'
    depth = 0
    j = i
    while j < len(s):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def _replace_frac(s):
    while "\\frac" in s:
        idx = s.find("\\frac")
        j = idx + len("\\frac")
        while j < len(s) and s[j].isspace():
            j += 1
        if j >= len(s) or s[j] != "{":
            break
        num, j = _read_group(s, j)
        while j < len(s) and s[j].isspace():
            j += 1
        if j >= len(s) or s[j] != "{":
            break
        den, j = _read_group(s, j)
        s = s[:idx] + "(" + _replace_frac(num) + ") / (" + _replace_frac(den) + ")" + s[j:]
    return s


def _replace_text_cmd(s):
    while "\\text{" in s:
        idx = s.find("\\text{")
        j = idx + len("\\text")
        content, end = _read_group(s, j)
        s = s[:idx] + content + s[end:]
    return s


def latex_to_text(s):
    s = _replace_frac(s)
    s = _replace_text_cmd(s)
    repl = {
        "\\left": "", "\\right": "", "\\cdot": "·", "\\times": "×",
        "\\leq": "≤", "\\le": "≤", "\\geq": "≥", "\\ge": "≥",
        "\\approx": "≈", "\\sum": "Σ", "\\lambda": "λ", "\\sigma": "σ",
        "\\qquad": "     ", "\\quad": "   ", "\\;": " ", "\\,": " ",
        "\\!": "", "\\%": "%", "\\_": "_",
    }
    for k, v in repl.items():
        s = s.replace(k, v)
    # subscript süslü parantezleri: B_{pay} -> B_pay
    s = re.sub(r"_\{([^{}]+)\}", lambda m: "_" + m.group(1), s)
    s = s.replace("~", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


# --------------------------------------------------------------------------
# Markdown ayrıştırma
# --------------------------------------------------------------------------
def _is_block_start(stripped):
    if not stripped:
        return True
    if stripped == "---":
        return True
    if stripped.startswith(("<!--", "$$", "![", "> ", "|", "#")):
        return True
    if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+\.\s+", stripped):
        return True
    if re.match(r"^\*\*Tablo \d+", stripped):
        return True
    return False


def parse_table(raw_lines):
    rows = []
    for raw in raw_lines:
        cells = [c.strip() for c in raw.strip().strip("|").split("|")]
        if all(re.match(r"^:?-{2,}:?$", c) for c in cells):
            continue
        rows.append(cells)
    if not rows:
        return [], []
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    return rows[0], rows[1:]


def parse_markdown(text):
    lines = text.splitlines()
    # Kapak/başlık kısmını atla: '## Özet' ile başla
    start = 0
    for i, ln in enumerate(lines):
        if ln.strip() == "## Özet":
            start = i
            break
    blocks = []
    headings = []
    i = start
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        if s == "---":
            i += 1
            continue
        if s.startswith("<!--"):
            if "pagebreak" in s:
                blocks.append(("pagebreak", None))
            i += 1
            continue
        if s.startswith("$$") and s.endswith("$$") and len(s) > 4:
            blocks.append(("formula", s[2:-2].strip()))
            i += 1
            continue
        if s.startswith("#"):
            m = re.match(r"^(#{2,4})\s+(.*)$", s)
            if m:
                level = len(m.group(1)) - 1  # ## -> 1, ### -> 2, #### -> 3
                title = m.group(2).strip().replace("`", "").replace("**", "")
                blocks.append(("heading", (level, title)))
                headings.append((level, title))
                i += 1
                continue
        if s.startswith("!["):
            m = re.match(r"^!\[(.*?)\]\((.*?)\)\s*$", s)
            if m:
                blocks.append(("image", (m.group(1), m.group(2))))
                i += 1
                continue
        if s.startswith("> "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("> "):
                items.append(lines[i].strip()[2:].strip())
                i += 1
            blocks.append(("callout", " ".join(items)))
            continue
        if s.startswith("|"):
            raw = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                raw.append(lines[i].strip())
                i += 1
            blocks.append(("table", parse_table(raw)))
            continue
        if re.match(r"^\*\*Tablo \d+", s):
            blocks.append(("table_caption", s.replace("**", "").strip()))
            i += 1
            continue
        if re.match(r"^[-*]\s+", s):
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            blocks.append(("ul", items))
            continue
        if re.match(r"^\d+\.\s+", s):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            blocks.append(("ol", items))
            continue
        buf = [s]
        i += 1
        while i < len(lines) and lines[i].strip() and not _is_block_start(lines[i].strip()):
            buf.append(lines[i].strip())
            i += 1
        blocks.append(("para", " ".join(buf)))
    return blocks, headings


# --------------------------------------------------------------------------
# Doküman iskeleti
# --------------------------------------------------------------------------
def setup_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.2)
    sec.right_margin = Cm(2.2)
    sec.header_distance = Cm(1.0)
    sec.footer_distance = Cm(1.0)
    sec.different_first_page_header_footer = True

    st = doc.styles["Normal"]
    st.font.name = BODY_FONT
    st.font.size = Pt(10.5)
    st.font.color.rgb = TEXT
    rpr = st.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(attr), BODY_FONT)
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), "tr-TR")
    pf = st.paragraph_format
    pf.space_after = Pt(4)
    pf.line_spacing = 1.13

    specs = {
        "Heading 1": (15.5, True, BLUE, 16, 6),
        "Heading 2": (12.5, True, MID_BLUE, 10, 4),
        "Heading 3": (11.0, True, RGBColor(0x2E, 0x75, 0xB6), 8, 3),
    }
    for name, (size, bold, color, before, after) in specs.items():
        h = doc.styles[name]
        h.font.name = BODY_FONT
        h.font.size = Pt(size)
        h.font.bold = bold
        h.font.italic = False
        h.font.color.rgb = color
        hr = h.element.get_or_add_rPr()
        hrf = hr.find(qn("w:rFonts"))
        if hrf is None:
            hrf = OxmlElement("w:rFonts")
            hr.append(hrf)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            hrf.set(qn(attr), BODY_FONT)
        h.paragraph_format.space_before = Pt(before)
        h.paragraph_format.space_after = Pt(after)
        h.paragraph_format.keep_with_next = True
        h.paragraph_format.line_spacing = 1.05

    # Üstbilgi / altbilgi (kapak hariç)
    hdr = sec.header.paragraphs[0]
    hdr.text = ""
    hdr.paragraph_format.tab_stops.add_tab_stop(Cm(CONTENT_W), WD_TAB_ALIGNMENT.RIGHT)
    r = hdr.add_run("BMT317 — Algoritmalar Dönem Projesi")
    r.font.size = Pt(8)
    r.font.color.rgb = MUTED
    r.font.name = BODY_FONT
    r2 = hdr.add_run("\tİçerik Duyarlı Adaptif Sıkıştırma Motoru")
    r2.font.size = Pt(8)
    r2.font.color.rgb = MUTED
    r2.font.name = BODY_FONT
    para_border(hdr, "bottom", "D6E2F0", sz=6, space=4)

    ftr = sec.footer.paragraphs[0]
    ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ftr.text = ""
    rr = ftr.add_run("Sayfa ")
    rr.font.size = Pt(8.5)
    rr.font.color.rgb = MUTED
    rr.font.name = BODY_FONT
    add_field(ftr, "PAGE")
    rr2 = ftr.add_run(" / ")
    rr2.font.size = Pt(8.5)
    rr2.font.color.rgb = MUTED
    rr2.font.name = BODY_FONT
    add_field(ftr, "NUMPAGES")

    # İlk sayfa üstbilgi/altbilgi boş kalsın
    sec.first_page_header.paragraphs[0].text = ""
    sec.first_page_footer.paragraphs[0].text = ""
    return doc


def add_spacer(doc, pts=12):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    r = p.add_run("")
    r.font.size = Pt(pts)
    return p


def add_cover(doc, team_lines=None):
    add_spacer(doc, 26)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run("GAZİ ÜNİVERSİTESİ")
    r.bold = True
    r.font.size = Pt(17)
    r.font.color.rgb = NAVY
    r.font.name = BODY_FONT
    for txt, size, bold in (
        ("Teknoloji Fakültesi", 12.5, False),
        ("Bilgisayar Mühendisliği Bölümü", 12.5, False),
    ):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(txt)
        r.font.size = Pt(size)
        r.bold = bold
        r.font.color.rgb = MUTED
        r.font.name = BODY_FONT

    add_spacer(doc, 28)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(10)
    r = p.add_run("BMT317 · ALGORİTMALAR DÖNEM PROJESİ · 2026–2027")
    r.bold = True
    r.font.size = Pt(10.5)
    r.font.color.rgb = ACCENT
    r.font.name = BODY_FONT

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing = 1.05
    p.paragraph_format.space_after = Pt(12)
    r = p.add_run("Kısıtlı Bant Genişliği İçin İçerik Duyarlı\nAdaptif Görüntü Sıkıştırma ve\nBit Bütçesi Optimizasyon Motoru")
    r.bold = True
    r.font.size = Pt(25)
    r.font.color.rgb = NAVY
    r.font.name = BODY_FONT

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run("Mini-JPEG Codec  ·  Dört Tahsis Algoritması  ·  Gerçek Bit Akışı  ·  Çevrimdışı Dashboard")
    r.font.size = Pt(11)
    r.font.color.rgb = MUTED
    r.font.name = BODY_FONT

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(16)
    para_border(p, "bottom", "0EA5E9", sz=18, space=2)

    # Bilgi tablosu
    if not team_lines:
        team_lines = ["[Öğrenci 1 – Ad Soyad / Öğrenci No]", "[Öğrenci 2 – Ad Soyad / Öğrenci No]"]
    info = [
        ("Hazırlayanlar", "\n".join(team_lines)),
        ("Ders Sorumlusu", "Doç. Dr. Adem Tekerek"),
        ("Ders", "BMT317 – Algoritmalar  (2026–2027 Güz)"),
        ("Teslim", "Proje Raporu  ·  Aralık 2026"),
    ]
    tbl = doc.add_table(rows=len(info), cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    no_table_borders(tbl)
    for i, (k, v) in enumerate(info):
        row = tbl.rows[i]
        c0, c1 = row.cells
        c0.width = Cm(4.3)
        c1.width = Cm(9.0)
        for c in (c0, c1):
            set_cell_margins(c, 85, 85, 130, 130)
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        shade_cell(c0, "EEF4FA")
        c0.paragraphs[0].text = ""
        rk = c0.paragraphs[0].add_run(k)
        rk.bold = True
        rk.font.size = Pt(10.5)
        rk.font.color.rgb = BLUE
        rk.font.name = BODY_FONT
        c1.paragraphs[0].text = ""
        lines = v.split("\n")
        for j, ln in enumerate(lines):
            if j > 0:
                c1.add_paragraph()
            rv = c1.paragraphs[-1].add_run(ln)
            rv.font.size = Pt(10.5)
            rv.font.color.rgb = TEXT
            rv.font.name = BODY_FONT
        # alt ince çizgi
        tcPr = row.cells[0]._tc.get_or_add_tcPr()
        tcPr2 = row.cells[1]._tc.get_or_add_tcPr()
        for tc in (tcPr, tcPr2):
            borders = OxmlElement("w:tcBorders")
            b = OxmlElement("w:bottom")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "4")
            b.set(qn("w:color"), HEX_BORDER)
            borders.append(b)
            tc.append(borders)

    add_spacer(doc, 40)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(20)
    r = p.add_run("Gazi Üniversitesi  ·  Teknoloji Fakültesi  ·  Bilgisayar Mühendisliği Bölümü  ·  Aralık 2026")
    r.font.size = Pt(9)
    r.font.color.rgb = MUTED
    r.font.name = BODY_FONT
    doc.add_page_break()


def add_toc(doc, headings, toc_pages=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(10)
    r = p.add_run("İçindekiler")
    r.bold = True
    r.font.size = Pt(19)
    r.font.color.rgb = BLUE
    r.font.name = BODY_FONT
    para_border(p, "bottom", "0EA5E9", sz=12, space=6)

    for level, title in headings:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.tab_stops.add_tab_stop(Cm(CONTENT_W), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        pf.space_before = Pt(6 if level == 1 else 1)
        pf.space_after = Pt(1)
        pf.left_indent = Cm(0 if level == 1 else 0.7)
        pf.line_spacing = 1.05
        page = ""
        if toc_pages:
            page = str(toc_pages.get(title, ""))
        if level == 1:
            r = p.add_run(title)
            r.bold = True
            r.font.size = Pt(10.8)
            r.font.color.rgb = BLUE
        else:
            r = p.add_run(title)
            r.font.size = Pt(9.8)
            r.font.color.rgb = RGBColor(0x37, 0x41, 0x51)
        r.font.name = BODY_FONT
        rt = p.add_run("\t" + page)
        rt.bold = (level == 1)
        rt.font.size = Pt(10.0 if level == 1 else 9.4)
        rt.font.color.rgb = MUTED if level != 1 else BLUE
        rt.font.name = BODY_FONT
    doc.add_page_break()


# --------------------------------------------------------------------------
# Blok çizimleri
# --------------------------------------------------------------------------
def add_heading(doc, level, title):
    p = doc.add_paragraph(style="Heading %d" % min(level, 3))
    add_inline_to_heading(p, title, level)
    if level == 1:
        para_border(p, "bottom", "D6E2F0", sz=6, space=3)
    return p


def add_inline_to_heading(p, text, level):
    # Başlıklarda kod/backtick varsa düz metne çevir, stili koru
    clean = text.replace("`", "").replace("**", "")
    r = p.add_run(clean)
    sizes = {1: 15.5, 2: 12.5, 3: 11.0}
    cols = {1: BLUE, 2: MID_BLUE, 3: RGBColor(0x2E, 0x75, 0xB6)}
    r.font.size = Pt(sizes.get(level, 11))
    r.bold = True
    r.font.color.rgb = cols.get(level, BLUE)
    r.font.name = BODY_FONT


def add_para(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.13
    add_inline(p, text)
    return p


def add_list(doc, items, ordered=False):
    for idx, item in enumerate(items, 1):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf = p.paragraph_format
        pf.left_indent = Cm(0.75)
        pf.first_line_indent = Cm(-0.45)
        pf.space_after = Pt(2.5)
        pf.line_spacing = 1.1
        r = p.add_run(("%d. " % idx) if ordered else "•  ")
        r.font.size = Pt(10.5)
        r.bold = ordered
        r.font.color.rgb = ACCENT
        r.font.name = BODY_FONT
        add_inline(p, item)


def add_formula(doc, raw):
    text = latex_to_text(raw)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.left_indent = Cm(0.6)
    p.paragraph_format.right_indent = Cm(0.6)
    p.paragraph_format.line_spacing = 1.1
    shade_paragraph(p, HEX_FORMULA)
    para_border(p, "left", "0EA5E9", sz=16, space=6)
    r = p.add_run(text)
    r.font.size = Pt(11.5)
    r.font.color.rgb = BLUE
    r.italic = False
    set_run_font(r, MATH_FONT)


def add_callout(doc, text):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    cell = tbl.rows[0].cells[0]
    cell.width = Cm(CONTENT_W)
    shade_cell(cell, HEX_CALLOUT)
    set_cell_margins(cell, top=95, bottom=95, left=150, right=150)
    no_table_borders(tbl)
    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "24")
    left.set(qn("w:color"), "0EA5E9")
    borders.append(left)
    tcPr.append(borders)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.1
    add_inline(p, text, size=9.8, color=BLUE)
    add_spacer(doc, 4)


def add_image(doc, caption, rel_path):
    path = rel_path if os.path.isabs(rel_path) else os.path.join(BASE, rel_path)
    if not os.path.exists(path):
        print("UYARI: görsel bulunamadı:", path)
        return
    im = Image.open(path)
    w, h = im.size
    aspect = h / float(w) if w else 0.5
    if aspect > 0.95:
        width_cm = 11.8
    elif aspect > 0.8:
        width_cm = 13.0
    elif aspect > 0.6:
        width_cm = 15.0
    else:
        width_cm = 16.4
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    run = p.add_run()
    run.add_picture(path, width=Cm(width_cm))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(10)
    cap.paragraph_format.space_before = Pt(0)
    cap.paragraph_format.line_spacing = 1.05
    r = cap.add_run(caption)
    r.italic = True
    r.font.size = Pt(8.6)
    r.font.color.rgb = MUTED
    r.font.name = BODY_FONT


def add_table_caption(doc, caption):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.line_spacing = 1.05
    r = p.add_run(caption)
    r.bold = True
    r.font.size = Pt(9.2)
    r.font.color.rgb = BLUE
    r.font.name = BODY_FONT


def _strip_md(s):
    return s.replace("**", "").replace("`", "").replace("*", "")


def _cell_is_numeric(text):
    t = _strip_md(text).strip()
    if not t or t in ("—", "-", "–"):
        return False
    return bool(re.match(r"^[%+\-]?[\d.,]+(%|\s*(dB|MB|KB|B|ms|sn|s))?$", t))


def add_table(doc, headers, rows):
    ncol = len(headers)
    if ncol == 0:
        return
    size = 8.7
    if ncol >= 9:
        size = 7.4
    elif ncol >= 7:
        size = 7.9
    elif ncol >= 5:
        size = 8.3
    font_size = size

    tbl = doc.add_table(rows=1 + len(rows), cols=ncol)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    set_table_borders(tbl)
    set_repeat_header(tbl.rows[0])

    # Sütun genişlikleri: içerik uzunluğuna göre oransal
    maxlen = []
    for c in range(ncol):
        vals = [_strip_md(headers[c])] + [_strip_md(r[c]) for r in rows]
        ml = max(len(v) for v in vals) if vals else 4
        # çok uzun metinlerde sınırsız büyümeyi engelle
        maxlen.append(max(4.0, min(42.0, ml)))
    weights = [m ** 0.72 for m in maxlen]
    total_w = CONTENT_W
    min_cm = 1.15
    widths = [total_w * w / sum(weights) for w in weights]
    # min sınırını uygula, kalanı oransal dağıt
    for _ in range(3):
        deficit = sum(max(0.0, min_cm - x) for x in widths)
        if deficit <= 1e-6:
            break
        widths = [max(min_cm, x) for x in widths]
        free = [i for i, x in enumerate(widths) if x > min_cm + 1e-6]
        excess = sum(widths) - total_w
        if excess > 0 and free:
            base = sum(widths[i] for i in free)
            for i in free:
                widths[i] -= excess * widths[i] / base
    widths = [max(min_cm, w) for w in widths]
    scale = total_w / sum(widths)
    widths = [w * scale for w in widths]

    numeric_cols = []
    for c in range(ncol):
        vals = [r[c] for r in rows if _strip_md(r[c]).strip() not in ("", "—", "-", "–")]
        numeric_cols.append(bool(vals) and all(_cell_is_numeric(v) for v in vals))

    for ri, trow in enumerate(tbl.rows):
        set_row_cant_split(trow)
        for ci, cell in enumerate(trow.cells):
            cell.width = Cm(widths[ci])
            set_cell_margins(cell, top=42, bottom=42, left=70, right=70)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER if ri == 0 else WD_ALIGN_VERTICAL.TOP
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.line_spacing = 1.03
            if ri == 0:
                shade_cell(cell, HEX_HEADER)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if len(_strip_md(headers[ci])) <= 18 else WD_ALIGN_PARAGRAPH.LEFT
                txt = headers[ci].replace("`", "")
                # başlıkta ** varsa düzleştir
                add_inline(p, txt, size=font_size, color=WHITE, bold=True)
            else:
                if ri % 2 == 0:
                    shade_cell(cell, HEX_ALT)
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if numeric_cols[ci] else WD_ALIGN_PARAGRAPH.LEFT
                add_inline(p, rows[ri - 1][ci], size=font_size, color=TEXT)
    # Tablo sonrası boşluk
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(0)
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.line_spacing = 1.0
    sp.add_run("").font.size = Pt(5)


def render_blocks(doc, blocks, headings, toc_pages=None, team_lines=None):
    add_cover(doc, team_lines=team_lines)
    add_toc(doc, headings, toc_pages)
    for kind, payload in blocks:
        if kind == "heading":
            level, title = payload
            add_heading(doc, level, title)
        elif kind == "para":
            add_para(doc, payload)
        elif kind == "ul":
            add_list(doc, payload, ordered=False)
        elif kind == "ol":
            add_list(doc, payload, ordered=True)
        elif kind == "formula":
            add_formula(doc, payload)
        elif kind == "callout":
            add_callout(doc, payload)
        elif kind == "image":
            caption, rel_path = payload
            add_image(doc, caption, rel_path)
        elif kind == "table_caption":
            add_table_caption(doc, payload)
        elif kind == "table":
            headers, rows = payload
            add_table(doc, headers, rows)
        elif kind == "pagebreak":
            doc.add_page_break()


# --------------------------------------------------------------------------
# PDF dönüşümü ve içindekiler sayfa numaraları
# --------------------------------------------------------------------------
def convert_to_pdf(docx_path, outdir):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print("UYARI: LibreOffice bulunamadı; PDF üretilemedi.")
        return None
    profile = "file:///tmp/lo_profile_bmt317"
    cmd = [soffice, "-env:UserInstallation=" + profile, "--headless", "--convert-to", "pdf",
           "--outdir", outdir, docx_path]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        print("UYARI: PDF dönüşümü başarısız:", p.stderr.decode("utf-8", "ignore")[-300:])
        return None
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(docx_path))[0] + ".pdf")
    return pdf if os.path.exists(pdf) else None


def find_heading_pages(pdf_path, headings):
    try:
        import pymupdf
    except Exception:
        try:
            import fitz as pymupdf
        except Exception:
            return {}
    doc = pymupdf.open(pdf_path)
    texts = [pg.get_text("text") for pg in doc]
    n = len(doc)
    doc.close()
    # İçindekiler sayfasını atla
    start_page = 0
    for i, t in enumerate(texts[:5]):
        if "İçindekiler" in t and i < 3:
            start_page = i + 1
            break
    pages = {}
    cursor = start_page
    for level, title in headings:
        found = None
        for i in range(cursor, n):
            if title in texts[i]:
                found = i
                break
        if found is not None:
            pages[title] = found + 1
            cursor = found
    return pages


def build(md_text, out_docx, toc_pages=None):
    blocks, headings = parse_markdown(md_text)
    # Kapaktaki ekip bilgisini RAPOR.md'deki '**Ekip:** ...' satırından al
    team_lines = None
    m = re.search(r"\*\*Ekip:\*\*\s*(.+)", md_text)
    if m:
        parts = [p.strip() for p in re.split(r"\s*·\s*", m.group(1)) if p.strip()]
        if parts:
            team_lines = parts
    doc = setup_document()
    props = doc.core_properties
    props.title = "Kısıtlı Bant Genişliği İçin İçerik Duyarlı Adaptif Görüntü Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru"
    props.subject = "BMT317 Algoritmalar Dönem Projesi Raporu"
    props.author = "BMT317 Proje Ekibi"
    props.keywords = "BMT317, video codec, bit bütçesi, RDO, Lagrangian, Huffman, mini-JPEG"
    props.comments = "RAPOR.md kaynağından tools/build_report_docx.py ile üretildi."
    render_blocks(doc, blocks, headings, toc_pages=toc_pages, team_lines=team_lines)
    os.makedirs(os.path.dirname(out_docx), exist_ok=True)
    doc.save(out_docx)
    return headings


def main():
    ap = argparse.ArgumentParser(description="RAPOR.md -> DOCX/PDF")
    ap.add_argument("--no-pdf", action="store_true", help="PDF dönüşümünü atla")
    ap.add_argument("--md", default=MD_PATH)
    ap.add_argument("--out", default=OUT_DOCX)
    args = ap.parse_args()

    with open(args.md, "r", encoding="utf-8") as f:
        md_text = f.read()

    headings = build(md_text, args.out, toc_pages=None)
    print("DOCX yazıldı:", args.out)
    if args.no_pdf:
        return

    # 2 geçişli: PDF'ten başlık sayfalarını oku, içindekileri sayfa numaralı üret
    pdf = convert_to_pdf(args.out, os.path.dirname(args.out))
    if not pdf:
        return
    pages = find_heading_pages(pdf, headings)
    for attempt in range(3):
        headings = build(md_text, args.out, toc_pages=pages)
        pdf = convert_to_pdf(args.out, os.path.dirname(args.out))
        if not pdf:
            return
        new_pages = find_heading_pages(pdf, headings)
        if new_pages == pages:
            break
        pages = new_pages
    missing = [t for _, t in headings if t not in pages]
    if missing:
        print("UYARI: içindekilerde sayfa numarası bulunamayan başlıklar:", missing)
    print("DOCX yazıldı:", args.out)
    print("PDF  yazıldı:", pdf)
    if pdf:
        try:
            import pymupdf
            d = pymupdf.open(pdf)
            print("Sayfa sayısı:", len(d))
            d.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
