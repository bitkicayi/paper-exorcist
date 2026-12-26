def debug_name(index, label):
    stem = re.sub(r"[^\w.-]+", "_", Path(label.split("!")[-1]).stem).strip("._")[:60]
    return f"{index + 1:04d}-{stem or 'page'}"


def save_debug(index, label, rgb, corners, note, images, args):
    directory = Path(args.debug_dir)
    name = debug_name(index, label)
    scale = min(1.0, 1600 / max(rgb.shape[:2]))
    preview = rgb.copy() if scale == 1 else cv2.resize(
        rgb, (max(2, round(rgb.shape[1] * scale)), max(2, round(rgb.shape[0] * scale))),
        interpolation=cv2.INTER_AREA)
    thickness = max(2, round(max(preview.shape[:2]) / 300))
    if corners is not None:
        points = np.rint(corners * scale).astype(np.int32)
        cv2.polylines(preview, [points], True, (0, 220, 0), thickness)
        for point in points:
            cv2.circle(preview, (int(point[0]), int(point[1])), thickness * 3, (230, 0, 0), -1)
    if note:
        cv2.putText(preview, note, (20, 20 + 20 * thickness), cv2.FONT_HERSHEY_SIMPLEX,
                    thickness / 2, (230, 0, 0), thickness)
    Image.fromarray(preview).save(directory / f"{name}-detect.jpg", quality=85)
    for number, image in enumerate(images, 1):
        page = image.convert("L") if image.mode == "1" else image
        page.save(directory / (f"{name}-page.jpg" if len(images) == 1 else f"{name}-page-{number}.jpg"), quality=85)
    return directory / f"{name}-detect.jpg"


def process_page(index, path, label, args, messages):
    if path.suffix.lower() in HEIF_SUFFIXES:
        rgb = read_heif(path, label, args, messages)
    else:
        rgb = read_rgb(path, label)
    source = rgb
    original_h, original_w = rgb.shape[:2]
    status = say("full image")
    corners, note = None, "auto crop off"
    if args.crop:
        x, y, width, height = args.crop
        if x + width > original_w or y + height > original_h:
            raise ValueError(say("The crop goes past the image: {label} ({width}x{height})",
                                 label=label, width=original_w, height=original_h))
        rgb = rgb[y:y + height, x:x + width].copy()
        corners = np.float32([[x, y], [x + width, y], [x + width, y + height], [x, y + height]])
        status, note = say("cropped by hand"), None
    elif not args.no_auto_crop:
        corners = detect_document(rgb, args.min_area)
        if corners is None:
            message = say("Document border not found")
            if args.strict:
                raise ValueError(message)
            messages.append(say("Warning: {message}; using the full image.", message=message))
            note = "no document found"
        else:
            rgb = warp_document(rgb, corners)
            status, note = say("document cropped / perspective fixed"), None
            if args.debug_dir:
                x, y = (int(v) for v in np.floor(corners.min(axis=0)))
                right, bottom = (int(v) for v in np.ceil(corners.max(axis=0)))
                messages.append(say("Corners: {corners}; --crop suggestion: {crop}",
                                    corners=", ".join(f"{px:.0f},{py:.0f}" for px, py in corners),
                                    crop=f"{x},{y},{right - x},{bottom - y}"))
    if args.rotate == "auto":
        rotate, confidence = detect_rotation(rgb, args)
        if confidence is None:
            messages.append(say("Orientation: too little text, left as it was."))
        elif rotate and confidence < 1.5:
            messages.append(say("Orientation: {angle}° suggested but confidence is low ({confidence:.1f}); "
                                "not rotated.", angle=rotate, confidence=confidence))
            rotate = 0
        elif rotate:
            messages.append(say("Orientation: rotated {angle}° (confidence {confidence:.1f}).",
                                angle=rotate, confidence=confidence))
    else:
        rotate = int(args.rotate)
    if rotate:
        rgb = np.ascontiguousarray(np.rot90(rgb, -(rotate // 90)))
    quality = photo_quality(rgb, original_w * original_h / 1e6)
    messages.extend(message for _, message in quality)
    halves = [rgb]
    if args.split:
        gutter = find_gutter(rgb)
        if gutter is None:
            messages.append(say("Warning: no gutter found for --split; kept as one page."))
        else:
            halves = [rgb[:, :gutter].copy(), rgb[:, gutter:].copy()]
            status += "; " + say("split at the gutter")
    if args.dewarp:
        flattened = [flatten_page(half) for half in halves]
        halves = [half for half, _ in flattened]
        strongest = max(strength for _, strength in flattened)
        if strongest:
            messages.append(say("Curved lines straightened (up to {bend:.1f} letter heights).", bend=strongest))
        widened = [widen_ends(half, letter_height(cv2.cvtColor(half, cv2.COLOR_RGB2GRAY)) or 0) for half in halves]
        halves = [half for half, _ in widened]
        narrowest = min(share for _, share in widened)
        if narrowest < 1:
            messages.append(say("Letters squeezed beside the fold widened (down to {share:.0%} of their width).", share=narrowest))
    images = [finish_page(half, args) for half in halves]
    if args.debug_dir:
        messages.append(say("Debug: {path}", path=save_debug(index, label, source, corners, note, images, args)))
    sizes = " + ".join(f"{image.width}x{image.height}" for image in images)
    messages.insert(0, f"{original_w}x{original_h} -> {sizes}; {status}")
    return images, [kind for kind, _ in quality]


def finish_page(rgb, args):
    """The visible page in the chosen --mode."""
    if args.mode in ("gray", "bw", "scan"):
        gray = scan_image(rgb) if args.mode == "scan" else cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        if args.mode == "bw":
            # For tiny crops use Otsu; adaptive threshold needs a meaningful window.
            block = min(41, min(gray.shape) if min(gray.shape) % 2 else min(gray.shape) - 1)
            if block < 3:
                _, gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            else:
                gray = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                             cv2.THRESH_BINARY, block, 12)
        image = Image.fromarray(gray)
        if args.mode == "bw":
            image = image.convert("1", dither=Image.NONE)
        return image
    return Image.fromarray(rgb)
