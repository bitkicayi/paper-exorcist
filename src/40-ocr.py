def prepare_tools(args):
    args.heif_convert = shutil.which("heif-convert")
    args.pillow_heif = importlib.util.find_spec("pillow_heif") is not None
    args.tesseract = None
    languages = set(args.ocr_lang.split("+")) if args.ocr else set()
    if args.rotate == "auto":
        languages.add("osd")
    if not languages:
        return
    args.tesseract = shutil.which("tesseract")
    if args.tesseract is None:
        raise ValueError(
            say("Tesseract is needed for selectable text and --rotate auto.\n"
                "Install: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\n"
                "For an image-only PDF, use --no-ocr.")
        )
    try:
        result = subprocess.run([args.tesseract, "--list-langs"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(say("Timed out while asking Tesseract for its languages.")) from exc
    if result.returncode:
        raise ValueError(say("Tesseract failed to start: {error}", error=result.stderr.strip()))
    available = set(result.stdout.splitlines())
    missing = languages - available
    if missing:
        raise ValueError(
            say("Missing OCR language pack: {languages}.\n"
                "Turkish/English: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\n"
                "For --rotate auto: sudo apt install tesseract-ocr-osd\n"
                "Installed languages: tesseract --list-langs", languages=", ".join(sorted(missing)))
        )
    if not args.ocr:
        return
    fonts = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    )
    font_path = next((path for path in fonts if path.is_file()), None)
    if font_path is None:
        raise ValueError(say("No font for the OCR text. Install: sudo apt install fonts-dejavu-core"))
    args.ocr_font = "PaperExorcistOCR"
    pdfmetrics.registerFont(TTFont(args.ocr_font, str(font_path)))


def run_tesseract(path, args, psm, dpi, language=None, only=None):
    """The words Tesseract reads: (text, left, top, width, height, line, confidence).
    `only` are the characters it may choose from."""
    command = [args.tesseract, str(path), "stdout", "-l", language or args.ocr_lang, "--psm", str(psm),
               "--dpi", str(max(70, min(2400, round(dpi)))), "-c", "tessedit_create_tsv=1",
               *(["-c", f"tessedit_char_whitelist={only}"] if only else [])]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=args.ocr_timeout)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(say("OCR timed out: raise the limit with --ocr-timeout.")) from exc
    if result.returncode:
        raise ValueError(say("Tesseract OCR failed: {error}", error=result.stderr.strip()))
    reader = csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "page_num", "block_num", "par_num", "line_num",
                "left", "top", "width", "height", "conf", "text"}
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError(say("Tesseract returned no valid TSV text data."))
    for row in reader:
        if row.get("level") != "5":
            continue
        text = re.sub(r"\s+", " ", (row.get("text") or "").replace("\x00", "")).strip()
        if not text:
            continue
        try:
            left, top, width, height = (int(row[key]) for key in ("left", "top", "width", "height"))
            confidence = float(row["conf"])
        except (TypeError, ValueError) as exc:
            raise ValueError(say("Tesseract returned invalid word coordinates.")) from exc
        if min(left, top) < 0 or min(width, height) <= 0:
            continue
        line = tuple(row[key] for key in ("page_num", "block_num", "par_num", "line_num"))
        yield text, left, top, width, height, line, confidence


# What Turkish hangs on a number: 8.3'te, 27'nin, 5'i.
NUMBER_ENDING = "(?:[dt][ae](?:n|ki)?|n?[ıiuü]n|[yn]?[ae]|[ysn]?[ıiuü]|l[ıiuü]k|y?l[ae])"


def turkish_signs(text):
    """A number and its ending with the apostrophe that came back as something else or not at
    all, and the 1 of '1-bitlik' that looks like an I."""
    text = re.sub(rf"(?<=\d)(?:[?&°\"”“]|\*(?=[^\W\d_]{{2}}))(?={NUMBER_ENDING}(?![^\W_]))", "'", text)
    text = re.sub(r"(?<=\d\.\d)(?=[dt][ae]n?$)", "'", text)
    return re.sub(r"^(\W*?)[Il|](?=-[a-zçğıöşü]{3})", r"\g<1>1", text)


