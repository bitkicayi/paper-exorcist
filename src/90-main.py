def default_output(inputs):
    if len(inputs) != 1:
        raise ValueError(say("Several inputs need an output PDF path: use -o."))
    # abspath also gives '.' and '..' a real name.
    path = Path(os.path.abspath(Path(inputs[0]).expanduser()))
    name = path.name if path.is_dir() else path.stem
    if not name:
        raise ValueError(say("Could not derive an output name; give one with -o."))
    return f"{name}.pdf"


def in_black(paragraphs):
    for paragraph in paragraphs:
        paragraph["colors"] = []
        for cell in (cell for row in paragraph["table"]["rows"] for cell in row) if "table" in paragraph else ():
            cell["colors"] = [[] for _ in cell["texts"]]
    return paragraphs


def picture_folder(output):
    """Where the pictures of a .md or .tex go."""
    return output.with_name(f"{output.stem}-images")


def formula_directory(args, output):
    """Where the formula models are, or None when they are not needed or not installed."""
    if not args.formulas or output.suffix.lower() == ".pdf" and not args.book:
        return None
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    directory = os.environ.get("PAPER_EXORCIST_FORMULAS") or os.path.join(data, "paper-exorcist", "formulas")
    if not all(os.path.isfile(os.path.join(directory, name)) for name in FORMULA_FILES):
        return None
    # `make install-formulas` keeps the runtime beside the models, so that it
    # cannot upset the packages of anything else. Last in line: ours come first.
    sys.path.append(os.path.join(directory, "python"))
    if importlib.util.find_spec("onnxruntime") is None:
        print(say("Warning: formulas stay plain text without onnxruntime. "
                  "Run `make install-formulas` again."), file=sys.stderr)
        return None
    return directory


def create_output(args):
    files = collect_inputs(args.inputs, args.recursive)
    if args.book:
        args.book = str(Path(args.book).expanduser().absolute())
        # The book may lie among the photos.
        files = [path for path in files if Path(os.path.realpath(args.book)) not in path.resolve().parents]
    output = Path(args.output or (f"{Path(args.book).name}.pdf" if args.book else default_output(args.inputs)))
    output = output.expanduser().absolute()
    args.formulas = formula_directory(args, output)
    # A book can become either, so it keeps all there is to know.
    args.docx = output.suffix.lower() != ".pdf" or bool(args.book)
    args.figures = args.figures and args.docx
    if output.suffix.lower() not in (".pdf", *TEXT_SUFFIXES):
        raise ValueError(say("The output must end in .pdf, .docx, .md or .tex."))
    if output.suffix.lower() != ".pdf" and not args.ocr:
        raise ValueError(say("A {suffix} is made of the recognized text, so it needs OCR: drop --no-ocr.", suffix=output.suffix.lower()))
    if not output.parent.is_dir() and not args.check:
        raise ValueError(say("The output folder does not exist: {path}", path=output.parent))
    if output.is_symlink() and not args.check:
        raise ValueError(say("The output cannot be a symbolic link: {path}", path=output))
    if output.exists() and not args.check and (not args.force or not output.is_file()):
        raise ValueError(say("The output already exists: {path}. Use --force to replace it.", path=output))
    images = picture_folder(output)
    if output.suffix.lower() in (".md", ".tex") and not args.check and images.exists() and (not args.force or not images.is_dir()):
        raise ValueError(say("The output already exists: {path}. Use --force to replace it.", path=images))
    resolved_output = output.resolve()
    for path in files:
        if path.resolve() == resolved_output or (output.exists() and os.path.samefile(path, output)):
            raise ValueError(say("The output cannot be one of the inputs."))
    if args.debug_dir:
        args.debug_dir = str(Path(args.debug_dir).expanduser().absolute())
        Path(args.debug_dir).mkdir(parents=True, exist_ok=True)
    args.skipped, args.doubtful = [], 0
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-zip-") as directory:
        pages = expand_archives(files, Path(directory), args)
        if not args.pillow_heif and args.heif_convert is None and any(
                p.suffix.lower() in HEIF_SUFFIXES for p, _ in pages):
            raise ValueError(say("HEIC/HEIF images need pillow-heif or heif-convert.\n"
                                 "Install: pip install --user pillow-heif (reads newer iPhones too)\n"
                                 "or: sudo apt install libheif-examples"))
        args.total = len(pages)
        if not args.book:
            return write_output(fresh_sheets(pages, args), output, args)
        book = Book(args.book)
        book.read(pages, args)
        if args.check:
            return check_book(book, args)
        hidden = sum(bool(entry.get("hidden")) for entry in book.settled())
        if hidden:
            print(say("{count} photos stay out of the document, as chosen on the check page.", count=hidden), file=sys.stderr)
        return write_output(book.sheets(args), output, args)


def plain_document(kind, pages, output, args):
    """The text of a .md or .tex. Its pictures go to a folder beside it."""
    folder, count = picture_folder(output), itertools.count(1)

    def picture(data):
        folder.mkdir(exist_ok=True)
        name = f"figure{next(count)}.{'jpg' if picture_kind(data) == 'jpeg' else 'png'}"
        write_safely(folder / name, data)
        return f"{folder.name}/{name}"

    if kind == ".md":
        return markdown_document(pages, picture)
    return latex_document(pages, picture, output.stem, args.ocr_lang, args.contents)


