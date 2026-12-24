def ruled_lines(ink, letter, upright):
    """Straight rules as [position at 0, slope, start, end], broken ones joined."""
    if upright:
        ink = ink.T
    # A rule may climb a little; made thicker, it still holds long level runs.
    thick = cv2.dilate(ink, np.ones((3, 1), np.uint8))
    runs = cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((1, round((2.5 if upright else 4) * letter)), np.uint8))
    runs = cv2.dilate(runs, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(runs, 8)
    pieces = []
    for i in range(1, count):
        x, y, wide, tall, _ = stats[i]
        if tall > 0.6 * letter + 0.04 * wide:
            continue
        ys, xs = np.nonzero(labels[y:y + tall, x:x + wide] == i)
        slope, offset = np.polyfit(xs + x, ys + y, 1) if wide > 6 * letter else (0.0, float(ys.mean() + y))
        pieces.append([float(offset), float(slope), int(x), int(x + wide)])
    lines = []
    for piece in sorted(pieces, key=lambda piece: piece[2]):
        for line in lines:
            joint = (line[3] + piece[2]) / 2
            # Over a short break only: a drawing further down may happen to line up.
            if piece[2] - line[3] < 3 * letter and abs(
                    line[0] + line[1] * joint - piece[0] - piece[1] * joint) < 0.5 * letter:
                # Keep the fit of the longer one.
                if piece[3] - piece[2] > line[3] - line[2]:
                    line[:2] = piece[:2]
                line[3] = max(line[3], piece[3])
                break
        else:
            lines.append(piece)
    return lines


def find_tables(view, words, formulas, args, dpi, bold=lambda number: False):
    """Tables: {"box" in page fractions, "columns" widths, "rows" of cells, "words" inside}.

    The rules give the columns and the bands; where a band holds several rows
    without rules between them, the lines of text tell them apart. Where no rules part
    the columns, open_tables looks for the gaps between them.
    """
    small, clean, letter, _ = view
    rows, columns = clean.shape
    ink = (clean < 190).astype(np.uint8)
    across, down = ruled_lines(ink, letter, False), ruled_lines(ink, letter, True)
    drawing = np.zeros((rows, columns), np.uint8)
    for lines, upright in ((across, False), (down, True)):
        for offset, slope, start, end in lines:
            ends = [(start, round(offset + slope * start)), (end, round(offset + slope * end))]
            cv2.line(drawing, *(point[::-1] if upright else point for point in ends), 1, 3)
    reach = max(3, round(0.8 * letter)) | 1
    _, groups = cv2.connectedComponents(cv2.dilate(drawing, np.ones((reach, reach), np.uint8)), connectivity=8)

    def group_of(line, upright):
        middle = (line[2] + line[3]) // 2
        place = int(np.clip(round(line[0] + line[1] * middle), 0, (columns if upright else rows) - 1))
        return groups[(middle, place) if upright else (place, middle)]

    # Without its rules, the page is text only.
    bare = np.where(clean > 215, 255, clean).astype(np.uint8)
    bare[cv2.dilate(drawing, np.ones((5, 5), np.uint8)) > 0] = 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats((bare < 170).astype(np.uint8), 8)
    # What shines through from the back of the sheet has no really dark spot.
    darkest = np.full(count, 255, np.uint8)
    np.minimum.at(darkest, labels.ravel(), bare.ravel())
    marks = [(x, y, wide, tall, x + wide / 2, y + tall / 2)
             for (x, y, wide, tall, area), dark in zip(stats[1:].tolist(), darkest[1:].tolist()) if area >= 4 and dark < 125]
    found, free = [], []
    for group in range(1, groups.max() + 1):
        rules = [line for line in across if group_of(line, False) == group]
        table = table_grid(rules, [line for line in down if group_of(line, True) == group], marks, letter)
        if table:
            found.append(table)
        else:
            free += rules
    elsewhere = [i for i, (_, x, y, w, h, _) in enumerate(words) if not any(
        x0 <= (x + w / 2) * columns <= x1 and y0 <= (y + h / 2) * rows <= y1 for x0, y0, x1, y1 in (table["box"] for table in found))]
    if elsewhere:
        # Alone on its row, a rule was erased along with the dot leaders.
        free += [rule for rule in ruled_lines((scan_image(small) < 190).astype(np.uint8), letter, False)
                 if all(abs(rule[0] - other[0]) > letter for other in across)]
        for rules, gaps in open_tables(free, [words[i] for i in elsewhere], lambda i: bold(elsewhere[i]), letter, rows, columns):
            table = table_grid(rules, gaps, marks, letter)
            if table:
                found.append(table)
    if found:
        read_cells(found, bare, letter, words, formulas, args, dpi)
    for table in found:
        x0, y0, x1, y1 = table["box"]
        table["words"] = [i for i, (_, x, y, w, h, _) in enumerate(words)
                          if x0 <= (x + w / 2) * columns <= x1 and y0 <= (y + h / 2) * rows <= y1]
        table["box"] = x0 / columns, y0 / rows, x1 / columns, y1 / rows
    return found


def open_tables(across, words, bold, letter, rows, columns):
    """Tables without rules between their columns, as (rules across, unseen rules down).

    Where the same gaps run down through several lines, columns stand between them.
    `across` are the rules that belong to no other table; `bold` tells which words are.
    """
    boxes = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows, i) for i, (_, x, y, w, h, _) in enumerate(words)]
    # Specks along the rim of the page would make a column of their own.
    boxes = [box for box in boxes if re.search(r"[\w\ue000-\uf8ff+×✓✔–—-]", words[box[4]][0])]
    lines = []
    for box in sorted(boxes, key=lambda box: box[1] + box[3]):
        middle = (box[1] + box[3]) / 2
        if lines and middle - statistics.median((b[1] + b[3]) / 2 for b in lines[-1]) < 0.8 * letter:
            lines[-1].append(box)
        else:
            lines.append([box])
    lines = [sorted(line) for line in lines]
    middles = [statistics.median((b[1] + b[3]) / 2 for b in line) for line in lines]
    pitch = statistics.median(b - a for a, b in zip(middles, middles[1:])) if len(lines) > 1 else 0

    def gaps(block, least):
        """The gaps that run down through all of these lines: (start, end)."""
        block = [list(line) for line in block]
        while all(block):
            left, right = min(line[0][0] for line in block), max(b[2] for line in block for b in line)
            busy = np.zeros(int(right - left) + 2, int)
            for line in block:
                own = np.zeros(len(busy), bool)
                for b in line:
                    own[int(b[0] - left):int(b[2] - left) + 1] = True
                busy += own
            edges = np.flatnonzero(np.diff(np.concatenate([[0], busy == 0, [0]])))
            found = [(left + a, left + b) for a, b in zip(edges[::2], edges[1::2])
                     if a > 0 and b < len(busy) - 1 and b - a >= least]
            # Every column has something to say on most lines.
            sides = [left - 1] + [(a + b) / 2 for a, b in found] + [right + 1]
            held = [[[box for box in line if a < (box[0] + box[2]) / 2 < b] for line in block] for a, b in zip(sides, sides[1:])]
            poor = next((n for n, column in enumerate(held) if sum(map(bool, column)) < 0.5 * len(block)), None)
            if poor is None or not found:
                return found
            crumbs = [box for line in held[poor] for box in line]
            if poor in (0, len(held) - 1) and all(len(words[box[4]][0]) <= 2 for box in crumbs):
                block = [[box for box in line if box not in crumbs] for line in block]
                continue
            return []
        return []

    def text(line, low, high):
        return " ".join(words[b[4]][0] for b in line if low < (b[0] + b[2]) / 2 < high)

    def listing(block):
        """Titles and page numbers that grow: contents, which keep their dots and tabs."""
        entries = [re.fullmatch(r"\W*[\d.]*\s*(.*?)\W*(\d{1,4})\W*", text(line, -math.inf, math.inf)) for line in block]
        numbers = [int(entry[2]) for entry in entries if entry]
        titles = "".join(entry[1] for entry in entries if entry)
        return (len(numbers) >= 0.5 * len(block)
                and sum(a <= b for a, b in zip(numbers, numbers[1:])) >= 0.7 * (len(numbers) - 1)
                and sum(map(str.isalpha, titles)) > max(5 * len(numbers), 5 * sum(map(str.isdigit, titles))))

    def unseen(found, top, bottom):
        return [[(a + b) / 2, 0.0, top, bottom, True] for a, b in found]

    tables, used = [], []
    # Rules above, below and under the header, none between the columns.
    long_rules = sorted((line for line in across if line[3] - line[2] > 10 * letter), key=lambda line: line[0])
    sets = []
    for rule in long_rules:
        for same in sets:
            if abs(same[0][2] - rule[2]) < 2 * letter and abs(same[0][3] - rule[3]) < 2 * letter:
                same.append(rule)
                break
        else:
            sets.append([rule])
    for rules in sets:
        # The rule under the running head may be as long as those of the table.
        spans = sorted(((a, b) for a in range(len(rules)) for b in range(a + 1, len(rules))), key=lambda span: span[0] - span[1])
        for a, b in spans:
            top, bottom = (rule[0] + rule[1] * (rule[2] + rule[3]) / 2 for rule in (rules[a], rules[b]))
            if any(top < end and bottom > start for start, end in used):
                continue
            block = [[box for box in line if rules[a][2] - letter < (box[0] + box[2]) / 2 < rules[a][3] + letter]
                     for line, middle in zip(lines, middles) if top < middle < bottom]
            block = [line for line in block if line]
            if len(block) < 2 or b - a == 1 and (len(block) < 3 or bottom - top > 0.6 * rows):
                continue
            found = gaps(block, 1.2 * letter)
            for skip in range(2 if len(block) > 3 else 0):
                # A title, or a heading over two columns, may stand in a gap or cross it.
                pieces = 1 + sum(b[0] - a[2] > 2 * letter for a, b in zip(block[skip], block[skip][1:]))
                others = gaps(block[:skip] + block[skip + 1:], 1.2 * letter)
                if pieces <= len(others) and len(others) >= len(found):
                    found = others
            if found and not listing(block):
                tables.append((rules[a:b + 1], unseen(found, top, bottom)))
                used.append((top, bottom))
    # Nothing but white space.
    start = 0
    while start < len(lines):
        end = start
        split = [sum(b[0] - a[2] > 2 * letter for a, b in zip(line, line[1:])) for line in lines]
        while end < len(lines) and (end == start or middles[end] - middles[end - 1] < 2.2 * pitch) and not any(
                top < middles[end] < bottom for top, bottom in used) and (
                split[end] or end > start and lines[end][0][0] > lines[start][0][0] + 3 * letter):
            end += 1
        if end - start > 3 and listing(lines[start:end]):
            start = end
            continue
        # The longest stretch of it whose gaps line up.
        for stop in range(end, start + 3, -1):
            block = lines[start:stop]
            if listing(block):
                end = stop
                break
            found = gaps(block, 1.5 * letter) if len(block) <= 30 else []
            if not found or not split[start]:
                continue
            first = [text(line, -math.inf, found[0][1]) for line in block]
            # Two columns are more often a list, or steps with remarks, than a table.
            headed = len(found) > 1 or all(bold(b[4]) for b in lines[start]) and not any(
                all(bold(b[4]) for b in line) for line in block[1:])
            labels = sum(bool(ENUMERATOR.fullmatch(cell) or cell in BULLETS | BULLET_LOOKALIKES) for cell in first)
            if not headed or len(found) < 2 and labels > 0.5 * len(block):
                continue
            top, bottom = min(b[1] for b in block[0]) - 0.4 * letter, max(b[3] for b in block[-1]) + 0.4 * letter
            left, right = min(line[0][0] for line in block), max(b[2] for line in block for b in line)
            tables.append(([[y, 0.0, left - 0.4 * letter, right + 0.4 * letter, True] for y in (top, bottom)],
                           unseen(found, top, bottom)))
            end = stop
            break
        else:
            end = start + 1
        start = max(end, start + 1)
    return tables