def read_patches(patches, pixels, letter, args, dpi, directory, zoom=1.5, language=None, only=None):
    """Read pieces of the page as (piece, text, left, top, width, height, confidence)."""
    # All of them on one sheet, a line each, so that Tesseract starts only once.
    tallest = max(y1 - y0 for _, y0, _, y1 in patches)
    step, margin = round(max(3.5 * letter, tallest + 0.4 * letter)), round(2 * letter)
    sheet = np.full((step * len(patches) + 2 * margin, max(p[2] - p[0] for p in patches) + 2 * margin), 255, np.uint8)
    for i, (x0, y0, x1, y1) in enumerate(patches):
        sheet[margin + i * step:margin + i * step + y1 - y0, margin:margin + x1 - x0] = pixels[y0:y1, x0:x1]
    path = Path(directory) / "pieces.pnm"
    sheet = cv2.resize(sheet, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    Image.fromarray(sheet).save(path, format="PPM")
    for text, *box, _, confidence in run_tesseract(path, args, 6, zoom * dpi, language, only):
        x, y, width, height = (side / zoom for side in box)
        i = int((y + height / 2 - margin + 0.5 * letter) // step)
        if 0 <= i < len(patches):
            yield (i, text, max(0, x - margin + patches[i][0]), max(0, y - margin - i * step + patches[i][1]),
                   width, height, confidence)


def square_brackets(words, gray):
    """'(71' where the photo says '[7]'. What stands around a number of a few digits is looked
    at: the back of a square bracket is straight, that of a round one is not."""
    rows, columns = gray.shape
    result = []
    for word in words:
        text, x, y, width, height, line = word
        # The number inside, and what may be a bracket that came back as a digit.
        if re.fullmatch(r"[(\[{]\d{1,3}[)\]}Il|]?", text):
            part = gray[max(0, int((y - 0.1 * height) * rows)):int((y + 1.1 * height) * rows) + 1, max(0, int(x * columns) - 2):int((x + width) * columns) + 3]
            ink = (part < 0.5 * (int(np.percentile(part, 3)) + int(np.percentile(part, 85)))).astype(np.uint8)
            _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
            tallest = max(stats[1:, cv2.CC_STAT_HEIGHT], default=0)
            marks = sorted((int(left), number) for number, (left, _, _, tall, _) in enumerate(stats.tolist()) if number and tall > 0.45 * tallest)

            def bracket(number, side):
                left, top, wide, tall, _ = stats[number].tolist()
                shape = labels[top:top + tall, left:left + wide][:, ::side] == number
                # How far the back is from the edge in each row, ends aside.
                back = np.argmax(shape, axis=1)[round(0.12 * tall):round(0.88 * tall) + 1] / tall
                # On a leaning line it leans.
                lean = np.linspace(-0.5, 0.5, len(back))
                back = back - np.clip(np.polyfit(lean, back, 1)[0], -0.12, 0.12) * lean
                ends = np.concatenate([back[:max(1, len(back) // 6)], back[-max(1, len(back) // 6):]])
                return tall > 0.85 * tallest and wide < 0.45 * tall and np.ptp(back) < 0.09 and ends.mean() - back.mean() < 0.035 and shape[:, -1].any()
            close = width * columns < 0.6 * len(text) * height * rows
            if close and len(marks) == len(text) and 3 <= len(marks) and bracket(marks[0][1], 1) and bracket(marks[-1][1], -1):
                low = [stats[number][cv2.CC_STAT_HEIGHT] for _, number in marks[1:-1]]
                if max(low) < 0.9 * tallest:
                    word = f"[{text[1:-1]}]", x, y, width, height, line
        result.append(word)
    return result


def name_endings(words):
    """Rusticus”tan is Rusticus’tan: a name and its ending, where no quotation is open."""
    result, quoted = [], False
    for text, *place in words:
        if not quoted and not re.search("[“„\"]", text):
            text = re.sub(r"^([^\W\d_a-zçğıöşü][^\W\d_]{2,})[”*](?=[a-zçğıöşü]{1,6}\W*$)", r"\1’", text)
        for ch in text:
            quoted = ch in "“„" or quoted and ch != "”"
        result.append((text, *place))
    return result


# The words of one or two letters that may be glued to a neighbor.
SHORT_WORDS = {"eng": set("a i am an as at be by do go he if in is it me my no of on or so to up us we".split()),
               "tur": set("o ve de da bu şu ki ne mi mı mu mü ya iç üç en az on iki".split())}


# The commonest little words.
SMALL_WORDS = {"eng": SHORT_WORDS["eng"] | set("the and for was has had his her its are not but".split()), "tur": SHORT_WORDS["tur"] | set("bir ile için".split())}


def run_together(words, gray, ocr_lang):
    """'hadfound' is 'had found': no word itself, but two or more, and the photo shows its
    widest gaps where they meet. Tight print makes Tesseract overlook the spaces."""
    dictionaries = spellers(ocr_lang)
    rows, columns = gray.shape

    @functools.lru_cache(None)
    def parts(text, language):
        """The fewest known words that make up the text."""
        if len(text) > 2 and dictionaries[language].knows(text) or text.lower() in SHORT_WORDS.get(language, ()):
            return (text,)
        best = None
        for place in range(1, len(text)):
            front = text[:place]
            if len(front) > 2 and dictionaries[language].knows(front) or front.lower() in SHORT_WORDS.get(language, ()):
                rest = parts(text[place:], language)
                if rest and (best is None or len(rest) + 1 < len(best)):
                    best = (front, *rest)
        return best

    result = []
    for word in words:
        text, x, y, width, height, line = word
        core = re.fullmatch(r"([^\W\d_]{5,40})([.,;:?!]?)", text)
        if not core or any(speller.knows(core[1]) for speller in dictionaries.values()):
            result.append(word)
            continue
        part = gray[max(0, int(y * rows)):math.ceil((y + height) * rows), max(0, int(x * columns)):math.ceil((x + width) * columns)]
        used = np.flatnonzero((part < 0.6 * np.percentile(part, 90)).sum(axis=0) > 0) if part.size else []
        if len(used) < 2:
            result.append(word)
            continue
        steps = np.diff(used)
        places = np.flatnonzero(steps > 1)
        gaps = sorted(((int(steps[i]), (used[i] + used[i + 1]) / 2, used[i], used[i + 1]) for i in places), reverse=True)
        for language in dictionaries:
            found = parts(core[1], language)
            if not found or len(found) > 6 or len(gaps) < len(found):
                continue
            # Names and endings fall apart into crumbs as well: 'His to ria', 'kernel i'.
            if len(found[-1]) == 1 or max(map(len, found)) < 4 and not all(piece.lower() in SMALL_WORDS.get(language, ()) for piece in found):
                continue
            # The gaps between words are the widest ones, clearly wider than the next.
            wide, rest = sorted(gaps[:len(found) - 1], key=lambda gap: gap[1]), gaps[len(found) - 1]
            # 'foodborne' may be one word after all; 'andwhite' may not.
            small = any(piece.lower() in SMALL_WORDS.get(language, ()) for piece in found)
            if wide and min(gap[0] for gap in wide) < max((1.25 if small else 1.7) * rest[0], 0.2 * height * rows):
                continue
            centers = letter_centers(core[1], used[0], used[-1] - used[0])
            ends = list(itertools.accumulate(map(len, found)))[:-1]
            if any(not centers[end - 1] - 0.02 * height * rows < gap[1] < centers[end] + 0.02 * height * rows and abs(
                    gap[1] - (centers[end - 1] + centers[end]) / 2) > 0.45 * height * rows for end, gap in zip(ends, wide)):
                continue
            edges = [used[0], *(side for gap in wide for side in gap[2:]), used[-1]]
            for number, piece in enumerate(found):
                start, stop = edges[2 * number], edges[2 * number + 1]
                last = number + 1 == len(found)
                result.append((piece + core[2] * last, x + start / columns if number else x, y,
                               (x + width if last else x + (stop + 1) / columns) - (x + start / columns if number else x), height, line))
            break
        else:
            result.append(word)
    return result


def overlooked_words(pixels, letter, words, args, dpi, directory):
    """Read what Tesseract skipped. In a table of contents it drops whole columns of
    page numbers and lone chapter digits that it reads well when shown by themselves."""
    rows, columns = pixels.shape
    block = int(3 * letter) | 1
    ink = cv2.adaptiveThreshold(pixels, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 40)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    left, top, wide, tall, area = stats.T
    glyphs = ((tall >= 0.6 * letter) & (tall <= 1.8 * letter) & (wide <= 4 * letter)
              & (area >= 0.12 * wide * tall) & (left > 0) & (left + wide < columns))
    glyphs[0] = False
    read = np.zeros((rows, columns), np.uint8)
    for _, x, y, width, height, _ in words:
        # With a little air around it: the accents and commas of a word are not news.
        cv2.rectangle(read, (int(x * columns - 0.3 * letter), int(y * rows - 0.3 * letter)),
                      (int((x + width) * columns + 0.3 * letter), int((y + height) * rows + 0.3 * letter)), 1, -1)
    middle = np.stack([top + tall // 2, left + wide // 2])
    glyphs &= read[middle[0], middle[1]] == 0
    if not glyphs.any():
        return []
    reach = max(3, round(1.2 * letter)) | 1
    groups = cv2.dilate(glyphs[labels].astype(np.uint8), np.ones((1, reach), np.uint8))
    _, _, boxes, _ = cv2.connectedComponentsWithStats(groups, 8)
    pad = max(2, round(0.4 * letter))
    patches = []
    for x, y, width, height, _ in boxes[1:].tolist():
        # Only beside text that was read: a drawing or a stain has none on its row.
        beside = any(abs((wy + wh / 2) * rows - (y + height / 2)) < 0.6 * letter for _, _, wy, _, wh, _ in words)
        if beside and height <= 1.8 * letter:
            x, right = max(0, x), min(columns, x + width)
            patches.append((x, max(0, y - pad), right, min(rows, y + height + pad)))
    if not patches:
        return []
    patches = patches[:300]
    found = []
    for i, text, x, y, width, height, confidence in read_patches(patches, pixels, letter, args, dpi, directory):
        # Alone on its line, a narrow stroke is the number 1. Any other lone letter is
        # far more often a bullet, a pointing hand or a smudge.
        text = "1" if text in ("l", "I", "|") else text
        # The edges of the pages below, seen from the side, are thinner than any 1.
        if text == "1" and width < 0.12 * height:
            continue
        if (confidence < (50 if text.rstrip(".,)").isdigit() else 60) or height > 2.2 * letter
                or not re.search(r"\d|\w{3}|\w\)", text)):
            continue
        found.append((text, x / columns, y / rows, width / columns, height / rows, (OVERLOOKED, str(i), "0", "0")))
    return found


def reread_lines(words, pixels, letter, args, dpi, directory, formulas=()):
    """Tesseract loses its way on a page now and then, and makes 'BİRE A' of a word that is
    as clear as the next one. A line with such a word is read once more by itself, and what
    was in doubt gives way to what is not. Takes and returns words with their confidence."""
    rows, columns = pixels.shape
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)

    def in_formula(word):
        return any(x0 < word[1] + word[3] and word[1] < x1 and y0 < word[2] + word[4] / 2 < y1 for (x0, y0, x1, y1), *_ in formulas)

    def is_doubtful(word):
        return word[6] < WORD_DOUBT and not in_formula(word)

    chosen, patches = [], []
    for key, line in lines.items():
        good = [word for word in line if word[6] >= 80 and len(word[0]) > 2]
        if len(good) < 2 or not any(is_doubtful(word) for word in line):
            continue
        top, bottom = np.median([word[2] for word in good]) * rows, np.median([word[2] + word[4] for word in good]) * rows
        left, right = min(word[1] for word in line) * columns, max(word[1] + word[3] for word in line) * columns
        chosen.append(key)
        patches.append((max(0, int(left - 0.3 * letter)), max(0, int(top - 0.4 * letter)),
                        min(columns, int(right + 0.3 * letter)), min(rows, int(bottom + 0.4 * letter))))
    if not patches:
        return words
    fresh = [[] for _ in patches]
    for i, text, x, y, width, height, confidence in read_patches(patches, pixels, letter, args, dpi, directory):
        fresh[i].append((text, x / columns, y / rows, width / columns, height / rows, chosen[i], confidence))
    dictionaries = spellers(args.ocr_lang).values()

    def is_known(words):
        plain = [re.fullmatch(r"\W*([^\W\d_]{2,})[.,;:!?”\")]*", word[0]) for word in words]
        return all(plain) and all(any(speller.knows(word[1]) for speller in dictionaries) for word in plain)

    for key, others in zip(chosen, fresh):
        line, lines[key] = lines[key], []
        # What stands in the same place: groups of words from both readings.
        both = sorted([(word[1], word[1] + word[3], 0, word) for word in line] + [(word[1], word[1] + word[3], 1, word) for word in others], key=lambda item: item[:3])
        groups, end = [], -1
        for x0, x1, side, word in both:
            if not groups or x0 > end - 0.25 * letter / columns:
                groups.append(([], []))
            groups[-1][side].append(word)
            end = max(end, x1) if groups[-1] != ([], []) and len(groups[-1][0]) + len(groups[-1][1]) > 1 else x1
        for old, new in groups:
            sure = min((word[6] for word in new), default=-1)
            before, after = (sum(map(str.isalnum, "".join(word[0] for word in side))) for side in (old, new))
            if not old:
                better = sure >= 85 and is_known(new)
            else:
                better = (any(is_doubtful(word) for word in old) and not any(in_formula(word) for word in old + new)
                          and sure > min(word[6] for word in old) and after >= 3
                          # A word stays a word, and whole.
                          and (not is_known(old) or is_known(new) and after >= before) and (sure >= 80 or sure >= 60 and is_known(new) and not is_known(old)))
            lines[key] += new if better else old
    # Each line where it was: their order is the order of the text.
    return [word for line in lines.values() for word in line]


# What Tesseract takes for one another.
LOOKALIKE_LETTERS = str.maketrans("ıI1¢gG60", "iiicccoo")
# Not Turkish as it is spelled: 'gösterildıgı', 'ıkemiz', 'elemani', 'özdeşligi'. The vowels
# of a word go together, and between two of them stands a ğ.
ODD_TURKISH = re.compile(r"[eiöü][^\Waeıioöuü]+ı|ı(?![^\Waeıioöuü]*(?:ken|evi))[^\Waeıioöuü]+(?!i$)[eiöü]|a[^\Waeıioöuüklf]{1,2}i$|[aeıioöuü]g[ıiuü]$")
ODD_BUT_RIGHT = set("ınternet yani hani dahi hali mali bari fani tabi tabii asgari".split())


def letter_shapes(text):
    """Letters that only an accent, or a careless reader, tells apart become the same."""
    # 'bélge' is a misread bölge, but Bézout is Bézout.
    text = text.replace("é", "o") if text[:1].islower() else text
    text = "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))
    return text.replace("’", "'").replace("ii", "u").translate(LOOKALIKE_LETTERS).lower()


def turkish_words(path, words, sure, doubts, args, dpi, rule=None):
    """Given two languages, Tesseract reads some Turkish words as English and drops their
    accents: 'cokca kullanilir'. A page in Turkish is read once more in Turkish only, and
    the two readings settle it word by word. `sure` holds the confidence of each word; those
    with -1 come back only when the second reading knows them. Keeps `doubts`, the
    places of doubtful words, up to date. Returns the words, and icons from the margin that
    passed for words."""
    text = "".join(word[0] for word in words)
    # One letter in eight, in Turkish.
    if not {"tur"} < set(args.ocr_lang.split("+")) or len(text) < 200 or (
            sum(ch in "çğışöüÇĞİŞÖÜ" for ch in text) < 0.05 * len(text)):
        return [word for word, trust in zip(words, sure) if trust >= 0], []
    with Image.open(path) as image:
        columns, rows = image.size
    again = [(text, left / columns, top / rows, width / columns, height / rows, confidence)
             for text, left, top, width, height, _, confidence in read_columns(path, args, args.ocr_psm, dpi, "tur", rule)]
    result, icons = [], []
    for word, trust in zip(words, sure):
        old, left, top, width, height, line = word
        same = [(min(left + width, x + w) - max(left, x), text, w, confidence, x) for text, x, y, w, h, confidence in again
                if y < top + height / 2 < y + h or top < y + h / 2 < top + height]
        overlap, new, wide, confidence, start = max(same, default=(0, "", 0, 0, 0))
        fits = overlap >= 0.8 * max(width, wide)
        if overlap >= 0.8 * min(width, wide) and new != old:
            if wide > 1.2 * width and abs(start - left) < 0.1 * width and len(old) >= 4:
                new = new[:len(old)]  # 'Şimdi' run together with the word behind it
            accents = sum(ch in "çğışöüÇĞİŞÖÜ" for ch in new) > sum(ch in "çğışöüÇĞİŞÖÜ" for ch in old)
            if letter_shapes(new) == letter_shapes(old):
                # A doubtful capital stays as it was.
                if accents and (confidence >= 60 or confidence >= 20 and new[0] == old[0]):
                    old = new
                    doubts.discard(word[1:3])
            elif fits and trust < 85 and max(sum(map(str.isalpha, old)), sum(map(str.isalpha, new))) >= 3 and trust >= 60:
                doubts.add(word[1:3])
            elif fits and trust < 60 and confidence >= 85 and re.fullmatch(r"\w{3,}['’.,;:)]*", new) and not re.search(r"\d", new):
                old = new
                doubts.discard(word[1:3])
        # An icon in the margin: a letter or two, and each reading sees something else.
        if (trust < 72 and re.fullmatch(r"[^\W\d]{2}", old) and not old.islower() and new != old
                and (not fits or confidence < 30)):
            icons.append(word)
            continue
        if trust < 0 and old == word[0]:
            continue
        bare = old.strip(".,;:!?()“”\"").replace("I", "ı").replace("İ", "i").lower()
        if bare.isalpha() and len(bare) >= 4 and ODD_TURKISH.search(bare) and bare not in ODD_BUT_RIGHT and not bare.startswith("yüzyıl"):
            doubts.add(word[1:3])
        # No word starts with a digit and goes on in small letters.
        old = re.sub(r"^(\W?)1(?=[a-zçğıöşü]{4})", r"\1i", old)
        result.append((old, left, top, width, height, line))
    return result, icons


def without_shine_through(words, gray):
    """The words without those from the back of the sheet. They are not half as dark as
    the print around them; the palest real ones are three fifths."""
    rows, columns = gray.shape
    places, depths = [], []
    for _, x, y, wide, tall, _ in words:
        spot = gray[int(y * rows):math.ceil((y + tall) * rows), int(x * columns):math.ceil((x + wide) * columns)]
        ink, paper = np.percentile(spot, (3, 85)) if spot.size else (0, 1)
        places.append(((x + wide / 2) * columns, (y + tall / 2) * rows))
        depths.append(1 - ink / max(1, paper))
    places, depths = np.array(places), np.array(depths)
    kept = []
    for word, place, depth in zip(words, places, depths):
        nearest = np.argsort(np.hypot(*(places - place).T))[1:25]
        if len(nearest) < 12 or depth > 0.5 * np.percentile(depths[nearest], 60) or not re.search(r"\w", word[0]):
            kept.append(word)
    return kept


def without_neighbors(words):
    """The words without those of the next page, of which the photo shows only the ends of
    lines: a narrow column at the rim, behind a gap that no line crosses."""
    for mirrored in (False, True):
        spans = sorted((1 - x - width, 1 - x, i) if mirrored else (x, x + width, i) for i, (_, x, _, width, _, _) in enumerate(words))
        reach = 0.0
        for number, (start, end, _) in enumerate(spans):
            if start > max(0.75, reach + 0.012) and reach > 0.5:
                rest = spans[number:]
                # The numbers of a list hang in the left margin and belong to the page: '1.', '2.', '3.'.
                # At the right rim they belong to the text of the next page.
                ends = [end for _, end, i in rest if re.fullmatch(r"\(?\d{1,3}[.,:;)]", words[i][0])]
                beyond = [span for span in rest if span[0] > max(ends, default=0)]
                if mirrored and len(ends) >= 2 and len(rest) - len(beyond) == len(ends) and beyond and beyond[0][0] > max(ends) + 0.012:
                    rest = beyond
                rows = {}
                for _, right, i in rest:
                    place = next((other for other in rows if abs(other - words[i][2]) < 0.008), words[i][2])
                    rows[place] = max(rows.get(place, 0), right)
                if len(rows) >= 3 and sum(right > 0.985 for right in rows.values()) >= 0.5 * len(rows):
                    gone = {i for *_, i in rest}
                    words = [word for i, word in enumerate(words) if i not in gone]
                break
            reach = max(reach, end)
    return words


def is_one(gray, word, letter):
    """Whether the ink in the box of a word is a 1. In a bent line the box is too large, and
    may as well hold a piece of a rule; but a rule goes on above and below."""
    rows, columns = gray.shape
    size = letter[1] * rows
    x0, x1 = round((word[1] - 0.2 * letter[0]) * columns), round((word[1] + word[3] + 0.2 * letter[0]) * columns)
    y0, y1 = round(word[2] * rows - size), round((word[2] + word[4]) * rows + size)
    part = gray[max(0, y0):y1, max(0, x0):x1]
    if min(part.shape) < 4:
        return False
    dark = (part < 0.72 * np.percentile(part, 90)).astype(np.uint8)
    pieces = [piece for piece in cv2.connectedComponentsWithStats(dark, 8)[2][1:].tolist() if piece[4] > 0.05 * size ** 2]
    ones = [piece for piece in pieces if 1.1 * size <= piece[3] <= 1.7 * size and 0.2 * size <= piece[2] <= 0.8 * size
            and 0.8 * size < piece[1] + piece[3] / 2 < part.shape[0] - 0.8 * size]
    return len(ones) == 1 and all(piece[3] <= 1.7 * size for piece in pieces)


def lone_signs(words, letter, gray=None):
    """A 1, an f or a 0 alone between words reads as a bar, a slash or an O, and a bar is
    thrown away later as a piece of some rule. Their size gives them away. `letter` is the
    letter size in page fractions (width, height), `gray` the page."""
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)
    result = []
    for word in words:
        text, x, _, width, height, line = word
        wide, tall = width / letter[0], height / letter[1]
        sign = re.fullmatch(r"([|lI!]|/|O)([.,;:)]?)", text)
        beside = [other for other in lines[line] if re.search(r"\w{2}", other[0])]
        if sign and len(beside) >= 2:
            if sign[1] in "|lI!" and 1.15 <= tall <= 1.65 and (sign[2] or 0.25 <= wide <= 0.75):
                text = "1" + sign[2]  # a bar between terms is taller, a rule thinner
            elif text == "|" and len(beside) >= 5 and 0.8 <= wide < 2 and tall < 3 and gray is not None and is_one(gray, word, letter):
                text = "1"
            elif text == "/" and tall >= 1.6 and wide >= 0.95:
                text = "f"
            elif text == "O" and 1.15 <= tall <= 1.65 and wide < 0.8 * tall:
                text = "0"
        result.append((text, *word[1:]))
    return result


def reading_view(rgb):
    """The page with letters about OCR_LETTER_PX tall: (colors, cleaned gray, letter height, scale)."""
    height = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if height is None:
        return None
    scale = min(1.0, OCR_LETTER_PX / height)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter = height * scale
    return small, erase_rim(erase_leaders(scan_image(small), letter), letter), letter, scale
