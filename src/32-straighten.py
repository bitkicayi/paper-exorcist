def scan_image(rgb):
    """Flatten uneven paper illumination while keeping grayscale text edges."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    size = max(15, round(max(gray.shape) / 25)) | 1
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    background = cv2.GaussianBlur(background, (3, 3), 0)
    normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
    black = min(100, float(np.percentile(normalized, 1)))
    return np.clip((normalized.astype(np.float32) - black) * 255 / (248 - black), 0, 255).astype(np.uint8)


def even_ink(rgb, letter):
    """Gray page for reading: white paper, and ink equally dark everywhere. Where a page
    curves out of focus or into glare its letters fade, and readers skip them."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    scale = min(1.0, 20 / letter)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    size = int(3 * letter) | 1
    paper = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    paper = np.maximum(cv2.GaussianBlur(paper, (size, size), 0).astype(np.float32), 1)
    # The darkest spot around each place, averaged over the places that have ink.
    ink = cv2.erode(np.minimum(small / paper, 1), np.ones((int(1.5 * letter) | 1, size)))
    inked = (ink < 0.88).astype(np.float32)
    around = (int(6 * letter) | 1,) * 2
    share = cv2.GaussianBlur(inked, around, 0)
    ink = np.where(share < 0.02, 0.4, cv2.GaussianBlur(ink * inked, around, 0) / np.maximum(share, 0.001))
    paper, ink = (cv2.resize(layer.astype(np.float32), gray.shape[::-1], interpolation=cv2.INTER_LINEAR)
                  for layer in (paper, np.clip(ink, 0.1, 0.7)))
    return np.clip((gray / paper - ink) / (0.94 - ink) * 255, 0, 255).astype(np.uint8)


