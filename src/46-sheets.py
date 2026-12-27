def recognize_words(image, args, effective_dpi, formulas=(), notes=(), rule=None, gaps=()):
    """The words on the page, with a mark for each formula, and which of them are in doubt.
    Adds to the list of `formulas`. `notes` are the signs of page_notes,
    `rule` is what parts the page into columns, `gaps` are the blanks and slashes of gap_signs."""
    # Resize only the recognition input; the PDF's visible image is unchanged.
    # Tesseract reads best with letters about OCR_LETTER_PX tall: on 12 MP
    # photos of a table of contents the big dot leaders broke its lines into
    # garbage, and shrunken messenger photos run their letters together.
    with image.convert("L") as gray:
        height = letter_height(np.asarray(gray))
    pixels, letters = None, None
    scale = min(2.0, max(1.0, 300 / effective_dpi))
    if height is not None and height > OCR_LETTER_PX:
        scale = max(0.25, OCR_LETTER_PX / height)
    size = (max(2, round(image.width * scale)), max(2, round(image.height * scale)))
    if min(size) < 10:
        return [], []
    # Where the words stand that a human had better look at.
    doubts = set()
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        # Uncompressed: Tesseract reads it right back, and PNG encoding took
        # about as long as recognition itself.
        path = Path(directory) / "page.pnm"
        # Recognition must not depend on the chosen visible PDF color mode.
        # Clean shadows before upscaling, just as --mode scan does for the image.
        recognition = image
        if args.ocr_preprocess == "scan" and args.mode not in ("scan", "bw"):
            rgb = np.asarray(image.convert("RGB"))
            recognition = Image.fromarray(without_back_side(even_ink(rgb, height), height) if height else scan_image(rgb))
        if height is not None:
            # Leaders are looked for at reading size: at 38 px a dot is a soft
            # blot that melts into its neighbors and the paper's grain.
            with recognition.convert("L") as gray:
                pixels = np.asarray(gray)
                if size != recognition.size:
                    pixels = np.asarray(gray.resize(size, getattr(Image, "Resampling", Image).LANCZOS))
                letters = height * scale
                pixels = erase_rim(erase_leaders(pixels, letters), letters)
            if formulas:
                # Fractions and sums on lines of their own only confuse the page layout.
                pixels = pixels.copy()
                for (x0, y0, x1, y1), alone, _, _ in formulas:
                    if alone or (y1 - y0) * size[1] > 4 * letters:
                        pixels[int(y0 * size[1]):math.ceil(y1 * size[1]),
                               int(x0 * size[0]):math.ceil(x1 * size[0])] = 255
            if recognition is not image:
                recognition.close()
            recognition = Image.fromarray(pixels)
        try:
            if size == recognition.size:
                recognition.save(path, format="PPM")
            else:
                with recognition.resize(size, getattr(Image, "Resampling", Image).LANCZOS) as enlarged:
                    enlarged.save(path, format="PPM")
        finally:
            if recognition is not image:
                recognition.close()
        with image.convert("L") as gray:
            photo = np.asarray(gray if size == gray.size else gray.resize(size, getattr(Image, "Resampling", Image).BILINEAR))
        words, doubted, trust = [], [], []
        for text, left, top, width, tall, line, sure in read_columns(path, args, args.ocr_psm, effective_dpi * scale, None, rule):
            right, bottom = min(size[0], left + width), min(size[1], top + tall)
            if right <= left or bottom <= top:
                continue
            # Normalize boxes so resizing, crop, rotation, A4 fitting and margins
            # all share the same mapping into the final page coordinates.
            # The edge of the page, read as a word standing on its side.
            if letters and len(text) > 1 and tall > max(3 * letters, 2 * width):
                continue
            # Evening out the ink can turn the shade of a crease into '(o'. The palest real
            # words are 0.2 darker than their paper; there is nothing under these.
            spot = np.percentile(photo[top:bottom, left:right], (2, 85))
            if text != "|" and spot[0] > 0.9 * spot[1]:
                continue
            # Smudges and wood grain come back as a letter or two that Tesseract itself
            # doubts. A real word among them gets a second look below.
            crumb = sure < 45 and DOUBTFUL_CRUMB.fullmatch(text) and text not in BULLETS
            # No word starts right behind a closing quote: 12"den is 12'den.
            text = re.sub(r"(?<=[\d)])[\"”](?=[a-zçğıöşü]{2})", "’", text)
            if "tur" in args.ocr_lang.split("+"):
                text = turkish_signs(text)
            (doubted if crumb else words).append((text, left / size[0], top / size[1], (right - left) / size[0],
                                                  (bottom - top) / size[1], line))
            if not crumb:
                trust.append(sure)
        if pixels is not None:
            read = reread_lines([(*word, sure) for word, sure in zip(words + doubted, trust + [-1] * len(doubted))],
                                pixels, letters, args, effective_dpi * scale, directory, formulas)
            words, doubted = [word[:6] for word in read if word[6] >= 0], [word[:6] for word in read if word[6] < 0]
            trust = [word[6] for word in read if word[6] >= 0]
            doubts = {word[1:3] for word, sure in zip(words, trust) if sure < WORD_DOUBT}
            words, icons = turkish_words(path, words + doubted, trust + [-1] * len(doubted), doubts, args, effective_dpi * scale, rule)
            words = lone_signs(words, (letters / size[0], letters / size[1]), np.asarray(image.convert("L")))
            words = solid_bullets(pixels, letters, without_end_marks(pixels, letters, words))
            again = overlooked_words(pixels, letters, words + icons, args, effective_dpi * scale, directory)
            words += without_end_marks(pixels, letters, again) + [word for word in doubted if len(word[0]) > 2 and not any(
                abs(word[1] - other[1]) < word[3] and abs(word[2] - other[2]) < word[4] for other in again)]
    words = without_shine_through(words, np.asarray(image.convert("L")))
    if letters:
        words = square_brackets(words, np.asarray(image.convert("L")))
    if "tur" in args.ocr_lang.split("+"):
        words = name_endings(words)
    words = run_together(words, np.asarray(image.convert("L")), args.ocr_lang)
    if notes and letters:
        words = with_notes(words, notes, (letters / size[0], letters / size[1]))
    if gaps and letters:
        words = with_gap_signs(words, *gaps, (letters / size[0], letters / size[1]), rule)
    if args.formulas and args.docx:
        # The finder overlooks faded ones, which come out of Tesseract as 'p(#)'.
        boxes = [(x * image.width, y * image.height, (letter_centers(text + " ", x, width)[text.index(")") + 1]) * image.width,
                  (y + height) * image.height, False)
                 for text, x, y, width, height, _ in words if FORMULA_LIKE.match(text) and not any(
                     x0 < x + width and x < x1 and y0 < y + height / 2 < y1 for (x0, y0, x1, y1), *_ in formulas)]
        if boxes:
            formulas += [found for found in page_formulas(np.asarray(image.convert("RGB")), args, boxes)
                         if FORMULA_CALL.fullmatch(re.sub(r"\\math[a-z]+|[\s{}]", "", found[2]))]
    if formulas:
        letters = letters or 0.012 * size[1]
        words = place_formulas(words, formulas, (letters / size[0], 1.3 * letters / size[1]))
    strange = off_page(np.asarray(image.convert("RGB")))
    beside = [word for word in words if share_in(strange, (word[1], word[2], word[1] + word[3], word[2] + word[4])) >= 0.6]
    # Real words are never thrown away, whatever the light makes of the paper there.
    real = [word for word in beside if re.search(r"[^\W\d_]{4}", word[0])]
    known = [word for word in real if any(speller.knows(re.sub(r"\W", "", word[0])) for speller in spellers(args.ocr_lang).values())]
    if len(real) < 4 or spellers(args.ocr_lang) and len(known) < 0.5 * len(real):
        words = [word for word in words if word not in beside]
    words = without_neighbors(words)
    if rule and height:
        words = question_numbers(words, np.asarray(image.convert("RGB")), rule, height, args, effective_dpi)
    if rule:
        words = in_columns(words, rule)
    # Read without a doubt elsewhere on the page, a word is a word.
    clear = {word[0].strip(".,;:()“”").lower() for word in words if word[1:3] not in doubts}
    doubts -= {word[1:3] for word in words if len(word[0]) > 1 and word[0].strip(".,;:()“”").lower() in clear}
    return words, [word[1:3] in doubts and bool(re.search(r"\w", FORMULA_MARKS.sub("", word[0]))) for word in words]


