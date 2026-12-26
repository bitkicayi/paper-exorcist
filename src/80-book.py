# ---------------------------------------------------------------------------
# Books: once read, a page stays in a folder, so that a long job can stop and go on
# and a book can grow for weeks. book.json has the pages in order; pages/ has one
# .json for each photo with all that was read, beside its pictures.
BOOK_FORMAT = 1
# Page images are kept at most this long: about 340 dpi on A4.
BOOK_IMAGE_PX = 4000
# The options that shape a reading. A page keeps its own; others only touch new pages.
BOOK_SETTINGS = ("crop", "no_auto_crop", "split", "dewarp", "min_area", "mode", "rotate",
                 "ocr_lang", "ocr_psm", "ocr_preprocess", "figures")


def write_safely(path, data):
    """All of it or nothing, even when the power goes out halfway."""
    temporary = path.with_name(f".{path.name}.part")
    with open(temporary, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, path)


def as_json(value):
    # NumPy's numbers find their way into boxes and flags.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=lambda number: number.item()).encode("utf-8")


def photo_origin(path, label):
    """The file a page came from, and its name in there when that is a ZIP."""
    if label == str(path):
        return os.path.realpath(path), ""
    # Not by label.lower(): the İ of İndirilenler is two letters long there.
    cut = re.search(r"\.zip!", label, re.IGNORECASE).start() + 4
    return os.path.realpath(label[:cut]), label[cut + 1:]


def photo_settings(args):
    settings = {name: getattr(args, name) for name in BOOK_SETTINGS}
    # As they will come back from the file.
    return json.loads(as_json(dict(settings, formulas=bool(args.formulas))))


def photo_entry(path, label, digest, args):
    """What a book remembers of a photo."""
    file, member = photo_origin(path, label)
    status = os.stat(path)
    stem = re.sub(r"[^\w.-]+", "_", Path(label.replace("\\", "/")).stem)[:40]
    return {"name": f"{stem}-{digest[:10]}", "file": file, "member": member, "sha256": digest,
            "bytes": status.st_size, "modified": status.st_mtime_ns,
            "settings": photo_settings(args)}


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def keep_page(index, path, label, args):
    """render_page for a book: what was read goes to the folder before anything else can
    happen. Returns (the book's entry, messages, what is poor about the photo)."""
    entry = photo_entry(path, label, file_digest(path), args)
    sheets, source_format, messages, doubtful = render_page(index, path, label, args)
    if doubtful:
        entry["poor"] = doubtful
    folder, name = Path(args.book) / "pages", entry["name"]
    kept, files = [], {f"{name}.json"}

    def keep(file, data):
        write_safely(folder / file, data)
        files.add(file)
        return file

    for number, (image, words, _, formulas, figures, tables, styles) in enumerate(sheets, 1):
        with image:
            size = image.size
            jpeg = as_jpeg(image, source_format, args)
            if max(size) > BOOK_IMAGE_PX and image.mode != "1":
                image.thumbnail((BOOK_IMAGE_PX, BOOK_IMAGE_PX), getattr(Image, "Resampling", Image).LANCZOS)
            buffer = io.BytesIO()
            image.save(buffer, **({"format": "JPEG", "quality": args.jpeg_quality} if jpeg else {"format": "PNG"}))
        pictures = [(box, keep(f"{name}-{number}-figure{i}.{picture_kind(data)}", data), labels)
                    for i, (box, data, labels) in enumerate(figures, 1)]
        # The glyphs that made the lines of a table are of no use anymore.
        plain = [dict(table, rows=[[{key: value if key != "lines" else [
            ({part: line[part] for part in line if part != "marks"}, wraps) for line, wraps in value]
            for key, value in cell.items() if key != "first"} for cell in row] for row in table["rows"]]) for table in tables]
        kept.append({"image": keep(f"{name}-{number}.{'jpg' if jpeg else 'png'}", buffer.getvalue()), "size": size,
                     "words": words, "formulas": formulas, "figures": pictures, "tables": plain, "styles": styles})
    write_safely(folder / f"{name}.json", as_json(dict(entry, format=BOOK_FORMAT, sheets=kept)))
    for old in folder.glob(f"{name}-*"):
        if old.name not in files:
            old.unlink()
    return entry, messages, doubtful


