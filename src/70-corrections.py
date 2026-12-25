# ---------------------------------------------------------------------------
# Paragraphs as text that a person can edit, and back: # for headings, ** for bold,
# * for italic, $ around formulas. Corrections are kept in this form.

def tidy_latex(latex):
    r"""'\\frac { 1 } { 1 8 }' as people write it: '\\frac{1}{18}'."""
    result = ""
    for token in latex.split():
        # Only a command needs a space, to keep it apart from a letter.
        result += " " * bool(re.search(r"\\[A-Za-z]+$", result) and token[0].isalpha()) + token
    return result


def marked(text, formulas, styles, escape, formula, signs):
    """Text with its bold and italic between `signs`, its formulas by `formula`, the rest by `escape`."""
    opening, closing = {}, {}
    for start, end, style in styles:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if style in signs and start < end:
            opening[start], closing[end] = signs[style]
    result, plain = [], 0
    for place in range(len(text) + 1):
        number = ord(text[place]) - FORMULA_MARK if place < len(text) else -1
        special = 0 <= number < len(formulas)
        if special or place in opening or place in closing or place == len(text):
            result += [escape(text[plain:place]), closing.get(place, ""), opening.get(place, "")]
            plain = place
        if special:
            result.append(formula(formulas[number][2]))
            plain = place + 1
    return "".join(result)


MARKDOWN_SIGNS = {"b": ("**", "**"), "i": ("*", "*"), "bi": ("***", "***")}
# Bold is what headings are anyway.
HEADING_SIGNS = {"i": ("*", "*"), "bi": ("*", "*")}


def written(text, formulas, styles=(), heading=0):
    """A paragraph or a table cell as editable text."""
    result = marked(text, formulas, styles, lambda plain: re.sub(r"([\\*$])", r"\\\1", plain),
                    lambda latex: f"${tidy_latex(latex)}$", HEADING_SIGNS if heading else MARKDOWN_SIGNS)
    if text.startswith("#"):
        result = result.replace("#", "\\#", 1)
    return "#" * heading + " " * bool(heading) + result


def unwritten(source, formulas):
    """What `written` made: (text, formulas, styles, heading). New formulas join the list."""
    formulas = list(formulas)
    heading = re.match(r"(#{1,3}) +", source)
    source = source[heading.end():] if heading else source
    text, styles, opened = "", [], {}
    # A lone star or dollar is just that.
    for piece in re.findall(r"\\[\\*$#]|\$[^$\n]+\$|\*{1,3}|.", source, re.DOTALL):
        if len(piece) > 2 and piece[0] == piece[-1] == "$":
            latex = piece[1:-1].strip()
            number = next((i for i, formula in enumerate(formulas) if tidy_latex(formula[2]) == tidy_latex(latex)), len(formulas))
            if number == len(formulas):
                formulas.append(((0, 0, 0, 0), True, latex, 1.0))
            text += chr(FORMULA_MARK + number)
        elif set(piece) == {"*"}:
            style = ("i", "b", "bi")[len(piece) - 1]
            if style in opened:
                styles.append((opened.pop(style), len(text), style))
            else:
                opened[style] = len(text)
        else:
            text += piece[1] if len(piece) == 2 else piece
    # Never closed: stars that belong to the text.
    for style, place in sorted(opened.items(), key=lambda item: -item[1]):
        stars = "*" * {"i": 1, "b": 2, "bi": 3}[style]
        text = text[:place] + stars + text[place:]
        styles = [tuple(side + len(stars) * (side >= place) for side in span[:2]) + span[2:] for span in styles]
    return text, formulas, sorted(styles), len(heading[1]) if heading else 0


def moved_spans(old, new, spans):
    """The spans of the old text in the new one: a corrected word keeps its color."""
    if not spans or old == new:
        return list(spans)
    steps = difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()

    def moved(place, last):
        # What was put in between belongs to neither side.
        for _, a, b, c, d in steps:
            if a < place <= b if last else a <= place < b:
                return d if place == b else c + min(place - a, d - c)
        return len(new)

    places = [(moved(start, False), moved(end, True), value) for start, end, value in spans]
    return [(start, end, value) for start, end, value in places if start < end]


