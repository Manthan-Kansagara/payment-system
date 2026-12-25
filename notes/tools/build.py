"""Build a chapter DOCX and PDF from its Markdown source.

Usage:  py -3.13 build.py <chapter.md> <output name without extension>
Needs:  Pygments (syntax colours) and Microsoft Word (contents table and PDF).
"""
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from pygments import lex
from pygments.lexers import PythonLexer, YamlLexer
from pygments.token import Token

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
TEXT_WIDTH = 9638  # A4 with 2 cm margins, in twentieths of a point

COLOURS = [(Token.Comment, "6A737D"), (Token.Keyword, "CF222E"),
           (Token.Literal.String, "0A3069"), (Token.Literal.Number, "0550AE"),
           (Token.Name.Function, "8250DF"), (Token.Name.Class, "953800"),
           (Token.Name.Builtin, "0550AE"), (Token.Name.Decorator, "8250DF"),
           (Token.Name.Tag, "116329")]


def run(text, props=""):
    return (f"<w:r><w:rPr>{props}</w:rPr>"
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r>')


def inline(text, props=""):
    """Convert `code`, **bold**, *italic* and [links](...) to runs."""
    out = []
    pattern = r"(`[^`]+`|\*\*.+?\*\*|(?<![\w*])\*[^*\s][^*]*\*(?![\w*])|\[[^\]]+\]\([^)]+\))"
    for part in re.split(pattern, text):
        if not part:
            continue
        if part[0] == "`" and part[-1] == "`" and len(part) > 1:
            out.append(run(part[1:-1], '<w:rStyle w:val="InlineCode"/>' + props))
        elif part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append(inline(part[2:-2], props + "<w:b/>"))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append(inline(part[1:-1], props + "<w:i/>"))
        elif re.fullmatch(r"\[[^\]]+\]\([^)]+\)", part):
            label, url = part[1:-1].split("](", 1)
            link = run(label, '<w:color w:val="0563C1"/><w:u w:val="single"/>' + props)
            out.append(f'<w:fldSimple w:instr=" HYPERLINK &quot;{escape(url)}&quot; ">{link}</w:fldSimple>')
        else:
            out.append(run(part, props))
    return "".join(out)


NEW_PAGE = "<!--new page-->"


def apply_page_breaks(xml):
    """Start the following paragraph on a new page. A separate break paragraph
    would leave a blank page whenever the text before it filled its page."""
    return re.sub(NEW_PAGE + r'(<w:p><w:pPr>(?:<w:pStyle w:val="\w+"/>)?)', r"\1<w:pageBreakBefore/>", xml)


def para(content, style=None, extra=""):
    style_xml = f'<w:pStyle w:val="{style}"/>' if style else ""
    return f"<w:p><w:pPr>{style_xml}{extra}</w:pPr>{content}</w:p>"


def code_block(code, lang):
    lines = [[]]
    lexer = next((c for k, c in (("python", PythonLexer), ("yaml", YamlLexer)) if lang.startswith(k)), None)
    if lexer:
        for token, value in lex(code, lexer(stripnl=False, ensurenl=False)):
            colour = next((c for t, c in COLOURS if token in t), None)
            for index, piece in enumerate(value.split("\n")):
                if index:
                    lines.append([])
                if piece:
                    props = f'<w:color w:val="{colour}"/>' if colour else ""
                    lines[-1].append(run(piece, props))
    else:
        lines = [[run(line)] for line in code.split("\n")]
    style = "Output" if lang == "text" else "Code"
    result = []
    for index, runs in enumerate(lines):
        # keep short blocks together on one page
        keep = "<w:keepNext/>" if len(lines) <= 25 and index < len(lines) - 1 else ""
        result.append(para("".join(runs), style, keep))
    return "".join(result) + para("", "Gap")  # stops neighbouring boxes merging


def table(rows):
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in rows]
    del cells[1]  # the |---| separator row
    longest = [max(min(len(r[i]), 60) for r in cells) + 6 for i in range(len(cells[0]))]
    widths = [TEXT_WIDTH * n // sum(longest) for n in longest]
    # widen columns whose longest word would be cut, taking the space from the roomiest column
    need = [max((len(w) for r in cells for w in re.sub(r"[*`]", "", r[i]).split()), default=0) * 112 + 260 for i in range(len(widths))]
    if sum(need) <= TEXT_WIDTH:
        for i, n in enumerate(need):
            while widths[i] < n:
                roomy = max(range(len(widths)), key=lambda k: widths[k] - need[k])
                step = min(n - widths[i], widths[roomy] - need[roomy])
                if step <= 0:
                    break
                widths[i] += step
                widths[roomy] -= step
    widths[-1] += TEXT_WIDTH - sum(widths)
    xml = [f'<w:tbl><w:tblPr><w:tblStyle w:val="Grid"/><w:tblW w:w="{TEXT_WIDTH}" w:type="dxa"/>'
           '<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>']
    xml += [f'<w:gridCol w:w="{w}"/>' for w in widths]
    xml.append("</w:tblGrid>")
    for row_number, row in enumerate(cells):
        head = row_number == 0
        xml.append("<w:tr><w:trPr><w:cantSplit/>" + ("<w:tblHeader/>" if head else "") + "</w:trPr>")
        for width, cell in zip(widths, row):
            fill = '<w:shd w:val="clear" w:color="auto" w:fill="DCE6F2"/>' if head else ""
            xml.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{fill}</w:tcPr>'
                       + para(inline(cell, "<w:b/>" if head else ""), "TableText", "<w:keepNext/>" if head else "") + "</w:tc>")
        xml.append("</w:tr>")
    xml.append("</w:tbl>")
    return "".join(xml) + para("", "Gap")


