# ---------------------------------------------------------------------------
# Program code: print in which every letter takes the same room. Its spaces mean
# something, its signs are no formulas, and the frame around it is no drawing.


def even_steps(places, letter, steps=None):
    """How well letters stand on an even grid, 0 to 1, and the step of the grid. The middle of
    a line may bend away from its ends: judged on a dozen letters at a time."""
    best = 0.0, 0.0
    windows = [places[i:i + 12] for i in range(0, max(1, len(places) - 6), 6)]
    for step in np.arange(0.8, 1.6, 0.01) * letter if steps is None else steps:
        fits = statistics.median_high(abs(np.exp(2j * np.pi * window / step).mean()) for window in windows)
        best = max(best, (float(fits), float(step)))
    return best


def find_code(view):
    """Blocks of program code on a page: {"box" in page fractions with the frame around it,
    "step" from one letter to the next in page widths, "lines" as (left, top, right, bottom)
    in page fractions}."""
    small, clean, letter, _ = view
    rows, columns = clean.shape
    pieces = cv2.connectedComponentsWithStats((clean < 170).astype(np.uint8), 8)[2][1:].tolist()
    marks = sorted((x + wide / 2, y + tall / 2, x, y, x + wide, y + tall) for x, y, wide, tall, area in pieces
                   if area >= 5 and 0.6 * letter < tall < 2.2 * letter and wide < 1.6 * letter)
    chains = []
    for mark in marks:
        near = [chain for chain in chains if abs(chain[-1][1] - mark[1]) < 0.6 * letter and 0 < mark[0] - chain[-1][0] < 3.6 * letter]
        if near:
            min(near, key=lambda chain: abs(chain[-1][1] - mark[1])).append(mark)
        else:
            chains.append([mark])
    even = []
    for chain in chains:
        if len(chain) >= 7:
            fits, step = even_steps(np.array([mark[0] for mark in chain]), letter)
            if fits > CODE_EVEN:
                even.append((step, chain))
    if len(even) < 2:
        return []
    step = statistics.median(step for step, chain in even for _ in chain)
    sure = {id(chain) for size, chain in even if abs(size - step) < 0.05 * step}
    # Now that the step is known, a line needs less to prove itself.
    near = np.arange(0.97, 1.03, 0.01) * step
    even = [chain for chain in chains if len(chain) >= 7 and even_steps(np.array([mark[0] for mark in chain]), letter, near)[0] > CODE_EVEN - 0.1]

    def span(chain):
        return min(mark[2] for mark in chain), min(mark[3] for mark in chain), max(mark[4] for mark in chain), max(mark[5] for mark in chain)

    # Lines under each other, with an empty one between them at most, and the frame around them.
    lined = [(x, y, x + wide, y + tall) for x, y, wide, tall, area in pieces
             if max(wide, tall) > 6 * letter and area < 0.12 * wide * tall + 1.2 * letter * max(wide, tall) and x > 0 and x + wide < columns]
    regions = []
    for x0, y0, x1, y1 in sorted(map(span, even), key=lambda box: box[1]):
        whole = [box for box in lined if box[0] < x0 + letter and box[1] < y0 + letter and box[2] > x1 - letter and box[3] > y1 - letter
                 and box[2] - box[0] > 10 * letter and box[3] - box[1] > 3 * letter]
        if whole:
            x0, y0, x1, y1 = min(whole, key=lambda box: (box[2] - box[0]) * (box[3] - box[1]))
        else:
            posts = [box for box in lined if box[3] - box[1] > 2.5 * letter and box[2] - box[0] < 2 * letter + 0.1 * (box[3] - box[1])
                     and box[1] < (y0 + y1) / 2 < box[3] and (x0 - 10 * letter < box[2] < x0 + letter or box[0] > x1 - letter)]
            x0, y0, x1, y1 = (pick([side] + [box[i] for box in posts]) for i, (pick, side) in enumerate(zip((min, min, max, max), (x0, y0, x1, y1))))
        regions.append([x0, y0, x1, y1])
    merged = []
    for region in sorted(regions, key=lambda box: box[1]):
        other = next((other for other in merged if region[1] - other[3] < 4 * letter), None)
        if other:
            other[:] = min(other[0], region[0]), other[1], max(other[2], region[2]), max(other[3], region[3])
        else:
            merged.append(region)
    blocks = []
    for x0, y0, x1, y1 in merged:
        def within(chain):
            a, b, c, d = span(chain)
            return x0 - letter < (a + c) / 2 < x1 + letter and y0 - 0.3 * letter < (b + d) / 2 < y1 + 0.3 * letter

        proofs, others = [chain for chain in even if within(chain)], [chain for chain in chains if len(chain) >= 12 and within(chain)]
        # A line of ordinary print may stand evenly by chance, but not that many of them.
        strict = [len(chain) for chain in proofs if id(chain) in sure]
        if len(strict) < 5 or sum(strict) < 60:
            continue
        # A rule at the fold may tie the frame to what stands below it: print of another kind ends the code.
        first, last = min(span(chain)[1] for chain in proofs), max(span(chain)[3] for chain in proofs)
        prose = [span(chain) for chain in others if not any(chain is proof for proof in proofs)]
        # The leaves of an ornament grow evenly too, and a few lines of prose by chance: no
        # code has more of other print between its lines than of its own.
        between = sum(len(chain) for chain in chains if len(chain) >= 12 and not any(chain is proof for proof in proofs)
                      and first < (span(chain)[1] + span(chain)[3]) / 2 < last and span(chain)[0] < x1 and span(chain)[2] > x0)
        if between > sum(map(len, proofs)):
            continue
        y0 = max([y0] + [box[3] + 0.5 * letter for box in prose if box[3] < first + 0.3 * letter])
        y1 = min([y1] + [box[1] - 0.5 * letter for box in prose if box[1] > last - 0.3 * letter])
        middles = [(span(chain)[1] + span(chain)[3]) / 2 for chain in proofs]
        pitch = statistics.median([b - a for a, b in zip(sorted(middles), sorted(middles)[1:]) if b - a > letter] or [2 * letter])
        for chain in sorted((chain for chain in chains if within(chain)), key=lambda chain: span(chain)[1]):
            low, high = span(chain)[1], span(chain)[3]
            if low > last + 0.3 * letter and high > low + 0.5 * letter:
                if low - last > 1.3 * pitch:
                    y1 = min(y1, low - 0.5 * letter)
                    break
                last = max(last, high)
        # The rules above and below.
        level = [box for box in lined if box[2] - box[0] > 0.5 * (x1 - x0) and box[3] - box[1] < 2 * letter + 0.1 * (box[2] - box[0])
                 and box[0] < x1 and box[2] > x0 and (y0 - 3 * letter < box[1] < y0 + letter or y1 - letter < box[3] < y1 + 3 * letter)]
        box = [pick([side] + [other[i] for other in level]) for i, (pick, side) in enumerate(zip((min, min, max, max), (x0, y0, x1, y1)))]
        x0, y0, x1, y1 = box
        lines = []
        for chain in sorted((chain for chain in chains if within(chain)), key=lambda chain: statistics.median(mark[1] for mark in chain)):
            middle = statistics.median(mark[1] for mark in chain)
            if lines and middle - statistics.median(mark[1] for mark in lines[-1]) < 0.8 * letter:
                lines[-1] += chain
            else:
                lines.append(list(chain))
        full = (columns, rows) * 2
        blocks.append({"box": [side / size for side, size in zip(box, full)], "step": step / columns, "letter": letter / columns,
                       "lines": [[side / size for side, size in zip(span(line), full)] for line in lines],
                       "marks": sorted((mark[0] / columns, mark[1] / rows) for line in lines for mark in line)})
    return blocks


