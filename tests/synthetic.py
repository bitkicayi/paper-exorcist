"""Fake phone photos of paper, so the repository needs no binary fixtures."""
import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def make_page(lines, size=(1240, 1754), font_size=34):
    page = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(FONT, font_size)
    for i, line in enumerate(lines):
        draw.text((90, 100 + i * round(font_size * 1.5)), line, fill="black", font=font)
    return page


def make_figure_page(path):
    """A Venn diagram, a portrait, a ruled table and a framed paragraph amid prose."""
    prose = ["The union of two sets holds every element of either one,", "and the intersection holds what both of them share."]
    page = make_page(prose + [""] * 8 + ["FIGURE 1 Two sets."] + prose + [""] * 6 + prose + [""] + prose + [""] + prose)
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(FONT, 34)
    draw.rectangle((140, 230, 600, 580), outline="black", width=4)
    draw.ellipse((170, 290, 420, 540), outline="black", width=4)
    draw.ellipse((320, 290, 570, 540), outline="black", width=4)
    for x, y, label in ((155, 236, "U"), (230, 395, "A"), (480, 395, "B")):
        draw.text((x, y), label, fill="black", font=font)
    y, x = np.mgrid[:340, :280]
    shades = 130 + 40 * np.sin(x / 50) * np.cos(y / 60)
    shades[((x - 140) / 70) ** 2 + ((y - 130) / 90) ** 2 < 1] = 210
    shades[((x - 140) / 130) ** 2 + ((y - 340) / 110) ** 2 < 1] = 50
    page.paste(Image.fromarray(shades.astype(np.uint8)), (780, 235))
    for i, row in enumerate((("cat", "dog"), ("red", "blue"), ("one", "two"))):
        for left, word in zip((300, 700), row):
            draw.text((left, 795 + i * 70), word, fill="black", font=font)
    for i in range(4):
        draw.line((200, 780 + i * 70, 1000, 780 + i * 70), fill="black", width=3)
    for left in (200, 600, 1000):
        draw.line((left, 780, left, 990), fill="black", width=3)
    # Around the second prose pair from the bottom: a definition in a box.
    top = 100 + 22 * 51
    draw.rectangle((70, top - 22, 1150, top + 112), outline="black", width=4)
    page.save(path)
    return path


def make_table_page(path):
    """A table with a title across it, rows without rules, and one with wrapped and merged cells."""
    page = make_page(["The tables below hold what was counted last year by hand,", "and nobody has checked any of the numbers since."])
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(FONT, 30)

    def write(x, y, text):
        draw.text((x, y), text, fill="black", font=font)

    def rule(*ends):
        draw.line(ends, fill="black", width=3)

    write(320, 258, "TABLE 1 Harbor traffic")
    rows = [("Port", "Ships", "Cranes"), ("Bergen", "4811", "12"), ("Cadiz", "9.5", "7"), ("Genoa", "307", "25"),
            ("Izmir", "6240", "31")]
    for i, row in enumerate(rows):
        for right, word in zip((None, 780, 980), row):
            write(320 if right is None else right - 20 - draw.textlength(word, font=font), 310 + i * 48 + 12 * (i > 0), word)
    for y in (250, 302, 356, 560):
        rule(300, y, 980, y)
    for x in (300, 980):
        rule(x, 250, x, 560)
    for x in (560, 780):
        rule(x, 302, x, 560)

    cells = [("Kind", "What it means"), ("Fruit", "Whatever grows on trees and falls down"), ("", "Also berries"),
             ("Stone", "Everything else")]
    for i, (kind, meaning) in enumerate(cells):
        top = 700 + 100 * i
        write(170, top + 12, kind)
        write(420, top + 8, meaning)
        if i == 1:
            write(420, top + 50, "when nobody is looking")
        rule(400 if i == 2 else 150, top, 1090, top)
    rule(150, 1100, 1090, 1100)
    for x in (150, 400, 1090):
        rule(x, 700, x, 1100)
    page.save(path)
    return path