MEDIA = []  # image files used by the document being built


def picture(path, alt):
    """An inline image, at most the text width and 9 inches high."""
    data = path.read_bytes()
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    scale = min(6120000 / max(width, 1400), 8200000 / height)
    cx, cy = int(width * scale), int(height * scale)
    MEDIA.append(path)
    n = len(MEDIA)
    alt = alt.replace("&", "and").replace("<", "").replace('"', "'")
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    pic = "http://schemas.openxmlformats.org/drawingml/2006/picture"
    return ('<w:p><w:pPr><w:keepNext/><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            '<wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Picture {n}" descr="{alt}"/>'
            f'<a:graphic xmlns:a="{a}"><a:graphicData uri="{pic}"><pic:pic xmlns:pic="{pic}">'
            f'<pic:nvPicPr><pic:cNvPr id="{n}" name="{path.name}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="img{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r></w:p>')


def convert(markdown, base=Path(".")):
    MEDIA.clear()
    lines = markdown.split("\n")
    body, ordered_lists, i = [], 0, 0
    in_list = None
    while i < len(lines):
        line = lines[i]
        if line == "<!--pagebreak-->":
            body.append(NEW_PAGE)
            in_list = None
        elif match := re.match(r"!\[(.*?)\]\((.+?)\)$", line):
            body.append(picture(base / match[2], match[1]))
            in_list = None
        elif line.startswith("```"):
            lang, block = line[3:].strip(), []
            i += 1
            while not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            body.append(code_block("\n".join(block), lang))
            in_list = None
        elif line.startswith(">"):
            quoted = []
            while i < len(lines) and lines[i].startswith(">"):
                quoted.append(lines[i][1:].strip())
                i += 1
            kind = next((k for k in ("In simple words", "Technical definition", "Added") if quoted[0].startswith(f"**{k}:**")), "Note")
            name = {"In simple words": "Simple", "Technical definition": "Tech", "Added": "Added"}.get(kind, "Note")
            body += [para(inline(q), name) for q in quoted if q]
            body.append(para("", "Gap"))
            in_list = None
            continue
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            body.append(table(rows))
            in_list = None
            continue
        elif line.startswith("**Contents**"):
            # replace the hand-written list with a real Word contents table
            while not lines[i].startswith("---"):
                i += 1
            body.append(para(run("Contents"), "TocTitle"))
            body.append('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                        '<w:r><w:instrText xml:space="preserve"> TOC \\o "1-' + ("2" if "<!--pagebreak-->" in markdown else "1") + '" \\h \\z </w:instrText></w:r>'
                        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
            body.append(NEW_PAGE)
            in_list = None
        elif match := re.match(r"(#{1,4}) (.*)", line):
            level = len(match[1])
            style = "Title" if level == 1 else f"Heading{level - 1}"
            body.append(para(inline(match[2]), style))
            in_list = None
        elif match := re.match(r"(- |\d+\. )(.*)", line):
            kind = "bullet" if match[1] == "- " else "number"
            if kind != in_list and kind == "number":
                ordered_lists += 1
            in_list = kind
            num = 1 if kind == "bullet" else ordered_lists + 1
            body.append(para(inline(match[2]), "ListItem",
                             f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr>'))
        elif line.strip() and line.strip() != "---":
            text = line.rstrip()
            question = re.match(r"\*\*(Interview question|Practice question|Follow-up|FAQ)", text)
            keep = "<w:keepNext/>" if question and "FAQ" not in question[1] or text.endswith(("**", ":")) or re.fullmatch(r"\*Depth \d\*", text) else ""
            body.append(para(inline(text), None, keep))
            in_list = None
        i += 1
    return apply_page_breaks("".join(body)), ordered_lists


def style(style_id, name, ppr="", rpr="", kind="paragraph", extra=""):
    based = '<w:basedOn w:val="Normal"/>' if kind == "paragraph" and style_id != "Normal" else ""
    default = ' w:default="1"' if style_id == "Normal" else ""
    return (f'<w:style w:type="{kind}" w:styleId="{style_id}"{default}><w:name w:val="{name}"/>'
            f"{based}{extra}<w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>")


def font(name):
    return f'<w:rFonts w:ascii="{name}" w:hAnsi="{name}" w:cs="{name}" w:eastAsia="{name}"/>'


def size(points):
    return f'<w:sz w:val="{int(points * 2)}"/>'


def spacing(before, after, line=240):
    return f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="auto"/>'


def box(fill, edge):
    return ("<w:pBdr>"
            + "".join(f'<w:{side} w:val="single" w:sz="{18 if side == "left" else 4}" w:space="4" w:color="{edge}"/>'
                      for side in ("top", "left", "bottom", "right"))
            + f'</w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>')


def heading(n, points, colour, before):
    return style(f"Heading{n}", f"heading {n}",
                 f'<w:keepNext/><w:keepLines/>{spacing(before, 120)}<w:outlineLvl w:val="{n - 1}"/>',
                 f'{font("Calibri")}<w:b/><w:color w:val="{colour}"/>{size(points)}',
                 extra='<w:next w:val="Normal"/>')


def styles():
    # spacing between code blocks comes from the paragraphs around them
    mono = font("Consolas") + size(9.5) + "<w:noProof/>"
    indent = '<w:ind w:left="170" w:right="113"/>'
    return (f"<w:styles {W}>"
            + style("Normal", "Normal", spacing(0, 120, 264), font("Calibri") + size(11))
            + style("Title", "Title", spacing(0, 200), size(22) + '<w:b/><w:color w:val="17365D"/>')
            + heading(1, 16, "17365D", 360) + heading(2, 13, "2E5C8A", 240) + heading(3, 11.5, "2E5C8A", 160)
            + style("Code", "Code", box("F6F8FA", "8EA9C8") + spacing(0, 0) + indent, mono)
            + style("Output", "Output", box("EEF6EC", "7FA876") + spacing(0, 0) + indent, mono)
            + "".join(style(n, n, box(fill, edge) + spacing(0, 0) + indent, size(10.5))
                      for n, fill, edge in [("Simple", "E9F7EE", "22A05A"), ("Tech", "EDF4FF", "3B82F6"),
                                            ("Added", "FFF7E3", "E29A06"), ("Note", "F5F5F5", "9CA3AF")])
            + style("ListItem", "List Item", spacing(0, 60))
            + style("TableText", "Table Text", spacing(30, 30), size(10))
            + style("Gap", "Gap", spacing(0, 0), size(6))
            + style("TocTitle", "Contents Title", spacing(240, 120), "<w:b/>" + size(14))
            + style("TOC1", "toc 1", f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{TEXT_WIDTH}"/></w:tabs>' + spacing(0, 60))
            + style("TOC2", "toc 2", f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{TEXT_WIDTH}"/></w:tabs><w:ind w:left="284"/>' + spacing(0, 20), size(10))
            + style("Footer", "footer", '<w:jc w:val="center"/>', size(9) + '<w:color w:val="6A737D"/>')
            + style("InlineCode", "Inline Code", rpr=font("Consolas") + size(10) + '<w:noProof/><w:shd w:val="clear" w:color="auto" w:fill="EFF1F3"/>', kind="character")
            + '<w:style w:type="table" w:styleId="Grid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders>'
            + "".join(f'<w:{s} w:val="single" w:sz="4" w:color="A6B8CC"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
            + '</w:tblBorders><w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
            + "</w:styles>")


def numbering(ordered_lists):
    def abstract(i, fmt, text):
        return (f'<w:abstractNum w:abstractNumId="{i}"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
                f'<w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/>'
                '<w:pPr><w:ind w:left="567" w:hanging="357"/></w:pPr></w:lvl></w:abstractNum>')
    nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    nums += "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0">'
                    '<w:startOverride w:val="1"/></w:lvlOverride></w:num>'
                    for n in range(2, ordered_lists + 2))
    return f"<w:numbering {W}>{abstract(0, 'bullet', '•')}{abstract(1, 'decimal', '%1.')}{nums}</w:numbering>"


def write_docx(markdown, path, title):
    body, ordered_lists = convert(markdown, Path(path).parent)
    section = ('<w:sectPr><w:footerReference w:type="default" r:id="rId3"/>'
               '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
               'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
    footer = (f"<w:ftr {W}>" + para(run(title + "  |  Page ") +
              '<w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>', "Footer") + "</w:ftr>")
    office = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    types = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Default Extension="png" ContentType="image/png"/>'
             + "".join(f'<Override PartName="/word/{part}.xml" ContentType="{office}.{kind}+xml"/>'
                       for part, kind in [("document", "document.main"), ("styles", "styles"),
                                          ("numbering", "numbering"), ("footer1", "footer")])
             + "</Types>")
    base = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"

    def rels(items, images=()):
        return ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="rId{i}" Type="{base}{kind}" Target="{target}"/>'
                          for i, (kind, target) in enumerate(items, 1))
                + "".join(f'<Relationship Id="img{n}" Type="{base}image" Target="media/{n}.png"/>'
                          for n in range(1, len(images) + 1))
                + "</Relationships>")

    parts = {
        "[Content_Types].xml": types,
        "_rels/.rels": rels([("officeDocument", "word/document.xml")]),
        "word/_rels/document.xml.rels": rels([("styles", "styles.xml"), ("numbering", "numbering.xml"),
                                             ("footer", "footer1.xml")], MEDIA),
        "word/document.xml": f"<w:document {W} {R}><w:body>{body}{section}</w:body></w:document>",
        "word/styles.xml": styles(),
        "word/numbering.xml": numbering(ordered_lists),
        "word/footer1.xml": footer,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, xml in parts.items():
            archive.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + xml)
        for n, image in enumerate(MEDIA, 1):
            archive.write(image, f"word/media/{n}.png")


def finish_in_word(docx, pdf):
    """Fill in the contents table and export the PDF with heading bookmarks."""
    script = f"""
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
try {{
    $doc = $word.Documents.Open('{docx}')
    if ($doc.TablesOfContents.Count) {{ $doc.TablesOfContents.Item(1).Update() }}
    $doc.Save()
    $doc.ExportAsFixedFormat('{pdf}', 17, $false, 0, 0, 1, 1, 0, $true, $true, 1)
    "pages: " + $doc.ComputeStatistics(2)
    $doc.Close($false)
}} finally {{ $word.Quit() }}
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    docx = source.parent / f"{sys.argv[2]}.docx"
    pdf = source.parent / f"{sys.argv[2]}.pdf"
    text = source.read_text(encoding="utf-8")
    write_docx(text, docx, text.split("\n")[0].lstrip("# "))
    finish_in_word(docx, pdf)
    print(docx, pdf, sep="\n")
