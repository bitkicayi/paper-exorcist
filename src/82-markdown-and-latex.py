# ---------------------------------------------------------------------------
# Markdown and LaTeX, from the same paragraphs as the DOCX.

def flat_formula(latex):
    """The formula for a text file, or None when it holds something nobody else knows either."""
    try:
        LatexToWord(latex).convert()
    except (ValueError, IndexError):
        return None
    return tidy_latex(latex)


def numbered_items(paragraphs):
    """(label or None, paragraph, text from the label on) of each."""
    for paragraph in paragraphs:
        label = re.match(r"([^\t]{1,8})\t", paragraph.get("text", ""))
        listed = label and not any(leader == "dot" for *_, leader in paragraph.get("tabs", ())) and (
            label[1] == "•" or ENUMERATOR.fullmatch(label[1])) and "code" not in paragraph
        yield label[1] if listed else None, paragraph, label.end() if listed else 0


def cut_front(paragraph, start, key="styles"):
    """Its text and styles without the first letters."""
    return paragraph["text"][start:], [(max(0, a - start), b - start, style) for a, b, style in paragraph.get(key, ()) if b > start]


def markdown_document(pages, picture):
    """`picture` keeps an image and returns its path."""
    pages, notes = linked_notes(pages)
    # Numbers that start again on the next page need the note's own number as well.
    counted = collections.Counter(sign for sign, _ in notes)
    names = [plain_sign(sign) if sign[0] != STAR and counted[sign] == 1 else f"{len(sign) * 'x' if sign[0] == STAR else plain_sign(sign)}-{number}"
             for number, (sign, _) in enumerate(notes, 1)]
    linked = {}

    def escape(text):
        text = re.sub(r"([\\*$`<|_~])", r"\\\1", text)
        text = re.sub(NOTE_SIGN, lambda sign: f"[^{names[linked[sign[0]]]}]" if sign[0] in linked else sign[0].replace(STAR, r"\*"), text)
        return text.replace("\t", " &emsp; ")

    def formula(latex):
        known = flat_formula(latex)
        # A bare | would end the cell of a table.
        return f"${known.replace('|', chr(92) + 'vert ')}$" if known else f"`{latex}`"

    def inline(text, formulas, styles, signs=MARKDOWN_SIGNS):
        return marked(text, formulas, styles, escape, formula, signs)

    blocks = []
    for paragraphs in pages:
        for zone in (paragraph for paragraph in paragraphs if paragraph.get("zone") == "header"):
            blocks.append(("comment", f"<!-- {heading_title(zone).replace('--', '––')} -->"))
        for label, paragraph, start in numbered_items(paragraph for paragraph in paragraphs if "zone" not in paragraph):
            if "table" in paragraph:
                rows = []
                for row in paragraph["table"]["rows"]:
                    cells = []
                    for cell in row:
                        lines = (inline(text, paragraph["formulas"], styles) for text, styles in zip(cell["texts"], cell["styles"]))
                        cells += ["<br>".join(lines)] + [""] * (cell["span"] - 1)
                    rows.append(f"| {' | '.join(cells)} |")
                rows.insert(1, "|" + " --- |" * len(paragraph["table"]["widths"]))
                blocks.append(("table", "\n".join(rows)))
                continue
            if "pictures" in paragraph:
                blocks.append(("picture", "\n".join("![{}](<{}>)".format(re.sub(r"[\[\]\n]", " ", one["about"]), picture(one["data"]))
                                                   for one in paragraph["pictures"])))
                continue
            if "code" in paragraph:
                fence = "`" * max(3, 1 + max(map(len, re.findall("`+", paragraph["text"])), default=0))
                blocks.append(("code", f"{fence}\n{paragraph['text']}\n{fence}"))
                continue
            text, styles = cut_front(paragraph, start)
            if not text.strip():
                continue
            linked = paragraph.get("notes", {})
            alone = FORMULA_MARKS.fullmatch(text.strip())
            known = alone and flat_formula(paragraph["formulas"][ord(alone.group()) - FORMULA_MARK][2])
            leader = any(kind == "dot" for *_, kind in paragraph["tabs"])
            if paragraph["heading"]:
                content = "#" * paragraph["heading"] + " " + inline(" ".join(text.split("\t")), paragraph["formulas"], styles, HEADING_SIGNS)
            elif label:
                content = ("- " if label == "•" else f"{label if label[-1] in '.)' else label + '.'} ") + inline(text, paragraph["formulas"], styles)
            elif known:
                content = f"$$\n{known}\n$$"
            else:
                content = inline(text, paragraph["formulas"], styles)
                # Not a list, a heading or a quotation, only a line that begins like one.
                content = re.sub(r"^(#|>|[-+](?= )|\d+(?=[.)] ))", lambda sign: (
                    sign[0] + "\\" if sign[0].isdigit() else "\\" + sign[0]), content)
            blocks.append(("item" if label else "line" if leader else "text", content + "  " * leader))
            linked = {}
    for name, (_, paragraph) in zip(names, notes):
        blocks.append(("note", f"[^{name}]: " + inline(paragraph["text"], paragraph["formulas"], paragraph.get("styles", ()))))
    result = ""
    for (before, _), (kind, content) in zip([("", "")] + blocks, blocks):
        # Items of a list and lines of contents stay together.
        result += ("" if not result else "\n" if kind == before and kind in ("item", "line") else "\n\n") + content
    return result + "\n"