def whole_word_of_code(text, left, width, step, letter, ink):
    """A word with the signs in it that the reader overlooked. `ink` is the line in the photo:
    (first column, its dark spots)."""
    x0, dark = ink
    cells = round(width / step + 0.2)
    if len(text) == cells == 2 and not re.search(r"[()\[\];:]", text):
        _, _, stats, _ = cv2.connectedComponentsWithStats(dark[:, max(0, int(left - x0)):int(left - x0 + width)].astype(np.uint8), 8)
        spots = [spot for spot in stats[1:].tolist() if spot[4] > 4]
        if len(spots) == 3 and max(spot[3] for spot in spots if spot[0] < 0.5 * step) > 1.12 * letter and all(
                spot[3] < 0.6 * letter for spot in spots if spot[0] >= 0.5 * step):
            return ");"
    if text in tuple("358") and width > 1.25 * step:
        return ");"
    if cells < len(text):
        # A slashed zero may count twice.
        text = re.sub(r"[@©®]{2}", "@", text)
    if cells <= len(text) or not dark.size:
        return text
    piece = dark[:, max(0, int(left - x0)):max(1, int(left - x0 + width))]
    empty = np.flatnonzero(np.diff(np.concatenate([[0], (piece.sum(axis=0) == 0).astype(np.int8), [0]])))
    gaps = [(a, b) for a, b in zip(empty[::2], empty[1::2]) if b - a > 0.9 * step]
    low = np.flatnonzero(piece.any(axis=1))
    _, _, stats, _ = cv2.connectedComponentsWithStats(piece.astype(np.uint8), 8)
    dashes = [(x, x + wide) for x, y, wide, tall, _ in stats[1:].tolist() if 0.55 * step < wide < 1.4 * step and tall < 0.3 * letter
              and len(low) and y > low[0] + 0.65 * (low[-1] - low[0])]
    places = [((a + b) / 2, " ") for a, b in gaps] + [((a + b) / 2, "_") for a, b in dashes]
    for middle, sign in sorted(places):
        at = int(middle / step)
        if len(text) < cells and 0 < at < len(text) + 1 and text[at - 1:at + 1].count(sign) == 0:
            text = text[:at] + sign + text[at:]
    return text