def make_exam_page(path):
    """Questions in two columns with a dashed rule between them; ——— is a drawn blank."""
    page = Image.new("RGB", (1300, 1700), "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(FONT, 26)
    questions = [
        (["1. The badger ——— its hat in", "the river, and nobody ———", "to look for it."], ["A) has lost / wanted", "B) loses / was wanting", "C) lost / has wanted"]),
        (["2. Every heron ——— for the", "ferry that ——— an hour", "ago."], ["A) waits / left", "B) waited / leaves", "C) wait / is leaving"]),
        (["3. The ghost ——— the piano", "while we ——— our soup."], ["A) played / were eating", "B) plays / had eaten", "C) is playing / ate"]),
        (["4. No letter ——— since the", "postman ——— a duck."], ["A) has arrived / became", "B) arrives / becomes", "C) arrived / had become"])]
    for number, (stem, options) in enumerate(questions):
        left, y = 90 + 610 * (number // 2), 150 + 720 * (number % 2)
        for line in [*stem, "", *options]:
            x = left
            for word in line.split():
                if word == "———":
                    draw.line((x, y + 18, x + 84, y + 18), fill="black", width=3)
                    x += 84
                else:
                    draw.text((x, y), word, font=font, fill="black")
                    x += draw.textlength(word, font=font)
                x += 12
            y += 46
    for y in range(130, 1500, 16):
        draw.line((650, y, 650, y + 8), fill=(120, 120, 120), width=2)
    page.save(path)
    return path


def make_open_table_page(path):
    """Two tables without rules between their columns, and contents that look like a third."""
    prose = ["The numbers below were counted by hand last winter, and", "nobody has asked for them ever since the snow melted."]
    page = make_page(prose + [""] * 7 + prose + [""] * 15 + prose)
    draw = ImageDraw.Draw(page)
    font, bold = ImageFont.truetype(FONT, 28), ImageFont.truetype(FONT.replace(".ttf", "-Bold.ttf"), 28)

    def write(x, y, text, font=font, right=False):
        draw.text((x - (draw.textlength(text, font=font) if right else 0), y), text, font=font, fill="black")

    # Rules above, below and under the header; 'Weight' stands over two columns.
    top = 230
    for y, width in ((top, 4), (top + 46, 2), (top + 92, 2), (top + 270, 4)):
        draw.line((200, y, 1000, y), fill="black", width=width)
    write(792, top + 6, "Weight", bold)
    for row, texts in enumerate((("Animal", "Count", "Least", "Most"), ("Heron", "4811", "12", "318"), ("Badger", "95", "7", "204"),
                                 ("Weasel", "307", "25", "96"), ("Marten", "62", "31", "35"))):
        y = top + 52 + row * 42 + 6 * bool(row)
        write(220, y, texts[0], font if row else bold)
        for x, text in zip((600, 780, 980), texts[1:]):
            write(x, y, text, font if row else bold, right=True)
    # Bold heads over two columns, a line that wraps, no rule at all.
    y = 720
    for step, reason in (("Step", ["Reason"]), ("First", ["Given in the text above, together with", "all of its parts"]),
                         ("Second", ["Follows from the first"]), ("Third", ["Nobody remembers"])):
        head = bold if step == "Step" else font
        write(200, y, step, head)
        for line in reason:
            write(480, y, line, head)
            y += 42
    y = 1080
    for number, title, count in (("1.1", "Counting herons", "3"), ("1.2", "Counting badgers", "18"), ("1.3", "Weasels at night", "27"),
                                 ("1.4", "Martens", "41"), ("1.5", "What it was good for", "58")):
        write(160, y, number)
        write(260, y, title)
        write(1080, y, count, right=True)
        y += 48
    page.save(path)
    return path


def make_styled_page(path):
    """Prose with bold and slanted words; segments are (style, text)."""
    prose = [[("", "The quick brown fox jumps over the lazy dog and keeps")], [("", "running until the evening comes and the hills turn dark.")]]
    lines = prose + [[]] + [[("b", "Counting without fingers")]] + [[]] + prose + [
        [("", "Readers of the "), ("i", "Handbook of Patient Counting"), ("", " know that every")],
        [("", "number has a "), ("b", "successor"), ("", " and that very few of them have")],
        [("", "ever seen the last one, however long they stay awake.")]] + [[]] + prose
    page = Image.new("RGB", (1240, 1000), "white")
    for i, line in enumerate(lines):
        left = 90
        for style, text in line:
            font = ImageFont.truetype(FONT.replace(".ttf", "-Bold.ttf") if style == "b" else FONT, 34)
            width = round(ImageDraw.Draw(page).textlength(text, font=font))
            piece = Image.new("RGB", (width + 24, 60), "white")
            ImageDraw.Draw(piece).text((8, 8), text, fill="black", font=font)
            if style == "i":
                # Slanted by hand: the oblique fonts are not installed everywhere.
                piece = piece.transform(piece.size, Image.AFFINE, (1, 0.22, -8, 0, 1, 0), Image.BICUBIC, fillcolor="white")
            page.paste(ImageChops.darker(page.crop((left, 80 + i * 56, left + piece.width, 140 + i * 56)), piece), (left, 80 + i * 56))
            left += width
    page.save(path)
    return path


def make_lit_desk_photo(path, lines, desk=(255, 100, 255), quality=90):
    """A page with a strip of desk right above it, as bright as the paper.

    In grayscale the two merge into one tall rectangle; only color tells the
    desk (magenta under an LED strip by default, or light wood) from the page.
    """
    page = np.asarray(make_page(lines, font_size=40)).astype(np.float32) * 0.65
    h, w = page.shape[:2]
    photo = np.full((2400, 1900, 3), (30, 24, 34), np.float32)
    top, left = 600, 330
    photo[top - 380:top, left:left + w] = desk
    photo[top:top + h, left:left + w] = page
    Image.fromarray(photo.astype(np.uint8)).save(path, quality=quality)
    return path


def make_spread_photo(path, left_lines, right_lines, quality=90):
    """An open book: two pages side by side, a shadowed gutter, a slight tilt."""
    spread = np.hstack([np.asarray(make_page(left_lines)), np.asarray(make_page(right_lines))]).astype(np.float32)
    h, w = spread.shape[:2]
    # The fold darkens the paper towards the middle, like a real binding does.
    fold = 1 - 0.45 * np.exp(-((np.arange(w) - w / 2) / (w * 0.025)) ** 2)
    spread = (spread * fold[None, :, None]).astype(np.uint8)
    table = np.full((2400, 3200, 3), (60, 45, 35), np.uint8)
    source = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    target = np.float32([[180, 300], [3020, 260], [3060, 2150], [140, 2190]])
    matrix = cv2.getPerspectiveTransform(source, target)
    warped = cv2.warpPerspective(spread, matrix, (3200, 2400))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), matrix, (3200, 2400))
    table[mask > 0] = warped[mask > 0]
    Image.fromarray(table).save(path, quality=quality)
    return path


