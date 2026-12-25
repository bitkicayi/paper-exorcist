def ruled_lines(ink, letter, upright):
    """Straight rules as [position at 0, slope, start, end], broken ones joined."""
    if upright:
        ink = ink.T
    # A rule may climb a little; made thicker, it still holds long level runs.
    thick = cv2.dilate(ink, np.ones((3, 1), np.uint8))
    length = round((2.5 if upright else 4) * letter)
    runs = cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((1, length), np.uint8))
    # Where the page falls away from the camera, they climb more.
    rise = max(1, round(0.06 * length))
    for ends in (0, rise), (rise, 0):
        slanted = cv2.line(np.zeros((rise + 1, length), np.uint8), (0, ends[0]), (length - 1, ends[1]), 1)
        runs |= cv2.morphologyEx(thick, cv2.MORPH_OPEN, slanted)
    runs = cv2.dilate(runs, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(runs, 8)
    pieces = []
    for i in range(1, count):
        x, y, wide, tall, _ = stats[i]
        if tall > 0.6 * letter + 0.09 * wide:
            continue
        ys, xs = np.nonzero(labels[y:y + tall, x:x + wide] == i)
        slope, offset = np.polyfit(xs + x, ys + y, 1) if wide > 6 * letter else (0.0, float(ys.mean() + y))
        # Steep ones have to be straight.
        if tall > 0.6 * letter + 0.04 * wide and np.abs(ys + y - offset - slope * (xs + x)).max() > 0.7 * letter:
            continue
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


def hairlines(clean, letter, upright):
    """Rules as thin as a hair, gray and grainy: too pale for ink, but darker than the
    paper on both sides over a long way."""
    page = clean.T if upright else clean
    along = max(3, round(2 * letter)) | 1
    level = cv2.blur(page, (along, 1)).astype(np.int16)
    away = max(2, round(0.3 * letter))
    beside = np.full_like(level, -1)
    beside[away:-away] = np.minimum(level[2 * away:], level[:-2 * away])
    # Along a line of letters there is ink, and paper between them. Along a rule there is
    # neither: it is gray from one end to the other.
    here = cv2.erode(page, np.ones((3, 1), np.uint8))
    steady = cv2.blur((here < beside - 14).astype(np.float32), (along, 1)) > 0.85
    inky = cv2.blur((page < 100).astype(np.float32), (along, 1)) > 0.12
    pale = ((beside - level > 18) & steady & ~inky).astype(np.uint8)
    pale = cv2.morphologyEx(cv2.dilate(pale, np.ones((3, 1), np.uint8)), cv2.MORPH_CLOSE, np.ones((1, along // 3), np.uint8))
    pale = cv2.morphologyEx(pale, cv2.MORPH_OPEN, np.ones((1, round((2.5 if upright else 5) * letter)), np.uint8))
    return pale.T if upright else pale


def frame_and_grids(rules, posts, letter):
    """A frame around a table touches it here and there. Returns the lines of the frame and
    a list of (rules, posts) of the grids that stand free inside it."""
    if len(rules) < 5 or len(posts) < 4:
        return rules, posts, []
    top, bottom = min(post[2] for post in posts), max(post[3] for post in posts)
    tall = sorted((post for post in posts if post[3] - post[2] >= 0.93 * (bottom - top)), key=lambda post: post[0] + post[1] * (top + bottom) / 2)
    at = lambda line: line[0] + line[1] * (line[2] + line[3]) / 2
    grids = []
    for left, right in zip([None, *tall], [*tall, None]):
        low, high = at(left) + 0.4 * letter if left else -math.inf, at(right) - 0.4 * letter if right else math.inf
        inner = [post for post in posts if low < at(post) < high and post[2] > top + 0.4 * letter and post[3] < bottom - 0.4 * letter]
        # One that runs on into the next drawing is cut off.
        end = max((rule[3] for rule in rules if low < rule[2] and rule[3] < high), default=0)
        across = [rule for rule in rules if low < rule[2] < end - 5 * letter and top + 0.4 * letter < at(rule) < bottom - 0.4 * letter]
        if len(inner) < 3 or len(across) < 3:
            continue
        # Free on all sides, and with real air above or below.
        if max(min(map(at, across)) - top, bottom - max(map(at, across))) > 2 * letter:
            rules = [rule for rule in rules if rule not in across]
            posts = [post for post in posts if post not in inner]
            grids.append(([(*rule[:3], min(rule[3], end)) for rule in across], inner))
    return rules, posts, grids


def arrow_heads(ink, letter):
    """Middles of the solid triangles at the ends of the arrows of a diagram."""
    # Wide enough to take away the shafts, the lines of the boxes and the letters.
    thick = max(3, round(0.45 * letter))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((thick, thick), np.uint8)), 8)
    heads = []
    for number, (x, y, wide, tall, _) in enumerate(stats[1:].tolist(), 1):
        if not 0.6 * letter < max(wide, tall) < 2.2 * letter or min(wide, tall) < 0.5 * letter:
            continue
        piece = labels[y:y + tall, x:x + wide] == number
        for turned in (piece, piece[::-1], piece.T, piece.T[::-1]):
            # From the tip to the base, each row is a little wider than the one before, about one middle.
            widths = turned.sum(axis=1).astype(int)
            # The corners of the base may be blunt.
            base = len(widths) - int(widths[::-1].argmax())
            if len(widths) - base > 0.15 * letter:
                continue
            widths = widths[:base]
            middles = turned[:base].argmax(axis=1) + widths / 2
            if (0.4 * widths[-1] < len(widths) < 1.35 * widths[-1] and 0.75 * letter < widths[-1] and widths[0] < 0.6 * widths[-1] and np.diff(widths).min() >= -1
                    and np.abs(widths - np.linspace(widths[0], widths[-1], len(widths))).max() < 0.18 * widths[-1] and np.ptp(middles) < 0.2 * letter):
                heads.append((x + wide / 2, y + tall / 2))
                break
    return heads


def is_karnaugh_map(box, words, rows, columns):
    """Whether the columns are headed 00 01 11 10, whatever OCR made of the zeros."""
    x0, y0, x1, y1 = box
    lines = {}
    for text, x, y, width, height, _ in words:
        middle = (y + height / 2) * rows
        if x0 <= (x + width / 2) * columns <= x1 and y0 <= middle <= y1:
            place = next((other for other in lines if abs(other - middle) < 0.6 * height * rows), middle)
            lines.setdefault(place, []).append((x, text))
    return any("00011110" in "".join(text for _, text in sorted(line)).translate(str.maketrans("OoQlI|i!", "00011111"))
               for line in lines.values())


def find_tables(view, words, formulas, args, dpi, bold=lambda number: False, drawings=None, frames=None):
    """Tables: {"box" in page fractions, "columns" widths, "rows" of cells, "words" inside}.

    The rules give the columns and the bands; where a band holds several rows
    without rules between them, the lines of text tell them apart. Where no rules part
    the columns, open_tables looks for the gaps between them. Grids that are drawings, such
    as Karnaugh maps, are no tables: their boxes join the list of `drawings`. The lines of frames around tables
    and drawings, as (x0, y0, x1, y1), join `frames`.
    """
    small, clean, letter, _ = view
    rows, columns = clean.shape
    ink = (clean < 190).astype(np.uint8)
    across, down = (ruled_lines(ink | hairlines(clean, letter, upright), letter, upright) for upright in (False, True))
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
    strokes = [(x, y, wide, tall, x + wide / 2, y + tall / 2) for x, y, wide, tall, _ in stats[1:].tolist() if min(wide, tall) > 2 * letter]
    found, free, sketches, grids = [], [], [], []
    ruled, framing = [], []
    for group in range(1, groups.max() + 1):
        rules, posts = ([line for line in lines if group_of(line, upright) == group] for lines, upright in ((across, False), (down, True)))
        rules, posts, within = frame_and_grids(rules, posts, letter)
        ruled += [(rules, posts), *within]
        framing += [rules] if within else []
    for rules, posts in ruled:
        if len(rules) >= 2 and len(posts) >= 2:
            grids.append((min(line[2] for line in rules), min(line[2] for line in posts),
                          max(line[3] for line in rules), max(line[3] for line in posts), rules, posts))
        table = table_grid(rules, posts, marks, letter)
        if table:
            found.append(dict(table, rules=rules))
        else:
            free += rules

    def around(outer, inner):
        # A frame bends away at the edge of a page, so its end may be missing.
        shared = max(0, min(outer[2], inner[2]) - max(outer[0], inner[0])) * max(0, min(outer[3], inner[3]) - max(outer[1], inner[1]))
        size = (inner[2] - inner[0]) * (inner[3] - inner[1])
        within = outer[1] - letter < inner[1] and inner[3] < outer[3] + letter
        return shared > (0.2 if within else 0.5) * size and size < 0.7 * (outer[2] - outer[0]) * (outer[3] - outer[1])

    # Boxes joined by arrows are a diagram.
    heads = arrow_heads(ink, letter)
    diagrams = [grid for grid in grids if any(grid[0] - 2 * letter < x < grid[2] + 2 * letter and grid[1] - 2 * letter < y < grid[3] + 2 * letter
                                              for x, y in heads)]
    grids = [grid for grid in grids if grid not in diagrams]
    sketches += [grid[:4] for grid in diagrams]
    if diagrams:
        # With the boxes that stand right beside it, and whatever its arrows lead to.
        shapes = [(x, y, x + wide, y + tall) for x, y, wide, tall, _ in cv2.connectedComponentsWithStats(ink, 8)[2][1:].tolist()
                  if min(wide, tall) > 4 * letter and wide < 0.8 * columns and tall < 0.6 * rows]
        for number, box in enumerate(sketches):
            grown = None
            while grown != box:
                grown = box
                for shape in shapes:
                    if all(min(box[i + 2], shape[i + 2]) - max(box[i], shape[i]) > -2.5 * letter for i in (0, 1)):
                        box = *map(min, box[:2], shape[:2]), *map(max, box[2:], shape[2:])
            sketches[number] = box
    layouts = [grid for grid in grids if grid[4] in framing or any(len(other[4]) >= 3 and len(other[5]) >= 3 and around(grid, other) for other in grids if other is not grid)]
    grids = [grid for grid in grids if grid not in layouts]
    for x0, y0, x1, y1, rules, posts in grids:
        # A line across a corner, or a loop around some cells: too big for a letter both ways.
        shapes = [mark for mark in strokes if x0 - letter < mark[4] < x1 + letter and y0 - letter < mark[5] < y1 + letter
                  and 2 * letter < min(mark[2], mark[3]) and max(mark[2], mark[3]) < 0.9 * max(x1 - x0, y1 - y0)]
        if len(rules) >= 3 and len(posts) >= 3 and (shapes or is_karnaugh_map(
                (x0 - 3 * letter, y0 - 3 * letter, x1 + letter, y1 + letter), words, rows, columns)):
            # With the letters and numbers along its sides.
            others = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows) for _, x, y, w, h, _ in words if x * columns < x0 - 3 * letter]
            inside = [mark for mark in marks if x0 - 2.5 * letter < mark[4] < x1 + letter and y0 - 0.5 * letter < mark[5] < y1 + letter
                      and not any(a <= mark[4] <= c and b <= mark[5] <= d for a, b, c, d in others)]
            sketches.append((min([x0] + [mark[0] for mark in inside]), min([y0] + [mark[1] for mark in inside]),
                             max([x1] + [mark[0] + mark[2] for mark in inside]), max([y1] + [mark[1] + mark[3] for mark in inside])))
    # Around another grid, rules are only a frame: what else is in there is text.
    found = [table for table in found if table["rules"] not in framing and not any(around(table["box"], grid) and len(grid[4]) >= 3 and len(grid[5]) >= 3 for grid in grids) and not any(
        min(box[2], table["box"][2]) - max(box[0], table["box"][0]) > 0.5 * (table["box"][2] - table["box"][0])
        and min(box[3], table["box"][3]) - max(box[1], table["box"][1]) > 0.5 * (table["box"][3] - table["box"][1]) for box in sketches)]
    if sketches:
        # Where the page bends, lines go on that are not straight enough to be found.
        joined = ink.copy()
        for *_, rules, posts in layouts:
            for lines, upright in ((rules, False), (posts, True)):
                for offset, slope, start, end in lines:
                    ends = [(start, round(offset + slope * start)), (end, round(offset + slope * end))]
                    cv2.line(joined, *(point[::-1] if upright else point for point in ends), 0, max(3, round(0.6 * letter)))
        pieces = cv2.connectedComponentsWithStats(joined, 8)[2][1:].tolist()
        for number, (x0, y0, x1, y1) in enumerate(sketches):
            for x, y, wide, tall, _ in pieces:
                if (max(wide, tall) > 2.5 * letter and min(x + wide, x1) - max(x, x0) > 0 and min(y + tall, y1) - max(y, y0) > 0
                        and max(x1, x + wide) - min(x0, x) < 2.4 * (sketches[number][2] - sketches[number][0])
                        and max(y1, y + tall) - min(y0, y) < 1.4 * (sketches[number][3] - sketches[number][1])):
                    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + wide), max(y1, y + tall)
            sketches[number] = x0, y0, x1, y1
        # One inside the other, or joined by an arrow: a single drawing.
        air = 1.5 * letter if diagrams else 0
        merged = []
        for x0, y0, x1, y1 in sorted(sketches):
            for other in [other for other in merged if min(x1, other[2]) - max(x0, other[0]) > -air and min(y1, other[3]) - max(y0, other[1]) > -air]:
                merged.remove(other)
                x0, y0, x1, y1 = min(x0, other[0]), min(y0, other[1]), max(x1, other[2]), max(y1, other[3])
            merged.append((x0, y0, x1, y1))
        sketches = merged
    if frames is not None:
        for *_, rules, posts in layouts:
            frames += [(start / columns, (offset + slope * start) / rows, end / columns, (offset + slope * end) / rows) for offset, slope, start, end in rules]
            frames += [((offset + slope * start) / columns, start / rows, (offset + slope * end) / columns, end / rows) for offset, slope, start, end in posts]
    if sketches:
        free = [rule for rule in free if not any(box[1] - letter < rule[0] < box[3] + letter for box in sketches)]
        if drawings is not None:
            drawings += [(x0 / columns, y0 / rows, x1 / columns, y1 / rows) for x0, y0, x1, y1 in sketches]
    elsewhere = [i for i, (_, x, y, w, h, _) in enumerate(words) if not any(
        x0 <= (x + w / 2) * columns <= x1 and y0 <= (y + h / 2) * rows <= y1 for x0, y0, x1, y1 in [*(table["box"] for table in found), *sketches])]
    if elsewhere:
        # Alone on its row, a rule was erased along with the dot leaders.
        free += [rule for rule in ruled_lines((scan_image(small) < 190).astype(np.uint8), letter, False)
                 if all(abs(rule[0] - other[0]) > letter for other in across)]
        for rules, gaps in open_tables(free, [words[i] for i in elsewhere], lambda i: bold(elsewhere[i]), letter, rows, columns):
            table = table_grid(rules, gaps, marks, letter)
            if not table:
                continue
            x0, y0, x1, y1 = table["box"]
            # A drawing with its labels, or the head of a grid too bent to follow.
            if any(x0 < mark[4] < x1 and y0 < mark[5] < y1 for mark in strokes) or any(
                    x0 < offset + slope * start < x1 and start < y1 + letter and end > y1 + 5 * letter for offset, slope, start, end in down):
                continue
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

    def borders(lines, middle, low, high, others):
        def open_side(place, side):
            """Whether the rules across go on beyond the last post, and not just one of them."""
            beyond = [line for line in others if (place - line[2] if side < 0 else line[3] - place) > 1.5 * letter]
            return len(beyond) >= max(2, 0.4 * len(others))

        lines = sorted(lines, key=lambda line: line[0] + line[1] * middle)
        merged = []
        for line in lines:
            place = line[0] + line[1] * middle
            if merged and place - (merged[-1][0][0] + merged[-1][0][1] * middle) < 0.9 * letter:
                merged[-1].append(line)
            else:
                merged.append([line])
        # Open sides: the rules across end where the table does.
        if open_side(merged[0][0][0] + merged[0][0][1] * middle, -1):
            merged.insert(0, [[low, 0.0, 0, 0]])
        if open_side(merged[-1][0][0] + merged[-1][0][1] * middle, 1):
            merged.append([[high, 0.0, 0, 0]])
        return merged

    ys, xs = borders(across, middle_x, y0, y1, down), borders(down, middle_y, x0, x1, across)
    if unseen:
        # The first and the last rule across are the edges, however tight the text.
        xs = [border for border in xs if x0 < border[0][0] < x1]
        xs = [[[x0, 0.0, 0, 0]], *xs, [[x1, 0.0, 0, 0]]]
    if len(xs) < 3:
        return None
    # A short rule under a few cells groups them. It does not part the rows beside it, unless
    # something there stands at its very height: a cell as tall as two.
    short = []
    for border in ys[1:-1]:
        if sum(line[3] - line[2] for line in border) < 0.35 * (x1 - x0) and not any(
                mark[1] + 0.2 * mark[3] < border[0][0] + border[0][1] * mark[4] < mark[1] + 0.8 * mark[3]
                for mark in marks if 0.5 * letter <= mark[3] <= 2.2 * letter and x0 < mark[4] < x1
                and not any(line[2] - letter < mark[4] < line[3] + letter for line in border)):
            short += border
    ys = [border for border in ys if not any(line in short for line in border)]

    def at(border, where):
        # The piece of the rule that runs here, or ends nearest.
        line = min(border, key=lambda line: max(line[2] - where, where - line[3], 0))
        return line[0] + line[1] * where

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
    inside = [mark for mark in marks if left - letter < mark[4] < right + letter and top < mark[5] < bottom
              and (unseen or mark[2] < 2.2 * letter or mark[3] > 0.4 * letter + 0.1 * mark[2])]
    glyphs = [mark for mark in inside if 0.5 * letter <= mark[3] <= 2.2 * letter]
    big = [mark for mark in inside if mark[3] > 2.2 * letter or mark[2] > 12 * letter]
    if len(glyphs) < 4 or len(big) > 0.05 * len(glyphs):
        return None
    # Bits of the rules, where they bend away from the straight ones that were erased.
    inside = [mark for mark in inside if unseen or mark[3] > 0.4 * letter or mark[2] < 0.6 * letter or not any(
        abs(at(border, mark[4]) - mark[5]) < 0.8 * letter for border in ys)]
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
            # An index stands lower than its letter, but beside it: one line, not two.
            for upper, lower in list(zip(texts, texts[1:]))[::-1]:
                (upper_y, foot_y), (start_y, end_y) = ((min(m[1] for m in text["marks"]), max(m[1] + m[3] for m in text["marks"])) for text in (upper, lower))
                if min(foot_y, end_y) - max(upper_y, start_y) > 0.3 * min(foot_y - upper_y, end_y - start_y):
                    upper["marks"] += lower["marks"]
                    texts.remove(lower)
            for text in texts:
                text["mid"] = statistics.median(mark[5] for mark in text["marks"])
                # Its height on the page if the rules above and below were level.
                place = statistics.median(mark[4] for mark in text["marks"])
                over, under = at(ys[band], place), at(ys[band + 1], place)
                text["level"] = start + (text["mid"] - over) * (end - start) / max(1, under - over)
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
                half = (text["y1"] - text["y0"]) / 2
                shift = text["level"] - text["mid"]
                level = next((level for level in levels if abs(level["mid"] - text["level"]) < 0.7 * letter or (
                    # A small index hangs lower than its line, and still beside it.
                    min(level["bottom"], text["y1"] + shift) - max(level["top"], text["y0"] + shift)
                    > min(half, (level["bottom"] - level["top"]) / 2))), None)
                if level is None:
                    levels.append(level := {"mid": text["level"], "top": text["y0"] + shift, "bottom": text["y1"] + shift, "texts": {}})
                level["texts"].setdefault(number, []).append(text)
        levels.sort(key=lambda level: level["mid"])
        # No cell with a second line, and all of them close together: one row on a bent page.
        if not unseen and len(levels) > 1 and levels[-1]["mid"] - levels[0]["mid"] < 2 * letter and all(len(texts) == 1 for texts in lines.values()):
            levels = [{"mid": statistics.median(level["mid"] for level in levels),
                       "texts": {number: texts for level in levels for number, texts in level["texts"].items()}}]
        # A line starts a new row unless all of it only wraps the line above.
        entries = []
        inner = [line for line in short if start < line[0] + line[1] * (line[2] + line[3]) / 2 < end]
        split = len(levels) > 2 or bands <= 2 or bool(inner)
        for i, level in enumerate(levels):
            wraps = i > 0 and all(
                number in levels[i - 1]["texts"]
                and levels[i - 1]["texts"][number][-1]["x1"] + 0.5 * letter + texts[0]["first"] > cells[number]["x1"] - 0.8 * letter
                for number, texts in level["texts"].items())
            # Heads wrap over a few lines. So many, all alike, are rows of narrow cells.
            wraps = wraps and not (len(levels) > 5 and len(level["texts"]) >= 3)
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

        def underlined(i, cell):
            """Whether a short rule runs between this row and the next, under this cell."""
            return 0 <= i < len(entries) - 1 and any(
                entries[i][-1][0]["mid"] < line[0] + line[1] * middle_x < entries[i + 1][0][0]["mid"]
                and min(line[3], cell["x1"]) - max(line[2], cell["x0"]) > 0.6 * (cell["x1"] - cell["x0"]) for line in inner)
        for i, entry in enumerate(entries or [[]]):
            grid.append([{
                "span": cell["span"], "column": cell["column"], "x0": cell["x0"], "x1": cell["x1"],
                "lines": [(text, wraps) for level, wraps in entry for text in level["texts"].get(number, ())],
                "top": i == 0 and drawn(ys[band], cell["x0"], cell["x1"]) > 0.6 or underlined(i - 1, cell),
                "bottom": i == max(0, len(entries) - 1) and drawn(ys[band + 1], cell["x0"], cell["x1"]) > 0.6 or underlined(i, cell),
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


def upright_stem(piece):
    """Whether a glyph is one straight stroke between its ends: a 1, and not an f, a 7 or a 3."""
    tall = len(piece)
    middles, sides = [], []
    for row in piece[round(0.3 * tall):round(0.8 * tall)]:
        places = np.flatnonzero(row)
        if not len(places) or places[-1] - places[0] >= max(len(places) + 1, 0.4 * tall):
            return False
        middles.append((places[0] + places[-1]) / 2)
        sides.append(places[-1])
    # The flag of a 1 points to the left, the hook of an f to the right.
    if not sides or np.flatnonzero(piece[:max(1, round(0.3 * tall))].any(axis=0))[-1] > statistics.median(sides) + max(2, 0.1 * tall):
        return False
    return max(middles) - min(middles) <= max(1.5, 0.09 * tall)


def is_tick(piece):
    """Whether a glyph is a tick: a short arm down, and a long one up to the right."""
    tall, wide = piece.shape
    if not 0.6 < wide / tall < 1.7 or not piece.any(axis=0).all() or piece.mean() > 0.5:
        return False
    low = tall - 1 - piece[::-1].argmax(axis=0)
    foot = int(low.argmax())
    high = piece.argmax(axis=0)
    return (0.12 * wide < foot < 0.55 * wide and high[:max(1, foot // 2)].min() > 0.3 * tall
            and low[-1] < 0.4 * tall and high[foot:].argmin() > 0.6 * (wide - foot - 1)
            and cv2.connectedComponents(1 - cv2.copyMakeBorder(piece, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), connectivity=4)[0] == 2)


def digit_shapes(line, bare, letter):
    """The line of a cell as zeros, ones and dashes when its glyphs are nothing else, or None.
    In truth tables they stand alone, and Tesseract reads 'ol', 'Il' or a bullet. A box
    printed in their place stays one. A tick is a tick."""
    glyphs = sorted(mark for mark in line["marks"] if mark[2] * mark[3] > 0.05 * letter ** 2 or mark[2] > 0.3 * letter)
    if len(glyphs) == 1 and min(glyphs[0][2:4]) > 0.6 * letter:
        x, y, wide, tall, *_ = glyphs[0]
        if is_tick((bare[y:y + tall, x:x + wide] < 170).astype(np.uint8)):
            return "✓"
    digits, before = "", None
    # Digits set apart are all set apart.
    air = [b[0] - a[0] - a[2] for a, b in zip(glyphs, glyphs[1:])]
    apart = (0.4 if air and max(air) > 0.7 * letter else 0.7) * letter
    for x, y, wide, tall, *_ in glyphs:
        if tall < 0.35 * letter and 0.25 * letter < wide < letter:
            digits += " " * (before is not None and x - before > apart) + "-"
            before = x + wide
            continue
        if not 1.1 * letter <= tall <= 1.75 * letter or wide > 1.2 * letter:
            return None
        piece = cv2.copyMakeBorder((bare[y:y + tall, x:x + wide] < 170).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        holes = cv2.connectedComponentsWithStats(1 - piece, connectivity=4)[2][2:]
        hole = max(holes.tolist(), key=lambda hole: hole[4], default=None)
        if hole and hole[3] >= 0.55 * tall and hole[2] >= 0.25 * wide and 0.4 <= wide / tall <= 0.85:
            # A box is what a printer puts for a sign it does not have.
            digit = "□" if piece.sum() + hole[4] > 0.9 * wide * tall else "0"
        elif not hole and wide <= 0.6 * tall and upright_stem(piece[1:-1, 1:-1]):
            digit = "1"
        else:
            return None
        digits += " " * (before is not None and x - before > apart) + digit
        before = x + wide
    return digits or None


def mend_digits(lines, shapes):
    """Below its title a column of zeros and ones has no room for a J or a 185, if the shape says 1."""
    body = [line["text"] for line in lines[1:]]
    if sum(text in ("0", "1", "□") for text in body) < max(3, 0.6 * len(body)):
        return
    for line, shape in zip(lines[1:], shapes[1:]):
        if shape in ("0", "1") and line["text"] and not re.fullmatch("[2-9□]|" + shape, line["text"]):
            line["text"], line["doubt"] = shape, True


def mend_ticks(lines):
    """Where ticks stand one below the other, a 'v' as big as they are is one, too."""
    ticks = [line for line in lines if line["text"] == "✓"]
    if len(ticks) < 2:
        return
    size = [statistics.median(line[b] - line[a] for line in ticks) for a, b in (("x0", "x1"), ("y0", "y1"))]
    for line in lines:
        if len(re.sub(r"\s", "", line["text"])) <= 2 and all(0.7 * known < line[b] - line[a] < 1.4 * known
                                                             for known, (a, b) in zip(size, (("x0", "x1"), ("y0", "y1")))):
            line["text"], line["doubt"] = "✓", False


def mend_counting(lines, formulas, rows, columns):
    """A column that counts m_0, m_1, m_2: 'ms' between m_4 and m_6 is m_5."""
    if not isinstance(formulas, list) or len(lines) < 5:
        return

    def written(text):
        mark = FORMULA_MARKS.fullmatch(text)
        text = formulas[ord(text) - FORMULA_MARK][2] if mark else text
        return re.sub(r"\\(?:math|bold)[a-z]*|[\s{}_.,]", "", text)

    texts = [written(line["text"]) for line in lines]
    counted = [re.fullmatch(r"([A-Za-z])(\d{1,3})", text) for text in texts]
    names = [match[1] for match in counted if match]
    if len(names) < 4:
        return
    name = statistics.mode(names)
    first = [int(match[2]) - place for place, match in enumerate(counted) if match and match[1] == name]
    start = statistics.mode(first)
    if first.count(start) < max(4, 0.4 * len(lines)):
        return
    for place, (line, text) in enumerate(zip(lines, texts)):
        number = str(start + place)
        if start + place < 0 or text[:1].lower() != name.lower() or len(text) > len(number) + 2 or re.fullmatch(
                rf"{name}{number}", text) and FORMULA_MARKS.fullmatch(line["text"]):
            continue
        looks = text[1:].translate(str.maketrans("OoDIliJtSsgqZz", "00011111559922"))
        # Another number is another number, but for one that has its own place in the column.
        if looks != number and text[1:].isdigit() and not start <= int(text[1:]) < start + len(lines):
            continue
        formulas.append(((line["x0"] / columns, line["y0"] / rows, line["x1"] / columns, line["y1"] / rows), False,
                         f"{name} _ {{ {number} }}", 1.0 if looks == number else 0.5))
        line["text"], line["doubt"] = chr(FORMULA_MARK + len(formulas) - 1), False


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
        # One that reaches into the next cell is several of them run together.
        near = [(abs((y0 + y1) / 2 - y), i) for i, (x0, y0, x1, y1) in enumerate(patches) if x0 <= x <= x1 and y0 <= y <= y1
                and min(x1, (word[1] + word[3]) * columns) - max(x0, word[1] * columns) > 0.7 * word[3] * columns]
        if near:
            before[min(near)[1]].append(word)
    shapes = [digit_shapes(line, bare, letter) for line in lines]
    binary = sum(map(bool, shapes)) >= 6
    for line, reading, known, digits in zip(lines, again, before, shapes):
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
        if digits and binary and not re.search("[2-9]|^[^\\W\\dDIOQilo_]$", line["text"]) and line["text"].replace(" ", "") != digits.replace(" ", ""):
            line["text"], line["doubt"] = digits, "□" in digits
        elif binary and line["text"] in ("ı", "l", "I"):
            line["text"], line["doubt"] = "1", True
        # Alone in its cell, a Y looks like a yen to Tesseract.
        line["text"] = {"¥": "Y", "|": "1"}.get(line["text"], line["text"])
    seen = {id(line): digits for line, digits in zip(lines, shapes)}
    for table in tables:
        for column in range(len(table["columns"])):
            alone = [cell["lines"][0][0] for row in table["rows"] for cell in row
                     if cell["column"] == column and cell["span"] == 1 and len(cell["lines"]) == 1]
            mend_digits(alone, [seen[id(line)] for line in alone])
            mend_ticks(alone)
            mend_counting(alone, formulas, rows, columns)
        # A row of smudges.
        table["rows"] = [row for i, row in enumerate(table["rows"])
                         if any(cell["merged"] or cell["top"] or cell["bottom"] or any(line["text"] for line, _ in cell["lines"])
                                for cell in row)]