def code_line(words, start, step, letter, ink):
    """The words of one line of code as a line, in which every letter has its place, and where
    its second word begins in the photo."""
    result, begins, words = [], [], sorted(words, key=lambda word: word[1])
    x0, dark = ink
    inked = np.flatnonzero(dark.any(axis=0)) + x0
    for number, (text, left, width) in enumerate(words):
        # The boxes of the reader are roomy at times, the ink is not.
        end = min(left + width, words[number + 1][1] - 0.2 * step if number + 1 < len(words) else math.inf)
        inside = inked[(inked >= left - 0.3 * step) & (inked <= end)]
        if len(inside) < 2:
            continue
        left, width = float(inside[0]), float(inside[-1] - inside[0] + 1)
        text = whole_word_of_code(text, left, width, step, letter, ink)
        column = max(0, round((left + width / 2 - start) / step - len(text) / 2))
        if result:
            before, letters, end = result[-1]
            # Counted from the word before: a photo is never as even as the print was.
            # A thin sign leaves more of its place empty than a wide one.
            air = sum(0.28 if sign in "il.,:;'!|()[]{}rjtf1I\"" else 0.08 for sign in (letters[-1], text[0]))
            gap = (left - end) / step
            column = before + len(letters) + max(gap > 0.65, round(gap - air))
            if column == before + len(letters):
                result[-1] = before, letters + text, left + width
                continue
        result.append((column, text, left + width))
        begins.append(left)
    line = ""
    for column, letters, _ in result:
        line += " " * (column - len(line)) + letters
    if result and line[-1] in "'\")\u2019" or result and line[-1].isalnum():
        # A semicolon at the end is small enough to be taken for dust.
        end = int(result[-1][2] - x0)
        behind = dark[:, max(0, end + 1):int(end + 1.3 * step)]
        spots = np.flatnonzero(behind.any(axis=1))
        if len(spots) and 0.45 * letter < spots[-1] - spots[0] < 1.1 * letter and behind.sum() > 0.02 * letter * letter and not behind[:, -1].any():
            line += ";"
    # Not the dust between the number and the text.
    second = 2 if len(result) > 2 and re.fullmatch(r"[^A-Za-z]", result[1][1]) and result[2][0] - result[1][0] > 2 else 1
    return line, begins[second] if len(begins) > second else None


