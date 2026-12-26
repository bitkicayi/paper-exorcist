def docx_table(paragraph, page_break=False, section=""):
    table, side = paragraph["table"], paragraph["align"]
    # Word wants a paragraph between two tables and at the end; a hairline will do.
    hairline = '<w:p><w:pPr>{}<w:spacing w:before="{}" w:line="20" w:lineRule="exact"/>{}</w:pPr></w:p>'
    rows = []
    for number, cells in enumerate(table["rows"]):
        row = []
        for cell in cells:
            below = next((other for other in table["rows"][number + 1] if other["column"] == cell["column"]),
                         None) if number + 1 < len(table["rows"]) else None
            borders = "".join(f'<w:{edge} w:val="{"single" if cell[edge] else "nil"}" w:sz="4" w:space="0" w:color="auto"/>'
                              for edge in ("top", "left", "bottom", "right"))
            merge = "<w:vMerge/>" if cell["merged"] else '<w:vMerge w:val="restart"/>' if below and below["merged"] else ""
            width = sum(table["widths"][cell["column"]:cell["column"] + cell["span"]])
            content = "".join(docx_paragraph({"text": text, "styles": spans, "colors": inks, **({"tight": paragraph["tight"]} if "tight" in paragraph else {}), "heading": 0, "formulas": paragraph["formulas"], "tabs": [],
                                              "align": cell["align"], "left": 0, "first": 0, "before": 0})
                              for text, spans, inks in zip(cell["texts"], cell["styles"], cell["colors"]))
            row.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>'
                       + (f'<w:gridSpan w:val="{cell["span"]}"/>' if cell["span"] > 1 else "")
                       + f'{merge}<w:tcBorders>{borders}</w:tcBorders></w:tcPr>{content or "<w:p/>"}</w:tc>')
        rows.append(f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(row)}</w:tr>')
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in table["widths"])
    place = '<w:jc w:val="center"/>' if side == "center" else f'<w:tblInd w:w="{paragraph["left"]}" w:type="dxa"/>'
    return (hairline.format("<w:pageBreakBefore/>" if page_break else "", round(20 * paragraph["before"] * paragraph.get("tight", TIGHTER[0])[1]), "")
            + f'<w:tbl><w:tblPr><w:tblW w:w="{sum(table["widths"])}" w:type="dxa"/>{place}<w:tblLayout w:type="fixed"/>'
            f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(rows)}</w:tbl>' + hairline.format("", 0, section))


# Size, space above and below of the three headings, in points.
HEADING_LOOKS = {1: (18, 12, 6), 2: (14, 12, 4), 3: (12, 8, 3)}
# How a page that would spill over is tightened, step by step: line spacing (240 is
# single), what is left of the room between paragraphs, and the letters in points.
TIGHTER = ((276, 1.0, 11), (258, 0.7, 11), (240, 0.6, 11), (240, 0.45, 10.5), (240, 0.4, 10), (240, 0.35, 9.5), (240, 0.3, 9))
# Points of text between the margins, less a line's worth of doubt: Word and LibreOffice
# do not break every line alike.
DOCX_ROOM = (DOCX_PAGE[1] - 2 * DOCX_MARGIN) / 20 - 12


def formula_room(latex, size):
    """About how wide and tall an equation gets, in points."""
    rows = 1 + max([part.count("\\\\") for part in re.findall(r"\\begin.*?\\end", latex)], default=0)
    tall = 2.1 if "frac" in latex else 2.4 if re.search(r"\\(?:sum|prod|bigcup|bigcap)|binom", latex) else 1.0
    # The longer half of a fraction is what counts.
    simple = re.compile(r"\\frac *\{([^{}]*)\} *\{([^{}]*)\}")
    latex = tidy_latex(latex)
    while simple.search(latex):
        latex = simple.sub(lambda parts: max(parts.groups(), key=len), latex)
    signs = len(re.findall(r"\\(?:in|notin|cap|cup|wedge|vee|lor|land|to|mid|cdot|subseteq|approx|leq?|geq?|neq)\b|[=<>+]", latex))
    plain = re.sub(r"\\[A-Za-z]+|[{}^_\\ ]", "", latex)
    return pdfmetrics.stringWidth(plain, "Times-Italic", size) + signs * 0.8 * size, max(tall, 1.25 * rows if rows > 1 else 1) * 1.2 * size


