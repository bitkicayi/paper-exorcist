def load_formula_models(directory, threads):
    """ONNX sessions for finding formulas and reading them as LaTeX."""
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.log_severity_level = 3
    sessions = [onnxruntime.InferenceSession(os.path.join(directory, name), options, providers=["CPUExecutionProvider"])
                for name in FORMULA_FILES[:3]]
    with open(os.path.join(directory, FORMULA_FILES[3]), encoding="utf-8") as file:
        vocabulary = json.load(file)["model"]["vocab"]
    # Byte-level BPE writes bytes as printable characters; only a space matters here.
    return (*sessions, {number: token.replace("Ġ", " ") for token, number in vocabulary.items()})


def find_formulas(rgb, finder):
    """Boxes of formulas in pixels: (x0, y0, x1, y1, stands alone on its line)."""
    h, w = rgb.shape[:2]
    found = []
    # Small letters show at the larger size, wide formulas hold together at the smaller.
    for side in FORMULA_PAGE_PX:
        scale = side / max(h, w)
        size = round(w * scale), round(h * scale)
        canvas_h, canvas_w = (math.ceil(length / 32) * 32 for length in size[::-1])
        board = np.full((canvas_h, canvas_w, 3), 114, np.uint8)
        board[:size[1], :size[0]] = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
        rows = finder.run(None, {"images": board.transpose(2, 0, 1)[None].astype(np.float32) / 255})[0][0].T
        for x, y, bw, bh, inline, alone in rows[rows[:, 4:].max(axis=1) >= FORMULA_SCORE].tolist():
            found.append((max(0, (x - bw / 2) / scale), max(0, (y - bh / 2) / scale), min(w, (x + bw / 2) / scale),
                          min(h, (y + bh / 2) / scale), alone > inline, max(alone, inline)))

    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    def shared(a, b):
        return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))

    kept = []
    for box in sorted(found, key=lambda box: -box[5]):
        if all(shared(box, other) < 0.45 * (area(box) + area(other) - shared(box, other)) for other in kept):
            kept.append(box)
    # 'x and y' found once as a whole and once in pieces: the pieces win when they
    # fill most of it, for the word between them is not part of any formula.
    result = []
    while kept:
        box = kept.pop(kept.index(max(kept, key=area)))
        pieces = [other for other in kept if shared(box, other) > 0.7 * area(other)]
        filled = sum(piece[2] - piece[0] for piece in pieces) / (box[2] - box[0])
        if pieces and (len(pieces) > 1 and filled >= 0.7 or box[5] < 0.5 * max(piece[5] for piece in pieces)
                       # A block of formulas, and the same block with the remarks beside it.
                       or any(piece[5] > 1.25 * box[5] and area(piece) > 0.35 * area(box) for piece in pieces)):
            continue
        kept = [other for other in kept if other not in pieces]
        result.append(box[:5])
    return sorted(result, key=lambda box: (box[1], box[0]))


