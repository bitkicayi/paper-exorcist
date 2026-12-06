"""Render the README's animated demo: a zip of lecture photos becomes a searchable PDF.

Everything shown is real: the photos are synthetic, but the log lines, the
detected corners and the finished pages come from running the script on them.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import textwrap
import zipfile

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synthetic import make_photo  # noqa: E402

SCRIPT = Path(__file__).resolve().parent.parent / "paper-exorcist.sh"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

PAGES = [
    ("lecture-01.jpg", 0, [
        "Lecture 1: Rectangles and Their Ghosts",
        "",
        "1. Every phone photo of paper is haunted.",
        "2. The haunting is mostly perspective.",
        "3. The rest is a shadow with no lease.",
        "",
        "Exam hint: a trapezoid is a rectangle",
        "that has given up.",
    ]),
    ("lecture-02.jpg", 90, [
        "Lecture 2: Which Way Is Up",
        "",
        "Students photograph pages sideways",
        "because the table was in the way.",
        "",
        "Tesseract reads the letters and",
        "quietly turns the page back.",
    ]),
    ("lecture-03.jpg", 0, [
        "Lecture 3: Searchable Text",
        "",
        "Once exorcised, the words can leave",
        "the rectangle: select them, copy them,",
        "search them. The haunted rectangle",
        "is now just a page.",
        "",
        "There is no lecture 4.",
    ]),
]
COMMAND = "paper-exorcist --mode scan --rotate auto -o notes.pdf notes.zip"
SEARCH = "pdftotext notes.pdf - | grep -i haunted"

WIDTH, HEIGHT = 1180, 560
TERMINAL = (20, 20, 800, 540)
PANEL = (820, 20, 1160, 540)
FONT_SIZE, LINE_HEIGHT = 13, 18
BACKGROUND = (246, 244, 240)
TERM_BG, TERM_FG, PROMPT, GREEN = (30, 32, 38), (214, 216, 220), (130, 200, 255), (120, 210, 120)


def run_demo(directory):
    for name, rotate, lines in PAGES:
        make_photo(directory / name, lines, rotate=rotate)
    with zipfile.ZipFile(directory / "notes.zip", "w") as archive:
        for name, _, _ in PAGES:
            archive.write(directory / name, name)
    env = dict(os.environ, PAPER_EXORCIST_LANG="en")
    result = subprocess.run(["/bin/bash", str(SCRIPT), *COMMAND.split()[1:], "--debug-dir", "debug"],
                            cwd=directory, env=env, capture_output=True, text=True, check=True)
    # --debug-dir only feeds the right-hand panel; keep its chatter out of the terminal.
    log = [line.replace(str(directory), "/home/you/notes") for line in (result.stderr + result.stdout).splitlines()
           if not line.lstrip().startswith(("Debug:", "Corners:"))]
    search = subprocess.run(SEARCH, shell=True, cwd=directory, capture_output=True, text=True, check=True)
    debug = sorted((directory / "debug").iterdir()) + sorted(directory.glob("lecture-*.jpg"))
    def load(prefix, suffix):
        # Read now: the temporary directory is gone by the time frames are drawn.
        with Image.open(next(p for p in debug if p.name.startswith(prefix) and p.name.endswith(suffix))) as image:
            return image.convert("RGB")

    views = [(load(f"{i:04d}-", "-detect.jpg"), load(f"{i:04d}-", "-page.jpg")) for i in range(1, len(PAGES) + 1)]
    photos = [load(name.removesuffix(".jpg"), ".jpg") for name, _, _ in PAGES]
    return log, search.stdout.splitlines(), photos, views


def fit(image, box):
    width, height = box
    image = image.convert("RGB")
    scale = min(width / image.width, height / image.height)
    return image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)


class Film:
    def __init__(self):
        self.frames, self.durations = [], []
        self.mono = ImageFont.truetype(MONO, FONT_SIZE)
        self.mono_bold = ImageFont.truetype(MONO_BOLD, FONT_SIZE)
        self.columns = int((TERMINAL[2] - TERMINAL[0] - 28) // self.mono.getlength("M"))
        self.caption = ImageFont.truetype(SANS, 17)
        self.terminal_lines = []
        self.preview, self.note = None, ""

    def add_terminal(self, text, color=TERM_FG):
        for line in text.splitlines() or [""]:
            for piece in textwrap.wrap(line, self.columns, subsequent_indent="  ") or [""]:
                self.terminal_lines.append((piece, color))

    def draw(self, typing=None):
        frame = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
        draw = ImageDraw.Draw(frame)
        left, top, right, bottom = TERMINAL
        draw.rounded_rectangle(TERMINAL, 12, fill=TERM_BG)
        draw.rounded_rectangle((left, top, right, top + 30), 12, fill=(52, 54, 62))
        draw.rectangle((left, top + 18, right, top + 30), fill=(52, 54, 62))
        for i, color in enumerate(((236, 95, 90), (240, 190, 80), (100, 200, 90))):
            draw.ellipse((left + 14 + i * 20, top + 9, left + 26 + i * 20, top + 21), fill=color)
        draw.text(((left + right) / 2, top + 15), "~/notes", fill=(170, 172, 178), font=self.mono, anchor="mm")
        lines = list(self.terminal_lines)
        if typing is not None:
            lines.append((typing, None))
        visible = (bottom - top - 50) // LINE_HEIGHT
        y = top + 42
        for text, color in lines[-visible:]:
            if color is None or (color == PROMPT):
                prompt, rest = "$ ", text[2:] if color == PROMPT else text
                draw.text((left + 14, y), prompt, fill=PROMPT, font=self.mono_bold)
                draw.text((left + 14 + self.mono.getlength(prompt), y), rest, fill=TERM_FG, font=self.mono)
                if color is None:
                    x = left + 14 + self.mono.getlength(prompt + rest)
                    draw.rectangle((x + 1, y + 1, x + 8, y + LINE_HEIGHT - 3), fill=TERM_FG)
            else:
                draw.text((left + 14, y), text, fill=color, font=self.mono)
            y += LINE_HEIGHT
        left, top, right, bottom = PANEL
        draw.rounded_rectangle(PANEL, 12, fill=(255, 255, 255), outline=(220, 216, 208))
        if self.preview is not None:
            image = self.preview
            x = left + (right - left - image.width) // 2
            y = top + 16 + (bottom - top - 70 - image.height) // 2
            frame.paste(image, (x, y))
        if self.note:
            draw.text(((left + right) / 2, bottom - 30), self.note, fill=(60, 60, 60), font=self.caption, anchor="mm")
        return frame

    def show(self, seconds, typing=None):
        frame = self.draw(typing)
        if self.frames and frame.tobytes() == self.frames[-1].tobytes():
            self.durations[-1] += round(seconds * 1000)
        else:
            self.frames.append(frame)
            self.durations.append(round(seconds * 1000))

    def type(self, command, per_char=0.045):
        for end in range(0, len(command) + 1, 2):
            self.show(per_char * 2, typing=command[:end])
        self.show(0.5, typing=command)
        self.add_terminal("$ " + command, PROMPT)

    def crossfade(self, before, after, steps=5, seconds=0.5):
        for step in range(1, steps + 1):
            self.preview = Image.blend(before, after, step / steps)
            self.show(seconds / steps)

    def save(self, target):
        # One shared palette keeps colors from flickering between frames.
        sample = Image.new("RGB", (WIDTH, HEIGHT * 3))
        for i, frame in enumerate((self.frames[0], self.frames[len(self.frames) // 2], self.frames[-1])):
            sample.paste(frame, (0, i * HEIGHT))
        palette = sample.quantize(colors=255, method=Image.MEDIANCUT)
        frames = [frame.quantize(palette=palette, dither=Image.NONE) for frame in self.frames]
        frames[0].save(target, save_all=True, append_images=frames[1:], duration=self.durations,
                       loop=0, optimize=False, disposal=1)


def on_panel(image, box):
    """The image centered on a white panel-sized card, so crossfades line up."""
    card = Image.new("RGB", box, "white")
    image = fit(image, box)
    card.paste(image, ((box[0] - image.width) // 2, (box[1] - image.height) // 2))
    return card


def main(target):
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-gif-") as directory:
        log, found, photos, views = run_demo(Path(directory))
    film = Film()
    box = (PANEL[2] - PANEL[0] - 32, PANEL[3] - PANEL[1] - 86)
    film.note = "notes.zip: three photos"
    film.preview = on_panel(photos[0], box)
    film.show(0.8)
    film.type(COMMAND)
    blocks, current = [], None
    for line in log:
        if line.startswith("["):
            current = [line]
            blocks.append(current)
        elif current is not None and line.startswith("    "):
            current.append(line)
        else:
            blocks.append([line])
    page_blocks = [block for block in blocks if block[0].startswith("[")]
    for number, (photo, (detected, page), block) in enumerate(zip(photos, views, page_blocks), 1):
        photo_card, detected_card, page_card = (on_panel(image, box) for image in (photo, detected, page))
        film.note = f"{PAGES[number - 1][0]}: as photographed"
        film.preview = photo_card
        film.show(0.7)
        film.note = "found the paper"
        film.preview = detected_card
        film.show(0.8)
        film.note = f"page {number} of {len(PAGES)}: exorcised"
        film.crossfade(detected_card, page_card)
        for line in block:
            film.add_terminal(line, GREEN if line.startswith("[") else TERM_FG)
            film.show(0.12)
        film.show(0.6)
    for block in blocks:
        if not block[0].startswith("["):
            for line in block:
                film.add_terminal(line, GREEN)
    film.note = "notes.pdf: 3 pages, searchable"
    # The finished pages, fanned out like a stack of paper.
    strip = Image.new("RGB", box, "white")
    step = (36, 34)
    size = (box[0] - 24 - step[0] * (len(views) - 1), box[1] - 24 - step[1] * (len(views) - 1))
    for i, (_, page) in enumerate(views):
        card = fit(page, size)
        x, y = 12 + i * step[0], 12 + i * step[1]
        drawer = ImageDraw.Draw(strip)
        drawer.rectangle((x + 4, y + 4, x + card.width + 4, y + card.height + 4), fill=(215, 212, 206))
        strip.paste(card, (x, y))
        drawer.rectangle((x - 1, y - 1, x + card.width, y + card.height), outline=(160, 160, 160))
    film.preview = strip
    film.show(1.2)
    film.type(SEARCH)
    for line in found:
        film.add_terminal(line)
    film.show(4.0, typing="")
    film.save(target)


if __name__ == "__main__":
    Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
    main(sys.argv[1])
