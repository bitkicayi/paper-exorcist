# ---------------------------------------------------------------------------
# Footnotes: small raised numbers or stars in the text, a rule near the foot of the page,
# and under it a note for each. Tesseract reads the small signs as quotes and question
# marks, but they stand where no quote stands, and the notes say which ones to expect.
RAISED_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
RAISED = str.maketrans("0123456789", RAISED_DIGITS)
LOWERED = str.maketrans(RAISED_DIGITS, "0123456789")
# No other star is one of these: a line may begin with an ordinary one.
STAR = "⁎"
NOTE_SIGN = rf"(?:[{RAISED_DIGITS}]{{1,3}}|{STAR}{{1,4}})"


# Letters this tall show a hairline, and the difference between a small 6 and a star.
NOTE_LETTER_PX = 30


def small_print(rgb):
    """What footnotes are looked for in: (evened ink, letter height, boxes of its marks as
    (left, top, right, bottom)), or None."""
    letter = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if letter is None:
        return None
    scale = min(1.0, NOTE_LETTER_PX / letter)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    clean = even_ink(small, letter)
    _, _, stats, _ = cv2.connectedComponentsWithStats((clean < 170).astype(np.uint8), 8)
    x, y, wide, tall, area = stats[1:].T
    return clean, letter, np.stack([x, y, x + wide, y + tall, area], axis=1).astype(np.float64)


def note_rule(letter, marks, rows):
    """The box of the rule over the footnotes, or None: a thin line of some length, with
    text above and nothing but smaller print below."""
    wide, tall = marks[:, 2] - marks[:, 0], marks[:, 3] - marks[:, 1]
    lines = marks[(wide > 6 * letter) & (tall < 0.4 * letter + 0.12 * wide) & (marks[:, 4] < 0.3 * letter * wide)]
    glyphs = marks[(tall > 0.6 * letter) & (tall < 2.2 * letter) & (wide < 2.5 * letter) & (wide > 0.1 * letter)]
    found = None
    for x0, y0, x1, y1, _ in lines[(lines[:, 1] > 0.25 * rows) & (lines[:, 3] < 0.97 * rows)]:
        near = (glyphs[:, 2] > x0 - 5 * letter) & (glyphs[:, 0] < max(x1, x0 + 20 * letter))
        above, below = glyphs[near & (glyphs[:, 3] < y0 + 0.3 * letter)], glyphs[near & (glyphs[:, 1] > y1 - 0.8 * letter)]
        if len(above) > 80 and len(below) > 5 and (
                np.percentile(below[:, 3] - below[:, 1], 30) < 0.95 * np.percentile(above[:, 3] - above[:, 1], 30)):
            # The lowest: a table above may have rules too.
            found = max(found or (0, 0), (x0, y0, x1, y1), key=lambda box: box[1])
    return found