def agreed_line(lines):
    """One line out of several readings of it, and the places where no two of them agree."""
    lines = [line.rstrip() for line in lines]
    if len(set(lines)) == 1:
        return lines[0], []
    best = max(lines, key=lambda line: sum(difflib.SequenceMatcher(None, line, other, autojunk=False).ratio() for other in lines))
    votes = [collections.Counter(ch) for ch in best]
    for other in lines:
        if other is best:
            continue
        for step, a, b, c, d in difflib.SequenceMatcher(None, best, other, autojunk=False).get_opcodes():
            if step == "equal" or step == "replace" and b - a == d - c:
                for i, ch in zip(range(a, b), other[c:d]):
                    votes[i][ch] += 1
    # A slashed zero comes back as all kinds of round signs, a dash at the foot as nothing.
    result, open_places = "", []
    for i, vote in enumerate(votes):
        if len(vote) > 1 and set(vote) <= set("0OQ@©®θØø8") and set(vote) & set("0@©®θØø"):
            ch = "0"
        elif set(vote) == {" ", "_"}:
            ch = "_"
        else:
            ch = max(vote, key=lambda ch: (vote[ch], ch == best[i]))
            if vote[ch] < 2:
                open_places.append(i)
        result += ch
    return result, open_places


def mended_code(line):
    """What no program holds: a slashed zero read as a round sign, a semicolon read as a digit."""
    line = re.sub(r"[@©®θØø](?![^\W\d_])", "0", line)
    line = re.sub(r"(?<=\))[35s](?=\s*$)", ";", line)
    line = re.sub(r"[‘’‛`´](?=[^‘’'‛`´]{0,40}['‘’‛`´])|(?<=\w)[‘’‛`´]", "'", line)
    line = re.sub(r"[‘’‛]", "'", line)
    return re.sub(r"[“”„]", '"', line)


def numbered_code(lines, unsures):
    """Where the lines of code are numbered, a number that was read badly is known from the
    ones before and after it. A row of dust between them comes back as None."""
    found = [re.match(r"\W{0,2}\s*(\d{1,3})([.:,]?)(?=\s|$)", line) for line in lines]
    read = [(i, int(match[1])) for i, match in enumerate(found) if match]
    # The longest row of numbers that grow, and by no more than there are lines.
    chains = []
    for i, number in read:
        before = max((chain for chain in chains if 0 < number - chain[-1][1] <= i - chain[-1][0]), key=len, default=[])
        chains.append([*before, (i, number)])
    sure = max(chains, key=len, default=[])
    if len(sure) < max(3, 0.6 * sum(bool(line.strip()) for line in lines)):
        return lines
    numbers, dust = dict(sure), set()
    for (i, first), (j, last) in zip(sure, sure[1:]):
        between = list(range(i + 1, j))
        for row in list(between):
            if len(between) > last - first - 1 and len(re.sub(r"\W", "", lines[row])) < 3:
                dust.add(row)
                between.remove(row)
        if len(between) == last - first - 1:
            numbers.update(zip(between, range(first + 1, last)))
    if sure[0][1] > sure[0][0]:
        numbers.update((i, sure[0][1] - sure[0][0] + i) for i in range(sure[0][0]))
    numbers.update((i, sure[-1][1] - sure[-1][0] + i) for i in range(sure[-1][0] + 1, len(lines)) if len(lines[i].split()) > 1)
    sign = collections.Counter(match[2] for match in found if match).most_common(1)[0][0].replace(",", ".")
    result = []
    for i, (line, unsure) in enumerate(zip(lines, unsures)):
        if i in dust:
            result.append(None)
            continue
        label, first = f"{numbers.get(i)}{sign}", re.match(r"\s{0,3}\S{1,5}(?=\s|$)(?:\s*[.:,-]+(?=\s|$))*", line)
        if not first or i not in numbers:
            result.append(line)
            continue
        rest = line[first.end():]
        unsure[:] = [spot for spot in unsure if spot >= first.end()]
        # Dust between the number and the text.
        speck = re.match(r"\s+\S(?=\s{4})", rest)
        if speck and first.end() + speck.end() - 1 in unsure:
            rest = " " * speck.end() + rest[speck.end():]
        inner = len(line) - len(rest.lstrip())
        if re.fullmatch(r"\s*\w{1,2}", rest) and inner in unsure:
            # Alone on its line and never read twice alike: the end of a list.
            rest = ");"
        gap = max(1, inner - (len(line) - len(line.lstrip())) - len(label))
        result.append(label + " " * gap * bool(rest.strip()) + rest.strip())
    return result