def table_grid(across, down, marks, letter):
    """The cells of one ruled table, or None when the rules are a frame or a drawing."""
    unseen = all(line[4:] for line in down)
    if len(across) < 2 or not down or len(across) + len(down) < 4 and not unseen:
        return None
    x0, x1 = min(line[2] for line in across), max(line[3] for line in across)
    y0, y1 = min(line[2] for line in down), max(line[3] for line in down)
    middle_x, middle_y = (x0 + x1) / 2, (y0 + y1) / 2

    def borders(lines, middle, low, high):
        lines = sorted(lines, key=lambda line: line[0] + line[1] * middle)
        merged = []
        for line in lines:
            place = line[0] + line[1] * middle
            if merged and place - (merged[-1][0][0] + merged[-1][0][1] * middle) < 0.9 * letter:
                merged[-1].append(line)
            else:
                merged.append([line])
        # Open sides: the rules across end where the table does.
        if merged[0][0][0] + merged[0][0][1] * middle - low > 1.5 * letter:
            merged.insert(0, [[low, 0.0, 0, 0]])
        if high - merged[-1][0][0] - merged[-1][0][1] * middle > 1.5 * letter:
            merged.append([[high, 0.0, 0, 0]])
        return merged

    ys, xs = borders(across, middle_x, y0, y1), borders(down, middle_y, x0, x1)
    if unseen:
        # The first and the last rule across are the edges, however tight the text.
        xs = [border for border in xs if x0 < border[0][0] < x1]
        xs = [[[x0, 0.0, 0, 0]], *xs, [[x1, 0.0, 0, 0]]]
    if len(xs) < 3:
        return None

    def at(border, where):
        return border[0][0] + border[0][1] * where

    def drawn(border, start, end):
        """How much of this stretch the rule runs along."""
        return sum(max(0, min(end, line[3]) - max(start, line[2])) for line in border if not line[4:]) / max(1, end - start)

    def crossed(column, band):
        """Whether text runs over this unseen border: a heading for both columns."""
        place = at(xs[column], (at(ys[band], middle_x) + at(ys[band + 1], middle_x)) / 2)
        near = [mark for side in (column - 1, column) for mark in held.get((band, side), ()) if mark[3] >= 0.4 * letter]
        for mark in near:
            for other in near:
                if mark[4] < place <= other[4] and other[0] - mark[0] - mark[2] < 0.9 * letter and abs(mark[5] - other[5]) < 0.7 * letter:
                    return True
        return False

    top, bottom, left, right = at(ys[0], middle_x), at(ys[-1], middle_x), at(xs[0], middle_y), at(xs[-1], middle_y)
    inside = [mark for mark in marks if left - letter < mark[4] < right + letter and top < mark[5] < bottom]
    glyphs = [mark for mark in inside if 0.5 * letter <= mark[3] <= 2.2 * letter]
    big = [mark for mark in inside if mark[3] > 2.2 * letter or mark[2] > 12 * letter]
    if len(glyphs) < 4 or len(big) > 0.05 * len(glyphs):
        return None
    bands, width = len(ys) - 1, len(xs) - 1
    # What stands in each cell of the rules' grid, line by line.
    held = {}
    for mark in inside:
        band = next((i for i in range(bands) if at(ys[i], mark[4]) <= mark[5] < at(ys[i + 1], mark[4])), None)
        column = next((i for i in range(width) if at(xs[i], mark[5]) <= mark[4] < at(xs[i + 1], mark[5])), None)
        if band is not None and column is not None:
            held.setdefault((band, column), []).append(mark)
    grid, above_single = [], False
    for band in range(bands):
        # A cell spans the columns no rule separates.
        cells = []
        start, end = at(ys[band], middle_x), at(ys[band + 1], middle_x)
        for column in range(width):
            if column and (crossed(column, band) if unseen else drawn(xs[column], start, end) < 0.3):
                cells[-1]["span"] += 1
            else:
                cells.append({"column": column, "span": 1})
        lines = {}
        for number, cell in enumerate(cells):
            cell["x0"] = at(xs[cell["column"]], (start + end) / 2)
            cell["x1"] = at(xs[cell["column"] + cell["span"]], (start + end) / 2)
            glyphs_here = [m for c in range(cell["column"], cell["column"] + cell["span"]) for m in held.get((band, c), ())]
            texts = []
            # Letters make the lines; dots, commas and accents join the nearest one.
            tall = [mark for mark in glyphs_here if mark[3] >= 0.65 * letter]
            for mark in sorted(tall or [mark for mark in glyphs_here if mark[2] >= 0.4 * letter], key=lambda mark: mark[5]):
                if texts and mark[5] - statistics.median(m[5] for m in texts[-1]["marks"]) < 0.7 * letter:
                    texts[-1]["marks"].append(mark)
                else:
                    texts.append({"marks": [mark]})
            for text in texts:
                text["mid"] = statistics.median(mark[5] for mark in text["marks"])
            for mark in glyphs_here if tall else ():
                if mark[3] < 0.65 * letter:
                    nearest = min(texts, key=lambda text: abs(text["mid"] - mark[5]))
                    if abs(nearest["mid"] - mark[5]) < 1.2 * letter:
                        nearest["marks"].append(mark)
            for text in texts:
                text["x0"], text["x1"] = min(m[0] for m in text["marks"]), max(m[0] + m[2] for m in text["marks"])
                text["y0"], text["y1"] = min(m[1] for m in text["marks"]), max(m[1] + m[3] for m in text["marks"])
                gaps = sorted(text["marks"])
                text["first"] = next((b[0] for a, b in zip(gaps, gaps[1:])
                                      if b[0] - a[0] - a[2] > 0.45 * letter), text["x1"]) - text["x0"]
                lines.setdefault(number, []).append(text)
        # The same line of text across the cells.
        levels = []
        for number, texts in lines.items():
            for text in texts:
                level = next((level for level in levels if abs(level["mid"] - text["mid"]) < 0.7 * letter), None)
                if level is None:
                    levels.append(level := {"mid": text["mid"], "texts": {}})
                level["texts"].setdefault(number, []).append(text)
        levels.sort(key=lambda level: level["mid"])
        # A line starts a new row unless all of it only wraps the line above.
        entries = []
        split = len(levels) > 2 or bands <= 2
        for i, level in enumerate(levels):
            wraps = i > 0 and all(
                number in levels[i - 1]["texts"]
                and levels[i - 1]["texts"][number][-1]["x1"] + 0.5 * letter + texts[0]["first"] > cells[number]["x1"] - 0.8 * letter
                for number, texts in level["texts"].items())
            if unseen and wraps:
                # Without rules only a line that leaves the first column empty can be a wrapped one.
                wraps = 0 not in level["texts"] and len(level["texts"]) == 1 and all(
                    levels[i - 1]["texts"][number][-1]["x1"] - levels[i - 1]["texts"][number][-1]["x0"] > 8 * letter
                    for number in level["texts"])
            if entries and (wraps or not split):
                entries[-1].append((level, wraps))
            else:
                entries.append([(level, False)])
        above = grid[-1] if grid else []
        single = len(entries) <= 1
        for i, entry in enumerate(entries or [[]]):
            grid.append([{
                "span": cell["span"], "column": cell["column"], "x0": cell["x0"], "x1": cell["x1"],
                "lines": [(text, wraps) for level, wraps in entry for text in level["texts"].get(number, ())],
                "top": i == 0 and drawn(ys[band], cell["x0"], cell["x1"]) > 0.6,
                "bottom": i == max(0, len(entries) - 1) and drawn(ys[band + 1], cell["x0"], cell["x1"]) > 0.6,
                "left": drawn(xs[cell["column"]], start, end) > 0.6,
                "right": drawn(xs[cell["column"] + cell["span"]], start, end) > 0.6,
                "merged": False,
            } for number, cell in enumerate(cells)])
        # Where the rule above stops short of a cell, it goes on from the one above.
        gaps = [drawn(ys[band], cell["x0"], cell["x1"]) < 0.2 for cell in cells]
        if band and single and above_single and not all(gaps):
            for cell, gap in zip(grid[-1], gaps):
                upper = next((other for other in above if (other["column"], other["span"]) == (cell["column"], cell["span"])), None)
                if gap and upper:
                    cell["merged"] = True
                    first = upper.get("first", upper)
                    cell["first"] = first
                    first["lines"] += cell["lines"]
                    cell["lines"] = []
        above_single = single
    cells = [cell for row in grid for cell in row if not cell["merged"]]
    filled = [cell for cell in cells if cell["lines"]]
    if len(grid) < 2 or len(filled) < 0.4 * len(cells) or len({cell["column"] for cell in filled}) < 2:
        return None
    return {"box": (left, top, right, bottom), "rows": grid,
            "columns": [at(b, middle_y) - at(a, middle_y) for a, b in zip(xs, xs[1:])], "letter": letter}


