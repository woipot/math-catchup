#!/usr/bin/env python3
"""Build the A4 year plan with ReportLab and an editable HTML intermediate.

Run from any directory:
    python3 _src/build_year_plan.py --render

Dependencies: reportlab, pypdf, pypdfium2, Pillow. When the current Python does
not include them, the script can use the installed Codex Python runtime.
All generated files remain in this project. The Markdown is never modified.
"""

import argparse
import hashlib
import html
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from html.parser import HTMLParser
from xml.etree import ElementTree as ET


SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
SOURCE = ROOT / "План_на_год.md"
HTML = SRC / "План_на_год.html"
PDF = ROOT / "План_на_год.pdf"

CSS = r"""
@page {
  size: A4 portrait;
  margin: 15mm;
  @bottom-right {
    content: "стр. " counter(page) " из " counter(pages);
    font-family: Arial, sans-serif;
    font-size: 9pt;
    color: #606060;
    vertical-align: middle;
  }
}
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body {
  margin: 0;
  color: #202020;
  font-family: Arial, "Helvetica Neue", sans-serif;
  font-size: 10.5pt;
  line-height: 1.30;
  font-variant-ligatures: none;
}
h1 {
  font-size: 20.5pt;
  font-weight: 700;
  line-height: 1.14;
  margin: 0 0 10pt;
  letter-spacing: -0.25pt;
  break-after: avoid;
}
h2 {
  margin: 15pt 0 7pt;
  padding-bottom: 5pt;
  border-bottom: 0.6pt solid #8c8c8c;
  font-size: 13pt;
  line-height: 1.23;
  font-weight: 700;
  break-after: avoid;
}
p { margin: 0 0 8pt; orphans: 3; widows: 3; }
.intro { margin-bottom: 12pt; color: #3b3b3b; }
hr { display: none; }
ul, ol { margin: 3pt 0 8pt; padding-left: 16pt; }
li { margin: 0 0 5pt; orphans: 3; widows: 3; }
li > ul { margin: 4pt 0 0; padding-left: 15pt; }
li > ul > li { margin-bottom: 3pt; }
strong { font-weight: 700; }
code { font: inherit; }
table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 10.5pt;
  line-height: 1.25;
  margin: 3pt 0 9pt;
}
thead { display: table-header-group; }
tr { break-inside: avoid; page-break-inside: avoid; }
th, td {
  padding: 6pt 6pt;
  border: 0.5pt solid #a0a0a0;
  text-align: left;
  vertical-align: top;
  overflow-wrap: normal;
  hyphens: manual;
}
th { background: #e5e5e5; font-weight: 700; }
.roadmap { font-size: 11pt; line-height: 1.29; }
.roadmap td:first-child { font-weight: 700; background: #f5f5f5; }
.roadmap col:nth-child(1) { width: 13%; }
.roadmap col:nth-child(2) { width: 34%; }
.roadmap col:nth-child(3) { width: 18%; }
.roadmap col:nth-child(4) { width: 18%; }
.roadmap col:nth-child(5) { width: 17%; }
.progress col:nth-child(1) { width: 25%; }
.progress col:nth-child(2) { width: 15%; }
.progress col:nth-child(3) { width: 15%; }
.progress col:nth-child(4) { width: 15%; }
.progress col:nth-child(5) { width: 15%; }
.progress col:nth-child(6) { width: 15%; }
.progress th, .progress td { padding: 5pt 6pt; }
#section-3, #section-4 { break-before: page; margin-top: 0; }
"""


def inline(text):
    """Render precisely the inline syntax used in the source, without edits."""
    tokens = re.split(r"(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)", text)
    result = []
    for token in tokens:
        if token.startswith("**") and token.endswith("**"):
            result.append("<strong>" + html.escape(token[2:-2]) + "</strong>")
        elif token.startswith("`") and token.endswith("`"):
            result.append("<code>" + html.escape(token[1:-1]) + "</code>")
        elif token.startswith("*") and token.endswith("*"):
            result.append("<em>" + inline(token[1:-1]) + "</em>")
        else:
            result.append(html.escape(token))
    return "".join(result)


