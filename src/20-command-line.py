class ArchiveLimitError(ValueError):
    """A safety limit, not a damaged file: --keep-going must not walk past it."""


def load_dependencies():
    global cv2, np, Image, ImageOps, ImageReader, canvas, A4, LETTER, pdfmetrics, TTFont
    try:
        import cv2
        import numpy as np
        from PIL import Image, ImageOps
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A4, LETTER
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab import rl_config
    except ImportError as exc:
        raise ValueError(say("Missing Python dependency: {error}.\n"
                             "Install: sudo apt install python3-opencv python3-pil python3-reportlab\n"
                             "Using a custom Python? Check the PAPER_EXORCIST_PYTHON variable.",
                             error=exc)) from exc
    # ASCII85 turns image streams into text and makes every page ~25% larger.
    rl_config.useA85 = 0


def crop_argument(value):
    try:
        x, y, width, height = map(int, value.split(","))
        if min(x, y) < 0 or min(width, height) < 2:
            raise ValueError
        return x, y, width, height
    except ValueError:
        raise argparse.ArgumentTypeError(say("Crop must look like X,Y,WIDTH,HEIGHT; X/Y >= 0, width/height >= 2."))


def default_jobs():
    # Tesseract already uses a few threads per page; more than four
    # processes mostly trades memory for little extra speed.
    return max(1, min(4, os.cpu_count() or 1))