def raised_groups(marks, letter):
    """What stands above the line right after a letter and has the size of a footnote sign, as
    (box, number of stars or 0). A small 6 ends between the foot and the middle of the letters,
    a star above their middle; quotes and apostrophes are neither."""
    tall, wide = marks[:, 3] - marks[:, 1], marks[:, 2] - marks[:, 0]
    letters = marks[(tall > 0.6 * letter) & (tall < 2.2 * letter) & (wide < 9 * letter)]
    groups = []
    for x0, y0, x1, y1, area in sorted(marks[(tall > 0.33 * letter) & (tall < 1.25 * letter) & (wide > 0.15 * letter) & (wide < 1.4 * letter)].tolist()):
        gap = x0 - letters[:, 2]
        before = letters[(gap > -0.15 * letter) & (gap < 4.5 * letter) & (letters[:, 1] < y1 + 0.3 * letter) & (letters[:, 3] > y1 + 0.3 * letter)
                         & (letters[:, 3] < y1 + 1.7 * letter)]
        if not len(before):
            continue
        # The feet of the last letters, not of a g among them.
        base = float(np.min(before[np.argsort(before[:, 2])[-4:], 3]))
        high, size = (base - y1) / letter, (y1 - y0) / letter
        star = high > 0.95 and size < 0.6 and 0.3 * letter < x1 - x0 < 0.55 * letter and area > 0.45 * (x1 - x0) * (y1 - y0)
        if not star and not (0.5 < high < 0.95 and size > 0.75):
            continue
        under = (np.minimum(marks[:, 2], x1) - np.maximum(marks[:, 0], x0) > 0.4 * (x1 - x0)) & (
            marks[:, 1] >= y1 - 0.3 * letter) & (marks[:, 1] < base - 0.1 * letter) & (marks[:, 0] != x0)
        if under.any():
            continue
        beside = next((group for group in groups if -0.2 * letter < x0 - group[2] < 0.35 * letter and abs(group[3] - y1) < 0.25 * letter
                       and bool(group[4]) == star), None)
        if beside:
            beside[:5] = min(beside[0], x0), min(beside[1], y0), max(beside[2], x1), max(beside[3], y1), beside[4] + star
        else:
            groups.append([x0, y0, x1, y1, int(star)])
    return groups


def note_labels(marks, letter, rule):
    """The number or stars in front of each note under the rule, like raised_groups."""
    tall, wide = marks[:, 3] - marks[:, 1], marks[:, 2] - marks[:, 0]
    column = marks[(marks[:, 1] > rule[3]) & (marks[:, 2] < rule[0] - 0.1 * letter) & (marks[:, 0] > rule[0] - 4.5 * letter)
                   & (tall > 0.33 * letter) & (tall < 1.25 * letter) & (wide > 0.15 * letter)]
    groups = []
    for x0, y0, x1, y1, _ in sorted(column.tolist(), key=lambda mark: (mark[1] + mark[3]) / 2):
        star = y1 - y0 < 0.65 * letter
        if groups and (y0 + y1) / 2 < groups[-1][3] and bool(groups[-1][4]) == star:
            last = groups[-1]
            last[:] = min(last[0], x0), min(last[1], y0), max(last[2], x1), max(last[3], y1), last[4] + star
        else:
            groups.append([x0, y0, x1, y1, int(star)])
    return [group for group in groups if group[4] or group[3] - group[1] > 0.75 * letter]


def read_signs(groups, clean, letter, args, directory):
    """The sign in each group, or None."""
    signs = [STAR * group[4] if group[4] else None for group in groups]
    numbers = [place for place, group in enumerate(groups) if not group[4]]
    if numbers:
        air = round(0.12 * letter)
        rows, columns = clean.shape
        patches = [(max(0, int(x0) - air), max(0, int(y0) - air), min(columns, int(x1) + air), min(rows, int(y1) + air)) for x0, y0, x1, y1, _ in (groups[place] for place in numbers)]
        read = collections.defaultdict(str)
        for i, text, *_ in read_patches(patches, clean, letter, args, 300, directory):
            read[i] += text
        for i, text in read.items():
            text = re.sub(r"[Il|]", "1", text).strip(".,;:'’*\"“”-")
            if re.fullmatch(r"\d{1,3}", text) and text[0] != "0":
                signs[numbers[i]] = text.translate(RAISED)
    return signs