def list_block(lines, start, indent=0):
    first = re.match(r"^(\s*)([-*]|\d+\.)\s+(.+)$", lines[start])
    kind = "ol" if first.group(2)[0].isdigit() else "ul"
    result = [f"<{kind}>"]
    i = start
    while i < len(lines):
        match = re.match(r"^(\s*)([-*]|\d+\.)\s+(.+)$", lines[i])
        if not match or len(match.group(1)) != indent:
            break
        current_kind = "ol" if match.group(2)[0].isdigit() else "ul"
        if current_kind != kind:
            break
        result.append("<li>" + inline(match.group(3)))
        i += 1
        if i < len(lines):
            nested = re.match(r"^(\s*)([-*]|\d+\.)\s+(.+)$", lines[i])
            if nested and len(nested.group(1)) > indent:
                child, i = list_block(lines, i, len(nested.group(1)))
                result.append(child)
        result.append("</li>")
    result.append(f"</{kind}>")
    return "\n".join(result), i


def markdown_document(source):
    lines = source.splitlines()
    blocks = []
    i = 0
    table_count = 0
    section = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line == "---":
            blocks.append("<hr>")
            i += 1
            continue
        heading = re.match(r"^(#{1,2}) (.+)$", line)
        if heading:
            level = len(heading.group(1))
            attr = ""
            if level == 2:
                section += 1
                attr = f' id="section-{section}"'
            blocks.append(f"<h{level}{attr}>{inline(heading.group(2))}</h{level}>")
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([cell.strip() for cell in lines[i].strip("|").split("|")])
                i += 1
            if not all(re.fullmatch(r":?-+:?", x) for x in rows[1]):
                raise ValueError("Invalid Markdown table separator")
            table_count += 1
            cls = "roadmap" if rows[0][0] in ("Период", "Месяц") else "progress" if len(rows[0]) > 2 else "observations"
            parts = [f'<table class="{cls}"><colgroup>']
            parts.extend("<col>" for _ in rows[0])
            parts.append("</colgroup><thead><tr>")
            parts.extend("<th>" + inline(cell) + "</th>" for cell in rows[0])
            parts.append("</tr></thead><tbody>")
            for row in rows[2:]:
                if len(row) != len(rows[0]):
                    raise ValueError("Inconsistent table column count")
                parts.append("<tr>" + "".join("<td>" + inline(cell) + "</td>" for cell in row) + "</tr>")
            parts.append("</tbody></table>")
            blocks.append("\n".join(parts))
            continue
        if re.match(r"^([-*]|\d+\.)\s+", line):
            block, i = list_block(lines, i)
            blocks.append(block)
            continue
        paragraph = [line]
        i += 1
        while i < len(lines) and lines[i].strip():
            paragraph.append(lines[i])
            i += 1
        cls = ' class="intro"' if len(blocks) == 1 else ""
        blocks.append(f"<p{cls}>{inline(' '.join(paragraph))}</p>")
    return "\n".join(blocks)


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def check_text(source, body):
    """Check every source character except Markdown syntax and whitespace."""
    expected = []
    for line in source.splitlines():
        if line == "---":
            continue
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", cell) for cell in cells):
                continue
            line = " ".join(cells)
        if line.startswith("#"):
            line = re.sub(r"^#{1,6}\s+", "", line)
        else:
            line = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line)
        expected.append(line.replace("**", "").replace("`", "").replace("*", ""))
    parser = VisibleText()
    parser.feed(body)
    compact = lambda value: re.sub(r"\s+", "", value)
    if compact("".join(expected)) != compact("".join(parser.parts)):
        raise ValueError("Rendered HTML text differs from the Markdown source")