def arguments():
    if LANGUAGE == "tr":
        argparse._ = lambda text: ARGPARSE_TURKISH.get(text, text)
    parser = argparse.ArgumentParser(
        prog="paper-exorcist",
        description=say("Crop document photos, fix their perspective, add searchable text\n"
                        "and bind them into one PDF, or retype their text into an editable DOCX."),
        epilog=say(EPILOG),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("inputs", nargs="*", metavar=say("IMAGE_ZIP_DIR"),
                        help=say("Photos, ZIP archives or folders, in page order"))
    parser.add_argument("-o", "--output", metavar=say("FILE"),
                        help=say("Output PDF, or .docx, .md or .tex for editable text; for a single input defaults to INPUT_NAME.pdf here"))
    parser.add_argument("-r", "--recursive", action="store_true", help=say("Look inside subfolders too"))
    parser.add_argument("-f", "--force", action="store_true", help=say("Overwrite an existing PDF"))
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs(), metavar=say("N"),
                        help=say("Pages processed at once (default: cores, at most 4)"))
    parser.add_argument("-k", "--keep-going", action="store_true",
                        help=say("Skip pages that fail and build the PDF from the rest (exit status 2)"))
    parser.add_argument("--book", metavar=say("DIR"),
                        help=say("Keep every page read in this folder: go on after a stop, add photos later"))
    parser.add_argument("--check", action="store_true",
                        help=say("With --book: compare photo and text in the browser and correct what was misread"))
    parser.add_argument("--reread", action="store_true",
                        help=say("With --book: read these photos again, even if nothing changed"))
    parser.add_argument("--debug-dir", metavar=say("DIR"),
                        help=say("Save the detected corners and the final page image in this folder"))
    crop = parser.add_mutually_exclusive_group()
    crop.add_argument("--crop", type=crop_argument, metavar="X,Y,W,H", help=say("Crop by hand, in pixels"))
    crop.add_argument("--no-auto-crop", action="store_true", help=say("Use the whole image"))
    parser.add_argument("--strict", action="store_true", help=say("Stop without a PDF when no document is found"))
    parser.add_argument("--split", action="store_true",
                        help=say("Cut two-page book spreads at the gutter into two pages"))
    parser.add_argument("--no-dewarp", dest="dewarp", action="store_false",
                        help=say("Leave curved book pages curved"))
    parser.add_argument("--min-area", type=float, default=0.15, metavar=say("RATIO"),
                        help=say("Smallest share of the image a document must cover (default: 0.15)"))
    parser.add_argument("--mode", choices=("color", "gray", "bw", "scan"), default="color",
                        help=say("Color, gray, black-and-white or shadow-reduced scan (default: color)"))
    parser.add_argument("--compression", choices=("auto", "lossless", "jpeg"), default="auto",
                        help=say("Image compression in the PDF; auto recompresses JPEG/HEIC sources as JPEG (default: auto)"))
    parser.add_argument("--jpeg-quality", type=int, default=92, metavar="1-100",
                        help=say("JPEG quality (default: 92)"))
    parser.add_argument("--rotate", choices=("0", "90", "180", "270", "auto"), default="0",
                        help=say("Rotate clockwise after cropping; auto lets Tesseract guess (default: 0)"))
    parser.add_argument("--paper", choices=("a4", "letter", "image"), default="a4",
                        help=say("Page size; image: the image's own size at --dpi (default: a4)"))
    parser.add_argument("--dpi", type=int, default=300, help=say("DPI for --paper image (default: 300)"))
    parser.add_argument("--margin-mm", type=float, default=5.0, metavar="MM",
                        help=say("Page margin in the PDF (default: 5 mm)"))
    parser.add_argument("--zip-max-mb", type=int, default=1024, metavar="MiB",
                        help=say("Limit on the total unpacked image size from ZIPs (default: 1024 MiB)"))
    parser.add_argument("--zip-max-files", type=int, default=5000, metavar=say("N"),
                        help=say("Limit on the number of images taken from ZIPs (default: 5000)"))
    ocr = parser.add_mutually_exclusive_group()
    ocr.add_argument("--ocr", dest="ocr", action="store_true", help=say("Add selectable text (default)"))
    ocr.add_argument("--no-ocr", dest="ocr", action="store_false", help=say("Images only, no OCR"))
    parser.set_defaults(ocr=True)
    parser.add_argument("--ocr-lang", default="tur+eng", metavar=say("LANG"),
                        help=say("Tesseract languages, e.g. tur+eng or eng (default: tur+eng)"))
    parser.add_argument("--ocr-psm", type=int, choices=(3, 4, 6, 11), default=3,
                        help=say("OCR layout: 3 automatic, 4 columns, 6 one text block, 11 scattered text (default: 3)"))
    parser.add_argument("--ocr-preprocess", choices=("scan", "none"), default="scan",
                        help=say("Shadow cleanup for OCR only; the PDF image is unchanged (default: scan)"))
    parser.add_argument("--ocr-timeout", type=float, default=120, metavar=say("SECONDS"),
                        help=say("OCR time limit per page (default: 120 seconds)"))
    parser.add_argument("--no-formulas", dest="formulas", action="store_false",
                        help=say("Leave formulas in a .docx as OCR reads them, not as equations"))
    parser.add_argument("--no-figures", dest="figures", action="store_false",
                        help=say("Leave drawings and photographs out of a .docx"))
    parser.add_argument("--no-colors", dest="colors", action="store_false",
                        help=say("Write colored text in a .docx or .tex in black"))
    parser.add_argument("--contents", action="store_true",
                        help=say("Start a .docx or .tex with a table of contents made from its headings"))
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}",
                        help=say("Show the version and exit"))
    parser.set_defaults(docx=False)
    args = parser.parse_args()
    if not args.inputs and not args.book:
        parser.error(say("Give at least one photo, ZIP archive or folder."))
    if args.reread and not (args.book and args.inputs):
        parser.error(say("--reread needs --book and the photos to read again."))
    if args.check and (not args.book or args.output):
        parser.error(say("--check needs --book, and writes no file of its own: drop -o."))
    if args.book and not args.ocr:
        parser.error(say("--book keeps what was read, so it needs OCR: drop --no-ocr."))
    if not math.isfinite(args.min_area) or not 0.01 <= args.min_area < 0.95:
        parser.error(say("--min-area must be between 0.01 and 0.95 (0.95 excluded)."))
    if not 36 <= args.dpi <= 1200:
        parser.error(say("--dpi must be between 36 and 1200."))
    if not math.isfinite(args.margin_mm) or not 0 <= args.margin_mm <= 50:
        parser.error(say("--margin-mm must be between 0 and 50."))
    if args.strict and (args.crop or args.no_auto_crop):
        parser.error(say("--strict only works with automatic cropping."))
    if args.strict and args.keep_going:
        parser.error(say("--strict stops at the first problem, --keep-going carries on; pick one."))
    if args.zip_max_mb < 1 or args.zip_max_files < 1:
        parser.error(say("--zip-max-mb and --zip-max-files must be at least 1."))
    if not 1 <= args.jpeg_quality <= 100:
        parser.error(say("--jpeg-quality must be between 1 and 100."))
    if not 1 <= args.jobs <= 64:
        parser.error(say("--jobs must be between 1 and 64."))
    if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", args.ocr_lang):
        parser.error(say("--ocr-lang must look like tur+eng."))
    if not math.isfinite(args.ocr_timeout) or args.ocr_timeout <= 0:
        parser.error(say("--ocr-timeout must be positive and finite."))
    return args
