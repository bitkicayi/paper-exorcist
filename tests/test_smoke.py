"""Black-box tests: run the real script on synthetic photos and inspect the PDF."""
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import ast
import ctypes.util
import html
import io
import json
import re
import string
import sys
import tempfile
import textwrap
import types
import unittest
import unittest.mock
import urllib.error
import urllib.request
from xml.etree import ElementTree
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synthetic import (FONT, make_curved_photo, make_document_photo, make_exam_page, make_figure_page, make_lit_desk_photo,  # noqa: E402
                       make_colored_photo, make_logic_page, make_open_table_page, make_shaded_page,
                       make_overflowing_photo, make_page, make_photo, make_spread_photo, make_styled_page,
                       make_table_page)

MONO = str(Path(FONT).with_name("DejaVuSansMono.ttf"))
ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "paper-exorcist.sh"
LINES = [f"Line {i}: the haunted rectangle signs a lease." for i in range(1, 25)]
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Most assertions below read the Turkish messages; the language tests pick their own.
os.environ["PAPER_EXORCIST_LANG"] = "tr"
# The real formula models may be installed here; the tests bring their own stand-ins.
os.environ["PAPER_EXORCIST_FORMULAS"] = "/nonexistent"


def engine_source():
    text = SCRIPT.read_text(encoding="utf-8")
    return text[text.index("<<'PYTHON'\n") + len("<<'PYTHON'\n"):text.rindex("\nPYTHON")]


def options_in(text):
    # Man pages write -- as \-\- and switch fonts with \fB; read them as plain text.
    text = re.sub(r"\\f[A-Z]", "", text.replace("\\-", "-"))
    return set(re.findall(r"(?<![\w-])--?[a-z][a-z-]*", text))


def page_text(pdf):
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True,
                          text=True, check=True).stdout


def page_count(pdf):
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    return int(next(line.split()[-1] for line in info.splitlines() if line.startswith("Pages:")))


class PaperExorcistTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = Path(tempfile.mkdtemp(prefix="paper-exorcist-fixtures-"))
        cls.photo = make_photo(cls.fixtures / "photo.jpg", LINES)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.fixtures)

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="paper-exorcist-test-"))
        self.addCleanup(shutil.rmtree, self.work)

    def run_script(self, *args, env=None, expect=0):
        result = subprocess.run(["/bin/bash", str(SCRIPT), *map(str, args)], capture_output=True,
                                text=True, env=env, cwd=self.work)
        self.assertEqual(result.returncode, expect, result.stderr)
        return result

    def test_photo_becomes_searchable_pdf_with_normal_permissions(self):
        old = os.umask(0o022)
        try:
            result = self.run_script("-o", self.work / "out.pdf", self.photo)
        finally:
            os.umask(old)
        self.assertIn("[1/1]", result.stderr)
        self.assertIn("perspektif düzeltildi", result.stderr)
        self.assertNotIn("Uyarı", result.stderr)
        self.assertIn("haunted rectangle", page_text(self.work / "out.pdf"))
        self.assertEqual(stat.S_IMODE((self.work / "out.pdf").stat().st_mode), 0o644)
        # ASCII85 would make every image stream ~25% larger for nothing.
        self.assertNotIn(b"/ASCII85Decode", (self.work / "out.pdf").read_bytes())

    def test_page_leaving_the_photo_is_cropped_where_its_edges_show(self):
        photo = make_overflowing_photo(self.work / "overflow.png", LINES)
        pdf = self.work / "overflow.pdf"
        result = self.run_script("--rotate", "0", "--debug-dir", self.work / "debug", "-o", pdf, photo)
        self.assertIn("perspektif düzeltildi", result.stderr)
        corners = re.search(r"Köşeler: ([\d, ]+);", result.stderr).group(1).split(", ")
        corners = [tuple(map(int, corner.split(","))) for corner in corners]
        for found, wanted in zip(corners, ((0, 0), (1300, 0), (1300, 1700), (0, 1700))):
            for a, b in zip(found, wanted):
                # Never outside by more than a hair; a sliver of margin may go.
                self.assertTrue(-35 <= a - b <= 8 or b == 0 and a <= 8, corners)
        self.assertIn(LINES[0], page_text(pdf))

    def test_no_line_of_text_is_taken_for_the_edge_of_the_page(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        words = "The ghost of the last line was cut in half by mistake"
        photo, bottom = make_shaded_page([words] * 27)
        corners = engine["detect_document"](photo, 0.15)
        lowest = photo.shape[0] if corners is None else corners[2:, 1].min()
        self.assertGreater(lowest, bottom)

    def test_running_heads_go_to_the_header_and_footer(self):
        body = ["The quick brown fox jumps over the lazy dog and keeps running", "until the evening comes."]
        first = make_page(["Preface xi", "", ""] + body * 4 + ["", "", "", "42"])
        second = make_page(body * 5)
        paths = [self.work / "a.png", self.work / "b.png"]
        for image, path in zip((first, second), paths):
            image.save(path)
        output = self.work / "heads.docx"
        self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, *paths)
        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            parts = {name: "".join(ElementTree.fromstring(archive.read(name)).itertext())
                     for name in archive.namelist() if name.startswith("word/") and name.endswith(".xml")}
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        self.assertEqual(parts["word/header1.xml"], "Preface xi")
        # Without parts of its own the second page would repeat the first one's.
        self.assertEqual(parts["word/header2.xml"], "")
        self.assertNotIn("Preface", parts["word/document.xml"])
        self.assertEqual(len(list(document.iter(f"{WORD}sectPr"))), 2)

    def test_overlooked_numbers_get_a_second_look(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        page = make_page(["Sets and functions", "", "Counting"], size=(1200, 500))
        page.paste(make_page(["311", "", "385"], size=(300, 500)), (900, 0))
        gray = np.asarray(page.convert("L"))
        args = types.SimpleNamespace(tesseract="tesseract", ocr_lang="eng", ocr_timeout=60)
        # As if Tesseract had returned the titles only.
        ys, xs = np.nonzero(gray[:, :900] < 128)
        words = []
        for top, bottom in ((0, 200), (200, 500)):
            inside = (ys >= top) & (ys < bottom)
            x0, x1, y0, y1 = xs[inside].min(), xs[inside].max(), ys[inside].min(), ys[inside].max()
            words.append(("title", x0 / 1200, y0 / 500, (x1 - x0) / 1200, (y1 - y0) / 500, ("1", "1", "1", "1")))
        found = engine["overlooked_words"](gray, 25, words, args, 200, self.work)
        self.assertEqual([word[0] for word in found], ["311", "385"])
        for word in found:
            self.assertGreater(word[1], 0.75)

    def test_section_numbers_are_mended_only_when_the_neighbors_agree(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def mend(numbers):
            rows = [{"text": f"{number}\tTitle\t9", "tabs": [("right", 1, "dot")]} for number in numbers.split()]
            engine["mend_section_numbers"](rows)
            return " ".join(row["text"].split("\t")[0] for row in rows)

        self.assertEqual(mend("5 5.1 32 33 5.4 5 6 6.1 63 6.4 9 94 9.2"), "5 5.1 5.2 5.3 5.4 5.5 6 6.1 6.3 6.4 9 9.1 9.2")
        for untouched in ("1 1.1 1.2 2 2.1 3 3.1 1 2 3", "10 11 12 13", "12 12.1 12.2 13 13.1"):
            self.assertEqual(mend(untouched), untouched)

    def test_background_at_the_rim_is_erased_but_not_cut_letters(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        gray = np.full((400, 300), 255, np.uint8)
        gray[:, 296:] = 20        # the next page
        gray[100:118, :9] = 0     # half a letter at the left border
        gray[200:215, 100:110] = 0
        cleaned = engine["erase_rim"](gray, 15)
        self.assertEqual(int((cleaned[:, 290:] < 255).sum()), 0)
        self.assertTrue((cleaned[:, :290] == gray[:, :290]).all())

    def test_colored_desk_is_not_mistaken_for_paper(self):
        # Seen on real book photos: a desk under an LED strip, and a light wooden
        # one, merged with the page; the warp bent the lines and OCR lost words.
        for name, desk in (("led", (255, 100, 255)), ("wood", (220, 190, 150))):
            with self.subTest(desk=name):
                photo = make_lit_desk_photo(self.work / f"{name}.jpg", LINES, desk=desk)
                pdf = self.work / f"{name}.pdf"
                result = self.run_script("--no-ocr", "-o", pdf, photo)
                self.assertNotIn("perspektif düzeltildi", result.stderr)
                self.assertIn("tam görüntü", result.stderr)
                self.assertEqual(page_count(pdf), 1)

    def test_the_script_is_what_its_source_makes_of_it(self):
        result = subprocess.run([sys.executable, str(ROOT / "src/build.py"), "--check"], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_speaks_english_unless_the_locale_is_turkish(self):
        for language, expected, help_word in (("C.UTF-8", "Done: ", "examples:"),
                                              ("en_US.UTF-8", "document cropped", "usage:"),
                                              ("tr_TR.UTF-8", "Hazır: ", "kullanım:")):
            with self.subTest(language=language):
                env = {key: value for key, value in os.environ.items()
                       if key not in ("PAPER_EXORCIST_LANG", "LC_ALL", "LC_MESSAGES")}
                env["LANG"] = language
                result = self.run_script("--no-ocr", "-f", "-o", self.work / "out.pdf", self.photo, env=env)
                self.assertIn(expected, result.stdout + result.stderr)
                self.assertIn(help_word, self.run_script("--help", env=env).stdout)
        env = dict(os.environ, LANG="tr_TR.UTF-8", PAPER_EXORCIST_LANG="en")
        result = self.run_script("--no-ocr", "-o", self.work / "missing.pdf", self.work / "nope.jpg", env=env, expect=1)
        self.assertIn("Error: No supported image", result.stderr)

    def test_every_message_has_a_turkish_translation(self):
        tree = ast.parse(engine_source())
        catalog = constant = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id == "TURKISH":
                    catalog = ast.literal_eval(node.value)
                elif node.targets[0].id == "EPILOG":
                    constant = ast.literal_eval(node.value)
        used = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "say":
                argument = node.args[0]
                branches = [argument.body, argument.orelse] if isinstance(argument, ast.IfExp) else [argument]
                for branch in branches:
                    used.add(constant if isinstance(branch, ast.Name) else ast.literal_eval(branch))
        self.assertEqual(sorted(used - set(catalog)), [], "messages without a Turkish translation")
        self.assertEqual(sorted(set(catalog) - used), [], "translations nobody says anymore")
        fields = lambda text: sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)
        for english, turkish in catalog.items():
            self.assertEqual(fields(english), fields(turkish), english)

    def test_help_man_pages_and_completion_know_every_option(self):
        options = options_in(self.run_script("--help").stdout)
        self.assertIn("--ocr-timeout", options)
        for document in ("man/paper-exorcist.1", "man/tr/paper-exorcist.1", "completion/paper-exorcist.bash"):
            with self.subTest(document=document):
                self.assertEqual(sorted(options - options_in((ROOT / document).read_text(encoding="utf-8"))), [])

    @unittest.skipUnless(shutil.which("groff"), "groff is not installed")
    def test_man_pages_render_without_warnings(self):
        for page in ("man/paper-exorcist.1", "man/tr/paper-exorcist.1"):
            with self.subTest(page=page):
                result = subprocess.run(["groff", "-man", "-ww", "-z", "-K", "utf8", str(ROOT / page)],
                                        capture_output=True, text=True)
                self.assertEqual((result.returncode, result.stderr), (0, ""))

    @unittest.skipUnless(Path("/usr/share/bash-completion/bash_completion").is_file(),
                         "bash-completion is not installed")
    def test_tab_completes_options_choices_and_photos(self):
        for name in ("a.jpg", "B.JPG", "notes.txt", "pages.zip", "old.pdf"):
            (self.work / name).touch()
        (self.work / "photos").mkdir()
        driver = textwrap.dedent(f"""\
            source /usr/share/bash-completion/bash_completion
            source {ROOT / "completion/paper-exorcist.bash"}
            for line in "$@"; do
                COMP_LINE="$line"; COMP_POINT=${{#line}}
                read -ra COMP_WORDS <<<"$line"
                [[ $line == *" " ]] && COMP_WORDS+=("")
                COMP_CWORD=$((${{#COMP_WORDS[@]}} - 1))
                COMPREPLY=()
                _paper_exorcist paper-exorcist "${{COMP_WORDS[COMP_CWORD]}}" "${{COMP_WORDS[COMP_CWORD-1]}}"
                printf '%s\\n' "$(printf '%s\\n' "${{COMPREPLY[@]}}" | LC_ALL=C sort | xargs)"
            done
        """)
        lines = ["paper-exorcist --ocr-p", "paper-exorcist --mode ", "paper-exorcist ", "paper-exorcist -o "]
        result = subprocess.run(["bash", "-c", driver, "driver", *lines], capture_output=True, text=True,
                                cwd=self.work, check=True)
        self.assertEqual(result.stdout.splitlines(), [
            "--ocr-preprocess --ocr-psm",
            "bw color gray scan",
            "B.JPG a.jpg pages.zip photos",
            "old.pdf photos",
        ])

    @unittest.skipUnless(shutil.which("make"), "make is not installed")
    def test_make_install_and_uninstall_stay_inside_prefix(self):
        # A trial uninstall with another PREFIX once deleted the real right-click menu.
        home, prefix = self.work / "home", self.work / "prefix"
        menu = home / ".local/share/nautilus/scripts"
        menu.mkdir(parents=True)
        (menu / "Exorcise to PDF").write_text("the real one\n")
        env = dict(os.environ, HOME=str(home))
        for target in ("install-nautilus", "uninstall"):
            subprocess.run(["make", "-s", "-C", str(ROOT), target, f"PREFIX={prefix}"],
                           env=env, check=True, capture_output=True)
            if target == "install-nautilus":
                installed = sorted(str(p.relative_to(prefix)) for p in prefix.rglob("*") if p.is_file())
                self.assertEqual(installed, [
                    "bin/paper-exorcist",
                    "share/bash-completion/completions/paper-exorcist",
                    "share/man/man1/paper-exorcist.1",
                    "share/man/tr/man1/paper-exorcist.1",
                    "share/nautilus/scripts/Exorcise a book",
                    "share/nautilus/scripts/Exorcise to PDF",
                    "share/nautilus/scripts/Exorcise to PDF (scan)",
                    "share/nautilus/scripts/Exorcise to Word",
                ])
        self.assertEqual([p for p in prefix.rglob("*") if p.is_file()], [])
        self.assertEqual([p.name for p in menu.iterdir()], ["Exorcise to PDF"])

    @unittest.skipUnless(shutil.which("make") and shutil.which("dpkg-deb"), "make or dpkg-deb is not installed")
    def test_make_deb_packs_a_command_that_runs(self):
        subprocess.run(["make", "-s", "-C", str(ROOT), "deb", f"DEB_DIR={self.work}"], check=True, capture_output=True,
                       env=dict(os.environ, TMPDIR=str(self.work)))
        package, unpacked = next(self.work.glob("*.deb")), self.work / "unpacked"

        def field(name):
            return subprocess.run(["dpkg-deb", "-f", str(package), name], capture_output=True, text=True, check=True).stdout.strip()

        subprocess.run(["dpkg-deb", "-x", str(package), str(unpacked)], check=True)
        version = subprocess.run([str(unpacked / "usr/bin/paper-exorcist"), "--version"], capture_output=True, text=True, check=True).stdout
        self.assertIn(field("Version"), version)
        self.assertGreater(int(field("Installed-Size")), 400)
        self.assertEqual(sorted(str(p.relative_to(unpacked)) for p in unpacked.rglob("*") if p.is_file()), [
            "usr/bin/paper-exorcist",
            "usr/share/bash-completion/completions/paper-exorcist",
            "usr/share/doc/paper-exorcist/copyright",
            "usr/share/man/man1/paper-exorcist.1.gz",
            "usr/share/man/tr/man1/paper-exorcist.1.gz",
            "usr/share/paper-exorcist/scripts/Exorcise a book",
            "usr/share/paper-exorcist/scripts/Exorcise to PDF",
            "usr/share/paper-exorcist/scripts/Exorcise to PDF (scan)",
            "usr/share/paper-exorcist/scripts/Exorcise to Word",
        ])
        # Everything that the program itself tells people to install when it is missing.
        asked = set(re.findall(r"python3-(?:opencv|pil|reportlab)|tesseract-ocr(?:-(?:tur|eng|osd))?|fonts-dejavu-core", engine_source()))
        self.assertLessEqual(asked, set(re.split(r"[ ,]+", field("Depends"))))

    def test_an_hdr_photo_with_a_second_picture_inside_is_one_photo(self):
        with Image.open(self.photo) as photo:
            first, second = io.BytesIO(), io.BytesIO()
            photo.convert("RGB").save(first, "JPEG", quality=90)
            photo.convert("RGB").resize((200, 250)).save(second, "JPEG")
        first, second = first.getvalue(), second.getvalue()

        def index(offset):
            # What an iPhone writes: a table of both pictures, in a segment of its own.
            entries = struct.pack("<LLLHH", 0x030000, len(first) + 90, 0, 0, 0) + struct.pack("<LLLHH", 0, len(second), offset, 0, 0)
            table = struct.pack("<2sHLH", b"II", 42, 8, 3) + struct.pack("<HHL4s", 0xB000, 7, 4, b"0100")
            table += struct.pack("<HHLL", 0xB001, 4, 1, 2) + struct.pack("<HHLLL", 0xB002, 7, len(entries), 50, 0) + entries
            return b"\xff\xe2" + struct.pack(">H", len(table) + 6) + b"MPF\0" + table

        # Offsets count from the start of the table, eight bytes into the segment.
        cut = 4 + int.from_bytes(first[4:6], "big")
        size = len(index(0))
        hdr = self.work / "hdr.jpeg"
        hdr.write_bytes(first[:cut] + index(len(first) + size - cut - 8) + first[cut:] + second)
        with Image.open(hdr) as photo:
            self.assertEqual((photo.format, photo.n_frames), ("MPO", 2))
        output = self.work / "hdr.pdf"
        self.run_script("--no-ocr", "-o", output, hdr)
        self.assertEqual(page_count(output), 1)

    def shrunk_and_blurred(self):
        from PIL import Image, ImageFilter
        with Image.open(self.photo) as photo:
            # What a messaging app does to a phone photo, and what a shaky hand does.
            photo.resize((768, 970), Image.LANCZOS).save(self.work / "small.jpg", quality=80)
            photo.filter(ImageFilter.GaussianBlur(5)).save(self.work / "blurry.jpg", quality=90)
        return self.work / "small.jpg", self.work / "blurry.jpg"

    def test_small_or_blurry_photos_say_so(self):
        small, blurry = self.shrunk_and_blurred()
        result = self.run_script("--no-ocr", "-o", self.work / "out.pdf", self.photo, small, blurry)
        blocks = re.split(r"^(?=\[\d/3\])", result.stderr, flags=re.M)
        good, shrunk, shaky = blocks[1], blocks[2], blocks[3]
        self.assertNotIn("Uyarı", good)
        self.assertRegex(shrunk, r"yazı küçük \(harfler yaklaşık \d px, fotoğraf 0\.7 MP\)")
        self.assertIn("dosya olarak gönderin", shrunk)
        self.assertIn("bulanık", shaky)
        self.assertIn("Uyarı: 3 fotoğraftan 2 tanesi", result.stderr)

    def test_nautilus_passes_the_quality_warning_on(self):
        small, _ = self.shrunk_and_blurred()
        result, calls = self.nautilus(small)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hazır. gölgeler tahliye edildi.\nUyarı: 1 fotoğraftan 1 tanesi", calls)

    def test_split_cuts_spreads_at_the_gutter_and_leaves_pages_whole(self):
        left = [f"Left {i}: the ghost reads the even pages." for i in range(1, 25)]
        spread = make_spread_photo(self.work / "spread.jpg", left, LINES)
        output, debug = self.work / "book.pdf", self.work / "debug"
        result = self.run_script("--split", "--ocr-lang", "eng", "--debug-dir", debug, "-o", output,
                                 spread, self.photo)
        self.assertEqual(page_count(output), 3)
        self.assertIn("cilt boşluğundan bölündü", result.stderr)
        self.assertIn("cilt boşluğu bulunamadı", result.stderr)
        texts = [subprocess.run(["pdftotext", "-f", str(n), "-l", str(n), str(output), "-"], capture_output=True,
                                text=True, check=True).stdout for n in (1, 2, 3)]
        self.assertIn("ghost reads", texts[0])
        self.assertNotIn("haunted", texts[0])
        self.assertIn("haunted rectangle", texts[1])
        self.assertNotIn("ghost", texts[1])
        self.assertIn("haunted rectangle", texts[2])
        self.assertIn("0001-spread-page-2.jpg", [p.name for p in debug.iterdir()])

    def test_curved_pages_are_straightened_and_flat_ones_left_alone(self):
        lines = [f"Line {number} of the haunted book bends down into the spine" for number in range(10, 38)]
        photo = make_curved_photo(self.work / "curved.png", lines)
        result = self.run_script("--ocr-lang", "eng", "--debug-dir", self.work / "flat", "--no-auto-crop",
                                 "-o", self.work / "flat.pdf", photo)
        self.assertIn("Kavisli satırlar düzleştirildi", result.stderr)
        text = " ".join(page_text(self.work / "flat.pdf").split())
        self.assertGreaterEqual(sum(line in text for line in lines), 26)

        def tilt_of_last_line(name):
            page = np.asarray(Image.open(self.work / name / "0001-curved-page.jpg").convert("L")) < 128
            bottom = page[1450:]
            ends = [np.flatnonzero(bottom[:, part].any(axis=1))[-1] for part in (slice(90, 400), slice(850, 1240))]
            return abs(int(ends[1]) - int(ends[0]))

        self.assertLessEqual(tilt_of_last_line("flat"), 12)
        result = self.run_script("--no-dewarp", "--no-ocr", "--debug-dir", self.work / "bent", "--no-auto-crop",
                                 "-o", self.work / "bent.pdf", photo)
        self.assertNotIn("düzleştirildi", result.stderr)
        self.assertGreater(tilt_of_last_line("bent"), 20)
        flat = self.work / "flat.png"
        make_page(lines).save(flat)
        result = self.run_script("--no-ocr", "--no-auto-crop", "-o", self.work / "same.pdf", flat)
        self.assertNotIn("düzleştirildi", result.stderr)

    def test_docx_rebuilds_headings_paragraphs_lists_and_contents(self):
        photo = make_document_photo(self.work / "page.png")
        from PIL import Image
        blank = self.work / "blank.png"
        Image.new("RGB", (1240, 1754), "white").save(blank)
        output = self.work / "notes.docx"
        result = self.run_script("-o", output, photo, blank)
        self.assertIn("notes.docx (2 sayfa)", result.stdout)
        with zipfile.ZipFile(output) as docx:
            self.assertIn("word/styles.xml", docx.namelist())
            body = ElementTree.fromstring(docx.read("word/document.xml")).find(f"{WORD}body")
        paragraphs = []
        for p in body.iter(f"{WORD}p"):
            text = "".join("\t" if node.tag == f"{WORD}tab" else node.text or ""
                           for run in p.iter(f"{WORD}r") for node in run)
            paragraphs.append((text, p.find(f"{WORD}pPr")))

        def find(start):
            return next((props for text, props in paragraphs if text.startswith(start)), None)

        def attribute(props, path, name):
            node = props.find(path)
            return None if node is None else node.get(f"{WORD}{name}")

        heading = find("Chapter Seven")
        self.assertEqual(attribute(heading, f"{WORD}pStyle", "val"), "Heading1")
        # Four photographed lines, one paragraph: hyphen rejoined, first line indented.
        prose = find("The ghost in the scanner")
        texts = [text for text, _ in paragraphs]
        self.assertTrue(any("cropped and straightened" in t and "haunted afterwards" in t for t in texts), texts)
        self.assertEqual(attribute(prose, f"{WORD}jc", "val"), "both")
        self.assertGreater(int(attribute(prose, f"{WORD}ind", "firstLine")), 0)
        bullet = find("•\tCrop the page")
        self.assertIsNotNone(bullet, texts)
        self.assertTrue(any(t.endswith("every single line runs straight across.") for t in texts), texts)
        self.assertGreater(int(attribute(bullet, f"{WORD}ind", "hanging")), 0)
        self.assertIsNotNone(find("•\tRead the text."), texts)
        # Contents: the page number goes to a right tab stop with dots before it.
        contents = [(text, props) for text, props in paragraphs if text.endswith(("\t7", "\t19"))]
        self.assertEqual(len(contents), 2, texts)
        for _, props in contents:
            self.assertEqual(attribute(props, f"{WORD}tabs/{WORD}tab[@{WORD}val='right']", "leader"), "dot")
        # The blank photo still gets its own page.
        self.assertEqual(sum(props.find(f"{WORD}pageBreakBefore") is not None
                             for _, props in paragraphs), 1)

    def formula_engine(self, tokens):
        """Stand-ins for the models: a runtime that finds one formula on its own line
        and one inside a sentence, and reads both as the given tokens."""
        folder = self.work / "formulas"
        (folder / "python").mkdir(parents=True)
        for name in ("finder", "encoder", "decoder"):
            (folder / f"{name}.onnx").touch()
        vocabulary = {"<pad>": 0, "<s>": 1, "</s>": 2, "<unk>": 3, "<mask>": 4}
        vocabulary.update({token: 5 + i for i, token in enumerate(dict.fromkeys(tokens))})
        (folder / "tokenizer.json").write_text(json.dumps({"model": {"vocab": vocabulary}}), encoding="utf-8")
        answer = [vocabulary[token] for token in tokens] + [2]
        (folder / "python" / "onnxruntime.py").write_text(textwrap.dedent(f"""
            import os
            import numpy as np
            class SessionOptions: pass
            class InferenceSession:
                def __init__(self, path, *args, **kwargs):
                    self.name = os.path.basename(path)
                def run(self, _, inputs):
                    if self.name == "finder.onnx":
                        scale = max(inputs["images"].shape) / 1754
                        boxes = [(620, 560, 300, 90, 0, 0.9), (270, 171, 52, 40, 0.9, 0)]
                        return [np.array([[side * scale for side in b[:4]] + list(b[4:]) for b in boxes]).T[None]]
                    if self.name == "encoder.onnx":
                        return [np.zeros((len(inputs["pixel_values"]), 1, 1), np.float32)]
                    rows, length = inputs["input_ids"].shape
                    logits = np.zeros((rows, length, {len(vocabulary)}), np.float32)
                    for place, following in enumerate({answer}[:length]):
                        logits[:, place, following] = 20
                    return [logits]
            """), encoding="utf-8")
        return folder

    def test_headings_make_bookmarks_and_contents(self):
        photo = make_document_photo(self.work / "book.jpg")
        plain = self.work / "plain.png"
        make_page(["Nothing here is a heading, only words and more", "words that go on until the evening comes."]).save(plain)
        output = self.work / "book.docx"
        self.run_script("--ocr-lang", "eng", "--contents", "-o", output, photo, plain)
        with zipfile.ZipFile(output) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
            styles = archive.read("word/styles.xml").decode()
        body = document.find(f"{WORD}body")
        self.assertEqual(body[0].tag, f"{WORD}sdt")
        marks = {mark.get(f"{WORD}name"): "".join(p.itertext()) for p in document.iter(f"{WORD}p") for mark in p.iter(f"{WORD}bookmarkStart")}
        links = {link.get(f"{WORD}anchor"): "".join(link.itertext()) for link in document.iter(f"{WORD}hyperlink")}
        self.assertTrue(marks)
        self.assertEqual(links, marks)
        self.assertEqual([char.get(f"{WORD}fldCharType") for char in document.iter(f"{WORD}fldChar")], ["begin", "separate", "end"])
        for paragraph in body[0].iter(f"{WORD}pStyle"):
            self.assertIn(f'w:styleId="{paragraph.get(f"{WORD}val")}"', styles)
        # A PDF gets bookmarks without asking.
        pdf = self.work / "book.pdf"
        self.run_script("--ocr-lang", "eng", "-o", pdf, plain, photo)
        content = pdf.read_bytes()
        for title in marks.values():
            self.assertIn(f"/Title ({title})".encode(), content)
        # Nothing to list.
        result = self.run_script("--ocr-lang", "eng", "--contents", "-f", "-o", output, plain)
        self.assertIn("Başlık bulunamadı", result.stderr)
        with zipfile.ZipFile(output) as archive:
            self.assertNotIn("w:sdt", archive.read("word/document.xml").decode())

    def test_formulas_become_word_equations(self):
        page = self.work / "math.png"
        make_page(["Known facts:", "The sum XX is halved below"]).save(page)
        folder = self.formula_engine(["\\frac", "Ġ{", "Ġn", "Ġ}", "Ġ{", "Ġ2", "Ġ}"])
        env = {**os.environ, "PAPER_EXORCIST_FORMULAS": str(folder)}
        output = self.work / "math.docx"
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page, env=env)
        self.assertIn("Formüller: 2 tanesi denkleme çevrildi", result.stderr)
        with zipfile.ZipFile(output) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        math = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
        equations = list(document.iter(f"{math}oMath"))
        self.assertEqual(len(equations), 2)
        for equation in equations:
            self.assertEqual("".join(equation.find(f".//{math}num").itertext()), "n")
            self.assertEqual("".join(equation.find(f".//{math}den").itertext()), "2")
        # One alone in its paragraph, one amid the words of the sentence.
        self.assertEqual(len(list(document.iter(f"{math}oMathPara"))), 1)
        sentence = next(p for p in document.iter(f"{WORD}p") if "halved" in "".join(p.itertext()))
        self.assertIsNotNone(sentence.find(f"{math}oMath"))
        self.assertNotIn("XX", "".join(sentence.itertext()))
        result = self.run_script("--no-formulas", "--no-auto-crop", "--ocr-lang", "eng", "-f", "-o", output, page, env=env)
        self.assertNotIn("Formüller", result.stderr)
        # A PDF shows the photo itself; it needs no equations.
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", self.work / "math.pdf", page, env=env)
        self.assertNotIn("Formüller", result.stderr)

    def test_formulas_take_their_place_in_the_text(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        np, cv2 = engine["np"], engine["cv2"]
        # Three steps in one box with a remark beside each, and x'in with its apostrophe.
        page = np.full((700, 1000), 255, np.uint8)
        for y in (100, 170, 240):
            for x in [*range(100, 300, 40), *range(500, 800, 40)]:
                cv2.rectangle(page, (x, y), (x + 20, y + 20), 0, -1)
        cv2.rectangle(page, (180, 160), (260, 162), 0, -1)
        for box in ((100, 400, 120, 420), (125, 388, 130, 397), (136, 400, 156, 420)):
            cv2.rectangle(page, box[:2], box[2:], 0, -1)
        boxes, *_ = engine["fit_formulas"]([(90, 90, 290, 270, True), (95, 380, 133, 425, False)], page, 20)
        self.assertEqual(len(boxes), 4)
        self.assertFalse(any(alone for *_, alone in boxes))
        self.assertLess(boxes[0][3], 158)
        # The bar over the second step belongs to the second step.
        self.assertLess(boxes[1][1], 161)
        self.assertLess(boxes[3][2], 126)

        # A sum with its limits, its number, and the next page further out, one line lower: no steps.
        page[:] = 255
        for x, y in [*((x, 100) for x in range(100, 300, 40)), (180, 140), (200, 140), *((x, 100) for x in (340, 370, 400)), *((x, 140) for x in (600, 630, 660))]:
            cv2.rectangle(page, (x, y), (x + 14, y + 20), 0, -1)
        self.assertEqual(len(engine["fit_formulas"]([(90, 90, 290, 170, True)], page, 20)[0]), 1)

        def words(line, top, *texts):
            return [(text, 0.2 + 0.1 * i, top, 0.09, 0.02, ("1", str(line), "1", "1")) for i, text in enumerate(texts)]

        def placed(found, *formulas):
            marked = engine["place_formulas"](found, [(box, False, latex, 1.0) for box, latex in formulas], (0.01, 0.015))
            lines = [word[5] for word in marked]
            marked.sort(key=lambda word: (lines.index(word[5]), word[1]))
            return [word[0].replace("\ue000", "#") for word in marked]

        self.assertEqual(placed(words(1, 0.1, "burada", "E", "nin", "olur"), ((0.3, 0.1, 0.395, 0.12), "E")),
                         ["burada", "#’nin", "olur"])
        self.assertEqual(placed(words(1, 0.1, "ise", "A", "Bveya"), ((0.3, 0.1, 0.395, 0.12), r"A \cap B")),
                         ["ise", "#", "veya"])
        # On a line of its own: after the text above it, whatever the order of the columns.
        margin = [("EXAMPLE", 0.02, 0.5, 0.08, 0.02, ("1", "1", "1", "1"))]
        self.assertEqual(placed(margin + words(2, 0.1, "above") + words(3, 0.6, "below"), ((0.3, 0.3, 0.5, 0.33), "x")),
                         ["EXAMPLE", "above", "#", "below"])
        # A short last line does not reach under a centered formula, and still comes first.
        wide = words(1, 0.1, *"abcdef") + words(2, 0.15, "end.") + words(3, 0.4, *"ghijkl")
        self.assertEqual(placed(wide, ((0.45, 0.25, 0.6, 0.28), "x")), [*"abcdef", "end.", "#", *"ghijkl"])

    def test_faded_print_is_read_like_the_rest(self):
        image = make_page(["The quick brown fox jumps over", "the lazy dog and keeps running", "until the evening comes again"])
        # Towards the right the ink pales until hardly any of it is left.
        width, height = image.size
        ink = Image.linear_gradient("L").rotate(90).resize((width, height))
        faded = Image.composite(image.convert("L"), Image.new("L", image.size, 255), ink.point(lambda v: 40 + v * 215 // 255))
        page = self.work / "faded.png"
        faded.save(page)
        output = self.work / "faded.docx"
        self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page)
        with zipfile.ZipFile(output) as archive:
            text = "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
        for word in ("jumps", "over", "running", "again"):
            self.assertIn(word, text)

    def test_drawings_and_photographs_reach_the_docx(self):
        page = make_figure_page(self.work / "figures.png")
        output = self.work / "figures.docx"
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page)
        self.assertIn("Şekiller: 2 tanesi belgeye yerleştirildi", result.stderr)
        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            document = ElementTree.fromstring(archive.read("word/document.xml"))
            links = {link.get("Id"): link.get("Target")
                     for link in ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))}
            blips = [blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
                     for blip in document.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip")]
            formats = []
            for blip in blips:
                with archive.open(f"word/{links[blip]}") as file, Image.open(file) as picture:
                    formats.append(picture.format)
                    # Neither is much bigger or smaller than what was drawn.
                    self.assertAlmostEqual(picture.width / picture.height,
                                           {"PNG": 460 / 350, "JPEG": 280 / 340}[picture.format], delta=0.08)
        # Left to right in one paragraph; the photograph keeps its shades.
        self.assertEqual(formats, ["PNG", "JPEG"])
        texts = ["".join(p.itertext()).strip() for p in document.iter(f"{WORD}p")]
        place = next(i for i, p in enumerate(document.iter(f"{WORD}p")) if p.find(f".//{WORD}drawing") is not None)
        self.assertIn("share", texts[place - 1])
        self.assertTrue(texts[place + 1].startswith("FIGURE 1"), texts)
        # The table and the framed definition stay text, once.
        text = " ".join(texts)
        table = document.find(f".//{WORD}tbl")
        self.assertEqual([["".join(cell.itertext()) for cell in row.iter(f"{WORD}tc")] for row in table.iter(f"{WORD}tr")],
                         [["cat", "dog"], ["red", "blue"], ["one", "two"]])
        self.assertEqual(text.count("intersection"), 5)
        self.run_script("--no-figures", "--no-auto-crop", "--ocr-lang", "eng", "-f", "-o", output, page)
        with zipfile.ZipFile(output) as archive:
            self.assertFalse([name for name in archive.namelist() if "media" in name])

    def test_ruled_tables_become_word_tables(self):
        page = make_table_page(self.work / "tables.png")
        after = self.work / "after.png"
        make_page(["Preface xi", "", "", "Nothing to count on this page, only words and more words.",
                   "They keep each other company until the evening."]).save(after)
        output = self.work / "tables.docx"
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page, after)
        self.assertIn("Tablolar: 2 tanesi yeniden kuruldu", result.stderr)
        self.assertNotIn("Şekiller", result.stderr)
        with zipfile.ZipFile(output) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        body = document.find(f"{WORD}body")
        tables = body.findall(f"{WORD}tbl")

        def cells(table):
            return [["\n".join("".join(p.itertext()) for p in cell.iter(f"{WORD}p")) for cell in row.iter(f"{WORD}tc")]
                    for row in table.iter(f"{WORD}tr")]

        self.assertEqual(cells(tables[0]), [
            ["TABLE 1 Harbor traffic"], ["Port", "Ships", "Cranes"], ["Bergen", "4811", "12"], ["Cadiz", "9.5", "7"],
            ["Genoa", "307", "25"], ["Izmir", "6240", "31"]])
        self.assertEqual([span.get(f"{WORD}val") for span in tables[0].iter(f"{WORD}gridSpan")], ["3"])
        # Numbers stay at the right; rows without a rule between them get none.
        genoa = list(tables[0].iter(f"{WORD}tr"))[4]
        self.assertEqual([side.get(f"{WORD}val") for side in genoa.iter(f"{WORD}jc")], ["right", "right"])
        self.assertEqual({edge.get(f"{WORD}val") for edge in genoa.iter(f"{WORD}top")}, {"nil"})
        self.assertEqual(cells(tables[1]), [
            ["Kind", "What it means"], ["Fruit", "Whatever grows on trees and falls down when nobody is looking"],
            ["", "Also berries"], ["Stone", "Everything else"]])
        self.assertEqual([merge.get(f"{WORD}val") for merge in tables[1].iter(f"{WORD}vMerge")], ["restart", None])
        # The text around them is not in twice, and Word finds a paragraph after each table.
        outside = " ".join("".join(p.itertext()) for p in body.findall(f"{WORD}p"))
        self.assertNotIn("Bergen", outside)
        self.assertIn("nobody has checked", outside)
        children = list(body)
        for table in tables:
            self.assertEqual(children[children.index(table) + 1].tag, f"{WORD}p")

    def test_columns_without_rules_make_a_table_too(self):
        page = make_open_table_page(self.work / "open.png")
        output = self.work / "open.docx"
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page)
        self.assertIn("Tablolar: 2 tanesi yeniden kuruldu", result.stderr)
        with zipfile.ZipFile(output) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        weights, steps = document.iter(f"{WORD}tbl")

        def cells(table):
            return [[" ".join("".join(p.itertext()) for p in cell.iter(f"{WORD}p")) for cell in row.iter(f"{WORD}tc")]
                    for row in table.iter(f"{WORD}tr")]

        self.assertEqual(cells(weights), [
            ["", "", "Weight"], ["Animal", "Count", "Least", "Most"], ["Heron", "4811", "12", "318"],
            ["Badger", "95", "7", "204"], ["Weasel", "307", "25", "96"], ["Marten", "62", "31", "35"]])
        self.assertEqual([span.get(f"{WORD}val") for span in weights.iter(f"{WORD}gridSpan")], ["2"])
        # Its rules are drawn, the unseen ones between the columns are not.
        heron = list(weights.iter(f"{WORD}tr"))[2]
        self.assertNotIn("nil", {edge.get(f"{WORD}val") for edge in heron.iter(f"{WORD}top")})
        self.assertEqual({edge.get(f"{WORD}val") for edge in heron.iter(f"{WORD}left")}, {"nil"})
        self.assertEqual([side.get(f"{WORD}val") for side in heron.iter(f"{WORD}jc")], ["right"] * 3)
        self.assertEqual(cells(steps), [
            ["Step", "Reason"], ["First", "Given in the text above, together with all of its parts"],
            ["Second", "Follows from the first"], ["Third", "Nobody remembers"]])
        # Contents keep their dots and tabs.
        entry = next(p for p in document.iter(f"{WORD}p") if "badgers" in "".join(p.itertext()))
        self.assertEqual([tab.get(f"{WORD}leader") for tab in entry.iter(f"{WORD}tab") if tab.get(f"{WORD}val") == "right"], ["dot"])

    def test_exam_questions_are_read_column_by_column_with_their_blanks(self):
        page = make_exam_page(self.work / "exam.png")
        output = self.work / "exam.md"
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page)
        self.assertIn("İki sütun, sırayla okundu", result.stderr)
        self.assertIn("Doldurulacak boşluk: 8", result.stderr)
        text = re.sub(r"\s+", " ", output.read_text(encoding="utf-8").replace("\\", ""))
        self.assertNotIn("|", text)
        # The left column to its end, then the right one.
        places = [text.index(sentence) for sentence in (
            "The badger ——— its hat in the river, and nobody ——— to look for it.", "A) has lost / wanted", "B) loses / was wanting",
            "Every heron ——— for the ferry that ——— an hour ago.", "A) waits / left",
            "The ghost ——— the piano while we ——— our soup.", "A) played / were eating",
            "No letter ——— since the postman ——— a duck.", "B) arrives / becomes")]
        self.assertEqual(places, sorted(places))

    def test_question_numbers_are_read_in_the_margin_of_their_column(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        args = types.SimpleNamespace(tesseract=shutil.which("tesseract"), ocr_lang="eng", ocr_timeout=60)
        page = Image.new("RGB", (1300, 1700), (225, 225, 220))
        draw = ImageDraw.Draw(page)
        font = ImageFont.truetype(FONT, 26)
        words, options = [], []
        for number in range(4):
            left, top = 150 + 610 * (number // 2), 150 + 720 * (number % 2)
            draw.text((left - 60, top), f"{number + 6}.", font=font, fill=(190, 90, 130))  # pale, and in color
            for row, letter in enumerate("ABC"):
                y = top + 46 * (row + 2)
                draw.text((left, y), f"{letter})", font=font, fill="black")
                options.append((f"{letter})", left / 1300, y / 1700, 0.02, 0.014, ("1", str(number), "1", str(row))))
        # Print from the back of the sheet beside a number is none.
        draw.text((90, 500), "3.", font=font, fill=(205, 205, 200))
        # One was read as another number, one with a comma, and two are missing. '20th' stands on the page before this one.
        words = [("4.", 90 / 1300, 155 / 1700, 0.024, 0.012, ("1", "9", "1", "1")), ("7,", 90 / 1300, 875 / 1700, 0.024, 0.012, ("1", "9", "1", "2")),
                 ("20th", 5 / 1300, 155 / 1700, 0.02, 0.012, ("1", "8", "1", "1")), *options]
        read = engine["question_numbers"](words, np.asarray(page), (0.05, 0.95, 0.5, 0.0), 19, args, 150)
        self.assertEqual([word for word in read if word[0][0].isupper()], options)
        numbers = sorted((word for word in read if not word[0][0].isupper()), key=lambda word: (word[1] > 0.5, word[2]))
        self.assertEqual([word[0] for word in numbers], ["6.", "7.", "8.", "9."])
        self.assertEqual(numbers[0][5], ("1", "9", "1", "1"))
        # Without answers to show where the margin is, nothing changes.
        self.assertEqual(engine["question_numbers"](words[:5], np.asarray(page), (0.05, 0.95, 0.5, 0.0), 19, args, 150), words[:5])

    def test_letters_below_each_other_are_no_rule_between_columns(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        for text in ("the haunted rectangle signs a lease and leaves", "a small ghost will still fall ill in the hall", "Iliad Iliad Iliad Iliad Iliad Iliad Iliad"):
            for pitch in (40, 46, 54):
                page = Image.new("RGB", (1100, 1500), "white")
                pen, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 32)
                for y in range(100, 1400, pitch):
                    pen.text((130, y), text, font=font, fill="black")
                self.assertIsNone(engine["column_rule"](engine["reading_view"](np.asarray(page))), (text, pitch))
        page = np.asarray(Image.open(make_exam_page(self.work / "exam.png")))
        self.assertAlmostEqual(engine["column_rule"](engine["reading_view"](page))[2], 0.5, delta=0.01)

    def test_glued_words_are_parted_where_the_photo_shows_a_gap(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        if "eng" not in engine["spellers"]("eng"):
            self.skipTest("no dictionary")
        image = Image.new("L", (900, 320), 255)
        pen = ImageDraw.Draw(image)
        font = ImageFont.truetype(FONT, 40)
        found = []
        for row, (printed, read) in enumerate((("had found", "hadfound"), ("foodborne", "foodborne"), ("Domitia", "Domitia"), ("into", "into"), ("onland", "onland"))):
            pen.text((20, 10 + 60 * row), printed, font=font, fill=0)
            left, top, right, bottom = pen.textbbox((20, 10 + 60 * row), printed, font=font)
            found.append((read, left / 900, top / 320, (right - left) / 900, (bottom - top) / 320, ("1", "1", "1", str(row))))
        words = engine["run_together"](found, np.asarray(image), "eng")
        self.assertEqual([word[0] for word in words], ["had", "found", "foodborne", "Domitia", "into", "onland"])
        self.assertLess(words[0][1] + words[0][3], words[1][1])

    def test_truth_tables_are_tables_and_karnaugh_maps_pictures(self):
        output = self.work / "logic.docx"
        for hand in (False, True):
            with self.subTest(hand=hand):
                result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-f", "-o", output, make_logic_page(self.work / "logic.png", hand))
                self.assertIn("Tablolar: 1 tanesi", result.stderr)
                self.assertIn("Şekiller: 1 tanesi", result.stderr)
                with zipfile.ZipFile(output) as archive:
                    document = ElementTree.fromstring(archive.read("word/document.xml"))
                    picture = Image.open(io.BytesIO(archive.read(next(name for name in archive.namelist() if "media/" in name))))
                table, = document.iter(f"{WORD}tbl")
                rows = [["".join(cell.itertext()) for cell in row.iter(f"{WORD}tc")] for row in table.iter(f"{WORD}tr")]
                self.assertEqual(rows[1:], [list(f"{i:03b}{int(i in (1, 3, 7))}") for i in range(8)])
                self.assertEqual("".join(rows[0]).lower(), "xyzf")
                # The whole map, with what stands along its sides, and no hand.
                self.assertTrue(1.2 < picture.width / picture.height < 2.4, picture.size)
                text = " ".join("".join(document.itertext()).split())
                for words in ("hem 0 hem 1 olabilir", "Below the frame the prose goes on, and every word", "of it has to be there in the end."):
                    self.assertIn(words, text)

    def test_digit_shapes_tell_zeros_ones_and_boxes(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        serif = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"

        def shapes(text, font=FONT):
            page = Image.new("L", (300, 90), 255)
            ImageDraw.Draw(page).text((20, 20), text, fill=0, font=ImageFont.truetype(font, 34))
            bare = np.asarray(page)
            stats = engine["cv2"].connectedComponentsWithStats((bare < 170).astype(np.uint8), 8)[2][1:]
            return engine["digit_shapes"]({"marks": [(x, y, wide, tall) for x, y, wide, tall, _ in stats.tolist()]}, bare, 18)

        for font in (FONT, *(serif,) * Path(serif).is_file()):
            self.assertEqual([shapes(text, font) for text in ("0", "1", "0110")], ["0", "1", "0110"])
            for text in "23456789fx7":
                self.assertIsNone(shapes(text, font), text)
        self.assertEqual(shapes("\u25af"), "□")

    def test_pale_and_climbing_rules_are_rules(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        page = Image.new("L", (900, 700), 250)
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 20)
        for i in range(8):
            draw.text((60, 40 + 34 * i), "Words on a line, nothing but words, ordinary words", fill=30, font=font)
        draw.line((60, 400, 800, 400), fill=205, width=2)
        draw.line((60, 520, 460, 498), fill=30, width=2)
        draw.text((60, 560), "More words under the rules, and an end.", fill=30, font=font)
        clean = np.asarray(page)
        ink = (clean < 170).astype(np.uint8)
        found = engine["ruled_lines"](ink | engine["hairlines"](clean, 15, False), 15, False)
        self.assertEqual(sorted(round((line[0] + line[1] * line[2]) / 20) for line in found), [20, 26], found)
        self.assertTrue(all(line[3] - line[2] > 350 for line in found), found)

    def test_ticks_dashes_and_columns_that_count(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()

        def shapes(strokes):
            page = Image.new("L", (300, 90), 255)
            draw = ImageDraw.Draw(page)
            for stroke in strokes:
                draw.line(stroke, fill=0, width=4, joint="curve")
            bare = np.asarray(page)
            stats = engine["cv2"].connectedComponentsWithStats((bare < 170).astype(np.uint8), 8)[2][1:]
            return engine["digit_shapes"]({"marks": [(x, y, wide, tall) for x, y, wide, tall, _ in stats.tolist()]}, bare, 24)

        self.assertEqual(shapes([[(20, 36), (28, 48), (48, 20)]]), "\u2713")
        self.assertIsNone(shapes([[(20, 20), (33, 48), (46, 20)]]), "a v is no tick")
        self.assertIsNone(shapes([[(20, 20), (46, 48)], [(20, 48), (46, 20)]]), "an x is no tick")
        self.assertEqual(shapes([[(20, 34), (32, 34)], [(70, 20), (70, 48)], [(110, 34), (122, 34)]]), "- 1 -")

        def lines(*texts):
            return [{"text": text, "x0": 10, "x1": 30, "y0": 40 * i, "y1": 40 * i + 20, "doubt": True} for i, text in enumerate(texts)]

        column = lines("\u2713", "v", "\u2713", "word")
        engine["mend_ticks"](column)
        self.assertEqual([line["text"] for line in column], ["\u2713"] * 3 + ["word"])
        column, formulas = lines("m_0", "m1", "m2", "ms", "m4", "mo", "m_6", "total"), []
        engine["mend_counting"](column, formulas, 400, 100)
        self.assertEqual([formula[2] for formula in formulas], [f"m _ {{ {i} }}" for i in range(7)])
        # The s is not a 3 and the o not a 5; those are guesses, and marked as such.
        self.assertEqual([formula[3] for formula in formulas], [1.0, 1.0, 1.0, 0.5, 1.0, 0.5, 1.0])
        self.assertEqual(column[-1]["text"], "total")
        # What does not count is left alone.
        column, formulas = lines("m0", "m0", "m7", "m2", "m2", "m9"), []
        engine["mend_counting"](column, formulas, 400, 100)
        self.assertEqual(formulas, [])

    def test_white_on_dark_is_turned_for_the_readers(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        page = make_page(["", "", "Prose goes on under the box, line after line,", "until there is enough of it to tell",
                          "how tall a letter is on this page."] + ["More of it, and more of it again."] * 6, size=(1240, 900))
        plain = np.asarray(page.convert("RGB"))
        self.assertIs(engine["without_dark_boxes"](plain), plain)
        draw = ImageDraw.Draw(page)
        draw.rectangle((90, 80, 420, 140), fill=(50, 50, 60))
        draw.text((110, 88), "Theorem 5.18", fill="white", font=ImageFont.truetype(FONT, 34))
        # A dark picture has nothing to say.
        draw.rectangle((700, 80, 1000, 140), fill=(50, 50, 60))
        boxed = np.asarray(page.convert("RGB"))
        turned = engine["without_dark_boxes"](boxed)
        self.assertGreater(turned[80:140, 90:420].mean(), 180)
        self.assertLess(turned[80:140, 90:420].min(), 90)
        self.assertTrue((turned[:, 600:] == boxed[:, 600:]).all())
        self.assertTrue((turned[180:] == boxed[180:]).all())

    def test_a_title_beside_text_goes_to_its_picture(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def line(y, *words):
            return engine["measure_line"]({"words": [{"text": text, "x0": x0, "x1": x1, "y0": y, "y1": y + 20} for text, x0, x1 in words]})

        prose = [("prose", 50, 200), ("goes", 210, 300), ("on", 310, 400)]
        lines = [line(100, *prose, ("Set", 520, 570), ("A", 580, 595)), *(line(140 + 40 * i, *prose) for i in range(4))]
        figures = [((0.5, 0.13, 0.7, 0.3), None)]
        titles = engine["take_titles"](lines, figures, (1000, 1000), 20)
        self.assertEqual([(number, [word["text"] for word in words]) for number, words in titles], [(0, ["Set", "A"])])
        self.assertEqual([word["text"] for word in lines[0]["words"]], ["prose", "goes", "on"])
        self.assertEqual(lines[0]["x1"], 400)
        # No text beside the picture, no title taken out of a line.
        lines = [line(100, *prose, ("Set", 520, 570))]
        self.assertEqual(engine["take_titles"](lines, figures, (1000, 1000), 20), [])

    def test_ones_in_formulas_are_not_ells(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        mend = engine["ones_not_ells"]
        self.assertEqual(mend(["m _ { l 4 }", "x _ { 0 } + x _ { l }", "n - l"]), ["m _ { 1 4 }", "x _ { 0 } + x _ { 1 }", "n - 1"])
        # Where l is a name it stays one.
        self.assertEqual(mend([r"\sum _ { l = 0 }", "n - l", "x _ { 0 } x _ { l }"]), [r"\sum _ { l = 0 }", "n - l", "x _ { 0 } x _ { l }"])
        self.assertEqual(mend([r"\ln x", r"\mathrm { l o g } x", "a _ { l }"]), [r"\ln x", r"\mathrm { l o g } x", "a _ { l }"])

    def test_what_shines_through_is_not_read(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        lines = [f"Line {i} of the front, as black as print can be" for i in range(8)]
        front = make_page([line for text in lines for line in (text, "")], size=(1240, 1000)).convert("L")
        back = make_page([line for text in lines for line in ("", text)], size=(1240, 1000)).convert("L").transpose(Image.FLIP_LEFT_RIGHT)
        sheet = np.minimum(np.asarray(front), 255 - (255 - np.asarray(back).astype(int)) // 4).astype(np.uint8)
        clean = engine["without_back_side"](sheet, 25)
        self.assertLess(np.abs(clean.astype(int) - np.asarray(front)).mean(), 0.3)
        self.assertGreater(np.abs(sheet.astype(int) - np.asarray(front)).mean(), 1)
        # A page that is pale all over is only pale.
        pale = 255 - (255 - np.asarray(front)) // 4
        self.assertTrue((engine["without_back_side"](pale, 25) == pale).all())
        # And words that were read there all the same.
        words = [(f"w{i}{j}", 0.1 + 0.15 * j, 0.05 + 0.1 * i, 0.1, 0.03, (str(i),)) for i in range(8) for j in range(5)]
        gray = np.full((1000, 1000), 240, np.uint8)
        for i, (_, x, y, wide, tall, _) in enumerate(words):
            gray[int(y * 1000) + 5:int((y + tall) * 1000) - 5, int(x * 1000) + 5:int((x + wide) * 1000) - 5] = 190 if i == 17 else 60 if i % 2 else 100
        self.assertEqual(engine["without_shine_through"](words, gray), words[:17] + words[18:])

    def test_boxes_joined_by_arrows_are_a_picture(self):
        page = make_page(["A few boxes, one above the other, with arrows", "between them, are a drawing and no table."], size=(1240, 1300))
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 30)
        for i, text in enumerate(("The next layer", "Collecting", "Detecting", "Folding")):
            y = 300 + 170 * i
            draw.rectangle((380, y, 860, y + 90), outline="black", width=3)
            draw.text((500, y + 26), text, fill="black", font=font)
            if i:
                draw.line((620, y - 80, 620, y), fill="black", width=5)
                draw.polygon([(620, y - 78), (605, y - 40), (635, y - 40)], fill="black")
        for x in (380, 860):
            draw.line((x, 300, x, 900), fill="black", width=3)
        draw.text((90, 1000), "Below the drawing the text goes on as if nothing were.", fill="black", font=ImageFont.truetype(FONT, 34))
        page.save(self.work / "boxes.png")
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", self.work / "boxes.docx", self.work / "boxes.png")
        self.assertIn("Şekiller: 1 tanesi", result.stderr)
        self.assertNotIn("Tablolar", result.stderr)

    def test_running_heads_settle_each_other(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def paragraph(text, zone=None, top=0.02):
            found = {"text": text, "heading": 0, "formulas": [], "align": None, "left": 0, "first": 0, "before": 0, "tabs": [],
                     "styles": [], "doubts": [], "hints": [], "colors": [], "box": (0, top, 0.4, top + 0.02), "words": []}
            return dict(found, zone=zone) if zone else found

        def settled(*heads):
            pages = [[head, paragraph("Some text below it.", top=0.3)] for head in heads]
            return [next((p["text"] for p in page if p.get("zone") == "header"), None) for page in engine["joined_pages"](pages, False)]

        self.assertEqual(settled(paragraph("DEEP WATERS", "header"), paragraph("pEEP WATERS", "header"), paragraph("DEEP WATERS", "header"),
                                 paragraph("DEEP VVATERS"), paragraph("CHAPTER 9", "header"), paragraph("CHAPTER 9"), paragraph("CHAPTER \ue000"),
                                 paragraph("A title of its own")),
                         ["DEEP WATERS"] * 4 + ["CHAPTER 9"] * 3 + [None])
        # Numbers are the business of each page, and what a person wrote is not touched.
        self.assertEqual(settled(paragraph("Birds 11", "header"), paragraph("Birds 12", "header"), paragraph("Birbs 13", "header"),
                                 dict(paragraph("Birbs 14", "header"), fixed=True)), ["Birds 11", "Birds 12", "Birds 13", "Birbs 14"])

        def doubtful(text, *words, **more):
            return dict(paragraph(text, **more), doubts=[(text.index(word), text.index(word) + len(word), "?") for word in words])

        # A logo beside the title is another word each time. Left and right pages vote on it
        # together, and whoever read it as a formula has a vote too.
        logo = dict(paragraph("Of Small Singing Birds\t\ue000", top=0.13), formulas=[((0, 0, 0, 0), False, r"\frac { n o b e l } { \sim }", 1.0)])
        self.assertEqual(settled(doubtful("yobel The Great Book of Birds", "yobel"), doubtful("Of Small Singing Birds\tnobel.", "nobel."),
                                 doubtful("Zr The Great Book of Birds", "Zr"), logo, doubtful("nobel The Great Book of Birds", "nobel"),
                                 doubtful("Of Small Singing Birds\thohj", "hohj"), paragraph("motels The Great Book of Birds"),
                                 doubtful("Of Small Singing Birds\tnobel", "nobel")),
                         ["nobel The Great Book of Birds", "Of Small Singing Birds nobel"] * 4)
        # What Tesseract was sure of stays, and so does a title that is there only once.
        self.assertEqual(settled(paragraph("Eggs A Book of Birds 3", "header"), paragraph("Nests A Book of Birds 5", "header"),
                                 paragraph("Nests A Book of Birds 7", "header"), paragraph("Songs of the Sea 9", "header")),
                         ["Eggs A Book of Birds 3", "Nests A Book of Birds 5", "Nests A Book of Birds 7", "Songs of the Sea 9"])
        # Nor does a number get lost where the word beside it changes.
        self.assertEqual(settled(*(doubtful(f"The Great Book of Birds {logo} {number}", logo, zone="header")
                                   for number, logo in ((21, "nobel"), (23, "hj"), (25, "nobel"), (27, "nobel")))),
                         [f"The Great Book of Birds nobel {number}" for number in (21, 23, 25, 27)])
        # Spoiled in another way on each page: the text of the book knows the word.
        pages = [[doubtful(text, text.split()[0], zone="header"), paragraph("Many feathers were found.", top=0.3)]
                 for text in ("pEATHERS TODAY", "FEATHERS TODAY", "yEATHERS TODAY", "gFATHERS TODAY")]
        self.assertEqual([page[0]["text"] for page in engine["joined_pages"](pages, False)], ["FEATHERS TODAY"] * 4)
        # A crumb of the logo on a line of its own goes; exercises at the top of pages are no heads.
        crumb = doubtful("2h", "2h", top=0.03)
        pages = [[paragraph("The Great Book"), crumb, paragraph("Text.", top=0.3)], [paragraph("The Great Book"), paragraph("Text.", top=0.3)],
                 [paragraph("The Great Book"), paragraph("Text.", top=0.3)]]
        self.assertEqual([p["text"] for p in engine["joined_pages"](pages, False)[0]], ["Text.", "The Great Book"])
        self.assertEqual(settled(*(paragraph(f"Exercise 5.{number}") for number in range(1, 5))), [None] * 4)

        def picture(about, box=(0.01, 0.01, 0.41, 0.05)):
            return dict(paragraph(""), box=box, pictures=[{"about": about, "data": b"", "size": [9, 9]}])

        # A bent head that was taken for a picture stands where the others stand.
        left, right = paragraph("DEEP WATERS", "header"), dict(paragraph("CHAPTER 9", "header"), box=(0.5, 0.02, 0.7, 0.04))
        around = [left, right, None, right, left, right]
        for drawn, found in ((picture("yEEP WAT"), "DEEP WATERS"), (picture(""), "DEEP WATERS"), (picture("Softmax output"), None),
                             (picture("", (0.01, 0.01, 0.41, 0.2)), None), (picture("", (0.3, 0.01, 0.9, 0.05)), None)):
            with self.subTest(drawn["pictures"][0]["about"], box=drawn["box"]):
                self.assertEqual(settled(*(head or drawn for head in around))[2], found)
        # The page number of a neighbor is not the page number here.
        self.assertEqual(settled(paragraph("DEEP WATERS 11", "header"), picture(""), paragraph("DEEP WATERS 15", "header"))[1], "DEEP WATERS")

    def test_a_column_of_digits_has_no_room_for_a_j(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def mended(texts, shapes):
            lines = [{"text": text, "doubt": False} for text in texts]
            engine["mend_digits"](lines, shapes)
            return [line["text"] for line in lines]

        self.assertEqual(mended(["J", "0", "185", "1", "J", "0"], ["1", "0", "1", "1", "1", "0"]), ["J", "0", "1", "1", "1", "0"])
        self.assertEqual(mended(["x", "0", "7", "1", "1", "□"], [None, "0", "1", "1", "1", "□"]), ["x", "0", "7", "1", "1", "□"])
        self.assertEqual(mended(["x", "J", "K", "1"], [None, "1", None, "1"]), ["x", "J", "K", "1"])

    def test_limits_go_back_under_their_sum(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        total, below, other = (100, 100, 500, 140, True), (200, 142, 300, 158, True), (100, 300, 200, 320, False)
        self.assertEqual(engine["with_limits"]([total, below, other], 20), [(100, 100, 500, 158, True), other])
        self.assertEqual(engine["with_limits"]([total, other], 20), [total, other])
        # A box as wide as the sum itself, with only its limits in it; and one full of letters.
        engine["load_dependencies"]()
        page = engine["np"].full((400, 600), 255, engine["np"].uint8)
        page[145:165, 260:310] = 0
        wide = (120, 142, 480, 184, False)
        self.assertEqual(engine["with_limits"]([total, wide], 20, page), [(100, 100, 500, 184, True)])
        page[145:180, 130:470:9] = 0
        self.assertEqual(engine["with_limits"]([total, wide], 20, page), [total, wide])

    def test_an_arrow_head_is_a_blunt_triangle_and_no_wedge(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()

        def heads(*corners):
            page = Image.new("L", (200, 200), 0)
            draw = ImageDraw.Draw(page)
            draw.line((100, 20, 100, 80), fill=1, width=3)
            draw.polygon(corners, fill=1)
            return engine["arrow_heads"](engine["np"].asarray(page).copy(), 15)

        self.assertEqual(len(heads((88, 80), (112, 80), (100, 110))), 1)
        self.assertEqual(len(heads((91, 80), (109, 80), (112, 82), (100, 110))), 1)
        self.assertEqual(heads((92, 80), (108, 80), (103, 118), (97, 118)), [])
        self.assertEqual(heads((88, 80), (112, 80), (112, 104), (88, 104)), [])

    def test_a_page_that_dives_into_the_binding_is_flattened(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        np, height = engine["np"], 40

        def sunk(x):
            # Nearly flat, but for the last few letters.
            return 12 * (x / 1000) ** 2 + 1.2 * height * np.exp((x - 1000) / 50)

        xs = np.arange(0.0, 1001.0, 20.0)
        bend, _ = engine["fit_bend"]([(xs, 100.0 * i + sunk(xs)) for i in range(1, 31)], height)
        for x in (900.0, 960.0, 1000.0):
            found = bend(np.array([x]), np.array([1500.0]))[0] - bend(np.array([500.0]), np.array([1500.0]))[0]
            self.assertLess(abs(found - (sunk(x) - sunk(500.0))), 0.12 * height)

    def test_a_lone_one_does_not_vanish(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        letter = (0.01, 0.01)

        def line(*texts):
            return [(text, i / 10, 0.1, wide, tall, ("1",)) for i, (text, wide, tall) in enumerate(texts)]

        def read(*texts):
            return [word[0] for word in engine["lone_signs"](line(*texts), letter)]

        prose = ("hem", 0.04, 0.014), ("de", 0.03, 0.014)
        self.assertEqual(read(*prose, ("|", 0.005, 0.014), ("O", 0.009, 0.014), ("/", 0.012, 0.019)), ["hem", "de", "1", "0", "f"])
        # A rule is thin, a bar in a formula tall, a slash low, and an O of its own wide.
        self.assertEqual(read(*prose, ("|", 0.0015, 0.014), ("|", 0.004, 0.022), ("/", 0.007, 0.014), ("O", 0.016, 0.014)), ["hem", "de", "|", "|", "/", "O"])
        self.assertEqual(read(("|", 0.005, 0.014), ("O", 0.009, 0.014)), ["|", "O"])
        # Where a line bends the box is too large; then the ink in it decides.
        engine["load_dependencies"]()
        long = [(f"word{i}", 0.1 * i, 0.1, 0.09, 0.014, ("1",)) for i in range(8)]
        bent = [*long[:4], ("|", 0.4, 0.093, 0.012, 0.027, ("1",)), *((text, x + 0.02, *rest) for text, x, *rest in long[4:])]
        for low, high, expected in ((1000, 1140, "1"), (800, 1400, "|")):
            page = np.full((10000, 10000), 230, np.uint8)
            page[low:high, 4040:4075] = 40
            self.assertEqual(engine["lone_signs"](bent, letter, page)[4][0], expected)

    def test_the_next_page_stays_out(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        page = [(f"word{j}", 0.1 + 0.15 * j, 0.1 + 0.05 * i, 0.13, 0.02, (str(i),)) for i in range(8) for j in range(5)]
        ends = [(f"cut{i}", 0.92, 0.12 + 0.07 * i, 0.079, 0.02, ("9", str(i))) for i in range(5)]
        self.assertEqual(engine["without_neighbors"](page + ends), page)
        # Page numbers of a contents page end before the rim, and stay.
        numbers = [(str(i), 0.92, 0.1 + 0.05 * i, 0.03, 0.02, (str(i),)) for i in range(8)]
        self.assertEqual(engine["without_neighbors"](page + numbers), page + numbers)
        # The numbers of a list in the margin go with their page, not with the one before it.
        hanging = [(f"{i + 1}.", 0.06, 0.1 + 0.15 * i, 0.02, 0.02, ("8", str(i))) for i in range(3)]
        before = [(f"cut{i}", 0.0, 0.12 + 0.07 * i, 0.03, 0.02, ("9", str(i))) for i in range(5)]
        lines = [(f"line{i}", 0.1, 0.1 + 0.05 * i, 0.73, 0.02, (str(i),)) for i in range(8)]
        self.assertEqual(engine["without_neighbors"](lines + hanging + before), lines + hanging)
        # On the right they are those of the next page.
        following = [(f"{i + 1}.", 0.88, 0.1 + 0.15 * i, 0.02, 0.02, ("8", str(i))) for i in range(3)]
        after = [(f"cut{i}", 0.95, 0.12 + 0.07 * i, 0.05, 0.02, ("9", str(i))) for i in range(5)]
        self.assertEqual(engine["without_neighbors"](lines + following + after), lines)

    def test_a_hand_is_not_the_page_but_a_colored_light_is(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        across = np.linspace(0, 1, 600)[None, :, None]
        yellow, violet = np.array([235, 215, 170.0]), np.array([150, 135, 175.0])
        lit = np.repeat(yellow + (violet - yellow) * np.clip(2.5 * across - 1.2, 0, 1), 800, axis=0).astype(np.uint8)
        self.assertEqual(float(engine["off_page"](lit).mean()), 0.0)
        engine["cv2"].ellipse(lit, (0, 500), (80, 120), 0, 0, 360, (190, 130, 105), -1)
        chart = engine["off_page"](lit)
        self.assertGreater(engine["share_in"](chart, (0, 0.55, 0.08, 0.7)), 0.9)
        # In its own shadow a hand is hardly more colorful than the paper, but still red.
        engine["cv2"].ellipse(lit, (0, 200), (80, 120), 0, 0, 360, (92, 74, 66), -1)
        self.assertGreater(engine["share_in"](engine["off_page"](lit), (0, 0.18, 0.08, 0.32)), 0.9)
        self.assertEqual(engine["share_in"](chart, (0.3, 0, 1, 1)), 0.0)

    def test_the_page_beside_it_is_painted_over(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        lines = [f"Line {i} of a page that lies open on the desk" for i in range(24)]
        page = np.asarray(make_page(lines, size=(1240, 1400)).convert("RGB"))
        other = np.asarray(make_page([f"words {i} from over there" for i in range(24)], size=(1240, 1400)).convert("RGB"))[:, 380:640]
        # The next page lies in the shade up to the fold.
        photo = np.concatenate([(other * 0.72).astype(np.uint8), page], axis=1)
        clean = engine["without_next_page"](photo)
        self.assertGreater(clean[60:-60, 20:230].min(), 150)
        self.assertTrue((clean[:, 280:] == photo[:, 280:]).all())
        # What is found over there is no table or drawing of this page.
        painted, wide = (clean != photo).any(axis=2), photo.shape[1]
        self.assertGreater(engine["share_painted"]((0, 0.1, 230 / wide, 0.9), painted), 0.4)
        self.assertLess(engine["share_painted"]((200 / wide, 0.1, 0.9, 0.9), painted), 0.1)
        mirrored = engine["without_next_page"](np.ascontiguousarray(photo[:, ::-1]))
        self.assertGreater(mirrored[60:-60, -230:-20].min(), 150)
        # A shadow that falls across the lines is no fold.
        shaded = page.copy()
        shaded[:, :300] = (shaded[:, :300] * 0.72).astype(np.uint8)
        self.assertTrue((engine["without_next_page"](shaded) == shaded).all())

    def test_letters_squeezed_beside_the_fold_get_their_room_back(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        lines = [f"{i:02d} the quick brown fox jumps over the lazy dog while the other animals look on" for i in range(24)]
        page = np.asarray(make_page(lines, size=(1500, 1500), font_size=30).convert("RGB"))
        height = engine["letter_height"](engine["cv2"].cvtColor(page, engine["cv2"].COLOR_RGB2GRAY))
        same, share = engine["widen_ends"](page, height)
        self.assertEqual((share, same.shape), (1.0, page.shape))
        ink = np.flatnonzero((page < 100).any(axis=(0, 2)))
        width = 1 - 0.6 * np.exp(-np.maximum(np.arange(page.shape[1]) - ink[0], 0) / (7 * height))
        room = np.cumsum(width)
        source = np.interp(np.arange(int(room[-1])), room, np.arange(len(room))).astype(np.float32)
        across, down = np.meshgrid(source, np.arange(len(page), dtype=np.float32))
        squeezed = engine["cv2"].remap(page, across, down, engine["cv2"].INTER_AREA)
        wider, share = engine["widen_ends"](squeezed, height)
        self.assertLess(share, 0.65)
        was, narrow, now = (np.ptp(np.flatnonzero((image < 100).any(axis=(0, 2)))) for image in (page, squeezed, wider))
        self.assertLess(abs(was - now), 0.6 * (was - narrow))

    def test_program_code_stays_program_code(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        code = ["1.  library IEEE;", "2.  use IEEE.STD_LOGIC_1164.ALL;", "3.", "4.  entity counter is", "5.      Port (",
                "6.          clk : in std_logic;", "7.          rst : in std_logic;", "8.          sum : out std_logic_vector(3 downto 0)",
                "9.      );", "10. end counter;"]
        page = Image.new("RGB", (1240, 1200), "white")
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 30)
        prose = ["The counter below is written in a language for hardware.", "Its lines are numbered, and its spaces mean something."]
        for y, text in zip((60, 110, 960, 1010), prose * 2):
            draw.text((90, y), text, fill="black", font=font)
        draw.rectangle((80, 200, 1160, 900), outline="black", width=3)
        mono = ImageFont.truetype(MONO, 30)
        for i, line in enumerate(code):
            draw.text((110, 230 + 64 * i), line, fill="black", font=mono)
        found = engine["find_code"](engine["reading_view"](np.asarray(page)))
        self.assertEqual(len(found), 1)
        for side, expected in zip(found[0]["box"], (80 / 1240, 200 / 1200, 1160 / 1240, 900 / 1200)):
            self.assertLess(abs(side - expected), 0.01)
        self.assertFalse(engine["find_code"](engine["reading_view"](np.asarray(make_page(prose * 8, size=(1240, 1000))))))
        page.save(self.work / "code.png")
        result = self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", self.work / "code.md", self.work / "code.png")
        self.assertIn("Program kodu: 1 parça", result.stderr)
        text = (self.work / "code.md").read_text(encoding="utf-8")
        self.assertIn("```\n" + "\n".join(code) + "\n```", text)
        self.assertIn("written in a language", text)
        self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", self.work / "code.docx", self.work / "code.png")
        with zipfile.ZipFile(self.work / "code.docx") as document:
            body = document.read("word/document.xml").decode()
        self.assertIn('<w:t xml:space="preserve">8.          sum : out std_logic_vector(3 downto 0)</w:t>', body)
        self.assertIn("Courier New", body)

    def test_prose_around_an_ornament_is_no_program_code(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        prose = ["Herkesin eşit ve özgür olduğu inancı ve hepsinden çok", "doğayı bilip anlayarak yaşamaya çalışmasıyla, her şeyin",
                 "değişiminin ve var oluşunun ortasına insanı koymasıyla", "gösterişten uzak sade bir hayat yaşadığı söylenebilir."]
        page = Image.new("RGB", (1240, 1200), "white")
        draw, font, mono = ImageDraw.Draw(page), ImageFont.truetype(FONT, 30), ImageFont.truetype(MONO, 30)
        for i, text in enumerate(prose * 3):
            draw.text((110, 60 + 84 * i), text, fill="black", font=font)
            draw.text((110, 102 + 84 * i), "HxHxHxHxHxHxHxHx", fill="black", font=mono)
        self.assertFalse(engine["find_code"](engine["reading_view"](np.asarray(page))))

    def test_footnotes_hang_on_the_signs_in_the_text(self):
        page = Image.new("RGB", (1240, 1500), "white")
        draw, font, small, raised = ImageDraw.Draw(page), *(ImageFont.truetype(FONT, size) for size in (34, 27, 21))
        lines = ["Kitabın ilk sayfasında babamdan", "öğrendiklerimi yazdım, sonra annemden,", "en son da öğretmenlerimden gördüğüm", "iyilikleri birer birer anlattım.",
                 "Bunların hiçbiri kolay olmadı, ama", "hepsi de güzel birer hatıra oldu.", "Şimdi geriye dönüp bakınca yine", "aynı şeyleri yazardım diyorum."]
        signs = {0: "14", 1: "15", 3: "16", 7: "17"}
        for i, line in enumerate(lines):
            draw.text((140, 100 + 62 * i), line, fill="black", font=font)
            if i in signs:
                draw.text((143 + font.getlength(line), 97 + 62 * i), signs[i], fill="black", font=raised)
        draw.line((180, 1050, 700, 1050), fill="black", width=2)
        notes = ["Annius Verus, genç yaşta ölen babası.", "Domitia Lucilla, zengin bir ailenin kızı.", "Yunanca ve hitabet dersleri almıştır.", "Burada kendi kendine konuşuyor."]
        for i, note in enumerate(notes):
            draw.text((180, 1075 + 48 * i), note, fill="black", font=small)
            draw.text((135, 1075 + 48 * i), str(14 + i), fill="black", font=small)
        page.save(self.work / "notes.png")
        self.run_script("--no-auto-crop", "--ocr-lang", "tur", "-o", self.work / "notes.docx", self.work / "notes.png")
        with zipfile.ZipFile(self.work / "notes.docx") as document:
            body, foot = (document.read(f"word/{name}.xml").decode() for name in ("document", "footnotes"))
            for name in document.namelist():
                if name.endswith((".xml", ".rels")):
                    ElementTree.fromstring(document.read(name))
            self.assertIn("/word/footnotes.xml", document.read("[Content_Types].xml").decode())
        # Word counts these itself, from 14 on.
        self.assertEqual(re.findall(r'<w:footnoteReference w:id="(\d)"/>', body), ["1", "2", "3", "4"])
        self.assertIn('<w:numStart w:val="14"/>', body)
        self.assertNotIn("Domitia", body)
        self.assertIn("annemden,</w:t></w:r><w:r><w:rPr><w:vertAlign", body)
        self.assertIn("anlattım.</w:t></w:r><w:r><w:rPr><w:vertAlign", body)
        # A photo that ends right below the last note.
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        args = types.SimpleNamespace(tesseract="tesseract", ocr_lang="tur", ocr_timeout=60)
        found = engine["page_notes"](np.asarray(page.crop((0, 0, 1240, 1245))), args)
        self.assertEqual([sign for sign, _, before in found if before is None], ["¹⁴", "¹⁵", "¹⁶", "¹⁷"])
        for note, found in zip(notes, re.findall(r'<w:footnote w:id="\d">(.*?)</w:footnote>', foot)):
            self.assertIn("<w:footnoteRef/>", found)
            self.assertEqual(re.sub("<[^>]*>", "", found).strip(), note)

    def test_brackets_specks_and_edges_are_what_the_photo_says(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        page = Image.new("L", (1000, 700), 235)
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 44)
        words = []
        for i, (shown, read) in enumerate((("[7]", "(71"), ("(7)", "(7)"), ("[14]", "(14)"), ("(14)", "(14)"), ("[2]", "(21"), ("(2)", "(2)"))):
            draw.text((100, 60 + 100 * i), shown, fill=30, font=font)
            x0, y0, x1, y1 = draw.textbbox((100, 60 + 100 * i), shown, font=font)
            words.append((read, x0 / 1000, y0 / 700, (x1 - x0) / 1000, (y1 - y0) / 700, i))
        self.assertEqual([word[0] for word in engine["square_brackets"](words, np.asarray(page))], ["[7]", "(7)", "[14]", "(14)", "[2]", "(2)"])
        line = [(text, 0, 0, 0, 0, 0) for text in ("Rusticus”tan", "“Marcus", "Aurelius”un", "evlat”lık", "Severus”un", "Fronto*dan")]
        self.assertEqual([word[0] for word in engine["name_endings"](line)], ["Rusticus’tan", "“Marcus", "Aurelius”un", "evlat”lık", "Severus’un", "Fronto’dan"])

        def row(y, *texts, left=0.1, gap=0.012):
            for text in texts:
                yield text, left, y, 0.0115 * len(text), 0.016, (1, y)
                left += 0.0115 * len(text) + gap
        lines = ["Marcus Aurelius bu kitabı sefere çıktığı yıllarda yazdı, toplam", "12 kitaptan oluşan eserde kendi kendisine verdiği öğütleri topladı", "ve bunları kimse okusun diye yazmadı, yalnızca kendisi içindi."]
        words = [("eae", 0.4, 0.0, 0.04, 0.009, (0, 0)), *(word for i, text in enumerate(lines) for word in row(0.1 + 0.025 * i, *text.split(), gap=0.024 if i == 1 else 0.012))]
        words.append((",", 0.93, 0.158, 0.003, 0.003, (1, 0.15)))
        paragraphs = engine["page_paragraphs"](words, (1200, 1700))
        self.assertEqual([paragraph["text"] for paragraph in paragraphs], [" ".join(lines)])
        # The edges of other pages at the right, a fingerprint at the left.
        lines = ["Herkesin eşit ve özgür olduğu inancı ve hepsinden çok doğayı", "bilip anlayarak yaşamaya çalışmasıyla ve her şeyin değişimini",
                 "gözlemlemesiyle gösterişten uzak sade bir hayat yaşadığı ve", "bunu da herkese örnek olacak biçimde yazdığı söylenebilir."]
        words = [word for i, text in enumerate(lines) for word in row(0.1 + 0.025 * i, *text.split())]
        words += [("1", 0.95, 0.1 + 0.025 * i, 0.004, 0.012, (1, 0.1 + 0.025 * i)) for i in (0, 2)] + [("©", 0.05, 0.127, 0.01, 0.01, (1, 0.125))]
        self.assertEqual([paragraph["text"] for paragraph in engine["page_paragraphs"](words, (1200, 1700))], [" ".join(lines)])
        for latex, piece in ((r"\breve { \mathrm { g } } \i", True), (r"\cdots", True), (r"\mathrm { e g i - }", True), ("x", False), (r"x ^ { 2 }", False), (r"\mathbf { x } = 1", False), (r"\Sigma", False)):
            self.assertEqual(engine["is_piece_of_word"](latex), piece, latex)

    def test_a_photo_in_an_archive_keeps_its_name_in_a_turkish_folder(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        self.assertEqual(engine["photo_origin"](Path("/tmp/x.jpeg"), "/yok/İndirilenler/KİTAP.ZIP!sayfa/IMG_1.jpeg"), ("/yok/İndirilenler/KİTAP.ZIP", "sayfa/IMG_1.jpeg"))

    def test_footnotes_keep_the_signs_of_the_book(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()

        def paragraph(text, **more):
            return {"text": text, "heading": 0, "formulas": [], "align": None, "left": 0, "first": 0, "before": 0, "tabs": [], "styles": [], "colors": [], "doubts": [], **more}
        pages = [[paragraph("Zenon geldi.⁎ Sonra gitti.²"), paragraph("⁎\tKıbrıslı.", note="⁎"), paragraph("²\tAtina’dan.", note="²", styles=[(2, 7, "i")])],
                 [paragraph("Ertesi gün döndü.⁎"), paragraph("⁎\tYine o.", note="⁎"), paragraph("⁷\tKimse sormadı.", note="⁷")]]
        text = engine["markdown_document"](pages, None)
        for expected in ("geldi.[^x-1] Sonra gitti.[^2]", "döndü.[^x-3]", "[^x-1]: Kıbrıslı.", "[^2]: *Atina*’dan.", "[^x-3]: Yine o.", "⁷ &emsp; Kimse sormadı."):
            self.assertIn(expected, text)
        text = engine["latex_document"](pages, None, "x", "tur", False)
        self.assertIn(r"geldi.\printednote{*}{Kıbrıslı.} Sonra gitti.\printednote{2}{\textit{Atina}'dan.}", text)
        self.assertIn(r"\textsuperscript{7}\quad Kimse", text)
        with zipfile.ZipFile(io.BytesIO(engine["docx_bytes"](pages, "x", "tur"))) as document:
            body, foot = (document.read(f"word/{name}.xml").decode() for name in ("document", "footnotes"))
        self.assertEqual(body.count('w:customMarkFollows="1"'), 2)
        self.assertIn('<w:footnoteReference w:id="2"/>', body)
        self.assertIn("Kimse sormadı.", body)
        self.assertEqual(foot.count('<w:sym w:font="Symbol" w:char="F02A"/>'), 2)
        # What a footnote hangs on is still a word, and a sentence that ends with one has ended.
        self.assertEqual([len(found) for found in engine["joined_pages"](pages, True)], [3, 3])
        words = [("verdi.”*", 0.1, 0.1, 0.2, 0.02, 1), ("sevgilisinin3!", 0.4, 0.1, 0.2, 0.02, 1), ("ve", 0.65, 0.1, 0.05, 0.02, 1), ("•", 0.1, 0.8, 0.01, 0.02, 2), ("Age.", 0.15, 0.8, 0.1, 0.02, 2)]
        notes = [("⁎", (0.29, 0.1, 0.3, 0.108), ".”"), ("³¹", (0.57, 0.1, 0.6, 0.112), ""), ("⁎", (0.1, 0.8, 0.11, 0.81), None)]
        self.assertEqual([word[0] for word in engine["with_notes"](words, notes, (0.012, 0.012))], ["verdi.”⁎", "sevgilisinin³¹", "ve", "⁎", "Age."])

    def test_code_is_mended_where_it_can_only_mean_one_thing(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        # Two of three readings win, a slashed zero looks like many things, a dash at the foot is easily missed.
        self.assertEqual(engine["agreed_line"](["a <= b(0);", "a <= b(@);", "a <= b(Q);"]), ("a <= b(0);", []))
        self.assertEqual(engine["agreed_line"](["std logic", "std logic", "std_logic"])[0], "std_logic")
        self.assertEqual(engine["agreed_line"](["cat", "cut", "cot"])[1], [1])
        self.assertEqual(engine["mended_code"]("x <= ‘@’ & y(@)3"), "x <= '0' & y(0);")
        self.assertEqual(engine["mended_code"]("@Override"), "@Override")
        lines = ["I.  begin", "2.  a;", "3.", "4,  b;", "qs      c;", "6.  end;"]
        self.assertEqual(engine["numbered_code"](lines, [[] for _ in lines]), ["1.  begin", "2.  a;", "3.", "4.  b;", "5.      c;", "6.  end;"])
        # A row of dust shifts no number, and what does not fit stays as it was read.
        lines = ["1.  a", "2.  b", "·", "3.  c", "4.  d", "x7.  e", "6.  f"]
        self.assertEqual(engine["numbered_code"](lines, [[] for _ in lines]), ["1.  a", "2.  b", None, "3.  c", "4.  d", "5.   e", "6.  f"])
        self.assertEqual(engine["numbered_code"](["if a:", "    b"], [[], []]), ["if a:", "    b"])

    def test_code_goes_through_every_document_and_the_check_page(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        code = "if a[0] * 2 < b:\n    c = '$x$'  # \\end{verbatim}\n\n\td"
        table = {"code": code, "doubts": [(3, 7, "?")], "box": [0.1, 0.1, 0.9, 0.4], "words": [], "letter": 0.01, "rows": [], "columns": []}
        fresh = lambda: engine["page_paragraphs"]([], (1000, 1000), (), (), [table], [])  # noqa: E731
        page = engine["spelled"](fresh(), "tur+eng")
        self.assertEqual([paragraph["text"] for paragraph in page], [code])
        self.assertIn(f"```\n{code}\n```", engine["markdown_document"]([page], None))
        latex = engine["latex_document"]([page], None, "x", "eng", False)
        self.assertIn("\\begin{verbatim}\nif a[0] * 2 < b:\n    c = '$x$'", latex)
        self.assertEqual(latex.count("\\end{verbatim}"), 1)
        ElementTree.fromstring(f'<w:x xmlns:w="w">{engine["docx_paragraph"](page[0])}</w:x>')
        # A person edits the code as it is, all lines at once.
        shown = engine["corrected"](fresh(), [])[0]
        self.assertEqual(html.unescape(re.search(r'data-was="([^"]*)"', engine["sheet_html"](shown)).group(1)), code)
        self.assertIn("<mark>a[0]</mark>", engine["sheet_html"](shown))
        now = code.replace("c =", "cc =") + "\n# **not bold**"
        fixed = engine["corrected"](fresh(), [{"sheet": 0, "place": 0, "was": code, "now": now}])[0]
        self.assertEqual([(paragraph["text"], paragraph["styles"], len(paragraph["doubts"])) for paragraph in fixed], [(now, [], 1)])

    def test_a_drawing_and_its_title_belong_together(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        text = "This line of plain text runs from one margin to the other"
        page = make_page([text, text, text], size=(1240, 1100))
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 34)
        # Two boxes far from each other, a dark picture, and the title below them all.
        draw.rectangle((150, 330, 330, 430), outline="black", width=4)
        draw.rectangle((420, 330, 620, 430), outline="black", width=4)
        draw.rectangle((700, 320, 1000, 600), fill=(40, 40, 45))
        draw.text((400, 660), "Figure 8.2. Two of a kind", fill="black", font=font)
        draw.text((80, 800), text, fill="black", font=font)
        view = engine["reading_view"](np.asarray(page))
        words = []

        def line(number, content, x, y):
            for word in content.split():
                wide = font.getlength(word)
                words.append((word, x / 1240, y / 1100, wide / 1240, 34 / 1100, ("1", "1", "1", str(number))))
                x += wide + font.getlength(" ")

        for i in range(3):
            line(i, text, 80, 80 + 50 * i)
        line(3, "Figure 8.2. Two of a kind", 400, 660)
        line(4, text, 80, 800)
        boxes = engine["captioned_drawings"](view, words)
        self.assertEqual(len(boxes), 1)
        for side, expected in zip(boxes[0], (150 / 1240, 320 / 1100, 1000 / 1240, 600 / 1100)):
            self.assertLess(abs(side - expected), 0.02)
        # A dot read as a comma ends a title in the middle of the page, but not at the margin.
        place = next(i for i, word in enumerate(words) if word[0] == "8.2.")
        words[place] = ("8.2,", *words[place][1:])
        self.assertEqual(engine["captioned_drawings"](view, words), boxes)
        self.assertEqual(engine["captioned_drawings"](view, [(w, x - 320 / 1240 if tag[3] == "3" else x, *rest, tag) for w, x, *rest, tag in words]), [])
        # 'Figure 8.2 shows ...' is a sentence, and what stands above a table's title is no drawing.
        for title in ("Figure 8.2 shows two of a kind", "Table 8.2. Two of a kind"):
            del words[3 * len(text.split()):]
            line(3, title, 400, 660)
            self.assertEqual(engine["captioned_drawings"](view, words), [])

    def test_the_corner_of_the_page_is_no_drawing(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        page = Image.new("RGB", (1240, 1100), "white")
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 30)
        words = []
        for row in range(8):
            for i in range(6):
                x, y = 400 + 100 * i, 300 + 50 * row
                draw.text((x, y), "plain", fill="black", font=font)
                words.append(("plain", x / 1240, y / 1100, 80 / 1240, 34 / 1100, ("1", "1", "1", str(row))))

        def figures(top):
            sheet = page.copy()
            ImageDraw.Draw(sheet).line([(60, top + 260), (60, top), (260, top + 40), (300, top + 150)], fill=(60, 60, 60), width=9)
            sheet = np.asarray(sheet)
            return engine["find_figures"](engine["reading_view"](sheet), sheet, words)

        self.assertEqual(len(figures(40)), 0)
        self.assertEqual(len(figures(420)), 1)  # a drawing in the margin

    def test_a_sign_from_the_page_beside_it_is_no_line(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        words = [(word, (300 + 70 * i) / 1240, (200 + 60 * row) / 1754, 60 / 1240, 24 / 1754, ("1", "1", "1", str(row)))
                 for row in range(6) for i, word in enumerate(["plain"] * 11)]
        words.append(("4", 10 / 1240, 380 / 1754, 16 / 1240, 24 / 1754, ("1", "2", "1", "1")))
        texts = [paragraph["text"] for paragraph in engine["page_paragraphs"](words, (1240, 1754))]
        self.assertNotIn("4", " ".join(texts))
        self.assertEqual(" ".join(texts).count("plain"), 66)

    def test_numbers_keep_their_turkish_endings(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        for read, right in (("8.8*de", "8.8'de"), ("1?den", "1'den"), ("8.4&te", "8.4'te"), ("8.6da", "8.6'da"), ("“I-bitlik", "“1-bitlik"),
                            ("3*a", "3*a"), ("8.3?", "8.3?"), ("I-V", "I-V"), ("12*4", "12*4")):
            self.assertEqual(engine["turkish_signs"](read), right)

    def test_guessing_ahead_changes_no_reading(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        np = engine["np"]
        # The first pixel says which text a crop holds; the last text never ends.
        texts = [[5, 6, 7, 5, 6, 8, 5, 6, 7, 9, 2], [5, 6, 7, 9, 2], [9, 5, 6, 8, 5, 6, 7, 9, 2], [5, 6] * 200]
        steps = []

        class Encoder:
            def run(self, _, inputs):
                return [np.round((inputs["pixel_values"][:, :1, :1, 0] + 1) * 127.5 / 50)]

        class Decoder:
            def run(self, _, inputs):
                tokens, seen = inputs["input_ids"], inputs["encoder_hidden_states"]
                steps.append(tokens.shape)
                logits = np.zeros((*tokens.shape, 10), np.float32)
                for row, line in enumerate(tokens.tolist()):
                    text = texts[int(seen[row, 0, 0])]
                    for place in range(len(line)):
                        # Right only after the right beginning, as with a real reader.
                        right = line[1:place + 1] == text[:place]
                        logits[row, place, text[place] if right and place < len(text) else 3] = 9
                return [logits]

        words = {number: letter for number, letter in zip(range(5, 10), " a, b, c, d, e".split(","))}
        crops = [np.full((40, 40 + i, 3), 50 * i, np.uint8) for i in range(4)]
        known = {}
        for _ in range(2):
            count = len(steps)
            answers = engine["read_formulas"](crops, [40] * 4, known, Encoder(), Decoder(), words)
            self.assertEqual([re.sub(r"\s", "", latex) for latex, _ in answers], ["abcabdabce", "abce", "eabdabce", ""])
            self.assertGreater(min(sure for _, sure in answers[:3]), 0.99)
            self.assertEqual(answers[3][1], 0.0)
        # The second time around it knows what to expect.
        self.assertLess(len(steps) - count, count)

    def test_a_turkish_page_is_read_twice(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        page = self.work / "page.pnm"
        Image.new("L", (2000, 1000), 255).save(page, format="PPM")
        first = [("ağaçların gölgesinde öğle uykusu çok güzeldir", 95), ("cokca", 88), ("¢ikar", 58), ("Bézout", 91), ("hg", -1),
                 ("mS", 63), ("Simdi", 91), ("bélge", 86), ("1spatlar", 70), ("ve", 60)]
        second = {1: ("çokça", 95), 2: ("çıkar", 96), 3: ("Bezout", 0), 4: ("lığı", 88), 5: ("N", 0), 6: ("Şimdide,x", 73),
                  7: ("bölge", 95), 8: ("1spatlar", 70), 9: ("ve", 90)}
        words = [(text, 0.1, 0.05 * i, 0.1, 0.03, ("1", "1", "1", str(i))) for i, (text, _) in enumerate(first)]
        words[0] = (first[0][0] * 6, *words[0][1:])
        engine["run_tesseract"] = lambda *_: [
            (text, 200, 50 * i, 320 if "," in text else 200, 30, ("1",) * 4, sure) for i, (text, sure) in second.items()]
        args = types.SimpleNamespace(ocr_lang="tur+eng", ocr_psm=3)
        # In doubt before: '¢ikar', settled by the second reading, and 've'.
        doubts = {words[2][1:3], words[9][1:3]}
        read, icons = engine["turkish_words"](page, words, [sure for _, sure in first], doubts, args, 300)
        self.assertEqual([word[0] for word in read[1:]], ["çokça", "çıkar", "Bézout", "lığı", "Şimdi", "bölge", "ispatlar", "ve"])
        self.assertEqual([word[0] for word in icons], ["mS"])
        self.assertEqual(doubts, {words[9][1:3]})
        # With one language there is nothing to settle.
        args.ocr_lang = "tur"
        read, icons = engine["turkish_words"](page, words, [sure for _, sure in first], doubts, args, 300)
        self.assertEqual((len(read), icons), (9, []))

    def test_bold_and_italic_words_keep_their_looks(self):
        page = make_styled_page(self.work / "styled.png")
        output = self.work / "styled.docx"
        self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page)
        with zipfile.ZipFile(output) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        looks = {"b": [], "i": []}
        for run in document.iter(f"{WORD}r"):
            for kind, found in looks.items():
                if run.find(f"{WORD}rPr/{WORD}{kind}") is not None:
                    found.append("".join(run.itertext()))
        self.assertEqual(looks, {"b": ["successor"], "i": ["Handbook of Patient Counting"]})
        # A short line that is bold from end to end is a heading.
        headings = ["".join(p.itertext()) for p in document.iter(f"{WORD}p") if p.find(f"{WORD}pPr/{WORD}pStyle") is not None]
        self.assertEqual(headings, ["Counting without fingers"])

    def test_styles_find_their_words_in_the_finished_text(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def styled(text, *words):
            spans = engine["style_spans"](text, [{"text": word, "style": style} for word, style in words])
            return [(text[start:end], style) for start, end, style in spans]

        # Hyphens go when lines are joined, and neighbors of one style melt together.
        self.assertEqual(styled("a well known fact", ("a", ""), ("well", "b"), ("kno-", "b"), ("wn", "b"), ("fact", "")),
                         [("well known", "b")])
        # A word that was dropped or mended does not take its style elsewhere.
        self.assertEqual(styled("6.3\tSets and more", ("63", "b"), ("Sets", "i"), ("and", ""), ("more", "b")),
                         [("Sets", "i"), ("more", "b")])

    def test_latex_becomes_office_math_or_stays_readable(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        namespaces = 'xmlns:m="math" xmlns:w="word"'

        def convert(latex, confidence=1.0):
            return ElementTree.fromstring(f"<root {namespaces}>{engine['formula_xml'](latex, confidence)}</root>")

        def tags(latex):
            return {element.tag.replace("{math}", "") for element in convert(latex).iter()}

        for latex, expected, text in (
                (r"\sum _ { i = 1 } ^ { n } i = \frac { n ( n + 1 ) } { 2 }", {"nary", "f"}, "i=1ni=n(n+1)2"),
                (r"\underset { i = 1 } { \overset { n } { \sum } } i", {"nary"}, "i=1ni"),
                (r"x = \sqrt { b ^ { 2 } }", {"rad", "sSup"}, "x=b2"),
                (r"\left[ \begin{matrix} { 1 } & { 0 } \\ { 0 } & { 1 } \\ \end{matrix} \right]", {"m", "d"}, "1001"),
                (r"\overline { A \cup B }", {"bar"}, "A∪B"),
                (r"\binom { n } { k }", {"d", "f"}, "nk"),
                (r"[ 0 , 1 ) \not \in \mathbb { R }", {"r"}, "[0,1)∉ℝ"),
                (r"p \land q \to \neg r", {"r"}, "p∧q→¬r")):
            with self.subTest(latex=latex):
                self.assertLessEqual(expected | {"oMath"}, tags(latex))
                self.assertEqual("".join(convert(latex).itertext()), text)
        # What it does not know stays as LaTeX, marked, rather than turning into nonsense.
        for latex in (r"\unheardof { x }", r"\frac { 1", "( " * 200 + "}"):
            self.assertNotIn("oMath", tags(latex))
            self.assertIsNotNone(convert(latex).find(".//{word}highlight"))
        self.assertIsNone(convert("x").find(".//{word}highlight"))
        self.assertIsNotNone(convert("x", 0.6).find(".//{word}highlight"))

    def test_docx_needs_ocr_and_other_formats_are_refused(self):
        result = self.run_script("--no-ocr", "-o", self.work / "notes.docx", self.photo, expect=1)
        self.assertIn("--no-ocr", result.stderr)
        result = self.run_script("-o", self.work / "notes.txt", self.photo, expect=1)
        self.assertIn(".md veya .tex", result.stderr)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_transparent_pixels_become_white_paper(self):
        from PIL import Image
        transparent = self.work / "transparent.png"
        Image.new("RGBA", (300, 400), (0, 0, 0, 0)).save(transparent)
        output = self.work / "out.pdf"
        self.run_script("--no-ocr", "--no-auto-crop", "--paper", "image", "--margin-mm", 0, "-o", output, transparent)
        subprocess.run(["pdftoppm", "-r", "30", "-png", "-singlefile", str(output), str(self.work / "page")], check=True)
        # Transparent black must come out as paper, not as a black hole.
        self.assertGreater(min(Image.open(self.work / "page.png").convert("RGB").getpixel((10, 10))), 240)

    def test_zip_keeps_natural_order_in_parallel(self):
        archive = self.work / "pages.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for number in (10, 2, 1):
                path = make_photo(self.work / f"p{number}.jpg", [f"Page number {number} speaking."] * 12)
                zf.write(path, f"scans/p{number}.jpg")
        self.run_script("-j", 3, "--ocr-lang", "eng", "-o", self.work / "out.pdf", archive)
        text = page_text(self.work / "out.pdf")
        positions = [text.index(f"number {n} speaking") for n in (1, 2, 10)]
        self.assertEqual(positions, sorted(positions))

    def book_words(self, output):
        """The first word of every page of a DOCX made from pages that say 'Word, ...'."""
        with zipfile.ZipFile(output) as archive:
            text = "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
        return re.findall(r"(\w+), said the page", text)

    def test_a_book_goes_on_grows_and_forgets_nothing(self):
        photos, more, book, output = (self.work / name for name in ("photos", "more", "book", "story.docx"))
        photos.mkdir()
        more.mkdir()

        def page(path, word):
            make_page([f"{word}, said the page, and nothing", "else happened until the evening."], size=(800, 600)).save(path)

        def run(*args, expect=0):
            return self.run_script("--no-auto-crop", "--ocr-lang", "eng", "--book", book, "-f", "-o", output, *args, expect=expect)

        page(photos / "p1.png", "Apple")
        page(photos / "p3.png", "Cherry")
        (photos / "p4.png").write_bytes(b"no picture at all")
        # It breaks at the third photo; what was read by then is safe.
        self.assertIn("0 fotoğraf daha önce okunmuş, 3 fotoğraf", run("-j", 1, photos, expect=1).stderr)
        self.assertFalse(output.exists())
        (photos / "p4.png").unlink()
        self.assertIn("2 fotoğraf daha önce okunmuş, 0 fotoğraf", run(photos).stderr)
        self.assertEqual(self.book_words(output), ["Apple", "Cherry"])
        # The very same document as without a book.
        kept = output.read_bytes()
        self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-f", "-o", output, photos)
        self.assertEqual(output.read_bytes(), kept)
        # A photo between two others, then a second folder: only the new ones are read.
        page(photos / "p2.png", "Banana")
        self.assertIn("2 fotoğraf daha önce okunmuş, 1 fotoğraf", run(photos).stderr)
        page(more / "a.png", "Damson")
        self.assertIn("0 fotoğraf daha önce okunmuş, 1 fotoğraf", run(more).stderr)
        self.assertEqual(self.book_words(output), ["Apple", "Banana", "Cherry", "Damson"])
        # Known by its content: a renamed folder changes nothing.
        photos = photos.rename(self.work / "renamed")
        self.assertIn("3 fotoğraf daha önce okunmuş, 0 fotoğraf", run(photos).stderr)
        # A better photo under the same name takes the old one's place.
        page(photos / "p2.png", "Blueberry")
        self.assertIn("2 fotoğraf daha önce okunmuş, 1 fotoğraf", run(photos).stderr)
        self.assertEqual(self.book_words(output), ["Apple", "Blueberry", "Cherry", "Damson"])
        self.assertEqual(len(list((book / "pages").glob("p2-*.json"))), 1)
        # Without its photo a page leaves the document, but not the book.
        away = (photos / "p1.png").rename(self.work / "p1.png")
        self.assertIn("belgeden çıkarıldı: p1.png", run(photos).stderr)
        self.assertEqual(self.book_words(output), ["Blueberry", "Cherry", "Damson"])
        away.rename(photos / "p1.png")
        self.assertIn("3 fotoğraf daha önce okunmuş, 0 fotoğraf", run(photos).stderr)
        self.assertEqual(self.book_words(output), ["Apple", "Blueberry", "Cherry", "Damson"])
        # What was read stays read, unless asked.
        self.assertIn("1 fotoğraf başka seçeneklerle", run("--mode", "scan", photos / "p3.png").stderr)
        self.assertIn("[1/1]", run("--mode", "scan", "--reread", photos / "p3.png").stderr)
        self.assertNotIn("başka seçeneklerle", run("--mode", "scan", photos / "p3.png").stderr)
        # No photos: the book alone, as a PDF this time.
        pdf = self.work / "story.pdf"
        self.run_script("--book", book, "-o", pdf)
        text = page_text(pdf)
        places = [text.index(word) for word in ("Apple", "Blueberry", "Cherry", "Damson")]
        self.assertEqual((page_count(pdf), places), (4, sorted(places)))
        # Never into a folder that holds something else.
        self.assertIn("Kitap klasörü değil", self.run_script("--book", photos, "-o", pdf, "-f", photos, expect=1).stderr)
        self.assertEqual(sorted(path.name for path in photos.iterdir()), ["p1.png", "p2.png", "p3.png"])
        self.run_script("-o", pdf, expect=2)
        self.run_script("--reread", "-o", pdf, photos, expect=2)
        self.run_script("--no-ocr", "--book", book, "-o", pdf, photos, expect=2)

    def test_markdown_and_latex_say_the_same(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        mark = "\ue000"
        formulas = [((0, 0, 0, 0), True, r"\frac { n } { 1 8 } | x \in A", 1.0), ((0, 0, 0, 0), False, r"\nonsense { x", 0.6)]

        def paragraph(text, **more):
            return dict({"text": text, "heading": 0, "formulas": formulas, "styles": [], "tabs": [], "align": None}, **more)

        def cell(column, *texts, **more):
            return dict({"column": column, "span": 1, "texts": texts, "styles": [[]] * len(texts), "colors": [[]] * len(texts), "align": None, "merged": False,
                         "top": True, "bottom": True, "left": False, "right": False}, **more)

        table = {"widths": [3000, 3000], "rows": [[cell(0, "A | B", span=2, align="center")], [cell(0, "[1] " + mark), cell(1, "two", "lines")]]}
        page = [paragraph("1.6 Rules 77", zone="header"), paragraph("Rules & more", heading=2), paragraph("5 * 3 costs 2$ in a_b <b>", styles=[(6, 11, "b")]),
                paragraph(mark, align="center"), paragraph("•\tfirst"), paragraph("•\t[second]"), paragraph("1. Not a list"), paragraph("# neither \ue001"),
                paragraph("1.1\tLogic\t36", tabs=[("right", 9000, "dot")]), paragraph("", table=table),
                paragraph("", pictures=[{"data": b"\xff\xd8", "about": "Two [sets]", "size": [4000, 3000]}])]
        kept = []

        def picture(data):
            kept.append(data)
            return f"x-images/figure{len(kept)}.jpg"

        self.assertEqual(engine["markdown_document"]([page], picture), "\n".join((
            "<!-- 1.6 Rules 77 -->", "", "## Rules & more", "", r"5 \* 3 **costs** 2\$ in a\_b \<b>", "", "$$", r"\frac{n}{18}|x\in A", "$$", "",
            "- first", "- [second]", "", r"1\. Not a list", "", r"\# neither `\nonsense { x`", "", "1.1 &emsp; Logic &emsp; 36  ", "",
            r"| A \| B |  |", "| --- | --- |", r"| [1] $\frac{n}{18}\vert x\in A$ | two<br>lines |", "",
            "![Two  sets ](<x-images/figure1.jpg>)", "")))
        latex = engine["latex_document"]([page], picture, "50% & more", "tur+eng", True)
        for piece in (r"\usepackage[english,turkish,shorthands=off]{babel}", r"\title{50\% \& more}", r"\tableofcontents",
                      r"\subsection{\texorpdfstring{Rules \& more}{Rules \& more}}", r"5 * 3 \textbf{costs} 2\$ in a\_b \textless{}b\textgreater{}",
                      "\\[\n\\frac{n}{18}|x\\in A\n\\]", "\\begin{itemize}\n\n\\item first\n\n\\item {}[second]\n\n\\end{itemize}",
                      r"\# neither \texttt{\textbackslash{}nonsense \{ x}", r"\noindent 1.1\quad Logic\dotfill 36\par",
                      r"\multicolumn{2}{>{\centering\arraybackslash}p{0.573\linewidth}}{A \textbar{} B} \\", "\\hline\n{}[1] $",
                      r"two\newline lines \\", r"\includegraphics[width=0.415\linewidth]{x-images/figure2.jpg}"):
            self.assertIn(piece, latex)
        bare = re.sub(r"\\[\\{}$&#%_]", "", re.sub(r"(?m)^%.*", "", latex))
        self.assertEqual((bare.count("{"), bare.count("$") % 2), (bare.count("}"), 0))
        self.assertEqual(sorted(re.findall(r"\\begin\{(\w+)", latex)), sorted(re.findall(r"\\end\{(\w+)", latex)))
        self.assertIn(r"\end{itemize}", latex)

    def test_pictures_go_beside_markdown_and_latex(self):
        page = make_figure_page(self.work / "figures.png")
        for kind, start in ((".md", "![]"), (".tex", "\\includegraphics")):
            output = self.work / f"notes{kind}"
            options = ("--no-auto-crop", "--ocr-lang", "eng", "-o", output, page)
            self.run_script(*options)
            text = output.read_text(encoding="utf-8")
            self.assertIn("The union of two sets holds every element of either one", text)
            pictures = re.findall(r"notes-images/figure\d\.\w+", text)
            self.assertEqual(sorted(pictures), ["notes-images/figure1.png", "notes-images/figure2.jpg"])
            for picture in pictures:
                Image.open(self.work / picture).verify()
            # Neither the text nor its pictures are replaced without asking.
            output.unlink()
            self.assertIn("notes-images", self.run_script(*options, expect=1).stderr)
            self.run_script("-f", *options)
            shutil.rmtree(self.work / "notes-images")
        self.run_script("--no-ocr", "-o", self.work / "x.md", page, expect=1)

    def test_colored_words_keep_their_color(self):
        photo = make_colored_photo(self.work / "colored.png")

        def colors(output, *options):
            self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-f", "-o", output, *options, photo)
            with zipfile.ZipFile(output) as archive:
                document = ElementTree.fromstring(archive.read("word/document.xml"))
            return [("".join(run.itertext()).strip(), color.get(f"{WORD}val")) for run in document.iter(f"{WORD}r")
                    for color in run.iter(f"{WORD}color")]

        output = self.work / "colored.docx"
        self.assertEqual(colors(output), [("EXAMPLE 7", "2F4FA8"), ("Solution:", "2F4FA8"), ("never", "B3261E")])
        self.assertEqual(colors(output, "--no-colors"), [])
        tex = self.work / "colored.tex"
        self.run_script("--no-auto-crop", "--ocr-lang", "eng", "-o", tex, photo)
        text = tex.read_text(encoding="utf-8")
        self.assertIn(r"\textcolor[HTML]{B3261E}{never}", text)
        self.assertIn("xcolor", text)

    def test_colors_stay_with_their_words_when_corrected(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        old, new = "Solution: The d0g is lazy", "The Solution: The dog is very lazy"
        spans = engine["moved_spans"](old, new, [(0, 9, "blue"), (14, 17, "red"), (21, 25, "green")])
        self.assertEqual([(new[start:end], color) for start, end, color in spans], [("Solution:", "blue"), ("dog", "red"), ("lazy", "green")])
        self.assertEqual(engine["moved_spans"](old, "", [(0, 9, "blue")]), [])

    def test_what_cannot_be_right_is_marked(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        formulas = [((0, 0, 0, 0), False, latex, 1.0) for latex in ('x \\in B "', "( ( x )", "f ( x )", "\\left( y \\right)")]
        for text, expected in (("birine (iki) “üç” 1) dört a) beş", []), ("biri-NE ve oldu-Bundan", ["biri-NE", "oldu-Bundan"]),
                               ("De Morgan-Yasası (açık", ["("]), ("her ikisi) var.| Son", [")", "|"]),
                               ("\ue000, veya", ["\ue000"]), ("“\ue000 veya", []), ("\ue001 ve \ue002, \ue003", ["\ue001"]),
                               ("belirtmek için O kullanılır. O geldi", ["O"])):
            with self.subTest(text=text):
                spans = sorted(engine["odd_places"](text, formulas))
                self.assertEqual([text[start:end] for start, end, _ in spans], expected)

    def test_a_photo_stays_one_page(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        words = "The quick brown fox jumps over the lazy dog and keeps running until the evening comes. "

        def page(count):
            return [{"text": "A heading", "heading": 2, "formulas": [], "align": None, "left": 0, "first": 0, "before": 0, "tabs": [], "styles": []}] + [
                {"text": words * 3 + "\ue000", "heading": 0, "formulas": [((0, 0, 0, 0), False, r"\frac { 1 } { 2 }", 1.0)], "align": "both",
                 "left": 0, "first": 0, "before": 6, "tabs": [], "styles": []} for _ in range(count)]

        def spacing(count):
            with zipfile.ZipFile(io.BytesIO(engine["docx_bytes"]([page(count)], "x", "eng"))) as archive:
                document = archive.read("word/document.xml").decode()
            return set(re.findall(r'w:line="(\d+)"', document)), set(re.findall(r'<w:sz w:val="(\d+)"', document))

        height, room = engine["page_height"], engine["DOCX_ROOM"]
        fits = max(count for count in range(1, 40) if height(page(count)) <= room)
        self.assertEqual(spacing(fits), (set(), set()))
        # A little too long: closer lines, letters as they were. More so: smaller ones too.
        self.assertEqual(spacing(fits + 1)[1], set())
        self.assertEqual(len(spacing(fits + 1)[0]), 1)
        self.assertEqual(spacing(round(fits * 1.35))[0], {"240"})
        self.assertEqual(len(spacing(round(fits * 1.35))[1]), 1)
        # Hopeless: then two proper pages.
        self.assertEqual(spacing(3 * fits), (set(), set()))

    @unittest.skipUnless(ctypes.util.find_library("hunspell-1.7"), "libhunspell is not installed")
    def test_a_dictionary_puts_accents_back(self):
        words = "çok güzel bir öğle uykusu gölgesinde ağaçların sonra akşam oldu herkes evine döndü üzere tıp tip özdeşliği kedi".split()
        prose = " ".join(words[:14]) + ". " + " ".join(words[:14]) + ". "

        def spelled(text, doubtful=(), language="tur+eng"):
            engine = {"__name__": "engine"}
            exec(compile(engine_source(), "engine", "exec"), engine)
            paragraph = {"text": prose + text, "doubts": [(len(prose) + text.index(word), len(prose) + text.index(word) + len(word), "?")
                                                          for word in doubtful], "heading": 0}
            result = engine["spelled"]([paragraph], language)[0]
            hidden = engine["spelled_words"]([(word, 0, 0, 1, 1, ("1",) * 4) for word in (prose + text).split()], language)
            return (result["text"][len(prose):], [result["text"][start:end] for start, end, _ in result["doubts"]],
                    " ".join(word[0] for word in hidden)[len(prose):])

        with self.small_dictionary(words):
            # One known word but for the accents; two of them, or a name, settle nothing.
            self.assertEqual(spelled("uzere, ozdesligi tip Rosen"), ("üzere, özdeşliği tip Rosen", [], "üzere, özdeşliği tip Rosen"))
            # Nearly a word is marked; a word is not, whatever OCR thought of it.
            self.assertEqual(spelled("herkesl kedi, blorb", ["kedi,"])[1], ["herkesl"])
            # Another language, or no dictionary for this one: hands off.
            self.assertEqual(spelled("uzere", language="deu")[0], "uzere")
            self.assertEqual(spelled("the uzere " + "nobody expects words from elsewhere " * 9)[0][:9], "the uzere")
        with unittest.mock.patch.dict(os.environ, {"PAPER_EXORCIST_DICTIONARIES": "/nonexistent"}):
            self.assertEqual(spelled("uzere", ["uzere"])[:2], ("uzere", ["uzere"]))

    def small_dictionary(self, words):
        folder = self.work / "dictionaries"
        folder.mkdir()
        (folder / "tr_TR.aff").write_text("SET UTF-8\nLANG tr_TR\n", encoding="utf-8")
        (folder / "tr_TR.dic").write_text("\n".join([str(len(words)), *words]) + "\n", encoding="utf-8")
        return unittest.mock.patch.dict(os.environ, {"PAPER_EXORCIST_DICTIONARIES": str(folder)})

    @unittest.skipUnless(ctypes.util.find_library("hunspell-1.7"), "libhunspell is not installed")
    def test_the_photo_tells_two_words_apart(self):
        printed = [["son", "yirmi", "yılda", "tıp,", "hukuk,", "makine", "için"], ["onun", "önü", "kısa", "bir", "taş", "gibi", "şimdi"],
                   ["yedi", "aynı", "kitabın", "kabı", "olmuş", "gölge", "çiçek"], ["silik", "tıp", "bir", "şimdi", "için", "yedi", "gibi"]]
        page = Image.new("RGB", (1240, 700), "white")
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 40)
        words = []
        for row, line in enumerate(printed):
            x = 80
            for text in line:
                left, top, right, bottom = draw.textbbox((x, 100 + 110 * row), text, font=font)
                draw.text((x, 100 + 110 * row), text, fill="black", font=font)
                words.append((text, left / 1240, top / 700, (right - left) / 1240, (bottom - top) / 700, ("1", "1", "1", str(row))))
                x += draw.textlength(text + " ", font=font)
        rgb = np.asarray(page).copy()
        # In the last line the light has eaten what stands above the letters.
        rgb[430:447] = 255
        known = sorted({word.strip(",") for line in printed for word in line} | {"tip", "onu", "tas", "ayni", "kabi", "olmus", "kişa"})

        def misread(**wrong):
            place = {int(number[1:]): text for number, text in wrong.items()}
            read = [(place.get(number, word[0]), *word[1:]) for number, word in enumerate(words)]
            return engine["other_spellings"](rgb, read, "tur+eng")

        with self.small_dictionary(known):
            engine = {"__name__": "engine"}
            exec(compile(engine_source(), "engine", "exec"), engine)
            engine["load_dependencies"]()
            # Nothing to say against what is right.
            self.assertEqual(misread(), {})
            # A dot too many, tails and dots missing.
            self.assertEqual(misread(_3="tip,", _11="tas", _15="ayni"), {3: "tıp,", 11: "taş", 15: "aynı"})
            # A dot nobody can see there proves nothing.
            self.assertEqual(misread(_22="tip"), {})
            # One of two readings that are both words is wanted, no word at all is for the dictionary.
            self.assertEqual(misread(_8="onü"), {})

    @unittest.skipUnless(ctypes.util.find_library("hunspell-1.7"), "libhunspell is not installed")
    def test_a_word_cut_without_a_hyphen_is_one_word(self):
        words = "çok güzel bir öğle uykusu gölgesinde ağaçların sonra akşam oldu herkes evine döndü çarpma".split()
        filler = " " + " ".join(words) + ". " + " ".join(words) + "."
        halves = "çıkarılmalı çıkarılmalıdır türetilmiş işle minde işleminde ya da yada her bölüm olan the rapist therapist".split()

        def joined(front, back, **more):
            engine = {"__name__": "engine"}
            exec(compile(engine_source(), "engine", "exec"), engine)
            text = f"{front} {back}{filler}"
            paragraph = dict({"text": text, "styles": [], "doubts": [], "hints": [], "colors": [], "breaks": [len(front)]}, **more)
            result = engine["spelled"]([paragraph], "tur+eng")[0]
            return result["text"][:-len(filler)], result

        with self.small_dictionary(words + halves):
            for front, back, whole in (("Tablo çıkarılmalı", "dır.", "Tablo çıkarılmalıdır."), ("ve türetil", "miş", "ve türetilmiş"),
                                       ("çarpma işle", "minde", "çarpma işleminde"), ("ya", "da", "ya da"), ("her", "bölüm", "her bölüm"),
                                       ("çıkarılmalı", "Dır", "çıkarılmalı Dır"), ("türetil.", "miş", "türetil. miş")):
                with self.subTest(whole):
                    self.assertEqual(joined(front, back)[0], whole)
            # Only where a line ended, and what was marked moves along.
            self.assertEqual(joined("ve türetil", "miş", breaks=[])[0], "ve türetil miş")
            text, result = joined("ve türetil", "miş olan", styles=[(3, 10, "b"), (15, 19, "i")], doubts=[(11, 14, "?")])
            self.assertEqual([(result["text"][a:b], style) for a, b, style in result["styles"]], [("türetil", "b"), ("olan", "i")])
            self.assertEqual(result["doubts"], [])

    def test_sentences_go_on_over_the_end_of_a_page(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        old, new = ([((0, 0, 0, 0), False, latex, 1.0)] for latex in ("x", "y"))

        def text(words, formulas=(), **more):
            return dict({"text": words, "formulas": formulas, "heading": 0, "align": "both", "left": 0, "first": 0,
                         "styles": [], "doubts": [], "colors": []}, **more)

        def head(number):
            return text(f"Rules {number}", zone="header")

        def joined(*pages, whole):
            return [[paragraph["text"] for paragraph in page if "zone" not in paragraph] for page in engine["joined_pages"](pages, whole)]

        cut = [head(76), text("Before."), text("It is \ue000 for the tea-", old, styles=[(16, 20, "b")])]
        rest = [head(77), text("chers, and \ue000 stays. More.", new, styles=[(0, 6, "b"), (18, 23, "i")]), text("After.")]
        # A page of its own gets the whole word, running text the whole paragraph.
        self.assertEqual(joined(cut, rest, whole=False), [["Before.", "It is \ue000 for the teachers,"], ["and \ue000 stays. More.", "After."]])
        pages = engine["joined_pages"]([cut, rest], True)
        paragraph = pages[0][-1]
        self.assertEqual(paragraph["text"], "It is \ue000 for the teachers, and \ue001 stays. More.")
        self.assertEqual([formula[2] for formula in paragraph["formulas"]], ["x", "y"])
        self.assertEqual([(paragraph["text"][a:b], style) for a, b, style in paragraph["styles"]], [("tea", "b"), ("chers,", "b"), (". Mor", "i")])
        # Not when the book says that a page is missing, nor when something new begins.
        self.assertEqual(joined(cut, [head(79), *rest[1:]], whole=True)[1][0], rest[1]["text"])
        for first in (text("Chers and more."), text("chers", heading=2), text("a)\tchers"), text("chers", first=300)):
            self.assertEqual(joined(cut, [head(77), first], whole=True)[1], [first["text"]])
        # The 9 of 'CHAPTER 9' counts no pages; the number at the foot does, also where it was left in the text.
        chapter, foot = text("CHAPTER 9", zone="header"), lambda number: text(str(number), zone="footer")
        self.assertEqual(joined([chapter, text("One evening the"), foot(76)], [text("page went on."), foot(77)], [chapter, text("Yes."), foot(78)],
                                whole=True)[0], ["One evening the page went on."])
        self.assertEqual(joined([chapter, text("One evening the"), foot(76)], [chapter, text("page went on."), foot(79)], whole=True)[0], ["One evening the"])
        stray = text("77", box=[0.4, 0.93, 0.44, 0.95], tabs=[], before=0)
        self.assertEqual(joined([text("It ends."), foot(76)], [text("One evening the"), dict(stray)], [text("page went on."), foot(78)], whole=True),
                         [["It ends."], ["One evening the page went on."], []])
        self.assertEqual(joined([text("It ends."), foot(70)], [text("It is"), dict(stray)], whole=True)[1], ["It is", "77"])
        self.assertEqual(joined([text("It ends here.")], [text("and this is odd")], whole=True), [["It ends here."], ["and this is odd"]])
        # No hyphen: the paragraph runs on, but no word was cut.
        self.assertEqual(joined([text("One evening the")], [text("page went on.")], whole=False), [["One evening the"], ["page went on."]])
        self.assertEqual(joined([text("One evening the")], [text("page went")], [text("on.")], whole=True), [["One evening the page went on."], [], []])

    def test_text_survives_the_way_through_the_editor(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        mark, formulas = "\ue000", [((0, 0, 0, 0), False, r"x \in A", 0.9)]
        for text, styles, heading, source in (
                (f"One {mark} bold word.", [(0, 3, "b"), (6, 10, "i")], 0, r"**One** $x\in A$ *bold* word."),
                ("Stars * and 5$ \\ #", [], 2, "## Stars \\* and 5\\$ \\\\ #"), ("# not a heading", [], 0, "\\# not a heading"),
                ("1.1\tLogic\t36", [(4, 9, "bi")], 0, "1.1\t***Logic***\t36"), ("", [], 0, "")):
            with self.subTest(text=text):
                self.assertEqual(engine["written"](text, formulas, styles, heading), source)
                self.assertEqual(engine["unwritten"](source, formulas), (text, formulas, styles, heading))
                self.assertEqual(engine["unwritten"](source.replace("x\\in A", "x \\in  A"), formulas)[0], text)
        text, found, styles, _ = engine["unwritten"]("2*3, $y$ and **open", formulas)
        self.assertEqual((text, styles, found[1][2]), ("2*3, \ue001 and **open", [], "y"))

    def test_corrections_find_their_paragraph_again(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def page(*texts):
            cell = {"texts": ["cel1", "two"], "styles": [[], []], "doubts": [[(0, 4, "?")], []], "boxes": [[0, 0, 1, 1]] * 2, "colors": [[], []], "column": 0, "span": 1}
            return [{"text": text, "formulas": [], "styles": [], "doubts": [(0, 1, "?")], "heading": 0} for text in texts] + [
                {"text": "", "formulas": [], "table": {"rows": [[cell]]}}]

        def shown(paragraphs):
            return [paragraph["text"] if "table" not in paragraph else paragraph["table"]["rows"][0][0]["texts"] for paragraph in paragraphs]

        def fix(place, was, now):
            return {"sheet": 0, "place": place, "was": was, "now": now}

        same = "The same line twice."
        fixes = [fix(1, same, "# The second\nand $x$ more"), fix(2, "Smudge", ""), fix(3, "cel1", "cell\nand a half")]
        result, lost = engine["corrected"](page(same, same, "Smudge"), fixes)
        self.assertEqual((shown(result), lost), ([same, "The second", "and \ue000 more", "", ["cell", "and a half", "two"]], []))
        self.assertEqual([paragraph.get("heading") for paragraph in result[:3]], [0, 1, 0])
        # "The" is still what it was, and as doubtful.
        self.assertEqual([paragraph.get("doubts") for paragraph in result[:3]], [[(0, 1, "?")], [(0, 1, "?")], []])
        # Read a little differently the next time, and somewhere else on the page.
        result, lost = engine["corrected"](page("New.", "The quick brovvn fox jumps"), [fix(0, "The quick brown f0x jumps", "The quick brown fox jumps")])
        self.assertEqual((shown(result)[:2], lost), (["New.", "The quick brown fox jumps"], []))
        result, lost = engine["corrected"](page("Nothing alike at all"), [fix(0, "The quick brown f0x jumps", "The quick brown fox jumps")])
        self.assertEqual((shown(result)[0], len(lost)), ("Nothing alike at all", 1))

    def test_text_beside_a_picture_comes_in_order(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)

        def line(text, left, top, block):
            """Words of 20 px letters on a page of 1000 x 1000."""
            result, x = [], left
            for word in text.split():
                result.append((word, x / 1000, top / 1000, len(word) * 10 / 1000, 0.02, ("1", str(block), "1", str(top))))
                x += len(word) * 10 + 8
            return result

        full = "a line that goes from one side of the page to the other side of the page and ends"
        above = line(full, 100, 100, 1) + line(full, 100, 130, 1) + line(full + ".", 100, 160, 1)
        below = line(full, 100, 600, 9) + line(full, 100, 630, 9) + line(full + ".", 100, 660, 9)
        first = line("The text on the left of it is what", 100, 300, 5) + line("you read first, from its first line", 100, 330, 5)
        last = line("to its last one, wherever it was in", 100, 360, 3) + line("the list.", 100, 390, 3)
        title = line("Title of it", 600, 285, 4)
        picture = [0.55, 0.32, 0.85, 0.5]

        def read(words, *boxes):
            figures = [(box, b"", []) for box in boxes]
            return ["[picture]" if "pictures" in paragraph else paragraph["text"][:12] + "~" + paragraph["text"][-9:]
                    for paragraph in engine["page_paragraphs"](words, (1000, 1000), (), figures)]

        text = "The text on ~the list."
        page = [full[:12] + "~" + (full + ".")[-9:]]
        for middle in (last + title + first, title + last + first, first + title + last):
            self.assertEqual(read(above + middle + below, picture), page + [text, "Title of it~tle of it", "[picture]"] + page)
        # A picture on the left comes before the text on the right.
        right = [(word, x + 0.47, *rest) for word, x, *rest in last + first]
        self.assertEqual(read(above + right + below, [0.1, 0.29, 0.4, 0.45]), page + ["[picture]", text] + page)
        # No clean cut between them, no opinion.
        self.assertEqual(engine["order_beside"]([], [[0, 0, 100, 100]], 20), [])

    def test_doubtful_lines_are_read_once_more(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        engine["spellers"] = lambda languages: {"eng": types.SimpleNamespace(knows=lambda word: word.lower() in (
            "the convolution is defined for any function varsa vars").split())}
        args = types.SimpleNamespace(ocr_lang="eng")
        shown = []

        def words(line, *texts):
            """Ten letters a word, 100 px each, with their confidence."""
            return [(text, 0.1 * (i + 1), 0.1 * line, 0.09, 0.02, ("1", "1", "1", str(line)), sure) for i, (text, sure) in enumerate(texts) if text]

        def read(first, again, formulas=()):
            def patches(boxes, *_):
                shown.append(boxes)
                for i, box in enumerate(boxes):
                    for text, x, y, wide, tall, _, sure in words(1, *again):
                        yield i, text, x * 1000, y * 1000, wide * 1000, tall * 1000, sure
            engine["read_patches"] = patches
            page = words(1, *first) + words(3, ("Nothing", 96), ("wrong", 95), ("here", 96))
            result = engine["reread_lines"](page, engine["np"].full((1000, 1000), 255, "uint8"), 20, args, 300, "", formulas)
            self.assertEqual([word[0] for word in result if word[2] > 0.2], ["Nothing", "wrong", "here"])
            self.assertEqual(result, sorted(result, key=lambda word: (word[2], word[1])))
            return " ".join(word[0] for word in result if word[2] < 0.2)

        clear = [("The", 96), ("convolution", 95), ("function", 96)]
        self.assertEqual(read([("BIRE", 0), *clear[1:]], clear), "The convolution function")
        # Only the line in doubt was read again, and only its sure words count.
        self.assertEqual([len(boxes) for boxes in shown], [1])
        self.assertEqual(read([*clear, ("BIRE", 40)], [*clear, ("Bjre", 70)]), "The convolution function BIRE")
        self.assertEqual(read([*clear, ("defincd", 40)], [*clear, ("defined", 70)]), "The convolution function defined")
        self.assertEqual(read([*clear, ("fine", 90)], [*clear, ("defined", 96)]), "The convolution function fine")
        # What was overlooked, if it is a word; a word does not lose its last letter.
        self.assertEqual(read([*clear, ("", 0), ("BIRE", 0)], [*clear, ("for", 93), ("any", 95)]), "The convolution function for any")
        self.assertEqual(read([*clear, ("", 0), ("BIRE", 0)], [*clear, ("|", 93), ("any", 95)]), "The convolution function any")
        self.assertEqual(read([*clear, ("varsa", 40)], [*clear, ("vars", 90)]), "The convolution function varsa")
        # Formulas have a reader of their own.
        self.assertEqual(read([*clear, ("x(t)", 20)], [*clear, ("function", 96)], [((0.4, 0.09, 0.5, 0.13), False, "x", 1.0)]), "The convolution function x(t)")

    def test_marks_stay_on_what_nobody_corrected(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        mark = chr(engine["FORMULA_MARK"])
        text = f"Undy gemisi ve {mark} için Rürüz kestirim (yarım"

        def paragraph(text, *words):
            doubts = [(text.index(word), text.index(word) + len(word), "?") for word in words]
            return {"text": text, "formulas": [((0, 0, 1, 1), True, "x _ { 1 }", 0.5)], "styles": [], "doubts": doubts, "hints": [], "colors": [],
                    "heading": 0, "align": "left", "box": [0, 0, 1, 1]}

        def after(now, *more, **fix):
            page = [paragraph(text, "Undy gemisi", "Rürüz", "(yarım")]
            fixes = [{"sheet": 0, "place": 0, "was": engine["written"](text, page[0]["formulas"]), "now": now, **fix}]
            for other, *words in more:
                page.append(paragraph(other, *words))
                fixes.append({"sheet": 0, "place": len(page) - 1, "was": other, "now": ""})
            result = engine["corrected"](page, fixes)[0]
            return [[part["text"][a:b] for a, b, _ in part["doubts"]] for part in result], engine["sheet_html"](result)

        marks, page = after("Uzay gemisi ve $x_{1}$ için Rürüz kestirim (yarım")
        self.assertEqual(marks, [["gemisi", "Rürüz", "(yarım"]])
        # The page tells the browser where they stand in the text that a person edits: the formula too.
        found = json.loads(re.search(r'data-doubts="([^"]*)"', page).group(1))
        now = html.unescape(re.search(r'data-now="([^"]*)"', page).group(1))
        self.assertEqual([now[a:b] for a, b in found], ["gemisi", "$x_{1}$", "Rürüz", "(yarım"])
        self.assertIn('class="ok"', page)
        # A bracket that found its other half, and a line cut in two.
        self.assertEqual(after("Undy gemisi ve $x_{1}$ için\nRürüz kestirim (yarım)")[0], [["Undy", "gemisi"], ["Rürüz"]])
        # What is joined to it brings its own marks.
        self.assertEqual(after("Uzay gemisi. Sonra Pnydo geldi.", ("Sonra Pnydo geldi.", "Pnydo"))[0][0], ["Pnydo"])
        # All of it is right: the formula too.
        marks, page = after("Uzay gemisi ve $x_{1}$ için Rürüz kestirim (yarım", right=True)
        self.assertEqual(marks, [[]])
        self.assertNotIn("<mark>", page)
        marks, page = after(engine["written"](text, paragraph(text)["formulas"]))
        self.assertEqual(marks, [[]])
        self.assertNotIn("<mark>", page)

    def test_check_page_corrects_the_book(self):
        photos, book = self.work / "photos", self.work / "a book"
        photos.mkdir()
        make_page(["The quick brown fox jumps over", "the lazy dog <b>and</b> sleeps."], size=(800, 600)).save(photos / "p1.png")
        make_page(["Another page, another evening,", "and nobody reads it either."], size=(800, 600)).save(photos / "p2.png")
        common = ["--no-auto-crop", "--ocr-lang", "eng", "--book", book]
        process = subprocess.Popen(["/bin/bash", str(SCRIPT), *map(str, common), "--check", str(photos)], cwd=self.work, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=dict(os.environ, BROWSER="true"))
        try:
            address = re.search(r"http://127\.0\.0\.1:\d+/[\w-]+/", process.stdout.readline()).group()

            def ask(path, wish=None, base=address, **headers):
                data = None if wish is None else json.dumps(wish).encode()
                try:
                    with urllib.request.urlopen(urllib.request.Request(base + path, data, headers), timeout=20) as answer:
                        return answer.status, answer.read()
                except urllib.error.HTTPError as error:
                    return error.code, b""

            status, shell = ask("")
            self.assertEqual(status, 200)
            self.assertNotRegex(shell.decode(), r"@\w+@")
            self.assertEqual([page["title"] for page in json.loads(ask("pages")[1])["pages"]], ["p1", "p2"])
            self.assertEqual(ask("image/0")[1][:4], b"\x89PNG")
            text = json.loads(ask("sheet/0")[1])["html"]
            self.assertIn("&lt;b&gt;", text)
            place, was = re.search(r'data-place="(\d+)" data-was="([^"]*)"', text).groups()
            wish = {"sheet": 0, "place": int(place), "was": html.unescape(was), "now": "The **slow** fox $x^2$ <i>."}
            answer = json.loads(ask("fix", wish)[1])
            self.assertIn("The <b>slow</b> fox <math>", answer["html"])
            self.assertIn("&lt;i&gt;.", answer["html"])
            self.assertEqual(answer["doubts"], 0)
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(ask("docx")[1])))
            # Nobody without the secret, under another name, or with nonsense.
            stranger = address[:address.index("/", 8)] + "/guess/"
            self.assertEqual([ask("pages", base=stranger)[0], ask("fix", wish, base=stranger)[0], ask("pages", Host="evil.example")[0],
                              ask("image/7")[0], ask("../../etc/passwd")[0], ask("fix", dict(wish, sheet=9))[0]], [404, 404, 404, 404, 404, 500])
            # One at a time.
            self.assertIn("başka bir işlem", self.run_script(*common, "-o", self.work / "x.docx", expect=1).stderr)
        finally:
            process.terminate()
            rest = process.communicate(timeout=20)[0]
        self.assertEqual(process.returncode, 0)
        self.assertIn("a book' -o AD.docx", rest)
        output = self.work / "story.docx"
        self.run_script(*common, "-o", output)
        with zipfile.ZipFile(output) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        paragraph = next(p for p in document.iter(f"{WORD}p") if "slow" in "".join(p.itertext()))
        self.assertEqual("".join(paragraph.itertext()), "The slow fox x2 <i>.")
        # A better photo of the same page keeps the corrections that still fit.
        make_page(["The quick brown fox jumps over", "the lazy dog <b>and</b> sleeps."], size=(860, 640)).save(photos / "p1.png")
        self.run_script(*common, "-f", "-o", output, photos)
        with zipfile.ZipFile(output) as archive:
            self.assertIn("slow", archive.read("word/document.xml").decode())
        self.assertEqual(len(list((book / "fixes").iterdir())), 1)
        self.run_script("--check", "--book", book, "-o", output, expect=2)

    def test_check_page_can_do_more_than_words(self):
        photos, book = self.work / "photos", self.work / "book"
        photos.mkdir()
        make_page(["The quick brown foxx jumps over the lazy dog and then,", "after a while, comes back.", "", "", "",
                   "Nobody saw the foxx again before the evening came."]).save(photos / "p1.png")
        make_page(["Another foxx, another page, and all the foxxes sleep."]).save(photos / "p2.png")
        make_figure_page(photos / "p3.png")
        common = ("--no-auto-crop", "--ocr-lang", "eng", "--book", book)
        output = self.work / "out.docx"
        self.run_script(*common, "-o", output, photos)
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        args = types.SimpleNamespace(ocr_lang="eng", paper="a4", margin_mm=5, dpi=300, contents=False)
        checker = engine["Checker"](engine["Book"](str(book)), args)
        checker.look_ahead()

        def spot(sheet, part):
            return next(spot for spot in checker.spots[sheet] if part in spot[1])

        def texts(name=output):
            self.run_script(*common, "-f", "-o", name)
            if name.suffix == ".pdf":
                return " ".join(page_text(name).split())
            with zipfile.ZipFile(name) as archive:
                return [text for p in ElementTree.fromstring(archive.read("word/document.xml")).iter(f"{WORD}p")
                        if (text := "".join(p.itertext()).strip())]

        # The same mistake elsewhere: offered, never done behind the reader's back.
        self.assertIsNone(checker.pages()["offer"])
        place, was = spot(0, "quick")[:2]
        checker.act("fix", {"sheet": 0, "place": place, "was": was, "now": was.replace("foxx", "fox")})
        offer = checker.pages()["offer"]
        self.assertEqual((offer["old"], offer["new"], [at["sheet"] for at in offer["places"]]), ("foxx", "fox", [0, 1]))
        with self.assertRaises(ValueError):
            checker.act("everywhere", {"old": "the", "new": "a"})
        checker.act("everywhere", {"old": "foxx", "new": "fox"})
        self.assertIsNone(checker.pages()["offer"])
        self.assertIn("Another fox, another page, and all the foxxes", spot(1, "Another")[2])
        # Two paragraphs into one, and back.
        second = spot(0, "Nobody")
        checker.act("join", {"sheet": 0, "place": second[0], "was": second[1]})
        self.assertTrue(spot(0, "quick")[2].endswith("comes back. Nobody saw the fox again before the evening came."))
        self.assertEqual(spot(0, "Nobody")[2], "")
        with self.assertRaises(ValueError):
            checker.act("join", {"sheet": 0, "place": place, "was": was})
        # A picture out; a page out.
        picture = spot(2, "![]")
        checker.act("fix", {"sheet": 2, "place": picture[0], "was": picture[1], "now": ""})
        self.assertTrue(checker.act("hide", {"sheet": 1, "hidden": True})["hidden"])
        os.close(checker.book.lock)
        found = texts()
        self.assertEqual(sum("fox" in text for text in found), 1)
        self.assertNotIn("", found)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(len([name for name in archive.namelist() if "media" in name]), 1)
        # The hidden text of a PDF says the same, where the words were.
        found = texts(self.work / "out.pdf")
        self.assertIn("The quick brown fox jumps over", found)
        self.assertIn("Nobody saw the fox again", found)
        self.assertNotIn("foxx ", found)
        self.assertEqual(page_count(self.work / "out.pdf"), 2)
        # Read again, all of it still holds.
        self.run_script(*common, "--reread", "-f", "-o", output, photos)
        self.assertEqual(sum("fox" in text for text in texts()), 1)

    def test_check_page_says_where_to_look_first(self):
        small, blurry = self.shrunk_and_blurred()
        photos, book = self.work / "photos", self.work / "book"
        photos.mkdir()
        shutil.copy(self.photo, photos / "p1.jpg")
        small.rename(photos / "p2.jpg")
        blurry.rename(photos / "p3.jpg")
        common = ("--ocr-lang", "eng", "--book", book)
        self.run_script(*common, "-o", self.work / "out.docx", photos)
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        args = types.SimpleNamespace(ocr_lang="eng", paper="a4", margin_mm=5, dpi=300, contents=False)
        checker = engine["Checker"](engine["Book"](str(book)), args)
        checker.look_ahead()
        # The book remembers which photos were poor, and the page says how to take a better one.
        self.assertEqual([page["poor"] for page in checker.pages()["pages"]], [False, True, True])
        notes = [checker.sheet(index)["retake"] for index in range(3)]
        self.assertEqual(notes[0], "")
        self.assertIn("dosya olarak gönder", notes[1])
        self.assertIn("bulanık", notes[2])
        self.assertIn("p3.jpg", notes[2])
        # Books of earlier versions do not know it.
        del checker.places[1][0]["poor"]
        self.assertEqual((checker.pages()["pages"][1]["poor"], checker.sheet(1)["retake"]), (False, ""))
        # The more yellow for its length, the sooner a page is due; a poor photo weighs too, and
        # a running head does not, because the pages settle it among themselves.
        def rank(marks, words=300, zone=None, poor=()):
            paragraph = {"text": " ".join(["word"] * words), "heading": 0, "formulas": [], "align": None, "styles": [], "colors": [], "box": None,
                         "doubts": [(5 * place, 5 * place + 4, "?") for place in range(0, 2 * marks, 2)], "spot": (0, "word " * words, None), "settled": False,
                         **({"zone": zone} if zone else {})}
            checker.places[0][0]["poor"] = poor
            checker.spots[0] = engine["sheet_spots"]([paragraph])
            with unittest.mock.patch.object(checker, "paragraphs", return_value=[paragraph]):
                checker.sheet(0)
            return checker.pages()["pages"][0]["rank"]

        ranks = [rank(20, 100), rank(20), rank(2, poor=["blurry"]), rank(2), rank(0, 3), rank(3, 5, zone="header")]
        self.assertEqual(ranks, sorted(ranks, reverse=True))
        self.assertEqual(ranks[-2:], [0, 0])
        # Done with a page: the book remembers that, until the page is read again.
        self.assertTrue(checker.act("look", {"sheet": 0, "looked": True})["looked"])
        checker.act("look", {"sheet": 2, "looked": True})
        self.assertFalse(checker.act("look", {"sheet": 2, "looked": False})["looked"])
        os.close(checker.book.lock)

        def looked():
            checker = engine["Checker"](engine["Book"](str(book)), args)
            os.close(checker.book.lock)
            return [page["looked"] for page in checker.pages()["pages"]]

        self.assertEqual(looked(), [True, False, False])
        self.run_script(*common, "-f", "-o", self.work / "out.docx", photos)
        self.assertEqual(looked(), [True, False, False])
        self.run_script(*common, "--reread", "-f", "-o", self.work / "out.docx", photos / "p1.jpg")
        self.assertEqual(looked(), [False] * 3)

    def test_check_page_moves_things_and_reshapes_tables(self):
        photos, book = self.work / "photos", self.work / "book"
        photos.mkdir()
        make_table_page(photos / "p1.png")
        common = ("--no-auto-crop", "--ocr-lang", "eng", "--book", book)
        output = self.work / "out.docx"
        self.run_script(*common, "-o", output, photos)
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        engine["load_dependencies"]()
        args = types.SimpleNamespace(ocr_lang="eng", paper="a4", margin_mm=5, dpi=300, contents=False)
        checker = engine["Checker"](engine["Book"](str(book)), args)

        def blocks():
            """What stands on the page, top to bottom: (item, first words)."""
            return [(one["key"][0], one["key"][1][:9]) for one in checker.paragraphs(0) if "key" in one]

        def grid(number=0):
            table = [one for one in checker.paragraphs(0) if "table" in one][number]["table"]
            return [["/".join(cell["texts"]) for cell in row] for row in table["rows"]]

        def written(number=0):
            self.run_script(*common, "-f", "-o", output)
            with zipfile.ZipFile(output) as archive:
                body = ElementTree.fromstring(archive.read("word/document.xml")).find(f"{WORD}body")
            table = body.findall(f"{WORD}tbl")[number]
            wide = {sum(int(span.get(f"{WORD}val")) for span in row.iter(f"{WORD}gridSpan")) + sum(
                cell.find(f".//{WORD}gridSpan") is None for cell in row.iter(f"{WORD}tc")) for row in table.iter(f"{WORD}tr")}
            self.assertEqual(wide, {len(table.findall(f"{WORD}tblGrid/{WORD}gridCol"))})
            return [["/".join("".join(p.itertext()) for p in cell.iter(f"{WORD}p")) for cell in row.iter(f"{WORD}tc")] for row in table.iter(f"{WORD}tr")]

        # The second table before everything else, then back.
        read = blocks()
        last = read[-1]
        checker.act("move", {"sheet": 0, "item": last[0], "before": read[0][0]})
        self.assertEqual(blocks(), [last, *read[:-1]])
        self.assertEqual(len(checker.book.corrections(checker.places[0][0]["name"])), 1)
        with self.assertRaises(ValueError):
            checker.act("move", {"sheet": 0, "item": last[0], "before": 999})
        checker.act("move", {"sheet": 0, "item": last[0], "before": None})
        self.assertEqual((blocks(), checker.book.corrections(checker.places[0][0]["name"])), (read, []))
        # A row in, words in its cells, a column out.
        original = grid()
        item = next(one["key"][0] for one in checker.paragraphs(0) if "table" in one)

        def change(do, at=0):
            return checker.act("table", {"sheet": 0, "item": item, "do": do, "at": at})

        self.assertIn('data-reshaped', change("row+", 3)["html"])
        self.assertEqual(grid(), original[:3] + [["", "", ""]] + original[3:])
        fresh = [spot for spot in checker.spots[0] if spot[0] < 0]
        self.assertEqual(len(fresh), 3)
        checker.act("fix", {"sheet": 0, "place": fresh[1][0], "was": "", "now": "77"})
        genoa = next(spot for spot in checker.spots[0] if spot[1] == "Genoa")
        checker.act("fix", {"sheet": 0, "place": genoa[0], "was": "Genoa", "now": "Genova"})
        change("column-", 2)
        expected = [["TABLE 1 Harbor traffic"], ["Port", "Ships"], ["Bergen", "4811"], ["", "77"], ["Cadiz", "9.5"], ["Genova", "307"], ["Izmir", "6240"]]
        self.assertEqual(grid(), expected)
        # A row that goes takes its corrections along, and brings them back.
        change("row-", 5)
        self.assertEqual(grid(), expected[:5] + expected[6:])
        change("undo")
        self.assertEqual(grid(), expected)
        change("column+", 0)
        self.assertEqual(grid()[0:3], [["", "TABLE 1 Harbor traffic"], ["", "Port", "Ships"], ["", "Bergen", "4811"]])
        change("undo")
        os.close(checker.book.lock)
        self.assertEqual(written(), expected)
        # The other table: a cell over two rows survives the loss of its first, an empty one can be filled.
        checker = engine["Checker"](engine["Book"](str(book)), args)
        item = [one["key"][0] for one in checker.paragraphs(0) if "table" in one][1]
        change("row-", 1)
        self.assertEqual(grid(1), [["Kind", "What it means"], ["Fruit", "Also berries"], ["Stone", "Everything else"]])
        with self.assertRaises(ValueError):
            change("row-", 3)
        # Read again, all of it still holds.
        os.close(checker.book.lock)
        self.run_script(*common, "--reread", "-f", "-o", output, photos)
        self.assertEqual(written(), expected)
        self.assertEqual(written(1), [["Kind", "What it means"], ["Fruit", "Also berries"], ["Stone", "Everything else"]])

    def test_a_hint_is_one_click_away(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        text = "son yılda tip, hukuk"
        page = engine["text_html"](text, [], [(0, 14, "b")], [(10, 14, "?")], (), [(10, 14, "tıp,")])
        self.assertEqual(page, '<b>son yılda </b><mark><b>tip,</b></mark><button class="hint" data-number="0">tıp?</button> hukuk')
        words = [(word, 0.1 + i / 10, 0.2, 0.08, 0.02, ("1",) * 4) for i, word in enumerate(text.split())]
        paragraph = engine["page_paragraphs"](words, (1000, 1000), styles=["b", "", "?#2F4FA8~tıp,", ""])[0]
        self.assertEqual((paragraph["hints"], paragraph["doubts"], paragraph["colors"]),
                         ([(10, 14, "tıp,")], [(10, 14, "?")], [(10, 14, "2F4FA8")]))
        # Another word corrected, and it is still there. Once a person has looked at this one, or at all of them, it is gone.
        def left(**fix):
            fixed = engine["corrected"]([paragraph], [{"sheet": 0, "place": 0, "was": engine["written"](text, [], paragraph["styles"]), **fix}])[0][0]
            return fixed["text"], fixed["hints"], fixed["doubts"]

        self.assertEqual(left(now="son on yılda tip, hukuk"), ("son on yılda tip, hukuk", [(13, 17, "tıp,")], [(13, 17, "?")]))
        self.assertEqual(left(now="son yılda tıp, hukuk"), ("son yılda tıp, hukuk", [], []))
        self.assertEqual(left(now=text, right=True), (text, [], []))

    def test_corrected_words_stay_in_place(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        words = [(text, i / 10, 0.1, 0.05, 0.02, ("1",) * 4) for i, text in enumerate("One tw0 kul- landık five end".split())]

        def hidden(now):
            paragraph = {"text": now, "formulas": [], "words": [0, 1, 2, 3, 4], "spot": (0, "x", now)}
            return [(word[0], round(10 * word[1])) for word in engine["corrected_words"](words, [], [paragraph])]

        self.assertEqual(hidden("One two kullandık five"), [("One", 0), ("two kullandık", 1), ("five", 4), ("end", 5)])
        self.assertEqual(hidden("One tw0 kul- landık four five"), [("One", 0), ("tw0", 1), ("kul-", 2), ("landık four", 3), ("five", 4), ("end", 5)])
        self.assertEqual(hidden(""), [("end", 5)])

    def test_new_pages_find_their_place_in_a_book(self):
        engine = {"__name__": "engine"}
        exec(compile(engine_source(), "engine", "exec"), engine)
        pages = {letter: {"name": letter} for letter in "abcdefxyz"}

        def merged(known, given):
            return "".join(page["name"] for page in engine["merged_order"](*([pages[letter] for letter in part] for part in (known, given))))

        for known, given, expected in (("", "abc", "abc"), ("abc", "abc", "abc"), ("abc", "xyz", "abcxyz"), ("abc", "axbc", "axbc"),
                                       ("abc", "xabcy", "xabcy"), ("abcd", "xyc", "abxycd"), ("abcd", "dxb", "adxcb"), ("abc", "bxy", "abxyc")):
            with self.subTest(known=known, given=given):
                self.assertEqual(merged(known, given), expected)

    def test_refuses_to_overwrite_without_force(self):
        output = self.work / "out.pdf"
        self.run_script("--no-ocr", "-o", output, self.photo)
        result = self.run_script("--no-ocr", "-o", output, self.photo, expect=1)
        self.assertIn("--force", result.stderr)
        self.run_script("--no-ocr", "-f", "-o", output, self.photo)

    def nautilus(self, *selected, script="Exorcise to PDF", zenity_progress="cat >/dev/null"):
        """Run the right-click script with stand-ins for zenity and notify-send."""
        tools = self.work / "desktop-bin"
        calls = self.work / "calls.log"
        if not tools.exists():
            tools.mkdir()
            (tools / "paper-exorcist").symlink_to(SCRIPT)
            (tools / "notify-send").write_text(f'#!/bin/sh\necho "notify $*" >> "{calls}"\n')
        (tools / "zenity").write_text(textwrap.dedent(f"""\
            #!/bin/sh
            echo "zenity $*" >> "{calls}"
            case "$*" in *--progress*) {zenity_progress} ;; esac
        """))
        for tool in tools.iterdir():
            if not tool.is_symlink():
                tool.chmod(0o755)
        runner = self.work / script
        if not runner.exists():
            shutil.copy(SCRIPT.parent / "nautilus" / "exorcise-to-pdf", runner)
        env = dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}", XDG_CACHE_HOME=str(self.work / "cache"),
                   NAUTILUS_SCRIPT_SELECTED_FILE_PATHS="".join(f"{path}\n" for path in selected))
        result = subprocess.run(["/bin/bash", str(runner)], capture_output=True, text=True, env=env, cwd="/")
        return result, calls.read_text() if calls.exists() else ""

    def test_nautilus_names_the_pdf_and_never_overwrites(self):
        photos = self.work / "photos"
        photos.mkdir()
        shutil.copy(self.photo, photos / "receipt.jpg")
        for expected in ("receipt.pdf", "receipt (2).pdf"):
            result, calls = self.nautilus(photos / "receipt.jpg")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(page_count(photos / expected), 1)
            self.assertIn(f"paper-exorcist {expected} hazır", calls)
        self.assertIn("zenity --progress", calls)
        result, _ = self.nautilus(photos / "receipt.jpg", self.photo)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(page_count(next(photos.glob("exorcised-*.pdf"))), 2)

    def test_nautilus_word_variant_makes_a_document(self):
        photos = self.work / "photos"
        photos.mkdir()
        shutil.copy(self.photo, photos / "letter.jpg")
        for expected in ("letter.docx", "letter (2).docx"):
            result, calls = self.nautilus(photos / "letter.jpg", script="Exorcise to Word")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"paper-exorcist {expected} hazır", calls)
            with zipfile.ZipFile(photos / expected) as archive:
                self.assertIn("haunted rectangle", archive.read("word/document.xml").decode())

    def test_nautilus_book_variant_reads_only_what_is_new(self):
        photos = self.work / "my math"
        photos.mkdir()
        shutil.copy(self.photo, photos / "page1.jpg")
        log = self.work / "cache/paper-exorcist/last-run.log"
        result, calls = self.nautilus(photos, script="Exorcise a book")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("paper-exorcist my math.docx hazır", calls)
        book = self.work / "my math (book)"
        first = next((book / "pages").glob("page1-*.json"))
        written = first.stat().st_mtime_ns
        # Another photo, and the same click.
        with Image.open(self.photo) as photo:
            photo.convert("L").save(photos / "page2.jpg")
        result, _ = self.nautilus(photos, script="Exorcise a book")
        self.assertEqual(result.returncode, 0, log.read_text())
        self.assertEqual(len(json.loads((book / "book.json").read_text())["pages"]), 2)
        self.assertEqual(first.stat().st_mtime_ns, written)
        self.assertTrue((self.work / "my math (2).docx").is_file())
        # The book itself makes a document too, without a photo; a photo makes no book.
        result, _ = self.nautilus(book, script="Exorcise a book")
        self.assertEqual(result.returncode, 0, log.read_text())
        self.assertTrue((self.work / "my math (book).docx").is_file())
        result, calls = self.nautilus(photos / "page1.jpg", script="Exorcise a book")
        self.assertEqual(result.returncode, 1)
        self.assertIn("tek bir klasör seçin", calls)

    def test_nautilus_scan_variant_makes_grayscale_pages(self):
        result, _ = self.nautilus(self.photo, script="Exorcise to PDF (scan)")
        self.assertEqual(result.returncode, 0, result.stderr)
        listing = subprocess.run(["pdfimages", "-list", str(self.fixtures / "photo.pdf")],
                                 capture_output=True, text=True, check=True).stdout
        (self.fixtures / "photo.pdf").unlink()
        self.assertIn(" gray ", listing)

    def test_nautilus_closing_the_progress_bar_cancels_cleanly(self):
        for number in range(8):
            shutil.copy(self.photo, self.work / f"page{number}.jpg")
        pages = sorted(self.work.glob("page*.jpg"))
        # Close the window once pages are being processed, not during startup.
        result, calls = self.nautilus(*pages, zenity_progress="sleep 2.5; exit 1")
        log = (self.work / "cache/paper-exorcist/last-run.log").read_text()
        self.assertEqual(result.returncode, 130, log)
        self.assertIn("İşlem iptal edildi", log)
        self.assertIn("iptal edildi", calls)
        self.assertEqual(list(self.work.glob("*.pdf")) + list(self.work.glob(".paper-exorcist-*")), [])

    def test_nautilus_shows_errors_in_a_dialog(self):
        broken = self.work / "broken.jpg"
        broken.write_bytes(b"not a jpeg")
        result, calls = self.nautilus(broken)
        self.assertEqual(result.returncode, 1)
        self.assertIn("zenity --error", calls)
        self.assertIn("broken.jpg", calls)

    def test_strict_and_keep_going_cannot_be_combined(self):
        result = self.run_script("--no-ocr", "--strict", "-k", "-o", self.work / "out.pdf", self.photo, expect=2)
        self.assertIn("--strict", result.stderr)
        self.assertFalse((self.work / "out.pdf").exists())

    def test_keep_going_survives_damaged_archives(self):
        junk = self.work / "junk.zip"
        junk.write_bytes(b"not a zip at all")
        output = self.work / "junk.pdf"
        self.run_script("--no-ocr", "-o", output, junk, self.photo, expect=1)
        result = self.run_script("--no-ocr", "-k", "-o", output, junk, self.photo, expect=2)
        self.assertIn("Atlandı", result.stderr)
        self.assertEqual(page_count(output), 1)
        # Only the damaged member is lost, not its healthy neighbour.
        damaged = self.work / "damaged.zip"
        with zipfile.ZipFile(damaged, "w", zipfile.ZIP_STORED) as zf:
            zf.write(self.photo, "a.jpg")
            zf.write(self.photo, "b.jpg")
            offset = zf.getinfo("a.jpg").header_offset + 30 + len("a.jpg") + 2000
        data = bytearray(damaged.read_bytes())
        data[offset] ^= 0xff
        damaged.write_bytes(data)
        output = self.work / "damaged.pdf"
        self.run_script("--no-ocr", "-o", output, damaged, expect=1)
        result = self.run_script("--no-ocr", "-k", "-j", 2, "-o", output, damaged, expect=2)
        self.assertIn("damaged.zip!a.jpg", result.stderr)
        self.assertEqual(page_count(output), 1)

    def test_keep_going_stops_when_nothing_or_a_limit_remains(self):
        junk = self.work / "junk.zip"
        junk.write_bytes(b"not a zip at all")
        output = self.work / "out.pdf"
        for jobs in (1, 2):
            result = self.run_script("--no-ocr", "-k", "-j", jobs, "-o", output, junk, expect=1)
            self.assertIn("Hiçbir sayfa", result.stderr)
        archive = self.work / "pages.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.write(self.photo, "a.jpg")
            zf.write(self.photo, "b.jpg")
        result = self.run_script("--no-ocr", "-k", "--zip-max-files", 1, "-o", output, archive, expect=1)
        self.assertIn("--zip-max-files", result.stderr)
        self.assertFalse(output.exists())

    def test_output_name_defaults_to_the_single_input(self):
        result = self.run_script("--no-ocr", self.photo)
        self.assertIn("photo.pdf", result.stdout)
        self.assertEqual(page_count(self.work / "photo.pdf"), 1)
        folder = self.work / "scans.v2"
        folder.mkdir()
        shutil.copy(self.photo, folder)
        self.run_script("--no-ocr", folder)
        self.assertEqual(page_count(self.work / "scans.v2.pdf"), 1)
        result = self.run_script("--no-ocr", self.photo, self.photo, expect=1)
        self.assertIn("-o", result.stderr)

    def test_filesystem_without_hard_links_or_chmod(self):
        # What a FAT/exFAT USB stick does to the final publish step.
        source = SCRIPT.read_text(encoding="utf-8")
        engine = source.split("<<'PYTHON'\n", 1)[1].rsplit("PYTHON", 1)[0]
        harness = self.work / "harness.py"
        harness.write_text(textwrap.dedent("""\
            import os, sys
            def refuse(*args, **kwargs):
                raise PermissionError(1, "Operation not permitted")
            os.link = os.chmod = refuse
            engine = open(sys.argv[1], encoding="utf-8").read()
            sys.argv = ["paper-exorcist"] + sys.argv[2:]
            exec(compile(engine, "engine", "exec"), {"__name__": "__main__"})
        """))
        engine_path = self.work / "engine.py"
        engine_path.write_text(engine, encoding="utf-8")
        output = self.work / "usb.pdf"
        command = [sys.executable, str(harness), str(engine_path), "--no-ocr", "-o", str(output), str(self.photo)]
        result = subprocess.run(command, capture_output=True, text=True, cwd=self.work)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(page_count(output), 1)
        self.assertEqual([p.name for p in self.work.glob(".paper-exorcist-*")], [])

    def test_no_ocr_works_without_tesseract(self):
        env = dict(os.environ, PATH="/nonexistent")
        self.run_script("--no-ocr", "-o", self.work / "out.pdf", self.photo, env=env)
        result = self.run_script("-o", self.work / "ocr.pdf", self.photo, env=env, expect=1)
        self.assertIn("Tesseract", result.stderr)

    def test_rotate_auto_turns_sideways_photo_upright(self):
        sideways = make_photo(self.work / "sideways.jpg", LINES, rotate=90)
        result = self.run_script("--rotate", "auto", "--ocr-lang", "eng", "-o", self.work / "out.pdf", sideways)
        self.assertIn("döndürüldü", result.stderr)
        self.assertIn("haunted rectangle", page_text(self.work / "out.pdf"))

    def test_debug_dir_shows_corners_and_crop_hint(self):
        debug = self.work / "debug"
        result = self.run_script("--no-ocr", "--debug-dir", debug, "-o", self.work / "out.pdf", self.photo)
        self.assertIn("--crop önerisi", result.stderr)
        self.assertEqual(sorted(p.name for p in debug.iterdir()),
                         ["0001-photo-detect.jpg", "0001-photo-page.jpg"])

    def test_keep_going_skips_broken_pages(self):
        broken = self.work / "broken.png"
        broken.write_bytes(b"definitely not a png")
        output = self.work / "out.pdf"
        result = self.run_script("--no-ocr", "-o", output, self.photo, broken, expect=1)
        self.assertIn("broken.png", result.stderr)
        self.assertFalse(output.exists())
        result = self.run_script("--no-ocr", "-k", "-o", output, self.photo, broken, expect=2)
        self.assertIn("Atlandı", result.stderr)
        self.assertEqual(page_count(output), 1)

    def test_heic_goes_through_heif_convert_and_ignores_depth_maps(self):
        # A stand-in converter: copies the "HEIC" (really a PNG) and adds a
        # depth map the way heif-convert does for iPhone portrait photos.
        tools = self.work / "bin"
        tools.mkdir()
        stub = tools / "heif-convert"
        stub.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import shutil, sys
            from pathlib import Path
            out = Path(sys.argv[2])
            shutil.copy(sys.argv[1], out)
            shutil.copy(sys.argv[1], out.with_name(out.stem + "-depth.png"))
        """))
        stub.chmod(0o755)
        heic = self.work / "IMG_0001.HEIC"
        make_photo(self.work / "source.png", LINES)
        shutil.copy(self.work / "source.png", heic)
        env = dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}", PYTHONNOUSERSITE="1")
        result = self.run_script("--no-ocr", "-o", self.work / "out.pdf", heic, env=env)
        self.assertIn("perspektif düzeltildi", result.stderr)
        self.assertNotIn("HEIC içinde", result.stderr)
        self.assertEqual(page_count(self.work / "out.pdf"), 1)

    def test_heic_without_converter_explains_how_to_install(self):
        heic = self.work / "IMG_0001.heic"
        heic.write_bytes(b"\0")
        # PYTHONNOUSERSITE hides a pillow-heif installed with pip --user.
        env = dict(os.environ, PATH="/nonexistent", PYTHONNOUSERSITE="1")
        result = self.run_script("--no-ocr", "-o", self.work / "out.pdf", heic, env=env, expect=1)
        self.assertIn("libheif-examples", result.stderr)
        self.assertIn("pip install --user pillow-heif", result.stderr)

    def old_heif_convert(self):
        """Ubuntu 22.04's heif-convert, faced with a photo from a newer iPhone."""
        tools = self.work / "bin"
        tools.mkdir()
        stub = tools / "heif-convert"
        stub.write_text("#!/bin/sh\necho 'Could not read HEIF/AVIF file: Invalid input: Unspecified: "
                        "Too many auxiliary image references' >&2\nexit 1\n")
        stub.chmod(0o755)
        heic = self.work / "IMG_0828.HEIC"
        make_photo(self.work / "source.png", LINES)
        shutil.copy(self.work / "source.png", heic)
        return dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}", PYTHONNOUSERSITE="1"), heic

    def test_old_heif_convert_points_to_pillow_heif(self):
        env, heic = self.old_heif_convert()
        result = self.run_script("--no-ocr", "-o", self.work / "out.pdf", heic, env=env, expect=1)
        self.assertIn("Too many auxiliary image references", result.stderr)
        self.assertIn("pip install --user pillow-heif", result.stderr)

    def test_pillow_heif_reads_what_heif_convert_cannot(self):
        env, heic = self.old_heif_convert()
        # A stand-in for pillow-heif: the "HEIC" is really a PNG.
        library = self.work / "lib"
        library.mkdir()
        (library / "pillow_heif.py").write_text(textwrap.dedent("""\
            from PIL import Image

            class HeifFile:
                def __init__(self, path):
                    self.path = path

                def __len__(self):
                    return 1

                def to_pillow(self):
                    return Image.open(self.path)

            def open_heif(path, convert_hdr_to_8bit=False):
                assert convert_hdr_to_8bit
                return HeifFile(path)
        """))
        env["PYTHONPATH"] = str(library)
        result = self.run_script("--no-ocr", "-o", self.work / "out.pdf", heic, env=env)
        self.assertIn("perspektif düzeltildi", result.stderr)
        self.assertEqual(page_count(self.work / "out.pdf"), 1)

    @unittest.skipUnless(shutil.which("heif-enc") and shutil.which("heif-convert"),
                         "libheif-examples is not installed")
    def test_real_heic(self):
        heic = self.work / "photo.heic"
        subprocess.run(["heif-enc", "-q", "90", "-o", str(heic), str(self.photo)],
                       check=True, capture_output=True)
        self.run_script("--ocr-lang", "eng", "-o", self.work / "out.pdf", heic)
        self.assertIn("haunted rectangle", page_text(self.work / "out.pdf"))


if __name__ == "__main__":
    unittest.main()