def without_back_side(gray, letter):
    """Evened ink without what shines through from the back of the sheet: marks that are
    nowhere even half as dark as the print around them."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 225).astype(np.uint8), 8)
    if len(stats) < 100:
        return gray
    depth = np.zeros(len(stats), np.uint8)
    np.maximum.at(depth, labels.ravel(), 255 - gray.ravel())
    depth[0] = 0
    letters = (stats[:, 3] > 0.5 * letter) & (stats[:, 3] < 3 * letter)
    letters[0] = False
    if letters.sum() < 100:
        return gray
    # The darkest letter nearby, on a coarse map; far from any, the usual one of the page.
    step = max(1, round(letter))
    coarse = np.zeros((gray.shape[0] // step + 1, gray.shape[1] // step + 1), np.uint8)
    middle = (stats[:, 1] + stats[:, 3] // 2) // step, (stats[:, 0] + stats[:, 2] // 2) // step
    np.maximum.at(coarse, (middle[0][letters], middle[1][letters]), depth[letters])
    near = cv2.dilate(coarse, np.ones((9, 25), np.uint8))[middle].astype(np.float32)
    usual = float(np.percentile(depth[letters], 75))
    pale = depth < 0.5 * np.maximum(near, 0.7 * usual)
    pale[0] = False
    if not pale.any():
        return gray
    clean = gray.copy()
    clean[cv2.dilate(pale[labels].astype(np.uint8), np.ones((3, 3), np.uint8)) & (gray > 0.5 * 255) > 0] = 255
    return clean


def without_dark_boxes(rgb):
    """The page with 'Theorem 5.18', white in a dark box, turned into dark on white.
    Readers take such a box for a smudge. Returns the page itself where there is none."""
    letter = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if not letter:
        return rgb
    scale = min(1.0, 12 / letter)
    small = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    around = int(9 * letter) | 1
    paper = cv2.GaussianBlur(cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((around, around), np.uint8)), (around, around), 0)
    dark = (small < 0.62 * paper).astype(np.uint8)
    # The strokes of the letters close, the letters of ordinary print stay apart from it.
    reach = max(3, round(0.6 * letter)) | 1
    thick = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((max(2, round(0.25 * letter)),) * 2, np.uint8))
    solid = cv2.morphologyEx(thick, cv2.MORPH_CLOSE, np.ones((reach, reach), np.uint8))
    result = rgb
    for x, y, wide, tall, area in cv2.connectedComponentsWithStats(solid, 8)[2][1:].tolist():
        if not 1.3 * letter < tall < 5 * letter or wide < max(2.5 * letter, 1.2 * tall) or area < 0.85 * wide * tall:
            continue
        # Big bold letters grow together as well, but not along the edge.
        rim = dark[y:y + tall, x:x + wide].astype(bool)
        inset = max(1, tall // 10)
        if min(rim[inset].mean(), rim[-1 - inset].mean(), rim[:, inset].mean(), rim[:, -1 - inset].mean()) < 0.75:
            continue
        if x < letter or y < letter or x + wide > small.shape[1] - letter or y + tall > small.shape[0] - letter:
            continue
        inside = small[y:y + tall, x:x + wide]
        ground = float(np.percentile(inside, 30))
        light = inside > ground + 0.4 * (float(paper[y + tall // 2, x + wide // 2]) - ground)
        # Letters: several light shapes that touch no side of the box.
        inner = light[max(1, tall // 12):-max(1, tall // 12), max(1, tall // 12):-max(1, tall // 12)]
        shapes = cv2.connectedComponentsWithStats(inner.astype(np.uint8), 8)[2][1:]
        letters = (shapes[:, 3] > 0.35 * letter) & (shapes[:, 3] < 0.9 * tall) & (shapes[:, 2] < 3 * letter)
        if letters.sum() < 3 or not 0.04 < inner.mean() < 0.5:
            continue
        if result is rgb:
            result = rgb.copy()
        rim = 0.15 * letter
        x0, y0 = (max(0, int((side - rim) / scale)) for side in (x, y))
        x1, y1 = math.ceil((x + wide + rim) / scale), math.ceil((y + tall + rim) / scale)
        box = result[y0:y1, x0:x1].astype(np.float32)
        white = np.array(rgb[max(0, y0 - round(letter / scale)):y0, x0:x1].reshape(-1, 3).max(axis=0), np.float32)
        low, high = np.percentile(box, (30, 99), axis=(0, 1))
        turned = white * (1 - 0.85 * np.clip((box - low) / np.maximum(high - low, 1) * 1.25 - 0.25, 0, 1))
        # What is left of the paper around the box would turn into a frame.
        edge = max(1, round(0.3 * letter / scale))
        for side in (np.s_[:edge], np.s_[-edge:], np.s_[:, :edge], np.s_[:, -edge:]):
            turned[side] = white
        result[y0:y1, x0:x1] = np.clip(turned, 0, 255).astype(np.uint8)
    return result


def next_page(rgb, mirrored=False):
    """Where the fold of an open book runs, when the photo shows a strip of the page on the
    left of it (or, `mirrored`, on the right): (x at mid-height, slope) in page widths and
    heights. The light changes along the whole of a fold, and no line of text crosses it."""
    scale = 1000 / max(rgb.shape[:2])
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    gray = np.ascontiguousarray(gray[:, ::-1]) if mirrored else gray
    rows, columns = gray.shape
    stats = cv2.connectedComponentsWithStats(text_mask(gray), 8)[2][1:]
    letters = stats[stats[:, cv2.CC_STAT_HEIGHT] >= 5].astype(float)
    if len(letters) < 50 or columns < 100:
        return None
    left, right, middle = letters[:, 0], letters[:, 0] + letters[:, 2], letters[:, 1] + letters[:, 3] / 2
    paper = cv2.GaussianBlur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8)), (1, 9), 0).astype(np.float32)
    change = np.zeros_like(paper)
    change[:, 6:-6] = (paper[:, 12:] - paper[:, :-12]) / np.maximum(paper[:, 6:-6], 30)
    along, found = np.arange(rows), []
    for slope in np.arange(-0.16, 0.161, 0.01):
        for place in np.arange(0.02 * columns, 0.3 * columns, 2):
            across = place + slope * (along - rows / 2)
            inside = (across >= 6) & (across < columns - 6)
            steps = change[along[inside], across[inside].astype(int)]
            share = max((steps > 0.035).sum(), (steps < -0.035).sum()) / rows
            if share >= FOLD_SEEN:
                found.append((share, place, slope))
    for _, place, slope in sorted(found, key=lambda line: -line[0]):
        shift = slope * (middle - rows / 2)
        beyond, crossed = right - shift <= place + 1, (left - shift < place - 1) & (right - shift > place + 1)
        if crossed.sum() > 3:
            continue
        lines = {}
        for number in np.argsort(middle):
            line = next((line for line in lines if abs(line - middle[number]) < 8), middle[number])
            lines.setdefault(line, ([], []))[not beyond[number]].append(number)
        over = [side for side in lines.values() if side[0]]
        # The photo cuts through the lines of the next page.
        cut = sum(left[side[0]].min() < 0.012 * columns for side in over)
        # Words on both sides with no more than a space between them: only a shadow.
        through = sum(bool(side[1]) and left[side[1]].min() - right[side[0]].max() < 7 for side in over)
        if len(over) >= 3 and cut >= 3 and through <= 0.2 * len(over):
            return place / columns, slope * rows / columns
    return None


def without_next_page(rgb):
    """The page with bare paper where the photo shows a strip of the one beside it."""
    rows, columns = rgb.shape[:2]
    for mirrored in (False, True):
        fold = next_page(rgb, mirrored)
        if fold is None:
            continue
        view = rgb[:, ::-1] if mirrored else rgb
        # The paper beside the fold goes on to the rim.
        reach = max(9, columns // 60)
        edge = np.rint((fold[0] + fold[1] * (np.arange(rows) / rows - 0.5)) * columns).astype(int).clip(0, columns - 1)
        beside = np.stack([np.percentile(view[row, start:start + reach], 80, axis=0) for row, start in enumerate(edge)])
        beside = cv2.blur(cv2.morphologyEx(beside[:, None].astype(np.float32), cv2.MORPH_CLOSE, np.ones((columns // 30 | 1, 1), np.uint8)),
                          (1, columns // 30 | 1)).reshape(rows, 1, 3)
        view = np.where((np.arange(columns) < edge[:, None])[..., None], beside, view).astype(np.uint8)
        rgb = np.ascontiguousarray(view[:, ::-1] if mirrored else view)
    return rgb


def share_painted(box, painted):
    """How much of a box, in page fractions, lies where the next page was painted over."""
    rows, columns = painted.shape
    part = painted[int(box[1] * rows):int(box[3] * rows) + 1, int(box[0] * columns):int(box[2] * columns) + 1]
    return part.mean() if part.size else 0


def detect_rotation(rgb, args):
    """Ask Tesseract OSD how far the page must turn clockwise to stand upright."""
    gray = scan_image(rgb)
    scale = min(1.0, 2000 / max(gray.shape))
    if scale < 1:
        gray = cv2.resize(gray, (max(2, round(gray.shape[1] * scale)), max(2, round(gray.shape[0] * scale))),
                          interpolation=cv2.INTER_AREA)
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-osd-") as directory:
        path = Path(directory) / "page.pnm"
        Image.fromarray(gray).save(path, format="PPM")
        try:
            result = subprocess.run([args.tesseract, str(path), "stdout", "--psm", "0", "--dpi", "300"],
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=args.ocr_timeout)
        except subprocess.TimeoutExpired:
            return 0, None
    rotate = re.search(r"^Rotate:\s*(\d+)", result.stdout, re.M)
    confidence = re.search(r"^Orientation confidence:\s*([\d.]+)", result.stdout, re.M)
    # OSD exits non-zero on pages with too few characters; treat as upright.
    if result.returncode or not rotate or not confidence:
        return 0, None
    return int(rotate.group(1)) % 360, float(confidence.group(1))


def ink_mask(gray):
    """Dark marks on the paper: letters, mostly. Shadows are slow, ink is sudden."""
    darkness = cv2.subtract(cv2.medianBlur(gray, 51), gray)
    return (darkness > max(25.0, float(np.percentile(darkness, 99.5)) * 0.4)).astype(np.uint8)


def letter_height(gray, ink=None):
    """Typical letter height in pixels, or None for a page with hardly any text."""
    ink = ink_mask(gray) if ink is None else ink
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    heights, widths = stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH]
    letters = ((heights >= 3) & (heights < gray.shape[0] * 0.08) & (widths < gray.shape[1] * 0.2)
               & (stats[1:, cv2.CC_STAT_AREA] >= 6))
    if letters.sum() <= 30:
        return None
    # Dot leaders in a table of contents are thousands of specks; counted as
    # letters they make 45 px text look 7 px tall. Letters are at least a third
    # of the tallest marks around them.
    candidates = heights[letters]
    candidates = candidates[candidates >= 0.35 * np.percentile(candidates, 95)]
    return float(np.median(candidates))


def leader_dots(gray, height):
    """Dot leaders: which bar each speck belongs to (0: none), and the speck mask."""
    block = int(2 * height) | 1
    ink = cv2.adaptiveThreshold(gray, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, LEADER_CONTRAST)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    # Any width: in a slightly soft photo neighboring dots melt into dashes.
    wide, tall, area = (stats[:, i] for i in (cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT, cv2.CC_STAT_AREA))
    # The dots of a bold heading are taller, but round and solid as no letter is.
    bold = (np.maximum(wide, tall) <= 1.5 * LEADER_HEIGHT * height) & (area >= 0.65 * wide * tall)
    specks = ((tall <= LEADER_HEIGHT * height) | bold) & (area >= 2)
    specks[0] = False
    dots = specks[labels].astype(np.uint8)
    # Specks in a row join into a long thin bar; the dots of i, ö and ü do not.
    reach = max(3, round(0.9 * height)) | 1
    bars = cv2.morphologyEx(dots, cv2.MORPH_CLOSE, np.ones((1, reach), np.uint8))
    _, bar_labels, bar_stats, _ = cv2.connectedComponentsWithStats(bars, 8)
    leaders = ((bar_stats[:, cv2.CC_STAT_WIDTH] >= 3 * height)
               & (bar_stats[:, cv2.CC_STAT_HEIGHT] <= 0.6 * height + 0.15 * bar_stats[:, cv2.CC_STAT_WIDTH]))
    leaders[0] = False
    bar_labels[~leaders[bar_labels]] = 0
    # A smudged dot or two in the middle of a leader belong to it all the same.
    small = np.maximum(wide, tall) <= 1.6 * LEADER_HEIGHT * height
    smudged = np.zeros(len(stats), bool)
    smudged[np.unique(labels[bar_labels > 0])] = True
    smudged &= small & ~specks
    smudged[0] = False
    return np.where((dots > 0) | smudged[labels], bar_labels, 0)


def erase_rim(gray, height):
    """Turn what lies beyond the page into paper: dark blots at the photo's border,
    such as a sliver of desk or the next page, make Tesseract drop whole columns."""
    dark = (gray < 128).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dark, 8)
    left, top, wide, tall, area = stats.T
    rows, columns = gray.shape
    border = (left == 0) | (top == 0) | (left + wide == columns) | (top + tall == rows)
    # Letters cut by the border stay; so does a page that is dark itself.
    blots = border & (np.maximum(wide, tall) > 3 * height) & (area < 0.1 * gray.size)
    blots[0] = False
    if not blots.any():
        return gray
    cleaned = gray.copy()
    halo = max(1, round(0.2 * height)) * 2 + 1
    cleaned[cv2.dilate(blots[labels].astype(np.uint8), np.ones((halo, halo), np.uint8)) > 0] = 255
    return cleaned


def erase_leaders(gray, height):
    """Turn dot leaders into paper. Tesseract reads them as garbage letters, and
    in a table of contents loses the page numbers behind them."""
    leader = (leader_dots(gray, height) > 0).astype(np.uint8)
    if not leader.any():
        return gray
    cleaned = gray.copy()
    halo = max(1, round(0.12 * height)) * 2 + 1
    cleaned[cv2.dilate(leader, np.ones((halo, halo), np.uint8)) > 0] = 255
    return cleaned


def text_baselines(gray, height, leaders=True):
    """Chains of letters that sit on one line: a list of (x, bottom) point arrays."""
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink_mask(gray), 8)
    x, y, w, h = (stats[1:, column].astype(np.float64) for column in range(4))
    letters = (h >= 0.55 * height) & (h <= 2.6 * height) & (w <= 12 * height) & (w >= 0.1 * height)
    x, y, w, h = x[letters], y[letters], w[letters], h[letters]
    order = np.argsort(x)
    x, y, w, h = x[order], y[order], w[order], h[order]
    right, bottom = x + w, y + h
    following = np.full(len(x), -1)
    previous = {}
    for index in range(len(x)):
        # The nearest letter to the right that shares at least half its height.
        start = index + 1
        stop = np.searchsorted(x, right[index] + 2.5 * height, side="right")
        if start >= stop:
            continue
        near = slice(start, stop)
        overlap = np.minimum(bottom[index], bottom[near]) - np.maximum(y[index], y[near])
        gap = x[near] - right[index]
        fits = (overlap >= 0.5 * np.minimum(h[index], h[near])) & (gap >= -0.5 * height)
        if not fits.any():
            continue
        best = start + int(np.argmin(np.where(fits, np.abs(gap), np.inf)))
        rival = previous.get(best)
        if rival is not None:
            if abs(x[best] - right[rival]) <= abs(x[best] - right[index]):
                continue
            following[rival] = -1
        previous[best], following[index] = index, best
    lines = []
    for index in range(len(x)):
        if index in previous:
            continue
        chain = [index]
        while following[chain[-1]] >= 0:
            chain.append(following[chain[-1]])
        chain = np.array(chain)
        if len(chain) >= 8 and right[chain[-1]] - x[chain[0]] >= 10 * height:
            lines.append((x[chain] + w[chain] / 2, bottom[chain]))
    if not leaders:
        return lines
    # A dot leader is a ruler somebody already drew along the line.
    dots = leader_dots(gray, height)
    rows, columns = np.nonzero(dots)
    bars = dots[rows, columns]
    for bar in np.unique(bars):
        chosen = bars == bar
        start, stop = columns[chosen].argmin(), columns[chosen].argmax()
        # It runs from a title to a page number; rows of specks with no letter at
        # either end are the weave of a tablecloth.
        beside = [((np.abs(edge - bar_x) <= 2 * height) & (np.abs(bottom - bar_y) <= 0.6 * height)).any()
                  for edge, bar_x, bar_y in ((right, columns[chosen][start], rows[chosen][start]),
                                             (x, columns[chosen][stop], rows[chosen][stop]))]
        if not any(beside):
            continue
        places = (columns[chosen] // max(1.0, height / 2)).astype(np.int64)
        counts = np.bincount(places)
        used = counts > 0
        if used.sum() >= 8:
            lines.append((np.bincount(places, columns[chosen])[used] / counts[used],
                          np.bincount(places, rows[chosen])[used] / counts[used]))
    return lines


def fit_bend(lines, height):
    """One smooth surface for all lines: how far each point of the page sank or
    rose from where its line crosses the middle column. None without enough text."""
    xs, ys = np.concatenate([line[0] for line in lines]), np.concatenate([line[1] for line in lines])
    owner = np.repeat(np.arange(len(lines)), [len(line[0]) for line in lines])
    box = xs.min(), xs.max(), ys.min(), ys.max()
    powers = [(p, q) for p in range(1, FLATTEN_DEGREE[0] + 1) for q in range(FLATTEN_DEGREE[1] + 1)]

    def terms(x, y):
        u = (2 * np.clip(x, box[0], box[1]) - box[0] - box[1]) / max(1.0, box[1] - box[0])
        v = (2 * np.clip(y, box[2], box[3]) - box[2] - box[3]) / max(1.0, box[3] - box[2])
        # Where the sheet dives into the binding, the last few letters drop off steeply.
        ends = [np.exp((side * u - 1) / FLATTEN_EDGE) * v ** q for side in (-1, 1) for q in range(3)]
        return np.stack([u ** p * v ** q for p, q in powers] + ends, axis=-1)

    matrix = terms(xs, ys)
    weights = np.ones(len(xs))
    for _ in range(12):
        # Every line has its own unknown level; removing each line's weighted
        # mean leaves only the shared bend to solve for.
        total = np.bincount(owner, weights)
        level = np.bincount(owner, weights * ys) / total
        means = np.stack([np.bincount(owner, weights * column) / total for column in matrix.T], axis=1)
        a, b = matrix - means[owner], ys - level[owner]
        normal = a.T @ (a * weights[:, None]) + np.eye(matrix.shape[1]) * 1e-4 * len(xs)
        bend = np.linalg.solve(normal, a.T @ (b * weights))
        error = b - a @ bend
        # Descenders and commas hang below the baseline: trust them less.
        weights = 1 / np.maximum(1.0, (error / (0.12 * height)) ** 2)
    return (lambda x, y: terms(x, y) @ bend), box


def remap_rows(rgb, source):
    """Move pixels up and down: `source` is a coarse grid of the rows to read from."""
    tall, wide = rgb.shape[:2]
    rows, columns = np.linspace(0, len(source) - 1, tall), np.linspace(0, source.shape[1] - 1, wide)
    left = np.minimum(columns.astype(int), source.shape[1] - 2)
    part = (columns - left).astype(np.float32)
    flat = np.empty_like(rgb)
    # In strips, because full-size maps of a 24 MP photo take 200 MB per worker.
    for start in range(0, tall, 256):
        strip = rows[start:start + 256]
        top = np.minimum(strip.astype(int), len(source) - 2)
        share = (strip - top)[:, None]
        coarse = (source[top] * (1 - share) + source[top + 1] * share).astype(np.float32)
        map_y = coarse[:, left] * (1 - part) + coarse[:, left + 1] * part
        map_x = np.broadcast_to(np.arange(wide, dtype=np.float32), map_y.shape)
        first = max(0, int(map_y.min()) - 3)
        last = min(tall, int(map_y.max()) + 5)
        flat[start:start + len(strip)] = cv2.remap(rgb[first:last], map_x.copy(), map_y - first,
                                                  cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return flat


def widen_ends(rgb, height):
    """The page with its letters as wide beside the fold as in the middle. Where the sheet
    dives into the binding, the camera sees it from the side: 'kısmına' takes half its room.
    Returns the page and the narrowest share it found, 1 for a page left as it was."""
    if not height:
        return rgb, 1.0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    rows, columns = gray.shape
    scale = min(1.0, FLATTEN_LETTER_PX / height)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    folds = [(mirrored, fold) for mirrored in (False, True) for fold in [next_page(rgb, mirrored)] if fold]
    x, wide = [], []
    for across, bottom in text_baselines(small, height * scale, leaders=False):
        across, bottom = across / scale, bottom / scale
        # From the middle of a letter to that of the next one in the same word.
        steps, middles, level = np.diff(across) / height, (across[1:] + across[:-1]) / 2, bottom[1:]
        kept = (steps > 0.15) & (steps < 1.5)
        for mirrored, fold in folds:
            edge = (fold[0] + fold[1] * (level / rows - 0.5)) * columns
            kept &= middles < columns - edge if mirrored else middles > edge
        x.append(middles[kept])
        wide.append(steps[kept])
    if len(x) < 5 or sum(map(len, x)) < 300:
        return rgb, 1.0
    x, wide = np.concatenate(x), np.concatenate(wide)
    start, end = np.percentile(x, (0.5, 99.5))
    middle = wide[(x > start + 0.3 * (end - start)) & (x < end - 0.3 * (end - start))]
    if len(middle) < 100 or end - start < 30 * height:
        return rgb, 1.0
    middle, spread = middle.mean(), middle.std()
    places = np.arange(columns, dtype=np.float64)
    share = np.ones(columns)
    for edge, inward in ((start, 1), (end, -1)):
        away = np.maximum(0, (x - edge) * inward) / height
        near = away < 0.3 * (end - start) / height
        best = None
        for reach in (1.5, 2, 3, 4, 6, 8):
            fall = np.exp(-away[near] / reach)
            loss = fall @ (1 - wide[near] / middle) / (fall @ fall)
            error = ((1 - loss * fall - wide[near] / middle) ** 2).sum()
            if best is None or error < best[0]:
                best = error, loss, reach, loss * math.sqrt(fall @ fall) / (spread / middle)
        _, loss, reach, certain = best
        # Readers make do with letters that are only a little narrow.
        if loss < 0.35 or certain < 4:
            continue
        away = (places - edge) * inward / height
        share *= np.where(away >= 0, 1 - min(loss, 0.6) * np.exp(-np.maximum(away, 0) / reach), 1)
    if share.min() == 1:
        return rgb, 1.0
    # Every column takes the room it had on the paper.
    room = np.cumsum(1 / share)
    size = round(room[-1])
    source = np.interp(np.arange(size) + 1, room, places).astype(np.float32)
    # One remap can take no more than 32767 rows; a page has a tenth of that.
    across, down = np.meshgrid(source, np.arange(rows, dtype=np.float32))
    return cv2.remap(rgb, across, down, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), float(share.min())


def flatten_page(rgb):
    """Straighten the curved text lines of a book page. Returns the page and the
    largest bend removed in letter heights, or the untouched page and 0."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    height = letter_height(gray)
    if height is None:
        return rgb, 0.0
    scale = min(1.0, FLATTEN_LETTER_PX / height)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        height *= scale
    lines = text_baselines(gray, height)
    if len(lines) < 5:
        return rgb, 0.0
    tall, wide = gray.shape
    bend, box = fit_bend(lines, height)
    # Sample the surface on a coarse grid; it is far smoother than the letters.
    columns = np.linspace(0, wide - 1, 65)
    rows = np.linspace(0, tall - 1, 129)
    grid_x, grid_y = np.meshgrid(columns, rows)
    sunk = bend(grid_x, grid_y)
    level = grid_y - sunk
    inside = ((grid_x >= box[0]) & (grid_x <= box[1]) & (grid_y >= box[2]) & (grid_y <= box[3]))
    # A straight tilt is no bend; Tesseract and the DOCX handle that already.
    tilt = np.polyfit(grid_x[inside], sunk[inside], 1)
    strength = float(np.abs(sunk - np.polyval(tilt, grid_x))[inside].max()) / height
    if strength < FLATTEN_LEAST_BEND or np.diff(level, axis=0).min() <= 0.3 * (rows[1] - rows[0]):
        return rgb, 0.0
    source = np.stack([np.interp(rows, level[:, column], rows) for column in range(len(columns))], axis=1)
    return remap_rows(rgb, source / scale), strength


