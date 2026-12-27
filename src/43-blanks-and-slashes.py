# ---------------------------------------------------------------------------
# The gaps of an exam paper: 'The planet ——— 58% of its species', and answers
# such as 'has lost / loses'. Tesseract throws the long dashes away as rules and
# reads the lone slashes as f, l or nothing; the finder of formulas takes them
# for an ı. So they are found by their shape, taken off the page before anybody
# reads it, and put back between the words.

BLANK = "———"


def gap_signs(rgb, rule=None):
    """The blanks and lone slashes in the text: ([(box of a blank, the full stop or comma right
    behind it)], [box of a slash], [what to paint over]), boxes in page fractions. Nothing on
    pages with fewer than three of a kind. `rule` is what parts the page into columns."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    letter = letter_height(gray)
    if not letter:
        return [], [], []
    scale = min(1.0, 24 / letter)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    ink = (without_back_side(even_ink(small, letter), letter) < 128).astype(np.uint8)
    rows, columns = ink.shape
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    left, top, wide, tall, area = (stats[:, i].astype(float) for i in range(5))
    right, bottom = left + wide, top + tall
    letters = (tall > 0.6 * letter) & (tall < 2.4 * letter) & (wide < 6 * letter) & (wide > 0.1 * letter)
    letters[0] = False
    column = np.zeros(len(left), int)
    if rule:
        middles = (top + bottom) / 2 / rows
        column = np.where((middles > rule[0]) & (middles < rule[1]), 1 + ((left + right) / 2 / columns > column_edge(rule, middles)), 0)

    def shape(number):
        """How far the ink strays from a straight line, and the lean of that line."""
        x, y, w, h = stats[number, :4]
        ys, xs = np.nonzero(labels[y:y + h, x:x + w] == number)
        if w > h:
            xs, ys = ys, xs
        lean, start = np.polyfit(ys, xs, 1)
        return float(np.percentile(np.abs(xs - start - lean * ys), 95)), float(lean)

    def row(number, reach, count=False):
        """How far the nearest letters level with a mark are from it: (on its left, on its right), None beyond `reach`."""
        middle = (top[number] + bottom[number]) / 2
        level = letters & (top + 0.15 * tall < middle) & (bottom + 0.35 * letter > middle)
        level &= column == column[number]
        level[number] = False
        before = np.flatnonzero(level & (right < left[number] + 0.3 * letter) & (right > left[number] - reach))
        after = np.flatnonzero(level & (left > right[number] - 0.3 * letter) & (left < right[number] + reach))
        if count:
            return len(before) + len(after)
        return left[number] - right[before].max() if len(before) else None, left[after].min() - right[number] if len(after) else None

    slashes = []
    for number in np.flatnonzero(letters & (tall > 0.8 * letter) & (wide > 0.2 * tall) & (wide < 0.45 * tall)):
        stray, lean = shape(number)
        if stray > 0.1 * letter or not -0.7 < lean < -0.15:
            continue
        before, after = row(number, 1.6 * letter)
        # 'and/or' and 1/2 are read well enough.
        if before is not None and after is not None and min(before, after) > (0.3 if tall[number] > 1.05 * letter else 0.2) * letter:
            slashes.append(number)
    dashes = []
    for number in np.flatnonzero((wide > 1.1 * letter) & (wide < 9 * letter) & (area < 0.3 * letter * wide) & (area > 0.03 * letter * wide)):
        stray, lean = shape(number)
        if number == 0 or stray > 0.15 * letter or abs(lean) > 0.15:
            continue
        # A bar in a fraction, or a line under a word.
        near = letters & (left < right[number]) & (right > left[number]) & (
            (np.abs(top[number] - bottom) < 0.45 * letter) | (np.abs(top - bottom[number]) < 0.8 * letter))
        near |= letters & (left < right[number] - 0.2 * letter) & (right > left[number] + 0.2 * letter) & (top < bottom[number]) & (bottom > top[number])
        if not near.any():
            dashes.append(number)
    long = [number for number in dashes if wide[number] > 2.2 * letter]
    blanks, alone, gone = [], [], []
    if len(long) >= 3:
        usual = float(np.median(wide[long]))
        halves = [number for number in dashes if wide[number] < 0.72 * usual]
        for number in dashes:
            before, after = row(number, 5 * letter)
            if number in halves or wide[number] >= 2 * usual:
                continue
            if before is not None or after is not None:
                # Beside a word, not among the grain of a wooden desk.
                if row(number, 12 * letter, True) >= 3:
                    blanks.append(number)
            else:
                alone.append(number)
        # A blank at the end of a line may be broken in two: '... of animals — | — most on'.
        for number in halves:
            before, after = row(number, 2.5 * letter)
            if before is None or after is not None:
                continue
            rest = [other for other in halves if other != number and column[other] == column[number] and 0.8 * letter < top[other] - top[number] < 3.5 * letter
                    and right[other] < left[number] and left[number] - left[other] < 40 * letter
                    and row(other, 2.5 * letter)[0] is None and row(other, 2.5 * letter)[1] is not None]
            if rest:
                blanks.append(number)
                gone.append(max(rest, key=lambda other: left[other]))
            elif wide[number] > 0.45 * usual:
                # Farther from the lens, or cut short by the end of the line.
                blanks.append(number)
    blanks, gone = (blanks, gone) if len(blanks) >= 3 else ([], [])
    # On a page with others, one may stand alone on the last line of its sentence.
    for number in alone if blanks else ():
        over = letters & (left < right[number] + letter) & (right > left[number])
        if (over & (bottom < top[number]) & (bottom > top[number] - 2.2 * letter)).sum() >= 3 and not (
                over & (top > bottom[number]) & (top < bottom[number] + 1.2 * letter)).any():
            blanks.append(number)
    # Smaller ones, farther from the lens, only among others.
    slashes = slashes if sum(tall[number] > 1.05 * letter for number in slashes) >= 3 else []

    def box(number):
        return left[number] / columns, top[number] / rows, right[number] / columns, bottom[number] / rows

    def stop(number):
        middle = (top[number] + bottom[number]) / 2
        near = np.flatnonzero((left > right[number]) & (left < right[number] + letter) & (np.maximum(wide, tall) < 0.6 * letter) & (np.maximum(wide, tall) > 0.12 * letter)
                              & (top > middle) & (bottom < middle + 1.2 * letter))
        return "" if len(near) != 1 else "," if tall[near[0]] > 1.45 * wide[near[0]] else "."

    return [(box(number), stop(number)) for number in blanks], [box(number) for number in slashes], [box(number) for number in [*blanks, *slashes, *gone]]


def without_boxes_of_ink(rgb, boxes, letter):
    """The page with bare paper in place of these thin marks. `letter` is the letter height in pixels."""
    if not boxes:
        return rgb
    rows, columns = rgb.shape[:2]
    clean = rgb.copy()
    air = max(2, round(0.12 * letter))
    around = max(3, round(0.35 * letter))
    for x0, y0, x1, y1 in boxes:
        x0, y0, x1, y1 = max(0, int(x0 * columns) - air), max(0, int(y0 * rows) - air), math.ceil(x1 * columns) + air, math.ceil(y1 * rows) + air
        frame = rgb[max(0, y0 - around):y1 + around, max(0, x0 - around):x1 + around].reshape(-1, 3)
        clean[y0:y1, x0:x1] = np.percentile(frame, 80, axis=0)
    return clean


def with_gap_signs(words, blanks, slashes, letter, rule=None):
    """Put the blanks and slashes back between the words. `letter` is the size of one in page fractions."""
    words = list(words)

    def side(x, y):
        return 1 if not rule or not rule[0] < y < rule[1] else 2 + (x > column_edge(rule, y))

    def level(x0, y0, x1, y1):
        middle, here = (y0 + y1) / 2, side((x0 + x1) / 2, (y0 + y1) / 2)
        found = [i for i, (_, x, y, width, height, _) in enumerate(words) if y - 0.4 * letter[1] < middle < y + height + 0.4 * letter[1]
                 and abs(y + height / 2 - middle) < 1.1 * letter[1] and side(x + width / 2, y + height / 2) == here]
        return found, middle, here

    for x0, y0, x1, y1 in slashes:
        beside, *_ = level(x0, y0, x1, y1)
        before = [i for i in beside if words[i][1] + words[i][3] / 2 < x0]
        if before:
            place = max(before, key=lambda i: words[i][1])
            text, x, y, width, height, line = words[place]
            words[place] = f"{text} /", x, y, max(width, x1 - x), height, line
    for number, ((x0, y0, x1, y1), stop) in enumerate(sorted(blanks, key=lambda blank: blank[0][1])):
        beside, middle, here = level(x0, y0, x1, y1)
        # Whatever was made of the dash itself.
        for i in [i for i in beside if not re.search(r"\w", words[i][0]) and words[i][1] < x1 - 0.3 * letter[0] and words[i][1] + words[i][3] > x0 + 0.3 * letter[0]]:
            words[i] = ("", *words[i][1:])
            beside.remove(i)
        text = BLANK
        after = min((i for i in beside if words[i][1] > (x0 + x1) / 2), key=lambda i: words[i][1], default=None)
        gone = None
        if after is not None and re.fullmatch(r"[.,;:?!]", words[after][0]) and words[after][1] - x1 < letter[0]:
            text += words[after][0]
            gone = after
        else:
            text += stop
        if beside:
            near = min(beside, key=lambda i: max(x0 - words[i][1] - words[i][3], words[i][1] - x1))
            _, _, top, _, height, line = words[near]
            place = max((i for i in beside if words[i][5] == line and words[i][1] < x0), default=None)
            place = near if place is None else place + 1
        else:
            top, height, line = middle - letter[1] / 2, letter[1], ("blank", str(number), "0", "0")
            above = [i for i, word in enumerate(words) if word[2] + word[4] / 2 < middle and side(word[1] + word[3] / 2, word[2] + word[4] / 2) == here]
            place = 1 + max(above, key=lambda i: (round(words[i][2] / letter[1]), i)) if above else 0
            while 0 < place < len(words) and words[place][5] == words[place - 1][5]:
                place += 1
        if gone is not None:
            words[gone] = ("", *words[gone][1:])
        words.insert(place, (text, x0, top, x1 - x0, height, line))
    return [word for word in words if word[0]]
