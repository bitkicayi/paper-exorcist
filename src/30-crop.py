def order_corners(points):
    # Angle ordering avoids duplicate corners from sum/difference ordering at 45°.
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    ordered = points[np.argsort(angles)]
    return np.roll(ordered, -int(np.argmin(ordered.sum(axis=1))), axis=0)


def plausible_quad(points):
    if not cv2.isContourConvex(np.rint(points).astype(np.int32)):
        return False
    sides = np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1)
    if sides.min() < 12:
        return False
    # A shadow often forms a trapezoid with one side half the other side.
    # Avoid extreme warps; uncertain captures can retain the complete image.
    if max(sides[0] / sides[2], sides[2] / sides[0],
           sides[1] / sides[3], sides[3] / sides[1]) > 1.45:
        return False
    for i in range(4):
        u, v = points[i - 1] - points[i], points[(i + 1) % 4] - points[i]
        if abs(float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)))) > 0.65:
            return False
    return True


def text_mask(gray, central=False):
    close = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    binary = ((cv2.subtract(close, gray) > 25)
              & (gray.astype(np.float32) < close.astype(np.float32) * 0.72)).astype(np.uint8)
    if central:
        # Ignore dark tabletop/keyboards in the upper margin when extending a
        # detected paper edge. The full contour check below uses all text.
        top = round(gray.shape[0] * 0.2)
        paper_background = cv2.medianBlur(gray, 31)
        binary[:top] *= (paper_background[:top] > 100).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    allowed = ((stats[:, cv2.CC_STAT_WIDTH] <= 40)
               & (stats[:, cv2.CC_STAT_HEIGHT] >= 3)
               & (stats[:, cv2.CC_STAT_HEIGHT] <= 30)
               & (stats[:, cv2.CC_STAT_AREA] >= 4)
               & (stats[:, cv2.CC_STAT_AREA] <= 500))
    allowed[0] = False
    result = allowed[labels].astype(np.uint8)
    if central:
        result[:, :round(gray.shape[1] * 0.1)] = 0
        result[:, round(gray.shape[1] * 0.9):] = 0
    return result


def text_coverage(points, ink):
    count = int(ink.sum())
    if count < 200:
        return 1.0
    inside = np.zeros(ink.shape, np.uint8)
    cv2.fillConvexPoly(inside, np.rint(points).astype(np.int32), 1)
    return float((inside * ink).sum()) / count


def colored_rim(points, lab, sides_seen=()):
    """Share of pixels just inside a quad's border whose color is not the page's.

    The reference is the brighter half of the quad's own middle, which is paper
    whatever tint the lamp gave it. A desk glowing under an LED strip or a light
    wooden one can be as bright as the page; a candidate whose rim has their
    color swallowed background, and warping it bends the lines Tesseract reads.
    Along the sides whose edge was seen (0 is the top, then clockwise) the shadow
    of the phone may color a corner, but desk would color the side from end to end.
    """
    inside = np.zeros(lab.shape[:2], np.uint8)
    cv2.fillConvexPoly(inside, np.rint(points).astype(np.int32), 1)
    sides = np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1)
    band = max(3, round(float(sides.min()) * 0.06))
    core = cv2.erode(inside, np.ones((2 * band + 1, 2 * band + 1), np.uint8)) > 0
    rim = (inside > 0) & ~core
    size = rim.sum()
    if not size or not core.any():
        return 0.0
    lightness = lab[..., 0][core]
    paper = np.median(lab[..., 1:][core][lightness >= np.median(lightness)], axis=0)
    colored = np.hypot(*(lab[..., 1:] - paper).transpose(2, 0, 1)) > RIM_COLOR_DISTANCE
    for side in sides_seen:
        along = np.zeros(lab.shape[:2], np.uint8)
        start, end = (tuple(int(v) for v in np.rint(points[i % 4])) for i in (side, side + 1))
        cv2.line(along, start, end, 1, 2 * band)
        along = (along > 0) & (inside > 0)
        if along.any() and colored[along].mean() > 0.6:
            return 1.0
        rim &= ~along
    return float(colored[rim].sum() / size)