def page_notes(rgb, args):
    """The signs of the footnotes on a page as (sign, box, whether it stands before a note, the
    marks between the last letter and it), boxes as parts of the page. Nothing where the
    signs in the text are not those of the notes."""
    page = small_print(rgb)
    rule = page and note_rule(page[1], page[2], len(page[0]))
    if not rule:
        return []
    clean, letter, marks = page
    rows, columns = clean.shape
    labels = note_labels(marks, letter, rule)
    raised = raised_groups(marks[marks[:, 3] < rule[1] + 0.3 * letter], letter) if labels else ()
    if not raised:
        return []
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        signs = read_signs([*labels, *raised], clean, letter, args, directory)
    notes, signs = signs[:len(labels)], signs[len(labels):]
    # Notes are numbered one after the other, so a neighbor tells what an unread one is, or a half read one.
    numbers = [int(sign.translate(LOWERED)) if sign and sign[0] != STAR else None for sign in notes]
    for order in (1, -1):
        places = range(len(notes))[::order]
        for before, place in zip(places, places[1:]):
            if not numbers[before] or notes[place] and notes[place][0] == STAR:
                continue
            due = numbers[before] + order
            if due > 0 and (numbers[place] is None or str(due) != str(numbers[place]) and str(numbers[place]) in str(due)):
                numbers[place], notes[place] = due, str(due).translate(RAISED)
    found = []
    for sign, box in zip(notes, labels):
        if not sign or any(sign == other for other, *_ in found):
            continue
        places = [place for place, other in enumerate(signs) if other == sign]
        # Of a 28 that touches the letter before it, only the 8 stands alone; 11 may look like 1.
        places = places or [place for place, other in enumerate(signs) if other and other not in notes and sign[0] != STAR
                            and len(sign) > 1 and sign.endswith(other)]
        if places:
            found += [(sign, box, True), *((sign, raised[place], False) for place in places)]
    return [(sign, (x0 / columns, y0 / rows, x1 / columns, y1 / rows), None if note else marks_before((x0, y0, x1, y1), marks, letter))
            for sign, (x0, y0, x1, y1, _), note in found]


def marks_before(box, marks, letter):
    """The punctuation between the last letter and a raised sign: "", ".", ",", "”" or ".”"."""
    x0, y0, _, y1 = box
    tall = marks[:, 3] - marks[:, 1]
    line = marks[(marks[:, 0] > x0 - 6 * letter) & (marks[:, 2] < x0 + 0.2 * letter) & (marks[:, 3] > y0 - 0.2 * letter) & (marks[:, 1] < y1 + 1.2 * letter)
                 & (marks[:, 4] > 0.02 * letter ** 2)]
    letters = marks[(tall > 0.75 * letter) & (marks[:, 0] > x0 - 9 * letter) & (marks[:, 0] < x0 - 0.2 * letter)
                    & (marks[:, 3] > y1 + 0.3 * letter) & (marks[:, 3] < y1 + 1.7 * letter) & (marks[:, 1] < y1 + 0.4 * letter)]
    if not len(letters):
        return ""
    foot, end = np.min(letters[:, 3]), np.max(letters[:, 2])
    found = ""
    for left, top, right, bottom, _ in sorted(line.tolist()):
        if (left + right) / 2 < end:
            continue
        if top > foot - 0.45 * letter:
            found += "," if bottom > foot + 0.15 * letter else "."
        elif bottom < foot - 0.55 * letter and not found.endswith("”"):
            found += "”"
    return found