def ensure_dependencies():
    required = ["reportlab", "pypdf", "pypdfium2", "PIL"]
    if all(importlib.util.find_spec(name) for name in required):
        return
    runtime = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3.12"
    if runtime.is_file() and Path(sys.executable).resolve() != runtime.resolve():
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.execv(str(runtime), [str(runtime), str(Path(__file__).resolve()), *sys.argv[1:]])
    raise SystemExit("Install dependencies: python3 -m pip install reportlab pypdf pypdfium2 Pillow")


def paragraph_markup(element):
    """Translate inline HTML to ReportLab markup, keeping all source text."""
    result = html.escape(element.text or "")
    for child in element:
        if child.tag in ("ul", "ol"):
            continue
        text = html.escape("".join(child.itertext()))
        if child.tag == "strong":
            text = "<b>" + text + "</b>"
        elif child.tag == "em":
            text = "<i>" + text + "</i>"
        result += text + html.escape(child.tail or "")
    # Preserve the source characters, while keeping short mathematical and
    # bibliographic expressions together at line breaks.
    pattern = r"(?:≥|&lt;) \d+(?:,\d+)? (?:%|мин)|\bч\. \d+|\b\d+(?:–\d+)? кл\."
    return re.sub(pattern, lambda match: match.group(0).replace(" ", "&#160;"), result)


