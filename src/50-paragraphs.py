# ---------------------------------------------------------------------------
# Editable text: rebuild lines, paragraphs, headings, lists and tab stops from
# the OCR words, then write them as a DOCX, with the figures where they were.

# A4 with 2 cm margins, in twentieths of a point (twips).
DOCX_PAGE = (11906, 16838)
DOCX_MARGIN = 1134
DOCX_TEXT_WIDTH = DOCX_PAGE[0] - 2 * DOCX_MARGIN
DOCX_FONT_PT = 11
DOCX_LANGUAGES = {"tur": "tr-TR", "eng": "en-US", "deu": "de-DE", "fra": "fr-FR", "spa": "es-ES",
                  "ita": "it-IT", "por": "pt-PT", "nld": "nl-NL", "rus": "ru-RU"}
# Glyphs that start a list item, and what Tesseract reads small ones as.
BULLETS = set("■□▪▫●○◦•◆◇►▶➢✓✔*–—-")
BULLET_LOOKALIKES = set("mMeo)=«»>")
SPECKS = set(".,:;'`´·‚")
ENUMERATOR = re.compile(r"(\d{1,3}(?:[.,]\d{1,3})*|[a-zçğıöşü]|[ivx]{1,5})[.)]?", re.IGNORECASE)
PAGE_NUMBER = re.compile(r"[.,:;…·'‘’]*(\d{1,4}|[ivxlc]{1,7})", re.IGNORECASE)
LEADER = re.compile(r"[.,:;·…_\-–]{2,}|[.…]")
RULE_TOKEN = re.compile(r"[|=<>{}\[\]~_^`\\/]+")
DESCENDERS = set("gjpqyşçğ,;()[]{}|/")
XML_FORBIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def leader_junk(token):
    """Dot leaders read as letters: '....ssscessseecs', 'essmaesessenezer', 'eee'."""
    if LEADER.fullmatch(token):
        return True
    letters = token.strip(".,:;…·«»")
    if len(token) >= 10 and re.search(r"\.{3,}|…", token) and len(letters) >= 6:
        return True
    # No word has the same letter three times running; leaders do it constantly.
    if len(letters) >= 8 and re.search(r"(\w)\1\1", letters):
        return True
    # 'ee', 'eee.': the tail of a leader. Lowercase roman numerals are page numbers.
    if re.fullmatch(r"([a-zçğöşü])\1+\.?", token) and token[0] not in "ivxlc":
        return True
    return len(letters) >= 20 and max(map(letters.count, set(letters))) / len(letters) >= 0.3


def strip_leader(token):
    """'Doğruluğu......' -> 'Doğruluğu', '....sss' -> ''."""
    if FORMULA_MARKS.search(token):
        return token
    prefix = re.split(r"\.{2,}|…", token, maxsplit=1)[0]
    if prefix != token:
        return "" if not prefix or leader_junk(prefix) else prefix
    return "" if leader_junk(token) else token


def page_skew(lines):
    """Slope of the text lines (dy/dx), from bottoms of words without descenders."""
    slopes = []
    for words in lines:
        clean = [((w["x0"] + w["x1"]) / 2, w["y1"]) for w in words
                 if len(w["text"]) >= 2 and not DESCENDERS & set(w["text"])]
        if len(clean) < 4:
            continue
        xs, ys = zip(*clean)
        if max(xs) - min(xs) < 100:
            continue
        mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
        spread = sum((x - mean_x) ** 2 for x in xs)
        slopes.append(sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / spread)
    if len(slopes) < 3:
        return 0.0
    slope = statistics.median(slopes)
    return slope if abs(slope) < 0.08 else 0.0


def snap_groups(values, tolerance):
    """Map each value to the median of its group of near neighbors."""
    groups = []
    for value in sorted(values):
        if groups and value - groups[-1][-1] <= tolerance:
            groups[-1].append(value)
        else:
            groups.append([value])
    return {value: statistics.median(group) for group in groups for value in group}


def measure_line(line):
    words = line["words"]
    line["x0"] = min(w["x0"] for w in words)
    line["x1"] = max(w["x1"] for w in words)
    line["y0"] = min(w["y0"] for w in words)
    line["y1"] = max(w["y1"] for w in words)
    line["height"] = statistics.median(w["y1"] - w["y0"] for w in words)
    line["mid"] = statistics.median((w["y0"] + w["y1"]) / 2 for w in words)
    return line


def text_lines(words, size, styles=()):
    """Tesseract's lines with word boxes in pixels, turned level."""
    grouped = {}
    for index, ((text, left, top, width, height, key), style) in enumerate(itertools.zip_longest(words, styles, fillvalue="")):
        grouped.setdefault(key, []).append({
            "index": index, "text": text, "style": re.match("[bi]*", style)[0], "doubt": "?" * ("?" in style.partition("~")[0]), "color": style.partition("~")[0].partition("#")[2],
            "hint": style.partition("~")[2], "x0": left * size[0], "y0": top * size[1],
            "x1": (left + width) * size[0], "y1": (top + height) * size[1]})
    skew = page_skew(list(grouped.values()))
    for line in grouped.values():
        for word in line:
            # Undo the tilt of the lines and the drift of the margins together.
            dx = skew * (word["y0"] + word["y1"]) / 2
            dy = -skew * (word["x0"] + word["x1"]) / 2
            word["x0"] += dx
            word["x1"] += dx
            word["y0"] += dy
            word["y1"] += dy
    lines = [measure_line({"block": key[1], "late": key[0] == OVERLOOKED, "words": sorted(line, key=lambda w: w["x0"])})
             for key, line in grouped.items()]
    # What was read on its own afterwards goes back to the nearest text on its row.
    for line in [line for line in lines if line["late"]]:
        row = [other for other in lines if not other["late"]
               and abs(other["mid"] - line["mid"]) < 0.7 * max(other["height"], line["height"])]
        if row:
            partner = min(row, key=lambda other: max(other["x0"] - line["x1"], line["x0"] - other["x1"]))
            partner["words"] = sorted(partner["words"] + line["words"], key=lambda w: w["x0"])
            measure_line(partner)
            line["words"] = []
    lines = [line for line in lines if line["words"]]
    # 'EXAMPLE 12' in the margin, read as a column of its own: it opens the line beside it.
    long_lines = [line for line in lines if line["x1"] - line["x0"] > 0.4 * size[0]]
    margin = statistics.median(line["x0"] for line in long_lines) if len(long_lines) >= 4 else 0
    for line in lines:
        if len(line["words"]) <= 3 and line["x1"] < margin:
            row = [other for other in lines if other["words"] and other["block"] != line["block"]
                   and abs(other["x0"] - margin) < 1.5 * line["height"]
                   and abs(other["mid"] - line["mid"]) < 0.5 * max(other["height"], line["height"])]
            if row and re.search(r"\d$", line["words"][-1]["text"]):
                row[0]["words"][:0] = line["words"]
                measure_line(row[0])
                line["words"] = []
    lines = [line for line in lines if line["words"]]
    # Tesseract sometimes reads a column of section numbers, or of page numbers, as
    # a block of its own; put each number back into the line it belongs to.
    for line in lines:
        if not line["words"] or len(line["words"]) > 2 or line["x1"] - line["x0"] >= 0.08 * size[0]:
            continue
        row = [other for other in lines if other["words"] and other is not line and other["block"] != line["block"]
               and abs(other["mid"] - line["mid"]) < 0.5 * max(other["height"], line["height"])]
        after = [other for other in row if 0 <= other["x0"] - line["x1"] < 0.25 * size[0]]
        before = [other for other in row if 0 <= line["x0"] - other["x1"]]
        if after:
            partner = min(after, key=lambda other: other["x0"] - line["x1"])
            partner["words"][:0] = line["words"]
        elif before:
            partner = min(before, key=lambda other: line["x0"] - other["x1"])
            partner["words"].extend(line["words"])
        else:
            continue
        line["words"] = []
        measure_line(partner)
    return [line for line in lines if line["words"]]


