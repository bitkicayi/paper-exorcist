#!/usr/bin/env bash
# Ubuntu 22.04: Bash entry point with an embedded Python image-processing engine.
set -euo pipefail

python_bin="${PAPER_EXORCIST_PYTHON:-/usr/bin/python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
    case "${PAPER_EXORCIST_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in
        tr* | TR*) printf 'Hata: Python bulunamadı: %s\nKurulum: ' "$python_bin" >&2 ;;
        *) printf 'Error: Python not found: %s\nInstall: ' "$python_bin" >&2 ;;
    esac
    printf 'sudo apt install python3 python3-opencv python3-pil python3-reportlab\n' >&2
    exit 127
fi

exec "$python_bin" - "$@" <<'PYTHON'
import argparse
import collections
import concurrent.futures
import contextlib
import csv
import gc
import io
import math
import multiprocessing
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import warnings
import zipfile

VERSION = "1.7.0"
IMAGE_FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP",
    ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF",
}
# iPhone photos arrive as HEIC; heif-convert (libheif-examples) decodes them.
HEIF_SUFFIXES = {".heic", ".heif"}
PAGE_SUFFIXES = set(IMAGE_FORMATS) | HEIF_SUFFIXES
# A document candidate whose rim is more colored than this has swallowed background.
COLORED_RIM_LIMIT = 0.08
# How far from the page's own color (in Lab a/b) a pixel must be to count as not paper.
RIM_COLOR_DISTANCE = 16
# Letters shorter than this (in pixels) cost Tesseract words; measured on real phone photos.
SMALL_LETTER_PX = 10
# Sharpness near the ink with letters scaled to 20 px. Real phone photos measured 84
# and up; text blurred enough to lose words measured below 10.
BLURRY_SHARPNESS = 30
# A book's fold is at least this much darker than the paper next to it (0.92 = 8%).
# Measured: 0.55 on a spread, 0.99-1.00 on table-of-contents gaps in single pages.
GUTTER_SHADOW = 0.92
# Exit status when --keep-going skipped pages but still produced a PDF.
EXIT_PARTIAL = 2