def kept_marks(old, new, marks):
    """The marks of the old text on the words that are still the same in the new one."""
    before, after = ([match.span() for match in re.finditer(r"\S+", text)] for text in (old, new))
    same = difflib.SequenceMatcher(None, [old[a:b] for a, b in before], [new[a:b] for a, b in after], autojunk=False)
    moved = {before[a + i]: after[b + i][0] for a, b, length in same.get_matching_blocks() for i in range(length)}
    result = []
    for start, end, value in marks:
        for low, high in moved:
            a, b = max(start, low), min(end, high)
            if a < b and re.search(r"\w", old[a:b]):
                result.append((a - low + moved[low, high], b - low + moved[low, high], value))
    return sorted(result)


def marks_by_line(old, lines, marks):
    """The same for a text that a person may have cut into several lines."""
    left, start, result = kept_marks(old, "\n".join(lines), marks), 0, []
    for line in lines:
        result.append([(a - start, b - start, value) for a, b, value in left if start <= a < start + len(line)])
        start += len(line) + 1
    return result


def settled_formulas(text, formulas):
    """Text and formulas after a person said that they are right."""
    for number in {ord(ch) - FORMULA_MARK for ch in text}:
        if 0 <= number < len(formulas) and formulas[number][3] < 1:
            text = text.replace(chr(FORMULA_MARK + number), chr(FORMULA_MARK + len(formulas)))
            formulas = [*formulas, (*formulas[number][:3], 1.0)]
    return text, formulas


def is_right(fix):
    """Whether a person looked at all of it, and not only at the word they changed."""
    return fix.get("right", False) or fix["now"] == fix["was"]