def take_running_heads(lines, size, body, pitch):
    """Remove the running head and the page number from a page's lines and return them
    as (zone, text, align, words): they belong in Word's header and footer, not in the text."""
    taken = []
    for zone in ("header", "footer"):
        if len(lines) < 3:
            break
        order = sorted(lines, key=lambda line: line["mid"], reverse=zone == "footer")
        first = order[0]
        # A photo often shows a strip of the page only, so it is the gap that counts.
        beside = [line for line in order[1:] if abs(line["mid"] - first["mid"]) < 0.7 * body]
        others = [line for line in order[1:] if line not in beside]
        # A lone Roman numeral at the bottom is a page number however close it stands.
        numeral = zone == "footer" and len(first["words"]) == 1 and re.fullmatch("[ivxl]{1,7}", first["words"][0]["text"])
        if numeral:
            beside = []
        elif not others or abs(others[0]["mid"] - first["mid"]) < 1.4 * pitch:
            continue
        depth = first["mid"] / size[1]
        if (depth if zone == "header" else 1 - depth) > 0.15:
            continue
        found = sorted([word for line in [first] + beside for word in line["words"]], key=lambda word: word["x0"])
        texts = [word["text"].strip(".,-–—|") for word in found]
        numbered = [bool(re.fullmatch(r"\d{1,4}|[ivxlc]{1,7}", text)) for text in texts]
        # 'xii Önsöz', 'Önsöz xi', a lone '311'; or a title the photo cut in two.
        cut = zone == "header" and len(found) <= 2 and found[0]["x0"] <= 0.012 * size[0]
        if not cut and (len(found) > 9 or not (numbered[0] or numbered[-1]) or numbered.count(True) > 1
                        or first["height"] > 1.5 * body):
            continue
        # The end of a sentence, and a speck beside it that looks like a number.
        if not cut and len(found) > 1 and found[1]["text"][0].islower() and not numbered[-1] and re.search(r"\w[.:;,]$", found[-1]["text"]):
            continue
        middle = (found[0]["x0"] + found[-1]["x1"]) / 2 / size[0]
        taken.append((zone, " ".join(word["text"] for word in found),
                      "left" if middle < 0.4 else "right" if middle > 0.6 else "center", found))
        lines[:] = [line for line in lines if line is not first and line not in beside]
    return taken


def style_spans(text, words, key="style"):
    """Where in a paragraph's text its bold and italic words ended up: (start, end, style).
    Or, by another `key`, its doubtful ones."""
    spans, place = [], 0
    for word in words:
        token = strip_leader(word["text"])
        # Close by, or not at all: a mended or dropped word must not drag the rest along.
        found = next((text.find(part, place, place + len(part) + 30) for part in (token, token[:-1])
                      if part and (part == token or token.endswith("-"))
                      and text.find(part, place, place + len(part) + 30) >= 0), None)
        if found is None:
            continue
        end = found + len(token if text.startswith(token, found) else token[:-1])
        if word[key]:
            if spans and spans[-1][2] == word[key] and not text[spans[-1][1]:found].strip(" "):
                found = spans.pop()[0]
            spans.append((found, end, word[key]))
        place = end
    return spans


def odd_places(text, formulas):
    """What cannot be right whatever the words say: (start, end, "?") of brackets and quotes
    without their other half, 'biri-NE', a bar after a full stop."""
    found = [match.span() for match in re.finditer(r"(?<!\w)[a-zçğıöşü]+-[A-ZÇĞİÖŞÜ]\w*|(?<=[.!?])\||(?<=[a-zçğıöşü] )O(?= [a-zçğıöşü])", text)]
    opened, quoted = [], False
    for place, ch in enumerate(text):
        number = ord(ch) - FORMULA_MARK
        inside = formulas[number][2] if 0 <= number < len(formulas) else ch
        quoted = quoted or "`" in inside or ch in "“\"„«"
        if ch == "”" and not quoted or inside != ch and re.search(r'"|\\prime \\prime|”', inside) and not quoted:
            found.append((place, place + 1))
        for bracket in re.findall(r"[()\[\]]", re.sub(r"\\(?:left|right) ?[()\[\]]", "", inside)):
            if bracket in "([":
                opened.append(place)
            elif opened:
                opened.pop()
            # 'a)' and '1)' count something.
            elif not re.search(r"(?:^|\s)\w{1,3}$", text[:place]):
                found.append((place, place + 1))
    return [(start, end, "?") for start, end in found + [(place, place + 1) for place in opened]]


def merged_doubts(*lists):
    result = []
    for start, end, _ in sorted(span for spans in lists for span in spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]), "?")
        else:
            result.append((start, end, "?"))
    return result


def word_box(words, size):
    """Where these words stand on the page, in fractions of it."""
    return [min(word["x0"] for word in words) / size[0], min(word["y0"] for word in words) / size[1],
            max(word["x1"] for word in words) / size[0], max(word["y1"] for word in words) / size[1]]


