"""Local document exporters without an Office installation."""

import csv
import html
import io
import re
import textwrap
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile


FORMATS = {
    "html": "text/html; charset=utf-8", "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def format_for(prompt):
    patterns = {"pdf": r"\bpdf\b", "docx": r"\b(?:docx|worddocument|word)\b",
                "xlsx": r"\b(?:xlsx|excel|spreadsheet|werkblad)\b",
                "pptx": r"\b(?:pptx|powerpoint|presentatie|slides)\b"}
    return next((kind for kind, pattern in patterns.items() if re.search(pattern, prompt, re.I)), "html")


def write_document(target, text):
    kind = target.suffix[1:]
    if kind == "pdf":
        target.write_bytes(pdf(text))
    elif kind == "docx":
        docx(target, text)
    elif kind == "xlsx":
        xlsx(target, text)
    elif kind == "pptx":
        pptx(target, text)
    elif kind == "html":
        target.write_text(
            '<!doctype html><html lang="nl"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Jesse AI · Document</title><style>'
            'body{max-width:760px;margin:3rem auto;padding:0 1rem;color:#202a32;'
            'font:18px/1.65 system-ui}article{white-space:pre-wrap;overflow-wrap:anywhere}'
            '</style><article>' + html.escape(text) + '</article></html>', encoding="utf-8",
        )
    else:
        raise ValueError("Onbekend documentformaat.")


def pdf(text):
    lines = []
    for paragraph in text.expandtabs(4).splitlines() or [""]:
        lines.extend(textwrap.wrap(paragraph, 88, replace_whitespace=False) or [""])
    pages = [lines[index:index + 48] for index in range(0, len(lines), 48)]
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    references = []
    for page in pages:
        page_id = len(objects) + 1
        references.append(f"{page_id} 0 R")
        objects.append((
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>"
        ).encode())
        drawing = bytearray(b"BT /F1 11 Tf 15 TL 45 795 Td\n")
        for line in page:
            # Hex strings avoid PDF punctuation injection and preserve WinAnsi characters.
            encoded = line.encode("cp1252", "replace").hex()
            drawing.extend(f"<{encoded}> Tj T*\n".encode())
        drawing.extend(b"ET\n")
        objects.append(f"<< /Length {len(drawing)} >>\nstream\n".encode() + drawing + b"endstream")
    objects[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(references)}] >>".encode()
    result = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(result))
        result.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    result.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:]))
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return result


def xml_text(text):
    return html.escape("".join(c for c in text if c in "\t\n\r" or 0x20 <= ord(c) <= 0x10FFFF
                               and ord(c) not in (0xFFFE, 0xFFFF)), quote=False)


def relationships(*links):
    items = "".join(f'<Relationship Id="rId{i}" Type="{OFFICE}/{kind}" Target="{target}"/>'
                    for i, (kind, target) in enumerate(links, 1))
    return '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + items + '</Relationships>'


