def printed_numbers(paragraphs):
    """What may be the page number the book itself gives, from the running head and foot:
    (whether it stands alone there, number)."""
    found = []
    for paragraph in paragraphs:
        if "zone" in paragraph:
            words = plain_text(paragraph["text"], paragraph["formulas"]).split()
            for word in (words[:1] + words[-1:]):
                if re.fullmatch(r"\d{1,4}", word):
                    found.append((len(words) == 1, int(word)))
                    break
                if re.fullmatch(r"[ivxlc]{1,7}", word):
                    values = [{"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}[letter] for letter in word]
                    found.append((len(words) == 1, sum(-a if a < b else a for a, b in zip(values, values[1:] + [0])) - 10000))
                    break
    return sorted(found, key=lambda item: not item[0])


def page_numbers(pages):
    """The number of each page, or None. The 9 of 'CHAPTER 9' is none: it stands on many pages."""
    found = [printed_numbers(paragraphs) for paragraphs in pages]
    seen = collections.Counter(number for numbers in found for number in {number for _, number in numbers})
    return [next((number for alone, number in numbers if alone or seen[number] == 1), None) for numbers in found]


def settle_page_numbers(pages):
    """A number alone at the foot of a page, too close to the text to be sure of it, is the
    page number when the page before or after it counts that way."""
    numbers = page_numbers(pages)
    for i, paragraphs in enumerate(pages):
        last = next((paragraph for paragraph in reversed(paragraphs) if "zone" not in paragraph), None)
        if (numbers[i] is None and last and last.get("box") and last["box"][1] > 0.8 and not last.get("fixed")
                and not any(paragraph.get("zone") == "footer" for paragraph in paragraphs) and re.fullmatch(r"\d{1,4}", last.get("text", ""))
                and (i and numbers[i - 1] == int(last["text"]) - 1 or numbers[i + 1:i + 2] == [int(last["text"]) + 1])):
            middle = (last["box"][0] + last["box"][2]) / 2
            last.update(zone="footer", heading=0, left=0, first=0, before=0, tabs=[], align="left" if middle < 0.4 else "right" if middle > 0.6 else "center")
            paragraphs.append(paragraphs.pop(next(place for place, paragraph in enumerate(paragraphs) if paragraph is last)))
            numbers[i] = int(last["text"])
    return numbers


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


def bare(text):
    """Only the letters, all of them small. A capital I may be either of the two Turkish ones."""
    return re.sub(r"[\W\d_]", "", re.sub("[İIı]", "i", text)).lower()


def alike(one, other):
    return difflib.SequenceMatcher(None, one, other, autojunk=False).ratio()


def most_common_text(texts):
    """The one that was read most often; of two, the one without a speck at its end."""
    counted = collections.Counter(texts)
    return max(counted, key=lambda text: (counted[text], -len(text)))


def head_words(head):
    """The words of a running head. A logo may have been read as a formula: then its letters count."""
    def letters(mark):
        number = ord(mark.group()) - FORMULA_MARK
        return re.sub(r"\\[A-Za-z]+|[^A-Za-z]", "", head["formulas"][number][2]) if number < len(head["formulas"]) else ""

    result = []
    for match in re.finditer(r"\S+", head["text"]):
        text = match.group()
        number = bool(re.fullmatch(r"\W*(?:\d[\d.]*|[ivxlc]{1,7})\W*", text)) and not FORMULA_MARKS.search(text)
        formula = bool(FORMULA_MARKS.search(text))
        result.append({"text": text, "number": number, "formula": formula, "bare": "" if number else bare(FORMULA_MARKS.sub(letters, text)),
                       "doubt": formula or any(start < match.end() and match.start() < end for start, end, _ in head.get("doubts", ()))})
    return result


def head_families(heads):
    """The heads that say the same, as far as one can tell."""
    readings = list(dict.fromkeys(head["letters"] for head in heads))
    family = {reading: reading for reading in readings}
    for i, one in enumerate(readings):
        for other in readings[:i]:
            if family[one] != family[other] and alike(one, other) >= 0.8:
                old = family[one]
                family = {reading: family[other] if name == old else name for reading, name in family.items()}
    result = {}
    for head in heads:
        result.setdefault(family[head["letters"]], []).append(head)
    return [members for members in result.values() if len(members) >= 2]


def head_slots(words, core, known):
    """What a head has besides the `core` words all of its family share: a list for the place
    before the first of them, between the first and the second, and so on. None if it is a
    head of its own after all."""
    slots, bares = [[] for _ in range(len(core) + 1)], [word["bare"] for word in words]
    for step, a, b, c, d in difflib.SequenceMatcher(None, core, bares, autojunk=False).get_opcodes():
        if step == "insert":
            slots[a] += words[c:d]
        elif step == "replace":
            # Some of these are the core words, misread; the others stand beside them.
            target = "".join(core[a:b])
            likeness, _, start, end = max((alike(target, "".join(bares[i:j])), i - j, i, j) for i in range(c, d) for j in range(i + 1, d + 1))
            if likeness < 0.5 and len(core) > 2 and (a == 0 or b == len(core)) and all(word["doubt"] for word in words[c:d] if not word["number"]):
                # Nothing like it, but Tesseract did not believe it either: a logo.
                start, end = c, d
            elif likeness < 0.5 or all(word["bare"] in known for word in words[start:end]):
                return None
            slots[a] += words[c:start]
            slots[b] += [word for word in words[start:end] if word["number"]] + words[end:d]
    return slots


def settle_head_words(slot, readings, logos, known):
    """The words of one head at one place, where the heads of its family have these `readings`."""
    words = [word for word in slot if not word["number"]]
    text = "".join(word["bare"] for word in words)
    if not words or all(word["bare"] in known for word in words):
        return slot
    # A word of the book that a bent corner spoiled on the other pages.
    better = [word for word in readings if word["bare"] in known and alike(word["bare"], text) >= 0.6]
    if better:
        best = max(better, key=lambda word: alike(word["bare"], text))
    else:
        # The publisher's logo is no word of the book. It is what most of the pages take it for.
        logo = max((name for name in logos if any(alike(word["bare"], name) >= 0.6 for word in readings)),
                   key=lambda name: len(logos[name]), default=None)
        if logo is None or len(logos[logo]) < 2 or alike(text, logo) < 0.5 and not all(word["doubt"] for word in words):
            return slot
        best = {"text": most_common_text(logos[logo])}
    place = next(i for i, word in enumerate(slot) if word is words[0])
    rest = [word for word in slot if word["number"]]
    return rest[:place] + [dict(best, doubt=False, number=False)] + rest[place:]


def settle_head_numbers(slots):
    """The same place in all heads of a family. Numbers are the business of each page, but
    the 9 of 'CHAPTER 9' is no g when the pages around it say 9."""
    numbers = [[word["text"].strip(".,;:") for word in slot if word["number"]] for slot in slots]
    ends = sum(bool(re.search(r"[.,;:]$", word["text"])) for slot in slots for word in slot if word["number"])
    for i, slot in enumerate(slots):
        around = [found for found in numbers[:i] if found][-2:] + [found for found in numbers[i + 1:] if found][:2]
        if not numbers[i] and len(around) >= 2 and all(found == around[0] for found in around):
            rest = [word for word in slot if len(word["bare"]) > 2 or not word["doubt"]]
            slots[i] = rest + [{"text": number, "number": True, "doubt": False} for number in around[0]]
        elif 2 * ends < sum(map(len, numbers)):
            slots[i] = [dict(word, text=word["text"].rstrip(".,;:")) if word["number"] else word for word in slot]


def beside_head(paragraph, head):
    """A crumb of the logo or of the head itself, read as a line of its own."""
    return (paragraph is not head and paragraph.get("text") and paragraph.get("box") and "zone" not in paragraph and not paragraph.get("fixed")
            and len(bare(paragraph["text"])) <= 6 and sum(end - start for start, end, _ in paragraph.get("doubts", ())) >= len(paragraph["text"])
            and min(paragraph["box"][3], head["box"][3]) > max(paragraph["box"][1], head["box"][1]))


def running_head(paragraphs):
    """The running head of a page, or the line at its top that may be one."""
    head = next((paragraph for paragraph in paragraphs if paragraph.get("zone") == "header"), None)
    if not head:
        top = [paragraph for paragraph in paragraphs if "zone" not in paragraph][:2]
        if len(top) == 2 and top[1].get("box") and beside_head(top[0], top[1]):
            top = top[1:]
        # Letters as big as those of a title are one.
        head = top[0] if top and top[0].get("box") and top[0]["box"][1] < 0.15 and top[0].get("heading") != 1 else None
    if not head or head.get("fixed") or not head.get("text") or "code" in head or len(head["text"]) > 80 or "\n" in head["text"]:
        return None
    return head


def head_in_picture(paragraph, heads):
    """The running head that a bent page made a picture of: low and wide, at the top, where the
    pages around have the same words. `heads` are (box, paragraph), the nearest page first."""
    if "pictures" not in paragraph or len(paragraph["pictures"]) != 1 or not paragraph.get("box"):
        return None
    left, top, right, bottom = paragraph["box"]
    if bottom > 0.12 or bottom - top > 0.05 or right - left < 3 * (bottom - top):
        return None
    near = [head for box, head in heads if abs(box[0] - left) < 0.05 and abs(box[2] - right) < 0.05 and abs(box[1] - top) < 0.04][:2]
    if len(near) < 2 or bare(near[0]["text"]) != bare(near[1]["text"]):
        return None
    # What could be read of it must not say something else.
    seen = bare(paragraph["pictures"][0].get("about", ""))
    if len(seen) >= 3 and alike(seen, bare(near[0]["text"])) < 0.6:
        return None
    # A number that is another one on the next page is unknown here.
    text = near[0]["text"] if near[0]["text"] == near[1]["text"] else " ".join(
        word for word in near[0]["text"].split() if not re.search(r"\d", word))
    return dict(near[0], text=text, box=paragraph["box"], styles=[], hints=[], colors=[], doubts=[(0, len(text), "?")], words=[])


def settle_running_heads(pages):
    """Running heads say the same on page after page. Where a bent corner made 'pYRİŞİMSEL
    AĞLAR' of one, a logo beside it is a new word each time, or it was left among the text,
    the other pages know better. They vote on each word."""
    heads = []
    for paragraphs in pages:
        head = running_head(paragraphs)
        words = head_words(head) if head else []
        letters = "".join(word["bare"] for word in words)
        if len(letters) >= 4:
            heads.append({"page": paragraphs, "head": head, "words": words, "letters": letters})
    ours = {id(head["head"]) for head in heads}
    known = {bare(word) for paragraphs in pages for paragraph in paragraphs if paragraph.get("text") and id(paragraph) not in ours
             and "zone" not in paragraph and "code" not in paragraph for word in paragraph["text"].split()}
    families, logos = [], {}
    for members in head_families(heads):
        shared = collections.Counter(word for member in members for word in {word["bare"] for word in member["words"]} - {""})
        shared = {word for word, count in shared.items() if count >= 2 and 2 * count > len(members)}
        cores = [[word["bare"] for word in member["words"] if word["bare"] in shared] for member in members]
        core = max(cores, key=lambda words: (len(set(words)), -len(words)))
        # What a page has at its top now and then, like 'Exercise 5.1', is no running head.
        if not core or not any("zone" in member["head"] for member in members) and (len(members) < 3 or len(core) < 2):
            continue
        for member in members:
            member["slots"] = head_slots(member["words"], core, known)
        members = [member for member in members if member["slots"]]
        if len(members) < 2:
            continue
        for member in members:
            for word in member["words"]:
                if (word["bare"] in (core[0], core[-1]) or any(word is other for slot in (member["slots"][0], member["slots"][-1]) for other in slot)
                        ) and len(word["bare"]) >= 3 and word["bare"] not in known:
                    logos.setdefault(word["bare"], []).extend([] if word["formula"] else [word["text"]])
        shown = [most_common_text([word["text"] for word in words if not word["formula"]] or [name])
                 for name in core for words in [[word for member in members for word in member["words"] if word["bare"] == name]]]
        families.append((members, shown))
    for members, shown in families:
        for place in range(len(shown) + 1):
            readings = [word for member in members for word in member["slots"][place] if len(word["bare"]) >= 3 and not word["formula"]]
            slots = [member["slots"][place] for member in members]
            settle_head_numbers(slots)
            if 2 * sum(any(word.get("bare") for word in slot) for slot in slots) >= len(members):
                slots = [settle_head_words(slot, readings, logos, known) for slot in slots]
            for member, slot in zip(members, slots):
                member["slots"][place] = slot
        for member in members:
            head, paragraphs = member["head"], member["page"]
            words = [word for slot, text in itertools.zip_longest(member["slots"], shown) for word in slot + ([{"text": text, "doubt": False}] if text else [])]
            text, doubts = "", []
            for word in words:
                text += " " * bool(text)
                doubts += [(len(text), len(text) + len(word["text"]), "?")] * word["doubt"]
                text += word["text"]
            if text != head["text"].strip():
                head.update(text=text, styles=[], hints=[], colors=[])
            head["doubts"] = doubts
            if head.get("box"):
                paragraphs[:] = [paragraph for paragraph in paragraphs if not beside_head(paragraph, head)]
            if "zone" not in head:
                head.update(zone="header", heading=0, left=0, first=0, before=0, tabs=[])
                middle = (head["box"][0] + head["box"][2]) / 2
                head["align"] = next((other["head"]["align"] for other in members if other is not member and "zone" in other["head"] and other["head"]["align"]),
                                     "left" if middle < 0.4 else "right" if middle > 0.6 else "center")
                # Word wants the heads behind the text.
                place = next(i for i, paragraph in enumerate(paragraphs) if paragraph is head)
                paragraphs.append(paragraphs.pop(place))
    settled = [(number, member["head"]) for members, _ in families for member in members if member["head"].get("box")
               and not FORMULA_MARKS.search(member["head"]["text"]) for number, paragraphs in enumerate(pages) if paragraphs is member["page"]]
    for number, paragraphs in enumerate(pages):
        if paragraphs and "zone" not in paragraphs[0] and not any(paragraph.get("zone") == "header" for paragraph in paragraphs):
            near = sorted(settled, key=lambda item: abs(item[0] - number))
            head = head_in_picture(paragraphs[0], [(head["box"], head) for _, head in near])
            if head:
                paragraphs[:] = paragraphs[1:] + [head]


def joined_pages(pages, whole):
    """Mend what the end of a page cut in two: only the word, for documents with pages of
    their own, or the `whole` paragraph where text just runs on."""
    pages = [[dict(paragraph) for paragraph in paragraphs] for paragraphs in pages]
    settle_running_heads(pages)
    numbers = settle_page_numbers(pages)
    # Where the sentence that may go on stands: (page, place).
    open_end = None
    for index, paragraphs in enumerate(pages):
        body = [place for place, paragraph in enumerate(paragraphs) if not {"zone", "note"} & paragraph.keys()]
        texts = [place for place in body if not {"table", "pictures", "code"} & paragraphs[place].keys()]
        number = numbers[index]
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
                    and re.search(r"[\w,\ue000-\uf8ff-]$", re.sub(f"{NOTE_SIGN}$", "", last["text"]))):
                open_end = (index, texts[-1], number)
    return pages