def text_height(paragraph, width, tight):
    """The height of a paragraph's lines, in points."""
    line, _, size = tight
    heading = paragraph["heading"]
    size = HEADING_LOOKS[heading][0] if heading else size
    font = "Times-Bold" if heading else "Times-Roman"
    single = 1.15 * size * line / 240
    formulas = paragraph["formulas"]
    lines, across = [single], paragraph["first"] / 20
    for word in re.findall(r"\t|[^\s]+", paragraph["text"]):
        if word == "\t":
            across += 2 * size
            continue
        wide, tall = 0, single
        for piece in FORMULA_MARKS.split(word):
            number = ord(piece) - FORMULA_MARK if len(piece) == 1 else -1
            if 0 <= number < len(formulas):
                more, high = formula_room(formulas[number][2], size)
                wide, tall = wide + more, max(tall, 1.15 * single if high < 1.5 * size else high * line / 240)
            elif piece:
                plain = "".join(ch for ch in unicodedata.normalize("NFD", piece.replace("ı", "i")) if ord(ch) < 0x250)
                wide += pdfmetrics.stringWidth(plain, font, size)
        if across + wide > width and across > 0:
            lines.append(single)
            across = 0
            while wide > width:  # equations break in the middle
                lines.append(tall)
                wide -= width
        lines[-1] = max(lines[-1], tall)
        across += wide + size / 4
    return sum(lines)


def page_height(paragraphs, tight=TIGHTER[0]):
    """About how much of a page these paragraphs fill, in points."""
    total = 0
    for paragraph in paragraphs:
        if "zone" in paragraph:
            continue
        total += paragraph["before"] * tight[1]
        if "table" in paragraph:
            widths = paragraph["table"]["widths"]
            total += 2
            for row in paragraph["table"]["rows"]:
                total += max(sum(text_height({"text": text, "heading": 0, "formulas": paragraph["formulas"], "first": 0},
                                             sum(widths[cell["column"]:cell["column"] + cell["span"]]) / 20 - 11, tight)
                                 for text in cell["texts"] or [""]) for cell in row) + 0.5
        elif "code" in paragraph:
            total += 1.14 * code_size(paragraph["text"], tight[2]) * (1 + paragraph["text"].count("\n")) + 6 * tight[1] + 9
        elif "pictures" in paragraph:
            total += max(picture["size"][1] for picture in paragraph["pictures"]) / 20 + 3
        else:
            if paragraph["heading"]:
                _, above, below = HEADING_LOOKS[paragraph["heading"]]
                total += (above * (not paragraph["before"]) + below) * tight[1]
            total += text_height(paragraph, (DOCX_TEXT_WIDTH - paragraph["left"]) / 20, tight)
    return total


def fitted(paragraphs):
    """The page, tightened just enough to stay one page. What is far too long stays as it is."""
    for tight in TIGHTER:
        if page_height(paragraphs, tight) <= DOCX_ROOM:
            return [dict(paragraph, tight=tight) for paragraph in paragraphs] if tight != TIGHTER[0] else paragraphs
    return paragraphs


def docx_contents(entries, page_break=False, section=""):
    """Word's own table of contents, filled in, so that it works before anybody updates it.
    No page numbers: how many pages a photo fills is for Word to know."""
    def field(kind, inside=""):
        return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>{inside}'

    lines = []
    for number, (level, title) in enumerate(entries, 1):
        opening = field("begin", r'<w:r><w:instrText xml:space="preserve"> TOC \o "1-3" \n \h \z \u </w:instrText></w:r>'
                        + field("separate")) if number == 1 else ""
        lines.append(f'<w:p><w:pPr><w:pStyle w:val="TOC{level}"/></w:pPr>{opening}<w:hyperlink w:anchor="_Toc{number}" w:history="1">'
                     f'<w:r><w:t xml:space="preserve">{xml_escape(XML_FORBIDDEN.sub("", title))}</w:t></w:r></w:hyperlink></w:p>')
    return ('<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/><w:docPartUnique/></w:docPartObj></w:sdtPr>'
            f'<w:sdtContent><w:p><w:pPr><w:pStyle w:val="TOCHeading"/></w:pPr><w:r><w:t>{xml_escape(say("Contents"))}</w:t></w:r></w:p>'
            f'{"".join(lines)}<w:p>{field("end")}</w:p></w:sdtContent></w:sdt>' + (f"<w:p><w:pPr>{section}</w:pPr></w:p>" if section else ""))