def interface_language():
    """Turkish when PAPER_EXORCIST_LANG or the locale asks for it, English otherwise."""
    for name in ("PAPER_EXORCIST_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "")
        if value:
            return "tr" if value.lower().startswith("tr") else "en"
    return "en"


LANGUAGE = interface_language()

# English is the source text; this is what the Turkish locale reads instead.
TURKISH = {
    "Missing Python dependency: {error}.\nInstall: sudo apt install python3-opencv python3-pil python3-reportlab\nUsing a custom Python? Check the PAPER_EXORCIST_PYTHON variable.":
        "Eksik Python bağımlılığı: {error}.\nKurulum: sudo apt install python3-opencv python3-pil python3-reportlab\nÖzel Python ortamı kullanıyorsanız PAPER_EXORCIST_PYTHON değişkenini kontrol edin.",
    "Crop must look like X,Y,WIDTH,HEIGHT; X/Y >= 0, width/height >= 2.":
        "Kırpma X,Y,GENİŞLİK,YÜKSEKLİK biçiminde olmalı; X/Y >= 0, genişlik/yükseklik >= 2.",
    "examples:\n  paper-exorcist photo.jpg                     one photo, one pdf: photo.pdf\n  paper-exorcist --mode scan -o book.pdf pages.zip\n  paper-exorcist --rotate auto -k -o all.pdf ./photos\n\nexit status: 0 done, 1 error, 2 done but pages were skipped (--keep-going),\n130 cancelled.\nlanguage: turkish when the locale is turkish; PAPER_EXORCIST_LANG=en or tr\ndecides instead.\nmore: man paper-exorcist":
        "örnekler:\n  paper-exorcist foto.jpg                      tek fotoğraf, tek pdf: foto.pdf\n  paper-exorcist --mode scan -o kitap.pdf sayfalar.zip\n  paper-exorcist --rotate auto -k -o hepsi.pdf ./fotograflar\n\nçıkış kodu: 0 tamam, 1 hata, 2 tamam ama sayfa atlandı (--keep-going),\n130 iptal.\ndil: yerel ayar Türkçeyse Türkçe; PAPER_EXORCIST_LANG=en veya tr ile\nseçilebilir.\nayrıntılar: man paper-exorcist",
    "Crop document photos, fix their perspective, add searchable text\nand bind them into one PDF.":
        "Belge fotoğraflarını kırp, perspektiflerini düzelt, aranabilir metin\nekle ve tek PDF'te topla.",
    "Photos, ZIP archives or folders, in page order":
        "Sayfa sırasıyla fotoğraflar, ZIP arşivleri veya klasörler",
    "IMAGE_ZIP_DIR":
        "RESİM_ZIP_KLASÖR",
    "N":
        "SAYI",
    "DIR":
        "KLASÖR",
    "RATIO":
        "ORAN",
    "LANG":
        "DİL",
    "SECONDS":
        "SANİYE",
    "Output PDF; for a single input defaults to INPUT_NAME.pdf here":
        "Çıktı PDF yolu; tek girdide varsayılan: bu klasörde GİRDİ_ADI.pdf",
    "Look inside subfolders too":
        "Klasörlerin altına da bak",
    "Overwrite an existing PDF":
        "Mevcut PDF'in üzerine yaz",
    "Pages processed at once (default: cores, at most 4)":
        "Aynı anda işlenecek sayfa sayısı (varsayılan: çekirdek sayısı, en fazla 4)",
    "Skip pages that fail and build the PDF from the rest (exit status 2)":
        "İşlenemeyen sayfaları atla; PDF'i kalan sayfalarla oluştur (çıkış kodu 2)",
    "Save the detected corners and the final page image in this folder":
        "Algılanan köşeleri ve son sayfa görüntüsünü bu klasöre kaydet",
    "Crop by hand, in pixels":
        "Piksel cinsinden elle kırp",
    "Use the whole image":
        "Görüntünün tamamını kullan",
    "Stop without a PDF when no document is found":
        "Belge algılanamazsa PDF oluşturmadan dur",
    "Smallest share of the image a document must cover (default: 0.15)":
        "Belgenin kaplaması gereken en küçük alan oranı (varsayılan: 0.15)",
    "Color, gray, black-and-white or shadow-reduced scan (default: color)":
        "Renkli, gri, siyah-beyaz veya gölge azaltılmış tarama (varsayılan: color)",
    "Image compression in the PDF; auto recompresses JPEG/HEIC sources as JPEG (default: auto)":
        "PDF resim sıkıştırması; auto: JPEG/HEIC kaynakları JPEG olarak sıkıştır (varsayılan: auto)",
    "JPEG quality (default: 92)":
        "JPEG sıkıştırma kalitesi (varsayılan: 92)",
    "Rotate clockwise after cropping; auto lets Tesseract guess (default: 0)":
        "Kırpmadan sonra saat yönünde döndür; auto: Tesseract yönü tahmin eder (varsayılan: 0)",
    "Page size; image: the image's own size at --dpi (default: a4)":
        "Sayfa boyutu; image: görüntünün --dpi ile kendi boyutu (varsayılan: a4)",
    "DPI for --paper image (default: 300)":
        "--paper image için DPI (varsayılan: 300)",
    "Page margin in the PDF (default: 5 mm)":
        "PDF sayfa kenar boşluğu (varsayılan: 5 mm)",
    "Limit on the total unpacked image size from ZIPs (default: 1024 MiB)":
        "ZIP'lerden açılacak toplam resim boyutu sınırı (varsayılan: 1024 MiB)",
    "Limit on the number of images taken from ZIPs (default: 5000)":
        "ZIP'lerden açılacak toplam resim sayısı sınırı (varsayılan: 5000)",
    "Add selectable text (default)":
        "Seçilebilir metin ekle (varsayılan)",
    "Images only, no OCR":
        "OCR yapmadan yalnızca görüntüyü ekle",
    "Tesseract languages, e.g. tur+eng or eng (default: tur+eng)":
        "Tesseract dilleri; örnek: tur+eng veya eng (varsayılan: tur+eng)",
    "OCR layout: 3 automatic, 4 columns, 6 one text block, 11 scattered text (default: 3)":
        "OCR yerleşimi: 3 otomatik, 4 sütun, 6 metin bloğu, 11 dağınık metin (varsayılan: 3)",
    "Shadow cleanup for OCR only; the PDF image is unchanged (default: scan)":
        "OCR için gölge temizliği; PDF görüntüsünü değiştirmez (varsayılan: scan)",
    "OCR time limit per page (default: 120 seconds)":
        "Sayfa başına OCR süre sınırı (varsayılan: 120 saniye)",
    "Show the version and exit":
        "Sürümü göster ve çık",
    "--min-area must be between 0.01 and 0.95 (0.95 excluded).":
        "--min-area 0.01 ile 0.95 arasında olmalı (0.95 hariç).",
    "--dpi must be between 36 and 1200.":
        "--dpi 36 ile 1200 arasında olmalı.",
    "--margin-mm must be between 0 and 50.":
        "--margin-mm 0 ile 50 arasında olmalı.",
    "--strict only works with automatic cropping.":
        "--strict yalnızca otomatik kırpma ile kullanılabilir.",
    "--strict stops at the first problem, --keep-going carries on; pick one.":
        "--strict ilk sorunda durur, --keep-going devam eder; birlikte kullanılamaz.",
    "--zip-max-mb and --zip-max-files must be at least 1.":
        "--zip-max-mb ve --zip-max-files en az 1 olmalı.",
    "--jpeg-quality must be between 1 and 100.":
        "--jpeg-quality 1 ile 100 arasında olmalı.",
    "--jobs must be between 1 and 64.":
        "--jobs 1 ile 64 arasında olmalı.",
    "--ocr-lang must look like tur+eng.":
        "--ocr-lang dil kodları tur+eng biçiminde olmalı.",
    "--ocr-timeout must be positive and finite.":
        "--ocr-timeout pozitif ve sonlu olmalı.",
    "No supported images or ZIPs in the folder: {path}":
        "Klasörde desteklenen resim veya ZIP bulunamadı: {path}",
    "No supported image, ZIP or folder: {path}":
        "Desteklenen resim, ZIP veya klasör bulunamadı: {path}",
    "{prefix}Skipped: {label}: {reason}":
        "{prefix}Atlandı: {label}: {reason}",
    "No supported images in the archive.":
        "Arşivde desteklenen resim bulunamadı.",
    "Too many images in ZIPs; raise the limit with --zip-max-files.":
        "ZIP resim sayısı sınırı aşıldı; --zip-max-files ile artırabilirsiniz.",
    "Unpacked ZIP size limit exceeded; raise it with --zip-max-mb.":
        "Açılmış ZIP boyutu sınırı aşıldı; --zip-max-mb ile artırabilirsiniz.",
    "Encrypted ZIP images are not supported.":
        "Şifreli ZIP resmi desteklenmiyor.",
    "Unpacked ZIP size limit exceeded (--zip-max-mb).":
        "Açılmış ZIP boyutu sınırı aşıldı (--zip-max-mb).",
    "Could not open ZIP: {path}: {error}":
        "ZIP açılamadı: {path}: {error}",
    "Content is not {format}: {label}":
        "İçerik {format} biçiminde değil: {label}",
    "Animated or multi-page images are not supported: {label}":
        "Animasyonlu/çok sayfalı resim desteklenmiyor: {label}",
    "The image must be at least 2 x 2 pixels: {label}":
        "Görüntü en az 2 x 2 piksel olmalı: {label}",
    "HEIC conversion timed out.":
        "HEIC dönüştürme zaman aşımı.",
    "Could not convert HEIC: {error}":
        "HEIC dönüştürülemedi: {error}",
    "The HEIC converter produced no image.":
        "HEIC dönüştürücü resim üretmedi.",
    "Warning: the HEIC holds {count} images; only the first is used.":
        "Uyarı: HEIC içinde {count} resim var; yalnızca ilki kullanılıyor.",
    "full image":
        "tam görüntü",
    "The crop goes past the image: {label} ({width}x{height})":
        "Kırpma görüntü sınırlarını aşıyor: {label} ({width}x{height})",
    "cropped by hand":
        "elle kırpıldı",
    "Document border not found":
        "Belge sınırı algılanamadı",
    "Warning: {message}; using the full image.":
        "Uyarı: {message}; tam görüntü kullanılıyor.",
    "document cropped / perspective fixed":
        "belge kırpıldı / perspektif düzeltildi",
    "Corners: {corners}; --crop suggestion: {crop}":
        "Köşeler: {corners}; --crop önerisi: {crop}",
    "Orientation: too little text, left as it was.":
        "Yön: metin az, olduğu gibi bırakıldı.",
    "Orientation: {angle}° suggested but confidence is low ({confidence:.1f}); not rotated.":
        "Yön: {angle}° önerildi ama güven düşük ({confidence:.1f}); döndürülmedi.",
    "Orientation: rotated {angle}° (confidence {confidence:.1f}).":
        "Yön: {angle}° döndürüldü (güven {confidence:.1f}).",
    "Debug: {path}":
        "Hata ayıklama: {path}",
    "Tesseract is needed for selectable text and --rotate auto.\nInstall: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\nFor an image-only PDF, use --no-ocr.":
        "Seçilebilir metin ve --rotate auto için Tesseract gerekli.\nKurulum: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\nYalnızca görüntü içeren PDF için --no-ocr kullanabilirsiniz.",
    "Timed out while asking Tesseract for its languages.":
        "Tesseract dil listesi alınırken zaman aşımı oluştu.",
    "Tesseract failed to start: {error}":
        "Tesseract başlatılamadı: {error}",
    "Missing OCR language pack: {languages}.\nTurkish/English: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\nFor --rotate auto: sudo apt install tesseract-ocr-osd\nInstalled languages: tesseract --list-langs":
        "OCR dil paketi eksik: {languages}.\nTürkçe/İngilizce kurulumu: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\n--rotate auto için: sudo apt install tesseract-ocr-osd\nYüklü dilleri görmek için: tesseract --list-langs",
    "No font for the OCR text. Install: sudo apt install fonts-dejavu-core":
        "OCR metin fontu bulunamadı. Kurulum: sudo apt install fonts-dejavu-core",
    "OCR timed out: raise the limit with --ocr-timeout.":
        "OCR zaman aşımı: --ocr-timeout ile süreyi artırabilirsiniz.",
    "Tesseract OCR failed: {error}":
        "Tesseract OCR başarısız: {error}",
    "Tesseract returned no valid TSV text data.":
        "Tesseract geçerli TSV metin verisi döndürmedi.",
    "Tesseract returned invalid word coordinates.":
        "Tesseract geçersiz sözcük koordinatları döndürdü.",
    "The margin is too large for the page.":
        "Kenar boşluğu sayfa için fazla büyük.",
    "OCR: {count} words; {languages}":
        "OCR: {count} sözcük; {languages}",
    "Warning: OCR found no readable text on this page.":
        "Uyarı: Bu sayfada OCR ile okunabilir metin bulunamadı.",
    "Several inputs need an output PDF path: use -o.":
        "Birden fazla girdi için -o ile çıktı PDF yolu verin.",
    "Could not derive an output name; give one with -o.":
        "Çıktı adı türetilemedi; -o ile çıktı PDF yolu verin.",
    "The output must end in .pdf.":
        "Çıktı dosyasının uzantısı .pdf olmalı.",
    "The output folder does not exist: {path}":
        "Çıktı klasörü mevcut değil: {path}",
    "The output cannot be a symbolic link: {path}":
        "Çıktı sembolik bağlantı olamaz: {path}",
    "The output already exists: {path}. Use --force to replace it.":
        "Çıktı zaten var: {path}. Değiştirmek için --force kullanın.",
    "The output cannot be one of the inputs.":
        "Çıktı bir girdi dosyasıyla aynı olamaz.",
    "HEIC/HEIF images need heif-convert.\nInstall: sudo apt install libheif-examples":
        "HEIC/HEIF resimleri için heif-convert gerekli.\nKurulum: sudo apt install libheif-examples",
    "Could not process: {label}: {error}":
        "İşlenemedi: {label}: {error}",
    "No page could be processed; no PDF was created.":
        "Hiçbir sayfa işlenemedi; PDF oluşturulmadı.",
    "Output appeared while working: {path}":
        "Çıktı işlem sırasında oluşturuldu: {path}",
    "Done: {path} ({count} page)":
        "Hazır: {path} ({count} sayfa)",
    "Done: {path} ({count} pages)":
        "Hazır: {path} ({count} sayfa)",
    "Warning: {count} items skipped: {items}":
        "Uyarı: {count} öğe atlandı: {items}",
    "\nCancelled.":
        "\nİşlem iptal edildi.",
    "Error: {error}":
        "Hata: {error}",
    "Cut two-page book spreads at the gutter into two pages":
        "Çift sayfalık kitap açılımlarını cilt boşluğundan ikiye böl",
    "Warning: small text (letters about {height:.0f} px, photo {megapixels:.1f} MP): OCR will miss words. Messaging apps shrink photos; send the original as a file.":
        "Uyarı: yazı küçük (harfler yaklaşık {height:.0f} px, fotoğraf {megapixels:.1f} MP): OCR kelime kaçıracak. Mesajlaşma uygulamaları fotoğrafı küçültür; aslını dosya olarak gönderin.",
    "Warning: small text (letters about {height:.0f} px): OCR will miss words. Get closer to the page.":
        "Uyarı: yazı küçük (harfler yaklaşık {height:.0f} px): OCR kelime kaçıracak. Sayfaya yaklaşın.",
    "Warning: the photo looks blurry: OCR will miss words. Hold still and let the camera focus.":
        "Uyarı: fotoğraf bulanık görünüyor: OCR kelime kaçıracak. Kıpırdamayın, kameranın odaklanmasını bekleyin.",
    "Warning: no gutter found for --split; kept as one page.":
        "Uyarı: --split için cilt boşluğu bulunamadı; tek sayfa olarak bırakıldı.",
    "split at the gutter":
        "cilt boşluğundan bölündü",
    "Warning: {count} of {total} photos look too small or blurry for good OCR; the warnings above say why.":
        "Uyarı: {total} fotoğraftan {count} tanesi iyi OCR için fazla küçük veya bulanık; nedenleri yukarıda.",
}
EPILOG = (
    "examples:\n"
    "  paper-exorcist photo.jpg                     one photo, one pdf: photo.pdf\n"
    "  paper-exorcist --mode scan -o book.pdf pages.zip\n"
    "  paper-exorcist --rotate auto -k -o all.pdf ./photos\n"
    "\n"
    "exit status: 0 done, 1 error, 2 done but pages were skipped (--keep-going),\n"
    "130 cancelled.\n"
    "language: turkish when the locale is turkish; PAPER_EXORCIST_LANG=en or tr\n"
    "decides instead.\n"
    "more: man paper-exorcist"
)
# argparse speaks for itself in a few places and Ubuntu ships it no Turkish.
ARGPARSE_TURKISH = {
    "usage: ": "kullanım: ",
    "positional arguments": "konumsal argümanlar",
    "options": "seçenekler",
    "optional arguments": "seçenekler",
    "show this help message and exit": "bu yardımı göster ve çık",
    "%(prog)s: error: %(message)s\n": "%(prog)s: hata: %(message)s\n",
    "the following arguments are required: %s": "şu argümanlar gerekli: %s",
    "unrecognized arguments: %s": "tanınmayan argümanlar: %s",
    "argument %(argument_name)s: %(message)s": "argüman %(argument_name)s: %(message)s",
    "invalid choice: %(value)r (choose from %(choices)s)": "geçersiz seçim: %(value)r (seçenekler: %(choices)s)",
    "invalid %(type)s value: %(value)r": "geçersiz %(type)s değeri: %(value)r",
    "expected one argument": "bir değer bekleniyor",
    "not allowed with argument %s": "%s ile birlikte kullanılamaz",
}


def say(text, **values):
    """The message in the user's language, with {placeholders} filled in."""
    if LANGUAGE == "tr":
        text = TURKISH.get(text, text)
    return text.format(**values) if values else text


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
                        "and bind them into one PDF."),
        epilog=say(EPILOG),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("inputs", nargs="+", metavar=say("IMAGE_ZIP_DIR"),
                        help=say("Photos, ZIP archives or folders, in page order"))
    parser.add_argument("-o", "--output", metavar="PDF",
                        help=say("Output PDF; for a single input defaults to INPUT_NAME.pdf here"))
    parser.add_argument("-r", "--recursive", action="store_true", help=say("Look inside subfolders too"))
    parser.add_argument("-f", "--force", action="store_true", help=say("Overwrite an existing PDF"))
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs(), metavar=say("N"),
                        help=say("Pages processed at once (default: cores, at most 4)"))
    parser.add_argument("-k", "--keep-going", action="store_true",
                        help=say("Skip pages that fail and build the PDF from the rest (exit status 2)"))
    parser.add_argument("--debug-dir", metavar=say("DIR"),
                        help=say("Save the detected corners and the final page image in this folder"))
    crop = parser.add_mutually_exclusive_group()
    crop.add_argument("--crop", type=crop_argument, metavar="X,Y,W,H", help=say("Crop by hand, in pixels"))
    crop.add_argument("--no-auto-crop", action="store_true", help=say("Use the whole image"))
    parser.add_argument("--strict", action="store_true", help=say("Stop without a PDF when no document is found"))
    parser.add_argument("--split", action="store_true",
                        help=say("Cut two-page book spreads at the gutter into two pages"))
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
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}",
                        help=say("Show the version and exit"))
    args = parser.parse_args()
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
            if source.format != expected:
                raise ValueError(say("Content is not {format}: {label}", format=expected, label=label))
            if getattr(source, "n_frames", 1) > 1:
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
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-heif-") as directory:
        try:
            result = subprocess.run([args.heif_convert, str(path), str(Path(directory) / "page.png")],
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=args.ocr_timeout)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(say("HEIC conversion timed out.")) from exc
        if result.returncode:
            raise ValueError(say("Could not convert HEIC: {error}", error=(result.stderr or result.stdout).strip()))
        # heif-convert also writes auxiliary images such as page-depth.png for
        # portrait photos; only top-level images (page.png, page-N.png) are pages.
        images = sorted((p for p in Path(directory).iterdir()
                         if re.fullmatch(r"page(?:-\d+)?\.png", p.name)), key=natural_key)
        if not images:
            raise ValueError(say("The HEIC converter produced no image."))
        if len(images) > 1:
            messages.append(say("Warning: the HEIC holds {count} images; only the first is used.", count=len(images)))
        return read_rgb(images[0], label)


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


