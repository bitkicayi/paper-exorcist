# ---------------------------------------------------------------------------
# Pages in two columns with a rule between them, such as exam papers. Tesseract
# reads such a page line by line across the rule whenever the lines of both
# columns happen to stand level.


def column_rule(view):
    """The upright rule, solid or dashed, that parts two columns of text:
    (first row, last row, its place across at each row, letter height) in pixels of
    `view`, a reading_view. None on every other page."""
    colors, _, letter, _ = view
    gray = cv2.cvtColor(colors, cv2.COLOR_RGB2GRAY)
    rows, columns = gray.shape
    if rows < 30 * letter or columns < 30 * letter:
        return None
    # Dashes melt into a rule, and only what is darker than the paper on both sides counts.
    soft = cv2.blur(gray.astype(np.float32), (1, int(1.5 * letter) | 1))
    away = round(0.45 * letter)
    paper = np.maximum(np.minimum(np.roll(soft, away, 1), np.roll(soft, -away, 1)), 1)
    dark = 1 - soft / paper
    dark[:, :away] = dark[:, -away:] = 0
    dark = (cv2.dilate(dark, np.ones((1, 3), np.uint8)) > 0.035).astype(np.int32)
    level = np.arange(rows)
    best = None
    for slope in np.arange(-0.08, 0.081, 0.005):
        places = np.arange(0.25 * columns, 0.75 * columns, 2)
        across = np.rint(places[:, None] + slope * (level - rows / 2)).astype(int)
        seen = dark[level, across.clip(0, columns - 1)].sum(axis=1)
        number = int(seen.argmax())
        if best is None or seen[number] > best[0]:
            best = int(seen[number]), places[number], slope
    _, place, slope = best
    across = place + slope * (level - rows / 2)
    # From where to where it runs: a gap costs three times what it is long.
    total, start, run = 0, 0, (0, 0, 0)
    for row, seen in enumerate(dark[level, np.rint(across).astype(int).clip(0, columns - 1)]):
        total += 1 if seen else -3
        if total <= 0:
            total, start = 0, row + 1
        run = max(run, (total, start, row), key=lambda found: found[0])
    _, top, bottom = run
    if bottom - top < 0.5 * rows:
        return None
    # No letter stands on it, apart from an address printed along it, and no rule of a table crosses it.
    ink = (even_ink(colors, letter) < 128).astype(np.uint8)
    reach = round(1.5 * letter)
    beside = np.rint(across).astype(int)[:, None] + np.arange(-reach, reach + 1)
    band = cv2.dilate(ink, np.ones((3, 1), np.uint8))[level[:, None], beside.clip(0, columns - 1)]
    crossed = band[top + reach:bottom - reach].mean(axis=1) > 0.9
    marks = cv2.connectedComponentsWithStats(ink, 8)[2][1:].astype(float)
    left_all, high_all, wide_all, tall_all = marks[:, :4].T
    middle_all = middle = high_all + tall_all / 2
    marks = marks[(middle > top) & (middle < bottom)]
    left, high, wide, tall = marks[:, 0], marks[:, 1], marks[:, 2], marks[:, 3]
    here = np.interp(high + tall / 2, level, across)
    letters = (tall > 0.5 * letter) & (tall < 2.2 * letter) & (wide < 4 * letter)
    sides = left + wide < here - 0.3 * letter, left > here + 0.3 * letter
    over = letters & ~sides[0] & ~sides[1] & (np.maximum(here - left, left + wide - here) > 0.9 * letter)
    # Nor is it made of the stems of letters that happen to stand below each other, line after
    # line. The letters of an address stand on it as well, but all in one place.
    stems = np.sort(high[(tall > 0.5 * letter) & (tall < 2.2 * letter) & (wide > 0.3 * letter) & (left < here + 0.15 * letter) & (left + wide > here - 0.15 * letter)])
    if len(stems) > 4 and np.percentile(stems, 90) - np.percentile(stems, 10) > 0.4 * (bottom - top):
        return None
    # Dashes follow each other closer than the lines of a text do: l below l is no rule.
    # And the ink of a rule covers most of it.
    dashes = (wide <= 0.5 * letter) & (np.abs(left + wide / 2 - here) < 0.4 * letter)
    if tall[dashes].sum() < 0.4 * (bottom - top):
        return None
    starts = np.sort(high[dashes])
    steps = np.diff(starts)
    steps = np.diff(starts[np.r_[True, steps > 0.4 * letter]])
    if tall[dashes].max() < 3 * letter and len(steps) and np.median(steps) > 1.2 * letter:
        return None
    lines = [len(np.unique(np.round((high + tall)[letters & side] / (1.2 * letter)))) for side in sides]
    if crossed.any() or over.sum() > 2 or min((letters & side).sum() for side in sides) < 40 or min(lines) < 6:
        return None
    # A column may begin a line above the rule or end below it: as far as nothing stands across the
    # gap between them. The cut goes through the first bare row on the way back.
    text = letters & (sides[0] | sides[1])
    # Only the letters count, not the shadow of the fold or the rule itself.
    # Nor the text of the page beside this one.
    first, last = np.percentile(left[text], 4), np.percentile((left + wide)[text], 96)
    full = np.zeros(rows, bool)
    numbers = (tall_all > 0.5 * letter) & (tall_all < 2.2 * letter) & (wide_all < 4 * letter) & (left_all > first - letter) & (
        left_all + wide_all < last + letter) & (np.abs(left_all + wide_all / 2 - np.interp(middle_all, level, across)) > 0.5 * letter)
    for start, size in zip(high_all[numbers].astype(int), tall_all[numbers].astype(int)):
        full[start:start + size] = True
    near = np.abs(np.arange(-reach, reach + 1))
    gap = ink[level[:, None], beside[:, (near > 0.35 * letter) & (near < 0.8 * letter)].clip(0, columns - 1)].any(axis=1)

    def cut(edge, step):
        # The rule itself may fade a little before it ends.
        row = int(edge + step * 0.5 * letter)
        while 0 < row < rows - 1 and abs(row - edge) < 3.5 * letter and not gap[row]:
            row += step
        while row != edge and full[row]:
            row -= step
        return row

    top = cut(top, -1)
    bottom = cut(bottom, 1) if bottom < rows - 2 * letter else rows
    return top / rows, bottom / rows, place / columns, slope * rows / columns