def heading_title(paragraph):
    return " ".join(plain_text(paragraph["text"], paragraph["formulas"]).split())


def code_size(text, size):
    """The size of letters at which the longest line of code still fits, in half points down to 6."""
    longest = max(map(len, text.split("\n")), default=1)
    # Every letter of Courier New is 0.6 of its size wide.
    return max(6, min(size - 1, math.floor(2 * (DOCX_TEXT_WIDTH / 20 - 8) / (0.6 * max(1, longest))) / 2))


def docx_code(paragraph, page_break=False, section=""):
    _, room, size = paragraph.get("tight", TIGHTER[0])
    text = XML_FORBIDDEN.sub("", paragraph["text"])
    lines = "<w:br/>".join(f'<w:t xml:space="preserve">{xml_escape(line)}</w:t>' for line in text.split("\n"))
    edges = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="4" w:color="A0A0A0"/>' for side in ("top", "left", "bottom", "right"))
    return (f'<w:p><w:pPr>{"<w:pageBreakBefore/>" * page_break}<w:pBdr>{edges}</w:pBdr>'
            f'<w:spacing w:before="{round(20 * paragraph["before"] * room)}" w:after="{round(120 * room)}" w:line="240" w:lineRule="auto"/>'
            f'<w:ind w:left="80" w:right="80"/><w:jc w:val="left"/>{section}</w:pPr><w:r><w:rPr>'
            '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/><w:noProof/>'
            f'<w:sz w:val="{round(2 * code_size(text, size))}"/></w:rPr>{lines}</w:r></w:p>')