def fit_formulas(boxes, page, letter):
    """Make the boxes end where the formulas do. `page` is the gray page from even_ink.
    Returns the boxes, the glyphs as rows of (x0, y0, x1, y1), and the page at `scale`
    with the number of the glyph in each pixel."""
    scale = min(1.0, 20 / letter)
    small = cv2.resize(page, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    _, labels, stats, _ = cv2.connectedComponentsWithStats((small < 150).astype(np.uint8), connectivity=8)
    glyphs = np.column_stack([stats[:, :2], stats[:, :2] + stats[:, 2:4]]) / scale
    middle_x, middle_y = (glyphs[:, 0] + glyphs[:, 2]) / 2, (glyphs[:, 1] + glyphs[:, 3]) / 2
    # The first one is the paper.
    middle_x[0] = middle_y[0] = -1
    wide, tall = glyphs[:, 2] - glyphs[:, 0], glyphs[:, 3] - glyphs[:, 1]
    rows = []
    for x0, y0, x1, y1, alone in boxes:
        level = (middle_y > y0) & (middle_y < y1)
        # Steps of a proof, one above the other, with a remark beside each: every step
        # belongs on the line of its remark.
        beside = np.flatnonzero(level & (tall > 0.5 * letter) & (tall < 1.7 * letter)
                                & (middle_x > x1 + 0.5 * letter) & (middle_x < x1 + 20 * letter))
        beside = beside[np.argsort(middle_y[beside])]
        groups = [group for group in np.split(beside, np.flatnonzero(np.diff(middle_y[beside]) > 0.7 * letter) + 1) if len(group) >= 3]
        # What starts much further out is no remark but the next page.
        start = min((middle_x[group].min() for group in groups), default=0)
        lines = [float(np.median(middle_y[group])) for group in groups if middle_x[group].min() < start + 8 * letter]
        if not alone or len(lines) < 2:
            rows.append((x0, y0, x1, y1, alone))
            continue
        inside = level & (middle_x > x0) & (middle_x < x1)
        used = np.zeros(int(y1) + 2, bool)
        for top, bottom in glyphs[inside][:, [1, 3]]:
            used[int(top):int(bottom) + 1] = True
        cuts = [y0]
        for above, below in zip(lines, lines[1:]):
            # The first gap under a line: a bar over a letter belongs to the next one.
            gap = np.flatnonzero(~used[int(above + 0.5 * letter):int(below)])
            cuts.append(above + 0.5 * letter + gap[0] + 1 if len(gap) else (above + below) / 2)
        for top, bottom in zip(cuts, cuts[1:] + [y1]):
            part = glyphs[inside & (middle_y > top) & (middle_y < bottom)]
            if len(part):
                air = 0.15 * letter
                rows.append((part[:, 0].min() - air, max(top, part[:, 1].min() - air),
                             part[:, 2].max() + air, min(bottom, part[:, 3].max() + air), False))
    result = []
    for x0, y0, x1, y1, alone in rows:
        level = (middle_y > y0) & (middle_y < y1)
        # A bracket cut in half, or a bar just above, is part of it.
        cut = level & (wide < 0.6 * letter) & (tall > 1.1 * letter) & (tall < 3 * letter) & (
            np.minimum(glyphs[:, 2], x1) - np.maximum(glyphs[:, 0], x0) > 0.2 * wide)
        bar = ((middle_x > x0) & (middle_x < x1) & (wide > 0.4 * letter) & (tall < 0.3 * letter)
               & (middle_y <= y0) & (middle_y > y0 - 0.3 * letter))
        if cut.any():
            x0, x1 = min(x0, glyphs[cut, 0].min() - 1), max(x1, glyphs[cut, 2].max() + 1)
        if bar.any():
            y0 = glyphs[bar, 1].min() - 1
            level = (middle_y > y0) & (middle_y < y1)
        inside = np.flatnonzero(level & (middle_x > x0) & (middle_x < x1))
        if len(inside):
            # The apostrophe of an ending that follows, as in x'in, is not a prime.
            clear = inside[np.maximum(tall, wide)[inside] > 0.2 * letter]
            last = max(clear if len(clear) else inside, key=lambda number: glyphs[number, 2])
            after = level & (glyphs[:, 0] > middle_x[last]) & (middle_x > x1)
            marks = inside[(tall[inside] < 0.65 * letter) & (tall[inside] > 0.2 * letter) & (wide[inside] < 0.42 * letter)
                           & (glyphs[inside, 3] < 0.4 * y0 + 0.6 * y1) & (glyphs[inside, 0] > glyphs[last, 0] - 0.4 * letter)]
            # Two of them close a quotation.
            if len(marks) == 1 and marks[0] == last and after.any() and (
                    glyphs[after, 0].min() - glyphs[last, 2] < 0.6 * letter):
                x1 = glyphs[last, 0] - 1
            # Three dots before it say 'therefore'.
            before = np.flatnonzero(level & (middle_x > x0 - 3 * letter) & (middle_x < x0))
            if len(before) == 3 and (np.maximum(tall, wide)[before] < 0.4 * letter).all():
                x0 = glyphs[before, 0].min() - 1
        result.append((x0, y0, x1, y1, alone))
    glyphs[0] = 0
    return result, glyphs, labels, scale


def latex_signs(latex):
    """How many signs this puts on paper."""
    return len(re.findall(r"\\[A-Za-z]+|[^\s{}^_\\]", re.sub(
        r"\\(?:[,!:; ]|(?:math|text|operator)(?!circled)[a-z]+|begin \{[^}]*\}|end \{[^}]*\}|left|right|bf|it|rm|big+[lr]?)", " ", latex)))


def guess_tokens(written, known, count=8):
    """What probably comes next: whatever followed the same few tokens elsewhere on the page."""
    for length in (4, 3, 2, 1):
        following = known.get(tuple(written[-length:]))
        if following:
            guess = list(following[:count])
            # A guess goes on from a guess.
            while len(guess) < count:
                more = known.get(tuple((written + guess)[-length:]))
                if not more:
                    break
                guess += more[:count - len(guess)]
            return guess
    return []


def read_formulas(crops, limits, known, encoder, decoder, vocabulary):
    """LaTeX and confidence (0-1) of each cropped formula. No reading goes on for more than
    its limit of signs. `known` remembers what was read, for guess_tokens."""
    results = [("", 0.0)] * len(crops)
    # Formulas of similar length share a batch, and leave it as they finish.
    order = sorted(range(len(crops)), key=lambda number: crops[number].shape[1])
    for start in range(0, len(order), 8):
        running = order[start:start + 8]
        batch = np.stack([cv2.resize(crops[number], (384, 384), interpolation=cv2.INTER_AREA
                                     if min(crops[number].shape[:2]) > 384 else cv2.INTER_CUBIC)
                          for number in running])
        pixels = (batch.transpose(0, 3, 1, 2).astype(np.float32) / 255 - 0.5) / 0.5
        seen = encoder.run(None, {"pixel_values": pixels})[0]
        texts, doubt = [[1] for _ in running], [0.0] * len(running)
        while running:
            # The reader is asked for one token at a time, but in the same breath it can
            # confirm a guess at the next few. Only what it would have said itself counts.
            guesses = [guess_tokens(text, known) for text in texts]
            tokens = np.ones((len(running), max(len(text) + len(guess) for text, guess in zip(texts, guesses))), np.int64)
            for row, (text, guess) in enumerate(zip(texts, guesses)):
                tokens[row, :len(text) + len(guess)] = text + guess
            logits = decoder.run(None, {"input_ids": tokens, "encoder_hidden_states": seen})[0]
            going = []
            for row, (text, guess) in enumerate(zip(texts, guesses)):
                for step in range(len(guess) + 1):
                    said = logits[row, len(text) - 1]
                    following = int(said.argmax())
                    doubt[row] += float(np.log(np.exp(said - said[following]).sum()))
                    text.append(following)
                    if following == 2 or step == len(guess) or following != guess[step]:
                        break
                if text[-1] != 2:
                    # Lost: '1 2 1 2 1 2' until the end of time, read from a stain or an icon.
                    if len(text) <= FORMULA_MAX_TOKENS and latex_signs(
                            "".join(vocabulary[number] for number in text if number > 4)) <= limits[running[row]]:
                        going.append(row)
                    continue
                for length in (1, 2, 3, 4):
                    for place in range(length, len(text)):
                        known[tuple(text[place - length:place])] = text[place:place + 8]
                pieces = [vocabulary[number] for number in text if number > 4]
                # The reader forgets the backslash of these two.
                latex = "".join(" \\" + piece if piece in ("pmod", "bmod") and not before.endswith("\\") else piece
                                for before, piece in zip([""] + pieces, pieces))
                # Nothing starts with an ellipsis: these three dots are a triangle.
                latex = re.sub(r"^\s*\\ddots(?![A-Za-z])", r"\\therefore", latex)
                # Crumbs of the neighboring word look like a leading dot.
                latex = re.sub(r"^\s*(?:\\(?:cdot|quad|qquad|[,:;! ])(?![A-Za-z])\s*)+", "", latex)
                # A small fraction misread as scripts: nothing else has a bar down there.
                latex = re.sub(r"_ \{ \\overline \{ ((?:[^{}]|\{[^{}]*\})*)\} \} \^ \{ ([^{}]*)\}",
                               r"\\frac { \2} { \1}", latex)
                # A capital U between two sets joins them, and a lone raised letter is just small.
                latex = re.sub(r"(?<=[A-Z] )U(?= [A-Z])", r"\\cup", latex)
                latex = re.sub(r"^\s*(?:\{ \} )?\^ \{ ([^{}]*)\}\s*$", r"\1", latex)
                # A curly bracket in braces of its own would never find its other half.
                latex = re.sub(r"(?<![_^] )\{ (\\[{}]) \}", r"\1", latex)
                # A closing quote after a power is not in the power.
                latex = re.sub(r'\s*("|\\prime \\prime) \}\s*$', ' } "', latex)
                latex = re.sub(r"^\s*\\boldsymbol \{ ([A-Za-z]) \}\s*$", r"\1", latex)
                sure = 0.0 if "newcommand" in latex else math.exp(-doubt[row] / (len(pieces) + 1))
                results[running[row]] = latex.strip(), sure
            if len(going) < len(running):
                running, texts, doubt = ([kept[row] for row in going] for kept in (running, texts, doubt))
                seen = seen[going]
    return results


FORMULA_MODELS = None


def whole_formula(box, latex, glyphs, middles, letter):
    """The box without the words at its ends, and with the bracket it lacks."""
    x0, y0, x1, y1, alone = box
    tall, wide = glyphs[:, 3] - glyphs[:, 1], glyphs[:, 2] - glyphs[:, 0]
    level = (middles[:, 1] > y0) & (middles[:, 1] < y1)
    inside = level & (middles[:, 0] > x0) & (middles[:, 0] < x1)
    # 'p(E)'yi': the ending of the word is text.
    if re.search(r"\\(?:mathrm|operatorname|mathit|text|dim|sin)\b *(?:\{ [a-z](?: [a-z])+ \})?[ .,;:]*$", latex):
        mark = inside & (tall < 0.65 * letter) & (wide < 0.42 * letter) & (tall > 0.2 * letter) & (
            glyphs[:, 3] < 0.4 * y0 + 0.6 * y1) & (glyphs[:, 0] > x1 - 5 * letter)
        for spot in np.flatnonzero(mark)[np.argsort(-glyphs[mark, 0])]:
            # Unlike the top of a small fraction it has nothing below it.
            if not (inside & (glyphs[:, 1] > glyphs[spot, 3]) & (glyphs[:, 2] > glyphs[spot, 0])
                    & (glyphs[:, 0] < glyphs[spot, 2])).any():
                x1 = glyphs[spot, 0] - 1
                break
    word = re.match(r"\\(?:mathrm|operatorname|text) \{ ([a-z](?: [a-z])+) \}", latex)
    if word and word[1].replace(" ", "") not in LATEX_FUNCTIONS:
        first = glyphs[inside & (middles[:, 0] < x0 + letter * len(word[1]))]
        first = first[np.argsort(first[:, 0])]
        gaps = first[1:, 0] - np.maximum.accumulate(first[:, 2])[:-1]
        if len(gaps) and gaps.max() > 0.2 * letter:
            x0 = first[gaps.argmax() + 1, 0] - 1
    missing = latex.count("(") - latex.count(")")
    if missing:
        bracket = level & (tall > 1.1 * letter) & (wide < 0.7 * letter) & (
            np.abs(glyphs[:, 2] - x0) < 0.45 * letter if missing < 0 else np.abs(glyphs[:, 0] - x1) < 0.45 * letter)
        if bracket.any():
            x0, x1 = min(x0, glyphs[bracket, 0].min() - 1), max(x1, glyphs[bracket, 2].max() + 1)
    return x0, y0, x1, y1, alone


LONE_L = r"(?<![A-Za-z\\])(?<![A-Za-z0-9] )l(?![A-Za-z])(?! [A-Za-z])"


def ones_not_ells(readings):
    """The 1 of italic print is read as an l. Which one it was, the rest of the page tells."""
    together = " ; ".join(readings)
    # '[ l ]', 'l = 3', 'l - 1', 'k , l': here l is the name of something.
    named = re.search(rf"[\[|] *{LONE_L}|\( {LONE_L} \)|{LONE_L} (?:[_^=<>,|]|\\(?:in|le|ge|leq|geq|neq)\b|[-+] 1(?! \d))"
                      rf"|(?:[,=<>]|\\(?:in|le|ge|leq|geq|neq)) {LONE_L}|(?:^|; ){LONE_L}(?: ;|$)", together)
    counted = {letter for letter in re.findall(r"([A-Za-z]) _ \{ [02-9]", together)}

    def mended(latex):
        # No name stands right before a digit: m_{l4} is m_{14}.
        latex = re.sub(rf"{LONE_L}(?= \d)", "1", latex)
        if named:
            return latex
        latex = re.sub(rf"([A-Za-z]) _ \{{ {LONE_L} \}}", lambda match: f"{match[1]} _ {{ 1 }}" if match[1] in counted else match[0], latex)
        return re.sub(rf"{LONE_L}(?= [-+])|(?<=[-+] ){LONE_L}", "1", latex)

    return [mended(latex) for latex in readings]


def is_piece_of_word(latex):
    """Upright, bold or accented letters without anything to calculate, or a row of dots."""
    # '3. At' in bold, and the o of 'of' and a bold E, which are no Greek letters.
    latex = re.sub(r"^\d+ ?\.(?=.*[A-Za-z]{2})|~|\\omicron\b|\\(?=bf )", "", re.sub(r"\\mathbf \{ \\epsilon \}", r"\\mathbf { E }", latex))
    tokens = re.findall(r"\\[A-Za-z]+|[^\s{}]", latex)
    return any(token.startswith("\\") for token in tokens) and all(
        re.fullmatch(r"\\(?:math(?:rm|it|bf|tt|sf)|text[a-z]*|breve|i|c|cdots|ldots)|[A-Za-z.,^-]", token) for token in tokens)


def keep_formulas(rgb, found, languages=""):
    """The formulas that are on the page. The reader finds some in the folds of a hand, too."""
    # On a page of prose the finder sees them in italics, in 'ğı' and in three stars.
    if all(is_piece_of_word(latex) for _, _, latex, _ in found):
        return []
    strange = off_page(rgb) if found else None
    kept = []
    for (box, alone, latex, confidence), mended in zip(found, ones_not_ells([formula[2] for formula in found])):
        # A drawing full of circles.
        if len(re.findall(r"\\(?:textcircled|boxed)\b", latex)) >= 3:
            continue
        # The letters of the answers: 'D)' above 'E)'.
        if re.fullmatch(r"(?:[A-E]\))+", re.sub(r"\\(?:begin|end) ?\{ ?array ?\}(?: \{ [lcr] \})?|\\(?:mathsf|mathrm|mathbf|textsc|text)\b|[\\\s{}]", "", latex)):
            continue
        # A bent word at the end of a line: 'fizik_{sel}', 'tümle-'.
        upright = re.fullmatch(r"\\(?:mathrm|text|operatorname) \{ ((?:\\ |[a-zçğıöşü] )+(?:- )?(?:_ \{ (?:[A-Za-z] )+\} )?)\}", latex)
        word = re.sub(r"[\\\s{}_]", "", upright[1]).lower() if upright else ""
        # Two raised letters by themselves are the 'ya' of a word on a bent line.
        if re.fullmatch(r"\^ (?:\{ )?\\mathrm \{ [a-z] [a-z] \}(?: \})?", latex):
            continue
        if len(word) > 4 and (word.endswith("-") or any(speller.knows(word) for speller in spellers(languages).values())):
            continue
        if share_in(strange, box) < 0.3:
            kept.append((box, alone, mended, confidence))
    # The others may have been folds and shadows.
    return [] if all(is_piece_of_word(latex) for _, _, latex, _ in kept) else kept


def with_limits(boxes, letter, page=None):
    """What stands under a sum is found as a formula of its own now and then. It goes back."""
    boxes = list(boxes)

    def is_small(box):
        if box[3] - box[1] < 1.6 * letter:
            return True
        # A wide box with next to nothing in it.
        if page is None or box[3] - box[1] > 2.6 * letter:
            return False
        part = page[max(0, int(box[1])):int(box[3]) + 1, max(0, int(box[0])):int(box[2]) + 1]
        filled = np.flatnonzero((part < 128).sum(axis=0) > 1)
        return len(filled) > 0 and np.percentile(filled, 98) - np.percentile(filled, 2) < 0.4 * part.shape[1]

    for low in sorted(boxes, key=lambda box: box[1]):
        for number, high in enumerate(boxes):
            if (high is not low and is_small(low) and 1.6 * letter < high[3] - high[1] and -letter < low[1] - high[3] < 0.5 * letter
                    and high[0] < low[0] and low[2] < high[2] and high[4]):
                boxes[number] = (*high[:3], max(high[3], low[3]), high[4])
                boxes.remove(low)
                break
    return boxes


def page_formulas(rgb, args, boxes=None):
    """Formulas on the page, or in these boxes: (box in page fractions, stands alone, LaTeX, confidence)."""
    global FORMULA_MODELS
    if FORMULA_MODELS is None:
        # Loaded inside each worker: the runtime's threads do not survive a fork.
        FORMULA_MODELS = load_formula_models(args.formulas, max(1, (os.cpu_count() or 1) // args.page_jobs))
    h, w = rgb.shape[:2]
    boxes = boxes or find_formulas(rgb, FORMULA_MODELS[0])
    body = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)) if boxes else None
    clear = None
    if body:
        clear = even_ink(rgb, body)
        boxes, glyphs, labels, scale = fit_formulas(with_limits(boxes, body, clear), clear, body)
        clear = np.dstack([clear] * 3)
        middles = (glyphs[:, :2] + glyphs[:, 2:]) / 2

    def cut_out(page, box, soften=False, smooth=False):
        x0, y0, x1, y1 = box[:4]
        pad = max(3, round(0.12 * min(y1 - y0, x1 - x0)))
        left, top = max(0, int(x0) - pad), max(0, int(y0) - pad)
        crop = page[top:int(y1) + pad + 1, left:int(x1) + pad + 1]
        if not body:
            return crop
        # Crumbs of the neighbors turn into dots, hats and primes.
        tall, wide = crop.shape[:2]
        part = labels[int(top * scale):int((top + tall) * scale) + 1, int(left * scale):int((left + wide) * scale) + 1]
        numbers = np.unique(part)
        strange = numbers[~((middles[numbers] > (x0, y0)) & (middles[numbers] < (x1, y1))).all(axis=1) & (numbers > 0)]
        paper = np.percentile(crop, 80, axis=(0, 1))
        if len(strange):
            crumbs = cv2.dilate(np.isin(part, strange).astype(np.uint8), np.ones((7, 7), np.uint8))
            # Up to the blur of its own letters, not of theirs.
            crumbs[np.isin(cv2.dilate(np.where(np.isin(part, strange), 0, part).astype(np.float32), np.ones((3, 3))), 0, invert=True)] = 0
            crumbs = cv2.resize(crumbs, None, fx=1 / scale, fy=1 / scale, interpolation=cv2.INTER_NEAREST)[:tall, :wide]
            crop = crop.copy()
            crop[:crumbs.shape[0], :crumbs.shape[1]][crumbs > 0] = paper
        if smooth:
            # Glare breaks the letters into grains; out of focus they are letters again.
            crop = cv2.GaussianBlur(crop, (0, 0), 0.08 * body).astype(np.float32)
            dark, light = np.percentile(crop, (3, 80))
            crop = np.clip((crop - dark) / max(1, light - dark) * 255, 0, 255).astype(np.uint8)
            paper = np.full(3, 255)
        # A single letter blown up to fill the whole picture looks like anything but itself.
        # Smaller, the grain of the paper and of pale print is gone, but so are the
        # differences between the smallest letters.
        shrink = min(1.0, 28 / body) if soften or x1 - x0 < 1.3 * body else 1.0
        crop = cv2.resize(crop, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
        side, above = (max(0, math.ceil((least * body - length) * shrink / 2)) for least, length in ((3, wide), (1.8, tall)))
        return cv2.copyMakeBorder(crop, above, above, side, side, cv2.BORDER_CONSTANT, value=paper.tolist())

    def read(page, numbers, soften=False, smooth=False):
        """Read these boxes, and believe no reading that would not fit into its box."""
        # Signs side by side that fit into the box.
        room = [4 * (boxes[i][2] - boxes[i][0] + 0.5 * body) / body if body else math.inf for i in numbers]
        answers = read_formulas([cut_out(page, boxes[i], soften, smooth) for i in numbers], [2 * signs for signs in room],
                                known, *FORMULA_MODELS[1:])
        for signs, (latex, confidence) in zip(room, answers):
            rows = 2 if re.search(r"frac|matrix|array|aligned|stack|atop|set|sum|prod|int|lim|\^.*_|_.*\^", latex) else 1
            yield latex, confidence if latex_signs(latex) <= rows * signs else 0.0

    known = {}
    readings = list(read(rgb, range(len(boxes))))
    if body:
        again = []
        for i, (latex, confidence) in enumerate(readings):
            box = whole_formula(boxes[i], latex, glyphs, middles, body)
            # Faded letters read better with their ink restored, clear ones as they are.
            if confidence < 0.9 or box != boxes[i]:
                again.append((i, box != boxes[i]))
                boxes[i] = box
        for (i, mended), reading in zip(again, read(clear, [i for i, _ in again])):
            if mended or reading[1] > readings[i][1]:
                readings[i] = reading
        for way in ({"soften": True}, {"smooth": True}):
            again = [i for i, (_, confidence) in enumerate(readings) if confidence < 0.85]
            for i, (latex, confidence) in zip(again, read(clear, again, **way)):
                if confidence > readings[i][1]:
                    # Smoothed letters look bold.
                    readings[i] = re.sub(r"\\mathbf \{ (\w) \}", r"\1", latex) if "smooth" in way else latex, confidence
    found = []
    for (x0, y0, x1, y1, alone), (latex, confidence) in zip(boxes, readings):
        plain = re.sub(r"\\(math|text|under(left|right)arrow)[a-z]*|\\[,!:; ]|[{}\s]", "", latex)
        plain = plain.strip(".,;:~`'")
        # 'xi' or '12' is a word or a number, and a block of words (an address, a
        # caption) is no formula either: OCR reads those better.
        written = sum(map(len, re.findall("[A-Za-z]{4,}", re.sub(r"\\[a-z]+|[~.]", " ", plain))))
        prose = written >= 20 and written >= 0.5 * len(re.sub(r"\\[a-z]+", "", plain))
        # 'Çözüm:' in italics: letters and nothing else.
        tokens = re.findall(r"\\[A-Za-z]+|[^\s{}]", re.sub(r"\\[,!:; ]|~", " ", latex))
        prose = prose or (sum(bool(re.match(r"[A-Za-z]|\\(?:var)?sigma", token)) for token in tokens) >= 4 and not any(
            re.fullmatch(r"[^A-Za-z.,:;\\]", token) or token.startswith("\\") and not re.match(
                r"\\(?:(?:var)?sigma|c|O|[A-Za-z]*(?:math|text)[a-z]*|operatorname|bf|it|rm|(?:dd?)ot|hat|tilde|breve)$", token)
            for token in tokens))
        # A single big letter is the initial that opens a chapter.
        tokens = re.findall(r"\\[A-Za-z]+|[^\s{}]", latex)
        letter = ((alone or body and y1 - y0 > 2.2 * body) and re.fullmatch("[A-Za-z]", (tokens or [""])[-1])
                  and all(token[1:] in {*LATEX_ACCENTS, *LATEX_FONTS, *LATEX_ALPHABETS} for token in tokens[:-1]))
        # A grid with nothing in it.
        empty = not re.search(r"\\[A-Za-z]|[^\W_]|[=<>+-]", re.sub(r"\\begin \{[^{}]*\}(?: \{[^{}]*\})?|\\end \{[^{}]*\}|\\hline|\\[hv]space \{[^{}]*\}", "", latex))
        # One sign as big as a hand: the edge of the page.
        letter = letter or body and latex_signs(latex) <= 2 and max(x1 - x0, y1 - y0) > 8 * body
        if (confidence >= FORMULA_NONSENSE and plain and not prose and not letter
                and not re.fullmatch(r"[A-Za-z]{2,}|\d[\d,]*|\^?[oO]", plain) and not empty):
            found.append(((x0 / w, y0 / h, x1 / w, y1 / h), alone, latex, confidence))
    return keep_formulas(rgb, found, args.ocr_lang)


def letter_centers(text, left, width):
    """About where in a word each of its letters stands."""
    shares = [0.55 if ch in "iıljtfrI.,:;'’!()[]" else 1.5 if ch in "mwMW" else 1 for ch in text]
    return [left + width * (sum(shares[:i]) + share / 2) / sum(shares) for i, share in enumerate(shares)]


def place_formulas(words, formulas, letter):
    """Swap the words Tesseract made of each formula for a mark that stands for it.
    `letter` is the letter size in page fractions (width, height)."""
    words = [(FORMULA_MARKS.sub("", word[0]), *word[1:]) for word in words]
    for number, ((x0, y0, x1, y1), alone, latex, _) in enumerate(formulas):
        mark = chr(FORMULA_MARK + number)
        end = re.sub(r"[\s{}]", "", latex)[-1:]
        middle = (y0 + y1) / 2
        kept, before, after = [], "", ""
        tall = y1 - y0 > 2.2 * letter[1]
        start, stop = x0, x1
        row = []
        for word in words:
            text, left, top, width, height, line = word
            shared = min(x1, left + width) - max(x0, left)
            # A tall formula swallows whatever was read inside it, sums' bounds too.
            level = top <= middle <= top + height or (
                (alone or tall or not re.search(r"\w", text)) and y0 <= top + height / 2 <= y1)
            if top <= middle <= top + height and not alone:
                row.append(word)
            if not level or shared <= 0.05 * width or not text:
                kept.append(word)
                continue
            if FORMULA_MARKS.search(text):
                kept.append(word)
                continue
            # Letters sticking out of the box belong to the sentence: (n, n'nin, x.
            centers = letter_centers(text, left, width)
            head = "".join(ch for ch, center in zip(text, centers) if center < x0)
            tail = "".join(ch for ch, center in zip(text, centers) if center > x1)
            ending = re.search(r"['’‘`´][a-zçğıöşü]{1,8}\W*$", text)
            if ending and centers[ending.start()] > x1 - 0.5 * letter[0]:
                # x'in: the ending is no formula, however little of it there is.
                head, tail = re.sub(r"[^(\[“\"]", "", head), ending.group()
            elif shared >= 0.7 * width:
                head, tail = re.sub(r"[^(\[“\"]", "", head), re.sub(r"[^)\].,;:!?”\"]", "", tail)
                if not tail and text[-1] in ",.;" and text[-1] != end and not tall and left + width > x1 - letter[0]:
                    tail = text[-1]
            elif len(text) >= 5 and not head and len(tail) >= 0.6 * len(text) and text.rstrip(".,;:").isalpha():
                # A whole word that the box only touches; or the last letter glued to it.
                tail = text[1:] if text[0] == end else text
            before, after = before + head, after + tail
            start, stop = min(start, left) if head else start, max(stop, left + width) if tail else stop
        if row:
            # Sit on the row as an ordinary word, as tall as its nearest neighbor.
            near = min(row, key=lambda word: max(x0 - word[1] - word[3], word[1] - x1))
            top, height, line = near[2], near[4], near[5]
        else:
            top, height, line = middle - letter[1] / 2, letter[1], ("formula", str(number), "0", "0")
        # 'Hern' was 'Her n', but in n'nin the ending stays attached.
        before += " " if re.search(r"\w$", before) else ""
        if after[:1] == end and end in ",.;:":
            after = after[1:]
        after = (" " if re.match(r"\w", after) else "") + after
        word = (before + mark + after, start, top, stop - start, height, line)
        place = next((i for i, other in enumerate(kept) if other[5] == line), None)
        if place is None:
            # A line of its own goes after the nearest line above it, or before the one below.
            rows = [(other[2] + other[4] / 2 - middle, i) for i, other in enumerate(kept)]
            column = [(gap, i) for gap, i in rows if kept[i][1] < x1 + 0.3 and kept[i][1] + kept[i][3] > x0]
            if column:
                # The short last line of a paragraph ends before a centered formula begins,
                # but it starts where the others do.
                beside = {kept[i][5] for _, i in column}
                left = min(other[1] for other in kept if other[5] in beside) - letter[0]
                column = [(gap, i) for gap, i in rows if left <= kept[i][1] < x1 + 0.3]
            column = column or rows
            above = max(((gap, i) for gap, i in column if gap < 0), default=None)
            below = min(((gap, i) for gap, i in column if gap >= 0), default=None)
            if above:
                place = max(i for i, other in enumerate(kept) if other[5] == kept[above[1]][5]) + 1
            elif below:
                place = min(i for i, other in enumerate(kept) if other[5] == kept[below[1]][5])
            else:
                place = len(kept)
        kept.insert(place, word)
        words = kept
    for i, word in enumerate(words):
        mark = FORMULA_MARKS.search(word[0])
        right = word[1] + word[3]
        behind = [(other[1], k) for k, other in enumerate(words) if other[5] == word[5] and other[0] and other[1] > word[1] and k != i]
        if not mark or not behind:
            continue
        left, following = min(behind)
        text, _, top, width, *rest = words[following]
        close = left - right < letter[0]
        last = re.sub(r"[\s{}]", "", formulas[ord(mark.group()) - FORMULA_MARK][2])[-1:]
        # The last letter of the formula again, stuck to the next word: 'x in B Band'.
        if close and re.fullmatch(r"[A-Z][a-zçğıöşü]{2,}\W*", text) and text[0] == last:
            words[following] = (text[1:], left, top, width, *rest)
        # An ending whose apostrophe got lost. Those that are words as well stay apart.
        elif close and word[0].endswith(mark.group()) and TURKISH_ENDING.fullmatch(text):
            words[following] = ("", left, top, width, *rest)
            words[i] = (word[0] + "’" + text, word[1], word[2], left + width - word[1], *word[4:])
    return [word for word in words if word[0]]