def indented_code(lines, indents, step):
    """Lines with a number in front, all of their text indented by the same measure: from
    the edge that the numbers form, which may lean, and not from each number by itself."""
    label = re.compile(r"(\d{1,3}[.:]?)(\s+)(?=\S)")
    rows = [i for i, (line, (edge, begin, _)) in enumerate(zip(lines, indents)) if label.match(line) and begin is not None and edge is not None]
    if len(rows) < max(3, 0.6 * sum(len(line.split()) > 1 for line in lines)):
        return lines
    edges, middles = (np.array([indents[i][part] for i in rows], float) for part in (0, 2))
    # The slope that most pairs of numbers agree on.
    slope = np.median([(edges[j] - edges[i]) / (middles[j] - middles[i]) for i in range(len(rows)) for j in range(i + 1, len(rows)) if middles[j] != middles[i]])
    away = (np.array([indents[i][1] for i in rows]) - np.median(edges - slope * middles) - slope * middles) / step
    # Lines that begin at about the same place begin at the same place.
    order, groups = np.argsort(away), []
    for i in order:
        if groups and away[i] - np.median(away[groups[-1]]) < 0.6:
            groups[-1].append(i)
        else:
            groups.append([i])
    margin = np.median(away[next((group for group in groups if len(group) > 1), groups[0])])
    base = max(max(len(label.match(lines[i])[1]) for i in rows) + 1, round(margin))
    lines = list(lines)
    for group in groups:
        column = base + round(np.median(away[group]) - margin)
        for i in group:
            line = lines[rows[i]]
            number = label.match(line)
            lines[rows[i]] = number[1].ljust(max(len(number[1]) + 1, column)) + line[number.end():]
    return lines


def with_accents(line, other, turkish, others):
    """The words of a line that are Turkish in the reading by Turkish eyes."""
    for word in re.finditer(r"[^\W\d_]{2,}", other):
        text = word.group()
        if len(text) < 4 and not re.search("[çğıöşüÇĞİÖŞÜ]", text) or not turkish.knows(text):
            continue
        for here in re.finditer(r"[^\s\"'()_.,;:=<>&*/+-]+", line):
            if abs(here.start() - word.start()) <= 2 and abs(len(here.group()) - len(text)) <= 1 and here.group() != text \
                    and (re.search("[çğıöşüÇĞİÖŞÜ]", text) or not any(speller.knows(here.group()) for speller in others)):
                line = line[:here.start()] + text + line[here.end():]
                break
    return line


