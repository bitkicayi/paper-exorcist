def printed_number(paragraphs):
    """The page number the book itself gives, from the running head or foot."""
    for paragraph in paragraphs:
        if "zone" in paragraph:
            words = plain_text(paragraph["text"], paragraph["formulas"]).split()
            for word in (words[:1] + words[-1:]):
                if re.fullmatch(r"\d{1,4}", word):
                    return int(word)
                if re.fullmatch(r"[ivxlc]{1,7}", word):
                    values = [{"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}[letter] for letter in word]
                    return sum(-a if a < b else a for a, b in zip(values, values[1:] + [0])) - 10000
    return None


def moved_text(target, source, count, glue):
    """Move the first `count` characters of one paragraph to the end of another."""
    formulas, numbers = list(target["formulas"]), {}
    for mark in set(FORMULA_MARKS.findall(source["text"][:count])):
        number = ord(mark) - FORMULA_MARK
        if number < len(source["formulas"]):
            numbers[mark] = chr(FORMULA_MARK + len(formulas))
            formulas.append(source["formulas"][number])
    start = len(target["text"]) + len(glue)
    moved = "".join(numbers.get(ch, ch) for ch in source["text"][:count])
    target = dict(target, text=target["text"] + glue + moved, formulas=formulas)
    rest = source["text"][count:]
    gap = len(rest) - len(rest.lstrip())
    source = dict(source, text=rest.lstrip())
    for key in ("styles", "doubts", "colors"):
        spans = source.get(key, ())
        target[key] = list(target.get(key, ())) + [(start + a, start + min(b, count), value) for a, b, value in spans if a < count]
        source[key] = [(max(0, a - count - gap), b - count - gap, value) for a, b, value in spans if b > count + gap]
    return target, source


def settle_running_heads(pages):
    """Running heads say the same on page after page. Where a bent corner made 'pYRİŞİMSEL
    AĞLAR' of one, or left it among the text, the other pages know better."""
    def letters(text):
        return re.sub(r"[\W\d_]", "", text).lower()

    heads = []
    for paragraphs in pages:
        head = next((paragraph for paragraph in paragraphs if paragraph.get("zone") == "header"), None)
        first = next((paragraph for paragraph in paragraphs if "zone" not in paragraph), None)
        if not head and first and "box" in first and first.get("text") and first["box"] and first["box"][3] < 0.12:
            head = first
        if head and not head.get("fixed") and 4 <= len(letters(head["text"])) and len(head["text"]) <= 80 and "\n" not in head["text"]:
            heads.append((paragraphs, head))
    sure = collections.Counter(re.sub(r"\d+", "#", head["text"].strip()) for _, head in heads if not FORMULA_MARKS.search(head["text"]))
    sure = {text: count for text, count in sure.items() if count >= 2}
    for paragraphs, head in heads:
        text = head["text"].strip()
        best = max(sure, key=lambda other: (difflib.SequenceMatcher(None, letters(text), letters(other), autojunk=False).ratio(), sure[other]), default=None)
        if best is None or difflib.SequenceMatcher(None, letters(text), letters(best), autojunk=False).ratio() < 0.8:
            continue
        numbers = re.findall(r"\d+", text)
        if best != re.sub(r"\d+", "#", text):
            # The numbers are the page's own. One that was read as something else is the one all the others have.
            others = [re.findall(r"\d+", other["text"]) for _, other in heads if re.sub(r"\d+", "#", other["text"].strip()) == best]
            if len(numbers) != best.count("#"):
                same = {tuple(found) for found in others}
                if len(same) != 1:
                    continue
                numbers = list(same.pop())
            count = iter(numbers)
            head.update(text=re.sub("#", lambda _: next(count), best), styles=[], doubts=[], hints=[], colors=[])
        if "zone" not in head:
            head.update(zone="header", heading=0, left=0, first=0, before=0, tabs=[])
            head["align"] = next((other["align"] for _, other in heads if other is not head and other.get("zone") == "header"
                                  and re.sub(r"\d+", "#", other["text"].strip()) == best), None)
            # Word wants the heads behind the text.
            place = next(i for i, paragraph in enumerate(paragraphs) if paragraph is head)
            paragraphs.append(paragraphs.pop(place))


def joined_pages(pages, whole):
    """Mend what the end of a page cut in two: only the word, for documents with pages of
    their own, or the `whole` paragraph where text just runs on."""
    pages = [[dict(paragraph) for paragraph in paragraphs] for paragraphs in pages]
    settle_running_heads(pages)
    # Where the sentence that may go on stands: (page, place).
    open_end = None
    for index, paragraphs in enumerate(pages):
        body = [place for place, paragraph in enumerate(paragraphs) if "zone" not in paragraph]
        texts = [place for place in body if "table" not in paragraphs[place] and "pictures" not in paragraphs[place]]
        number = printed_number(paragraphs)
        if open_end and body and texts[:1] == body[:1]:
            page, place, before = open_end
            last, first = pages[page][place], paragraphs[body[0]]
            follows = before is None or number is None or number == before + 1
            opening = re.match(r"[a-zçğıöşü]\w*[^\s\w]*|[\ue000-\uf8ff]", first["text"])
            if follows and opening and not first["heading"] and "\t" not in first["text"] and first["first"] <= 0:
                cut = re.search(r"\w-$", last["text"])
                if cut:
                    shorter = {key: [(a, min(b, len(last["text"]) - 1), value) for a, b, value in last.get(key, ())]
                               for key in ("styles", "doubts", "colors")}
                    last = dict(last, text=last["text"][:-1], **shorter)
                if cut or whole:
                    count = len(first["text"]) if whole else opening.end()
                    pages[page][place], first = moved_text(last, first, count, "" if cut else " ")
                    paragraphs[body[0]] = first
                    if not first["text"]:
                        del paragraphs[body[0]]
                        if whole and len(texts) == 1 and len(body) == 1:
                            # The whole page was the middle of it.
                            open_end = (page, place, number)
                            continue
                        texts = [spot - 1 for spot in texts[1:]]
        # A figure at the foot of the page does not end the sentence above it.
        open_end = None
        if texts:
            last = paragraphs[texts[-1]]
            if (not last["heading"] and "\t" not in last["text"] and last["align"] in (None, "both")
                    and re.search(r"[\w,\ue000-\uf8ff-]$", last["text"])):
                open_end = (index, texts[-1], number)
    return pages