def colored_rim(points, lab):
    """Share of pixels just inside a quad's border whose color is not the page's.

    The reference is the brighter half of the quad's own middle, which is paper
    whatever tint the lamp gave it. A desk glowing under an LED strip or a light
    wooden one can be as bright as the page; a candidate whose rim has their
    color swallowed background, and warping it bends the lines Tesseract reads.
    """
    inside = np.zeros(lab.shape[:2], np.uint8)
    cv2.fillConvexPoly(inside, np.rint(points).astype(np.int32), 1)
    sides = np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1)
    band = max(3, round(float(sides.min()) * 0.06))
    core = cv2.erode(inside, np.ones((2 * band + 1, 2 * band + 1), np.uint8)) > 0
    rim = (inside > 0) & ~core
    if not rim.any() or not core.any():
        return 0.0
    lightness = lab[..., 0][core]
    paper = np.median(lab[..., 1:][core][lightness >= np.median(lightness)], axis=0)
    distance = np.hypot(*(lab[..., 1:][rim] - paper).T)
    return float((distance > RIM_COLOR_DISTANCE).mean())


def detect_border_document(gray, min_area):
    """Recover near-upright large pages whose contour is broken by shadows."""
    h, w = gray.shape
    ink = text_mask(gray, central=True)
    iy, ix = np.nonzero(ink)
    if len(ix) < 200:
        return None
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 30, 100)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, threshold=50,
                            minLineLength=min(h, w) * 0.15, maxLineGap=25)
    if lines is None:
        return None
    groups = {key: [] for key in ("left", "right", "top", "bottom")}
    for x1, y1, x2, y2 in lines[:, 0].astype(float):
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if abs(dy) > h * 0.22 and abs(dx) < abs(dy) * 0.3:
            a, b = dx / dy, x1 - (dx / dy) * y1
            middle = a * h * 0.5 + b
            side = "left" if middle < 0.3 * w else "right" if middle > 0.7 * w else None
            if side is None:
                continue
            ys = np.linspace(max(min(y1, y2), h * 0.04), min(max(y1, y2), h * 0.98), 100)
            xs = a * ys + b
            direction = 1 if side == "left" else -1
            inner, outer = xs + direction * 10, xs - direction * 10
            valid = (inner >= 0) & (inner < w) & (outer >= 0) & (outer < w) & (ys >= 0) & (ys < h)
            if valid.sum() < 20:
                continue
            contrast = np.median(gray[ys[valid].astype(int), inner[valid].astype(int)].astype(float)
                                 - gray[ys[valid].astype(int), outer[valid].astype(int)])
        elif abs(dx) > w * 0.18 and abs(dy) < abs(dx) * 0.3:
            a, b = dy / dx, y1 - (dy / dx) * x1
            middle = a * w * 0.5 + b
            side = "top" if middle < 0.3 * h else "bottom" if middle > 0.7 * h else None
            if side is None:
                continue
            xs = np.linspace(max(min(x1, x2), w * 0.02), min(max(x1, x2), w * 0.98), 100)
            ys = a * xs + b
            direction = 1 if side == "top" else -1
            inner, outer = ys + direction * 10, ys - direction * 10
            valid = (inner >= 0) & (inner < h) & (outer >= 0) & (outer < h) & (xs >= 0) & (xs < w)
            if valid.sum() < 20:
                continue
            contrast = np.median(gray[inner[valid].astype(int), xs[valid].astype(int)].astype(float)
                                 - gray[outer[valid].astype(int), xs[valid].astype(int)])
        else:
            continue
        if contrast > 7:
            groups[side].append((length * min(contrast, 80), a, b))
    selected = {key: max(values) if values else None for key, values in groups.items()}
    if sum(value is not None for value in selected.values()) < 2:
        return None
    # Move edges outward if the proposed crop excludes central printed text.
    for side, values in selected.items():
        if values is None:
            continue
        score, a, b = values
        residual = ix - a * iy - b if side in ("left", "right") else iy - a * ix - b
        if side in ("left", "top"):
            shift = min(0, float(np.percentile(residual, 0.1)) - min(h, w) * 0.01)
        else:
            shift = max(0, float(np.percentile(residual, 99.9)) + min(h, w) * 0.01)
        selected[side] = (score, a, b + shift)
    defaults = {"left": (0, 0, 0), "right": (0, 0, w - 1),
                "top": (0, 0, 0), "bottom": (0, 0, h - 1)}
    points = []
    for vertical, horizontal in (("left", "top"), ("right", "top"),
                                  ("right", "bottom"), ("left", "bottom")):
        _, av, bv = selected[vertical] or defaults[vertical]
        _, ah, bh = selected[horizontal] or defaults[horizontal]
        y = (ah * bv + bh) / (1 - ah * av)
        points.append((av * y + bv, y))
    points = np.asarray(points, dtype=np.float32)
    points[:, 0] = np.clip(points[:, 0], 0, w - 1)
    points[:, 1] = np.clip(points[:, 1], 0, h - 1)
    if (cv2.contourArea(points) < h * w * max(0.4, min_area)
            or not plausible_quad(points) or text_coverage(points, ink) < 0.99):
        return None
    return points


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
        points = detect_border_document(raw_gray, min_area)
        if points is None or colored_rim(points, lab) > COLORED_RIM_LIMIT:
            return None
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


