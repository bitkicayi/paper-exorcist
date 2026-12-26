# ---------------------------------------------------------------------------
# Spelling, where Hunspell's library and dictionaries are installed; LibreOffice and
# most desktops bring them along. Without them everything stays as it was read.
DICTIONARIES = {"tur": "tr_TR", "eng": "en_US"}
# What OCR confuses when it forgets an accent, both ways.
ACCENT_PAIRS = {letter: pair for pair in ("cç", "gğ", "ıi", "oö", "sş", "uü", "CÇ", "GĞ", "Iİ", "OÖ", "SŞ", "UÜ") for letter in pair}
SPELLING_LETTERS = "abcçdefgğhıijklmnoöprsştuüvyzqwx"
# Good Turkish that the dictionary does not know.
SPELLED_WELL = re.compile(r"[dD]olayısı|[kK]riptografi|[çÇ]evrimiçi|[nN]icelendirilmiş")


class Speller:
    def __init__(self, library, language):
        folder = os.environ.get("PAPER_EXORCIST_DICTIONARIES", "/usr/share/hunspell")
        files = [os.path.join(folder, f"{DICTIONARIES[language]}.{kind}") for kind in ("aff", "dic")]
        if not all(map(os.path.isfile, files)):
            raise OSError(files[1])
        self.library = library
        self.handle = ctypes.c_void_p(library.Hunspell_create(*(file.encode() for file in files)))
        self.encoding = library.Hunspell_get_dic_encoding(self.handle).decode()

    @functools.lru_cache(100000)
    def knows(self, word):
        try:
            return bool(self.library.Hunspell_spell(self.handle, word.encode(self.encoding)))
        except UnicodeEncodeError:
            return False


@functools.lru_cache(None)
def spellers(ocr_lang):
    """A Speller for each language that has a dictionary."""
    name = next(filter(None, (ctypes.util.find_library(f"hunspell-{version}") for version in ("1.7", "1.8", "1.6"))), None)
    found = {}
    if name:
        try:
            library = ctypes.CDLL(name)
            library.Hunspell_create.restype = ctypes.c_void_p
            library.Hunspell_get_dic_encoding.restype = ctypes.c_char_p
        except (OSError, AttributeError):
            return found
        for language in ocr_lang.split("+"):
            if language in DICTIONARIES:
                with contextlib.suppress(OSError, LookupError):
                    found[language] = Speller(library, language)
    return found


def mended_word(word, turkish):
    """'uzere' is üzere: the one known word that differs in nothing but accents, or the word itself."""
    choices = [ACCENT_PAIRS.get(letter, letter) for letter in word]
    if math.prod(map(len, choices)) > 4096:
        return word
    # It forgets accents, it does not invent them; and short pieces are often just that.
    known = [other for other in map("".join, itertools.product(*choices)) if len(word) >= 5 and other != word and turkish.knows(other)
             and not any(a in "çğöşüÇĞÖŞÜ" and a != b for a, b in zip(word, other))]
    return known[0] if len(known) == 1 else word


def nearly_known(word, dictionaries):
    """Whether one letter more, less or other makes it a word."""
    for place in range(len(word) + 1):
        front, back = word[:place], word[place:]
        for other in itertools.chain([front + back[1:]] if back else (), (front + letter + back for letter in SPELLING_LETTERS),
                                     (front + letter + back[1:] for letter in SPELLING_LETTERS) if back else ()):
            if len(other) > 3 and any(speller.knows(other) for speller in dictionaries):
                return True
    return False


def page_dictionaries(text, ocr_lang):
    """(Speller for Turkish or None, all of them), or none when the page speaks another language."""
    found = spellers(ocr_lang)
    letters = sum(map(str.isalpha, text))
    turkish = found.get("tur") if sum(ch in "çğışöüÇĞİŞÖÜ" for ch in text) >= 0.05 * letters else None
    words = re.findall(rf"[^\W\d_{RAISED_DIGITS}]{{4,}}", text)
    known = sum(any(speller.knows(word) for speller in found.values()) for word in words)
    return (turkish, list(found.values())) if len(words) >= 20 and known >= 0.7 * len(words) else (None, [])