def build_pdf(body):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    from reportlab.platypus import (
        BaseDocTemplate, Frame, HRFlowable, KeepTogether, PageBreak,
        PageTemplate, Paragraph, Table, TableStyle,
    )

    font_dir = Path(os.getenv('PDF_FONT_DIR', '/System/Library/Fonts/Supplemental'))
    for name, file in [("Arial", "Arial.ttf"), ("Arial-Bold", "Arial Bold.ttf"),
                       ("Arial-Italic", "Arial Italic.ttf"), ("Arial-BoldItalic", "Arial Bold Italic.ttf")]:
        linux_file = {'Arial.ttf':'LiberationSans-Regular.ttf','Arial Bold.ttf':'LiberationSans-Bold.ttf','Arial Italic.ttf':'LiberationSans-Italic.ttf','Arial Bold Italic.ttf':'LiberationSans-BoldItalic.ttf'}[file]
        pdfmetrics.registerFont(TTFont(name, str(font_dir / (linux_file if os.getenv('PDF_FONT_DIR') else file))))
    pdfmetrics.registerFontFamily("Arial", normal="Arial", bold="Arial-Bold",
                                  italic="Arial-Italic", boldItalic="Arial-BoldItalic")
    source_chars = set(SOURCE.read_text(encoding="utf-8")) - set("\n\r\t")
    missing = [char for char in source_chars if ord(char) not in pdfmetrics.getFont("Arial").face.charToGlyph]
    if missing:
        raise ValueError(f"Font lacks source characters: {missing!r}")

    dark = colors.HexColor("#202020")
    rule = colors.HexColor("#a0a0a0")
    regular = ParagraphStyle("Body", fontName="Arial", fontSize=10.5, leading=13.65,
                             textColor=dark, alignment=TA_LEFT, spaceAfter=7,
                             allowWidows=0, allowOrphans=0)
    title = ParagraphStyle("Title", parent=regular, fontName="Arial-Bold", fontSize=20.5,
                           leading=24, spaceAfter=10, keepWithNext=True)
    heading = ParagraphStyle("Heading", parent=regular, fontName="Arial-Bold", fontSize=13,
                             leading=16, spaceBefore=13, spaceAfter=4, keepWithNext=True)
    cell = ParagraphStyle("Cell", parent=regular, leading=13.05, spaceAfter=0)
    bold_cell = ParagraphStyle("CellBold", parent=cell, fontName="Arial-Bold")
    roadmap_cell = ParagraphStyle("RoadmapCell", parent=cell, fontSize=9.2, leading=12.1)
    roadmap_bold_cell = ParagraphStyle("RoadmapCellBold", parent=roadmap_cell, fontName="Arial-Bold")
    bullet = ParagraphStyle("Bullet", parent=regular, leftIndent=15, bulletIndent=0,
                            bulletFontName="Arial", bulletFontSize=10.5, spaceAfter=5)
    nested = ParagraphStyle("NestedBullet", parent=bullet, leftIndent=30, bulletIndent=17,
                            spaceAfter=3)
    width, height = A4
    margin = 15 * mm
    usable_width = width - 2 * margin
    root = ET.fromstring("<document>" + body.replace("<hr>", "<hr/>").replace("<col>", "<col/>") + "</document>")
    story = []

    def add_list(node, depth=0):
        items = []
        for number, item in enumerate(node, 1):
            marker = f"{number}." if node.tag == "ol" else "•"
            content = [Paragraph(paragraph_markup(item), nested if depth else bullet, bulletText=marker)]
            for child in item:
                if child.tag in ("ul", "ol"):
                    content.extend(add_list(child, depth + 1))
            # The daily structure and its four sub-items stay on the same page.
            items.append(KeepTogether(content) if len(content) > 1 else content[0])
        return items

    for node in root:
        if node.tag == "h1":
            story.append(Paragraph(paragraph_markup(node), title))
        elif node.tag == "h2":
            if node.get("id") in ("section-3", "section-4"):
                story.append(PageBreak())
            story.append(Paragraph(paragraph_markup(node), heading))
            line = HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#8c8c8c"), spaceAfter=7)
            line.keepWithNext = True
            story.append(line)
        elif node.tag == "p":
            story.append(Paragraph(paragraph_markup(node), regular))
        elif node.tag in ("ul", "ol"):
            story.extend(add_list(node))
        elif node.tag == "table":
            roadmap = node.get("class") == "roadmap"
            fractions = [0.13, 0.34, 0.18, 0.18, 0.17] if roadmap else [0.27, 0.73] if len(node.find("thead")[0]) == 2 else [0.25, 0.15, 0.15, 0.15, 0.15, 0.15]
            normal_style = roadmap_cell if len(fractions)>2 else cell
            bold_style = roadmap_bold_cell if len(fractions)>2 else bold_cell
            rows = []
            for row_index, row in enumerate([*node.find("thead"), *node.find("tbody")]):
                rows.append([
                    Paragraph(paragraph_markup(item), bold_style if row_index == 0 or (roadmap and col == 0) else normal_style)
                    for col, item in enumerate(row)
                ])
            commands = [
                ("GRID", (0, 0), (-1, -1), 0.5, rule),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e5e5e5")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6 if roadmap else 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6 if roadmap else 5),
            ]
            if roadmap:
                commands.append(("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#f5f5f5")))
            # Balance the ten month rows over two pages, five on each. Every
            # chunk retains its header and every row remains indivisible.
            chunks = [rows]
            for chunk_index, chunk in enumerate(chunks):
                if chunk_index:
                    story.append(PageBreak())
                table = Table(chunk, colWidths=[usable_width * x for x in fractions],
                              repeatRows=1, splitByRow=1, splitInRow=0, hAlign="LEFT", spaceAfter=9)
                table.setStyle(TableStyle(commands))
                story.append(table)

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.page_states = []

        def showPage(self):
            self.page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            count = len(self.page_states)
            for state in self.page_states:
                self.__dict__.update(state)
                self.setFont("Arial", 9)
                self.setFillColor(colors.HexColor("#606060"))
                self.drawRightString(width - margin, 7.3 * mm, f"стр. {self._pageNumber} из {count}")
                super().showPage()
            super().save()

    # The default Platypus frame adds 6 pt of internal padding. Remove it so the
    # actual printed content starts at exactly the requested 15 mm margins.
    frame = Frame(margin, margin, usable_width, height - 2 * margin,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    base = BaseDocTemplate(str(PDF), pagesize=A4, leftMargin=margin, rightMargin=margin,
                           topMargin=margin, bottomMargin=margin,
                           title="Программа восстановления базы по математике",
                           author="", subject="План на год", pageCompression=1)
    base.addPageTemplates(PageTemplate(id="year-plan", frames=frame))
    base.build(story, canvasmaker=NumberedCanvas)


def render_pages():
    import pypdfium2 as pdfium
    target = SRC / "year_plan_pages"
    target.mkdir(exist_ok=True)
    for old in target.glob("page-*.png"):
        old.unlink()
    document = pdfium.PdfDocument(str(PDF))
    try:
        for index in range(len(document)):
            page = document[index]
            bitmap = page.render(scale=160 / 72)
            image = bitmap.to_pil()
            filename = target / f"page-{index + 1:02d}.png"
            image.save(filename)
            bitmap.close()
            page.close()
            print(f"PNG: {filename}")
        return len(document)
    finally:
        document.close()


def validate_pdf(body):
    """Compare all PDF text with the source, apart from printing furniture."""
    from pypdf import PdfReader
    from reportlab.lib.pagesizes import A4
    reader = PdfReader(PDF)
    root = ET.fromstring("<document>" + body.replace("<hr>", "<hr/>").replace("<col>", "<col/>") + "</document>")

    def text_with_numbers(node):
        result = node.text or ""
        for index, child in enumerate(node, 1):
            if node.tag == "ol":
                result += f"{index}."
            result += text_with_numbers(child) + (child.tail or "")
        return result

    compact = lambda value: re.sub(r"\s+", "", value)
    expected = compact(text_with_numbers(root))
    actual_parts = []
    fonts = {}
    page_report = []
    for index, page in enumerate(reader.pages, 1):
        size = [float(page.mediabox.width), float(page.mediabox.height)]
        if any(abs(x - y) > 0.01 for x, y in zip(size, A4)):
            raise ValueError(f"Page {index} is not A4 portrait")
        text = page.extract_text()
        footer = f"стр. {index} из {len(reader.pages)}"
        if text.count(footer) != 1:
            raise ValueError(f"Invalid page numbering on page {index}")
        text = text.replace(footer, "").replace("•", "")
        # Derive continuation headers from the actual source tables.
        for table in root.findall('table'):
            header=''.join(table.find('thead').itertext())
            pattern=r'^\s*'+r'\s*'.join(re.escape(word) for word in header.split())+r'\s*'
            text=re.sub(pattern,'',text)
        if len(compact(text)) < 20:
            raise ValueError(f"Empty or nearly empty page {index}")
        actual_parts.append(text)
        page_report.append({"page": index, "size_pt": size, "footer": footer})
        for ref in page["/Resources"]["/Font"].values():
            font = ref.get_object()
            name = str(font.get("/BaseFont", ""))
            if "Arial" in name or "LiberationSans" in name:
                descriptor = font["/FontDescriptor"].get_object()
                fonts[name] = "/FontFile2" in descriptor
    if compact("".join(actual_parts)) != expected:
        raise ValueError("PDF text differs from the source after layout normalization")
    if not fonts or not all(fonts.values()):
        raise ValueError("Arial fonts are not embedded")
    report = {
        "pdf": str(PDF), "page_count": len(reader.pages),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "source_text_preserved": True, "embedded_fonts": fonts,
        "pages": page_report,
    }
    (SRC / "year_plan_validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(reader.pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render", action="store_true", help="Render every PDF page as a 160 dpi PNG")
    args = parser.parse_args()
    ensure_dependencies()
    source = SOURCE.read_text(encoding="utf-8")
    body = markdown_document(source)
    check_text(source, body)
    HTML.write_text(
        '<!doctype html>\n<html lang="ru"><head><meta charset="utf-8">\n'
        '<title>План на год</title>\n<style>\n' + CSS + '</style></head>\n<body>\n'
        + body + '\n</body></html>\n', encoding="utf-8",
    )
    build_pdf(body)
    page_count = validate_pdf(body)
    print("Source text: HTML and PDF match the Markdown after layout normalization")
    print(f"Pages: {page_count}")
    print(f"HTML: {HTML}")
    print(f"PDF: {PDF}")
    if args.render:
        assert render_pages() == page_count


if __name__ == "__main__":
    main()