def scan_image(rgb):
    """Flatten uneven paper illumination while keeping grayscale text edges."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    size = max(15, round(max(gray.shape) / 25)) | 1
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    background = cv2.GaussianBlur(background, (3, 3), 0)
    normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
    black = min(100, float(np.percentile(normalized, 1)))
    return np.clip((normalized.astype(np.float32) - black) * 255 / (248 - black), 0, 255).astype(np.uint8)


def detect_rotation(rgb, args):
    """Ask Tesseract OSD how far the page must turn clockwise to stand upright."""
    gray = scan_image(rgb)
    scale = min(1.0, 2000 / max(gray.shape))
    if scale < 1:
        gray = cv2.resize(gray, (max(2, round(gray.shape[1] * scale)), max(2, round(gray.shape[0] * scale))),
                          interpolation=cv2.INTER_AREA)
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-osd-") as directory:
        path = Path(directory) / "page.pnm"
        Image.fromarray(gray).save(path, format="PPM")
        try:
            result = subprocess.run([args.tesseract, str(path), "stdout", "--psm", "0", "--dpi", "300"],
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=args.ocr_timeout)
        except subprocess.TimeoutExpired:
            return 0, None
    rotate = re.search(r"^Rotate:\s*(\d+)", result.stdout, re.M)
    confidence = re.search(r"^Orientation confidence:\s*([\d.]+)", result.stdout, re.M)
    # OSD exits non-zero on pages with too few characters; treat as upright.
    if result.returncode or not rotate or not confidence:
        return 0, None
    return int(rotate.group(1)) % 360, float(confidence.group(1))


def ink_mask(gray):
    """Dark marks on the paper: letters, mostly. Shadows are slow, ink is sudden."""
    darkness = cv2.subtract(cv2.medianBlur(gray, 51), gray)
    return (darkness > max(25.0, float(np.percentile(darkness, 99.5)) * 0.4)).astype(np.uint8)


def photo_quality(rgb, megapixels):
    """Warnings for photos OCR will struggle with: tiny letters or blur."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ink = ink_mask(gray)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    heights, widths = stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH]
    letters = ((heights >= 3) & (heights < gray.shape[0] * 0.08) & (widths < gray.shape[1] * 0.2)
               & (stats[1:, cv2.CC_STAT_AREA] >= 6))
    if letters.sum() <= 30:
        # A cover or a blank page: nothing worth judging.
        return []
    height = float(np.median(heights[letters]))
    warnings = []
    if height < SMALL_LETTER_PX:
        if megapixels < 2:
            warnings.append(say("Warning: small text (letters about {height:.0f} px, photo {megapixels:.1f} MP): "
                                "OCR will miss words. Messaging apps shrink photos; send the original as a file.",
                                height=height, megapixels=megapixels))
        else:
            warnings.append(say("Warning: small text (letters about {height:.0f} px): OCR will miss words. "
                                "Get closer to the page.", height=height))
    # Judge blur at a common letter size, so big soft letters are not punished.
    factor = 20 / height
    size = (max(2, round(gray.shape[1] * factor)), max(2, round(gray.shape[0] * factor)))
    resized = cv2.resize(gray, size, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC)
    near = cv2.resize(cv2.dilate(ink, np.ones((5, 5), np.uint8)), size, interpolation=cv2.INTER_NEAREST)
    if near.any() and cv2.Laplacian(resized, cv2.CV_64F)[near > 0].var() < BLURRY_SHARPNESS:
        warnings.append(say("Warning: the photo looks blurry: OCR will miss words. "
                            "Hold still and let the camera focus."))
    return warnings