def without_end_marks(gray, height, words):
    """Drop the solid triangle or square that closes a proof at the right margin: it is
    read as a 4, an A or a quote."""
    kept = []
    for i, word in enumerate(words):
        text, left, top, width, tall, line = word
        last = i + 1 == len(words) or words[i + 1][5] != line
        if last and len(text) <= 2 and (not i or words[i - 1][5] != line or (
                left - words[i - 1][1] - words[i - 1][3]) * gray.shape[1] > 2.5 * height):
            x, y = int(left * gray.shape[1]), int(top * gray.shape[0])
            piece = gray[y:y + max(1, int(tall * gray.shape[0])), x:x + max(1, int(width * gray.shape[1]))]
            ink = np.pad((piece < 150).astype(np.uint8), 1)
            # No letter has strokes this wide for its size.
            if min(piece.shape) >= 5 and cv2.distanceTransform(ink, cv2.DIST_L2, 5).max() > 0.2 * max(piece.shape):
                continue
        kept.append(word)
    return kept


def solid_bullets(gray, height, words):
    """Filled squares and dots that open a list item. Tesseract takes a column of
    them for a picture and drops it, or reads each as an 'm'."""
    if not words:
        return words
    _, ink = cv2.threshold(gray, 110, 1, cv2.THRESH_BINARY_INV)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    wide, tall = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    solid = ((np.minimum(wide, tall) >= 0.4 * height) & (np.maximum(wide, tall) <= 1.3 * height)
             & (np.maximum(wide, tall) <= 1.3 * np.minimum(wide, tall))
             & (stats[:, cv2.CC_STAT_AREA] >= 0.75 * wide * tall))
    solid[0] = False
    h, w = gray.shape
    for left, top, width, tall in stats[solid][:, :4] / (w, h, w, h):
        right, middle, letter = left + width, top + tall / 2, height / w
        # Words on this row, by the gap between the glyph and the word.
        row = [word for word in words if word[2] <= middle <= word[2] + word[4]]
        covering = [word for word in row if word[1] < right and word[1] + word[3] > left]
        if any(len(word[0]) > 2 for word in covering):
            continue
        after = [word for word in row if 0.3 * letter <= word[1] - right <= 4 * letter]
        before = [word for word in row if word not in covering and 0 <= left - word[1] - word[3] <= 3 * letter]
        if not after or before:
            continue
        line = min(after, key=lambda word: word[1])[5]
        words = [word for word in words if word not in covering]
        place = next(index for index, word in enumerate(words) if word[5] == line)
        words.insert(place, ("■", float(left), float(top), float(width), float(tall), line))
    return words