def picture_paragraphs(figures, size, text_left, text_right, words):
    """A paragraph for each row of figures, as (its top in pixels, paragraph)."""
    unit = DOCX_TEXT_WIDTH / max(1.0, text_right - text_left)
    rows = []
    for (x0, y0, x1, y1), data, labels in sorted(figures, key=lambda figure: figure[0][1]):
        figure = {"x0": x0 * size[0], "x1": x1 * size[0], "y0": y0 * size[1], "y1": y1 * size[1], "data": data,
                  "about": FORMULA_MARKS.sub("", " ".join(words[i][0] for i in labels)).strip()}
        # Side by side on the page, side by side in the document.
        if rows and min(figure["y1"], rows[-1][-1]["y1"]) - max(figure["y0"], rows[-1][-1]["y0"]) > 0.5 * min(
                figure["y1"] - figure["y0"], rows[-1][-1]["y1"] - rows[-1][-1]["y0"]):
            rows[-1].append(figure)
        else:
            rows.append([figure])
    result = []
    for row in rows:
        row.sort(key=lambda figure: figure["x0"])
        width = sum(figure["x1"] - figure["x0"] for figure in row) * unit
        tall = max(figure["y1"] - figure["y0"] for figure in row) * unit
        shrink = min(1.0, (DOCX_TEXT_WIDTH - 300 * (len(row) - 1)) / width, 0.8 * (DOCX_PAGE[1] - 2 * DOCX_MARGIN) / tall)
        pictures = [{"data": figure["data"], "about": figure["about"],
                     "size": [round((figure[b] - figure[a]) * unit * shrink) for a, b in (("x0", "x1"), ("y0", "y1"))]}
                    for figure in row]
        middle = ((row[0]["x0"] + row[-1]["x1"]) / 2 - text_left) * unit / DOCX_TEXT_WIDTH
        align = None if middle < 0.35 else "right" if middle > 0.7 else "center"
        result.append((min(figure["y0"] for figure in row), {
            "text": "", "pictures": pictures, "heading": 0, "formulas": (), "align": align, "left": 0,
            "first": 0, "before": 6, "tabs": [], "box": [
                min(figure["x0"] for figure in row) / size[0], min(figure["y0"] for figure in row) / size[1],
                max(figure["x1"] for figure in row) / size[0], max(figure["y1"] for figure in row) / size[1]]}))
    return result


def table_paragraphs(tables, size, text_left, text_right, formulas):
    """Tables for docx_table, as (top in pixels, paragraph)."""
    unit = DOCX_TEXT_WIDTH / max(1.0, text_right - text_left)
    result = []
    for table in tables:
        if "code" in table:
            result.append((table["box"][1] * size[1], {
                "text": table["code"], "code": True, "heading": 0, "formulas": formulas, "align": None, "first": 0, "before": 6, "tabs": [],
                "left": 0, "styles": [], "doubts": [tuple(span) for span in table["doubts"]], "hints": [], "colors": [],
                "box": table["box"], "words": table["words"]}))
            continue
        letter = table["letter"]
        x0, y0, x1, _ = (side * full for side, full in zip(table["box"], (size[0], size[1]) * 2))
        scale = (x1 - x0) * unit / sum(table["columns"])
        widths = [width * scale for width in table["columns"]]
        # The cells were measured on a smaller copy of the page.
        grain = (x1 - x0) / sum(table["columns"])
        rows = []
        for row in table["rows"]:
            cells = []
            for cell in row:
                texts, spans, doubts, boxes, inks = [], [], [], [], []
                for line, wraps in cell["lines"]:
                    if texts and wraps:
                        cut = re.search(r"\w-$", texts[-1]) and re.match(r"[a-zçğıöşü]", line["text"])
                        texts[-1] = texts[-1][:-1] + line["text"] if cut else f"{texts[-1]} {line['text']}"
                    elif line["text"]:
                        texts.append(line["text"])
                        spans.append([])
                        doubts.append([])
                        boxes.append([1.0, 1.0, 0.0, 0.0])
                        inks.append([])
                    if line["text"]:
                        boxes[-1] = [side(old, line[name] * grain / full) for side, old, name, full in
                                     zip((min, min, max, max), boxes[-1], ("x0", "y0", "x1", "y1"), (size[0], size[1]) * 2)]
                    if line["text"] and line.get("color"):
                        inks[-1].append((len(texts[-1]) - len(line["text"]), len(texts[-1]), line["color"]))
                    if line["text"] and line.get("doubt"):
                        doubts[-1].append((len(texts[-1]) - len(line["text"]), len(texts[-1]), "?"))
                    if line["text"] and line.get("style"):
                        spans[-1].append((len(texts[-1]) - len(line["text"]), len(texts[-1]), line["style"]))
                cells.append(dict(cell, texts=texts, styles=spans, doubts=doubts, boxes=boxes, colors=inks, align=None))
            rows.append(cells)
        # Columns line up at one side or in the middle; a header may differ from them.
        for column in range(len(widths)):
            stack = [cell for cells in rows for cell in cells
                     if cell["column"] == column and cell["span"] == 1 and cell["lines"]]
            body = None
            for group in (stack[1:], stack[:1]) if len(stack) > 2 else (stack,):
                sides = [(min(line["x0"] for line, _ in cell["lines"]) - cell["x0"],
                          cell["x1"] - max(line["x1"] for line, _ in cell["lines"])) for cell in group]
                if not sides:
                    continue
                lefts, rights = zip(*sides)
                middles = sum(abs(left - right) <= max(2 * letter, 0.35 * (left + right)) for left, right in sides)
                if body and (body[0] is None and abs(lefts[0] - body[1]) < 0.8 * letter
                             or body[0] == "right" and abs(rights[0] - body[2]) < 0.8 * letter):
                    align = body[0]  # the header stands right above its column
                elif max(lefts) - min(lefts) < 0.6 * letter and max(rights) - min(rights) > 3 * letter:
                    align = None
                elif max(rights) - min(rights) < 0.35 * letter and max(lefts) - min(lefts) > 0.8 * letter:
                    align = "right"
                elif middles >= 0.8 * len(sides) and max(lefts) > 1.5 * letter:
                    align = "center"
                elif max(rights) - min(rights) <= 0.8 * letter < max(lefts) - min(lefts) or (
                        len(sides) == 1 and rights[0] < 1.5 * letter and lefts[0] > 3 * letter):
                    align = "right"
                else:
                    align = None
                body = align, statistics.median(lefts), statistics.median(rights)
                for cell in group:
                    cell["align"] = align
            # Room for the longest line, so that it does not wrap where it did not before.
            longest = max((len(text) for cell in stack for text in cell["texts"]
                           if not any(wraps for _, wraps in cell["lines"])), default=0)
            widths[column] = max(widths[column], longest * 10 * DOCX_FONT_PT + 260)
        shrink = min(1.0, DOCX_TEXT_WIDTH / sum(widths))
        widths = [round(width * shrink) for width in widths]
        room = DOCX_TEXT_WIDTH - sum(widths)
        centered = abs((x0 + x1) / 2 - (text_left + text_right) / 2) < 0.04 * (text_right - text_left)
        result.append((y0, {
            "text": "", "heading": 0, "formulas": formulas, "align": "center" if centered else None, "first": 0,
            "left": min(max(0, room), max(0, round((x0 - text_left) * unit))), "before": 6, "tabs": [],
            "table": {"rows": rows, "widths": widths}, "box": table["box"], "words": table["words"]}))
    return result