def column_edge(rule, height):
    """Where the rule stands across the page at this height, all in page fractions."""
    return rule[2] + rule[3] * (height - 0.5)


def without_column_rule(rgb, rule, letter):
    """The page without the rule between its columns, and without what is printed along it.
    `letter` is the letter height in pixels."""
    rows, columns = rgb.shape[:2]
    first, last = max(0, int(rule[0] * rows)), math.ceil(rule[1] * rows)
    level = np.arange(first, last)
    across = np.rint(column_edge(rule, level / rows) * columns).astype(int)
    reach = round(1.1 * letter)
    places = (across[:, None] + np.arange(-reach, reach + 1)).clip(0, columns - 1)
    band = rgb[level[:, None], places]
    gray = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY)
    size = round(2 * letter) | 1
    paper = np.percentile(gray, 80, axis=1).astype(np.float32)
    paper = cv2.blur(cv2.morphologyEx(paper[:, None], cv2.MORPH_CLOSE, np.ones((size, 1), np.uint8)), (1, size))
    ink = (gray < 0.93 * paper).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    # What reaches the rim of the band is a letter of the text beside it.
    gone = (stats[:, 0] > 0) & (stats[:, 0] + stats[:, 2] < band.shape[1])
    gone[0] = False
    mask = cv2.dilate(gone[labels].astype(np.uint8), np.ones((5, 5), np.uint8))
    mask[:, reach - round(0.2 * letter):reach + round(0.2 * letter) + 1] = 1
    bare = np.stack([np.percentile(band[row:row + 8], 80, axis=(0, 1)) for row in range(0, len(band), 8)]).astype(np.float32)
    bare = cv2.resize(cv2.blur(cv2.morphologyEx(bare[:, None], cv2.MORPH_CLOSE, np.ones((9, 1), np.uint8)), (1, 9)).reshape(-1, 1, 3), (1, len(band)))
    clean = rgb.copy()
    clean[level[:, None], places] = np.where(mask[..., None] > 0, bare.reshape(-1, 1, 3), band).astype(np.uint8)
    return clean


def column_part(word):
    """0 for what stands above the columns, 1 and 2 for them, 3 for what follows below; None on a page without."""
    part, mark, _ = str(word[5][1]).partition("|")
    return int(part) if mark else None


def in_columns(words, rule):
    """The words with the column they belong to in the key of their line, line below line."""
    result = []
    for word in words:
        # The edge of the paper and what is left of the rule.
        if re.fullmatch(r"[|¦!]+", word[0]):
            continue
        # Specks beside a word: 'A)_', 'was_'.
        word = (word[0].strip("_") or word[0], *word[1:])
        if column_part(word) is None:
            middle = word[2] + word[4] / 2
            part = 0 if middle < rule[0] else 3 if middle > rule[1] else 1 if word[1] + word[3] / 2 < column_edge(rule, middle) else 2
            word = (*word[:5], (word[5][0], f"{part}|{word[5][1]}", *word[5][2:]))
        result.append(word)
    # Tesseract sorts its blocks in its own way; in a column they stand below each other.
    lines = {}
    for word in result:
        lines.setdefault(word[5], []).append(word[2] + word[4] / 2)
    return sorted(result, key=lambda word: (column_part(word), float(np.median(lines[word[5]]))) if column_part(word) in (1, 2) else (column_part(word), 0))