def merged_order(known, given):
    """Put the pages given now into the book's order. Those it knows trade places among
    themselves if need be; a new one follows the page it was given after."""
    given_ids = set(map(id, given))
    old = {id(entry) for entry in known} & given_ids
    again = iter([entry for entry in given if id(entry) in old])
    order = [next(again) if id(entry) in old else entry for entry in known]
    before = None
    waiting = []
    for entry in given:
        if id(entry) in old:
            place = next(i for i, other in enumerate(order) if other is entry)
            order[place:place] = waiting
            waiting = []
        elif before is None:
            # Nothing before it yet: ahead of the first page that has a place.
            waiting.append(entry)
            continue
        else:
            order.insert(next(i for i, other in enumerate(order) if other is before) + 1, entry)
        before = entry
    return order + waiting


class Book:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.pages, self.index, self.fixes = (self.folder / name for name in ("pages", "book.json", "fixes"))
        if not self.index.is_file():
            if self.folder.exists() and (not self.folder.is_dir() or any(self.folder.iterdir())):
                raise ValueError(say("Not a book, and not empty: {path}. Give --book a folder of its own.", path=self.folder))
            self.folder.mkdir(exist_ok=True)
        # Two runs would overwrite each other's order. The lock goes when the program ends.
        self.lock = os.open(self.folder, os.O_RDONLY)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(say("Another run is working on this book: {path}", path=self.folder)) from exc
        except OSError:
            pass  # some network folders know no locks
        self.pages.mkdir(exist_ok=True)
        self.fixes.mkdir(exist_ok=True)
        self.entries = []
        if self.index.is_file():
            try:
                content = json.loads(self.index.read_text(encoding="utf-8"))
                self.entries = [entry for entry in content["pages"] if (self.pages / f"{entry['name']}.json").is_file()]
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(say("The book is damaged: {path}", path=self.index)) from exc
            if content.get("format") != BOOK_FORMAT:
                raise ValueError(say("The book comes from another version of paper-exorcist: {path}", path=self.folder))
        # Read, but the run ended before the order was written.
        listed = {entry["name"] for entry in self.entries}
        for path in sorted(self.pages.glob("*.json"), key=natural_key):
            if path.stem not in listed:
                record = self.record(path.stem)
                self.entries.append({key: value for key, value in record.items() if key not in ("sheets", "format")})
        self.save()

    def record(self, name):
        path = self.pages / f"{name}.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            record["sheets"]
            return record
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError(say("The book is damaged: {path}", path=path)) from exc

    def settled(self):
        """The pages that were read. One still to be read is not in; the one it replaces is until then."""
        return [entry if "name" in entry else entry["old"] for entry in self.entries if "name" in entry or entry["old"]]

    def save(self):
        write_safely(self.index, json.dumps({"format": BOOK_FORMAT, "pages": self.settled()}, ensure_ascii=False, indent=1).encode("utf-8"))

    def read(self, pages, args):
        """Read the photos that are new or changed, and put all of them in order."""
        taken, given, photos = set(), [], []
        for path, label in pages:
            file, member = photo_origin(path, label)
            place = next((entry for entry in self.entries if (entry["file"], entry["member"]) == (file, member)), None)
            status = os.stat(path)
            untouched = place and (place["bytes"], place["modified"]) == (status.st_size, status.st_mtime_ns)
            digest = place["sha256"] if untouched else file_digest(path)
            if digest in taken:
                print(say("The same photo twice, used once: {label}", label=label), file=sys.stderr)
                continue
            taken.add(digest)
            # By its content, wherever it lies now.
            entry = next((entry for entry in self.entries if entry["sha256"] == digest), None)
            if entry:
                entry.update(file=file, member=member, bytes=status.st_size, modified=status.st_mtime_ns)
                entry.pop("gone", None)
            given.append(entry)
            photos.append((path, label, file, member))
        # Another picture under the same name takes the place of the old one.
        for i, (_, _, file, member) in enumerate(photos):
            if given[i] is None:
                old = next((entry for entry in self.entries if (entry["file"], entry["member"]) == (file, member)
                            and entry["sha256"] not in taken), None)
                given[i] = {"old": old}
                self.entries = [given[i] if entry is old else entry for entry in self.entries] if old else self.entries
        self.entries = merged_order(self.entries, given)
        self.leave_out(set(map(id, given)), args)
        self.save()
        unread = [i for i, entry in enumerate(given) if "name" not in entry or args.reread]
        known = [entry for i, entry in enumerate(given) if i not in unread]
        if photos:
            print(say("Book: {known} photos read before, {new} to read", known=len(known), new=len(unread)), file=sys.stderr)
        settings = photo_settings(args)
        other = sum(entry["settings"] != settings for entry in known)
        if other:
            print(say("Note: {count} photos were read with other options and stay as they are; "
                      "--reread reads them again.", count=other), file=sys.stderr)
        with contextlib.closing(finished_pages([photos[i][:2] for i in unread], args, keep_page)) as results:
            for place, (entry, *_) in results:
                before = given[unread[place]]
                if before.get("hidden"):
                    entry["hidden"] = True
                self.entries = [entry if other is before else other for other in self.entries]
                self.save()
                old = before.get("old") or before
                if old.get("name", entry["name"]) != entry["name"]:
                    # A better photo of the same page: the corrections still hold.
                    self.correct(entry["name"], self.corrections(old["name"]))
                    self.correct(old["name"], [])
                    self.forget(old["name"])

    def corrections(self, name):
        path = self.fixes / f"{name}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        except ValueError as exc:
            raise ValueError(say("The book is damaged: {path}", path=path)) from exc

    def correct(self, name, fixes):
        if fixes:
            write_safely(self.fixes / f"{name}.json", json.dumps(fixes, ensure_ascii=False, indent=1).encode("utf-8"))
        else:
            (self.fixes / f"{name}.json").unlink(missing_ok=True)

    def forget(self, name):
        for path in [self.pages / f"{name}.json", *self.pages.glob(f"{name}-*")]:
            path.unlink(missing_ok=True)

    def leave_out(self, present, args):
        """Pages whose photo is gone from a folder or ZIP given now leave the document.
        What was read stays, in case the photo comes back."""
        gone = []
        given = [os.path.realpath(Path(name).expanduser()) for name in args.inputs]
        skipped = {os.path.realpath(label) for label in args.skipped}
        for entry in self.entries:
            if id(entry) in present or "name" not in entry or entry.get("gone"):
                continue
            file = entry["file"]
            missing = not os.path.exists(file) and any(
                os.path.dirname(file) == folder or args.recursive and file.startswith(folder + os.sep) for folder in given)
            if missing or entry["member"] and file in given and file not in skipped:
                entry["gone"] = True
                gone.append(os.path.basename(entry["member"] or file))
        if gone:
            print(say("Left out, their photos are gone: {items}", items=", ".join(gone)), file=sys.stderr)

    def sheets(self, args):
        """The sheets for write_output, as they were read."""
        for entry in self.settled():
            if entry.get("gone") or entry.get("hidden"):
                continue
            fixes = self.corrections(entry["name"])
            for number, sheet in enumerate(self.record(entry["name"])["sheets"]):
                size = sheet["size"]
                layout = page_layout(argparse.Namespace(width=size[0], height=size[1]), args)
                words, *found = self.found(sheet)
                yield (self.pages / sheet["image"], size, words, layout, None, found,
                       [fix for fix in fixes if fix["sheet"] == number])

    def found(self, sheet):
        """What was read on a sheet, in the shape page_paragraphs wants."""
        words = [(*word[:5], tuple(word[5])) for word in sheet["words"]]
        figures = [(box, (self.pages / file).read_bytes(), labels) for box, file, labels in sheet["figures"]]
        return words, sheet["formulas"], figures, sheet["tables"], sheet["styles"]