def take_titles(lines, figures, size, body):
    """The title of a picture that stands beside text shares its row with a line of that
    text. Takes the titles out of the lines; returns [(figure number, words)]."""
    titles = []
    for number, (box, *_) in enumerate(figures):
        x0, y0, x1, y1 = (side * full for side, full in zip(box, (*size, *size)))
        for before in (True, False):
            def beside(words):
                return words[-1]["x1"] <= x0 + body if before else words[0]["x0"] >= x1 - body
            if sum(y0 < line["mid"] < y1 and beside(line["words"]) for line in lines) < 2:
                continue
            for line in lines:
                if not y0 - 2.6 * body < line["mid"] < y0 + 0.3 * body:
                    continue
                words = line["words"]
                cut = max(range(1, len(words)), key=lambda i: words[i]["x0"] - words[i - 1]["x1"], default=0)
                for place in [cut] if cut else []:
                    text, title = (words[:place], words[place:]) if before else (words[place:], words[:place])
                    if (words[place]["x0"] - words[place - 1]["x1"] > 0.8 * body and beside(text) and len(title) <= 8
                            and title[0]["x0"] > x0 - 1.5 * body and title[-1]["x1"] < x1 + 1.5 * body):
                        line["words"] = text
                        line.update(measure_line(line))
                        titles.append((number, title))
    return titles


def order_beside(lines, boxes, body):
    """Tesseract reads the text beside a picture or a table in any order. Where a clean cut
    goes between them the left side comes first, each from top to bottom. Sorts the lines;
    returns [items as they follow each other] for each such place, an item being a line
    or the number of a box (x0, y0, x1, y1)."""
    items = [{"x0": line["x0"], "x1": line["x1"], "y0": line["mid"] - 0.25 * body, "y1": line["mid"] + 0.25 * body, "item": line} for line in lines]
    for number, (x0, y0, x1, y1) in enumerate(boxes):
        # Its title may share a row with the text beside it.
        near = [middle for left, right, middle in [(line["x0"], line["x1"], line["mid"]) for line in lines if len(line["words"]) <= 8]
                + [(a, c, (b + d) / 2) for a, b, c, d in boxes if d - b < 2 * body]
                if y0 - 2.6 * body < middle < y0 + 0.3 * body and left > x0 - 1.5 * body and right < x1 + 1.5 * body]
        items.append({"x0": x0 + 0.5 * body, "x1": x1 - 0.5 * body, "y0": y0 + 0.3 * body, "y1": y1 - 0.3 * body, "item": number,
                      "top": min([y0 + 0.3 * body] + [middle - 0.25 * body for middle in near])})

    def runs(items, start, end):
        """Groups with nothing but paper between them."""
        result, last = [], -math.inf
        for item in sorted(items, key=lambda item: item.get(start, item["y0"])):
            if item.get(start, item["y0"]) > last:
                result.append([])
            result[-1].append(item)
            last = max(last, item[end])
        return result

    def has_box(items):
        return any(isinstance(item["item"], int) for item in items)

    def columns(items):
        result = []
        for column in runs(items, "x0", "x1"):
            if result and not has_box(column) and not has_box(result[-1]):
                result[-1] += column
            else:
                result.append(column)
        return result

    def ordered(items):
        sides = columns(items)
        if len(sides) > 1:
            return [item for side in sides for item in ordered(side)]
        rows = runs(items, "y0", "y1")
        if len(rows) > 1:
            return [item for row in rows for item in ordered(row)]
        return sorted(items, key=lambda item: item["y0" if has_box(items) else "x0"])

    result = []
    for band in runs(items, "top", "y1"):
        beside = [item for item in band if not isinstance(item["item"], int)]
        if not beside or not has_box(band) or len(columns(band)) < 2:
            continue
        places = [i for i, line in enumerate(lines) if any(line is item["item"] for item in beside)]
        # Two columns of text, and the picture in one of them, are another matter.
        if places[-1] - places[0] + 1 != len(places):
            continue
        found = [item["item"] for item in ordered(band)]
        lines[places[0]:places[-1] + 1] = [item for item in found if not isinstance(item, int)]
        result.append(found)
    return result