def corrected(paragraphs, fixes):
    """The paragraphs with a person's corrections, and the corrections that found no place.

    A correction knows what it corrects by its text. Should a later reading differ a
    little, the most similar paragraph gets it. Each paragraph and cell learns its
    "source", and "fixed" when a person has seen it. A correction with an "order" says
    how the paragraphs, tables and pictures follow each other, one with "steps" which rows
    and columns of a table came and went. The cells of new ones have places below zero.
    What was doubtful stays so until the word is another one, or the fix says "right".
    """
    orders, shapes = [fix for fix in fixes if "order" in fix], [fix for fix in fixes if "steps" in fix]
    fresh = {fix["place"]: fix for fix in fixes if "was" in fix and fix["place"] < 0}
    fixes = [fix for fix in fixes if "was" in fix and fix["place"] >= 0]
    spots, blank = [], []
    for number, paragraph in enumerate(paragraphs):
        if "table" in paragraph:
            for row in paragraph["table"]["rows"]:
                for cell in row:
                    spots += [(number, cell, i, written(text, paragraph["formulas"], spans))
                              for i, (text, spans) in enumerate(zip(cell["texts"], cell["styles"]))]
                    if not cell["texts"] and not cell["merged"]:
                        blank.append((number, cell, 0, ""))
        elif "pictures" in paragraph:
            spots += [(number, picture, i, "![]") for i, picture in enumerate(paragraph["pictures"])]
        else:
            spots.append((number, None, 0, paragraph["text"] if "code" in paragraph else written(paragraph["text"], paragraph["formulas"], paragraph["styles"], paragraph["heading"])))
    # Empty cells can be filled. They come last, so that they move no other place.
    spots += blank
    # What each paragraph, table or picture is known by when it moves.
    keys = {}
    for place, (number, _, _, source) in enumerate(spots):
        if "zone" not in paragraphs[number] and (source or number not in keys):
            place, known = keys.get(number, (place, ""))
            keys[number] = place, f"{known}\t{source}" if known else source
    chosen, lost = {}, []
    for exact in (True, False):
        rest, lost = (fixes if exact else lost), []
        for fix in rest:
            free = [i for i in range(len(spots)) if i not in chosen]
            if exact:
                same = [i for i in free if spots[i][3] == fix["was"]]
                place = min(same, key=lambda i: abs(i - fix["place"]), default=None)
            else:
                alike = [(difflib.SequenceMatcher(None, fix["was"], spots[i][3], autojunk=False).ratio(), -abs(i - fix["place"]), i)
                         for i in free if len(fix["was"]) >= 12]
                place = max(alike)[2] if alike and max(alike)[0] > 0.8 else None
            if place is None:
                lost.append(fix)
            else:
                chosen[place] = fix
    result = {number: [paragraph] for number, paragraph in enumerate(paragraphs)}
    # From the end, so that a line added to a cell moves none still to come.
    for place in reversed(range(len(spots))):
        number, cell, i, source = spots[place]
        fix = chosen.get(place)
        now, right = (fix["now"], is_right(fix)) if fix else (None, False)
        lines = [line for line in now.split("\n") if line.strip()] if now is not None else ()
        if cell is not None and "data" in cell:
            cell["spot"] = (place, source, now)
            continue
        if cell is not None:
            table = result[number][0]
            empty = not cell["texts"]
            if right:
                cell.setdefault("settled", set()).add(place)
            cell.setdefault("spots", []).insert(0, (place, source, now, len(lines) if now is not None else int(not empty), None if empty else cell["boxes"][i]))
            if now is not None:
                parts, before, inks = [], "" if empty else cell["texts"][i], () if empty else cell["colors"][i]
                for line in lines:
                    text, table["formulas"], styles, _ = unwritten(line, table["formulas"])
                    if right:
                        text, table["formulas"] = settled_formulas(text, table["formulas"])
                    parts.append((text, styles))
                doubts = () if empty or right else cell["doubts"][i]
                cell["colors"][i:i + 1] = [moved_spans(before, text, inks) for text, _ in parts]
                cell["texts"][i:i + 1] = [text for text, _ in parts]
                cell["styles"][i:i + 1] = [styles for _, styles in parts]
                cell["doubts"][i:i + 1] = marks_by_line(before, [text for text, _ in parts], doubts)
            continue
        paragraph = result[number][0]
        if now is not None:
            result[number] = []
            before, doubts, hints = paragraph["text"], list(paragraph["doubts"]), paragraph.get("hints", ())
            # What was joined to it brings its own doubts along.
            for other, other_fix in sorted(chosen.items()):
                if spots[other][1] is None and spots[other][3] and not other_fix["now"].strip() and spots[other][3] in now:
                    joined = paragraphs[spots[other][0]]
                    doubts += [(start + len(before) + 1, end + len(before) + 1, value) for start, end, value in joined["doubts"]]
                    before += " " + joined["text"]
            if "code" in paragraph:
                # Its lines belong together, and its signs are nobody's but its own.
                doubts = [] if right else kept_marks(before, now, paragraph["doubts"])
                result[number] = [dict(paragraph, text=now.strip("\n"), doubts=doubts, spot=(place, source, now), settled=right)]
                continue
            for line in lines or [""]:
                text, formulas, styles, heading = unwritten(line, paragraph["formulas"])
                if right:
                    text, formulas = settled_formulas(text, formulas)
                result[number].append(dict(paragraph, text=text, formulas=formulas, styles=styles, heading=heading, doubts=[], hints=[],
                                           colors=moved_spans(paragraph["text"], text, paragraph.get("colors", ()))))
            if not right:
                for part, left in zip(result[number], marks_by_line(before, [part["text"] for part in result[number]], doubts)):
                    part["doubts"] = merged_doubts(left, odd_places(part["text"], part["formulas"]))
                if len(lines) == 1:
                    result[number][0]["hints"] = kept_marks(paragraph["text"], result[number][0]["text"], hints)
        for part in result[number]:
            part["spot"], part["settled"] = (place, source, now), right
    for number, key in keys.items():
        for part in result[number]:
            part["key"] = key
    tables = {number: key for number, key in keys.items() if "table" in paragraphs[number]}
    for fix in shapes:
        same = [number for number, key in tables.items() if key[1] == fix["table"]]
        number = min(same, key=lambda number: abs(tables[number][0] - fix["place"]), default=None)
        if number is None:
            alike, number = max(((difflib.SequenceMatcher(None, fix["table"], key[1], autojunk=False).ratio(), number) for number, key in tables.items()
                                 if fix["size"] == table_size(paragraphs[number]["table"])), default=(0, None))
            number = number if alike > 0.8 else None
        if number is None:
            lost.append(fix)
            continue
        del tables[number]
        paragraph = result[number][0]
        paragraph["steps"] = fix["steps"]
        paragraph["table"] = reshaped(paragraph["table"], fix["steps"])
        for cell in (cell for row in paragraph["table"]["rows"] for cell in row if cell.get("new") is not None):
            now = fresh.pop(cell["new"], {}).get("now")
            lines = [line for line in (now or "").split("\n") if line.strip()]
            cell["spots"] = [(cell["new"], "", now, len(lines), None)]
            for line in lines:
                text, paragraph["formulas"], styles, _ = unwritten(line, paragraph["formulas"])
                for name, value in (("texts", text), ("styles", styles), ("doubts", []), ("colors", [])):
                    cell[name].append(value)
    lost += fresh.values()
    sequence = sorted(result)
    for fix in orders:
        moved = in_order(keys, fix["order"])
        if moved is None:
            lost.append(fix)
        else:
            # Heads and what nobody can move keep their places.
            free = iter(moved)
            sequence = [next(free) if number in keys else number for number in sequence]
    return [paragraph for number in sequence for paragraph in result[number]], lost