def join_cut_words(paragraph, turkish, dictionaries):
    """'çıkarılmalı' at the end of a line and 'dır' on the next are one word whose hyphen was
    lost beside the fold: together they are a word, and one of them alone is none."""
    def known(word):
        return any(speller.knows(word) for speller in dictionaries)

    for place in reversed(paragraph.pop("breaks", ())):
        text = paragraph["text"]
        front, back = re.search(r"(?<![\w'’.-])[^\W\d_\ue000-\uf8ff]{2,}$", text[:place]), re.match(r"[a-zçğıöşü]{2,}(?![\w'’])", text[place + 1:])
        if text[place:place + 1] != " " or not front or not back:
            continue
        whole = front.group() + back.group()
        # Two words that are one together: 'işle|minde' is, 'ya|da' is not.
        if not (known(whole) if not known(front.group()) or not known(back.group()) else turkish and len(whole) >= 8 and turkish.knows(whole)):
            continue
        start, end = front.start(), place + 1 + back.end()
        paragraph["text"] = text[:place] + text[place + 1:]
        paragraph["doubts"] = [span for span in paragraph["doubts"] if not (start <= span[0] and span[1] <= end)]
        for key in ("styles", "doubts", "hints", "colors"):
            if key in paragraph:
                paragraph[key] = [(a - (a > place), b - (b > place), value) for a, b, value in paragraph[key]]


def spelled(paragraphs, ocr_lang):
    """The paragraphs with lost accents put back, and what is no word marked as doubtful."""
    def texts():
        for paragraph in paragraphs:
            if "table" in paragraph:
                for row in paragraph["table"]["rows"]:
                    for cell in row:
                        for i in range(len(cell["texts"])):
                            yield cell["texts"], i, cell["doubts"], i
            elif "pictures" not in paragraph and "code" not in paragraph:
                yield paragraph, "text", paragraph, "doubts"

    whole = " ".join(holder[key] for holder, key, _, _ in texts())
    turkish, dictionaries = page_dictionaries(whole, ocr_lang)
    if not dictionaries:
        return paragraphs
    for paragraph in paragraphs:
        join_cut_words(paragraph, turkish, dictionaries)
    counted = collections.Counter(re.findall(rf"[^\W\d_{RAISED_DIGITS}]+", whole))
    for holder, key, marks, mark in texts():
        text, fresh = holder[key], []
        for match in reversed(list(re.finditer(rf"(?<![\w$\\])[^\W\d_\ue000-\uf8ff{RAISED_DIGITS}]{{4,}}(?![^\W{RAISED_DIGITS}])(?!-$)", text))):
            word, (start, end) = match.group(), match.span()
            # Marks on this word alone, or on it and its punctuation.
            others = [span for span in marks[mark] if not (span[0] <= start and end <= span[1]
                                                           and re.fullmatch(r"\W*", text[span[0]:start] + text[end:span[1]]))]
            if holder is marks and any(low <= start < high for low, high, _ in holder.get("hints", ())):
                continue  # the photo has something to say about this one
            if SPELLED_WELL.match(word) or any(speller.knows(word) for speller in dictionaries):
                # A real word is hardly ever a misread one.
                marks[mark] = others
                continue
            mended = mended_word(word, turkish) if turkish else word
            if mended != word:
                text = text[:start] + mended + text[end:]
                marks[mark] = others
            elif word[0].islower() and counted[word] < 3 and nearly_known(word, dictionaries):
                fresh.append((start, end, "?"))
        holder[key] = text
        marks[mark] = merged_doubts(marks[mark], fresh)
    return paragraphs


def spelled_words(words, ocr_lang):
    """The same for the hidden text of a PDF, which has no paragraphs: only the accents."""
    turkish, _ = page_dictionaries(" ".join(word[0] for word in words or ()), ocr_lang)
    if not turkish:
        return words

    def mend(match):
        word = match.group()
        known = turkish.knows(word) or spellers(ocr_lang).get("eng", turkish).knows(word) or SPELLED_WELL.match(word)
        return word if known else mended_word(word, turkish)

    result, cut = [], False
    for word in words:
        # Half a word at the end of a line, and the other half after it, are no words.
        half = cut or word[0].endswith("-")
        cut = word[0].endswith("-")
        result.append(word if half else (re.sub(rf"(?<!\w)[^\W\d_{RAISED_DIGITS}]{{4,}}(?![^\W{RAISED_DIGITS}])", mend, word[0]), *word[1:]))
    return result