def page_paragraphs(words, size, formulas=(), figures=(), tables=(), styles=(), part=None):
    """Paragraphs of one page, with indents and tab stops in twips of the DOCX text width.
    Of a page in columns, only those in this `part`."""
    if part is None and any(column_part(word) is not None for word in words or ()):
        return column_paragraphs(words, size, formulas, figures, tables, styles)
    every_word = words
    # The labels of a figure are in its picture, the words of a table in its cells.
    inside = {i for figure in figures for i in figure[2]} | {i for table in tables for i in table["words"]}
    numbers = [i for i, word in enumerate(words or ()) if i not in inside and column_part(word) == part]
    words = [words[i] for i in numbers]
    styles = [styles[i] for i in numbers if i < len(styles)]

    picture_titles = []

    def title_paragraphs(text_left, text_right):
        for number, found in picture_titles:
            x0, y0, x1, _ = figures[number][0]
            middle = ((x0 + x1) / 2 * size[0] - text_left) / (text_right - text_left)
            text = " ".join(word["text"] for word in found)
            yield y0 * size[1] - 1, {
                "text": text, "heading": 0, "formulas": formulas, "align": None if middle < 0.35 else "right" if middle > 0.7 else "center",
                "left": 0, "first": 0, "before": 6, "tabs": [], "styles": style_spans(text, found),
                "doubts": style_spans(text, found, "doubt"), "hints": style_spans(text, found, "hint"),
                "colors": style_spans(text, found, "color"), "box": word_box(found, size),
                "words": list(dict.fromkeys(numbers[word["index"]] for word in found))}

    def blocks(text_left, text_right):
        return sorted(picture_paragraphs(figures, size, text_left, text_right, every_word)
                      + list(title_paragraphs(text_left, text_right)) + table_paragraphs(tables, size, text_left, text_right, formulas), key=lambda block: block[0])

    if not words:
        return [paragraph for _, paragraph in blocks(0.1 * size[0], 0.9 * size[0])]
    lines = text_lines(words, size, styles)
    body = max(1.0, statistics.median(w["y1"] - w["y0"] for line in lines for w in line["words"]))
    # A page number glued to its dot leader ('.......311', 'Doğruluğu....372')
    # gets a box of its own at the right end, so it can become a tab stop.
    for line in lines:
        split = []
        for word in line["words"]:
            glued = re.fullmatch(r"(.*?)(?:\.{2,}|…)[.…·,\s]*(\d{1,4}|[ivxlc]{1,7})", word["text"])
            if not glued:
                split.append(word)
                continue
            title, number = glued.groups()
            right = dict(word, text=number, x0=max(word["x0"], word["x1"] - 0.6 * body * len(number)))
            if title:
                split.append(dict(word, text=title, x1=word["x0"] + 0.6 * body * len(title)))
            split.append(right)
        line["words"] = split
    # Noise: table rules and diagram arrows, crumbs cut by the photo's edge, big
    # blobs read as a letter or two, and dot leaders, read as dots, as garbage or
    # as a short word stretched across the whole gap. Without them a leader's gap
    # shows, and the page number after it becomes a tab stop.
    for line in lines:
        line["words"] = [w for w in line["words"]
                         if FORMULA_MARKS.search(w["text"]) or w["text"].startswith(BLANK) or not RULE_TOKEN.fullmatch(w["text"]) and strip_leader(w["text"])
                         and w["x1"] - w["x0"] <= 1.5 * max(body, w["y1"] - w["y0"]) * max(2, len(w["text"]))
                         and not (len(w["text"]) <= 3 and (w["x0"] <= 0.01 * size[0]
                                                           or w["x1"] >= 0.99 * size[0]))
                         and not (w["y1"] - w["y0"] > 2.5 * body and len(w["text"]) <= 2)
                         # What the upper edge of the photo cuts through.
                         and not (w["y0"] <= 0.002 * size[1] and len(w["text"]) <= 6 and w["y1"] - w["y0"] < 0.95 * body)]
        # A speck behind the end of a line looks like a comma.
        while len(line["words"]) > 1:
            last, before = line["words"][-1], line["words"][-2]
            if not (last["text"] in SPECKS and max(last["x1"] - last["x0"], last["y1"] - last["y0"]) < 0.5 * body and last["x0"] - before["x1"] > body):
                break
            line["words"].pop()
    lines = [measure_line(line) for line in lines if line["words"]]
    if not lines:
        return [paragraph for _, paragraph in blocks(0.1 * size[0], 0.9 * size[0])]
    rows = sorted(line["mid"] for line in lines)
    steps = [b - a for a, b in zip(rows, rows[1:]) if 0.7 * body < b - a < 2.5 * body]
    running = take_running_heads(lines, size, body, statistics.median(steps) if steps else 1.5 * body) if part is None else []
    picture_titles += take_titles(lines, figures, size, body)
    tab_gap = max(2.5 * body, 0.04 * size[0])

    def core_right(line):
        """Where a line ends without specks trailing it; page numbers count."""
        words = line["words"]
        end = len(words)
        while (end > 1 and words[end - 1]["x0"] - words[end - 2]["x1"] > tab_gap
               and not PAGE_NUMBER.fullmatch(words[end - 1]["text"])):
            end -= 1
        return words[end - 1]["x1"]

    # The edges of the pages below look like a 1 behind the end of a line, and like no other number.
    ones = [line for line in lines if len(line["words"]) > 3 and line["words"][-1]["text"] == "1" and line["words"][-1]["x0"] - line["words"][-2]["x1"] > 0.7 * body]
    ends = [line["words"][-1] for line in lines if len(line["words"]) > 3 and not any(line is other for other in ones)]
    ends += [line["words"][-2] for line in ones]
    if len(ones) >= 2 and all(line["words"][-1]["x0"] > max(word["x1"] for word in ends) for line in ones) and not any(
            PAGE_NUMBER.fullmatch(word["text"]) for word in ends):
        for line in ones:
            line["words"].pop()
            line.update(measure_line(line))
    wide = [line for line in lines if len(line["words"]) >= 2] or lines
    rights = sorted(core_right(line) for line in wide)
    text_right = rights[int(0.9 * (len(rights) - 1))]
    span = max(line["x1"] for line in wide) - min(line["x0"] for line in wide)
    long_lines = [line for line in wide if line["x1"] - line["x0"] >= 0.5 * span] or wide
    # The text beside a picture has a margin of its own.
    long_lines = [line for line in long_lines
                  if not any(box[1] * size[1] < line["mid"] < box[3] * size[1] for box, *_ in figures)] or long_lines
    text_left = statistics.median(line["x0"] for line in long_lines)
    # Specks past the right margin come from the book's edge or the next page.
    # A line that simply runs on that far is a long line on a page of short ones.
    for line in lines:
        words = line["words"]
        end = next((i for i, w in enumerate(words) if w["x0"] >= text_right + 1.5 * body
                    and not FORMULA_MARKS.search(w["text"])
                    and (i == 0 or w["x0"] - words[i - 1]["x1"] > 1.5 * body)), len(words))
        line["words"] = words[:end]
    # So does a sign that stands alone far left of the text.
    for line in lines:
        # Nor does a sign the size of a fingerprint belong in front of one.
        if len(line["words"]) > 3 and line["words"][0]["text"] in ("©", "®", "°") and line["words"][0]["x1"] < text_left - 0.3 * body:
            line["words"].pop(0)
    lines = [measure_line(line) for line in lines if line["words"] and not (
        len(long_lines) > 2 and len(line["words"]) == 1 and len(line["words"][0]["text"]) == 1
        and not FORMULA_MARKS.search(line["words"][0]["text"]) and line["words"][0]["x1"] < text_left - 6 * body)]
    text_width = max(text_right - text_left, 0.2 * size[0])
    pictures = blocks(text_left, text_right)
    beside = order_beside(lines, [[side * full for side, full in zip(block["box"], (*size, *size))] for _, block in pictures], body)
    spaces = [b["x0"] - a["x1"] for line in lines for a, b in zip(line["words"], line["words"][1:])]
    label_gap = max(1.8 * (statistics.median(spaces) if spaces else 0.3 * body), 0.7 * body)

    def twips(x):
        return round((x - text_left) / text_width * DOCX_TEXT_WIDTH / 20) * 20

    # A bullet or a number set apart from its text is a label; the rest splits into
    # segments at wide gaps: table columns, page numbers in a table of contents.
    for line in lines:
        first = line["words"][0]
        line["label"] = None
        if len(line["words"]) >= 2 and line["words"][1]["x0"] - first["x1"] >= label_gap and (
                first["text"] in BULLETS | BULLET_LOOKALIKES or ENUMERATOR.fullmatch(first["text"])):
            line["label"] = first["text"]
        if len(line["words"]) >= 2 and re.fullmatch(NOTE_SIGN, first["text"]):
            line["label"] = first["text"]
        rest = line["words"][1:] if line["label"] else line["words"]
        segments = [[rest[0]]]
        for a, b in zip(rest, rest[1:]):
            if b["x0"] - a["x1"] > tab_gap:
                segments.append([])
            segments[-1].append(b)
        line["segments"] = segments
        line["label_tab"] = bool(line["label"]) and rest[0]["x0"] - first["x1"] > tab_gap

    # '... yazılmış, | 12 kitaptan oluşan', and '12 kitaptan' at the beginning: the only number on the page counts nothing.
    numbered = [line for line in lines if line["label"] and re.match(r"\d", line["label"])]
    for before, line in zip([None] + lines, lines):
        if (line["label"] and line["label"].isdigit() and re.match(r"[a-zçğıöşü]{2}", line["words"][1]["text"]) and (
                len(numbered) == 1 or before and not before["label"]
                and before["x1"] >= text_right - 2.5 * body and re.search(r"[\w,’']$", before["words"][-1]["text"]))):
            line["label"], line["label_tab"] = None, False
            line["segments"][0][:0] = line["words"][:1]

    # 'FLEXIBILITY    This book has been...': a wide gap after a heading that runs into
    # its paragraph is no column, unless a line next to it starts there as well.
    for position, line in enumerate(lines):
        if (len(line["segments"]) != 2 or line["label"] or len(line["segments"][1]) < 4
                or line["x1"] < text_right - 2.5 * body):
            continue
        start = line["segments"][1][0]["x0"]
        around = lines[max(0, position - 2):position] + lines[position + 1:position + 3]
        if not any(abs(segment[0]["x0"] - start) <= 0.8 * body for other in around for segment in other["segments"]):
            line["segments"] = [line["segments"][0] + line["segments"][1]]

    # A lookalike is a bullet when the page uses it more than once, or when the
    # next line hangs under the text rather than under it.
    lookalikes = collections.Counter(line["label"].lower() for line in lines
                                     if line["label"] in BULLET_LOOKALIKES)
    for line, following in zip(lines, lines[1:] + [None]):
        if line["label"] in BULLET_LOOKALIKES and lookalikes[line["label"].lower()] < 2:
            hangs = (following is not None
                     and abs(following["x0"] - line["words"][1]["x0"]) <= 0.8 * body
                     and following["x0"] - line["x0"] > 0.8 * body)
            if not hangs:
                line["label"] = None
                line["label_tab"] = False
                line["segments"][0][:0] = line["words"][:1]
    # The same glyph where the page's bullets stand is one too, however close its text.
    bullet_lefts = [line["x0"] for line in lines if line["label"] in BULLETS | BULLET_LOOKALIKES]
    bullet_glyphs = set(lookalikes) | BULLETS
    for line in lines:
        token = line["words"][0]["text"]
        glyph = token.lower() in bullet_glyphs or (len(token) == 1 and not token.isalnum()
                                                   and not FORMULA_MARKS.match(token))
        if (not line["label"] and len(line["words"]) >= 2 and glyph
                and any(abs(line["x0"] - x) <= 0.8 * body for x in bullet_lefts)):
            line["label"] = token
            line["segments"] = [s for s in [line["segments"][0][1:]] + line["segments"][1:] if s]

    # The numbers of a bold row in a table of contents are too short to have been noticed.
    for line in lines:
        titles = [word for word in line["words"] if sum(ch.isalpha() for ch in word["text"]) >= 3]
        if titles and all("b" in word["style"] for word in titles):
            for word in line["words"]:
                if re.fullmatch(r"[\d.]+", word["text"]) and "b" not in word["style"]:
                    word["style"] = "b" + word["style"]

    # Snap every left edge to its neighbors so equal indents come out equal.
    snap = snap_groups([line["x0"] for line in lines]
                       + [line["words"][1]["x0"] for line in lines if line["label"]]
                       + [s[0]["x0"] for line in lines for s in line["segments"]], 0.8 * body)
    pitches = [b["y0"] - a["y0"] for a, b in zip(lines, lines[1:]) if 0 < b["y0"] - a["y0"] < 2.5 * body]
    pitch = statistics.median(pitches) if pitches else 1.5 * body
    margin_left = min(set(snap.values()), key=lambda value: abs(value - text_left))

    # Beside a figure the text ends where its neighbors end, not at the margin.
    for line in lines:
        line["right"] = text_right
        for x0, y0, _, y1 in [figure[0] for figure in figures] + [table["box"] for table in tables]:
            ends = [other["x1"] for other in lines
                    if y0 * size[1] < other["mid"] < y1 * size[1] and other["x1"] <= x0 * size[0]]
            # The picture keeps its distance from the line above it, too.
            if line["x1"] <= x0 * size[0] and (ends and y0 * size[1] < line["mid"] < y1 * size[1] or len(ends) > 1 and (
                    0 < y0 * size[1] - line["mid"] < 1.7 * pitch and line["x1"] > max(ends) - 1.5 * body)):
                line["right"] = min(line["right"], max(ends))

    paragraphs = []
    previous = None
    for position, line in enumerate(lines):
        texts = [" ".join(filter(None, map(strip_leader, (w["text"] for w in s)))) for s in line["segments"]]
        x0 = snap[line["x0"]]
        # A heading is short, stops well before the right margin, and either has
        # bigger letters with room around them (a diagram's labels are big because
        # of their boxes) or sticks out to the left of the text.
        above = lines[position - 1]["y1"] if position else -math.inf
        below = lines[position + 1]["y0"] if position + 1 < len(lines) else math.inf
        alone = above <= line["y0"] and below >= line["y1"]
        # A list of entries sticking out together (front matter in a table of
        # contents) is not a row of headings.
        neighbors = [lines[i] for i in (position - 1, position + 1) if 0 <= i < len(lines)]
        lone_left = all(abs(other["x0"] - line["x0"]) > 0.8 * body for other in neighbors)
        letters = sum(ch.isalpha() for w in line["words"] for ch in w["text"])
        short = (len(line["words"]) <= 8 and letters >= 3 and len(line["segments"]) == 1
                 and not PAGE_NUMBER.fullmatch(" ".join(texts))
                 and not re.search(r"[.,;:]$", line["words"][-1]["text"])
                 and line["x1"] < text_right - 0.15 * text_width
                 # Nor is an answer to a question one, or the middle of a sentence between two columns.
                 and not (part in (1, 2) and re.match(r"\(?[A-Za-z]\)|[a-zçğıöşü]", line["words"][0]["text"])))
        ratio = line["height"] / body
        heading = 0
        if short and alone and ratio >= 1.8 and not line["label"]:
            heading = 1
        elif short and not line["label"] and (
                (alone and ratio >= 1.45) or (x0 < text_left - 1.5 * body and lone_left)):
            heading = 2
        elif (short and not line["label"] and not FIGURE_CAPTION.match(line["words"][0]["text"])
              and all("b" in word["style"] for word in line["words"])
              and not any(all("b" in word["style"] for word in other["words"]) for other in neighbors)):
            # Bold from end to end between lines that are not.
            heading = 3
        # A short last segment at the right margin is a page number: right tab, dots.
        right_tab = None
        last = line["segments"][-1]
        if ((len(line["segments"]) >= 2 or line["label_tab"])
                and line["x1"] >= text_right - 1.5 * body
                and last[-1]["x1"] - last[0]["x0"] < 0.3 * text_width):
            number = PAGE_NUMBER.fullmatch(texts[-1].replace(" ", ""))
            right_tab = number.group(1) if number else texts[-1]
            texts = texts[:-1]
            # What sits between the title and the number is leader crumbs.
            while len(texts) > 1 and not FORMULA_MARKS.search(texts[-1]) and (
                    len(re.sub(r"\W", "", texts[-1])) <= 4 or re.fullmatch(r"[a-zçğıöşü]+", texts[-1])):
                texts.pop()
        texts = [text for text in texts if text]
        # Crumbs after a line of prose are specks from the margin, not a column.
        if (len(texts) >= 2 and right_tab is None and len(texts[0].split()) >= 5
                and len(re.sub(r"\W", "", "".join(texts[1:]))) <= 3
                and not FORMULA_MARKS.search("".join(texts[1:]))):
            texts = texts[:1]
        align = None
        if len(line["segments"]) == 1 and not heading:
            center = (line["x0"] + line["x1"]) / 2
            if (line["x1"] >= text_right - 1.5 * body and line["x0"] > text_left + 0.4 * text_width
                    and len(line["words"]) <= 6):
                align = "right"
            elif (abs(center - (text_left + text_right) / 2) < 0.03 * text_width
                  and line["x0"] > text_left + 0.1 * text_width):
                align = "center"
        label = line["label"]
        hanging = None
        text = "\t".join(texts)
        tabs = [("left", twips(snap[s[0]["x0"]]), None) for s in line["segments"][1:len(texts)]]
        if label:
            # Numbers and letters stay; any glyph that stands for a bullet becomes one.
            shown = label if ENUMERATOR.fullmatch(label) and label not in BULLET_LOOKALIKES or re.fullmatch(NOTE_SIGN, label) else "•"
            if texts:
                hanging = snap[line["words"][1]["x0"]]
            text = "\t".join([shown] + texts)
        if right_tab is not None:
            text = f"{text}\t{right_tab}" if text else right_tab
            # The number of an equation has no dots leading to it.
            numbered = any(FORMULA_MARKS.search(text) for text in texts) and not number
            # Nor has a running head: what looks like dots is the rule under it.
            headed = line is lines[0] and line["y1"] < 0.15 * size[1] and not number
            tabs.append(("right", DOCX_TEXT_WIDTH, None if numbered or headed else "dot"))
        if not text.strip():
            continue
        # Glue the punctuation back that Tesseract read apart from the formula.
        text = re.sub("([\ue000-\uf8ff]) (?=[.,;:)\\]](?:\\s|$))", r"\1", text)
        display = [formulas[ord(mark) - FORMULA_MARK][1] for mark in FORMULA_MARKS.findall(text)
                   if ord(mark) - FORMULA_MARK < len(formulas)]
        display = any(display) and not re.search(r"\w", FORMULA_MARKS.sub("", text))
        if display and right_tab is None and line["x0"] > text_left + 0.1 * text_width:
            align = "center"
        simple = not heading and not align and right_tab is None and len(texts) == 1 and not display
        # A line that merely wraps the previous one continues its paragraph.
        # Nor does a word end in the middle, wherever a bent page has the next line begin.
        cut = previous is not None and re.search(r"[a-zçğıöşü]-$", previous["text"]) and re.match(r"[a-zçğıöşü]", text)
        # Whatever follows a footnote belongs to it.
        noted = previous is not None and previous["label"] and re.fullmatch(NOTE_SIGN, previous["label"])
        if (previous is not None and simple and previous["simple"] and not label
                and (cut or noted or previous["last_x1"] >= previous["right"] - 2.5 * body)
                and 0 < line["y0"] - previous["last_y0"] < 1.6 * pitch
                and abs(x0 - previous["continuation"]) <= (4 if cut or noted else 0.8) * body
                # '5.5 ...' after '5.4 ...' is the next exercise.
                and not all(re.match(r"\d{1,2}\.\d{1,2}\W", start) for start in (previous["text"], text))):
            joined = previous["text"]
            if re.search(r"\w-$", joined) and re.match(r"[a-zçğıöşü]", text):
                previous["text"] = joined[:-1] + text
            elif re.search(r"\w-$", joined):
                previous["text"] = joined + text
            else:
                # A word may go on here whose hyphen nobody saw. The dictionary will tell.
                previous["breaks"].append(len(joined))
                previous["text"] = f"{joined} {text}"
            previous["words"] += line["words"]
            previous["lines"] += 1
            previous["last_x1"], previous["last_y0"], previous["right"] = line["x1"], line["y0"], line["right"]
            if previous["lines"] == 2 and previous["label"] is None:
                previous["left"] = x0
            continue
        gap = line["y0"] - previous["last_y0"] if previous and not previous["heading"] else pitch
        continuation = hanging if hanging is not None else x0
        # A first line indented by a few letters wraps back to the margin.
        if hanging is None and 0 < x0 - text_left <= 3 * body:
            continuation = margin_left
        # 'EXAMPLE 12 Show that...': the label sticks out, the next line does not.
        elif hanging is None and not heading and x0 < text_left - 1.5 * body and any(
                abs(word["x0"] - text_left) < body for word in line["words"][1:]):
            continuation = margin_left
        if (heading and previous and previous["heading"] == heading and abs(x0 - previous["left"]) <= 0.8 * body
                and 0 < line["y0"] - previous["last_y0"] < 1.7 * line["height"] and previous["lines"] == 1
                and previous["last_x1"] > line["x0"] + 0.4 * text_width):
            # A heading that takes two lines.
            previous["text"] += " " + text
            previous["words"] += line["words"]
            previous["lines"], previous["last_y0"] = 2, line["y0"]
            continue
        previous = {
            "text": text, "heading": heading, "align": align, "tabs": tabs, "label": label,
            "left": continuation if hanging is not None else x0, "first": x0,
            # Extra room above, in points, rounded to 6 so equal gaps stay equal.
            "before": min(36, max(0, round((gap - pitch) / body * DOCX_FONT_PT / 6) * 6)),
            "simple": simple, "lines": 1, "last_x1": line["x1"], "last_y0": line["y0"],
            "continuation": continuation, "top": line["y0"], "right": line["right"], "breaks": [],
            "words": (line["words"][1:] if label and shown == "•" else []) or list(line["words"]),
        }
        paragraphs.append(previous)
    if paragraphs:
        paragraphs[0]["before"] = 0
    result = []
    for paragraph in paragraphs:
        left = first = 0
        if not paragraph["heading"] and not paragraph["align"]:
            left = max(0, twips(paragraph["left"]))
            first = max(-left, twips(paragraph["first"]) - twips(paragraph["left"]))
        tabs = paragraph["tabs"] + ([("left", left, None)] if paragraph["label"] else [])
        result.append({"text": paragraph["text"], "heading": paragraph["heading"], "formulas": formulas,
                       "align": paragraph["align"] or ("both" if paragraph["lines"] >= 2 else None),
                       "left": left, "first": first, "before": paragraph["before"], "breaks": paragraph["breaks"],
                       "tabs": sorted(tabs, key=lambda tab: tab[1])})
        if paragraph["label"] and re.fullmatch(NOTE_SIGN, paragraph["label"]):
            result[-1]["note"] = paragraph["label"]
    mend_section_numbers(result)
    for paragraph, source in zip(result, paragraphs):
        paragraph["styles"] = style_spans(paragraph["text"], source["words"])
        paragraph["doubts"] = style_spans(paragraph["text"], source["words"], "doubt")
        paragraph["hints"] = style_spans(paragraph["text"], source["words"], "hint")
        paragraph["doubts"] = merged_doubts(paragraph["doubts"], odd_places(paragraph["text"], formulas),
                                            [(start, end, "?") for start, end, _ in paragraph["hints"]])
        paragraph["colors"] = style_spans(paragraph["text"], source["words"], "color")
        inks = collections.Counter(word["color"] for word in source["words"] if re.search(r"\w", word["text"]))
        if paragraph["heading"] and inks and max(inks) and 2 * inks[""] <= sum(inks.values()):
            # A heading has one color, even where the light took it.
            paragraph["colors"] = [(0, len(paragraph["text"]), max((ink for ink in inks if ink), key=inks.get))]
        paragraph["box"] = word_box(source["words"], size)
        paragraph["words"] = list(dict.fromkeys(numbers[word["index"]] for word in source["words"]))
    tops = [paragraph["top"] for paragraph in paragraphs]
    written_down = list(result)
    for top, paragraph in pictures[::-1]:
        # Before the first paragraph below its top; text beside a picture follows it.
        place = next((i for i, other in enumerate(tops) if other > top - 0.7 * body), len(tops))
        if place < len(result) and not result[place]["heading"]:
            # The room above it was the picture.
            result[place]["before"] = 6 if "table" in paragraph else min(6, result[place]["before"])
        result.insert(place, paragraph)
        tops.insert(place, top)
    owner = {id(word): paragraph for paragraph, source in zip(written_down, paragraphs) for word in source["words"]}
    for items in beside:
        found = [pictures[item][1] if isinstance(item, int) else next((owner[id(word)] for word in item["words"] if id(word) in owner), None) for item in items]
        found = [paragraph for i, paragraph in enumerate(found) if paragraph is not None and not any(paragraph is other for other in found[:i])]
        moving = [paragraph for paragraph in found if any(paragraph is block for _, block in pictures)]
        texts = [paragraph for paragraph in found if not any(paragraph is block for block in moving)]
        if not texts:
            continue
        result = [paragraph for paragraph in result if not any(paragraph is block for block in moving)]
        place = next(i for i, paragraph in enumerate(result) if paragraph is texts[0])
        result[place:place + len(texts)] = found
    for zone, text, align, found in running:
        result.append({"text": text, "heading": 0, "formulas": formulas, "align": align, "left": 0,
                       "first": 0, "before": 0, "tabs": [], "zone": zone, "styles": style_spans(text, found),
                       "doubts": style_spans(text, found, "doubt"), "colors": style_spans(text, found, "color"), "box": word_box(found, size),
                       "words": list(dict.fromkeys(numbers[word["index"]] for word in found))})
    return result