def read_code(blocks, rgb, args, dpi):
    """The blocks as they come out of `find_code`, each with its "text", its lines of
    ("column", "word", box) for the PDF, and the "doubts" in the text."""
    height = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if height is None:
        return []
    whole = without_back_side(even_ink(rgb, height), height)
    rows, columns = whole.shape
    turkish = spellers(args.ocr_lang).get("tur")
    english = "eng" if "eng" in args.ocr_lang.split("+") else None
    result = []
    for block in blocks:
        step = block["step"] * columns
        letter = block["letter"] * columns
        x0, y0, x1, y1 = (int(side * full) for side, full in zip(block["box"], (columns, rows) * 2))
        page = whole.copy()
        # The frame would only be read as letters.
        part = page[max(0, y0 - 5):y1 + 5, max(0, x0 - 5):x1 + 5]
        _, labels, stats, _ = cv2.connectedComponentsWithStats((part < 190).astype(np.uint8), 8)
        large = (stats[:, cv2.CC_STAT_WIDTH] > 5 * letter) | (stats[:, cv2.CC_STAT_HEIGHT] > 2.5 * letter)
        large[0] = False
        part[cv2.dilate(large[labels].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = 255
        # The dashes and dots at both ends were too small to be counted as letters.
        patches = [(max(0, x0, int(left * columns - 2.5 * step)), max(0, int(top * rows - 0.4 * letter)),
                    min(columns, x1, int(right * columns + 3 * step)), min(rows, int(bottom * rows + 0.4 * letter))) for left, top, right, bottom in block["lines"]]
        readers = ((0.85, english), (1.1, english), (1.4, english), (1.1, None)) if english else ((0.85, None), (1.1, None), (1.4, None))
        start = min(line[0] for line in block["lines"]) * columns
        readings = []
        with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
            for size, language in readers:
                read = collections.defaultdict(list)
                for i, text, x, y, wide, tall, _ in read_patches(patches, page, letter, args, dpi, directory, size * OCR_LETTER_PX / letter, language):
                    # The frame, read as a letter.
                    if re.fullmatch(r"[|\[\]lI1!—–-]+", text) and (x + wide > block["box"][2] * columns - 1.5 * letter or x < block["box"][0] * columns + 0.5 * letter):
                        continue
                    read[i].append((text, x, wide))
                readings.append(read)
        lines, words, doubts, place, unsures, indents = [], [], [], 0, [], []
        for i, (x0, y0, x1, y1) in enumerate(block["lines"]):
            left, top, right, bottom = patches[i]
            ink = left, page[top:bottom, left:right] < 140
            read = [code_line(reading[i], start, step, letter, ink) for reading in readings]
            read, begins = zip(*read)
            begins = [begin for begin in begins if begin is not None]
            line, unsure = agreed_line(read[:3])
            line = mended_code(line)
            lines.append(with_accents(line, read[-1], turkish, spellers(args.ocr_lang).values()) if turkish else line)
            unsures.append(unsure)
            inked = np.flatnonzero(ink[1].any(axis=0))
            indents.append((left + inked[0] if len(inked) else None, statistics.median(begins) if begins else None, (top + bottom) / 2))
        rows_left = [row for row in zip(numbered_code(lines, unsures), unsures, block["lines"], indents) if row[0] is not None]
        lines, unsures, places, indents = map(list, zip(*rows_left))
        lines = indented_code(lines, indents, step)
        # A word that kept its accents once keeps them everywhere.
        accents = {re.sub("[çğıöşüÇĞİÖŞÜ]", lambda sign: "cgiosuCGIOSU"["çğıöşüÇĞİÖŞÜ".index(sign[0])], word): word
                   for word in re.findall(r"[^\W\d_]{4,}", " ".join(lines)) if re.search("[çğıöşüÇĞİÖŞÜ]", word)}
        lines = [re.sub(r"[^\W\d_]{4,}", lambda word: accents.get(word[0], word[0]), line) for line in lines]
        margin = min((len(line) - len(line.lstrip()) for line in lines if line.strip()), default=0)
        lines = [line[margin:] for line in lines]
        for i, ((x0, y0, x1, y1), line, unsure) in enumerate(zip(places, lines, unsures)):
            for word in re.finditer(r"\S+", line):
                left = (start + word.start() * step) / columns
                words.append((word.group(), left, y0, len(word.group()) * step / columns, y1 - y0, ("code", str(len(result)), "1", str(i))))
                if any(word.start() <= spot < word.end() for spot in unsure):
                    doubts.append((place + word.start(), place + word.end(), "?"))
            place += len(line) + 1
        if sum(map(bool, lines)) >= 2:
            result.append({"code": "\n".join(lines), "doubts": doubts, "box": block["box"], "found": words, "letter": block["letter"], "rows": [], "columns": []})
    return result


def without_boxes(rgb, boxes):
    """The page with plain paper in place of some boxes."""
    if not boxes:
        return rgb
    rgb = rgb.copy()
    rows, columns = rgb.shape[:2]
    for box in boxes:
        x0, y0, x1, y1 = (int(side * full) for side, full in zip(box, (columns, rows) * 2))
        air = max(3, int(0.004 * columns))
        part = rgb[max(0, y0 - air):y1 + air, max(0, x0 - air):x1 + air]
        # The paper right above going over into the paper right below, without an edge to read.
        above, below = (cv2.blur(np.percentile(strip, 80, axis=0)[None].astype(np.float32), (8 * air + 1, 1)) if len(strip) else None for strip in (
            rgb[max(0, y0 - 3 * air):max(0, y0 - air), max(0, x0 - air):x1 + air], rgb[y1 + air:y1 + 3 * air, max(0, x0 - air):x1 + air]))
        above, below = below if above is None else above, above if below is None else below
        if above is None:
            part[:] = np.percentile(part.reshape(-1, 3), 80, axis=0).astype(np.uint8)
            continue
        share = np.linspace(0, 1, len(part), dtype=np.float32)[:, None, None]
        part[:] = (above * (1 - share) + below * share).astype(np.uint8)
    return rgb
