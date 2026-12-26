def natural_key(path):
    path = Path(str(path))
    # Sort the stem first so 'capture.jpeg' precedes 'capture (1).jpeg'.
    # Including the dot/extension in the text key reverses WhatsApp's sequence.
    stem = str(path.with_suffix(""))
    return tuple((1, int(part)) if part.isdigit() else (0, part.casefold())
                 for part in re.split(r"(\d+)", stem)) + ((2, path.suffix.casefold()),)


def collect_inputs(inputs, recursive):
    files, seen = [], set()
    supported = PAGE_SUFFIXES | {".zip"}
    for name in inputs:
        path = Path(name).expanduser()
        if path.is_dir():
            iterator = path.rglob("*") if recursive else path.iterdir()
            candidates = sorted(
                (p for p in iterator if p.is_file() and p.suffix.lower() in supported),
                key=natural_key,
            )
            if not candidates:
                raise ValueError(say("No supported images or ZIPs in the folder: {path}", path=path))
        elif path.is_file() and path.suffix.lower() in supported:
            candidates = [path]
        else:
            raise ValueError(say("No supported image, ZIP or folder: {path}", path=path))
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(candidate)
    return files


def skip_page(label, reason, args, prefix=""):
    print(say("{prefix}Skipped: {label}: {reason}", prefix=prefix, label=label, reason=reason), file=sys.stderr)
    args.skipped.append(label)


def expand_archives(files, directory, args):
    pages = []
    total_size, total_files = 0, 0
    limit = args.zip_max_mb * 1024 * 1024
    for path in files:
        if path.suffix.lower() != ".zip":
            pages.append((path, str(path)))
            continue
        try:
            with zipfile.ZipFile(path) as archive:
                members = []
                for info in archive.infolist():
                    normalized = info.filename.replace("\\", "/")
                    parts = normalized.split("/")
                    suffix = Path(parts[-1]).suffix.lower()
                    if (not info.is_dir() and suffix in PAGE_SUFFIXES
                            and "__MACOSX" not in parts and not parts[-1].startswith("._")):
                        members.append(info)
                members.sort(key=lambda info: natural_key(info.filename.replace("\\", "/")))
                if not members:
                    raise ValueError(say("No supported images in the archive."))
                if total_files + len(members) > args.zip_max_files:
                    raise ArchiveLimitError(say("Too many images in ZIPs; raise the limit with --zip-max-files."))
                if total_size + sum(info.file_size for info in members) > limit:
                    raise ArchiveLimitError(say("Unpacked ZIP size limit exceeded; raise it with --zip-max-mb."))
                for info in members:
                    total_files += 1
                    suffix = Path(info.filename.replace("\\", "/")).suffix.lower()
                    # Never use archive paths on disk: even ../ or absolute member
                    # names become generated flat filenames inside a private temp dir.
                    destination = directory / f"{total_files:06d}{suffix}"
                    label = f"{path}!{info.filename}"
                    try:
                        if info.flag_bits & 1:
                            raise ValueError(say("Encrypted ZIP images are not supported."))
                        with archive.open(info) as source, destination.open("xb") as target:
                            while True:
                                chunk = source.read(1024 * 1024)
                                if not chunk:
                                    break
                                total_size += len(chunk)
                                if total_size > limit:
                                    raise ArchiveLimitError(say("Unpacked ZIP size limit exceeded (--zip-max-mb)."))
                                target.write(chunk)
                    except ArchiveLimitError:
                        raise
                    except Exception as exc:
                        if not args.keep_going:
                            raise ValueError(f"{info.filename}: {exc}") from exc
                        destination.unlink(missing_ok=True)
                        skip_page(label, exc, args)
                        continue
                    pages.append((destination, label))
        except ArchiveLimitError as exc:
            raise ValueError(say("Could not open ZIP: {path}: {error}", path=path, error=exc)) from exc
        except Exception as exc:
            if not args.keep_going:
                raise ValueError(say("Could not open ZIP: {path}: {error}", path=path, error=exc)) from exc
            skip_page(str(path), exc, args)
    return pages