def detect_border_document(gray, lab, min_area):
    """Recover near-upright large pages whose contour is broken or leaves the photo.

    A page filling the frame shows only some of its edges, among wood grain, cables,
    shadows and its own lines of text. A real edge is a step in brightness or color
    along the whole side, with no text beyond it; a side without one is the photo's.
    """
    h, w = gray.shape
    ink = text_mask(gray, central=True)
    iy, ix = np.nonzero(ink)
    if len(ix) < 200:
        return None
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 30, 100)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, threshold=50,
                            minLineLength=min(h, w) * 0.12, maxLineGap=25)
    if lines is None:
        return None
    # The paper without its print, so that a line of text is no step.
    bare = np.dstack([cv2.morphologyEx(np.uint8(lab[..., 0]), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)),
                      cv2.medianBlur(np.uint8(lab[..., 1]), 15),
                      cv2.medianBlur(np.uint8(lab[..., 2]), 15)]).astype(np.float32)

    def steps(surface, along, across, inward):
        """How much each point looks like the edge of the page: 1 is just enough."""
        outer, inner, deeper = (np.rint(across + reach * inward * EDGE_REACH).astype(int) for reach in (-1, 1, 3))
        last = surface.shape[1] - 1
        valid = (np.minimum(inner, outer) >= 0) & (np.maximum(inner, outer) <= last)
        outer, inner, deeper = (surface[along, place.clip(0, last)] for place in (outer, inner, deeper))
        # The shadow of the phone fades in slowly: what changes as much between two
        # points of the page is no edge.
        change, fading = inner - outer, deeper - inner
        change = np.sign(change) * np.maximum(0, np.abs(change) - 0.7 * np.abs(fading))
        step = np.maximum(change[..., 0] / EDGE_BRIGHTER, np.hypot(change[..., 1], change[..., 2]) / EDGE_TINTED)
        return np.where(valid, step, 0), valid

    selected, clearest = {}, 0
    print_y, print_x = np.nonzero(text_mask(gray))
    for side in ("left", "right", "top", "bottom"):
        upright = side in ("left", "right")
        inward = 1 if side in ("left", "top") else -1
        # Every side is handled as an upright one: `along` runs down it.
        surface = bare if upright else bare.transpose(1, 0, 2)
        length, depth = surface.shape[:2]
        along = np.linspace(length * 0.04, length * 0.96, 100).astype(int)
        ink_along, ink_across = (iy, ix) if upright else (ix, iy)

        def support(a, b):
            step, valid = steps(surface, along, a * along + b, inward)
            outside = (a * ink_along + b - ink_across) * inward
            beyond = float((outside > 0).mean())
            # Shading under the last line of a page can pass for its edge, but no edge
            # runs through letters.
            if (np.abs(outside) < 1.5).sum() > PRINT_ON_EDGE:
                return 0.0
            share = float((step[valid] > 1).mean()) if valid.any() else 0.0
            # An edge that soon leaves the photo has to be clear while it lasts.
            if beyond > 0.004 or valid.sum() < (50 if share < 0.85 else 25):
                return 0.0
            return share

        best = (0.55, None)
        for x1, y1, x2, y2 in lines[:, 0].astype(float):
            start, end = ((y1, x1), (y2, x2)) if upright else ((x1, y1), (x2, y2))
            if abs(end[1] - start[1]) > 0.3 * abs(end[0] - start[0]):
                continue
            a = (end[1] - start[1]) / (end[0] - start[0])
            b = start[1] - a * start[0]
            middle = (a * length / 2 + b) / depth
            if not (middle < 0.35 if inward > 0 else middle > 0.65):
                continue
            share = support(a, b)
            if share > best[0]:
                best = (share, (a, b))
        if best[1] is None:
            continue
        # The segment was a piece of the edge; settle the line on all of it.
        for _ in range(3):
            a, b = best[1]
            offsets = np.arange(-25, 26)
            step = np.stack([steps(surface, along, a * along + b + offset, inward)[0] for offset in offsets])
            strong = step.max(axis=0) > 1
            across = a * along + b + offsets[step.argmax(axis=0)]
            weights = strong.astype(np.float32)
            for _ in range(5):
                if weights.sum() < 2:
                    break
                a, b = np.polyfit(along, across, 1, w=np.sqrt(weights))
                weights = strong / np.maximum(1, np.abs(across - a * along - b))
            share = support(a, b)
            if share < best[0]:
                break
            best = (share, (a, b))
        # The edge of an open book bows. A sliver of margin is a fair price for
        # leaving out what lies beyond, which sends OCR astray; print is not.
        a, b = best[1]
        offsets = np.arange(-15, 16)
        step = np.stack([steps(surface, along, a * along + b + offset, inward)[0] for offset in offsets])
        inside = offsets[step.argmax(axis=0)][step.max(axis=0) > 1] * inward
        shift = float(np.clip(np.percentile(inside, 85), 0, 15)) + 1
        rows, columns = (print_y, print_x) if upright else (print_x, print_y)
        depths = (columns - a * rows - b) * inward
        if ((depths > 3) & (depths < shift + 3)).sum() < 10:
            b += shift * inward
        selected[side] = (a, b)
        clearest = max(clearest, best[0])
    # The text of the page may begin that close to the rim of the photo that the search above
    # took no notice of it. A side with letters just before and just behind it on many rows
    # runs through the first letters of the lines.
    for side, inward in (("left", 1), ("right", -1)):
        if side in selected:
            a, b = selected[side]
            depths = (print_x - a * print_y - b) * inward
            before, behind = (set((print_y[(depths >= low) & (depths < low + 6)] // 4).tolist()) for low in (-6, 0))
            if len(before & behind) > ROWS_CUT:
                del selected[side]
    # One edge will do if it is beyond doubt: the page may leave the photo elsewhere.
    if len(selected) < 2 and clearest < 0.9:
        return None
    defaults = {"left": (0, 0), "right": (0, w - 1), "top": (0, 0), "bottom": (0, h - 1)}
    points = []
    for vertical, horizontal in (("left", "top"), ("right", "top"),
                                  ("right", "bottom"), ("left", "bottom")):
        av, bv = selected.get(vertical, defaults[vertical])
        ah, bh = selected.get(horizontal, defaults[horizontal])
        y = (ah * bv + bh) / (1 - ah * av)
        points.append((av * y + bv, y))
    points = np.asarray(points, dtype=np.float32)
    points[:, 0] = np.clip(points[:, 0], 0, w - 1)
    points[:, 1] = np.clip(points[:, 1], 0, h - 1)
    if (cv2.contourArea(points) < h * w * max(0.4, min_area)
            or not plausible_quad(points) or text_coverage(points, ink) < 0.99):
        return None
    seen = [i for i, side in enumerate(("top", "right", "bottom", "left")) if side in selected]
    if colored_rim(points, lab, seen) > COLORED_RIM_LIMIT:
        return None
    return points


def clear_of_print(points, ink):
    """Move every side that runs through a line of text out to where the text ends."""
    ys, xs = np.nonzero(ink)
    lines = []
    for start, end in zip(points, np.roll(points, -1, axis=0)):
        along = (end - start) / max(1e-6, float(np.linalg.norm(end - start)))
        outward = np.array([along[1], -along[0]])  # the corners go clockwise
        distance = (xs - start[0]) * outward[0] + (ys - start[1]) * outward[1]
        out = next((out for out in range(40) if (np.abs(distance - out) < 1.5).sum() <= PRINT_ON_EDGE), 0)
        lines.append((start + outward * (out + 2 if out else 0), along, out))
    if not any(out for *_, out in lines):
        return points
    result = []
    for (p, u, _), (q, v, _) in zip([lines[-1], *lines], lines):
        cross = u[0] * v[1] - u[1] * v[0]
        result.append(p + u * ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / cross)
    return np.float32(result)


def detect_document(rgb, min_area):
    height, width = rgb.shape[:2]
    scale = min(1.0, 1000.0 / max(height, width))
    size = (max(2, round(width * scale)), max(2, round(height * scale)))
    small = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    raw_gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)
    ink = text_mask(raw_gray)
    gray = cv2.GaussianBlur(raw_gray, (5, 5), 0)
    edges = cv2.Canny(gray, 40, 140)
    kernel = np.ones((5, 5), dtype=np.uint8)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
    _, light = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    light = cv2.morphologyEx(light, cv2.MORPH_CLOSE, kernel)
    candidates = []
    h, w = gray.shape
    for mask in (edges, light, cv2.bitwise_not(light)):
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:40]:
            if cv2.contourArea(contour) < h * w * min_area:
                continue
            perimeter = cv2.arcLength(contour, True)
            for epsilon in (0.015, 0.025, 0.04):
                quad = cv2.approxPolyDP(contour, epsilon * perimeter, True)
                if len(quad) != 4 or not cv2.isContourConvex(quad):
                    continue
                area = cv2.contourArea(quad)
                if area < h * w * min_area:
                    continue
                points = order_corners(quad)
                if not plausible_quad(points) or text_coverage(points, ink) < 0.99:
                    continue
                x, y, rw, rh = cv2.boundingRect(quad)
                border_count = sum((x <= 1, y <= 1, x + rw >= w - 1, y + rh >= h - 1))
                # A frame along most image edges is not evidence of a document.
                if border_count >= 3:
                    continue
                sides = np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1)
                if sides.min() < max(12, min(h, w) * 0.05) or sides.max() / sides.min() > 12:
                    continue
                valid_angles = True
                for i in range(4):
                    u, v = points[i - 1] - points[i], points[(i + 1) % 4] - points[i]
                    cosine = float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)))
                    if abs(cosine) > 0.8:
                        valid_angles = False
                        break
                if not valid_angles:
                    continue
                inside = np.zeros((h, w), dtype=np.uint8)
                cv2.fillConvexPoly(inside, quad.reshape(4, 2), 255)
                inner = cv2.erode(inside, kernel, iterations=2)
                ring = cv2.subtract(cv2.dilate(inside, kernel, iterations=3), inside)
                if not np.any(inner) or not np.any(ring):
                    continue
                contrast = abs(float(np.median(gray[inner > 0])) - float(np.median(gray[ring > 0])))
                if contrast < 12 or colored_rim(points, lab) > COLORED_RIM_LIMIT:
                    continue
                candidates.append((area, points))
                break
    if candidates:
        points = max(candidates, key=lambda candidate: candidate[0])[1]
    else:
        points = detect_border_document(raw_gray, lab, min_area)
        if points is None:
            return None
    points = clear_of_print(points, text_mask(raw_gray, central=True))
    points *= np.array([width / w, height / h], dtype=np.float32)
    points[:, 0] = np.clip(points[:, 0], 0, width - 1)
    points[:, 1] = np.clip(points[:, 1], 0, height - 1)
    return points


def warp_document(rgb, corners):
    tl, tr, br, bl = corners
    width = max(2, round(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))))
    height = max(2, round(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))))
    destination = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    matrix = cv2.getPerspectiveTransform(np.float32(corners), destination)
    warped = cv2.warpPerspective(rgb, matrix, (width, height), flags=cv2.INTER_CUBIC,
                                 borderMode=cv2.BORDER_REPLICATE)
    # Remove the interpolation fringe along detected paper edges. Limit the
    # inset to 1% of the shorter edge, especially for narrow receipts.
    inset = min(max(2, math.ceil(max(width, height) / 700)), min(width, height) // 100)
    if inset:
        warped = warped[inset:-inset, inset:-inset].copy()
    return warped