def draw_ocr_layer(pdf, words, args, origin_x, origin_y, image_width, image_height):
    ascent, descent = pdfmetrics.getAscentDescent(args.ocr_font)
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)
    for line in lines.values():
        # Glyph boxes have different heights (capitals, descenders, punctuation).
        # A shared baseline prevents PDF readers from reordering one sentence
        # into several rows when copying text from a slightly curved book page.
        line_height = float(np.median([word[4] for word in line])) * image_height
        font_size = max(1.0, line_height * 1000 / (ascent - descent))
        bottom = float(np.median([word[2] + word[4] for word in line]))
        baseline = origin_y + image_height * (1 - bottom) - descent * font_size / 1000
        text = pdf.beginText()
        text.setFont(args.ocr_font, font_size)
        text.setTextRenderMode(3)  # Invisible glyphs remain searchable/selectable.
        for word, left, top, width, height, _ in line:
            word = word.replace(STAR, "*")
            text_width = pdfmetrics.stringWidth(word, args.ocr_font, font_size)
            if text_width <= 0:
                continue
            text.setTextOrigin(origin_x + left * image_width, baseline)
            text.setHorizScale(100 * width * image_width / text_width)
            text.textOut(word + " ")
        pdf.drawText(text)


def page_layout(image, args):
    margin = args.margin_mm * 72 / 25.4
    if args.paper == "image":
        page_w = image.width * 72 / args.dpi + 2 * margin
        page_h = image.height * 72 / args.dpi + 2 * margin
    else:
        page_w, page_h = A4 if args.paper == "a4" else LETTER
        if image.width > image.height:
            page_w, page_h = page_h, page_w
    content_w, content_h = page_w - 2 * margin, page_h - 2 * margin
    if min(content_w, content_h) <= 0:
        raise ValueError(say("The margin is too large for the page."))
    factor = min(content_w / image.width, content_h / image.height)
    width, height = image.width * factor, image.height * factor
    # Page size, image box (x, y, width, height) and the effective DPI for OCR.
    return (page_w, page_h), ((page_w - width) / 2, (page_h - height) / 2, width, height), 72 / factor