def with_notes(words, notes, letter):
    """The words with the raised signs in place of what Tesseract made of them. `letter` is
    the size of one as parts of the page."""
    words = list(words)
    for sign, (x0, y0, x1, y1), before in notes:
        middle = (y0 + y1) / 2
        beside = [place for place, (_, x, y, width, height, _) in enumerate(words) if y - 0.4 * letter[1] < middle < y + height]
        if before is None:
            # In front of a note: whatever stands there goes.
            line, there = None, []
            for place in beside:
                text, x, y, width, height, number = words[place]
                if x + width > x0 and x < x1 + 0.2 * letter[0]:
                    line = number
                    if x + width < x1 + 0.7 * letter[0]:
                        there.append(place)
                    else:
                        rest = re.sub(r"^[\W\d_]+", "", text)
                        words[place] = rest or text, x1 + 0.3 * letter[0], y, x + width - x1 - 0.3 * letter[0], height, number
            right = min((place for place in beside if words[place][1] >= x1), key=lambda place: words[place][1], default=None)
            if right is None:
                continue
            line = words[right][5] if line is None else line
            words[right:right] = [(sign, x0, y0, x1 - x0, y1 - y0, line)]
            words = [word for place, word in enumerate(words) if place - (place > right) not in there or place == right]
            continue
        over = [place for place in beside if words[place][1] < x1 and words[place][1] + words[place][3] > x0 + 0.2 * (x1 - x0)]
        if any(words[place][1] + words[place][3] > x1 + 0.8 * letter[0] for place in over):
            continue
        alone = [place for place in over if words[place][1] > x0 - 0.9 * letter[0]]
        holder = max((place for place in beside if place not in alone and -0.3 * letter[0] < x1 - words[place][1] - words[place][3] < x1 - x0 + 1.6 * letter[0]),
                     key=lambda place: words[place][1], default=None)
        if holder is None:
            continue
        text, x, y, width, height, line = words[holder]
        digits = sign.translate(LOWERED)
        if re.fullmatch(r"\W*\d+\W*", text):
            core = text[:-len(digits)] if len(text) > len(digits) and text.endswith(digits) and not alone else text.rstrip("”\"'’*.,")
        else:
            core = re.sub(r"[^\w\ue000-\uf8ff)\]]+$", "", re.sub(r"(?:[^\w\ue000-\uf8ff)\]]|\d)+$", "", text))
        tail = text[len(core):]
        # The photo says whether something stands there, Tesseract what it is.
        shown = "".join(next((ch for ch in tail if ch in (".,;:!?…" if mark != "”" else "'’\"”»")), mark) for mark in before)
        words[holder] = core + shown + sign, x, y, max(width, x1 - x), height, line
        words = [word for place, word in enumerate(words) if place not in alone]
    return words


def without_notes(formulas, notes):
    """The formulas without the short ones that are a footnote sign and what it hangs on."""
    signs = [box for _, box, _ in notes]
    return [formula for formula in formulas if not any(
        formula[0][0] < (x0 + x1) / 2 < formula[0][2] and formula[0][1] < (y0 + y1) / 2 < formula[0][3]
        and formula[0][2] - formula[0][0] < 5 * (x1 - x0) for x0, y0, x1, y1 in signs)]


def linked_notes(pages):
    """The pages with each footnote taken out that a sign in their text belongs to, and those
    notes as [(sign, paragraph)]. A paragraph with such signs gets {sign: number of the note}
    as "notes". A note nobody calls stays where it is."""
    pages, notes = [list(paragraphs) for paragraphs in pages], []

    def caller(sign, paragraphs):
        return next((place for place, paragraph in enumerate(paragraphs) if not {"zone", "note", "table", "pictures", "code", "contents"} & paragraph.keys()
                     and not paragraph["heading"] and sign in re.findall(NOTE_SIGN, paragraph["text"]) and sign not in paragraph.get("notes", ())), None)

    for index, paragraphs in enumerate(pages):
        for paragraph in [paragraph for paragraph in paragraphs if "note" in paragraph]:
            sign, start = paragraph["note"], len(paragraph["note"])
            if not paragraph["text"].startswith(sign):
                continue  # corrected into something else
            # The end of the page before may have taken its sentence along.
            for page in (index, index - 1)[:1 + (index > 0)]:
                place = caller(sign, pages[page])
                if place is not None:
                    pages[page][place] = dict(pages[page][place], notes={**pages[page][place].get("notes", {}), sign: len(notes)})
                    start += len(paragraph["text"][start:]) - len(paragraph["text"][start:].lstrip())
                    kept = {key: cut_front(paragraph, start, key)[1] for key in ("styles", "doubts", "colors") if key in paragraph}
                    notes.append((sign, dict(paragraph, text=paragraph["text"][start:], left=0, first=0, before=0, tabs=[], align="both", **kept)))
                    paragraphs[:] = [other for other in paragraphs if other is not paragraph]
                    break
    return pages, notes


def plain_sign(sign):
    return sign.translate(LOWERED).replace(STAR, "*")