def read_columns(path, args, psm, dpi, language, rule):
    """run_tesseract, one column after the other where a page has a `rule` between them."""
    if not rule:
        yield from run_tesseract(path, args, psm, dpi, language)
        return
    with Image.open(path) as image:
        page = np.asarray(image.convert("L"))
    rows, columns = page.shape
    top, bottom = round(rule[0] * rows), round(rule[1] * rows)
    edge = column_edge(rule, np.arange(rows) / rows)[:, None] * columns
    for part, (first, last) in enumerate(((0, top), (top, bottom), (top, bottom), (bottom, rows))):
        view = page[first:last]
        if part in (1, 2):
            here = np.arange(columns) < edge[first:last]
            view = np.where(here if part == 1 else ~here, view, 255).astype(np.uint8)
        if view.shape[0] < 10 or (view < 128).sum() < 30:
            continue
        # Bare paper around it, as around a page.
        used = np.flatnonzero((view < 128).any(axis=0))
        left, right = max(0, used[0] - 40), min(columns, used[-1] + 41)
        piece = Path(path).with_name(f"column{part}.pnm")
        Image.fromarray(np.ascontiguousarray(np.pad(view[:, left:right], ((20, 20), (0, 0)), constant_values=255))).save(piece, format="PPM")
        for text, x, y, width, height, line, sure in run_tesseract(piece, args, psm, dpi, language):
            yield text, x + left, max(0, y + first - 20), width, height, (line[0], f"{part}|{line[1]}", *line[2:]), sure