def render_page(index, path, label, args):
    """Everything per page except PDF drawing; safe to run in a worker process."""
    messages = []
    try:
        images, doubtful = process_page(index, path, label, args, messages)
        try:
            layouts = [page_layout(image, args) for image in images]
            words = [None] * len(images)
            formulas = [()] * len(images)
            figures = [()] * len(images)
            tables = [()] * len(images)
            styles = [()] * len(images)
            if args.ocr:
                photos = [np.asarray(image.convert("RGB")) for image in images]
                # What the readers get to see. The page itself keeps its dark boxes.
                sheets = [without_dark_boxes(rgb) for rgb in photos]
                colors = [without_next_page(rgb) for rgb in sheets]
                beyond = [(sheet[::8, ::8] != rgb[::8, ::8]).any(axis=2) for sheet, rgb in zip(sheets, colors)]
                codes = [()] * len(images)
                if args.docx:
                    # Program code is read by itself, and gone before anybody takes it for formulas or a drawing.
                    codes = [read_code(find_code(view), rgb, args, layout[2]) if view else ()
                             for rgb, layout in zip(colors, layouts) for view in [reading_view(rgb)]]
                    colors, sheets = ([without_boxes(rgb, [block["box"] for block in found]) for rgb, found in zip(looks, codes)]
                                      for looks in (colors, sheets))
                    if any(codes):
                        messages.append(say("Program code: {count} pieces kept as code", count=sum(map(len, codes))))
                rules = [column_rule(view) if view else None for rgb in colors for view in [reading_view(rgb)]]
                for number, rule in enumerate(rules):
                    if rule:
                        for looks in (colors, sheets):
                            looks[number] = without_column_rule(looks[number], rule, letter_height(cv2.cvtColor(photos[number], cv2.COLOR_RGB2GRAY)))
                        messages.append(say("Two columns, read one after the other"))
                gaps = [()] * len(images)
                for number, rgb in enumerate(colors):
                    blanks, slashes, marks = gap_signs(rgb, rules[number])
                    if marks:
                        size = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
                        gaps[number] = blanks, slashes
                        colors[number], sheets[number] = (without_boxes_of_ink(look, marks, size) for look in (rgb, sheets[number]))
                    if blanks:
                        messages.append(say("Blanks to fill in: {count}", count=len(blanks)))
                notes = [page_notes(rgb, args) for rgb in colors]
                if args.formulas:
                    formulas = [without_notes(page_formulas(rgb, args), found) for rgb, found in zip(colors, notes)]
                    # Whatever is read where a blank was is the back of the sheet.
                    formulas = [[formula for formula in found if not any(share_within(box, formula[0]) > 0.3 for box, _ in blanks)]
                                for found, (blanks, *_) in zip(formulas, [found or ((),) for found in gaps])]
                    formulas = [[] if all(is_piece_of_word(latex) for _, _, latex, _ in found) else found for found in formulas]
                words, doubts = map(list, zip(*(recognize_words(image if rgb is photo else Image.fromarray(rgb), args, layout[2], *found)
                                      for image, photo, rgb, layout, *found in zip(images, photos, colors, layouts, formulas, notes, rules, gaps))))
                messages.append(say("OCR: {count} words; {languages}", languages=args.ocr_lang,
                                    count=" + ".join(str(len(found)) for found in words))
                                if any(words)
                                else say("Warning: OCR found no readable text on this page."))
                if args.docx:
                    # Tables and drawings are looked for with the next page in sight: painted over, the
                    # shade of the fold would end before the rim and be a drawing itself. What is
                    # found on that page goes afterwards.
                    views = [reading_view(rgb) for rgb in sheets]
                    tables, drawings, frames = [], [[] for _ in images], [[] for _ in images]
                    for rgb, view, found, equations, layout, *sketches in zip(colors, views, words, formulas, layouts, drawings, frames):
                        # Only a page with something like a table needs to know this early.
                        early = functools.lru_cache(None)(lambda rgb=rgb, view=view, found=found: word_styles(rgb, view, found))
                        tables.append(find_tables(view, found, equations, args, layout[2] * view[3],
                                                  lambda number, early=early: "b" in early()[number], *sketches) if view else ())
                    tables = [[table for table in found if share_painted(table["box"], there) < 0.4 and not (
                        rule and rule[0] < (table["box"][1] + table["box"][3]) / 2 < rule[1] and table["box"][0] < column_edge(rule, table["box"][1]) < table["box"][2])]
                              for found, there, rule in zip(tables, beyond, rules)]
                    titled = [[] for _ in images]
                    if args.figures:
                        for number, (view, found, equations, code) in enumerate(zip(views, words, formulas, codes)):
                            whole = captioned_drawings(view, found, equations, tables[number], code, beyond[number]) if view and found else []
                            # What was taken for a table or a drawing of its own in there is a piece of it.
                            tables[number] = [table for table in tables[number] if not any(share_within(table["box"], box) > 0.5 for box in whole)]
                            drawings[number][:] = [box for box in drawings[number] if not any(share_within(box, other) > 0.5 for other in whole)]
                            titled[number] = whole
                    if any(tables):
                        messages.append(say("Tables: {count} rebuilt", count=sum(map(len, tables))))
                    styles = [word_styles(rgb, *page) if page[0] else [""] * len(page[1])
                              for rgb, *page in zip(colors, views, words, tables)]
                    inks = [word_colors(rgb, *page) if page[0] else [""] * len(page[1])
                            for rgb, *page in zip(colors, views, words, tables)]
                    spellings = [other_spellings(rgb, found, args.ocr_lang) if found else {} for rgb, found in zip(colors, words)]
                    # 'b?#2B4082~tıp': bold, doubtful, blue, and by its marks another word.
                    styles = [[style + "?" * doubt + ("#" + ink if ink else "") + ("~" + others[number] if number in others else "")
                               for number, (style, doubt, ink) in enumerate(zip(*page))]
                              for *page, others in zip(styles, doubts, inks, spellings)]
                if args.figures:
                    figures = [find_figures(view, *page) if view else () for view, *page in zip(
                        views, photos, words, formulas, [[*table, *code] for table, code in zip(tables, codes)], drawings, frames, titled)]
                    figures = [[figure for figure in found if share_painted(figure[0], there) < 0.4] for found, there in zip(figures, beyond)]
                    if any(figures):
                        messages.append(say("Figures: {count} placed in the document", count=sum(map(len, figures))))
                for number, found in enumerate(codes):
                    # Its words come last, so that they move no other.
                    for block in found:
                        first = len(words[number])
                        words[number] = [*words[number], *block.pop("found")]
                        block["words"] = list(range(first, len(words[number])))
                        styles[number] = [*styles[number], *[""] * len(block["words"])]
                    tables[number] = [*tables[number], *found]
                read = [confidence for found in formulas for *_, confidence in found]
                if read:
                    messages.append(say("Formulas: {count} turned into equations", count=len(read)))
                    unsure = sum(confidence < FORMULA_DOUBT for confidence in read)
                    if unsure:
                        messages[-1] += say("; {count} of them unsure, marked yellow", count=unsure)
        except BaseException:
            for image in images:
                image.close()
            raise
    except Exception as exc:
        # OpenCV/Pillow errors may not survive pickling back to the parent.
        raise ValueError(str(exc) or type(exc).__name__) from None
    source_format = "JPEG" if path.suffix.lower() in HEIF_SUFFIXES else IMAGE_FORMATS[path.suffix.lower()]
    return list(zip(images, words, layouts, formulas, figures, tables, styles)), source_format, messages, doubtful