def make_photo(path, lines, rotate=0, quality=90):
    """A tilted page on a dark table with a shadow falling from the left."""
    page = np.asarray(make_page(lines))
    h, w = page.shape[:2]
    table = np.full((2400, 1900, 3), (60, 45, 35), np.uint8)
    source = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    target = np.float32([[300, 250], [1550, 330], [1650, 2150], [200, 2050]])
    matrix = cv2.getPerspectiveTransform(source, target)
    warped = cv2.warpPerspective(page, matrix, (1900, 2400))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), matrix, (1900, 2400))
    table[mask > 0] = warped[mask > 0]
    shade = np.tile(np.linspace(0.55, 1, 1900), (2400, 1))[..., None]
    photo = Image.fromarray((table * shade).astype(np.uint8))
    if rotate:
        # Pillow rotates counter-clockwise; this mimics a phone held sideways.
        photo = photo.rotate(-rotate, expand=True)
    photo.save(path, quality=quality)
    return path


def make_colored_photo(path):
    """Print in black, blue and red under a yellow lamp that fades towards the right."""
    page = make_page([], size=(1240, 900))
    draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 34)
    black, blue, red = (20, 20, 20), (50, 70, 165), (180, 40, 35)
    for i, line in enumerate(([(blue, "EXAMPLE 7"), (black, "Show that the lazy dog sleeps until the")], [(black, "evening comes and nobody wakes it before the")],
                              [(black, "next morning.")], [], [(blue, "Solution:"), (black, "The dog is lazy, and it has"), (red, "never"), (black, "been seen")],
                              [(black, "awake by anyone who was asked about it so far.")])):
        x = 90
        for color, text in line:
            draw.text((x, 120 + 60 * i), text, fill=color, font=font)
            x += draw.textlength(text + " ", font=font)
    light = np.linspace(1.0, 0.7, page.width)[None, :, None] * (0.98, 0.93, 0.78)
    photo = cv2.GaussianBlur(np.asarray(page).astype(np.float32) * light, (0, 0), 0.8)
    photo += np.random.default_rng(4).normal(0, 3, photo.shape)
    Image.fromarray(photo.clip(0, 255).astype(np.uint8)).save(path)
    return path


