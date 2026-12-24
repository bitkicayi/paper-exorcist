# ---------------------------------------------------------------------------
# 'tip' or 'tıp'? Both are words, so no dictionary can tell. The photo can: the dot is
# there or it is not. Marks above and below the letters are counted and compared with
# what each spelling would need.
MARKS_ABOVE = {"i": ".", "j": ".", "ö": ":", "ü": ":", "ğ": "u"}
LETTERS_BELOW = set("gğpqyjşçŞÇ")
# The page is looked at with letters this tall.
MARKS_LETTER_PX = 30


def marks_wanted(word):
    """(marks above, letters that go below the line) of a word, from left to right."""
    return "".join(MARKS_ABOVE.get(letter, "") for letter in word), sum(letter in LETTERS_BELOW for letter in word)


def marks_seen(ink, box, letter):
    """The same as printed in this box of the page, or None when there are no letters."""
    x0, y0, x1, y1 = box
    top, left = max(0, int(y0 - 0.7 * letter)), max(0, int(x0 - 0.15 * letter))
    dark = ink[top:int(y1 + 0.6 * letter), left:int(x1 + 0.15 * letter)] < 150
    if min(dark.shape) < 3:
        return None
    pieces = cv2.connectedComponentsWithStats(dark.astype(np.uint8), 8)[2][1:].tolist()
    bottoms = [y + high for _, y, wide, high, _ in pieces
               if high >= 0.75 * letter and wide >= 0.12 * letter and y + high > y0 - top]
    if not bottoms:
        return None
    # Most letters stand on the line, some hang below it.
    line = max(bottoms, key=lambda place: (sum(abs(place - other) <= 0.1 * letter for other in bottoms), -place))
    above = sorted((x + wide / 2, wide, y + high / 2) for x, y, wide, high, area in pieces
                   if area >= 0.012 * letter ** 2 and high <= 0.65 * letter and wide <= 1.1 * letter
                   and y + high <= line - 0.88 * letter and y + high / 2 > line - 1.85 * letter
                   and 0.05 * letter < x + wide / 2 < dark.shape[1] - 0.05 * letter)
    marks = ""
    while above:
        middle, wide, height = above.pop(0)
        if (above and above[0][0] - middle < 0.75 * letter and abs(above[0][2] - height) < 0.18 * letter
                and max(wide, above[0][1]) < 0.4 * letter):
            above.pop(0)
            marks += ":"
        else:
            marks += "u" if wide > 0.42 * letter else "."
    hanging = dark[int(line + 0.16 * letter):int(line + 0.75 * letter)].any(axis=0).astype(int)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], hanging, [0]])))
    places = []
    for start, end in zip(edges[::2].tolist(), edges[1::2].tolist()):
        if end - start >= 0.1 * letter and (not places or (start + end) / 2 - places[-1] > 0.45 * letter):
            places.append((start + end) / 2)
    return marks, len(places)


def other_spellings(rgb, words, ocr_lang):
    """{number of a word: the word it is by its marks}, where the photo contradicts the text
    and the other spelling is a word as well."""
    turkish = page_dictionaries(" ".join(word[0] for word in words), ocr_lang)[0]
    height = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)) if turkish else None
    if height is None:
        return {}
    scale = min(1.0, MARKS_LETTER_PX / height)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter = height * scale
    ink = even_ink(small, letter)
    rows, columns = ink.shape
    found, lines = {}, {}
    for number, (text, x, y, width, tall, line) in enumerate(words):
        if number and words[number - 1][0].endswith("-"):
            continue  # the rest of a word
        match = re.fullmatch(r"(\W*)([^\W\d_]{3,})([.,;:!?]?)", text)
        # The dot of an i melts into an f before it; capitals carry their marks elsewhere.
        if match and match[2][1:].islower() and match[2][0] not in "İÖÜĞIJ" and "fi" not in match[2] and not match[1]:
            seen = marks_seen(ink, (x * columns, y * rows, (x + width) * columns, (y + tall) * rows), letter)
            if seen:
                found[number] = (match[2], seen, bool(match[3]))
                lines.setdefault(line, []).append(number)

    def fits(word, seen, punctuated):
        above, below = marks_wanted(word)
        # A comma hangs below the line too.
        return above == seen[0] and (punctuated or below == seen[1])

    result = {}
    for line in lines.values():
        for number in line:
            word, seen, punctuated = found[number]
            if fits(word, seen, punctuated) or not turkish.knows(word) and mended_word(word, turkish) != word:
                continue  # right, or put right by the dictionary alone
            choices = [ACCENT_PAIRS.get(one, one) if place else one for place, one in enumerate(word)]
            if math.prod(map(len, choices)) > 4096:
                continue
            others = [other for other in map("".join, itertools.product(*choices))
                      if other != word and fits(other, seen, punctuated) and turkish.knows(other)]
            if len(others) != 1:
                continue
            (above, below), (fewer_above, fewer_below) = marks_wanted(word), marks_wanted(others[0])
            if len(fewer_above) < len(above) or fewer_below < below:
                # Not seen is not the same as not there: only where the marks of the words
                # beside it are plain to see.
                beside = sorted((abs(words[other][1] - words[number][1]), other) for other in line
                                if other != number and marks_wanted(found[other][0])[0])[:4]
                clear = sum(marks_wanted(found[other][0])[0] == found[other][1][0] for _, other in beside)
                if len(beside) < 2 or clear < 0.75 * len(beside):
                    continue
            result[number] = words[number][0].replace(word, others[0])
    return result