def photo_quality(rgb, megapixels):
    """Warnings for photos OCR will struggle with, tiny letters or blur: (kind, message)."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ink = ink_mask(gray)
    height = letter_height(gray, ink)
    if height is None:
        # A cover or a blank page: nothing worth judging.
        return []
    warnings = []
    if height < SMALL_LETTER_PX:
        if megapixels < 2:
            warnings.append(("shrunk", say("Warning: small text (letters about {height:.0f} px, photo {megapixels:.1f} MP): "
                                           "OCR will miss words. Messaging apps shrink photos; send the original as a file.",
                                           height=height, megapixels=megapixels)))
        else:
            warnings.append(("small", say("Warning: small text (letters about {height:.0f} px): OCR will miss words. "
                                          "Get closer to the page.", height=height)))
    # Judge blur at a common letter size, so big soft letters are not punished.
    factor = 20 / height
    size = (max(2, round(gray.shape[1] * factor)), max(2, round(gray.shape[0] * factor)))
    resized = cv2.resize(gray, size, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC)
    near = cv2.resize(cv2.dilate(ink, np.ones((5, 5), np.uint8)), size, interpolation=cv2.INTER_NEAREST)
    if near.any() and cv2.Laplacian(resized, cv2.CV_64F)[near > 0].var() < BLURRY_SHARPNESS:
        warnings.append(("blurry", say("Warning: the photo looks blurry: OCR will miss words. "
                                       "Hold still and let the camera focus.")))
    return warnings


def find_gutter(rgb):
    """The column where a two-page spread folds, or None when there is no such fold.

    Between the two pages runs a strip with no text: the margins and the gutter.
    The fold is the darkest column of the text-free strip nearest the middle,
    and it must be noticeably darker than the paper beside it.
    """
    width = rgb.shape[1]
    scale = min(1.0, 1000 / width)
    small = rgb if scale == 1 else cv2.resize(
        rgb, (max(2, round(width * scale)), max(2, round(rgb.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    rows = slice(round(h * 0.05), round(h * 0.95))
    window = np.ones(max(3, w // 100)) / max(3, w // 100)
    text = np.convolve(ink_mask(gray)[rows].mean(axis=0), window, mode="same")
    light = np.convolve(gray[rows].mean(axis=0), window, mode="same")
    sides = min(text[:round(w * 0.4)].mean(), text[round(w * 0.6):].mean())
    if sides < 0.002:
        return None
    start, stop = round(w * 0.35), round(w * 0.65)
    quiet = np.flatnonzero(text[start:stop] < sides * 0.15) + start
    if not len(quiet):
        return None
    runs = np.split(quiet, np.flatnonzero(np.diff(quiet) > 1) + 1)
    run = min(runs, key=lambda columns: abs(columns.mean() - w / 2))
    fold = int(run[np.argmin(light[run])])
    # A binding casts a shadow; the gap between a table of contents and its page
    # numbers does not. Without one, this is a single page with a quiet column.
    reach = round(w * 0.05)
    if light[fold] > light[max(0, run[0] - reach):run[-1] + reach + 1].max() * GUTTER_SHADOW:
        return None
    return round(fold / scale)