def make_logic_page(path, hand=False):
    """A frame with a truth table on the left and a Karnaugh map on the right, prose around it,
    and maybe a finger that holds the page."""
    size = (1240, 1300)
    page = make_page(["The table on the left and the map on the right show", "the same function, hem 0 hem 1 olabilir, and nothing else."], size=size)
    draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 30)
    draw.rectangle((150, 260, 1090, 860), outline="black", width=2)
    draw.line((620, 260, 620, 860), fill="black", width=2)
    left, top, wide, tall = 200, 330, 90, 52
    for i in range(10):
        draw.line((left, top + i * tall, left + 4 * wide, top + i * tall), fill="black", width=2)
    for i in range(5):
        draw.line((left + i * wide, top, left + i * wide, top + 9 * tall), fill="black", width=2)
    rows = ["xyzf"] + [f"{i:03b}{int(i in (1, 3, 7))}" for i in range(8)]
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            draw.text((left + j * wide + 36, top + i * tall + 8), text, fill="black", font=font)
    x, y, cell = 760, 420, 70
    draw.line((x - 60, y - 60, x, y), fill="black", width=2)
    for i in range(3):
        draw.line((x - 60, y + i * cell, x + 4 * cell, y + i * cell), fill="black", width=2)
    for i in range(5):
        draw.line((x + i * cell, y - 60, x + i * cell, y + 2 * cell), fill="black", width=2)
    for j, text in enumerate(("00", "01", "11", "10")):
        draw.text((x + j * cell + 16, y - 46), text, fill="black", font=font)
    for i, row in enumerate(("0110", "0010")):
        draw.text((x - 34, y + i * cell + 16), str(i), fill="black", font=font)
        for j, text in enumerate(row):
            draw.text((x + j * cell + 26, y + i * cell + 16), text, fill="black", font=font)
    draw.rounded_rectangle((x + cell + 8, y + 8, x + 3 * cell - 8, y + cell - 8), 20, outline="black", width=4)
    for i, line in enumerate(("Below the frame the prose goes on, and every word", "of it has to be there in the end.")):
        draw.text((90, 920 + 51 * i), line, fill="black", font=ImageFont.truetype(FONT, 34))
    if hand:
        draw.ellipse((-160, 1020, 70, 1240), fill=(196, 138, 112), outline=(120, 70, 55), width=4)
        for i in range(4):
            draw.arc((-150, 1060 + 30 * i, 50, 1120 + 30 * i), 200, 340, fill=(130, 80, 62), width=4)
    photo = cv2.GaussianBlur(np.asarray(page).astype(np.float32) * 0.9, (0, 0), 0.8)
    photo += np.random.default_rng(5).normal(0, 2, photo.shape)
    Image.fromarray(photo.clip(0, 255).astype(np.uint8)).save(path)
    return path


def make_shaded_page(lines):
    """A page that fills the photo but for some desk at the top, and gets darker right
    behind its last line of text. Returns the photo and the bottom of that line."""
    page = np.asarray(make_page(lines, size=(1200, 1600), font_size=36)).astype(np.float32)
    bottom = int(np.nonzero(page.min(axis=(1, 2)) < 128)[0].max())
    shade = np.interp(np.arange(1600), (0, bottom - 30, bottom - 10, 1600), (0.72, 0.70, 0.52, 0.44))
    page *= shade[:, None, None]
    page[:40] = (24, 22, 26)
    page = cv2.GaussianBlur(page, (0, 0), 1.2) + np.random.default_rng(2).normal(0, 2, page.shape)
    return page.clip(0, 255).astype(np.uint8), bottom