def finished_pages(pages, args, work):
    """Say how each page went; yield (its place, what `work` made of it)."""
    total = len(pages)
    # closing() stops the worker pool promptly when a page aborts the run.
    with contextlib.closing(rendered_pages(pages, args, work)) as results:
        for place, ((path, label), outcome) in enumerate(results):
            prefix = f"[{place + 1}/{total}]"
            if isinstance(outcome, Exception):
                if not args.keep_going:
                    raise ValueError(say("Could not process: {label}: {error}", label=label, error=outcome))
                skip_page(label, outcome, args, f"{prefix} ")
                continue
            messages, suspicious = outcome[-2:]
            print(f"{prefix} {label}: {messages[0]}", file=sys.stderr)
            for message in messages[1:]:
                print(f"    {message}", file=sys.stderr)
            args.doubtful += bool(suspicious)
            yield place, outcome


def fresh_sheets(pages, args):
    """The sheets for write_output, straight from the photos."""
    with contextlib.closing(finished_pages(pages, args, render_page)) as results:
        for _, (sheets, source_format, *_) in results:
            for image, words, layout, *found in sheets:
                with image:
                    yield image, image.size, words, layout, source_format, found, []
            # ReportLab's readers sit in reference cycles, each holding a page's raw pixels.
            gc.collect()


def write_output(sheets, output, args):
    """Make the PDF or DOCX of these (image, size, words, layout, source format, rest,
    corrections)."""
    # Build alongside the destination, then publish only the finished file.
    kind = output.suffix.lower()
    fd, temporary = tempfile.mkstemp(prefix=".paper-exorcist-", suffix=output.suffix.lower(),
                                     dir=output.parent)
    os.close(fd)
    # mkstemp creates 0600; give the result the permissions a normal file would get.
    umask = os.umask(0)
    os.umask(umask)
    # FAT/exFAT and some network mounts refuse chmod; the mount decides there.
    with contextlib.suppress(OSError):
        os.chmod(temporary, 0o666 & ~umask)
    drawn = 0
    try:
        if kind != ".pdf":
            texts = []
        else:
            pdf = canvas.Canvas(temporary, pagesize=A4, pageCompression=1)
            pdf.setTitle(output.stem)
            pdf.setCreator(f"paper-exorcist {VERSION}")
        with contextlib.closing(sheets):
            homeless, level = 0, -1
            for image, size, words, layout, source_format, found, fixes in sheets:
                paragraphs, lost = corrected(spelled(page_paragraphs(words, size, *found), args.ocr_lang), fixes) if words or fixes else ([], [])
                homeless += len(lost)
                if fixes and kind == ".pdf":
                    words = corrected_words(words, found[0], paragraphs)
                paragraphs = without_removed(paragraphs)
                if kind != ".pdf":
                    texts.append(paragraphs if args.colors else in_black(paragraphs))
                else:
                    level = add_bookmarks(pdf, paragraphs, layout, drawn, level)
                    draw_page(pdf, image, spelled_words(plain_words(words, found[0]), args.ocr_lang), layout, source_format, args)
                drawn += 1
        if homeless:
            print(say("Warning: {count} corrections fit nowhere anymore; the text around them was read differently.",
                      count=homeless), file=sys.stderr)
        if not drawn:
            raise ValueError(say("No page could be processed; nothing was written."))
        if kind != ".pdf":
            texts = joined_pages(texts, whole=kind != ".docx")
        if kind in (".md", ".tex"):
            Path(temporary).write_text(plain_document(kind, texts, output, args), encoding="utf-8")
        elif kind == ".docx":
            Path(temporary).write_bytes(docx_bytes(texts, output.stem, args.ocr_lang, args.contents))
        if kind != ".pdf":
            if args.contents and not any(paragraph["heading"] for paragraphs in texts for paragraph in paragraphs):
                print(say("No headings found, so there is no table of contents."), file=sys.stderr)
        else:
            pdf.save()
        if args.force:
            os.replace(temporary, output)
        else:
            # Hard-link is atomic and refuses an output created during processing.
            try:
                os.link(temporary, output)
            except FileExistsError as exc:
                raise ValueError(say("Output appeared while working: {path}", path=output)) from exc
            except OSError:
                # FAT/exFAT USB sticks have no hard links: reserve the name, then replace.
                try:
                    os.close(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
                except FileExistsError as exc:
                    raise ValueError(say("Output appeared while working: {path}", path=output)) from exc
                os.replace(temporary, output)
        print(say("Done: {path} ({count} page)" if drawn == 1 else "Done: {path} ({count} pages)",
                  path=output, count=drawn))
        if args.doubtful:
            # The right-click menu repeats this line in its notification.
            print(say("Warning: {count} of {total} photos look too small or blurry for good OCR; "
                      "the warnings above say why.", count=args.doubtful, total=args.total), file=sys.stderr)
        if args.skipped:
            print(say("Warning: {count} items skipped: {items}",
                      count=len(args.skipped), items=", ".join(args.skipped)), file=sys.stderr)
            return EXIT_PARTIAL
        return 0
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def interrupt(signum, frame):
    raise KeyboardInterrupt


def main():
    # A closed progress window or a plain `kill` cleans up exactly like Ctrl-C.
    signal.signal(signal.SIGTERM, interrupt)
    args = arguments()
    try:
        load_dependencies()
        prepare_tools(args)
        return create_output(args)
    except KeyboardInterrupt:
        print(say("\nCancelled."), file=sys.stderr)
        if args.book:
            print(say("The pages read so far are safe in {path}; the same command goes on from there.",
                      path=args.book), file=sys.stderr)
        return 130
    except Exception as exc:
        print(say("Error: {error}", error=exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