def find_gutter(rgb):
    """The column where a two-page spread folds, or None when there is no such fold.

    Between the two pages runs a strip with no text: the margins and the gutter.
    The fold is the darkest column of the text-free strip nearest the middle,
    and it must be noticeably darker than the paper beside it.
    """
    width = rgb.shape[1]
    scale = min(1.0, 1000 / width)
    small = rgb if scale == 1 else cv2.resize(
        rgb, (max(2, round(width * scale)), max(2, round(rgb.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    rows = slice(round(h * 0.05), round(h * 0.95))
    window = np.ones(max(3, w // 100)) / max(3, w // 100)
    text = np.convolve(ink_mask(gray)[rows].mean(axis=0), window, mode="same")
    light = np.convolve(gray[rows].mean(axis=0), window, mode="same")
    sides = min(text[:round(w * 0.4)].mean(), text[round(w * 0.6):].mean())
    if sides < 0.002:
        return None
    start, stop = round(w * 0.35), round(w * 0.65)
    quiet = np.flatnonzero(text[start:stop] < sides * 0.15) + start
    if not len(quiet):
        return None
    runs = np.split(quiet, np.flatnonzero(np.diff(quiet) > 1) + 1)
    run = min(runs, key=lambda columns: abs(columns.mean() - w / 2))
    fold = int(run[np.argmin(light[run])])
    # A binding casts a shadow; the gap between a table of contents and its page
    # numbers does not. Without one, this is a single page with a quiet column.
    reach = round(w * 0.05)
    if light[fold] > light[max(0, run[0] - reach):run[-1] + reach + 1].max() * GUTTER_SHADOW:
        return None
    return round(fold / scale)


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
    messages.extend(quality)
    halves = [rgb]
    if args.split:
        gutter = find_gutter(rgb)
        if gutter is None:
            messages.append(say("Warning: no gutter found for --split; kept as one page."))
        else:
            halves = [rgb[:, :gutter].copy(), rgb[:, gutter:].copy()]
            status += "; " + say("split at the gutter")
    images = [finish_page(half, args) for half in halves]
    if args.debug_dir:
        messages.append(say("Debug: {path}", path=save_debug(index, label, source, corners, note, images, args)))
    sizes = " + ".join(f"{image.width}x{image.height}" for image in images)
    messages.insert(0, f"{original_w}x{original_h} -> {sizes}; {status}")
    return images, bool(quality)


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


def prepare_tools(args):
    args.heif_convert = shutil.which("heif-convert")
    args.tesseract = None
    languages = set(args.ocr_lang.split("+")) if args.ocr else set()
    if args.rotate == "auto":
        languages.add("osd")
    if not languages:
        return
    args.tesseract = shutil.which("tesseract")
    if args.tesseract is None:
        raise ValueError(
            say("Tesseract is needed for selectable text and --rotate auto.\n"
                "Install: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\n"
                "For an image-only PDF, use --no-ocr.")
        )
    try:
        result = subprocess.run([args.tesseract, "--list-langs"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(say("Timed out while asking Tesseract for its languages.")) from exc
    if result.returncode:
        raise ValueError(say("Tesseract failed to start: {error}", error=result.stderr.strip()))
    available = set(result.stdout.splitlines())
    missing = languages - available
    if missing:
        raise ValueError(
            say("Missing OCR language pack: {languages}.\n"
                "Turkish/English: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\n"
                "For --rotate auto: sudo apt install tesseract-ocr-osd\n"
                "Installed languages: tesseract --list-langs", languages=", ".join(sorted(missing)))
        )
    if not args.ocr:
        return
    fonts = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    )
    font_path = next((path for path in fonts if path.is_file()), None)
    if font_path is None:
        raise ValueError(say("No font for the OCR text. Install: sudo apt install fonts-dejavu-core"))
    args.ocr_font = "PaperExorcistOCR"
    pdfmetrics.registerFont(TTFont(args.ocr_font, str(font_path)))


def recognize_words(image, args, effective_dpi):
    # Upscale only the recognition input; the PDF's visible image is unchanged.
    scale = min(2.0, max(1.0, 300 / effective_dpi))
    size = (max(2, round(image.width * scale)), max(2, round(image.height * scale)))
    if min(size) < 10:
        return []
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        # Uncompressed: Tesseract reads it right back, and PNG encoding took
        # about as long as recognition itself.
        path = Path(directory) / "page.pnm"
        # Recognition must not depend on the chosen visible PDF color mode.
        # Clean shadows before upscaling, just as --mode scan does for the image.
        recognition = image
        if args.ocr_preprocess == "scan" and args.mode not in ("scan", "bw"):
            recognition = Image.fromarray(scan_image(np.asarray(image.convert("RGB"))))
        try:
            if size == recognition.size:
                recognition.save(path, format="PPM")
            else:
                with recognition.resize(size, getattr(Image, "Resampling", Image).LANCZOS) as enlarged:
                    enlarged.save(path, format="PPM")
        finally:
            if recognition is not image:
                recognition.close()
        command = [args.tesseract, str(path), "stdout", "-l", args.ocr_lang,
                   "--psm", str(args.ocr_psm), "--dpi",
                   str(max(70, min(2400, round(effective_dpi * scale)))),
                   "-c", "tessedit_create_tsv=1"]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=args.ocr_timeout)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(say("OCR timed out: raise the limit with --ocr-timeout.")) from exc
    if result.returncode:
        raise ValueError(say("Tesseract OCR failed: {error}", error=result.stderr.strip()))
    reader = csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "page_num", "block_num", "par_num", "line_num",
                "left", "top", "width", "height", "text"}
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError(say("Tesseract returned no valid TSV text data."))
    words = []
    for row in reader:
        if row.get("level") != "5":
            continue
        text = re.sub(r"\s+", " ", (row.get("text") or "").replace("\x00", "")).strip()
        if not text:
            continue
        try:
            left, top, width, height = (int(row[key]) for key in ("left", "top", "width", "height"))
        except (TypeError, ValueError) as exc:
            raise ValueError(say("Tesseract returned invalid word coordinates.")) from exc
        if min(left, top) < 0 or min(width, height) <= 0:
            continue
        right, bottom = min(size[0], left + width), min(size[1], top + height)
        if right <= left or bottom <= top:
            continue
        # Normalize boxes so resizing, crop, rotation, A4 fitting and margins
        # all share the same mapping into the final page coordinates.
        line = tuple(row[key] for key in ("page_num", "block_num", "par_num", "line_num"))
        words.append((text, left / size[0], top / size[1],
                      (right - left) / size[0], (bottom - top) / size[1], line))
    return words


def draw_ocr_layer(pdf, words, args, origin_x, origin_y, image_width, image_height):
    ascent, descent = pdfmetrics.getAscentDescent(args.ocr_font)
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)
    for line in lines.values():
        # Glyph boxes have different heights (capitals, descenders, punctuation).
        # A shared baseline prevents PDF readers from reordering one sentence
        # into several rows when copying text from a slightly curved book page.
        line_height = float(np.median([word[4] for word in line])) * image_height
        font_size = max(1.0, line_height * 1000 / (ascent - descent))
        bottom = float(np.median([word[2] + word[4] for word in line]))
        baseline = origin_y + image_height * (1 - bottom) - descent * font_size / 1000
        text = pdf.beginText()
        text.setFont(args.ocr_font, font_size)
        text.setTextRenderMode(3)  # Invisible glyphs remain searchable/selectable.
        for word, left, top, width, height, _ in line:
            text_width = pdfmetrics.stringWidth(word, args.ocr_font, font_size)
            if text_width <= 0:
                continue
            text.setTextOrigin(origin_x + left * image_width, baseline)
            text.setHorizScale(100 * width * image_width / text_width)
            text.textOut(word + " ")
        pdf.drawText(text)


def page_layout(image, args):
    margin = args.margin_mm * 72 / 25.4
    if args.paper == "image":
        page_w = image.width * 72 / args.dpi + 2 * margin
        page_h = image.height * 72 / args.dpi + 2 * margin
    else:
        page_w, page_h = A4 if args.paper == "a4" else LETTER
        if image.width > image.height:
            page_w, page_h = page_h, page_w
    content_w, content_h = page_w - 2 * margin, page_h - 2 * margin
    if min(content_w, content_h) <= 0:
        raise ValueError(say("The margin is too large for the page."))
    factor = min(content_w / image.width, content_h / image.height)
    width, height = image.width * factor, image.height * factor
    # Page size, image box (x, y, width, height) and the effective DPI for OCR.
    return (page_w, page_h), ((page_w - width) / 2, (page_h - height) / 2, width, height), 72 / factor


def render_page(index, path, label, args):
    """Everything per page except PDF drawing; safe to run in a worker process."""
    messages = []
    try:
        images, doubtful = process_page(index, path, label, args, messages)
        try:
            layouts = [page_layout(image, args) for image in images]
            words = [None] * len(images)
            if args.ocr:
                words = [recognize_words(image, args, layout[2]) for image, layout in zip(images, layouts)]
                messages.append(say("OCR: {count} words; {languages}", languages=args.ocr_lang,
                                    count=" + ".join(str(len(found)) for found in words))
                                if any(words)
                                else say("Warning: OCR found no readable text on this page."))
        except BaseException:
            for image in images:
                image.close()
            raise
    except Exception as exc:
        # OpenCV/Pillow errors may not survive pickling back to the parent.
        raise ValueError(str(exc) or type(exc).__name__) from None
    source_format = "JPEG" if path.suffix.lower() in HEIF_SUFFIXES else IMAGE_FORMATS[path.suffix.lower()]
    return list(zip(images, words, layouts)), source_format, messages, doubtful


def draw_page(pdf, image, words, layout, source_format, args):
    (page_w, page_h), (origin_x, origin_y, width, height), _ = layout
    pdf.setPageSize((page_w, page_h))
    use_jpeg = args.compression == "jpeg" or (args.compression == "auto" and source_format == "JPEG")
    if use_jpeg and image.mode != "1":
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=args.jpeg_quality, optimize=True)
        buffer.seek(0)
        reader = ImageReader(buffer)
    else:
        reader = ImageReader(image)
    pdf.drawImage(reader, origin_x, origin_y, width=width, height=height)
    if words:
        draw_ocr_layer(pdf, words, args, origin_x, origin_y, width, height)
    pdf.showPage()


def worker_init():
    # Each worker handles one page; nested thread pools only oversubscribe.
    cv2.setNumThreads(1)
    os.environ["OMP_THREAD_LIMIT"] = "1"


def rendered_pages(pages, args):
    """Yield (page, result or exception) in input order, rendering ahead in parallel."""
    if args.jobs == 1 or len(pages) <= 1:
        for index, (path, label) in enumerate(pages):
            try:
                yield (path, label), render_page(index, path, label, args)
            except Exception as exc:
                yield (path, label), exc
        return
    # The engine runs from stdin, so workers must be forked rather than spawned.
    context = multiprocessing.get_context("fork")
    pool = concurrent.futures.ProcessPoolExecutor(min(args.jobs, len(pages)), mp_context=context,
                                                  initializer=worker_init)
    try:
        queue = collections.deque()
        upcoming = iter(enumerate(pages))
        # Finished pages wait here as raw pixels, so keep the window just past the workers.
        for index, (path, label) in upcoming:
            queue.append(((path, label), pool.submit(render_page, index, path, label, args)))
            if len(queue) > args.jobs:
                break
        while queue:
            page, future = queue.popleft()
            try:
                outcome = future.result()
            except Exception as exc:
                outcome = exc
            for index, (path, label) in upcoming:
                queue.append(((path, label), pool.submit(render_page, index, path, label, args)))
                break
            yield page, outcome
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def default_output(inputs):
    if len(inputs) != 1:
        raise ValueError(say("Several inputs need an output PDF path: use -o."))
    # abspath also gives '.' and '..' a real name.
    path = Path(os.path.abspath(Path(inputs[0]).expanduser()))
    name = path.name if path.is_dir() else path.stem
    if not name:
        raise ValueError(say("Could not derive an output name; give one with -o."))
    return f"{name}.pdf"


def create_pdf(args):
    files = collect_inputs(args.inputs, args.recursive)
    output = Path(args.output or default_output(args.inputs)).expanduser().absolute()
    if output.suffix.lower() != ".pdf":
        raise ValueError(say("The output must end in .pdf."))
    if not output.parent.is_dir():
        raise ValueError(say("The output folder does not exist: {path}", path=output.parent))
    if output.is_symlink():
        raise ValueError(say("The output cannot be a symbolic link: {path}", path=output))
    if output.exists() and (not args.force or not output.is_file()):
        raise ValueError(say("The output already exists: {path}. Use --force to replace it.", path=output))
    resolved_output = output.resolve()
    for path in files:
        if path.resolve() == resolved_output or (output.exists() and os.path.samefile(path, output)):
            raise ValueError(say("The output cannot be one of the inputs."))
    if args.debug_dir:
        args.debug_dir = str(Path(args.debug_dir).expanduser().absolute())
        Path(args.debug_dir).mkdir(parents=True, exist_ok=True)
    args.skipped = []
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-zip-") as directory:
        pages = expand_archives(files, Path(directory), args)
        if args.heif_convert is None and any(p.suffix.lower() in HEIF_SUFFIXES for p, _ in pages):
            raise ValueError(say("HEIC/HEIF images need heif-convert.\n"
                                 "Install: sudo apt install libheif-examples"))
        return write_pdf(pages, output, args)


def write_pdf(pages, output, args):
    # Build alongside the destination, then publish only the finished PDF.
    fd, temporary = tempfile.mkstemp(prefix=".paper-exorcist-", suffix=".pdf", dir=output.parent)
    os.close(fd)
    # mkstemp creates 0600; give the result the permissions a normal file would get.
    umask = os.umask(0)
    os.umask(umask)
    # FAT/exFAT and some network mounts refuse chmod; the mount decides there.
    with contextlib.suppress(OSError):
        os.chmod(temporary, 0o666 & ~umask)
    drawn = doubtful = 0
    try:
        pdf = canvas.Canvas(temporary, pagesize=A4, pageCompression=1)
        pdf.setTitle(output.stem)
        pdf.setCreator(f"paper-exorcist {VERSION}")
        total = len(pages)
        # closing() stops the worker pool promptly when a page aborts the run.
        with contextlib.closing(rendered_pages(pages, args)) as results:
            for number, ((path, label), outcome) in enumerate(results, 1):
                prefix = f"[{number}/{total}]"
                if isinstance(outcome, Exception):
                    if not args.keep_going:
                        raise ValueError(say("Could not process: {label}: {error}", label=label, error=outcome))
                    skip_page(label, outcome, args, f"{prefix} ")
                    continue
                sheets, source_format, messages, suspicious = outcome
                print(f"{prefix} {label}: {messages[0]}", file=sys.stderr)
                for message in messages[1:]:
                    print(f"    {message}", file=sys.stderr)
                for image, words, layout in sheets:
                    with image:
                        draw_page(pdf, image, words, layout, source_format, args)
                    drawn += 1
                doubtful += suspicious
                # ReportLab's readers sit in reference cycles, each holding a page's raw pixels.
                gc.collect()
        if not drawn:
            raise ValueError(say("No page could be processed; no PDF was created."))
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
        if doubtful:
            # The right-click menu repeats this line in its notification.
            print(say("Warning: {count} of {total} photos look too small or blurry for good OCR; "
                      "the warnings above say why.", count=doubtful, total=total), file=sys.stderr)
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
        return create_pdf(args)
    except KeyboardInterrupt:
        print(say("\nCancelled."), file=sys.stderr)
        return 130
    except Exception as exc:
        print(say("Error: {error}", error=exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
PYTHON