def docx_paragraph(paragraph, page_break=False, section=""):
    if "contents" in paragraph:
        return docx_contents(paragraph["contents"], page_break, section)
    if "table" in paragraph:
        return docx_table(paragraph, page_break, section)
    if "code" in paragraph:
        return docx_code(paragraph, page_break, section)
    properties = []
    if paragraph["heading"]:
        properties.append(f'<w:pStyle w:val="Heading{paragraph["heading"]}"/>')
    if page_break:
        properties.append("<w:pageBreakBefore/>")
    if paragraph["tabs"]:
        stops = "".join(f'<w:tab w:val="{kind}"' + (f' w:leader="{leader}"' if leader else "")
                        + f' w:pos="{position}"/>' for kind, position, leader in paragraph["tabs"])
        properties.append(f"<w:tabs>{stops}</w:tabs>")
    line, room, size = paragraph.get("tight", TIGHTER[0])
    tight = "tight" in paragraph
    if paragraph["before"] or tight:
        above, below = paragraph["before"], 0
        if paragraph["heading"]:
            _, usual, below = HEADING_LOOKS[paragraph["heading"]]
            above = above or usual
        properties.append(f'<w:spacing w:before="{round(20 * above * room)}"'
                          + (f' w:after="{round(20 * below * room)}" w:line="{line}" w:lineRule="auto"' if tight else "") + "/>")
    small = f'<w:sz w:val="{round(2 * size)}"/>' if size != DOCX_FONT_PT and not paragraph["heading"] else ""
    if paragraph["left"] or paragraph["first"]:
        first = paragraph["first"]
        extra = f' w:hanging="{-first}"' if first < 0 else f' w:firstLine="{first}"' if first else ""
        properties.append(f'<w:ind w:left="{paragraph["left"]}"{extra}/>')
    if paragraph["align"]:
        properties.append(f'<w:jc w:val="{paragraph["align"]}"/>')
    runs = []
    for picture in paragraph.get("pictures", ()):
        if runs:
            runs.append('<w:r><w:t xml:space="preserve">   </w:t></w:r>')
        extent = 'cx="{}" cy="{}"'.format(*(635 * side for side in picture["size"]))
        number, about = picture["number"], xml_escape(XML_FORBIDDEN.sub("", picture["about"]), {'"': "&quot;"})
        runs.append(
            f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent {extent}/>'
            f'<wp:docPr id="{number}" name="Figure {number}" descr="{about}"/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{number}" name="Figure {number}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="picture{number}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext {extent}/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r>')
    cuts = {cut for key in ("styles", "colors") for start, end, _ in paragraph.get(key, ()) for cut in (start, end)}
    end = 0
    # LibreOffice may go on with raised letters after a sign of the book's own.
    linked, lowered = dict(paragraph.get("notes", {})), ""
    for piece in re.split(f"([\t\ue000-\uf8ff]|{NOTE_SIGN})", paragraph["text"]):
        start, end = end, end + len(piece)
        if piece == "\t":
            runs.append("<w:r><w:tab/></w:r>")
        elif FORMULA_MARKS.fullmatch(piece) and ord(piece) - FORMULA_MARK < len(paragraph["formulas"]):
            _, alone, latex, confidence = paragraph["formulas"][ord(piece) - FORMULA_MARK]
            equation = formula_xml(latex, confidence, small)
            if alone and paragraph["text"] == piece and equation.startswith("<m:"):
                side = paragraph["align"] or "left"
                equation = f'<m:oMathPara><m:oMathParaPr><m:jc m:val="{side}"/></m:oMathParaPr>{equation}</m:oMathPara>'
            runs.append(equation)
        elif piece in linked or piece.startswith(STAR) or piece and piece == paragraph.get("note"):
            counted, sign = piece in paragraph.get("counted", ()), note_mark(piece)
            if piece in linked:
                custom = "" if counted else 'w:customMarkFollows="1" '
                lowered = "" if counted else '<w:vertAlign w:val="baseline"/>'
                sign = f'<w:footnoteReference {custom}w:id="{linked.pop(piece) + 1}"/>' + ("" if counted else sign)
            elif counted:
                sign = "<w:footnoteRef/>"
            runs.append(f'<w:r><w:rPr>{small}<w:vertAlign w:val="superscript"/></w:rPr>{sign}</w:r>')
        elif piece:
            stops = sorted({start, end} | {cut for cut in cuts if start < cut < end})
            for left, right in zip(stops, stops[1:]):
                style = next((style for low, high, style in paragraph.get("styles", ()) if low <= left < high), "")
                # A heading is bold as it is.
                marks = "".join(f"<w:{kind}/>" for kind in style if kind != "b" or not paragraph["heading"])
                ink = next((ink for low, high, ink in paragraph.get("colors", ()) if low <= left < high), "")
                marks += (f'<w:color w:val="{ink}"/>' if ink else "") + small + lowered
                words = xml_escape(XML_FORBIDDEN.sub("", paragraph["text"][left:right]))
                runs.append("<w:r>" + (f"<w:rPr>{marks}</w:rPr>" if marks else "")
                            + f'<w:t xml:space="preserve">{words}</w:t></w:r>')
    properties.append(section)
    if "bookmark" in paragraph:
        number = paragraph["bookmark"]
        runs = [f'<w:bookmarkStart w:id="{number}" w:name="_Toc{number}"/>', *runs, f'<w:bookmarkEnd w:id="{number}"/>']
    return f"<w:p><w:pPr>{''.join(properties)}</w:pPr>{''.join(runs)}</w:p>"


def note_mark(sign):
    """A footnote sign that Word does not count itself. As text, LibreOffice shows it twice."""
    return "".join(f'<w:sym w:font="Symbol" w:char="F0{ord(ch):02X}"/>' for ch in plain_sign(sign))


def counted_notes(notes):
    """The signs among those of the notes that come out right when Word counts them, and the first number."""
    numbers = [int(sign.translate(LOWERED)) for sign, _ in notes if sign[0] != STAR]
    # Where a note is missing or a chapter begins with 1 again, the book's own numbers are safer.
    counts = numbers and numbers == list(range(numbers[0], numbers[0] + len(numbers)))
    return ({sign for sign, _ in notes if sign[0] != STAR}, numbers[0]) if counts else (set(), 1)