def mend_section_numbers(paragraphs):
    """Tesseract drops the tiny dot of '6.3' in a table of contents. Put it back
    where the neighbors vouch for it: between 6.2 and 6.4, '63' can only be 6.3."""
    if sum(any(tab[2] == "dot" for tab in paragraph["tabs"]) for paragraph in paragraphs) < 3:
        return
    rows = [(paragraph, re.match(r"(\d{1,2}\.\d{1,2}|\d{1,4})(?=\t)", paragraph["text"]))
            for paragraph in paragraphs]
    rows = [[paragraph, match.group(1), None] for paragraph, match in rows if match]
    for row in rows:
        if "." in row[1]:
            row[2] = tuple(int(part) for part in row[1].split("."))
    # Down the page from a number that kept its dot, then up.
    for direction in (1, -1):
        known = None
        for row in rows[::direction]:
            if row[2] is None and known is not None:
                for cut in range(1, len(row[1])):
                    chapter, section = int(row[1][:cut]), int(row[1][cut:])
                    step = (section - known[1]) * direction
                    if row[1][cut] != "0" and (
                            (chapter == known[0] and 1 <= step <= 3)
                            or (direction == 1 and chapter == known[0] + 1 and 1 <= section <= 3)
                            or (direction == -1 and chapter == known[0] - 1 and known[1] == 1)):
                        row[2] = (chapter, section)
                        row[0]["text"] = f"{chapter}.{section}" + row[0]["text"][len(row[1]):]
                        break
            known = row[2] or known
    # A misread digit: '32' and '33' between 5.1 and 5.4, a '5' after 5.4, '94' before 9.2.
    for i, row in enumerate(rows):
        if row[2] is not None or not i:
            continue
        before = rows[i - 1][2]
        after = next((j for j in range(i + 1, len(rows)) if rows[j][2]), None)
        chapter, section = rows[after][2] if after else (0, 0)
        if before and before[0] == chapter and section - before[1] == after - i + 1:
            row[2] = (chapter, before[1] + 1)
        elif before and row[1] == str(before[0]):
            row[2] = (before[0], before[1] + 1)
        elif after == i + 1 and section == 2 and len(row[1]) > 1 and row[1].startswith(str(chapter)):
            row[2] = (chapter, 1)
        if row[2]:
            row[0]["text"] = "{}.{}".format(*row[2]) + row[0]["text"][len(row[1]):]