def add_bookmarks(pdf, paragraphs, layout, page, level):
    """Bookmark the headings on the page about to be drawn. `level` is that of the last one."""
    _, (_, origin_y, _, height), _ = layout
    for number, paragraph in enumerate(paragraphs):
        title = heading_title(paragraph) if paragraph["heading"] else ""
        if title:
            # A level further down than the last one at most: PDF allows no gaps.
            level = min(paragraph["heading"] - 1, level + 1)
            pdf.bookmarkPage(f"{page}-{number}", fit="XYZ", left=0, top=origin_y + height * (1 - paragraph["box"][1]) + 12, zoom=0)
            pdf.addOutlineEntry(title, f"{page}-{number}", level)
    return level


def as_jpeg(image, source_format, args):
    return image.mode != "1" and (args.compression == "jpeg" or (args.compression == "auto" and source_format == "JPEG"))


def draw_page(pdf, image, words, layout, source_format, args):
    (page_w, page_h), (origin_x, origin_y, width, height), _ = layout
    pdf.setPageSize((page_w, page_h))
    if isinstance(image, Path):
        reader = ImageReader(str(image))  # from a book: compressed already
    elif as_jpeg(image, source_format, args):
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=args.jpeg_quality, optimize=True)
        buffer.seek(0)
        reader = ImageReader(buffer)
    else:
        reader = ImageReader(image)
    pdf.drawImage(reader, origin_x, origin_y, width=width, height=height)
    if words:
        draw_ocr_layer(pdf, words, args, origin_x, origin_y, width, height)
    pdf.showPage()