def office_package(target, main, parts):
    types = {"word/document.xml": "wordprocessingml.document.main",
             "xl/workbook.xml": "spreadsheetml.sheet.main", "xl/worksheets/sheet1.xml": "spreadsheetml.worksheet"}
    overrides = "".join(f'<Override PartName="/{part}" ContentType="application/vnd.openxmlformats-officedocument.{types[part]}+xml"/>'
                        for part in parts if part in types)
    with ZipFile(target, "w", ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml",
                         '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                         '<Default Extension="xml" ContentType="application/xml"/>' + overrides + '</Types>')
        package.writestr("_rels/.rels", relationships(("officeDocument", main)))
        for path, contents in parts.items():
            package.writestr(path, contents)


def docx(target, text):
    body = "".join('<w:p><w:r><w:t xml:space="preserve">' + xml_text(line) + '</w:t></w:r></w:p>'
                   for line in text.split("\n"))
    main = "word/document.xml"
    office_package(target, main, {main:
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        + body + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>'
    })


def column_name(index):
    name = ""
    while index:
        index, digit = divmod(index - 1, 26)
        name = chr(65 + digit) + name
    return name


def xlsx(target, text):
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t")
        rows = list(csv.reader(io.StringIO(text), dialect))
    except (csv.Error, TypeError):
        rows = [[line] for line in text.splitlines()]
    grid = []
    for number, row in enumerate(rows, 1):
        cells = "".join(f'<c r="{column_name(index)}{number}" t="inlineStr"><is><t xml:space="preserve">'
                        + xml_text(value) + '</t></is></c>' for index, value in enumerate(row, 1))
        grid.append(f'<row r="{number}">{cells}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    main = "xl/workbook.xml"
    office_package(target, main, {
        main: f'<workbook {ns} xmlns:r="{OFFICE}"><sheets>'
              '<sheet name="Jesse AI" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": relationships(("worksheet", "worksheets/sheet1.xml")),
        "xl/worksheets/sheet1.xml": f'<worksheet {ns}><sheetData>' + "".join(grid) + '</sheetData></worksheet>',
    })


def pptx(target, text):
    slides = []
    for block in re.split(r"\n\s*\n|\n(?=#{1,3}\s)", text.strip()):
        if not block.strip():
            continue
        lines = block.strip().splitlines()
        if len(lines) == 1:
            title, body = "Jesse AI", lines[0].lstrip("# ")
        else:
            title, body = lines[0].lstrip("# ")[:100], " ".join(line.strip("-• ") for line in lines[1:])
        for index, excerpt in enumerate(textwrap.wrap(body, 380) or [""]):
            slides.append((title if index == 0 else title + " (vervolg)", excerpt))
    if not slides:
        slides.append(("Jesse AI", ""))
    template = Path(__file__).with_name("presentation-template.pptx")
    with ZipFile(template) as source, ZipFile(target, "w", ZIP_DEFLATED) as package:
        presentation = source.read("ppt/presentation.xml").decode()
        relationships = source.read("ppt/_rels/presentation.xml.rels").decode()
        types = source.read("[Content_Types].xml").decode()
        slide_template = source.read("ppt/slides/slide1.xml")
        layout = source.read("ppt/slides/_rels/slide1.xml.rels")
        skipped = {"[Content_Types].xml", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels",
                   "ppt/slides/slide1.xml", "ppt/slides/_rels/slide1.xml.rels"}
        for path in source.namelist():
            if path not in skipped:
                package.writestr(path, source.read(path))
        for number, (title, body) in enumerate(slides, 1):
            item = ElementTree.fromstring(slide_template)
            for node in item.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"):
                value = {"JESSE_TITLE": title, "JESSE_BODY": body}.get(node.text)
                if value is not None:
                    node.text = "".join(ch for ch in value if ch in "\t\n\r" or
                                        0x20 <= ord(ch) and ord(ch) not in (0xFFFE, 0xFFFF))
            package.writestr(f"ppt/slides/slide{number}.xml",
                             ElementTree.tostring(item, encoding="utf-8", xml_declaration=True))
            package.writestr(f"ppt/slides/_rels/slide{number}.xml.rels", layout)
            if number > 1:
                rel = f"rId{number + 100}"
                presentation = presentation.replace("</p:sldIdLst>",
                    f'<p:sldId id="{256 + number}" r:id="{rel}"/></p:sldIdLst>')
                relationships = relationships.replace("</Relationships>",
                    f'<Relationship Id="{rel}" Type="{OFFICE}/slide" Target="slides/slide{number}.xml"/></Relationships>')
                types = types.replace("</Types>",
                    f'<Override PartName="/ppt/slides/slide{number}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/></Types>')
        package.writestr("ppt/presentation.xml", presentation)
        package.writestr("ppt/_rels/presentation.xml.rels", relationships)
        package.writestr("[Content_Types].xml", types)
