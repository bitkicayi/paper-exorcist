# ---------------------------------------------------------------------------
# The check page: photo and text side by side in the browser, served to this computer
# only. Corrections go to the book.
CHECK_PAGE = r'''@check-page.html@'''


def text_html(text, formulas, styles, doubts, colors=(), hints=()):
    """Text of a paragraph or cell for the check page, with its doubtful places marked."""
    cuts = sorted({0, len(text)} | {cut for start, end, _ in [*styles, *doubts, *colors, *hints] for cut in (start, end)}
                  | {i + side for i, ch in enumerate(text) if FORMULA_MARKS.match(ch) for side in (0, 1)})
    result = []
    for start, end in zip(cuts, cuts[1:]):
        number = ord(text[start]) - FORMULA_MARK
        if 0 <= number < len(formulas):
            piece = formula_html(formulas[number][2])
            doubtful = formulas[number][3] < FORMULA_DOUBT
        else:
            piece = html.escape(text[start:end])
            doubtful = any(low <= start < high for low, high, _ in doubts)
            style = next((style for low, high, style in styles if low <= start < high), "")
            for kind in style:
                piece = f"<{kind}>{piece}</{kind}>"
            ink = next((ink for low, high, ink in colors if low <= start < high), "")
            piece = f'<span class="ink" style="--ink-color:#{ink}">{piece}</span>' if ink else piece
        number = next((number for number, (_, high, _) in enumerate(hints) if high == end), None)
        result.append(f"<mark>{piece}</mark>" if doubtful else piece)
        if number is not None:
            result.append(f'<button class="hint" data-number="{number}">{html.escape(hints[number][2].strip(".,;:!?"))}?</button>')
    return re.sub("</mark>(\\s*)<mark>", r"\1", "".join(result))


def shown_source(spot):
    """The text that a person gets to edit."""
    return spot[1] if spot[2] is None else spot[2]


