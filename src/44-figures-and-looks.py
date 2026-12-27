def off_page(rgb, dark=0.25):
    """What is not the page: a hand, the desk, the dark behind the book. A map of the photo,
    at most 500 pixels long. All of it comes in from the rim. `dark` is a share of the
    light on the paper."""
    scale = min(1.0, 500 / max(rgb.shape[:2]))
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    lab = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2LAB), 7).astype(np.float32)
    # Skin sends back much more red than green, in the light and in the shade.
    linear = ((cv2.medianBlur(small, 7) / 255 + 0.055) / 1.055) ** 2.4 + 0.004
    warmth = np.log(linear[..., 0] / linear[..., 1]).astype(np.float32)
    light = lab[..., 0]
    paper = np.median(lab[light >= np.median(light)], axis=0)
    warmth -= np.median(warmth[light >= np.median(light)])
    strange = (np.hypot(lab[..., 1] - paper[1], lab[..., 2] - paper[2]) > 14) | (light < dark * paper[0]) | (warmth > 0.2)
    strange = cv2.morphologyEx(strange.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(strange, 8)
    left, top, wide, tall, area = stats.T
    rim = (left == 0) | (top == 0) | (left + wide == strange.shape[1]) | (top + tall == strange.shape[0])
    rim &= area > 0.002 * strange.size
    rim[0] = False
    for number in np.flatnonzero(rim):
        # A hand ends at once. Where one lamp takes over from another, the page only
        # changes its color little by little.
        piece = (labels == number).astype(np.uint8)
        within = (piece > 0) & (cv2.erode(piece, np.ones((13, 13), np.uint8)) == 0) & (cv2.erode(piece, np.ones((5, 5), np.uint8)) > 0)
        beyond = (cv2.dilate(piece, np.ones((13, 13), np.uint8)) > 0) & (cv2.dilate(piece, np.ones((5, 5), np.uint8)) == 0)
        if within.any() and beyond.any() and np.linalg.norm(np.median(lab[within], axis=0) - np.median(lab[beyond], axis=0)) < 14 \
                and np.median(warmth[within]) - np.median(warmth[beyond]) < 0.15:
            rim[number] = False
    return cv2.dilate(rim[labels].astype(np.uint8), np.ones((5, 5), np.uint8))


def share_in(chart, box):
    """How much of a box, in page fractions, the map covers."""
    rows, columns = chart.shape
    x0, y0, x1, y1 = box
    part = chart[max(0, int(y0 * rows)):max(1, math.ceil(y1 * rows)), max(0, int(x0 * columns)):max(1, math.ceil(x1 * columns))]
    return float(part.mean()) if part.size else 0.0


def line_runs(words, boxes, letter):
    """The words of each line as runs of [(box, text)], cut where the line has a wide gap."""
    lines = {}
    for word, box in zip(words, boxes):
        lines.setdefault(word[5], []).append((box, word[0]))
    for line in lines.values():
        line.sort()
        runs = [[line[0]]]
        for item in line[1:]:
            if item[0][0] - runs[-1][-1][0][2] > 2 * letter:
                runs.append([])
            runs[-1].append(item)
        yield runs


def captioned_drawings(view, words, formulas=(), tables=(), codes=(), beyond=None):
    """What stands between the text and the 'Figure 8.2.' under it is one drawing, however
    many pieces it has: boxes in page fractions. A table with that title stays a table.
    Nothing in it comes from `beyond` the fold, a mask of the page."""
    small, clean, letter, _ = view
    rows, columns = clean.shape
    boxes = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows) for _, x, y, w, h, _ in words]
    texts, captions, short, unsure = [], [], [], []
    for run in (run for runs in line_runs(words, boxes, letter) for run in runs):
        around = [pick(box[i] for box, _ in run) for i, pick in enumerate((min, min, max, max))]
        if len(run) > 1 and FIGURE_CAPTION.fullmatch(run[0][1]) and not TABLE_CAPTION.match(run[0][1]) and re.fullmatch(r"\d+([.-]\d+)*[a-z]?[.,:)]", run[1][1]):
            captions.append(around)
            if run[1][1].endswith(","):
                unsure.append(around)
            texts.append(around)
        elif len(run) > 3 and around[2] - around[0] > 12 * letter and sum(len(re.sub(r"[\W\d_]", "", text)) > 2 for _, text in run) >= 0.4 * len(run):
            texts.append(around)
        elif sum(len(re.sub(r"[\W\d_]", "", text)) > 2 for _, text in run) >= 0.5 * len(run):
            short.append(around)
    # Text starts at the margin or fills the page; what is written in a drawing does neither.
    wide = sorted(box[2] - box[0] for box in texts)[-max(1, len(texts) // 4)] if texts else 0
    margin = statistics.median([box[0] for box in texts if box[2] - box[0] > 0.8 * wide]) if texts else 0
    texts = [box for box in texts if box in captions or box[2] - box[0] > 0.8 * wide or abs(box[0] - margin) < 5 * letter
             or sum(abs(box[0] - other[0]) < letter for other in texts) > 3]
    # 'Figure 8.5, which ...' is a sentence, unless it stands in the middle of the page.
    captions = [box for box in captions if box not in unsure or box[0] - margin > 8 * letter]
    full = (columns, rows) * 2
    texts += [[side * size for side, size in zip(box, full)] for box in [block["box"] for block in codes]
              + [box for box, alone, *_ in formulas if alone and box[2] - box[0] > 0.4]]
    if not captions:
        return []
    # The last line of a paragraph may be a word or two.
    texts += [box for box in short if any(other not in captions and abs(box[0] - other[0]) < 2 * letter and -letter < box[1] - other[3] < letter for other in texts)]
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    window = max(3, round(30 * letter / 4)) | 1
    paper = cv2.morphologyEx(cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.MORPH_CLOSE, np.ones((window, window), np.uint8))
    paper = cv2.resize(cv2.blur(paper, (9, 9)), (columns, rows), interpolation=cv2.INTER_LINEAR)
    ink = ((clean < 170) | (gray < 0.55 * paper)).astype(np.uint8)
    if beyond is not None and beyond.any():
        # The shade beside the fold goes with it.
        wide = np.ones((1, 2 * round(letter) + 1), np.uint8)
        gone = cv2.dilate(cv2.resize(beyond.astype(np.uint8), (columns, rows), interpolation=cv2.INTER_NEAREST), wide)
        ink[gone > 0] = 0
        # What is left of it hangs on the cut.
        count, labels = cv2.connectedComponents(ink, None, 8)
        rim = labels[(cv2.dilate(gone, np.ones((1, 5), np.uint8)) > 0) & (ink > 0)]
        shade = np.bincount(rim, minlength=count) > 2 * letter
        ink[shade[labels]] = 0
    found = []
    for x0, y0, x1, y1 in captions:
        above = [box for box in texts if box[3] < y0 + 0.5 * letter and box[1] < y0 - 0.5 * letter and box[0] < x1 and box[2] > x0]
        top = max((box[3] for box in above), default=0) + 0.4 * letter
        level = [box for box in texts if box[1] < y0 - letter and box[3] > top + letter]
        left = max((box[2] for box in level if box[2] <= x0), default=0) + letter
        right = min((box[0] for box in level if box[0] >= x1), default=columns) - letter
        for a, b, c, d in captions:
            # Two drawings side by side, each with a title of its own.
            if abs(b - y0) < 2 * letter and (a, b, c, d) != (x0, y0, x1, y1):
                left, right = (max(left, (c + x0) / 2), right) if c < x0 else (left, min(right, (x1 + a) / 2))
        # Where the text of the page stands; beside it is the desk or another page.
        width = [box for box in texts if box[2] - box[0] > 20 * letter]
        if width:
            left, right = max(left, min(box[0] for box in width) - 4 * letter), min(right, max(box[2] for box in width) + 4 * letter)
        left, right, top, bottom = (int(side) for side in (left, right, top, y0 - 0.3 * letter))
        if bottom - top < 4 * letter or right - left < 8 * letter:
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats(ink[top:bottom, left:right], 8)
        parts = [(x, y, x + wide, y + tall, area) for x, y, wide, tall, area in stats[1:].tolist() if area > 0.1 * letter * letter]
        # The shade of the fold, from top to bottom.
        parts = [part for part in parts if not (part[3] - part[1] > max(0.7 * (bottom - top), 3 * (part[2] - part[0])) and part[4] > 0.5 * (part[2] - part[0]) * (part[3] - part[1])
                                                and min(part[0], right - left - part[2]) < 3 * letter)]
        # What hangs in from the text above or from beside the page is not of it.
        parts = [part for part in parts if not (part[1] == 0 and part[3] < 1.5 * letter)
                 and not ((part[0] == 0 or part[2] == right - left) and part[2] - part[0] < 2 * letter)]
        if not above:
            # At the top of the page: its running head, down to the rule under it.
            rules = [part for part in parts if part[2] - part[0] > 0.5 * (right - left) and part[3] - part[1] < 0.14 * (part[2] - part[0])
                     and part[4] < 0.4 * letter * (part[2] - part[0]) and top + part[3] < 0.16 * rows]
            for rule in rules:
                parts = [part for part in parts if part is not rule and (part[1] + part[3]) / 2 > rule[3]]
        large = [part for part in parts if max(part[2] - part[0], part[3] - part[1]) > 4 * letter and min(part[2] - part[0], part[3] - part[1]) > letter]
        if not large:
            continue
        # Dust lies further away than the labels do.
        mass = np.zeros((bottom - top, right - left), np.uint8)
        for a, b, c, d, _ in parts:
            cv2.rectangle(mass, (a, b), (c, d), 1, -1)
        near = cv2.connectedComponents(cv2.dilate(mass, np.ones((round(5 * letter) | 1,) * 2, np.uint8)))[1]
        main = {near[(part[1] + part[3]) // 2, (part[0] + part[2]) // 2] for part in large}
        parts = [part for part in parts if near[(part[1] + part[3]) // 2, (part[0] + part[2]) // 2] in main]
        box = [left + min(part[0] for part in parts), top + min(part[1] for part in parts), left + max(part[2] for part in parts), top + max(part[3] for part in parts)]
        if box[3] - box[1] < 4 * letter or box[2] - box[0] < 8 * letter:
            continue
        inside = [table for table in tables if share_within([side * size for side, size in zip(table["box"], full)], box) > 0.5]
        cells = [cell for table in inside for row in table["rows"] for cell in row]
        area = sum((table["box"][2] - table["box"][0]) * columns * (table["box"][3] - table["box"][1]) * rows for table in inside)
        beside = [part for part in parts if not any(share_within((left + part[0], top + part[1], left + part[2], top + part[3]), [
            side * size for side, size in zip(table["box"], full)]) > 0.5 for table in inside)]
        if len(beside) < 0.1 * len(parts) and area > 0.6 * (box[2] - box[0]) * (box[3] - box[1]) and sum(bool(cell["lines"]) for cell in cells) >= 0.6 * len(cells):
            continue
        found.append([side / size for side, size in zip(box, full)])
    return found


def share_within(box, other):
    """How much of a box lies in the other one."""
    wide, tall = (max(0, min(box[i + 2], other[i + 2]) - max(box[i], other[i])) for i in (0, 1))
    return wide * tall / max(1e-9, (box[2] - box[0]) * (box[3] - box[1]))


def find_figures(view, rgb, words, formulas=(), tables=(), drawings=(), frames=(), titled=()):
    """Drawings and photographs on a page: (box in page fractions, picture file, labels).

    Whatever is too big to be a letter and is neither a rule nor a table starts a
    figure; the marks and short labels close to it belong to it as well. `drawings` are
    boxes known to be figures, `titled` those with their title under them, which may be as
    dark as the desk; `frames` lines that only stand around things.
    """
    small, clean, letter, scale = view
    rows, columns = small.shape[:2]
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)

    # Photographs: patches much darker than the paper around them, with all that is
    # not paper connected to them. Shadows and the desk reach the rim; pictures do not.
    quarter = cv2.resize(small, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    window = max(3, round(30 * letter / 4)) | 1
    paper = cv2.morphologyEx(quarter, cv2.MORPH_CLOSE, np.ones((window, window), np.uint8))
    paper = cv2.blur(paper, (9, 9))
    paper_gray = cv2.resize(cv2.cvtColor(paper, cv2.COLOR_RGB2GRAY), (columns, rows), interpolation=cv2.INTER_LINEAR)
    shade = gray / np.maximum(paper_gray, 1).astype(np.float32)
    brush = np.ones((max(3, round(1.2 * letter)),) * 2, np.uint8)
    dim = cv2.morphologyEx((shade < 0.86).astype(np.uint8), cv2.MORPH_OPEN, brush)
    dark = cv2.morphologyEx((shade < 0.55).astype(np.uint8), cv2.MORPH_OPEN, brush)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dim, 8)
    left, top, wide, tall, area = stats.T
    pictures = np.minimum(wide, tall) >= 4 * letter
    pictures &= (left > 0) & (top > 0) & (left + wide < columns) & (top + tall < rows)
    pictures &= np.bincount(labels[dark > 0], minlength=len(stats)) >= 0.05 * area
    pictures[0] = False
    photos = pictures[labels]

    ink = ((clean < 170) | photos).astype(np.uint8)
    for x0, y0, x1, y1 in frames:
        cv2.line(ink, (round(x0 * columns), round(y0 * rows)), (round(x1 * columns), round(y1 * rows)), 0, max(3, round(0.9 * letter)))
    for x0, y0, x1, y1 in [*(table["box"] for table in tables), *drawings, *titled]:
        air = round(0.5 * letter)
        ink[max(0, round(y0 * rows) - air):round(y1 * rows) + air, max(0, round(x0 * columns) - air):round(x1 * columns) + air] = 0
    boxes = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows) for _, x, y, w, h, _ in words]
    # A word is a label unless it stands in a row of others: that is a sentence.
    prose = np.zeros((rows, columns), np.uint8)
    label_boxes = []
    for runs in line_runs(words, boxes, letter):
        for run in runs:
            caption = FIGURE_CAPTION.match(run[0][1]) or (run is not runs[0] and FIGURE_CAPTION.match(runs[0][0][1]))
            if len(run) > 3 or caption:
                x0, y0 = (min(box[i] for box, _ in run) for i in (0, 1))
                x1, y1 = (max(box[i] for box, _ in run) for i in (2, 3))
                cv2.rectangle(prose, (int(x0), int(y0)), (int(x1), int(y1)), 1, -1)
            else:
                # No letter is that tall: a line of the drawing, read as a dash.
                label_boxes += [box for box, _ in run if box[3] - box[1] < 3 * letter]
    covered = np.zeros((rows, columns), np.uint8)
    for (x0, y0, x1, y1), word in zip(boxes, words):
        # A drawing that Tesseract read as one huge word.
        if y1 - y0 > 5 * letter and len(word[0]) > 1:
            continue
        cv2.rectangle(covered, (int(x0) - 2, int(y0) - 2), (int(x1) + 2, int(y1) + 2), 1, -1)
    for (x0, y0, x1, y1), alone, *_ in formulas:
        if not alone:
            continue  # already among the words
        cv2.rectangle(prose, (int(x0 * columns) - 3, int(y0 * rows) - 3), (int(x1 * columns) + 3, int(y1 * rows) + 3), 1, -1)

    text_x, text_y = (np.flatnonzero(prose.any(axis=axis)) for axis in (0, 1))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    left, top, wide, tall, area = stats.T
    counted = np.maximum(area, 1)
    in_word = np.bincount(labels[covered > 0], minlength=len(stats)) / counted
    in_prose = np.bincount(labels[prose > 0], minlength=len(stats)) / counted
    big = (np.maximum(wide, tall) >= 2.5 * letter) & ((in_word < 0.6) | (tall > 3 * letter)) & (in_prose < 0.5)
    rule = (tall <= 0.6 * letter + 0.03 * wide) & (wide > 8 * letter) | (wide <= 0.6 * letter + 0.03 * tall) & (tall > 12 * letter)
    # A rule bends with its page: long, low and thin all the same.
    # Some have the title of a box hanging on them.
    rule |= (wide > 12 * letter) & (tall < 4.5 * letter) & (tall < 0.11 * wide) & (area < 0.35 * wide * tall)
    # Under a running head, across the whole page, it may drop even further.
    rule |= (wide > 25 * letter) & (tall < 0.14 * wide) & (area < 0.3 * letter * wide)
    seeds = big & ~rule
    seeds[0] = False
    loose = (area >= 3) & (in_prose < 0.3) & ~rule
    loose[0] = False
    # Near neighbors melt into one figure.
    mass = (loose[labels] & (ink > 0)).astype(np.uint8)
    for x0, y0, x1, y1 in label_boxes:
        cv2.rectangle(mass, (int(x0), int(y0)), (int(x1), int(y1)), 1, -1)
    mass[prose > 0] = 0
    reach = max(3, round(2.2 * letter)) | 1
    near = cv2.dilate(mass, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach)))
    _, groups = cv2.connectedComponents(near, connectivity=8)
    started = seeds[labels] & (mass > 0)
    found = []

    def cut_out(x0, y0, x1, y1, photo, labels_inside):
        # Air around a drawing; a photograph loses its soft edge instead.
        pad = -round(0.15 * letter) if photo else round(0.4 * letter)
        x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(columns, x1 + pad), min(rows, y1 + pad)
        crop = rgb[round(y0 / scale):round(y1 / scale), round(x0 / scale):round(x1 / scale)]
        shrink = min(1.0, FIGURE_MOST_PX / max(crop.shape[:2]))
        size = max(1, round(crop.shape[1] * shrink)), max(1, round(crop.shape[0] * shrink))
        crop = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
        if not photo:
            # Back on white paper, colors and shaded areas kept; what shows through is not.
            around = paper[y0 // 4:math.ceil(y1 / 4) + 1, x0 // 4:math.ceil(x1 / 4) + 1]
            crop = cv2.divide(crop, np.maximum(cv2.resize(around, size, interpolation=cv2.INTER_LINEAR), 1), scale=280)
        file = io.BytesIO()
        with Image.fromarray(crop) as picture:
            if photo:
                picture.save(file, "JPEG", quality=88)
            else:
                picture.quantize(32).save(file, "PNG", optimize=True)
        found.append(((x0 / columns, y0 / rows, x1 / columns, y1 / rows), file.getvalue(), labels_inside))

    strange = off_page(small, 0.4)
    # What shines through from the back of the sheet is not half as dark as the print.
    print_dark = 1 - np.percentile(shade[(covered > 0) & (ink > 0)], 5) if (covered[ink > 0] > 0).sum() > 50 * letter else 0
    drawings = [[round(side * full) for side, full in zip(box, (columns, rows) * 2)]
                for box in [*(box for box in drawings if share_in(strange, box) < 0.25), *titled]]
    for group in np.unique(groups[started]):
        inside = (groups == group) & (mass > 0)
        ys, xs = np.nonzero(inside)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        width, tall = x1 - x0, y1 - y0
        start = started & inside
        if (min(width, tall) < 4 * letter or max(width, tall) < 8 * letter
                # Fingers and shadows come in from the side; big letters are a title.
                or x0 < 0.008 * columns or x1 > 0.992 * columns or y0 < 0.005 * rows or y1 > 0.995 * rows
                or covered[start].mean() > 0.6
                or 1 - np.percentile(shade[inside], 5) < 0.5 * print_dark
                # The same with a few printed words among it.
                or 1 - np.percentile(shade[start], 5) < 0.4 * print_dark
                or share_in(strange, (x0 / columns, y0 / rows, x1 / columns, y1 / rows)) > 0.25
                # Beside the text and higher than its first line: the corner of the page.
                or len(text_x) and (x1 < text_x[0] or x0 > text_x[-1]) and y0 < text_y[0]
                # A colored strip down the side of the page, with the text next to it.
                or len(text_x) and (np.flatnonzero(start.any(axis=0))[0] > text_x[-1] and x0 < text_x[-1] - 4 * letter
                                    or np.flatnonzero(start.any(axis=0))[-1] < text_x[0] and x1 > text_x[0] + 4 * letter)
                # A frame around sentences is a definition in a box, not a drawing.
                or prose[y0:y1, x0:x1].mean() > 0.25):
            continue
        labels_inside = [i for i, (a, b, c, d) in enumerate(boxes)
                         if x0 <= (a + c) / 2 <= x1 and y0 <= (b + d) / 2 <= y1 and not
                         prose[min(rows - 1, int((b + d) / 2)), min(columns - 1, int((a + c) / 2))]]
        beside = next((box for box in drawings if min(x1, box[2]) - max(x0, box[0]) > -letter and min(y1, box[3]) - max(y0, box[1]) > -letter), None)
        if beside:
            # A piece of that drawing, if it adds no text; or of the frame around it.
            whole = [min(x0, beside[0]), min(y0, beside[1]), max(x1, beside[2]), max(y1, beside[3])]
            air = round(0.15 * width), round(0.15 * tall)
            if inside[y0 + air[1]:y1 - air[1], x0 + air[0]:x1 - air[0]].sum() > 0.1 * inside.sum() and (
                    prose[whole[1]:whole[3], whole[0]:whole[2]].sum() - prose[beside[1]:beside[3], beside[0]:beside[2]].sum() < 4 * letter ** 2
                    and not any(min(whole[2], box[2] * columns) > max(whole[0], box[0] * columns) and min(whole[3], box[3] * rows) > max(whole[1], box[1] * rows)
                                for box in (table["box"] for table in tables))):
                beside[:] = whole
            continue
        cut_out(x0, y0, x1, y1, photos[y0:y1, x0:x1].mean() > 0.5, labels_inside)
    for x0, y0, x1, y1 in drawings:
        cut_out(x0, y0, x1, y1, False, [i for i, (a, b, c, d) in enumerate(boxes) if x0 <= (a + c) / 2 <= x1 and y0 <= (b + d) / 2 <= y1])
    return found


def word_styles(rgb, view, words, tables=()):
    """For each word "", "b", "i" or "bi", from the slant and the weight of its strokes.

    Tesseract does not tell. Slanted letters stand straight once the word is sheared
    back: then its columns are sharpest. Bold ones have more ink for the same outline.
    The lines in the cells of `tables` get theirs as line["style"].
    """
    scale = min(1.0, view[3] * STYLE_LETTER_PX / view[2])
    gray = scan_image(cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
    high, wide = view[1].shape
    cells = [line for table in tables for row in table["rows"] for cell in row for line, _ in cell["lines"]]
    words = list(words) + [(line["text"], line["x0"] / wide, line["y0"] / high, (line["x1"] - line["x0"]) / wide,
                            (line["y1"] - line["y0"]) / high, ("cell", number)) for number, line in enumerate(cells)]
    rows, columns = gray.shape
    shears = np.arange(-0.10, 0.51, 0.025)
    measured = []
    for text, x, y, width, height, _ in words:
        x0, x1 = max(0, int(x * columns) - 2), min(columns, int((x + width) * columns) + 3)
        y0, y1 = max(0, int(y * rows) - 2), min(rows, int((y + height) * rows) + 3)
        piece = 255 - gray[y0:y1, x0:x1].astype(np.float32)
        if min(piece.shape) < 6 or FORMULA_MARKS.search(text):
            measured.append((0.0, 0.0, 0.0))
            continue
        piece[piece < 60] = 0
        tall = piece.shape[0]
        piece = cv2.copyMakeBorder(piece, 2, 2, tall // 2, tall // 2, cv2.BORDER_CONSTANT, value=0)
        sharp = []
        for shear in shears:
            turn = np.float32([[1, shear, -shear * piece.shape[0] / 2], [0, 1, 0]])
            profile = cv2.warpAffine(piece, turn, piece.shape[::-1]).sum(axis=0)
            sharp.append(float(np.square(np.diff(profile)).sum()))
        edges = np.hypot(cv2.Sobel(piece, cv2.CV_32F, 1, 0, scale=0.125), cv2.Sobel(piece, cv2.CV_32F, 0, 1, scale=0.125))
        steep = np.percentile(edges[edges > 4], 95) if (edges > 4).any() else 1.0
        blur = float(np.percentile(piece[piece > 0], 90) / steep) if piece.any() else 0.0
        measured.append((float(shears[int(np.argmax(sharp))]), float(piece.sum() / max(1.0, edges.sum())), blur))
    letters = [sum(ch.isalnum() for ch in word[0]) for word in words]
    whole = [i for i, count in enumerate(letters) if count >= 4 and measured[i][1]]
    if len(whole) < 20:
        return [""] * (len(words) - len(cells))
    usual = statistics.median(measured[i][1] for i in whole)
    sharpness = statistics.median(measured[i][2] for i in whole)
    slanted = [slant for slant, _, _ in measured]
    # Out of focus every stroke looks thicker, and its edge wider with it.
    heavy = [weight / max(0.7 * usual, usual + 0.35 * (blur - sharpness)) for _, weight, blur in measured]
    sure = {"b": [count >= 3 and ratio >= 1.16 for count, ratio in zip(letters, heavy)],
            # v, y and 7 lean further than italics do.
            "i": [sum(ch.isalpha() for ch in word[0]) >= 4 and 0.13 <= slant <= 0.33 for word, slant in zip(words, slanted)]}
    leaning = {"b": [ratio >= (1.1 if count >= 4 else 1.2) for count, ratio in zip(letters, heavy)],
               "i": [0.13 <= slant <= 0.33 for slant in slanted]}
    styles = [""] * len(words)
    for kind in "bi":
        marked = sure[kind]
        # Too short to tell by themselves: like the words beside them.
        for alone in (True, False):
            beside = [(i > 0 and words[i - 1][5] == word[5] and marked[i - 1],
                       i + 1 < len(words) and words[i + 1][5] == word[5] and marked[i + 1]) for i, word in enumerate(words)]
            marked = [known or (any(sides) and leaning[kind][i] if alone else all(sides) and letters[i] < 4)
                      for i, (known, sides) in enumerate(zip(marked, beside))]
        styles = [style + kind * known for style, known in zip(styles, marked)]
    for line, style in zip(cells, styles[len(words) - len(cells):]):
        line["style"] = style
    return styles[:len(words) - len(cells)]


def word_colors(rgb, view, words, tables=()):
    """For each word "", or the color of its ink like "2E4DB8". The lines in the cells of
    `tables` get theirs as line["color"]."""
    high, wide = view[1].shape
    rows, columns = rgb.shape[:2]
    cells = [line for table in tables for row in table["rows"] for cell in row for line, _ in cell["lines"]]
    words = list(words) + [(line["text"], line["x0"] / wide, line["y0"] / high, (line["x1"] - line["x0"]) / wide,
                            (line["y1"] - line["y0"]) / high, ("cell", number)) for number, line in enumerate(cells)]
    measured = []
    for text, x, y, width, height, _ in words:
        piece = rgb[max(0, int(y * rows)):int((y + height) * rows) + 1, max(0, int(x * columns)):int((x + width) * columns) + 1]
        piece = piece.reshape(-1, 3).astype(np.float32)
        if len(piece) < 50 or not re.search(r"\w", FORMULA_MARKS.sub("", text)):
            measured.append((0.0, 0.0))
            continue
        light = piece.sum(axis=1)
        paper = np.median(piece[light >= np.percentile(light, 70)], axis=0)
        ink = np.median(piece[light <= np.percentile(light, 6)], axis=0)
        # Against its own paper: a yellow lamp colors both.
        red, green, blue = np.clip(ink / np.maximum(paper, 1), 0, 1).tolist()
        measured.append((max(red, green, blue) - min(red, green, blue), colorsys.rgb_to_hsv(red, green, blue)[0]))
    colored = [strength >= COLORED_INK for strength, _ in measured]
    # In the shade a color fades; the words beside it tell.
    for step in (1, -1):
        for i in range(len(words))[::step]:
            j = i - step
            if (not colored[i] and 0 <= j < len(words) and colored[j] and words[i][5] == words[j][5]
                    and measured[i][0] > max(0.055, 0.5 * measured[j][0])
                    and abs((measured[i][1] - measured[j][1] + 0.5) % 1 - 0.5) < 0.05):
                colored[i] = True
    # The same ink on every page, whatever the light: the nearest of a few.
    colors = [min(INK_COLORS, key=lambda known: abs((360 * hue - known[0] + 180) % 360 - 180))[1] if known else ""
              for (_, hue), known in zip(measured, colored)]
    for line, color in zip(cells, colors[len(words) - len(cells):]):
        line["color"] = color
    return colors[:len(words) - len(cells)]