def make_overflowing_photo(path, lines):
    """A page that leaves the photo at the top and the left, on a wooden desk seen at
    the right and dark clothes at the bottom, with the phone's bluish shadow in the corner."""
    page = np.asarray(make_page(lines, size=(1300, 1700), font_size=34)).astype(np.float32) * (0.82, 0.8, 0.74)
    h, w = page.shape[:2]
    photo = np.zeros((1800, 1400, 3), np.float32)
    grain = np.random.default_rng(1).normal(0, 9, (1800, 1)) * np.ones((1, 1400))
    photo[:] = np.dstack([grain + level for level in (205, 178, 132)])
    photo[1650:] = (38, 36, 42)
    photo[:h, :w] = page
    y, x = np.mgrid[:1800, :1400]
    shade = np.clip(1.25 - np.hypot(x - 1400, y - 1800) / 650, 0, 0.75)[..., None] * (y < h)[..., None] * (x < w)[..., None]
    photo *= 1 - shade * (0.62, 0.55, 0.36)
    Image.fromarray(np.clip(photo, 0, 255).astype(np.uint8)).save(path)
    return path


def make_curved_photo(path, lines, bend=70):
    """A book page arching towards its spine: the lines sag at the right end,
    more so at the bottom of the page."""
    page = np.asarray(make_page(lines))
    h, w = page.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    sag = bend * (x / w) ** 3 * (0.4 + 0.6 * y / h)
    curved = cv2.remap(page, x, y - sag, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(255,) * 3)
    Image.fromarray(curved).save(path)
    return path


def make_document_photo(path):
    """A page with what a text export must rebuild: a heading, a justified paragraph
    with an indented first line and a hyphenated word, a bulleted list and a table
    of contents with dot leaders."""
    page = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(FONT, 30)
    left, right = 110, 1130

    def justified(y, words, indent=0):
        x0 = left + indent
        widths = [draw.textlength(word, font=font) for word in words]
        gap = (right - x0 - sum(widths)) / (len(words) - 1)
        x = x0
        for word, width in zip(words, widths):
            draw.text((x, y), word, fill="black", font=font)
            x += width + gap

    draw.text((left, 90), "Chapter Seven", fill="black", font=ImageFont.truetype(FONT, 64))
    lines = ["The ghost in the scanner refused to leave the office until",
             "every photographed page had been cropped and straightened, which",
             "took the whole night and most of the coffee. Nobody was haun-",
             "ted afterwards, and the printer finally stopped whispering."]
    for i, line in enumerate(lines):
        words = line.split()
        if i == len(lines) - 1:
            draw.text((left, 230 + i * 46), line, fill="black", font=font)
        else:
            justified(230 + i * 46, words, indent=60 if i == 0 else 0)
    bullets = [("Crop the page and fix its perspective so that every single line", "runs straight across."),
               ("Read the text.", None)]
    y = 460
    for first, second in bullets:
        draw.text((left + 10, y), "•", fill="black", font=font)
        if second:
            justified(y, first.split(), indent=60)
        else:
            draw.text((left + 60, y), first, fill="black", font=font)
        y += 46
        if second:
            draw.text((left + 60, y), second, fill="black", font=font)
            y += 46
    y += 50
    for number, title, page_number in (("1.1", "Haunted rectangles", "7"), ("1.2", "Polite exorcisms", "19")):
        draw.text((left, y), number, fill="black", font=font)
        draw.text((left + 90, y), title, fill="black", font=font)
        start = left + 90 + draw.textlength(title, font=font) + 20
        end = right - draw.textlength(page_number, font=font) - 20
        draw.text((start, y), "." * int((end - start) / draw.textlength(".", font=font)), fill="black", font=font)
        draw.text((right - draw.textlength(page_number, font=font), y), page_number, fill="black", font=font)
        y += 46
    page.save(path)
    return path