def table_size(table):
    return [len(table["rows"]), len(table["widths"])]


def reshaped(table, steps):
    """A table with rows and columns put in or taken out: "row+", "row-", "column+" or
    "column-", where, and a number that names the new cells for good."""
    rows, widths = [[dict(cell) for cell in row] for row in table["rows"]], list(table["widths"])
    gone = list(table.get("gone", ()))
    empty = {"texts": (), "styles": (), "doubts": (), "colors": (), "boxes": (), "lines": ()}

    def new(cell, name, **changes):
        return dict(cell, **{key: [] for key in empty}, **{"spots": [], "merged": False, "new": -(100 * name[0] + name[1] + 1), **changes})

    for kind, at, *name in steps:
        if kind == "row+":
            model, below = rows[max(0, at - 1)], rows[at] if at < len(rows) else ()
            joined = {cell["column"] for cell in below if cell["merged"]}
            rows.insert(at, [new(cell, (name[0], i), merged=cell["column"] in joined) for i, cell in enumerate(model)])
        elif kind == "row-" and len(rows) > 1:
            row = rows.pop(at)
            gone += [spot for cell in row for spot in cell.get("spots", ())]
            below = rows[at] if at < len(rows) else ()
            for i, cell in enumerate(below):
                over = next((other for other in row if other["column"] == cell["column"]), None)
                if cell["merged"] and over and not over["merged"]:
                    # The cell that reached down here goes on without its top.
                    gone = [spot for spot in gone if spot not in over.get("spots", ())]
                    below[i] = dict(over, bottom=cell["bottom"])
            edge, side = (rows[0], "top") if at == 0 else (rows[-1], "bottom") if at == len(rows) else ((), "")
            for cell in edge:
                cell[side] = cell[side] or any(other[side] for other in row)
        elif kind == "column+":
            for number, row in enumerate(rows):
                inside = next((cell for cell in row if cell["column"] < at < cell["column"] + cell["span"]), None)
                place = sum(cell["column"] < at for cell in row)
                for cell in row:
                    cell["column"] += cell["column"] >= at
                if inside:
                    inside["span"] += 1
                else:
                    row.insert(place, new(row[max(0, place - 1)], (name[0], number), column=at, span=1))
            total = sum(widths)
            widths.insert(at, sorted(widths)[len(widths) // 2])
            widths = [round(width * total / sum(widths)) for width in widths]
        elif kind == "column-" and len(widths) > 1:
            for row in rows:
                for cell in [cell for cell in row if cell["column"] <= at < cell["column"] + cell["span"]]:
                    if cell["span"] > 1:
                        cell["span"] -= 1
                        continue
                    row.remove(cell)
                    gone += cell.get("spots", ())
                    edge, side = (row[:1], "left") if at == 0 else (row[-1:], "right") if at == len(widths) - 1 else ((), "")
                    for other in edge:
                        other[side] = other[side] or cell[side]
                for cell in row:
                    cell["column"] -= cell["column"] > at
            total = sum(widths)
            del widths[at]
            widths = [round(width * total / sum(widths)) for width in widths]
    return dict(table, rows=rows, widths=widths, gone=gone)


def in_order(keys, order):
    """The numbers of the paragraphs as a person arranged them. What a later reading
    brought along stays behind the one it follows. None if too little is left of it all."""
    found, free = [], dict(keys)
    for place, was in order:
        same = [number for number, key in free.items() if key[1] == was]
        number = min(same, key=lambda number: abs(free[number][0] - place), default=None)
        if number is None and len(was) >= 12:
            alike, number = max(((difflib.SequenceMatcher(None, was, key[1], autojunk=False).ratio(), number)
                                 for number, key in free.items()), default=(0, None))
            number = number if alike > 0.8 else None
        if number is not None:
            found.append(number)
            del free[number]
    if len(found) < 0.5 * len(order):
        return None
    for number in sorted(free):
        before = max((other for other in found if other < number), default=None)
        found.insert(found.index(before) + 1 if before is not None else 0, number)
    return found


def is_removed(spot):
    return spot[2] is not None and not spot[2].strip()


def without_removed(paragraphs):
    """What a person took out is gone from the document, not an empty line in it."""
    result = []
    for paragraph in paragraphs:
        if "pictures" in paragraph:
            pictures = [picture for picture in paragraph["pictures"] if not is_removed(picture.get("spot", ("", "", None)))]
            if pictures:
                result.append(dict(paragraph, pictures=pictures))
        elif not is_removed(paragraph.get("spot", ("", "", None))):
            result.append(paragraph)
    return result


def corrected_words(words, formulas, paragraphs):
    """The words of a page with the corrections, for the hidden text of a PDF: a new word
    stands where the old one was."""
    texts = [plain_text(word[0], formulas) for word in words]

    def replace(indices, now):
        if not indices:
            return
        new = now.split()
        for step, a, b, c, d in difflib.SequenceMatcher(None, [texts[i] for i in indices], new, autojunk=False).get_opcodes():
            if step == "equal":
                continue
            if b - a == d - c:
                for i, text in zip(indices[a:b], new[c:d]):
                    texts[i] = text
            elif a < b:
                for i in indices[a:b]:
                    texts[i] = ""
                texts[indices[a]] = " ".join(new[c:d])
            else:
                beside = indices[max(0, a - 1)]
                texts[beside] = " ".join([texts[beside], *new[c:d]] if a else [*new[c:d], texts[beside]])

    for _, group in itertools.groupby((paragraph for paragraph in paragraphs if "words" in paragraph),
                                      key=lambda paragraph: paragraph["spot"][0] if "spot" in paragraph else id(paragraph)):
        group = list(group)
        if "table" in group[0]:
            for cell in (cell for row in group[0]["table"]["rows"] for cell in row):
                line = 0
                for _, _, now, count, box in cell.get("spots", ()):
                    if now is not None and box:
                        inside = [i for i in group[0]["words"] if box[0] <= words[i][1] + words[i][3] / 2 <= box[2]
                                  and box[1] <= words[i][2] + words[i][4] / 2 <= box[3]]
                        replace(sorted(inside, key=lambda i: words[i][1]), " ".join(
                            plain_text(text, group[0]["formulas"]) for text in cell["texts"][line:line + count]))
                    line += count
        elif "spot" in group[0] and group[0]["spot"][2] is not None:
            replace(group[0]["words"], " ".join(plain_text(part["text"], part["formulas"]) for part in group))
    return [(text, *word[1:]) for text, word in zip(texts, words) if text]