def shifted(paragraph, front, **changes):
    """The paragraph with more text in front."""
    spans = {key: [(start + len(front), end + len(front), value) for start, end, value in paragraph.get(key, ())] for key in ("styles", "colors")}
    return dict(paragraph, text=front + paragraph["text"], **spans, **changes)


def picture_kind(data):
    return "jpeg" if data[:2] == b"\xff\xd8" else "png"


def docx_bytes(pages, title, ocr_lang, contents=False):
    """A minimal Word document: one page per photo, Normal text and three heading levels."""
    pages, notes = linked_notes([fitted(paragraphs) for paragraphs in pages])
    counted, first_note = counted_notes(notes)
    for paragraph in (paragraph for paragraphs in pages for paragraph in paragraphs if "notes" in paragraph):
        paragraph["counted"] = counted
    headings = [paragraph for paragraphs in pages for paragraph in paragraphs if paragraph["heading"] and heading_title(paragraph)]
    if contents and headings:
        for number, paragraph in enumerate(headings, 1):
            paragraph["bookmark"] = number
        pages = [[{"contents": [(paragraph["heading"], heading_title(paragraph)) for paragraph in headings]}], *pages]
    namespace = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
                 ' xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
                 ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
                 ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
                 ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
                 ' xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    body, zones, media = [], {}, {}
    for picture in (picture for paragraphs in pages for paragraph in paragraphs
                    for picture in paragraph.get("pictures", ())):
        picture["number"] = len(media) + 1
        media[f"picture{picture['number']}"] = (picture_kind(picture["data"]), picture["data"])
    # Running heads differ from page to page, which in Word takes a section per page.
    sections = any("zone" in paragraph for paragraphs in pages for paragraph in paragraphs)

    def section(index):
        references = []
        for zone, tag in (("header", "hdr"), ("footer", "ftr")) if sections else ():
            content = "".join(docx_paragraph(paragraph) for paragraph in pages[index] if paragraph.get("zone") == zone)
            # An empty one too: without its own, a section repeats the one before.
            zones[f"{zone}{index + 1}"] = f"{head}<w:{tag} {namespace}>{content or '<w:p/>'}</w:{tag}>"
            references.append(f'<w:{zone}Reference w:type="default" r:id="{zone}{index + 1}"/>')
        start = f'<w:footnotePr><w:numStart w:val="{first_note}"/></w:footnotePr>' if first_note > 1 and index == 0 else ""
        return (f'<w:sectPr>{"".join(references)}{start}<w:pgSz w:w="{DOCX_PAGE[0]}" w:h="{DOCX_PAGE[1]}"/>'
                f'<w:pgMar w:top="{DOCX_MARGIN}" w:right="{DOCX_MARGIN}" w:bottom="{DOCX_MARGIN}"'
                f' w:left="{DOCX_MARGIN}" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>')

    for index, paragraphs in enumerate(pages):
        # Each photo starts a page; a photo without text still gets its empty page.
        paragraphs = [paragraph for paragraph in paragraphs if "zone" not in paragraph] or [
            {"text": "", "heading": 0, "align": None, "left": 0, "first": 0, "before": 0, "tabs": [], "formulas": ()}]
        for number, paragraph in enumerate(paragraphs):
            ends = sections and number == len(paragraphs) - 1 and index < len(pages) - 1
            body.append(docx_paragraph(paragraph, page_break=index > 0 and number == 0 and not sections,
                                       section=section(index) if ends else ""))
    if notes:
        lines = "".join(f'<w:footnote w:type="{kind}" w:id="{number}"><w:p><w:r><w:{kind}/></w:r></w:p></w:footnote>'
                        for number, kind in ((-1, "separator"), (0, "continuationSeparator")))
        lines += "".join(f'<w:footnote w:id="{number}">' + docx_paragraph(shifted(paragraph, sign + " ", note=sign, counted=counted, tight=(240, 1.0, 9))) + "</w:footnote>"
                         for number, (sign, paragraph) in enumerate(notes, 1))
        zones["footnotes"] = f"{head}<w:footnotes {namespace}>{lines}</w:footnotes>"
    document = (f"{head}<w:document {namespace}><w:body>{''.join(body)}"
                f"{section(len(pages) - 1)}</w:body></w:document>")
    language = DOCX_LANGUAGES.get(ocr_lang.split("+")[0])
    styles = (f"{head}<w:styles {namespace}><w:docDefaults><w:rPrDefault><w:rPr>"
              '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
              f'<w:sz w:val="{2 * DOCX_FONT_PT}"/>'
              + (f'<w:lang w:val="{language}"/>' if language else "")
              + '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
              '<w:spacing w:after="0" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
              '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
              '<w:name w:val="Normal"/><w:qFormat/></w:style>'
              + "".join(f'<w:style w:type="paragraph" w:styleId="Heading{level}">'
                        f'<w:name w:val="heading {level}"/><w:basedOn w:val="Normal"/>'
                        '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/>'
                        f'<w:spacing w:before="{before}" w:after="{after}"/>'
                        f'<w:outlineLvl w:val="{level - 1}"/></w:pPr>'
                        f'<w:rPr><w:b/><w:sz w:val="{size}"/></w:rPr></w:style>'
                        for level, size, before, after in ((level, 2 * size, 20 * above, 20 * below)
                                                           for level, (size, above, below) in HEADING_LOOKS.items()))
              # The title of the contents is no heading, or it would list itself.
              + '<w:style w:type="paragraph" w:styleId="TOCHeading"><w:name w:val="TOC Heading"/><w:basedOn w:val="Normal"/>'
              '<w:pPr><w:spacing w:after="160"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>'
              + "".join(f'<w:style w:type="paragraph" w:styleId="TOC{level}"><w:name w:val="toc {level}"/><w:basedOn w:val="Normal"/>'
                        f'<w:next w:val="Normal"/><w:pPr><w:spacing w:after="40"/><w:ind w:left="{(level - 1) * 280}"/></w:pPr></w:style>'
                        for level in (1, 2, 3))
              + "</w:styles>")
    package = "http://schemas.openxmlformats.org/package/2006"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    wordml = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    parts = {
        "[Content_Types].xml":
            f'{head}<Types xmlns="{package}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
            f'<Override PartName="/word/document.xml" ContentType="{wordml}.document.main+xml"/>'
            f'<Override PartName="/word/styles.xml" ContentType="{wordml}.styles+xml"/>'
            + "".join(f'<Override PartName="/word/{name}.xml" ContentType="{wordml}.{name.rstrip("0123456789")}+xml"/>'
                      for name in zones) +
            '<Override PartName="/docProps/core.xml"'
            ' ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels":
            f'{head}<Relationships xmlns="{package}/relationships">'
            f'<Relationship Id="rId1" Type="{office}/officeDocument" Target="word/document.xml"/>'
            f'<Relationship Id="rId2" Type="{package}/relationships/metadata/core-properties"'
            ' Target="docProps/core.xml"/></Relationships>',
        "word/_rels/document.xml.rels":
            f'{head}<Relationships xmlns="{package}/relationships">'
            f'<Relationship Id="rId1" Type="{office}/styles" Target="styles.xml"/>'
            + "".join(f'<Relationship Id="{name}" Type="{office}/{name.rstrip("0123456789")}" Target="{name}.xml"/>'
                      for name in zones)
            + "".join(f'<Relationship Id="{name}" Type="{office}/image" Target="media/{name}.{kind}"/>'
                      for name, (kind, _) in media.items()) + "</Relationships>",
        "word/document.xml": document,
        "word/styles.xml": styles,
        **{f"word/{name}.xml": content for name, content in zones.items()},
        **{f"word/media/{name}.{kind}": data for name, (kind, data) in media.items()},
        "docProps/core.xml":
            f'{head}<cp:coreProperties xmlns:cp="{package}/metadata/core-properties"'
            ' xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{xml_escape(XML_FORBIDDEN.sub('', title))}</dc:title>"
            f"<dc:creator>paper-exorcist {VERSION}</dc:creator></cp:coreProperties>",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            # A fixed date: the same photos give the same file.
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data if isinstance(data, bytes) else data.encode("utf-8"))
    return buffer.getvalue()