LATEX_LANGUAGES = {"tur": "turkish", "eng": "english", "deu": "ngerman", "fra": "french", "spa": "spanish",
                   "ita": "italian", "por": "portuguese", "nld": "dutch"}
LATEX_ESCAPES = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "\t": r"\quad ",
                 "<": r"\textless{}", ">": r"\textgreater{}", "|": r"\textbar{}", "•": r"\textbullet{}", "…": r"\ldots{}",
                 "“": "``", "”": "''", "’": "'", "‘": "`", "–": "--", "—": "---", "\u00a0": "~",
                 **{ch: "\\" + ch for ch in "{}$&#%_"}}
# Signs outside formulas that a text font lacks.
LATEX_SIGNS = {sign: "\\" + name for name, sign in reversed(LATEX_SYMBOLS.items()) if ord(sign[0]) > 0x17f and sign not in LATEX_ESCAPES}


def latex_document(pages, picture, title, ocr_lang, contents):
    pages, notes = linked_notes(pages)
    linked = {}

    def escape(text):
        return "".join(raised(piece) if number % 2 else "".join(
            LATEX_ESCAPES.get(ch) or (f"\\ensuremath{{{LATEX_SIGNS[ch]}}}" if ch in LATEX_SIGNS else ch) for ch in piece)
                       for number, piece in enumerate(re.split(f"({NOTE_SIGN})", XML_FORBIDDEN.sub("", text))))

    def raised(sign):
        if sign not in linked:
            return f"\\textsuperscript{{{plain_sign(sign)}}}"
        paragraph = notes[linked.pop(sign)][1]
        return f"\\printednote{{{plain_sign(sign)}}}{{{inline(paragraph['text'], paragraph['formulas'], paragraph.get('styles', ()), paragraph.get('colors', ()))}}}"

    def formula(latex):
        known = flat_formula(latex)
        return f"${known}$" if known else f"\\texttt{{{escape(latex)}}}"

    signs = {"": ("", ""), "b": (r"\textbf{", "}"), "i": (r"\textit{", "}"), "bi": (r"\textbf{\textit{", "}}")}

    def inline(text, formulas, styles, colors=(), signs=signs):
        cuts = sorted({0, len(text)} | {cut for start, end, _ in [*styles, *colors] for cut in (start, end)})
        spans, looks = [], {}
        for start, end in zip(cuts, cuts[1:]):
            style, ink = (next((value for low, high, value in given if low <= start < high), "") for given in (styles, colors))
            if ink or signs.get(style, ("",))[0]:
                opening, closing = signs.get(style, ("", ""))
                looks[style, ink] = (f"\\textcolor[HTML]{{{ink}}}{{{opening}", closing + "}") if ink else (opening, closing)
                spans.append((start, end, (style, ink)))
        return marked(text, formulas, spans, escape, formula, looks)

    def table(paragraph):
        rows, widths = paragraph["table"]["rows"], paragraph["table"]["widths"]
        share = 0.96 * min(1.0, sum(widths) / DOCX_TEXT_WIDTH) / sum(widths)

        def shape(cell):
            width = share * sum(widths[cell["column"]:cell["column"] + cell["span"]])
            side = {"center": r"\centering", "right": r"\raggedleft"}.get(cell["align"], r"\raggedright")
            # The left side of a cell is the right side of the one before.
            return "|" * (cell["left"] and not cell["column"]) + f">{{{side}\\arraybackslash}}p{{{max(0.02, width - 0.025):.3f}\\linewidth}}" + "|" * cell["right"]

        def rules(cells, edge):
            if all(cell[edge] for cell in cells):
                return r"\hline"
            return "".join(f"\\cline{{{cell['column'] + 1}-{cell['column'] + cell['span']}}}" for cell in cells if cell[edge])

        # What most cells of a column look like goes to the top, the others say so themselves.
        usual = []
        for column in range(len(widths)):
            shapes = collections.Counter(shape(cell) for row in rows for cell in row if cell["column"] == column and cell["span"] == 1)
            usual.append(shapes.most_common(1)[0][0] if shapes else "l")
        lines = [r"\begin{center}\small", "\\begin{tabular}{" + "".join(usual) + "}"]
        for above, row in zip([None, *rows], rows):
            # The rule under one row is the rule above the next.
            lines.append(rules(row, "top") or (rules(above, "bottom") if above else ""))
            cells = []
            for cell in row:
                content = r"\newline ".join(inline(text, paragraph["formulas"], *looks) for text, *looks in zip(cell["texts"], cell["styles"], cell["colors"]))
                plain = cell["span"] == 1 and shape(cell) == usual[cell["column"]]
                cells.append(guarded(content) if plain else f"\\multicolumn{{{cell['span']}}}{{{shape(cell)}}}{{{content}}}")
            lines.append(" & ".join(cells) + r" \\")
        lines.append(rules(rows[-1], "bottom"))
        return "\n".join(line for line in lines + [r"\end{tabular}", r"\end{center}"] if line)

    def guarded(content):
        # After \\\\ and \\item a bracket would open an option.
        return "{}" + content if content.lstrip().startswith("[") else content

    body, listing = [], False
    for number, paragraphs in enumerate(pages):
        heads = [heading_title(paragraph) for paragraph in paragraphs if paragraph.get("zone") == "header"]
        body.append("% " + "-" * 60 + "\n% " + (" ".join(heads) or str(number + 1)))
        for label, paragraph, start in numbered_items(paragraph for paragraph in paragraphs if "zone" not in paragraph):
            if bool(label) != listing:
                body.append(r"\begin{itemize}" if label else r"\end{itemize}")
                listing = bool(label)
            if "table" in paragraph:
                body.append(table(paragraph))
                continue
            if "pictures" in paragraph:
                share = 0.95 / len(paragraph["pictures"])
                body.append("\\begin{center}\n" + "\\quad\n".join(
                    f"\\includegraphics[width={min(share, one['size'][0] / DOCX_TEXT_WIDTH):.3f}\\linewidth]{{{picture(one['data'])}}}"
                    for one in paragraph["pictures"]) + "\n\\end{center}")
                continue
            if "code" in paragraph:
                # Lines that begin at the margin, whatever stands in them.
                shown = XML_FORBIDDEN.sub("", paragraph["text"]).replace(r"\end{verbatim}", r"\end {verbatim}")
                body.append(f"{{\\small\n\\begin{{verbatim}}\n{shown}\n\\end{{verbatim}}\n}}")
                continue
            text, styles = cut_front(paragraph, start)
            colors = cut_front(paragraph, start, "colors")[1]
            linked = dict(paragraph.get("notes", {}))
            if not text.strip():
                continue
            alone = FORMULA_MARKS.fullmatch(text.strip())
            known = alone and flat_formula(paragraph["formulas"][ord(alone.group()) - FORMULA_MARK][2])
            if paragraph["heading"]:
                command = ("section", "subsection", "subsubsection")[paragraph["heading"] - 1]
                body.append(f"\\{command}{{\\texorpdfstring{{{inline(' '.join(text.split(chr(9))), paragraph['formulas'], styles, colors, {'': ('', '')})}}}"
                            f"{{{escape(heading_title(paragraph))}}}}}")
            elif label:
                body.append(r"\item" + ("" if label == "•" else f"[{escape(label)}]") + " " + guarded(inline(text, paragraph["formulas"], styles, colors)))
            elif known:
                body.append(f"\\[\n{known}\n\\]")
            elif any(leader == "dot" for *_, leader in paragraph["tabs"]):
                title_part, _, last = text.rpartition("\t")
                body.append(rf"\noindent {inline(title_part, paragraph['formulas'], styles, colors)}\dotfill {escape(last)}\par")
            else:
                content = inline(text, paragraph["formulas"], styles, colors)
                body.append(f"\\begin{{center}}\n{content}\n\\end{{center}}" if paragraph["align"] == "center" else content)
    if listing:
        body.append(r"\end{itemize}")
    languages = [LATEX_LANGUAGES[name] for name in ocr_lang.split("+")[::-1] if name in LATEX_LANGUAGES]
    head = [r"\documentclass[11pt,a4paper]{article}", r"\usepackage[T1]{fontenc}", r"\usepackage[utf8]{inputenc}",
            # Turkish babel turns = and ! into commands, which breaks other packages.
            f"\\usepackage[{','.join(languages)},shorthands=off]{{babel}}" if languages else "",
            r"\usepackage{amsmath,amssymb,mathtools,graphicx,array,xcolor}", r"\usepackage[margin=2cm]{geometry}", r"\usepackage[hidelinks]{hyperref}",
            # A footnote with the sign it has in the book.
            r"\newcommand{\printednote}[2]{\begingroup\renewcommand{\thefootnote}{#1}\footnote[1]{#2}\endgroup}" if notes else "",
            # The headings bring their own numbers.
            r"\setcounter{secnumdepth}{0}", f"\\title{{{escape(title)}}}", r"\begin{document}"]
    if contents:
        head += [r"\tableofcontents", r"\clearpage"]
    return "\n".join(line for line in head if line) + "\n\n" + "\n\n".join(body) + "\n\n\\end{document}\n"