def doubts_in_source(source, parts):
    """Where the doubtful places of [(text, formulas, doubts)], one for each line, stand in the text a person edits."""
    result, start = [], 0
    lines = [line for line in re.finditer(r"[^\n]+", source) if line.group().strip()]
    for line, (text, formulas, doubts) in zip(lines, parts):
        pieces = [match.span() for low, high, _ in doubts for match in re.compile(r"[^\s\ue000-\uf8ff]+").finditer(text, low, high)]
        pieces += [(i, i + 1) for i, ch in enumerate(text) if 0 <= ord(ch) - FORMULA_MARK < len(formulas)
                   and formulas[ord(ch) - FORMULA_MARK][3] < FORMULA_DOUBT]
        for low, high in pieces:
            piece = text[low:high]
            shown = written(piece, formulas)
            # The same word may stand there more than once.
            found = list(itertools.islice(re.finditer(re.escape(shown), line.group()), text.count(piece, 0, low), None))
            if found:
                start = line.start() + found[0].start()
                result.append([len(source[:side].encode("utf-16-le")) // 2 for side in (start, start + len(shown))])
    return sorted(result)


def spot_html(spot, content, looks="", box=None, doubts=()):
    """A paragraph or a line of a cell that can be clicked and corrected."""
    place, was, now = spot[:3]
    empty = now is not None and not now.strip()
    known = f' data-now="{html.escape(now)}"' if now is not None else ""
    where = f' data-box="{",".join(f"{side:.4f}" for side in box)}"' if box else ""
    doubtful = f' data-doubts="{json.dumps(doubts)}"' if doubts else ""
    ok = f'<button class="ok">✓ {html.escape(say("Right as it is"))}</button>' if "<mark>" in content else ""
    return (f'<div class="p{looks}{" fixed" * (now is not None)}{" gone" * empty}" data-place="{place}"'
            f' data-was="{html.escape(was)}"{known}{where}{doubtful}>{html.escape(say("(removed)")) if empty else content}{ok}</div>')


def sheet_html(paragraphs):
    """The text side of the check page."""
    result = []
    order = {"header": 0, None: 1, "footer": 2}
    paragraphs = sorted(paragraphs, key=lambda paragraph: order[paragraph.get("zone")])
    grip = f'<button class="grip" draggable="true" title="{html.escape(say("Drag to move it, or use the arrow keys"))}">⠿</button>'
    for _, group in itertools.groupby(enumerate(paragraphs), key=lambda item: item[1]["spot"][0] if "spot" in item[1] else ~item[0]):
        group = [paragraph for _, paragraph in group]
        first = group[0]
        moves = f' data-item="{first["key"][0]}"' if "key" in first else ""
        if "table" in first:
            rows = []
            for number, row in enumerate(first["table"]["rows"]):
                cells = []
                for cell in row:
                    lines, parts = 0, []
                    for spot in cell.get("spots", ()):
                        texts = list(zip(cell["texts"][lines:lines + spot[3]], cell["styles"][lines:], cell["doubts"][lines:], cell["colors"][lines:]))
                        doubts = doubts_in_source(shown_source(spot), [(text, first["formulas"], doubts) for text, _, doubts, _ in texts])
                        parts.append(spot_html(spot, "\n".join(text_html(text, first["formulas"], *found) for text, *found in texts), "", spot[4], doubts))
                        lines += spot[3]
                    cells.append(f'<td colspan="{cell["span"]}" data-row="{number}" data-column="{cell["column"]}">{"".join(parts)}</td>')
                rows.append(f"<tr>{''.join(cells)}</tr>")
            result.append(f'<div class="block"{moves}{" data-reshaped" * bool(first.get("steps"))}>{grip * bool(moves)}<div class="scroll"><table>{"".join(rows)}</table></div></div>')
        elif "pictures" in first:
            parts = []
            for picture in first["pictures"]:
                image = (f'<img alt="{html.escape(picture["about"])}" src="data:image/{picture_kind(picture["data"])};base64,'
                         f'{base64.b64encode(picture["data"]).decode()}">')
                removed = is_removed(picture["spot"])
                button = f'<button class="{"undo" if removed else "drop"}">{html.escape(say("Put it back") if removed else say("Take it out"))}</button>'
                parts.append(spot_html(picture["spot"], image, " center picture", first["box"]).replace("</div>", f"{button}</div>"))
            result.append(f'<div class="block"{moves}>{grip * bool(moves)}{"".join(parts)}</div>')
        else:
            looks = " code" * ("code" in first) + (f" h{first['heading']}" if first["heading"] else "") + " zone" * ("zone" in first) + (
                f" {first['align']}" if first["align"] in ("center", "right") else "")
            content = "\n".join(text_html(part["text"], part["formulas"], part["styles"], part["doubts"], part["colors"], part.get("hints", ())) for part in group)
            doubts = doubts_in_source(shown_source(first["spot"]), [(part["text"], part["formulas"], part["doubts"]) for part in group])
            if "code" in first:
                # What a person edits here is the code as it is.
                doubts = [[len(first["text"][:side].encode("utf-16-le")) // 2 for side in span[:2]] for span in first["doubts"]]
            result.append(f'<div class="block"{moves}>{grip * bool(moves)}{spot_html(first["spot"], content, looks, first["box"], doubts)}</div>')
    return "".join(result)


def sheet_spots(paragraphs):
    """(place, text as read, correction or None, "text", "head", "cell", "picture" or "gone", whether a person called it right) of everything on a sheet."""
    found = {}
    for paragraph in paragraphs:
        if "table" in paragraph:
            for cell in (cell for row in paragraph["table"]["rows"] for cell in row):
                found.update({spot[0]: (*spot[:3], "cell", spot[0] in cell.get("settled", ())) for spot in cell.get("spots", ())})
            # What stood in a row that was taken out comes back with it.
            found.update({spot[0]: (*spot[:3], "gone", False) for spot in paragraph["table"].get("gone", ())})
        elif "pictures" in paragraph:
            found.update({picture["spot"][0]: (*picture["spot"], "picture", False) for picture in paragraph["pictures"]})
        else:
            found[paragraph["spot"][0]] = (*paragraph["spot"], "head" if "zone" in paragraph else "text", paragraph["settled"])
    return [found[place] for place in sorted(found)]


def whole_word(word):
    return re.compile(rf"(?<![\w\\]){re.escape(word)}(?!\w)")


def changed_words(was, now):
    """[(old, new)] of single words a correction changed, formulas aside."""
    old, new = (re.findall(r"[^\W\d_]+", re.sub(r"\$[^$\n]*\$", " ", text)) for text in (was, now))
    return [pair for step, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
            if step == "replace" and b - a == d - c for pair in zip(old[a:b], new[c:d]) if len(pair[0]) >= 4]


class Checker:
    """The book as the check page sees it."""

    def __init__(self, book, args):
        self.book, self.args, self.busy = book, args, threading.Lock()
        self.places = [(entry, number) for entry in book.settled() if not entry.get("gone")
                       for number in range(len(book.record(entry["name"])["sheets"]))]
        if not self.places:
            raise ValueError(say("The book is still empty: {path}", path=book.folder))
        # Of the sheets looked at so far: doubtful places, page number and how badly it needs a
        # look; the texts; the corrections without a place. And words that shall not be corrected elsewhere.
        self.seen, self.spots, self.lost, self.refused = {}, {}, {}, set()

    def paragraphs(self, index):
        """A sheet as it was read, with the corrections."""
        entry, number = self.places[index]
        sheet = self.book.record(entry["name"])["sheets"][number]
        words, *found = self.book.found(sheet)
        fixes = [fix for fix in self.book.corrections(entry["name"]) if fix["sheet"] == number]
        paragraphs, self.lost[index] = corrected(spelled(page_paragraphs(words, sheet["size"], *found), self.args.ocr_lang), fixes)
        self.spots[index] = sheet_spots(paragraphs)
        return paragraphs

    def sheet(self, index):
        """The text of a sheet as HTML, and how many doubtful places are left in it."""
        paragraphs = self.paragraphs(index)
        content = sheet_html(paragraphs)
        # A number of its own comes before the 9 of 'CHAPTER 9'.
        heads = sorted((paragraph["text"] for paragraph in paragraphs if "zone" in paragraph), key=lambda text: not text.strip().isdigit())
        number = next(filter(None, (re.search(r"(?<!\S)\d{1,4}(?!\S)", text) for text in heads)), None)
        doubts = content.count("<mark>")
        # A long page has more yellow for no fault of its own, and on a page of three words one
        # is no disaster. Running heads are settled later, by all pages together.
        words = sum(len(spot[1].split()) for spot in self.spots[index] if spot[3] in ("text", "cell"))
        heads = sheet_html([paragraph for paragraph in paragraphs if "zone" in paragraph]).count("<mark>")
        rank = (doubts - heads) / (words + 100) + 0.02 * bool(self.places[index][0].get("poor"))
        self.seen[index] = doubts, number and number.group(), rank
        return {"html": content, "doubts": self.seen[index][0], "hidden": bool(self.places[index][0].get("hidden")), "retake": self.retake(index),
                "looked": self.looked(index)}

    def looked(self, index):
        """Whether a person called this page done. A new reading of it is a new page."""
        entry, number = self.places[index]
        return number in entry.get("looked", ())

    def retake(self, index):
        """What to do about a poor photo. Books read before 1.10 know nothing about it."""
        entry, _ = self.places[index]
        name = (entry["member"] or entry["file"]).replace("\\", "/").split("/")[-1]
        tips = {"shrunk": say("This photo is small, so words may be missing. Messaging apps shrink photos; send the original as a file."),
                "small": say("The letters are small in this photo, so words may be missing. Take it again from closer up."),
                "blurry": say("This photo is blurry, so words may be missing. Take it again and hold still.")}
        found = [tips[kind] for kind in entry.get("poor", ()) if kind in tips]
        return " ".join([*found, say("Under the same name, {name}, the new photo takes the place of this one.", name=name)]) if found else ""

    def look_ahead(self):
        for index in range(len(self.places)):
            if index not in self.seen:
                self.sheet(index)

    def title(self, index):
        entry, number = self.places[index]
        name = Path(entry["member"].replace("\\", "/") or entry["file"]).stem + (f" ({number + 1})" if number else "")
        page = self.seen.get(index, (None, None, 0))[1]
        return f"{name} · {say('p. {page}', page=page)}" if page else name

    def pages(self):
        return {"pages": [{"title": self.title(index), "doubts": self.seen.get(index, (None, None, 0))[0], "rank": self.seen.get(index, (None, None, 0))[2], "hidden": bool(entry.get("hidden")),
                           "poor": bool(entry.get("poor")), "looked": self.looked(index)}
                          for index, (entry, _) in enumerate(self.places)], "offer": self.offer()}

    def offer(self):
        """The same mistake elsewhere: a word a person corrected, and where it still stands."""
        changes = {}
        for name in {entry["name"] for entry, _ in self.places}:
            for fix in self.book.corrections(name):
                for old, new in () if "was" not in fix else changed_words(fix["was"], fix["now"]):
                    changes.setdefault(old, set()).add(new)
        best = None
        for old, new in changes.items():
            # Corrected in two ways, or a word like any other: then only the reader can tell.
            if len(new) > 1 or old in self.refused or any(speller.knows(old) for speller in spellers(self.args.ocr_lang).values()):
                continue
            pattern, places = whole_word(old), []
            for index, spots in sorted(self.spots.items()):
                for place, source, now, kind, _ in spots:
                    found = pattern.search(source) if now is None and kind != "gone" else None
                    if found:
                        start, end = max(0, found.start() - 40), found.end() + 40
                        places.append({"sheet": index, "place": place, "title": self.title(index),
                                       "text": "…" * (start > 0) + source[start:end] + "…" * (end < len(source))})
            if places and (best is None or len(places) > len(best["places"])):
                best = {"old": old, "new": next(iter(new)), "places": places}
        return best

    def keep(self, index, changes, order=None, shapes=None, right=False):
        """Save corrections of one sheet: {(place, source): text, or None for what was read},
        the `order` of its paragraphs and the `shapes` of its tables. All of it is `right`
        when a person said so, or saved it as it was."""
        entry, number = self.places[index]
        # By the text as it is read today; an older correction may know it a little differently.
        self.sheet(index)
        now = {(place, source): text for place, source, text, _, _ in self.spots[index]}
        seen = {(place, source) for place, source, _, _, done in self.spots[index] if done}
        seen = {spot for spot in seen if spot not in changes or changes[spot] is not None}
        seen |= {spot for spot, text in changes.items() if spot in now and text is not None and (right or text == now[spot])}
        now.update((spot, text) for spot, text in changes.items() if spot in now)
        known = self.book.corrections(entry["name"])
        fixes = [fix for fix in known if fix["sheet"] != number or "order" in fix and order is None or "steps" in fix and shapes is None]
        fixes += [fix for fix in self.lost[index] if "was" in fix] + ([{"sheet": number, "order": order}] if order else []) + (shapes or [])
        fixes += [{"sheet": number, "place": place, "was": was, "now": text.replace("\r", ""),
                   **({"right": True} if (place, was) in seen and text != was else {})}
                  for (place, was), text in now.items() if text is not None]
        self.book.correct(entry["name"], fixes)

    def act(self, kind, wish):
        """What the page asks for. Returns the sheet as it is afterwards."""
        with self.busy:
            if kind in ("everywhere", "refuse"):
                offer = self.offer()
                if not offer or (offer["old"], offer["new"]) != (wish.get("old"), wish.get("new")):
                    raise ValueError("bad request")
                if kind == "refuse":
                    self.refused.add(offer["old"])
                    return {}
                pattern, touched = whole_word(offer["old"]), collections.defaultdict(dict)
                for index, spots in list(self.spots.items()):
                    for place, source, now, kind, _ in spots:
                        if now is None and kind != "gone" and pattern.search(source):
                            touched[index][place, source] = pattern.sub(lambda _: offer["new"], source)
                for index, changes in touched.items():
                    self.keep(index, changes)
                    self.sheet(index)
                return {}
            index = wish["sheet"]
            if not isinstance(index, int) or not 0 <= index < len(self.places):
                raise ValueError("bad request")
            if kind == "hide":
                entry = self.places[index][0]
                entry["hidden"] = bool(wish["hidden"])
                self.book.save()
                return self.sheet(index)
            if kind == "look":
                entry, number = self.places[index]
                looked = set(entry.get("looked", ())) - {number} | ({number} if wish["looked"] else set())
                entry["looked"] = sorted(looked)
                self.book.save()
                return self.sheet(index)
            if kind == "move":
                paragraphs = [paragraph for paragraph in self.paragraphs(index) if "key" in paragraph]
                order = [list(key) for key, _ in itertools.groupby(paragraph["key"] for paragraph in paragraphs)]
                moved = next((key for key in order if key[0] == wish["item"]), None)
                order = [key for key in order if key is not moved]
                # Before this one, or behind them all.
                place = next((i for i, key in enumerate(order) if key[0] == wish["before"]), len(order) if wish["before"] is None else None)
                if moved is None or place is None:
                    raise ValueError("bad request")
                order.insert(place, moved)
                # Back where it was read, there is nothing left to remember.
                self.keep(index, {}, order if order != sorted(order) else [])
                return self.sheet(index)
            if kind == "table":
                return self.reshape(index, wish)
            place, was = wish["place"], wish["was"]
            if not isinstance(place, int) or not isinstance(was, str):
                raise ValueError("bad request")
            if kind == "join":
                self.sheet(index)
                # As they stand on the page now, which a person may have rearranged.
                spots = [spot for spot, _ in itertools.groupby(paragraph["spot"] for paragraph in self.paragraphs(index)
                                                               if "spot" in paragraph and "zone" not in paragraph)]
                here = next(i for i, spot in enumerate(spots) if spot[:2] == (place, was))
                before = next((spot for spot in reversed(spots[:here]) if not is_removed(spot)), None)
                if before is None:
                    raise ValueError(say("There is no paragraph before it on this page."))
                if any("code" in paragraph for paragraph in self.paragraphs(index) if paragraph.get("spot") in (before, spots[here])):
                    raise ValueError(say("Program code stays a piece of its own."))
                first, second = (spot[1] if spot[2] is None else spot[2] for spot in (before, spots[here]))
                second = re.sub(r"^#+ +", "", second)
                cut = re.search(r"\w-$", first) and second[:1].islower()
                self.keep(index, {before[:2]: first[:-1] + second if cut else f"{first} {second}", (place, was): ""})
            elif kind == "hint":
                # Take the word that the marks on the letters speak for.
                paragraph = next(one for one in self.paragraphs(index) if one.get("spot", ())[:2] == (place, was))
                start, end, word = paragraph["hints"][wish["number"]]
                text = paragraph["text"][:start] + word + paragraph["text"][end:]
                self.keep(index, {(place, was): written(text, paragraph["formulas"], paragraph["styles"], paragraph["heading"])})
            elif kind == "fix" and (wish["now"] is None or isinstance(wish["now"], str)):
                self.keep(index, {(place, was): wish["now"]}, right=wish.get("right") is True)
            else:
                raise ValueError("bad request")
            return self.sheet(index)

    def reshape(self, index, wish):
        """Put a row or a column into a table or take one out, or undo the last such step."""
        entry, number = self.places[index]
        paragraph = next((one for one in self.paragraphs(index) if "table" in one and one.get("key", ())[:1] == (wish["item"],)), None)
        if paragraph is None or wish["do"] not in ("row+", "row-", "column+", "column-", "undo"):
            raise ValueError("bad request")
        shapes = [fix for fix in self.book.corrections(entry["name"]) if fix["sheet"] == number and "steps" in fix]
        mine = next((fix for fix in shapes if fix["steps"] == paragraph.get("steps")), None)
        shape = dict(mine or {"sheet": number, "place": paragraph["key"][0], "table": paragraph["key"][1], "steps": []})
        others, changes = [fix for fix in shapes if fix is not mine], {}
        if wish["do"] == "undo":
            if not shape["steps"]:
                raise ValueError("bad request")
            *shape["steps"], last = shape["steps"]
            # Its cells are gone, and so is what was written in them.
            changes = {spot[:2]: None for spot in self.spots[index] if spot[0] < 0 and -spot[0] // 100 == last[2]}
        else:
            size = table_size(paragraph["table"])[wish["do"].startswith("column")]
            at = wish["at"]
            if not isinstance(at, int) or not 0 <= at < size + wish["do"].endswith("+"):
                raise ValueError("bad request")
            if wish["do"].endswith("-") and size == 1:
                raise ValueError(say("A table keeps at least one row and one column."))
            step = 1 + max((step[2] for fix in shapes for step in fix["steps"]), default=0)
            shape["steps"] = [*shape["steps"], [wish["do"], at, step]]
        if mine is None:
            shape["size"] = table_size(paragraph["table"])
        self.keep(index, changes, shapes=others + [shape] * bool(shape["steps"]))
        return self.sheet(index)

    def picture(self, index):
        entry, number = self.places[index]
        return self.book.pages / self.book.record(entry["name"])["sheets"][number]["image"]

    def document(self):
        pages = [corrected(spelled(page_paragraphs(words, size, *found), self.args.ocr_lang), fixes)[0]
                 for _, size, words, _, _, found, fixes in self.book.sheets(self.args)]
        return docx_bytes(joined_pages(map(without_removed, pages), whole=False), self.book.folder.name, self.args.ocr_lang, self.args.contents)

    def shell(self, nonce):
        words = {"left": say("{count} doubtful places left", count="{count}"), "none": say("Nothing doubtful left"),
                 "save": say("Save (Ctrl+Enter)"), "cancel": say("Cancel (Esc)"), "undo": say("Back to what was read"),
                 "hint": say("$x^2$ is a formula, **bold**, *italic*, ## heading. A new line starts a new paragraph; empty removes it."),
                 "join": say("Join to the one before"), "above": say("Row above"), "below": say("Row below"), "norow": say("Take this row out"),
                 "before": say("Column before"), "after": say("Column after"), "nocolumn": say("Take this column out"), "step": say("Undo the last row or column"), "out": say("left out"), "poor": say("poor photo"), "look": say("Done with this page (D)"), "unlook": say("Not done with it yet"),
                 "finished": say("You are done with every page."), "leave": say("Leave this page out"), "back": say("Take this page back in"),
                 "again": say("You made “{old}” into “{new}”. It stands in {count} more places:", old="{old}", new="{new}", count="{count}"),
                 "all": say("Correct all {count}", count="{count}"), "no": say("No, leave them"), "first": say("Finish the paragraph you are editing first."),
                 "lost": say("paper-exorcist is not running anymore. Start it again with --check.")}
        fields = {"lang": LANGUAGE, "title": self.book.folder.name, "nonce": nonce, "back": say("Previous page"), "on": say("Next page"), "sort": say("Most doubtful first"),
                  "pages": say("Pages"), "next": say("Next doubtful place (N)"), "download": say("Download .docx"), "less": say("Smaller"),
                  "more": say("Bigger"), "photo": say("The page in the photo")}
        page = CHECK_PAGE
        for name, value in fields.items():
            page = page.replace(f"@{name}@", html.escape(value))
        return page.replace("@words@", json.dumps(words, ensure_ascii=False).replace("<", "\\u003c"))


def check_book(book, args):
    """Serve the check page until Ctrl+C."""
    checker, secret = Checker(book, args), secrets.token_urlsafe(18)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def answer(self, kind, data, status=200, **headers):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(data)

        def serve(self, wish=None):
            # Other pages in the same browser can knock, but know neither name nor secret.
            port = self.server.server_address[1]
            path = self.path.split("/")
            if (self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}") or len(path) < 3
                    or not secrets.compare_digest(path[1].encode(), secret.encode())):
                return self.answer("text/plain", b"", 404)
            try:
                kind, *rest = path[2:]
                if wish is not None:
                    return self.answer("application/json", as_json(checker.act(kind, wish)))
                if kind == "":
                    nonce = secrets.token_urlsafe(12)
                    return self.answer("text/html; charset=utf-8", checker.shell(nonce).encode("utf-8"), Content_Security_Policy=(
                        f"default-src 'none'; img-src 'self' data:; connect-src 'self'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                        "style-src-attr 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"))
                if kind == "pages":
                    return self.answer("application/json", as_json(checker.pages()))
                if kind == "docx":
                    return self.answer("application/vnd.openxmlformats-officedocument.wordprocessingml.document", checker.document(),
                                       Content_Disposition="attachment; filename*=UTF-8''" + quote(f"{book.folder.name}.docx"))
                if kind in ("sheet", "image") and rest and rest[0].isdigit() and int(rest[0]) < len(checker.places):
                    if kind == "sheet":
                        return self.answer("application/json", as_json(checker.sheet(int(rest[0]))))
                    picture = checker.picture(int(rest[0]))
                    return self.answer("image/png" if picture.suffix == ".png" else "image/jpeg", picture.read_bytes())
                return self.answer("text/plain", b"", 404)
            except (BrokenPipeError, ConnectionResetError):
                return None
            except Exception as exc:
                return self.answer("text/plain; charset=utf-8", str(exc).encode("utf-8"), 500)

        def do_GET(self):
            self.serve()

        def do_POST(self):
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > 1 << 20:
                return self.answer("text/plain", b"", 413)
            try:
                wish = json.loads(self.rfile.read(int(length)))
            except ValueError:
                return self.answer("text/plain", b"", 400)
            return self.serve(wish)

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        address = f"http://127.0.0.1:{server.server_address[1]}/{secret}/"
        print(say("Check page: {address}\nCorrections are saved at once. Ctrl+C ends it.", address=address), flush=True)
        for work in (checker.look_ahead, lambda: webbrowser.open(address)):
            threading.Thread(target=work, daemon=True).start()
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    print(say("Closed. For the document: paper-exorcist --book {path} -o NAME.docx", path=shlex.quote(str(book.folder))))
    return 0