def question_numbers(words, rgb, rule, letter, args, dpi):
    """The words with the numbers of the questions, which hang in the margin of a column, read
    once more by themselves. Often they are printed in a pale color with the back of the sheet
    shining through beside them, and go missing or become other numbers. The answers, A) to E),
    tell where the margin is. `letter` is the letter height in pixels."""
    rows, columns = rgb.shape[:2]
    # A colored number is darkest in one of the three colors.
    dark = rgb.min(axis=2)
    spots, patches = [], []
    for part in (1, 2):
        def is_here(word):
            middle = word[2] + word[4] / 2
            return rule[0] < middle < rule[1] and (word[1] + word[3] / 2 < column_edge(rule, middle)) == (part == 1)
        here = [word for word in words if is_here(word)]
        answers = [(word[2] * rows, word[1] * columns) for word in here if re.fullmatch(r"[A-E]\)", word[0])]
        if len(answers) < 4:
            continue
        # The margin leans a little when the page does.
        down, left = np.array(answers).T
        close = np.abs(left - np.median(left)) < 3 * letter
        slope, start = np.polyfit(down[close], left[close], 1) if close.sum() > 3 and np.ptp(down[close]) > 0.2 * rows else (0, np.median(left))
        # One group of digits per place, darker by far than the back of the sheet.
        reach = round(5.5 * letter)
        top, bottom = max(0, int(rule[0] * rows)), min(rows, math.ceil(rule[1] * rows))
        edges = np.rint(start + slope * np.arange(top, bottom)).astype(int)
        places = (edges[:, None] + np.arange(-reach, -round(0.3 * letter))).clip(0, columns - 1)
        band = dark[np.arange(top, bottom)[:, None], places]
        paper = cv2.blur(cv2.morphologyEx(cv2.medianBlur(band, 5), cv2.MORPH_CLOSE, np.ones((round(2.5 * letter),) * 2, np.uint8)), (round(letter),) * 2)
        ink = (band < 0.72 * paper).astype(np.uint8)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        x, y, wide, tall, area = stats.T
        digits = (tall > 0.8 * letter) & (tall < 2 * letter) & (wide < 1.6 * letter) & (wide > 0.15 * letter) & (x > 0) & (area > 0.15 * wide * tall)
        digits[0] = False
        groups = cv2.connectedComponentsWithStats(cv2.dilate(digits[labels].astype(np.uint8), np.ones((1, round(0.7 * letter) | 1), np.uint8)), 8)[2][1:]
        for gx, gy, gw, gh, _ in groups.tolist():
            marks = [number for number in np.flatnonzero(digits) if gx <= x[number] + wide[number] / 2 <= gx + gw and gy <= y[number] + tall[number] / 2 <= gy + gh]
            if not 1 <= len(marks) <= 3 or gh > 2 * letter:
                continue
            x0, x1 = min(x[marks]), max(x[marks] + wide[marks])
            # The dot behind it: without one it is no number of a question.
            dots = (x >= x1 - 0.1 * letter) & (x < x1 + 0.7 * letter) & (wide < 0.55 * letter) & (tall < 0.7 * letter) & (tall > 0.1 * letter) & (
                np.abs(y + tall / 2 - gy - gh) < 0.4 * letter)
            dots[0] = False
            if not dots.any():
                continue
            shift = int(places[min(gy + gh // 2, len(places) - 1), 0])
            clean = np.where(cv2.dilate(np.isin(labels, marks).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0, band, 255)
            box = clean[max(0, gy - 3):gy + gh + 3, max(0, x0 - 3):x1 + 3].astype(np.float32)
            box = np.clip((box - box.min()) * 255 / max(1, 0.8 * np.median(paper[gy:gy + gh, x0:x1]) - box.min()), 0, 255).astype(np.uint8)
            end = max((x + wide)[dots])
            spots.append((part, (shift + x0) / columns, (top + gy) / rows, (end - x0) / columns, gh / rows))
            patches.append(box)
    if not patches:
        return words
    # On one sheet, a line each.
    tallest, widest = (max(box.shape[side] for box in patches) for side in (0, 1))
    sheet = np.full((tallest * len(patches), widest), 255, np.uint8)
    for number, box in enumerate(patches):
        sheet[number * tallest:number * tallest + box.shape[0], :box.shape[1]] = box
    found = {}
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        boxes = [(0, number * tallest, box.shape[1], number * tallest + box.shape[0]) for number, box in enumerate(patches)]
        for number, text, *_, sure in read_patches(boxes, sheet, letter, args, dpi, directory, 2 * OCR_LETTER_PX / letter, only="0123456789"):
            found.setdefault(number, []).append((text, sure))
    result = list(words)
    signs = "".join(word[0][-1] for word in words if re.fullmatch(r"\d{1,3}[.)]", word[0]))
    sign = ")" if signs.count(")") > signs.count(".") else "."
    for number, (part, x, y, width, height) in enumerate(spots):
        read = found.get(number, ())
        if len(read) != 1 or read[0][1] < 80:
            continue
        there = [word for word in result if min(word[1] + word[3], x + width) - max(word[1], x) > 0.3 * min(word[3], width)
                 and abs(word[2] + word[4] / 2 - y - height / 2) < 0.6 * max(height, word[4])]
        # Run together with the word behind it, it stays as it was read.
        if any(re.search(r"\w{3}|[^\W\d_]{2}", word[0]) for word in there):
            continue
        line = there[0][5] if there else (OVERLOOKED, f"number{number}", "0", "0")
        place = next(i for i, word in enumerate(result) if word is there[0]) if there else len(result)
        result = [word for word in result if not any(word is other for other in there)]
        result.insert(place, (read[0][0] + sign, x, y, width, height, line))
        # Left of the first column's numbers is only the page before this one.
        if part == 1:
            result = [word for word in result if not (word[1] + word[3] < x - 1.5 * letter / columns and abs(word[2] + word[4] / 2 - y - height / 2) < 1.5 * height)]
    return result


def column_paragraphs(words, size, formulas, figures, tables, styles):
    """page_paragraphs for a page in columns: each with margins of its own, one after the other."""
    spots = {}
    for word in words:
        spots.setdefault(column_part(word), []).append(word)
    boxes = {part: (min(word[1] for word in found), min(word[2] for word in found), max(word[1] + word[3] for word in found),
                    max(word[2] + word[4] for word in found)) for part, found in spots.items()}

    def nearest(box):
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return min(boxes, key=lambda part: max(boxes[part][0] - x, x - boxes[part][2], 0) + max(boxes[part][1] - y, y - boxes[part][3], 0))

    result = []
    for part in sorted(boxes):
        found = page_paragraphs(words, size, formulas, [figure for figure in figures if nearest(figure[0]) == part],
                                [table for table in tables if nearest(table["box"]) == part], styles, part)
        written = sum(len(paragraph["text"].split()) for paragraph in found)
        # A few words above the columns are the running head, a few below them the foot.
        if part in (0, 3) and written <= 9 and not any({"pictures", "table", "code"} & paragraph.keys() for paragraph in found) and (
                boxes[part][3] < 0.25 if part == 0 else boxes[part][1] > 0.8):
            for paragraph in found:
                middle = (paragraph["box"][0] + paragraph["box"][2]) / 2
                paragraph.update(text=paragraph["text"].replace("\t", " "), zone="footer" if part else "header", heading=0, left=0, first=0, before=0, tabs=[],
                                 align="left" if middle < 0.4 else "right" if middle > 0.6 else "center")
        result.append(found)
    # Word wants what belongs to the head and the foot of the page at the end.
    result = [paragraph for found in result for paragraph in found]
    return [paragraph for paragraph in result if "zone" not in paragraph] + [paragraph for paragraph in result if "zone" in paragraph]