def read_rgb(path, label=None):
    label = str(path) if label is None else label
    # Pillow handles Unicode paths, palette images and alpha safely.
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(path) as source:
            expected = IMAGE_FORMATS.get(path.suffix.lower())
            # An iPhone hides a second picture behind an HDR photo, a map of what shines.
            # Pillow calls the pair an MPO; the first one is the photo.
            several = source.format == "MPO" and expected == "JPEG"
            if source.format != expected and not several:
                raise ValueError(say("Content is not {format}: {label}", format=expected, label=label))
            if getattr(source, "n_frames", 1) > 1 and not several:
                raise ValueError(say("Animated or multi-page images are not supported: {label}", label=label))
            if min(source.size) < 2:
                raise ValueError(say("The image must be at least 2 x 2 pixels: {label}", label=label))
            is_tiff = source.format == "TIFF"
            source.load()
            # Pillow's TIFF decoder applies orientation while loading. Calling
            # getexif/exif_transpose afterwards both risks a double rotation and
            # accesses a closed TIFF stream on Ubuntu 22.04's Pillow 9.0.1.
            if not is_tiff:
                source = ImageOps.exif_transpose(source)
            if source.mode in ("RGBA", "LA", "PA") or "transparency" in source.info:
                source = source.convert("RGBA")
                background = Image.new("RGBA", source.size, (255, 255, 255, 255))
                rgb_image = Image.alpha_composite(background, source).convert("RGB")
            else:
                # Photos rarely have alpha; compositing them only costs time.
                rgb_image = source.convert("RGB")
            # Avoid Pillow 9's obsolete __array__ protocol with NumPy 2, which
            # users may have installed alongside the Ubuntu system packages.
            return np.frombuffer(rgb_image.tobytes(), dtype=np.uint8).reshape(
                rgb_image.height, rgb_image.width, 3
            ).copy()


def read_heif(path, label, args, messages):
    if args.pillow_heif:
        return read_heif_library(path, label, messages)
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-heif-") as directory:
        try:
            result = subprocess.run([args.heif_convert, str(path), str(Path(directory) / "page.png")],
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=args.ocr_timeout)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(say("HEIC conversion timed out.")) from exc
        if result.returncode:
            # Ubuntu 22.04's libheif 1.12 refuses photos from newer iPhones
            # ("Too many auxiliary image references"); pillow-heif brings its own.
            raise ValueError(say("Could not convert HEIC: {error}\n"
                                 "Photos from newer iPhones need a newer decoder: pip install --user pillow-heif",
                                 error=(result.stderr or result.stdout).strip()))
        # heif-convert also writes auxiliary images such as page-depth.png for
        # portrait photos; only top-level images (page.png, page-N.png) are pages.
        images = sorted((p for p in Path(directory).iterdir()
                         if re.fullmatch(r"page(?:-\d+)?\.png", p.name)), key=natural_key)
        if not images:
            raise ValueError(say("The HEIC converter produced no image."))
        if len(images) > 1:
            messages.append(say("Warning: the HEIC holds {count} images; only the first is used.", count=len(images)))
        return read_rgb(images[0], label)


def read_heif_library(path, label, messages):
    import pillow_heif
    try:
        heif = pillow_heif.open_heif(path, convert_hdr_to_8bit=True)
        count = len(heif)
        # The primary image; depth maps and gain maps stay behind.
        image = heif.to_pillow()
        image.load()
    except Exception as exc:
        raise ValueError(say("Could not convert HEIC: {error}", error=str(exc) or type(exc).__name__)) from None
    if count > 1:
        messages.append(say("Warning: the HEIC holds {count} images; only the first is used.", count=count))
    if min(image.size) < 2:
        raise ValueError(say("The image must be at least 2 x 2 pixels: {label}", label=label))
    # libheif has already turned the picture upright; the EXIF orientation is
    # not applied a second time.
    rgb_image = image.convert("RGB")
    return np.frombuffer(rgb_image.tobytes(), dtype=np.uint8).reshape(rgb_image.height, rgb_image.width, 3).copy()