def read_cells(tables, bare, letter, words, formulas, args, dpi):
    """Read every line of every cell by itself: without its rules and neighbors
    Tesseract makes fewer mistakes, and it no longer skips lone letters."""

    def spelled(text):
        """The formulas in it as plain letters, commands and all."""
        def letters(mark):
            number = ord(mark.group()) - FORMULA_MARK
            latex = formulas[number][2] if number < len(formulas) else ""
            return re.sub(r"\\(?:math|text)[a-z]*|\\[a-z]*style|\\(?:rm|bf|it|sf|tt)\b|[\s{}~]", "", latex).lstrip("_^")
        return FORMULA_MARKS.sub(letters, text)

    def bald(text):
        return "".join(ch for ch in unicodedata.normalize("NFD", text.replace("ı", "i")) if not unicodedata.combining(ch))

    rows, columns = bare.shape
    lines = [line for table in tables for row in table["rows"] for cell in row for line, _ in cell["lines"]]
    pad = max(2, round(0.4 * letter))
    patches = [(max(0, line["x0"] - pad), max(0, line["y0"] - pad), min(columns, line["x1"] + pad), min(rows, line["y1"] + pad))
               for line in lines]
    again = [[] for _ in lines]
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        for i, text, *_, confidence in read_patches(patches, bare, letter, args, dpi, directory, zoom=2):
            again[i].append((text, confidence))
    # What the whole page gave, each word to the line nearest to it.
    before = [[] for _ in lines]
    for word in words:
        x, y = (word[1] + word[3] / 2) * columns, (word[2] + word[4] / 2) * rows
        near = [(abs((y0 + y1) / 2 - y), i) for i, (x0, y0, x1, y1) in enumerate(patches) if x0 <= x <= x1 and y0 <= y <= y1]
        if near:
            before[min(near)[1]].append(word)
    for line, reading, known in zip(lines, again, before):
        known = " ".join(word[0] for word in sorted(known, key=lambda word: word[1]))
        plain = spelled(known)
        text = " ".join(text for text, _ in reading)
        sure = min((confidence for _, confidence in reading), default=0)
        letters = sum(ch.isalpha() for ch in plain)
        if len(plain.split()) > len(text.split()) and len(plain.replace(" ", "")) == len(text.replace(" ", "")):
            text = plain  # 'pveq' was 'p ve q'
        if FORMULA_MARKS.search(known) and re.search(r"[^\w\s.,()-]|[A-Za-z]\(", plain):
            line["text"] = known  # a formula worth the name
        elif bald(plain) == bald(text):
            line["text"] = max(plain, text, key=lambda text: len(unicodedata.normalize("NFD", text)) + text.count("ı"))
        elif letters >= 6 and letters >= 0.6 * len(plain) and len(plain) >= 0.7 * len(text):
            line["text"] = plain  # words read well among other words; numbers do better alone
        elif sure >= 75 or (sure >= 30 and not plain):
            line["text"] = text
        else:
            line["text"] = plain
        line["doubt"] = bool(line["text"]) and bald(plain) != bald(text) and sure < 85 and not FORMULA_MARKS.search(line["text"])
        # Alone in its cell, a Y looks like a yen to Tesseract.
        line["text"] = {"¥": "Y", "|": "1"}.get(line["text"], line["text"])
    # A row of smudges.
    for table in tables:
        table["rows"] = [row for i, row in enumerate(table["rows"])
                         if any(cell["merged"] or cell["top"] or cell["bottom"] or any(line["text"] for line, _ in cell["lines"])
                                for cell in row)]
