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


def joined_pages(pages, whole):
    """Mend what the end of a page cut in two: only the word, for documents with pages of
    their own, or the `whole` paragraph where text just runs on."""
    pages = [list(paragraphs) for paragraphs in pages]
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
