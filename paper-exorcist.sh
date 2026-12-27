#!/usr/bin/env bash
# Ubuntu 22.04: Bash entry point with an embedded Python image-processing engine.
# Put together from src/ by `make build`: change it there, not here.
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
import base64
import collections
import colorsys
import concurrent.futures
import contextlib
import csv
import ctypes
import ctypes.util
import difflib
import fcntl
import functools
import gc
import hashlib
import html
import http.server
import importlib.util
import io
import itertools
import json
import math
import multiprocessing
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import unicodedata
from urllib.parse import quote
import warnings
import webbrowser
from xml.etree import ElementTree
import zipfile
from xml.sax.saxutils import escape as xml_escape, unescape as xml_unescape

VERSION = "1.10.0"
IMAGE_FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP",
    ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF",
}
# iPhone photos arrive as HEIC. pillow-heif decodes them, newer iPhones included;
# without it heif-convert (libheif-examples) does, if its libheif is new enough.
HEIF_SUFFIXES = {".heic", ".heif"}
# What can come out besides a PDF.
TEXT_SUFFIXES = (".docx", ".md", ".tex")
PAGE_SUFFIXES = set(IMAGE_FORMATS) | HEIF_SUFFIXES
# A document candidate whose rim is more colored than this has swallowed background.
COLORED_RIM_LIMIT = 0.08
# How far from the page's own color (in Lab a/b) a pixel must be to count as not paper.
RIM_COLOR_DISTANCE = 16
# Words Tesseract is less sure of than this are marked on the check page.
WORD_DOUBT = 60
# A letter or two of the Latin alphabet, or none: not worth keeping when unsure.
DOUBTFUL_CRUMB = re.compile(r"[^\w]*[A-Za-zÀ-ɏ]{0,2}[^\w]*")
# What starts the caption of a figure or a table: it stays text.
FIGURE_CAPTION = re.compile(r"(şekil|şema|figure|fig|tablo|table|çizelge|abbildung|abb|figura|рис)\b\.?", re.IGNORECASE)
TABLE_CAPTION = re.compile(r"(tablo|table|çizelge)\b", re.IGNORECASE)
# The long side of a figure's picture in a .docx, at most.
FIGURE_MOST_PX = 1600
# Slant and stroke width are measured on letters this tall.
STYLE_LETTER_PX = 30
# Print whose ink keeps this much more of one color than of another is colored. On real
# pages blue words measured 0.15 and up, black ones 0.07 at most, whatever the lamp.
COLORED_INK = 0.13
# Hue in degrees, and how it is written.
INK_COLORS = ((0, "B3261E"), (30, "B45F06"), (52, "7F6000"), (130, "2E7D32"), (180, "00766C"), (225, "2F4FA8"),
              (275, "6A3FA0"), (320, "A8327D"))
# Marks the lines of words that a second look found; Tesseract's own start with a number.
OVERLOOKED = "overlooked"
# The edge of a page: this many pixels in, paper is this much brighter or differently
# tinted (Lab) than this many pixels out, in a photo scaled to 1000 pixels.
EDGE_REACH = 8
EDGE_BRIGHTER = 7
EDGE_TINTED = 8
# This many pixels of print on a supposed edge make it a line of text.
PRINT_ON_EDGE = 20
# The fold beside the page: the light changes along this share of it. True ones measured 0.89 and up.
FOLD_SEEN = 0.85
# How evenly the letters of a line of program code stand (1 is a perfect grid). A line of ordinary
# print gets there by chance, but on 74 pages without code never more than three of a page did.
CODE_EVEN = 0.85
# Rows (4 px each) with letters on both sides of an edge: at most 7 beside a real one, 22 where it cut the text.
ROWS_CUT = 12
# Letters shorter than this (in pixels) cost Tesseract words; measured on real phone photos.
SMALL_LETTER_PX = 10
# Sharpness near the ink with letters scaled to 20 px. Real phone photos measured 84
# and up; text blurred enough to lose words measured below 10.
BLURRY_SHARPNESS = 30
# A book's fold is at least this much darker than the paper next to it (0.92 = 8%).
# Measured: 0.55 on a spread, 0.99-1.00 on table-of-contents gaps in single pages.
GUTTER_SHADOW = 0.92
# Bigger letters are shrunk to this height for Tesseract. On 12-24 MP phone
# photos 10 to 14 px read alike on prose and 12 best on tables of contents;
# smaller text is still enlarged towards 300 dpi as before.
OCR_LETTER_PX = 15
# A leader dot is this much darker than the paper around it (0-255) and at
# most this many letter heights tall.
LEADER_CONTRAST = 25
LEADER_HEIGHT = 0.5
# Curved book pages are straightened when a line strays from straight by more
# than this many letter heights; flatter pages are left exactly as they were.
FLATTEN_LEAST_BEND = 0.3
# Lines are traced on a copy with letters this tall.
FLATTEN_LETTER_PX = 14
# Bend of one line (powers of x) and how it changes down the page (powers of y).
FLATTEN_DEGREE = (4, 3)
# How far the pull of the binding reaches, as a share of half the width of the text.
FLATTEN_EDGE = 0.1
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
    "examples:\n  paper-exorcist photo.jpg                     one photo, one pdf: photo.pdf\n  paper-exorcist --mode scan -o book.pdf pages.zip\n  paper-exorcist --rotate auto -k -o all.pdf ./photos\n  paper-exorcist -o notes.docx pages.zip       editable text, no photos\n  paper-exorcist --book math -o math.docx ./photos   stop, go on, add pages\n\nexit status: 0 done, 1 error, 2 done but pages were skipped (--keep-going),\n130 cancelled.\nlanguage: turkish when the locale is turkish; PAPER_EXORCIST_LANG=en or tr\ndecides instead.\nmore: man paper-exorcist":
        "örnekler:\n  paper-exorcist foto.jpg                      tek fotoğraf, tek pdf: foto.pdf\n  paper-exorcist --mode scan -o kitap.pdf sayfalar.zip\n  paper-exorcist --rotate auto -k -o hepsi.pdf ./fotograflar\n  paper-exorcist -o notlar.docx sayfalar.zip   düzenlenebilir metin, fotoğrafsız\n  paper-exorcist --book mat -o mat.docx ./fotograflar   dur, sürdür, sayfa ekle\n\nçıkış kodu: 0 tamam, 1 hata, 2 tamam ama sayfa atlandı (--keep-going),\n130 iptal.\ndil: yerel ayar Türkçeyse Türkçe; PAPER_EXORCIST_LANG=en veya tr ile\nseçilebilir.\nayrıntılar: man paper-exorcist",
    "Crop document photos, fix their perspective, add searchable text\nand bind them into one PDF, or retype their text into an editable DOCX.":
        "Belge fotoğraflarını kırp, perspektiflerini düzelt, aranabilir metin\nekle ve tek PDF'te topla, ya da metinlerini düzenlenebilir bir DOCX'e dök.",
    "Photos, ZIP archives or folders, in page order":
        "Sayfa sırasıyla fotoğraflar, ZIP arşivleri veya klasörler",
    "IMAGE_ZIP_DIR":
        "RESİM_ZIP_KLASÖR",
    "N":
        "SAYI",
    "DIR":
        "KLASÖR",
    "FILE":
        "DOSYA",
    "RATIO":
        "ORAN",
    "LANG":
        "DİL",
    "SECONDS":
        "SANİYE",
    "Output PDF, or .docx, .md or .tex for editable text; for a single input defaults to INPUT_NAME.pdf here":
        "Çıktı PDF yolu, düzenlenebilir metin için .docx, .md veya .tex; tek girdide varsayılan: bu klasörde GİRDİ_ADI.pdf",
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
    "Could not convert HEIC: {error}\nPhotos from newer iPhones need a newer decoder: pip install --user pillow-heif":
        "HEIC dönüştürülemedi: {error}\nYeni iPhone fotoğrafları daha yeni bir çözücü ister: pip install --user pillow-heif",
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
    "The output must end in .pdf, .docx, .md or .tex.":
        "Çıktı dosyasının uzantısı .pdf, .docx, .md veya .tex olmalı.",
    "A {suffix} is made of the recognized text, so it needs OCR: drop --no-ocr.":
        "{suffix} tanınan metinden oluşur, yani OCR gerekir: --no-ocr'ı kaldırın.",
    "The output folder does not exist: {path}":
        "Çıktı klasörü mevcut değil: {path}",
    "The output cannot be a symbolic link: {path}":
        "Çıktı sembolik bağlantı olamaz: {path}",
    "The output already exists: {path}. Use --force to replace it.":
        "Çıktı zaten var: {path}. Değiştirmek için --force kullanın.",
    "The output cannot be one of the inputs.":
        "Çıktı bir girdi dosyasıyla aynı olamaz.",
    "HEIC/HEIF images need pillow-heif or heif-convert.\nInstall: pip install --user pillow-heif (reads newer iPhones too)\nor: sudo apt install libheif-examples":
        "HEIC/HEIF resimleri için pillow-heif veya heif-convert gerekli.\nKurulum: pip install --user pillow-heif (yeni iPhone'ları da okur)\nya da: sudo apt install libheif-examples",
    "Could not process: {label}: {error}":
        "İşlenemedi: {label}: {error}",
    "No page could be processed; nothing was written.":
        "Hiçbir sayfa işlenemedi; hiçbir şey yazılmadı.",
    "Output appeared while working: {path}":
        "Çıktı işlem sırasında oluşturuldu: {path}",
    "Done: {path} ({count} page)":
        "Hazır: {path} ({count} sayfa)",
    "Done: {path} ({count} pages)":
        "Hazır: {path} ({count} sayfa)",
    "Warning: {count} items skipped: {items}":
        "Uyarı: {count} öğe atlandı: {items}",
    "Keep every page read in this folder: go on after a stop, add photos later":
        "Okunan her sayfayı bu klasörde sakla: yarıda kalırsa sürdür, sonradan fotoğraf ekle",
    "With --book: read these photos again, even if nothing changed":
        "--book ile: değişmemiş olsalar da bu fotoğrafları yeniden oku",
    "Give at least one photo, ZIP archive or folder.":
        "En az bir fotoğraf, ZIP arşivi veya klasör verin.",
    "--reread needs --book and the photos to read again.":
        "--reread için --book ve yeniden okunacak fotoğraflar gerekir.",
    "--book keeps what was read, so it needs OCR: drop --no-ocr.":
        "--book okunanı saklar, bu yüzden OCR gerekir: --no-ocr'ı kaldırın.",
    "The pages read so far are safe in {path}; the same command goes on from there.":
        "Şimdiye dek okunan sayfalar {path} içinde duruyor; aynı komut kaldığı yerden sürdürür.",
    "Not a book, and not empty: {path}. Give --book a folder of its own.":
        "Kitap klasörü değil ve boş da değil: {path}. --book için ayrı bir klasör verin.",
    "Another run is working on this book: {path}":
        "Bu kitap üzerinde başka bir işlem çalışıyor: {path}",
    "The book is damaged: {path}":
        "Kitap kaydı bozuk: {path}",
    "The book comes from another version of paper-exorcist: {path}":
        "Kitap başka bir paper-exorcist sürümünden: {path}",
    "The same photo twice, used once: {label}":
        "Aynı fotoğraf iki kez verildi, bir kez kullanıldı: {label}",
    "Book: {known} photos read before, {new} to read":
        "Kitap: {known} fotoğraf daha önce okunmuş, {new} fotoğraf okunacak",
    "Note: {count} photos were read with other options and stay as they are; --reread reads them again.":
        "Not: {count} fotoğraf başka seçeneklerle okunmuştu, olduğu gibi kalıyor; --reread yeniden okur.",
    "Left out, their photos are gone: {items}":
        "Fotoğrafı artık olmadığı için belgeden çıkarıldı: {items}",
    "Warning: {count} corrections fit nowhere anymore; the text around them was read differently.":
        "Uyarı: {count} düzeltme artık yerini bulamıyor; çevresindeki metin farklı okunmuş.",
    "With --book: compare photo and text in the browser and correct what was misread":
        "--book ile: fotoğrafla metni tarayıcıda karşılaştır, yanlış okunanı düzelt",
    "--check needs --book, and writes no file of its own: drop -o.":
        "--check için --book gerekir; kendisi dosya yazmaz, -o'yu kaldırın.",
    "Right as it is":
        "Doğru",
    "(removed)":
        "(çıkarıldı)",
    "The book is still empty: {path}":
        "Kitap henüz boş: {path}",
    "p. {page}":
        "s. {page}",
    "{count} doubtful places left":
        "{count} şüpheli yer kaldı",
    "Nothing doubtful left":
        "Şüpheli yer kalmadı",
    "Save (Ctrl+Enter)":
        "Kaydet (Ctrl+Enter)",
    "Cancel (Esc)":
        "Vazgeç (Esc)",
    "Back to what was read":
        "Okunana dön",
    "$x^2$ is a formula, **bold**, *italic*, ## heading. A new line starts a new paragraph; empty removes it.":
        "$x^2$ formül, **kalın**, *italik*, ## başlık. Yeni satır yeni paragraf başlatır; boş bırakırsan paragraf çıkar.",
    "paper-exorcist is not running anymore. Start it again with --check.":
        "paper-exorcist artık çalışmıyor. --check ile yeniden başlatın.",
    "Previous page":
        "Önceki sayfa",
    "Next page":
        "Sonraki sayfa",
    "Pages":
        "Sayfalar",
    "Next doubtful place (N)":
        "Sonraki şüpheli yer (N)",
    "Download .docx":
        ".docx indir",
    "Smaller":
        "Küçült",
    "Bigger":
        "Büyüt",
    "The page in the photo":
        "Fotoğraftaki sayfa",
    "Check page: {address}\nCorrections are saved at once. Ctrl+C ends it.":
        "Kontrol sayfası: {address}\nDüzeltmeler anında kaydedilir. Bitirmek için Ctrl+C.",
    "Closed. For the document: paper-exorcist --book {path} -o NAME.docx":
        "Kapatıldı. Belge için: paper-exorcist --book {path} -o AD.docx",
    "Contents":
        "İçindekiler",
    "No headings found, so there is no table of contents.":
        "Başlık bulunamadı, bu yüzden içindekiler tablosu yok.",
    "Start a .docx or .tex with a table of contents made from its headings":
        ".docx veya .tex dosyasını başlıklardan oluşan bir içindekiler tablosuyla başlat",
    "Write colored text in a .docx or .tex in black":
        ".docx veya .tex içindeki renkli metni siyah yaz",
    "{count} photos stay out of the document, as chosen on the check page.":
        "{count} fotoğraf, kontrol sayfasında seçildiği gibi belgenin dışında kalıyor.",
    "Most doubtful first":
        "En şüpheliden başla",
    "Done with this page (D)":
        "Bu sayfa tamam (D)",
    "Not done with it yet":
        "Daha bitmedi",
    "You are done with every page.":
        "Bütün sayfalar tamam.",
    "poor photo":
        "fotoğraf kötü",
    "The letters are small in this photo, so words may be missing. Take it again from closer up.":
        "Bu fotoğrafta harfler küçük, eksik sözcük olabilir. Daha yakından yeniden çek.",
    "This photo is small, so words may be missing. Messaging apps shrink photos; send the original as a file.":
        "Bu fotoğraf küçük, eksik sözcük olabilir. Mesajlaşma uygulamaları fotoğrafı küçültür, aslını dosya olarak gönder.",
    "This photo is blurry, so words may be missing. Take it again and hold still.":
        "Bu fotoğraf bulanık, eksik sözcük olabilir. Telefonu sabit tutup yeniden çek.",
    "Under the same name, {name}, the new photo takes the place of this one.":
        "Yeni fotoğraf aynı adla, {name} olarak verilirse bunun yerine geçer.",
    "Put it back":
        "Geri koy",
    "Take it out":
        "Çıkar",
    "Drag to move it, or use the arrow keys":
        "Taşımak için sürükle ya da ok tuşlarını kullan",
    "Row above":
        "Üste satır",
    "Row below":
        "Alta satır",
    "Take this row out":
        "Bu satırı çıkar",
    "Column before":
        "Sola sütun",
    "Column after":
        "Sağa sütun",
    "Take this column out":
        "Bu sütunu çıkar",
    "Undo the last row or column":
        "Son satır/sütun değişikliğini geri al",
    "A table keeps at least one row and one column.":
        "Tabloda en az bir satır ve bir sütun kalmalı.",
    "Join to the one before":
        "Öncekiyle birleştir",
    "left out":
        "dışarıda",
    "Leave this page out":
        "Bu sayfayı çıkar",
    "Take this page back in":
        "Bu sayfayı geri al",
    "You made “{old}” into “{new}”. It stands in {count} more places:":
        "“{old}” sözcüğünü “{new}” yaptın. {count} yerde daha geçiyor:",
    "Correct all {count}":
        "{count} yerin hepsini düzelt",
    "No, leave them":
        "Hayır, kalsın",
    "Finish the paragraph you are editing first.":
        "Önce düzenlediğin paragrafı bitir.",
    "There is no paragraph before it on this page.":
        "Bu sayfada ondan önce paragraf yok.",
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
    "Leave formulas in a .docx as OCR reads them, not as equations":
        ".docx içindeki formülleri denkleme çevirme, OCR'ın okuduğu gibi bırak",
    "Leave drawings and photographs out of a .docx":
        ".docx dosyasına çizimleri ve fotoğrafları koyma",
    "Tables: {count} rebuilt":
        "Tablolar: {count} tanesi yeniden kuruldu",
    "Figures: {count} placed in the document":
        "Şekiller: {count} tanesi belgeye yerleştirildi",
    "Program code: {count} pieces kept as code":
        "Program kodu: {count} parça kod olarak yazıldı",
    "Program code stays a piece of its own.":
        "Program kodu ayrı bir parça olarak kalır.",
    "Formulas: {count} turned into equations":
        "Formüller: {count} tanesi denkleme çevrildi",
    "; {count} of them unsure, marked yellow":
        "; {count} tanesi şüpheli, sarıyla işaretli",
    "Warning: formulas stay plain text without onnxruntime. Run `make install-formulas` again.":
        "Uyarı: onnxruntime olmadan formüller düz metin kalır. `make install-formulas` komutunu yeniden çalıştırın.",
    "Leave curved book pages curved":
        "Kavisli kitap sayfalarını düzleştirme",
    "Letters squeezed beside the fold widened (down to {share:.0%} of their width).": "Cilt payında sıkışan harfler genişletildi (en dar yerde genişliklerinin {share:.0%} kadardı).",
    "Curved lines straightened (up to {bend:.1f} letter heights).":
        "Kavisli satırlar düzleştirildi (en çok {bend:.1f} harf boyu).",
    "Blanks to fill in: {count}":
        "Doldurulacak boşluk: {count}",
    "Two columns, read one after the other":
        "İki sütun, sırayla okundu",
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
    "  paper-exorcist -o notes.docx pages.zip       editable text, no photos\n"
    "  paper-exorcist --book math -o math.docx ./photos   stop, go on, add pages\n"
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


def scan_image(rgb):
    """Flatten uneven paper illumination while keeping grayscale text edges."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    size = max(15, round(max(gray.shape) / 25)) | 1
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    background = cv2.GaussianBlur(background, (3, 3), 0)
    normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
    black = min(100, float(np.percentile(normalized, 1)))
    return np.clip((normalized.astype(np.float32) - black) * 255 / (248 - black), 0, 255).astype(np.uint8)


def even_ink(rgb, letter):
    """Gray page for reading: white paper, and ink equally dark everywhere. Where a page
    curves out of focus or into glare its letters fade, and readers skip them."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    scale = min(1.0, 20 / letter)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    size = int(3 * letter) | 1
    paper = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    paper = np.maximum(cv2.GaussianBlur(paper, (size, size), 0).astype(np.float32), 1)
    # The darkest spot around each place, averaged over the places that have ink.
    ink = cv2.erode(np.minimum(small / paper, 1), np.ones((int(1.5 * letter) | 1, size)))
    inked = (ink < 0.88).astype(np.float32)
    around = (int(6 * letter) | 1,) * 2
    share = cv2.GaussianBlur(inked, around, 0)
    ink = np.where(share < 0.02, 0.4, cv2.GaussianBlur(ink * inked, around, 0) / np.maximum(share, 0.001))
    paper, ink = (cv2.resize(layer.astype(np.float32), gray.shape[::-1], interpolation=cv2.INTER_LINEAR)
                  for layer in (paper, np.clip(ink, 0.1, 0.7)))
    return np.clip((gray / paper - ink) / (0.94 - ink) * 255, 0, 255).astype(np.uint8)


def without_back_side(gray, letter):
    """Evened ink without what shines through from the back of the sheet: marks that are
    nowhere even half as dark as the print around them."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 225).astype(np.uint8), 8)
    if len(stats) < 100:
        return gray
    depth = np.zeros(len(stats), np.uint8)
    np.maximum.at(depth, labels.ravel(), 255 - gray.ravel())
    depth[0] = 0
    letters = (stats[:, 3] > 0.5 * letter) & (stats[:, 3] < 3 * letter)
    letters[0] = False
    if letters.sum() < 100:
        return gray
    # The darkest letter nearby, on a coarse map; far from any, the usual one of the page.
    step = max(1, round(letter))
    coarse = np.zeros((gray.shape[0] // step + 1, gray.shape[1] // step + 1), np.uint8)
    middle = (stats[:, 1] + stats[:, 3] // 2) // step, (stats[:, 0] + stats[:, 2] // 2) // step
    np.maximum.at(coarse, (middle[0][letters], middle[1][letters]), depth[letters])
    near = cv2.dilate(coarse, np.ones((9, 25), np.uint8))[middle].astype(np.float32)
    usual = float(np.percentile(depth[letters], 75))
    pale = depth < 0.5 * np.maximum(near, 0.7 * usual)
    pale[0] = False
    if not pale.any():
        return gray
    clean = gray.copy()
    clean[cv2.dilate(pale[labels].astype(np.uint8), np.ones((3, 3), np.uint8)) & (gray > 0.5 * 255) > 0] = 255
    return clean


def without_dark_boxes(rgb):
    """The page with 'Theorem 5.18', white in a dark box, turned into dark on white.
    Readers take such a box for a smudge. Returns the page itself where there is none."""
    letter = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if not letter:
        return rgb
    scale = min(1.0, 12 / letter)
    small = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    around = int(9 * letter) | 1
    paper = cv2.GaussianBlur(cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((around, around), np.uint8)), (around, around), 0)
    dark = (small < 0.62 * paper).astype(np.uint8)
    # The strokes of the letters close, the letters of ordinary print stay apart from it.
    reach = max(3, round(0.6 * letter)) | 1
    thick = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((max(2, round(0.25 * letter)),) * 2, np.uint8))
    solid = cv2.morphologyEx(thick, cv2.MORPH_CLOSE, np.ones((reach, reach), np.uint8))
    result = rgb
    for x, y, wide, tall, area in cv2.connectedComponentsWithStats(solid, 8)[2][1:].tolist():
        if not 1.3 * letter < tall < 5 * letter or wide < max(2.5 * letter, 1.2 * tall) or area < 0.85 * wide * tall:
            continue
        # Big bold letters grow together as well, but not along the edge.
        rim = dark[y:y + tall, x:x + wide].astype(bool)
        inset = max(1, tall // 10)
        if min(rim[inset].mean(), rim[-1 - inset].mean(), rim[:, inset].mean(), rim[:, -1 - inset].mean()) < 0.75:
            continue
        if x < letter or y < letter or x + wide > small.shape[1] - letter or y + tall > small.shape[0] - letter:
            continue
        inside = small[y:y + tall, x:x + wide]
        ground = float(np.percentile(inside, 30))
        light = inside > ground + 0.4 * (float(paper[y + tall // 2, x + wide // 2]) - ground)
        # Letters: several light shapes that touch no side of the box.
        inner = light[max(1, tall // 12):-max(1, tall // 12), max(1, tall // 12):-max(1, tall // 12)]
        shapes = cv2.connectedComponentsWithStats(inner.astype(np.uint8), 8)[2][1:]
        letters = (shapes[:, 3] > 0.35 * letter) & (shapes[:, 3] < 0.9 * tall) & (shapes[:, 2] < 3 * letter)
        if letters.sum() < 3 or not 0.04 < inner.mean() < 0.5:
            continue
        if result is rgb:
            result = rgb.copy()
        rim = 0.15 * letter
        x0, y0 = (max(0, int((side - rim) / scale)) for side in (x, y))
        x1, y1 = math.ceil((x + wide + rim) / scale), math.ceil((y + tall + rim) / scale)
        box = result[y0:y1, x0:x1].astype(np.float32)
        white = np.array(rgb[max(0, y0 - round(letter / scale)):y0, x0:x1].reshape(-1, 3).max(axis=0), np.float32)
        low, high = np.percentile(box, (30, 99), axis=(0, 1))
        turned = white * (1 - 0.85 * np.clip((box - low) / np.maximum(high - low, 1) * 1.25 - 0.25, 0, 1))
        # What is left of the paper around the box would turn into a frame.
        edge = max(1, round(0.3 * letter / scale))
        for side in (np.s_[:edge], np.s_[-edge:], np.s_[:, :edge], np.s_[:, -edge:]):
            turned[side] = white
        result[y0:y1, x0:x1] = np.clip(turned, 0, 255).astype(np.uint8)
    return result


def next_page(rgb, mirrored=False):
    """Where the fold of an open book runs, when the photo shows a strip of the page on the
    left of it (or, `mirrored`, on the right): (x at mid-height, slope) in page widths and
    heights. The light changes along the whole of a fold, and no line of text crosses it."""
    scale = 1000 / max(rgb.shape[:2])
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    gray = np.ascontiguousarray(gray[:, ::-1]) if mirrored else gray
    rows, columns = gray.shape
    stats = cv2.connectedComponentsWithStats(text_mask(gray), 8)[2][1:]
    letters = stats[stats[:, cv2.CC_STAT_HEIGHT] >= 5].astype(float)
    if len(letters) < 50 or columns < 100:
        return None
    left, right, middle = letters[:, 0], letters[:, 0] + letters[:, 2], letters[:, 1] + letters[:, 3] / 2
    paper = cv2.GaussianBlur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8)), (1, 9), 0).astype(np.float32)
    change = np.zeros_like(paper)
    change[:, 6:-6] = (paper[:, 12:] - paper[:, :-12]) / np.maximum(paper[:, 6:-6], 30)
    along, found = np.arange(rows), []
    for slope in np.arange(-0.16, 0.161, 0.01):
        for place in np.arange(0.02 * columns, 0.3 * columns, 2):
            across = place + slope * (along - rows / 2)
            inside = (across >= 6) & (across < columns - 6)
            steps = change[along[inside], across[inside].astype(int)]
            share = max((steps > 0.035).sum(), (steps < -0.035).sum()) / rows
            if share >= FOLD_SEEN:
                found.append((share, place, slope))
    for _, place, slope in sorted(found, key=lambda line: -line[0]):
        shift = slope * (middle - rows / 2)
        beyond, crossed = right - shift <= place + 1, (left - shift < place - 1) & (right - shift > place + 1)
        if crossed.sum() > 3:
            continue
        lines = {}
        for number in np.argsort(middle):
            line = next((line for line in lines if abs(line - middle[number]) < 8), middle[number])
            lines.setdefault(line, ([], []))[not beyond[number]].append(number)
        over = [side for side in lines.values() if side[0]]
        # The photo cuts through the lines of the next page.
        cut = sum(left[side[0]].min() < 0.012 * columns for side in over)
        # Words on both sides with no more than a space between them: only a shadow.
        through = sum(bool(side[1]) and left[side[1]].min() - right[side[0]].max() < 7 for side in over)
        if len(over) >= 3 and cut >= 3 and through <= 0.2 * len(over):
            return place / columns, slope * rows / columns
    return None


def without_next_page(rgb):
    """The page with bare paper where the photo shows a strip of the one beside it."""
    rows, columns = rgb.shape[:2]
    for mirrored in (False, True):
        fold = next_page(rgb, mirrored)
        if fold is None:
            continue
        view = rgb[:, ::-1] if mirrored else rgb
        # The paper beside the fold goes on to the rim.
        reach = max(9, columns // 60)
        edge = np.rint((fold[0] + fold[1] * (np.arange(rows) / rows - 0.5)) * columns).astype(int).clip(0, columns - 1)
        beside = np.stack([np.percentile(view[row, start:start + reach], 80, axis=0) for row, start in enumerate(edge)])
        beside = cv2.blur(cv2.morphologyEx(beside[:, None].astype(np.float32), cv2.MORPH_CLOSE, np.ones((columns // 30 | 1, 1), np.uint8)),
                          (1, columns // 30 | 1)).reshape(rows, 1, 3)
        view = np.where((np.arange(columns) < edge[:, None])[..., None], beside, view).astype(np.uint8)
        rgb = np.ascontiguousarray(view[:, ::-1] if mirrored else view)
    return rgb


def share_painted(box, painted):
    """How much of a box, in page fractions, lies where the next page was painted over."""
    rows, columns = painted.shape
    part = painted[int(box[1] * rows):int(box[3] * rows) + 1, int(box[0] * columns):int(box[2] * columns) + 1]
    return part.mean() if part.size else 0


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


def letter_height(gray, ink=None):
    """Typical letter height in pixels, or None for a page with hardly any text."""
    ink = ink_mask(gray) if ink is None else ink
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    heights, widths = stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH]
    letters = ((heights >= 3) & (heights < gray.shape[0] * 0.08) & (widths < gray.shape[1] * 0.2)
               & (stats[1:, cv2.CC_STAT_AREA] >= 6))
    if letters.sum() <= 30:
        return None
    # Dot leaders in a table of contents are thousands of specks; counted as
    # letters they make 45 px text look 7 px tall. Letters are at least a third
    # of the tallest marks around them.
    candidates = heights[letters]
    candidates = candidates[candidates >= 0.35 * np.percentile(candidates, 95)]
    return float(np.median(candidates))


def leader_dots(gray, height):
    """Dot leaders: which bar each speck belongs to (0: none), and the speck mask."""
    block = int(2 * height) | 1
    ink = cv2.adaptiveThreshold(gray, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, LEADER_CONTRAST)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    # Any width: in a slightly soft photo neighboring dots melt into dashes.
    wide, tall, area = (stats[:, i] for i in (cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT, cv2.CC_STAT_AREA))
    # The dots of a bold heading are taller, but round and solid as no letter is.
    bold = (np.maximum(wide, tall) <= 1.5 * LEADER_HEIGHT * height) & (area >= 0.65 * wide * tall)
    specks = ((tall <= LEADER_HEIGHT * height) | bold) & (area >= 2)
    specks[0] = False
    dots = specks[labels].astype(np.uint8)
    # Specks in a row join into a long thin bar; the dots of i, ö and ü do not.
    reach = max(3, round(0.9 * height)) | 1
    bars = cv2.morphologyEx(dots, cv2.MORPH_CLOSE, np.ones((1, reach), np.uint8))
    _, bar_labels, bar_stats, _ = cv2.connectedComponentsWithStats(bars, 8)
    leaders = ((bar_stats[:, cv2.CC_STAT_WIDTH] >= 3 * height)
               & (bar_stats[:, cv2.CC_STAT_HEIGHT] <= 0.6 * height + 0.15 * bar_stats[:, cv2.CC_STAT_WIDTH]))
    leaders[0] = False
    bar_labels[~leaders[bar_labels]] = 0
    # A smudged dot or two in the middle of a leader belong to it all the same.
    small = np.maximum(wide, tall) <= 1.6 * LEADER_HEIGHT * height
    smudged = np.zeros(len(stats), bool)
    smudged[np.unique(labels[bar_labels > 0])] = True
    smudged &= small & ~specks
    smudged[0] = False
    return np.where((dots > 0) | smudged[labels], bar_labels, 0)


def erase_rim(gray, height):
    """Turn what lies beyond the page into paper: dark blots at the photo's border,
    such as a sliver of desk or the next page, make Tesseract drop whole columns."""
    dark = (gray < 128).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dark, 8)
    left, top, wide, tall, area = stats.T
    rows, columns = gray.shape
    border = (left == 0) | (top == 0) | (left + wide == columns) | (top + tall == rows)
    # Letters cut by the border stay; so does a page that is dark itself.
    blots = border & (np.maximum(wide, tall) > 3 * height) & (area < 0.1 * gray.size)
    blots[0] = False
    if not blots.any():
        return gray
    cleaned = gray.copy()
    halo = max(1, round(0.2 * height)) * 2 + 1
    cleaned[cv2.dilate(blots[labels].astype(np.uint8), np.ones((halo, halo), np.uint8)) > 0] = 255
    return cleaned


def erase_leaders(gray, height):
    """Turn dot leaders into paper. Tesseract reads them as garbage letters, and
    in a table of contents loses the page numbers behind them."""
    leader = (leader_dots(gray, height) > 0).astype(np.uint8)
    if not leader.any():
        return gray
    cleaned = gray.copy()
    halo = max(1, round(0.12 * height)) * 2 + 1
    cleaned[cv2.dilate(leader, np.ones((halo, halo), np.uint8)) > 0] = 255
    return cleaned


def text_baselines(gray, height, leaders=True):
    """Chains of letters that sit on one line: a list of (x, bottom) point arrays."""
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink_mask(gray), 8)
    x, y, w, h = (stats[1:, column].astype(np.float64) for column in range(4))
    letters = (h >= 0.55 * height) & (h <= 2.6 * height) & (w <= 12 * height) & (w >= 0.1 * height)
    x, y, w, h = x[letters], y[letters], w[letters], h[letters]
    order = np.argsort(x)
    x, y, w, h = x[order], y[order], w[order], h[order]
    right, bottom = x + w, y + h
    following = np.full(len(x), -1)
    previous = {}
    for index in range(len(x)):
        # The nearest letter to the right that shares at least half its height.
        start = index + 1
        stop = np.searchsorted(x, right[index] + 2.5 * height, side="right")
        if start >= stop:
            continue
        near = slice(start, stop)
        overlap = np.minimum(bottom[index], bottom[near]) - np.maximum(y[index], y[near])
        gap = x[near] - right[index]
        fits = (overlap >= 0.5 * np.minimum(h[index], h[near])) & (gap >= -0.5 * height)
        if not fits.any():
            continue
        best = start + int(np.argmin(np.where(fits, np.abs(gap), np.inf)))
        rival = previous.get(best)
        if rival is not None:
            if abs(x[best] - right[rival]) <= abs(x[best] - right[index]):
                continue
            following[rival] = -1
        previous[best], following[index] = index, best
    lines = []
    for index in range(len(x)):
        if index in previous:
            continue
        chain = [index]
        while following[chain[-1]] >= 0:
            chain.append(following[chain[-1]])
        chain = np.array(chain)
        if len(chain) >= 8 and right[chain[-1]] - x[chain[0]] >= 10 * height:
            lines.append((x[chain] + w[chain] / 2, bottom[chain]))
    if not leaders:
        return lines
    # A dot leader is a ruler somebody already drew along the line.
    dots = leader_dots(gray, height)
    rows, columns = np.nonzero(dots)
    bars = dots[rows, columns]
    for bar in np.unique(bars):
        chosen = bars == bar
        start, stop = columns[chosen].argmin(), columns[chosen].argmax()
        # It runs from a title to a page number; rows of specks with no letter at
        # either end are the weave of a tablecloth.
        beside = [((np.abs(edge - bar_x) <= 2 * height) & (np.abs(bottom - bar_y) <= 0.6 * height)).any()
                  for edge, bar_x, bar_y in ((right, columns[chosen][start], rows[chosen][start]),
                                             (x, columns[chosen][stop], rows[chosen][stop]))]
        if not any(beside):
            continue
        places = (columns[chosen] // max(1.0, height / 2)).astype(np.int64)
        counts = np.bincount(places)
        used = counts > 0
        if used.sum() >= 8:
            lines.append((np.bincount(places, columns[chosen])[used] / counts[used],
                          np.bincount(places, rows[chosen])[used] / counts[used]))
    return lines


def fit_bend(lines, height):
    """One smooth surface for all lines: how far each point of the page sank or
    rose from where its line crosses the middle column. None without enough text."""
    xs, ys = np.concatenate([line[0] for line in lines]), np.concatenate([line[1] for line in lines])
    owner = np.repeat(np.arange(len(lines)), [len(line[0]) for line in lines])
    box = xs.min(), xs.max(), ys.min(), ys.max()
    powers = [(p, q) for p in range(1, FLATTEN_DEGREE[0] + 1) for q in range(FLATTEN_DEGREE[1] + 1)]

    def terms(x, y):
        u = (2 * np.clip(x, box[0], box[1]) - box[0] - box[1]) / max(1.0, box[1] - box[0])
        v = (2 * np.clip(y, box[2], box[3]) - box[2] - box[3]) / max(1.0, box[3] - box[2])
        # Where the sheet dives into the binding, the last few letters drop off steeply.
        ends = [np.exp((side * u - 1) / FLATTEN_EDGE) * v ** q for side in (-1, 1) for q in range(3)]
        return np.stack([u ** p * v ** q for p, q in powers] + ends, axis=-1)

    matrix = terms(xs, ys)
    weights = np.ones(len(xs))
    for _ in range(12):
        # Every line has its own unknown level; removing each line's weighted
        # mean leaves only the shared bend to solve for.
        total = np.bincount(owner, weights)
        level = np.bincount(owner, weights * ys) / total
        means = np.stack([np.bincount(owner, weights * column) / total for column in matrix.T], axis=1)
        a, b = matrix - means[owner], ys - level[owner]
        normal = a.T @ (a * weights[:, None]) + np.eye(matrix.shape[1]) * 1e-4 * len(xs)
        bend = np.linalg.solve(normal, a.T @ (b * weights))
        error = b - a @ bend
        # Descenders and commas hang below the baseline: trust them less.
        weights = 1 / np.maximum(1.0, (error / (0.12 * height)) ** 2)
    return (lambda x, y: terms(x, y) @ bend), box


def remap_rows(rgb, source):
    """Move pixels up and down: `source` is a coarse grid of the rows to read from."""
    tall, wide = rgb.shape[:2]
    rows, columns = np.linspace(0, len(source) - 1, tall), np.linspace(0, source.shape[1] - 1, wide)
    left = np.minimum(columns.astype(int), source.shape[1] - 2)
    part = (columns - left).astype(np.float32)
    flat = np.empty_like(rgb)
    # In strips, because full-size maps of a 24 MP photo take 200 MB per worker.
    for start in range(0, tall, 256):
        strip = rows[start:start + 256]
        top = np.minimum(strip.astype(int), len(source) - 2)
        share = (strip - top)[:, None]
        coarse = (source[top] * (1 - share) + source[top + 1] * share).astype(np.float32)
        map_y = coarse[:, left] * (1 - part) + coarse[:, left + 1] * part
        map_x = np.broadcast_to(np.arange(wide, dtype=np.float32), map_y.shape)
        first = max(0, int(map_y.min()) - 3)
        last = min(tall, int(map_y.max()) + 5)
        flat[start:start + len(strip)] = cv2.remap(rgb[first:last], map_x.copy(), map_y - first,
                                                  cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return flat


def widen_ends(rgb, height):
    """The page with its letters as wide beside the fold as in the middle. Where the sheet
    dives into the binding, the camera sees it from the side: 'kısmına' takes half its room.
    Returns the page and the narrowest share it found, 1 for a page left as it was."""
    if not height:
        return rgb, 1.0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    rows, columns = gray.shape
    scale = min(1.0, FLATTEN_LETTER_PX / height)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    folds = [(mirrored, fold) for mirrored in (False, True) for fold in [next_page(rgb, mirrored)] if fold]
    x, wide = [], []
    for across, bottom in text_baselines(small, height * scale, leaders=False):
        across, bottom = across / scale, bottom / scale
        # From the middle of a letter to that of the next one in the same word.
        steps, middles, level = np.diff(across) / height, (across[1:] + across[:-1]) / 2, bottom[1:]
        kept = (steps > 0.15) & (steps < 1.5)
        for mirrored, fold in folds:
            edge = (fold[0] + fold[1] * (level / rows - 0.5)) * columns
            kept &= middles < columns - edge if mirrored else middles > edge
        x.append(middles[kept])
        wide.append(steps[kept])
    if len(x) < 5 or sum(map(len, x)) < 300:
        return rgb, 1.0
    x, wide = np.concatenate(x), np.concatenate(wide)
    start, end = np.percentile(x, (0.5, 99.5))
    middle = wide[(x > start + 0.3 * (end - start)) & (x < end - 0.3 * (end - start))]
    if len(middle) < 100 or end - start < 30 * height:
        return rgb, 1.0
    middle, spread = middle.mean(), middle.std()
    places = np.arange(columns, dtype=np.float64)
    share = np.ones(columns)
    for edge, inward in ((start, 1), (end, -1)):
        away = np.maximum(0, (x - edge) * inward) / height
        near = away < 0.3 * (end - start) / height
        best = None
        for reach in (1.5, 2, 3, 4, 6, 8):
            fall = np.exp(-away[near] / reach)
            loss = fall @ (1 - wide[near] / middle) / (fall @ fall)
            error = ((1 - loss * fall - wide[near] / middle) ** 2).sum()
            if best is None or error < best[0]:
                best = error, loss, reach, loss * math.sqrt(fall @ fall) / (spread / middle)
        _, loss, reach, certain = best
        # Readers make do with letters that are only a little narrow.
        if loss < 0.35 or certain < 4:
            continue
        away = (places - edge) * inward / height
        share *= np.where(away >= 0, 1 - min(loss, 0.6) * np.exp(-np.maximum(away, 0) / reach), 1)
    if share.min() == 1:
        return rgb, 1.0
    # Every column takes the room it had on the paper.
    room = np.cumsum(1 / share)
    size = round(room[-1])
    source = np.interp(np.arange(size) + 1, room, places).astype(np.float32)
    # One remap can take no more than 32767 rows; a page has a tenth of that.
    across, down = np.meshgrid(source, np.arange(rows, dtype=np.float32))
    return cv2.remap(rgb, across, down, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), float(share.min())


def flatten_page(rgb):
    """Straighten the curved text lines of a book page. Returns the page and the
    largest bend removed in letter heights, or the untouched page and 0."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    height = letter_height(gray)
    if height is None:
        return rgb, 0.0
    scale = min(1.0, FLATTEN_LETTER_PX / height)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        height *= scale
    lines = text_baselines(gray, height)
    if len(lines) < 5:
        return rgb, 0.0
    tall, wide = gray.shape
    bend, box = fit_bend(lines, height)
    # Sample the surface on a coarse grid; it is far smoother than the letters.
    columns = np.linspace(0, wide - 1, 65)
    rows = np.linspace(0, tall - 1, 129)
    grid_x, grid_y = np.meshgrid(columns, rows)
    sunk = bend(grid_x, grid_y)
    level = grid_y - sunk
    inside = ((grid_x >= box[0]) & (grid_x <= box[1]) & (grid_y >= box[2]) & (grid_y <= box[3]))
    # A straight tilt is no bend; Tesseract and the DOCX handle that already.
    tilt = np.polyfit(grid_x[inside], sunk[inside], 1)
    strength = float(np.abs(sunk - np.polyval(tilt, grid_x))[inside].max()) / height
    if strength < FLATTEN_LEAST_BEND or np.diff(level, axis=0).min() <= 0.3 * (rows[1] - rows[0]):
        return rgb, 0.0
    source = np.stack([np.interp(rows, level[:, column], rows) for column in range(len(columns))], axis=1)
    return remap_rows(rgb, source / scale), strength


def without_end_marks(gray, height, words):
    """Drop the solid triangle or square that closes a proof at the right margin: it is
    read as a 4, an A or a quote."""
    kept = []
    for i, word in enumerate(words):
        text, left, top, width, tall, line = word
        last = i + 1 == len(words) or words[i + 1][5] != line
        if last and len(text) <= 2 and (not i or words[i - 1][5] != line or (
                left - words[i - 1][1] - words[i - 1][3]) * gray.shape[1] > 2.5 * height):
            x, y = int(left * gray.shape[1]), int(top * gray.shape[0])
            piece = gray[y:y + max(1, int(tall * gray.shape[0])), x:x + max(1, int(width * gray.shape[1]))]
            ink = np.pad((piece < 150).astype(np.uint8), 1)
            # No letter has strokes this wide for its size.
            if min(piece.shape) >= 5 and cv2.distanceTransform(ink, cv2.DIST_L2, 5).max() > 0.2 * max(piece.shape):
                continue
        kept.append(word)
    return kept


def solid_bullets(gray, height, words):
    """Filled squares and dots that open a list item. Tesseract takes a column of
    them for a picture and drops it, or reads each as an 'm'."""
    if not words:
        return words
    _, ink = cv2.threshold(gray, 110, 1, cv2.THRESH_BINARY_INV)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    wide, tall = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    solid = ((np.minimum(wide, tall) >= 0.4 * height) & (np.maximum(wide, tall) <= 1.3 * height)
             & (np.maximum(wide, tall) <= 1.3 * np.minimum(wide, tall))
             & (stats[:, cv2.CC_STAT_AREA] >= 0.75 * wide * tall))
    solid[0] = False
    h, w = gray.shape
    for left, top, width, tall in stats[solid][:, :4] / (w, h, w, h):
        right, middle, letter = left + width, top + tall / 2, height / w
        # Words on this row, by the gap between the glyph and the word.
        row = [word for word in words if word[2] <= middle <= word[2] + word[4]]
        covering = [word for word in row if word[1] < right and word[1] + word[3] > left]
        if any(len(word[0]) > 2 for word in covering):
            continue
        after = [word for word in row if 0.3 * letter <= word[1] - right <= 4 * letter]
        before = [word for word in row if word not in covering and 0 <= left - word[1] - word[3] <= 3 * letter]
        if not after or before:
            continue
        line = min(after, key=lambda word: word[1])[5]
        words = [word for word in words if word not in covering]
        place = next(index for index, word in enumerate(words) if word[5] == line)
        words.insert(place, ("■", float(left), float(top), float(width), float(tall), line))
    return words


def photo_quality(rgb, megapixels):
    """Warnings for photos OCR will struggle with, tiny letters or blur: (kind, message)."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ink = ink_mask(gray)
    height = letter_height(gray, ink)
    if height is None:
        # A cover or a blank page: nothing worth judging.
        return []
    warnings = []
    if height < SMALL_LETTER_PX:
        if megapixels < 2:
            warnings.append(("shrunk", say("Warning: small text (letters about {height:.0f} px, photo {megapixels:.1f} MP): "
                                           "OCR will miss words. Messaging apps shrink photos; send the original as a file.",
                                           height=height, megapixels=megapixels)))
        else:
            warnings.append(("small", say("Warning: small text (letters about {height:.0f} px): OCR will miss words. "
                                          "Get closer to the page.", height=height)))
    # Judge blur at a common letter size, so big soft letters are not punished.
    factor = 20 / height
    size = (max(2, round(gray.shape[1] * factor)), max(2, round(gray.shape[0] * factor)))
    resized = cv2.resize(gray, size, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC)
    near = cv2.resize(cv2.dilate(ink, np.ones((5, 5), np.uint8)), size, interpolation=cv2.INTER_NEAREST)
    if near.any() and cv2.Laplacian(resized, cv2.CV_64F)[near > 0].var() < BLURRY_SHARPNESS:
        warnings.append(("blurry", say("Warning: the photo looks blurry: OCR will miss words. "
                                       "Hold still and let the camera focus.")))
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


def prepare_tools(args):
    args.heif_convert = shutil.which("heif-convert")
    args.pillow_heif = importlib.util.find_spec("pillow_heif") is not None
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


def run_tesseract(path, args, psm, dpi, language=None, only=None):
    """The words Tesseract reads: (text, left, top, width, height, line, confidence).
    `only` are the characters it may choose from."""
    command = [args.tesseract, str(path), "stdout", "-l", language or args.ocr_lang, "--psm", str(psm),
               "--dpi", str(max(70, min(2400, round(dpi)))), "-c", "tessedit_create_tsv=1",
               *(["-c", f"tessedit_char_whitelist={only}"] if only else [])]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=args.ocr_timeout)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(say("OCR timed out: raise the limit with --ocr-timeout.")) from exc
    if result.returncode:
        raise ValueError(say("Tesseract OCR failed: {error}", error=result.stderr.strip()))
    reader = csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "page_num", "block_num", "par_num", "line_num",
                "left", "top", "width", "height", "conf", "text"}
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError(say("Tesseract returned no valid TSV text data."))
    for row in reader:
        if row.get("level") != "5":
            continue
        text = re.sub(r"\s+", " ", (row.get("text") or "").replace("\x00", "")).strip()
        if not text:
            continue
        try:
            left, top, width, height = (int(row[key]) for key in ("left", "top", "width", "height"))
            confidence = float(row["conf"])
        except (TypeError, ValueError) as exc:
            raise ValueError(say("Tesseract returned invalid word coordinates.")) from exc
        if min(left, top) < 0 or min(width, height) <= 0:
            continue
        line = tuple(row[key] for key in ("page_num", "block_num", "par_num", "line_num"))
        yield text, left, top, width, height, line, confidence


# What Turkish hangs on a number: 8.3'te, 27'nin, 5'i.
NUMBER_ENDING = "(?:[dt][ae](?:n|ki)?|n?[ıiuü]n|[yn]?[ae]|[ysn]?[ıiuü]|l[ıiuü]k|y?l[ae])"


def turkish_signs(text):
    """A number and its ending with the apostrophe that came back as something else or not at
    all, and the 1 of '1-bitlik' that looks like an I."""
    text = re.sub(rf"(?<=\d)(?:[?&°\"”“]|\*(?=[^\W\d_]{{2}}))(?={NUMBER_ENDING}(?![^\W_]))", "'", text)
    text = re.sub(r"(?<=\d\.\d)(?=[dt][ae]n?$)", "'", text)
    return re.sub(r"^(\W*?)[Il|](?=-[a-zçğıöşü]{3})", r"\g<1>1", text)


def read_patches(patches, pixels, letter, args, dpi, directory, zoom=1.5, language=None, only=None):
    """Read pieces of the page as (piece, text, left, top, width, height, confidence)."""
    # All of them on one sheet, a line each, so that Tesseract starts only once.
    tallest = max(y1 - y0 for _, y0, _, y1 in patches)
    step, margin = round(max(3.5 * letter, tallest + 0.4 * letter)), round(2 * letter)
    sheet = np.full((step * len(patches) + 2 * margin, max(p[2] - p[0] for p in patches) + 2 * margin), 255, np.uint8)
    for i, (x0, y0, x1, y1) in enumerate(patches):
        sheet[margin + i * step:margin + i * step + y1 - y0, margin:margin + x1 - x0] = pixels[y0:y1, x0:x1]
    path = Path(directory) / "pieces.pnm"
    sheet = cv2.resize(sheet, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    Image.fromarray(sheet).save(path, format="PPM")
    for text, *box, _, confidence in run_tesseract(path, args, 6, zoom * dpi, language, only):
        x, y, width, height = (side / zoom for side in box)
        i = int((y + height / 2 - margin + 0.5 * letter) // step)
        if 0 <= i < len(patches):
            yield (i, text, max(0, x - margin + patches[i][0]), max(0, y - margin - i * step + patches[i][1]),
                   width, height, confidence)


def square_brackets(words, gray):
    """'(71' where the photo says '[7]'. What stands around a number of a few digits is looked
    at: the back of a square bracket is straight, that of a round one is not."""
    rows, columns = gray.shape
    result = []
    for word in words:
        text, x, y, width, height, line = word
        # The number inside, and what may be a bracket that came back as a digit.
        if re.fullmatch(r"[(\[{]\d{1,3}[)\]}Il|]?", text):
            part = gray[max(0, int((y - 0.1 * height) * rows)):int((y + 1.1 * height) * rows) + 1, max(0, int(x * columns) - 2):int((x + width) * columns) + 3]
            ink = (part < 0.5 * (int(np.percentile(part, 3)) + int(np.percentile(part, 85)))).astype(np.uint8)
            _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
            tallest = max(stats[1:, cv2.CC_STAT_HEIGHT], default=0)
            marks = sorted((int(left), number) for number, (left, _, _, tall, _) in enumerate(stats.tolist()) if number and tall > 0.45 * tallest)

            def bracket(number, side):
                left, top, wide, tall, _ = stats[number].tolist()
                shape = labels[top:top + tall, left:left + wide][:, ::side] == number
                # How far the back is from the edge in each row, ends aside.
                back = np.argmax(shape, axis=1)[round(0.12 * tall):round(0.88 * tall) + 1] / tall
                # On a leaning line it leans.
                lean = np.linspace(-0.5, 0.5, len(back))
                back = back - np.clip(np.polyfit(lean, back, 1)[0], -0.12, 0.12) * lean
                ends = np.concatenate([back[:max(1, len(back) // 6)], back[-max(1, len(back) // 6):]])
                return tall > 0.85 * tallest and wide < 0.45 * tall and np.ptp(back) < 0.09 and ends.mean() - back.mean() < 0.035 and shape[:, -1].any()
            close = width * columns < 0.6 * len(text) * height * rows
            if close and len(marks) == len(text) and 3 <= len(marks) and bracket(marks[0][1], 1) and bracket(marks[-1][1], -1):
                low = [stats[number][cv2.CC_STAT_HEIGHT] for _, number in marks[1:-1]]
                if max(low) < 0.9 * tallest:
                    word = f"[{text[1:-1]}]", x, y, width, height, line
        result.append(word)
    return result


def name_endings(words):
    """Rusticus”tan is Rusticus’tan: a name and its ending, where no quotation is open."""
    result, quoted = [], False
    for text, *place in words:
        if not quoted and not re.search("[“„\"]", text):
            text = re.sub(r"^([^\W\d_a-zçğıöşü][^\W\d_]{2,})[”*](?=[a-zçğıöşü]{1,6}\W*$)", r"\1’", text)
        for ch in text:
            quoted = ch in "“„" or quoted and ch != "”"
        result.append((text, *place))
    return result


# The words of one or two letters that may be glued to a neighbor.
SHORT_WORDS = {"eng": set("a i am an as at be by do go he if in is it me my no of on or so to up us we".split()),
               "tur": set("o ve de da bu şu ki ne mi mı mu mü ya iç üç en az on iki".split())}


# The commonest little words.
SMALL_WORDS = {"eng": SHORT_WORDS["eng"] | set("the and for was has had his her its are not but".split()), "tur": SHORT_WORDS["tur"] | set("bir ile için".split())}


def run_together(words, gray, ocr_lang):
    """'hadfound' is 'had found': no word itself, but two or more, and the photo shows its
    widest gaps where they meet. Tight print makes Tesseract overlook the spaces."""
    dictionaries = spellers(ocr_lang)
    rows, columns = gray.shape

    @functools.lru_cache(None)
    def parts(text, language):
        """The fewest known words that make up the text."""
        if len(text) > 2 and dictionaries[language].knows(text) or text.lower() in SHORT_WORDS.get(language, ()):
            return (text,)
        best = None
        for place in range(1, len(text)):
            front = text[:place]
            if len(front) > 2 and dictionaries[language].knows(front) or front.lower() in SHORT_WORDS.get(language, ()):
                rest = parts(text[place:], language)
                if rest and (best is None or len(rest) + 1 < len(best)):
                    best = (front, *rest)
        return best

    result = []
    for word in words:
        text, x, y, width, height, line = word
        core = re.fullmatch(r"([^\W\d_]{5,40})([.,;:?!]?)", text)
        if not core or any(speller.knows(core[1]) for speller in dictionaries.values()):
            result.append(word)
            continue
        part = gray[max(0, int(y * rows)):math.ceil((y + height) * rows), max(0, int(x * columns)):math.ceil((x + width) * columns)]
        used = np.flatnonzero((part < 0.6 * np.percentile(part, 90)).sum(axis=0) > 0) if part.size else []
        if len(used) < 2:
            result.append(word)
            continue
        steps = np.diff(used)
        places = np.flatnonzero(steps > 1)
        gaps = sorted(((int(steps[i]), (used[i] + used[i + 1]) / 2, used[i], used[i + 1]) for i in places), reverse=True)
        for language in dictionaries:
            found = parts(core[1], language)
            if not found or len(found) > 6 or len(gaps) < len(found):
                continue
            # Names and endings fall apart into crumbs as well: 'His to ria', 'kernel i'.
            if len(found[-1]) == 1 or max(map(len, found)) < 4 and not all(piece.lower() in SMALL_WORDS.get(language, ()) for piece in found):
                continue
            # The gaps between words are the widest ones, clearly wider than the next.
            wide, rest = sorted(gaps[:len(found) - 1], key=lambda gap: gap[1]), gaps[len(found) - 1]
            # 'foodborne' may be one word after all; 'andwhite' may not.
            small = any(piece.lower() in SMALL_WORDS.get(language, ()) for piece in found)
            if wide and min(gap[0] for gap in wide) < max((1.25 if small else 1.7) * rest[0], 0.2 * height * rows):
                continue
            centers = letter_centers(core[1], used[0], used[-1] - used[0])
            ends = list(itertools.accumulate(map(len, found)))[:-1]
            if any(not centers[end - 1] - 0.02 * height * rows < gap[1] < centers[end] + 0.02 * height * rows and abs(
                    gap[1] - (centers[end - 1] + centers[end]) / 2) > 0.45 * height * rows for end, gap in zip(ends, wide)):
                continue
            edges = [used[0], *(side for gap in wide for side in gap[2:]), used[-1]]
            for number, piece in enumerate(found):
                start, stop = edges[2 * number], edges[2 * number + 1]
                last = number + 1 == len(found)
                result.append((piece + core[2] * last, x + start / columns if number else x, y,
                               (x + width if last else x + (stop + 1) / columns) - (x + start / columns if number else x), height, line))
            break
        else:
            result.append(word)
    return result


def overlooked_words(pixels, letter, words, args, dpi, directory):
    """Read what Tesseract skipped. In a table of contents it drops whole columns of
    page numbers and lone chapter digits that it reads well when shown by themselves."""
    rows, columns = pixels.shape
    block = int(3 * letter) | 1
    ink = cv2.adaptiveThreshold(pixels, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 40)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    left, top, wide, tall, area = stats.T
    glyphs = ((tall >= 0.6 * letter) & (tall <= 1.8 * letter) & (wide <= 4 * letter)
              & (area >= 0.12 * wide * tall) & (left > 0) & (left + wide < columns))
    glyphs[0] = False
    read = np.zeros((rows, columns), np.uint8)
    for _, x, y, width, height, _ in words:
        # With a little air around it: the accents and commas of a word are not news.
        cv2.rectangle(read, (int(x * columns - 0.3 * letter), int(y * rows - 0.3 * letter)),
                      (int((x + width) * columns + 0.3 * letter), int((y + height) * rows + 0.3 * letter)), 1, -1)
    middle = np.stack([top + tall // 2, left + wide // 2])
    glyphs &= read[middle[0], middle[1]] == 0
    if not glyphs.any():
        return []
    reach = max(3, round(1.2 * letter)) | 1
    groups = cv2.dilate(glyphs[labels].astype(np.uint8), np.ones((1, reach), np.uint8))
    _, _, boxes, _ = cv2.connectedComponentsWithStats(groups, 8)
    pad = max(2, round(0.4 * letter))
    patches = []
    for x, y, width, height, _ in boxes[1:].tolist():
        # Only beside text that was read: a drawing or a stain has none on its row.
        beside = any(abs((wy + wh / 2) * rows - (y + height / 2)) < 0.6 * letter for _, _, wy, _, wh, _ in words)
        if beside and height <= 1.8 * letter:
            x, right = max(0, x), min(columns, x + width)
            patches.append((x, max(0, y - pad), right, min(rows, y + height + pad)))
    if not patches:
        return []
    patches = patches[:300]
    found = []
    for i, text, x, y, width, height, confidence in read_patches(patches, pixels, letter, args, dpi, directory):
        # Alone on its line, a narrow stroke is the number 1. Any other lone letter is
        # far more often a bullet, a pointing hand or a smudge.
        text = "1" if text in ("l", "I", "|") else text
        # The edges of the pages below, seen from the side, are thinner than any 1.
        if text == "1" and width < 0.12 * height:
            continue
        if (confidence < (50 if text.rstrip(".,)").isdigit() else 60) or height > 2.2 * letter
                or not re.search(r"\d|\w{3}|\w\)", text)):
            continue
        found.append((text, x / columns, y / rows, width / columns, height / rows, (OVERLOOKED, str(i), "0", "0")))
    return found


def reread_lines(words, pixels, letter, args, dpi, directory, formulas=()):
    """Tesseract loses its way on a page now and then, and makes 'BİRE A' of a word that is
    as clear as the next one. A line with such a word is read once more by itself, and what
    was in doubt gives way to what is not. Takes and returns words with their confidence."""
    rows, columns = pixels.shape
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)

    def in_formula(word):
        return any(x0 < word[1] + word[3] and word[1] < x1 and y0 < word[2] + word[4] / 2 < y1 for (x0, y0, x1, y1), *_ in formulas)

    def is_doubtful(word):
        return word[6] < WORD_DOUBT and not in_formula(word)

    chosen, patches = [], []
    for key, line in lines.items():
        good = [word for word in line if word[6] >= 80 and len(word[0]) > 2]
        if len(good) < 2 or not any(is_doubtful(word) for word in line):
            continue
        top, bottom = np.median([word[2] for word in good]) * rows, np.median([word[2] + word[4] for word in good]) * rows
        left, right = min(word[1] for word in line) * columns, max(word[1] + word[3] for word in line) * columns
        chosen.append(key)
        patches.append((max(0, int(left - 0.3 * letter)), max(0, int(top - 0.4 * letter)),
                        min(columns, int(right + 0.3 * letter)), min(rows, int(bottom + 0.4 * letter))))
    if not patches:
        return words
    fresh = [[] for _ in patches]
    for i, text, x, y, width, height, confidence in read_patches(patches, pixels, letter, args, dpi, directory):
        fresh[i].append((text, x / columns, y / rows, width / columns, height / rows, chosen[i], confidence))
    dictionaries = spellers(args.ocr_lang).values()

    def is_known(words):
        plain = [re.fullmatch(r"\W*([^\W\d_]{2,})[.,;:!?”\")]*", word[0]) for word in words]
        return all(plain) and all(any(speller.knows(word[1]) for speller in dictionaries) for word in plain)

    for key, others in zip(chosen, fresh):
        line, lines[key] = lines[key], []
        # What stands in the same place: groups of words from both readings.
        both = sorted([(word[1], word[1] + word[3], 0, word) for word in line] + [(word[1], word[1] + word[3], 1, word) for word in others], key=lambda item: item[:3])
        groups, end = [], -1
        for x0, x1, side, word in both:
            if not groups or x0 > end - 0.25 * letter / columns:
                groups.append(([], []))
            groups[-1][side].append(word)
            end = max(end, x1) if groups[-1] != ([], []) and len(groups[-1][0]) + len(groups[-1][1]) > 1 else x1
        for old, new in groups:
            sure = min((word[6] for word in new), default=-1)
            before, after = (sum(map(str.isalnum, "".join(word[0] for word in side))) for side in (old, new))
            if not old:
                better = sure >= 85 and is_known(new)
            else:
                better = (any(is_doubtful(word) for word in old) and not any(in_formula(word) for word in old + new)
                          and sure > min(word[6] for word in old) and after >= 3
                          # A word stays a word, and whole.
                          and (not is_known(old) or is_known(new) and after >= before) and (sure >= 80 or sure >= 60 and is_known(new) and not is_known(old)))
            lines[key] += new if better else old
    # Each line where it was: their order is the order of the text.
    return [word for line in lines.values() for word in line]


# What Tesseract takes for one another.
LOOKALIKE_LETTERS = str.maketrans("ıI1¢gG60", "iiicccoo")
# Not Turkish as it is spelled: 'gösterildıgı', 'ıkemiz', 'elemani', 'özdeşligi'. The vowels
# of a word go together, and between two of them stands a ğ.
ODD_TURKISH = re.compile(r"[eiöü][^\Waeıioöuü]+ı|ı(?![^\Waeıioöuü]*(?:ken|evi))[^\Waeıioöuü]+(?!i$)[eiöü]|a[^\Waeıioöuüklf]{1,2}i$|[aeıioöuü]g[ıiuü]$")
ODD_BUT_RIGHT = set("ınternet yani hani dahi hali mali bari fani tabi tabii asgari".split())


def letter_shapes(text):
    """Letters that only an accent, or a careless reader, tells apart become the same."""
    # 'bélge' is a misread bölge, but Bézout is Bézout.
    text = text.replace("é", "o") if text[:1].islower() else text
    text = "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))
    return text.replace("’", "'").replace("ii", "u").translate(LOOKALIKE_LETTERS).lower()


def turkish_words(path, words, sure, doubts, args, dpi, rule=None):
    """Given two languages, Tesseract reads some Turkish words as English and drops their
    accents: 'cokca kullanilir'. A page in Turkish is read once more in Turkish only, and
    the two readings settle it word by word. `sure` holds the confidence of each word; those
    with -1 come back only when the second reading knows them. Keeps `doubts`, the
    places of doubtful words, up to date. Returns the words, and icons from the margin that
    passed for words."""
    text = "".join(word[0] for word in words)
    # One letter in eight, in Turkish.
    if not {"tur"} < set(args.ocr_lang.split("+")) or len(text) < 200 or (
            sum(ch in "çğışöüÇĞİŞÖÜ" for ch in text) < 0.05 * len(text)):
        return [word for word, trust in zip(words, sure) if trust >= 0], []
    with Image.open(path) as image:
        columns, rows = image.size
    again = [(text, left / columns, top / rows, width / columns, height / rows, confidence)
             for text, left, top, width, height, _, confidence in read_columns(path, args, args.ocr_psm, dpi, "tur", rule)]
    result, icons = [], []
    for word, trust in zip(words, sure):
        old, left, top, width, height, line = word
        same = [(min(left + width, x + w) - max(left, x), text, w, confidence, x) for text, x, y, w, h, confidence in again
                if y < top + height / 2 < y + h or top < y + h / 2 < top + height]
        overlap, new, wide, confidence, start = max(same, default=(0, "", 0, 0, 0))
        fits = overlap >= 0.8 * max(width, wide)
        if overlap >= 0.8 * min(width, wide) and new != old:
            if wide > 1.2 * width and abs(start - left) < 0.1 * width and len(old) >= 4:
                new = new[:len(old)]  # 'Şimdi' run together with the word behind it
            accents = sum(ch in "çğışöüÇĞİŞÖÜ" for ch in new) > sum(ch in "çğışöüÇĞİŞÖÜ" for ch in old)
            if letter_shapes(new) == letter_shapes(old):
                # A doubtful capital stays as it was.
                if accents and (confidence >= 60 or confidence >= 20 and new[0] == old[0]):
                    old = new
                    doubts.discard(word[1:3])
            elif fits and trust < 85 and max(sum(map(str.isalpha, old)), sum(map(str.isalpha, new))) >= 3 and trust >= 60:
                doubts.add(word[1:3])
            elif fits and trust < 60 and confidence >= 85 and re.fullmatch(r"\w{3,}['’.,;:)]*", new) and not re.search(r"\d", new):
                old = new
                doubts.discard(word[1:3])
        # An icon in the margin: a letter or two, and each reading sees something else.
        if (trust < 72 and re.fullmatch(r"[^\W\d]{2}", old) and not old.islower() and new != old
                and (not fits or confidence < 30)):
            icons.append(word)
            continue
        if trust < 0 and old == word[0]:
            continue
        bare = old.strip(".,;:!?()“”\"").replace("I", "ı").replace("İ", "i").lower()
        if bare.isalpha() and len(bare) >= 4 and ODD_TURKISH.search(bare) and bare not in ODD_BUT_RIGHT and not bare.startswith("yüzyıl"):
            doubts.add(word[1:3])
        # No word starts with a digit and goes on in small letters.
        old = re.sub(r"^(\W?)1(?=[a-zçğıöşü]{4})", r"\1i", old)
        result.append((old, left, top, width, height, line))
    return result, icons


def without_shine_through(words, gray):
    """The words without those from the back of the sheet. They are not half as dark as
    the print around them; the palest real ones are three fifths."""
    rows, columns = gray.shape
    places, depths = [], []
    for _, x, y, wide, tall, _ in words:
        spot = gray[int(y * rows):math.ceil((y + tall) * rows), int(x * columns):math.ceil((x + wide) * columns)]
        ink, paper = np.percentile(spot, (3, 85)) if spot.size else (0, 1)
        places.append(((x + wide / 2) * columns, (y + tall / 2) * rows))
        depths.append(1 - ink / max(1, paper))
    places, depths = np.array(places), np.array(depths)
    kept = []
    for word, place, depth in zip(words, places, depths):
        nearest = np.argsort(np.hypot(*(places - place).T))[1:25]
        if len(nearest) < 12 or depth > 0.5 * np.percentile(depths[nearest], 60) or not re.search(r"\w", word[0]):
            kept.append(word)
    return kept


def without_neighbors(words):
    """The words without those of the next page, of which the photo shows only the ends of
    lines: a narrow column at the rim, behind a gap that no line crosses."""
    for mirrored in (False, True):
        spans = sorted((1 - x - width, 1 - x, i) if mirrored else (x, x + width, i) for i, (_, x, _, width, _, _) in enumerate(words))
        reach = 0.0
        for number, (start, end, _) in enumerate(spans):
            if start > max(0.75, reach + 0.012) and reach > 0.5:
                rest = spans[number:]
                # The numbers of a list hang in the left margin and belong to the page: '1.', '2.', '3.'.
                # At the right rim they belong to the text of the next page.
                ends = [end for _, end, i in rest if re.fullmatch(r"\(?\d{1,3}[.,:;)]", words[i][0])]
                beyond = [span for span in rest if span[0] > max(ends, default=0)]
                if mirrored and len(ends) >= 2 and len(rest) - len(beyond) == len(ends) and beyond and beyond[0][0] > max(ends) + 0.012:
                    rest = beyond
                rows = {}
                for _, right, i in rest:
                    place = next((other for other in rows if abs(other - words[i][2]) < 0.008), words[i][2])
                    rows[place] = max(rows.get(place, 0), right)
                if len(rows) >= 3 and sum(right > 0.985 for right in rows.values()) >= 0.5 * len(rows):
                    gone = {i for *_, i in rest}
                    words = [word for i, word in enumerate(words) if i not in gone]
                break
            reach = max(reach, end)
    return words


def is_one(gray, word, letter):
    """Whether the ink in the box of a word is a 1. In a bent line the box is too large, and
    may as well hold a piece of a rule; but a rule goes on above and below."""
    rows, columns = gray.shape
    size = letter[1] * rows
    x0, x1 = round((word[1] - 0.2 * letter[0]) * columns), round((word[1] + word[3] + 0.2 * letter[0]) * columns)
    y0, y1 = round(word[2] * rows - size), round((word[2] + word[4]) * rows + size)
    part = gray[max(0, y0):y1, max(0, x0):x1]
    if min(part.shape) < 4:
        return False
    dark = (part < 0.72 * np.percentile(part, 90)).astype(np.uint8)
    pieces = [piece for piece in cv2.connectedComponentsWithStats(dark, 8)[2][1:].tolist() if piece[4] > 0.05 * size ** 2]
    ones = [piece for piece in pieces if 1.1 * size <= piece[3] <= 1.7 * size and 0.2 * size <= piece[2] <= 0.8 * size
            and 0.8 * size < piece[1] + piece[3] / 2 < part.shape[0] - 0.8 * size]
    return len(ones) == 1 and all(piece[3] <= 1.7 * size for piece in pieces)


def lone_signs(words, letter, gray=None):
    """A 1, an f or a 0 alone between words reads as a bar, a slash or an O, and a bar is
    thrown away later as a piece of some rule. Their size gives them away. `letter` is the
    letter size in page fractions (width, height), `gray` the page."""
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)
    result = []
    for word in words:
        text, x, _, width, height, line = word
        wide, tall = width / letter[0], height / letter[1]
        sign = re.fullmatch(r"([|lI!]|/|O)([.,;:)]?)", text)
        beside = [other for other in lines[line] if re.search(r"\w{2}", other[0])]
        if sign and len(beside) >= 2:
            if sign[1] in "|lI!" and 1.15 <= tall <= 1.65 and (sign[2] or 0.25 <= wide <= 0.75):
                text = "1" + sign[2]  # a bar between terms is taller, a rule thinner
            elif text == "|" and len(beside) >= 5 and 0.8 <= wide < 2 and tall < 3 and gray is not None and is_one(gray, word, letter):
                text = "1"
            elif text == "/" and tall >= 1.6 and wide >= 0.95:
                text = "f"
            elif text == "O" and 1.15 <= tall <= 1.65 and wide < 0.8 * tall:
                text = "0"
        result.append((text, *word[1:]))
    return result


def reading_view(rgb):
    """The page with letters about OCR_LETTER_PX tall: (colors, cleaned gray, letter height, scale)."""
    height = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if height is None:
        return None
    scale = min(1.0, OCR_LETTER_PX / height)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter = height * scale
    return small, erase_rim(erase_leaders(scan_image(small), letter), letter), letter, scale


# ---------------------------------------------------------------------------
# Program code: print in which every letter takes the same room. Its spaces mean
# something, its signs are no formulas, and the frame around it is no drawing.


def even_steps(places, letter, steps=None):
    """How well letters stand on an even grid, 0 to 1, and the step of the grid. The middle of
    a line may bend away from its ends: judged on a dozen letters at a time."""
    best = 0.0, 0.0
    windows = [places[i:i + 12] for i in range(0, max(1, len(places) - 6), 6)]
    for step in np.arange(0.8, 1.6, 0.01) * letter if steps is None else steps:
        fits = statistics.median_high(abs(np.exp(2j * np.pi * window / step).mean()) for window in windows)
        best = max(best, (float(fits), float(step)))
    return best


def find_code(view):
    """Blocks of program code on a page: {"box" in page fractions with the frame around it,
    "step" from one letter to the next in page widths, "lines" as (left, top, right, bottom)
    in page fractions}."""
    small, clean, letter, _ = view
    rows, columns = clean.shape
    pieces = cv2.connectedComponentsWithStats((clean < 170).astype(np.uint8), 8)[2][1:].tolist()
    marks = sorted((x + wide / 2, y + tall / 2, x, y, x + wide, y + tall) for x, y, wide, tall, area in pieces
                   if area >= 5 and 0.6 * letter < tall < 2.2 * letter and wide < 1.6 * letter)
    chains = []
    for mark in marks:
        near = [chain for chain in chains if abs(chain[-1][1] - mark[1]) < 0.6 * letter and 0 < mark[0] - chain[-1][0] < 3.6 * letter]
        if near:
            min(near, key=lambda chain: abs(chain[-1][1] - mark[1])).append(mark)
        else:
            chains.append([mark])
    even = []
    for chain in chains:
        if len(chain) >= 7:
            fits, step = even_steps(np.array([mark[0] for mark in chain]), letter)
            if fits > CODE_EVEN:
                even.append((step, chain))
    if len(even) < 2:
        return []
    step = statistics.median(step for step, chain in even for _ in chain)
    sure = {id(chain) for size, chain in even if abs(size - step) < 0.05 * step}
    # Now that the step is known, a line needs less to prove itself.
    near = np.arange(0.97, 1.03, 0.01) * step
    even = [chain for chain in chains if len(chain) >= 7 and even_steps(np.array([mark[0] for mark in chain]), letter, near)[0] > CODE_EVEN - 0.1]

    def span(chain):
        return min(mark[2] for mark in chain), min(mark[3] for mark in chain), max(mark[4] for mark in chain), max(mark[5] for mark in chain)

    # Lines under each other, with an empty one between them at most, and the frame around them.
    lined = [(x, y, x + wide, y + tall) for x, y, wide, tall, area in pieces
             if max(wide, tall) > 6 * letter and area < 0.12 * wide * tall + 1.2 * letter * max(wide, tall) and x > 0 and x + wide < columns]
    regions = []
    for x0, y0, x1, y1 in sorted(map(span, even), key=lambda box: box[1]):
        whole = [box for box in lined if box[0] < x0 + letter and box[1] < y0 + letter and box[2] > x1 - letter and box[3] > y1 - letter
                 and box[2] - box[0] > 10 * letter and box[3] - box[1] > 3 * letter]
        if whole:
            x0, y0, x1, y1 = min(whole, key=lambda box: (box[2] - box[0]) * (box[3] - box[1]))
        else:
            posts = [box for box in lined if box[3] - box[1] > 2.5 * letter and box[2] - box[0] < 2 * letter + 0.1 * (box[3] - box[1])
                     and box[1] < (y0 + y1) / 2 < box[3] and (x0 - 10 * letter < box[2] < x0 + letter or box[0] > x1 - letter)]
            x0, y0, x1, y1 = (pick([side] + [box[i] for box in posts]) for i, (pick, side) in enumerate(zip((min, min, max, max), (x0, y0, x1, y1))))
        regions.append([x0, y0, x1, y1])
    merged = []
    for region in sorted(regions, key=lambda box: box[1]):
        other = next((other for other in merged if region[1] - other[3] < 4 * letter), None)
        if other:
            other[:] = min(other[0], region[0]), other[1], max(other[2], region[2]), max(other[3], region[3])
        else:
            merged.append(region)
    blocks = []
    for x0, y0, x1, y1 in merged:
        def within(chain):
            a, b, c, d = span(chain)
            return x0 - letter < (a + c) / 2 < x1 + letter and y0 - 0.3 * letter < (b + d) / 2 < y1 + 0.3 * letter

        proofs, others = [chain for chain in even if within(chain)], [chain for chain in chains if len(chain) >= 12 and within(chain)]
        # A line of ordinary print may stand evenly by chance, but not that many of them.
        strict = [len(chain) for chain in proofs if id(chain) in sure]
        if len(strict) < 5 or sum(strict) < 60:
            continue
        # A rule at the fold may tie the frame to what stands below it: print of another kind ends the code.
        first, last = min(span(chain)[1] for chain in proofs), max(span(chain)[3] for chain in proofs)
        prose = [span(chain) for chain in others if not any(chain is proof for proof in proofs)]
        # The leaves of an ornament grow evenly too, and a few lines of prose by chance: no
        # code has more of other print between its lines than of its own.
        between = sum(len(chain) for chain in chains if len(chain) >= 12 and not any(chain is proof for proof in proofs)
                      and first < (span(chain)[1] + span(chain)[3]) / 2 < last and span(chain)[0] < x1 and span(chain)[2] > x0)
        if between > sum(map(len, proofs)):
            continue
        y0 = max([y0] + [box[3] + 0.5 * letter for box in prose if box[3] < first + 0.3 * letter])
        y1 = min([y1] + [box[1] - 0.5 * letter for box in prose if box[1] > last - 0.3 * letter])
        middles = [(span(chain)[1] + span(chain)[3]) / 2 for chain in proofs]
        pitch = statistics.median([b - a for a, b in zip(sorted(middles), sorted(middles)[1:]) if b - a > letter] or [2 * letter])
        for chain in sorted((chain for chain in chains if within(chain)), key=lambda chain: span(chain)[1]):
            low, high = span(chain)[1], span(chain)[3]
            if low > last + 0.3 * letter and high > low + 0.5 * letter:
                if low - last > 1.3 * pitch:
                    y1 = min(y1, low - 0.5 * letter)
                    break
                last = max(last, high)
        # The rules above and below.
        level = [box for box in lined if box[2] - box[0] > 0.5 * (x1 - x0) and box[3] - box[1] < 2 * letter + 0.1 * (box[2] - box[0])
                 and box[0] < x1 and box[2] > x0 and (y0 - 3 * letter < box[1] < y0 + letter or y1 - letter < box[3] < y1 + 3 * letter)]
        box = [pick([side] + [other[i] for other in level]) for i, (pick, side) in enumerate(zip((min, min, max, max), (x0, y0, x1, y1)))]
        x0, y0, x1, y1 = box
        lines = []
        for chain in sorted((chain for chain in chains if within(chain)), key=lambda chain: statistics.median(mark[1] for mark in chain)):
            middle = statistics.median(mark[1] for mark in chain)
            if lines and middle - statistics.median(mark[1] for mark in lines[-1]) < 0.8 * letter:
                lines[-1] += chain
            else:
                lines.append(list(chain))
        full = (columns, rows) * 2
        blocks.append({"box": [side / size for side, size in zip(box, full)], "step": step / columns, "letter": letter / columns,
                       "lines": [[side / size for side, size in zip(span(line), full)] for line in lines],
                       "marks": sorted((mark[0] / columns, mark[1] / rows) for line in lines for mark in line)})
    return blocks


def whole_word_of_code(text, left, width, step, letter, ink):
    """A word with the signs in it that the reader overlooked. `ink` is the line in the photo:
    (first column, its dark spots)."""
    x0, dark = ink
    cells = round(width / step + 0.2)
    if len(text) == cells == 2 and not re.search(r"[()\[\];:]", text):
        _, _, stats, _ = cv2.connectedComponentsWithStats(dark[:, max(0, int(left - x0)):int(left - x0 + width)].astype(np.uint8), 8)
        spots = [spot for spot in stats[1:].tolist() if spot[4] > 4]
        if len(spots) == 3 and max(spot[3] for spot in spots if spot[0] < 0.5 * step) > 1.12 * letter and all(
                spot[3] < 0.6 * letter for spot in spots if spot[0] >= 0.5 * step):
            return ");"
    if text in tuple("358") and width > 1.25 * step:
        return ");"
    if cells < len(text):
        # A slashed zero may count twice.
        text = re.sub(r"[@©®]{2}", "@", text)
    if cells <= len(text) or not dark.size:
        return text
    piece = dark[:, max(0, int(left - x0)):max(1, int(left - x0 + width))]
    empty = np.flatnonzero(np.diff(np.concatenate([[0], (piece.sum(axis=0) == 0).astype(np.int8), [0]])))
    gaps = [(a, b) for a, b in zip(empty[::2], empty[1::2]) if b - a > 0.9 * step]
    low = np.flatnonzero(piece.any(axis=1))
    _, _, stats, _ = cv2.connectedComponentsWithStats(piece.astype(np.uint8), 8)
    dashes = [(x, x + wide) for x, y, wide, tall, _ in stats[1:].tolist() if 0.55 * step < wide < 1.4 * step and tall < 0.3 * letter
              and len(low) and y > low[0] + 0.65 * (low[-1] - low[0])]
    places = [((a + b) / 2, " ") for a, b in gaps] + [((a + b) / 2, "_") for a, b in dashes]
    for middle, sign in sorted(places):
        at = int(middle / step)
        if len(text) < cells and 0 < at < len(text) + 1 and text[at - 1:at + 1].count(sign) == 0:
            text = text[:at] + sign + text[at:]
    return text


def code_line(words, start, step, letter, ink):
    """The words of one line of code as a line, in which every letter has its place, and where
    its second word begins in the photo."""
    result, begins, words = [], [], sorted(words, key=lambda word: word[1])
    x0, dark = ink
    inked = np.flatnonzero(dark.any(axis=0)) + x0
    for number, (text, left, width) in enumerate(words):
        # The boxes of the reader are roomy at times, the ink is not.
        end = min(left + width, words[number + 1][1] - 0.2 * step if number + 1 < len(words) else math.inf)
        inside = inked[(inked >= left - 0.3 * step) & (inked <= end)]
        if len(inside) < 2:
            continue
        left, width = float(inside[0]), float(inside[-1] - inside[0] + 1)
        text = whole_word_of_code(text, left, width, step, letter, ink)
        column = max(0, round((left + width / 2 - start) / step - len(text) / 2))
        if result:
            before, letters, end = result[-1]
            # Counted from the word before: a photo is never as even as the print was.
            # A thin sign leaves more of its place empty than a wide one.
            air = sum(0.28 if sign in "il.,:;'!|()[]{}rjtf1I\"" else 0.08 for sign in (letters[-1], text[0]))
            gap = (left - end) / step
            column = before + len(letters) + max(gap > 0.65, round(gap - air))
            if column == before + len(letters):
                result[-1] = before, letters + text, left + width
                continue
        result.append((column, text, left + width))
        begins.append(left)
    line = ""
    for column, letters, _ in result:
        line += " " * (column - len(line)) + letters
    if result and line[-1] in "'\")\u2019" or result and line[-1].isalnum():
        # A semicolon at the end is small enough to be taken for dust.
        end = int(result[-1][2] - x0)
        behind = dark[:, max(0, end + 1):int(end + 1.3 * step)]
        spots = np.flatnonzero(behind.any(axis=1))
        if len(spots) and 0.45 * letter < spots[-1] - spots[0] < 1.1 * letter and behind.sum() > 0.02 * letter * letter and not behind[:, -1].any():
            line += ";"
    # Not the dust between the number and the text.
    second = 2 if len(result) > 2 and re.fullmatch(r"[^A-Za-z]", result[1][1]) and result[2][0] - result[1][0] > 2 else 1
    return line, begins[second] if len(begins) > second else None


def agreed_line(lines):
    """One line out of several readings of it, and the places where no two of them agree."""
    lines = [line.rstrip() for line in lines]
    if len(set(lines)) == 1:
        return lines[0], []
    best = max(lines, key=lambda line: sum(difflib.SequenceMatcher(None, line, other, autojunk=False).ratio() for other in lines))
    votes = [collections.Counter(ch) for ch in best]
    for other in lines:
        if other is best:
            continue
        for step, a, b, c, d in difflib.SequenceMatcher(None, best, other, autojunk=False).get_opcodes():
            if step == "equal" or step == "replace" and b - a == d - c:
                for i, ch in zip(range(a, b), other[c:d]):
                    votes[i][ch] += 1
    # A slashed zero comes back as all kinds of round signs, a dash at the foot as nothing.
    result, open_places = "", []
    for i, vote in enumerate(votes):
        if len(vote) > 1 and set(vote) <= set("0OQ@©®θØø8") and set(vote) & set("0@©®θØø"):
            ch = "0"
        elif set(vote) == {" ", "_"}:
            ch = "_"
        else:
            ch = max(vote, key=lambda ch: (vote[ch], ch == best[i]))
            if vote[ch] < 2:
                open_places.append(i)
        result += ch
    return result, open_places


def mended_code(line):
    """What no program holds: a slashed zero read as a round sign, a semicolon read as a digit."""
    line = re.sub(r"[@©®θØø](?![^\W\d_])", "0", line)
    line = re.sub(r"(?<=\))[35s](?=\s*$)", ";", line)
    line = re.sub(r"[‘’‛`´](?=[^‘’'‛`´]{0,40}['‘’‛`´])|(?<=\w)[‘’‛`´]", "'", line)
    line = re.sub(r"[‘’‛]", "'", line)
    return re.sub(r"[“”„]", '"', line)


def numbered_code(lines, unsures):
    """Where the lines of code are numbered, a number that was read badly is known from the
    ones before and after it. A row of dust between them comes back as None."""
    found = [re.match(r"\W{0,2}\s*(\d{1,3})([.:,]?)(?=\s|$)", line) for line in lines]
    read = [(i, int(match[1])) for i, match in enumerate(found) if match]
    # The longest row of numbers that grow, and by no more than there are lines.
    chains = []
    for i, number in read:
        before = max((chain for chain in chains if 0 < number - chain[-1][1] <= i - chain[-1][0]), key=len, default=[])
        chains.append([*before, (i, number)])
    sure = max(chains, key=len, default=[])
    if len(sure) < max(3, 0.6 * sum(bool(line.strip()) for line in lines)):
        return lines
    numbers, dust = dict(sure), set()
    for (i, first), (j, last) in zip(sure, sure[1:]):
        between = list(range(i + 1, j))
        for row in list(between):
            if len(between) > last - first - 1 and len(re.sub(r"\W", "", lines[row])) < 3:
                dust.add(row)
                between.remove(row)
        if len(between) == last - first - 1:
            numbers.update(zip(between, range(first + 1, last)))
    if sure[0][1] > sure[0][0]:
        numbers.update((i, sure[0][1] - sure[0][0] + i) for i in range(sure[0][0]))
    numbers.update((i, sure[-1][1] - sure[-1][0] + i) for i in range(sure[-1][0] + 1, len(lines)) if len(lines[i].split()) > 1)
    sign = collections.Counter(match[2] for match in found if match).most_common(1)[0][0].replace(",", ".")
    result = []
    for i, (line, unsure) in enumerate(zip(lines, unsures)):
        if i in dust:
            result.append(None)
            continue
        label, first = f"{numbers.get(i)}{sign}", re.match(r"\s{0,3}\S{1,5}(?=\s|$)(?:\s*[.:,-]+(?=\s|$))*", line)
        if not first or i not in numbers:
            result.append(line)
            continue
        rest = line[first.end():]
        unsure[:] = [spot for spot in unsure if spot >= first.end()]
        # Dust between the number and the text.
        speck = re.match(r"\s+\S(?=\s{4})", rest)
        if speck and first.end() + speck.end() - 1 in unsure:
            rest = " " * speck.end() + rest[speck.end():]
        inner = len(line) - len(rest.lstrip())
        if re.fullmatch(r"\s*\w{1,2}", rest) and inner in unsure:
            # Alone on its line and never read twice alike: the end of a list.
            rest = ");"
        gap = max(1, inner - (len(line) - len(line.lstrip())) - len(label))
        result.append(label + " " * gap * bool(rest.strip()) + rest.strip())
    return result


def indented_code(lines, indents, step):
    """Lines with a number in front, all of their text indented by the same measure: from
    the edge that the numbers form, which may lean, and not from each number by itself."""
    label = re.compile(r"(\d{1,3}[.:]?)(\s+)(?=\S)")
    rows = [i for i, (line, (edge, begin, _)) in enumerate(zip(lines, indents)) if label.match(line) and begin is not None and edge is not None]
    if len(rows) < max(3, 0.6 * sum(len(line.split()) > 1 for line in lines)):
        return lines
    edges, middles = (np.array([indents[i][part] for i in rows], float) for part in (0, 2))
    # The slope that most pairs of numbers agree on.
    slope = np.median([(edges[j] - edges[i]) / (middles[j] - middles[i]) for i in range(len(rows)) for j in range(i + 1, len(rows)) if middles[j] != middles[i]])
    away = (np.array([indents[i][1] for i in rows]) - np.median(edges - slope * middles) - slope * middles) / step
    # Lines that begin at about the same place begin at the same place.
    order, groups = np.argsort(away), []
    for i in order:
        if groups and away[i] - np.median(away[groups[-1]]) < 0.6:
            groups[-1].append(i)
        else:
            groups.append([i])
    margin = np.median(away[next((group for group in groups if len(group) > 1), groups[0])])
    base = max(max(len(label.match(lines[i])[1]) for i in rows) + 1, round(margin))
    lines = list(lines)
    for group in groups:
        column = base + round(np.median(away[group]) - margin)
        for i in group:
            line = lines[rows[i]]
            number = label.match(line)
            lines[rows[i]] = number[1].ljust(max(len(number[1]) + 1, column)) + line[number.end():]
    return lines


def with_accents(line, other, turkish, others):
    """The words of a line that are Turkish in the reading by Turkish eyes."""
    for word in re.finditer(r"[^\W\d_]{2,}", other):
        text = word.group()
        if len(text) < 4 and not re.search("[çğıöşüÇĞİÖŞÜ]", text) or not turkish.knows(text):
            continue
        for here in re.finditer(r"[^\s\"'()_.,;:=<>&*/+-]+", line):
            if abs(here.start() - word.start()) <= 2 and abs(len(here.group()) - len(text)) <= 1 and here.group() != text \
                    and (re.search("[çğıöşüÇĞİÖŞÜ]", text) or not any(speller.knows(here.group()) for speller in others)):
                line = line[:here.start()] + text + line[here.end():]
                break
    return line


def read_code(blocks, rgb, args, dpi):
    """The blocks as they come out of `find_code`, each with its "text", its lines of
    ("column", "word", box) for the PDF, and the "doubts" in the text."""
    height = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if height is None:
        return []
    whole = without_back_side(even_ink(rgb, height), height)
    rows, columns = whole.shape
    turkish = spellers(args.ocr_lang).get("tur")
    english = "eng" if "eng" in args.ocr_lang.split("+") else None
    result = []
    for block in blocks:
        step = block["step"] * columns
        letter = block["letter"] * columns
        x0, y0, x1, y1 = (int(side * full) for side, full in zip(block["box"], (columns, rows) * 2))
        page = whole.copy()
        # The frame would only be read as letters.
        part = page[max(0, y0 - 5):y1 + 5, max(0, x0 - 5):x1 + 5]
        _, labels, stats, _ = cv2.connectedComponentsWithStats((part < 190).astype(np.uint8), 8)
        large = (stats[:, cv2.CC_STAT_WIDTH] > 5 * letter) | (stats[:, cv2.CC_STAT_HEIGHT] > 2.5 * letter)
        large[0] = False
        part[cv2.dilate(large[labels].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = 255
        # The dashes and dots at both ends were too small to be counted as letters.
        patches = [(max(0, x0, int(left * columns - 2.5 * step)), max(0, int(top * rows - 0.4 * letter)),
                    min(columns, x1, int(right * columns + 3 * step)), min(rows, int(bottom * rows + 0.4 * letter))) for left, top, right, bottom in block["lines"]]
        readers = ((0.85, english), (1.1, english), (1.4, english), (1.1, None)) if english else ((0.85, None), (1.1, None), (1.4, None))
        start = min(line[0] for line in block["lines"]) * columns
        readings = []
        with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
            for size, language in readers:
                read = collections.defaultdict(list)
                for i, text, x, y, wide, tall, _ in read_patches(patches, page, letter, args, dpi, directory, size * OCR_LETTER_PX / letter, language):
                    # The frame, read as a letter.
                    if re.fullmatch(r"[|\[\]lI1!—–-]+", text) and (x + wide > block["box"][2] * columns - 1.5 * letter or x < block["box"][0] * columns + 0.5 * letter):
                        continue
                    read[i].append((text, x, wide))
                readings.append(read)
        lines, words, doubts, place, unsures, indents = [], [], [], 0, [], []
        for i, (x0, y0, x1, y1) in enumerate(block["lines"]):
            left, top, right, bottom = patches[i]
            ink = left, page[top:bottom, left:right] < 140
            read = [code_line(reading[i], start, step, letter, ink) for reading in readings]
            read, begins = zip(*read)
            begins = [begin for begin in begins if begin is not None]
            line, unsure = agreed_line(read[:3])
            line = mended_code(line)
            lines.append(with_accents(line, read[-1], turkish, spellers(args.ocr_lang).values()) if turkish else line)
            unsures.append(unsure)
            inked = np.flatnonzero(ink[1].any(axis=0))
            indents.append((left + inked[0] if len(inked) else None, statistics.median(begins) if begins else None, (top + bottom) / 2))
        rows_left = [row for row in zip(numbered_code(lines, unsures), unsures, block["lines"], indents) if row[0] is not None]
        lines, unsures, places, indents = map(list, zip(*rows_left))
        lines = indented_code(lines, indents, step)
        # A word that kept its accents once keeps them everywhere.
        accents = {re.sub("[çğıöşüÇĞİÖŞÜ]", lambda sign: "cgiosuCGIOSU"["çğıöşüÇĞİÖŞÜ".index(sign[0])], word): word
                   for word in re.findall(r"[^\W\d_]{4,}", " ".join(lines)) if re.search("[çğıöşüÇĞİÖŞÜ]", word)}
        lines = [re.sub(r"[^\W\d_]{4,}", lambda word: accents.get(word[0], word[0]), line) for line in lines]
        margin = min((len(line) - len(line.lstrip()) for line in lines if line.strip()), default=0)
        lines = [line[margin:] for line in lines]
        for i, ((x0, y0, x1, y1), line, unsure) in enumerate(zip(places, lines, unsures)):
            for word in re.finditer(r"\S+", line):
                left = (start + word.start() * step) / columns
                words.append((word.group(), left, y0, len(word.group()) * step / columns, y1 - y0, ("code", str(len(result)), "1", str(i))))
                if any(word.start() <= spot < word.end() for spot in unsure):
                    doubts.append((place + word.start(), place + word.end(), "?"))
            place += len(line) + 1
        if sum(map(bool, lines)) >= 2:
            result.append({"code": "\n".join(lines), "doubts": doubts, "box": block["box"], "found": words, "letter": block["letter"], "rows": [], "columns": []})
    return result


def without_boxes(rgb, boxes):
    """The page with plain paper in place of some boxes."""
    if not boxes:
        return rgb
    rgb = rgb.copy()
    rows, columns = rgb.shape[:2]
    for box in boxes:
        x0, y0, x1, y1 = (int(side * full) for side, full in zip(box, (columns, rows) * 2))
        air = max(3, int(0.004 * columns))
        part = rgb[max(0, y0 - air):y1 + air, max(0, x0 - air):x1 + air]
        # The paper right above going over into the paper right below, without an edge to read.
        above, below = (cv2.blur(np.percentile(strip, 80, axis=0)[None].astype(np.float32), (8 * air + 1, 1)) if len(strip) else None for strip in (
            rgb[max(0, y0 - 3 * air):max(0, y0 - air), max(0, x0 - air):x1 + air], rgb[y1 + air:y1 + 3 * air, max(0, x0 - air):x1 + air]))
        above, below = below if above is None else above, above if below is None else below
        if above is None:
            part[:] = np.percentile(part.reshape(-1, 3), 80, axis=0).astype(np.uint8)
            continue
        share = np.linspace(0, 1, len(part), dtype=np.float32)[:, None, None]
        part[:] = (above * (1 - share) + below * share).astype(np.uint8)
    return rgb


def ruled_lines(ink, letter, upright):
    """Straight rules as [position at 0, slope, start, end], broken ones joined."""
    if upright:
        ink = ink.T
    # A rule may climb a little; made thicker, it still holds long level runs.
    thick = cv2.dilate(ink, np.ones((3, 1), np.uint8))
    length = round((2.5 if upright else 4) * letter)
    runs = cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((1, length), np.uint8))
    # Where the page falls away from the camera, they climb more.
    rise = max(1, round(0.06 * length))
    for ends in (0, rise), (rise, 0):
        slanted = cv2.line(np.zeros((rise + 1, length), np.uint8), (0, ends[0]), (length - 1, ends[1]), 1)
        runs |= cv2.morphologyEx(thick, cv2.MORPH_OPEN, slanted)
    runs = cv2.dilate(runs, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(runs, 8)
    pieces = []
    for i in range(1, count):
        x, y, wide, tall, _ = stats[i]
        if tall > 0.6 * letter + 0.09 * wide:
            continue
        ys, xs = np.nonzero(labels[y:y + tall, x:x + wide] == i)
        slope, offset = np.polyfit(xs + x, ys + y, 1) if wide > 6 * letter else (0.0, float(ys.mean() + y))
        # Steep ones have to be straight.
        if tall > 0.6 * letter + 0.04 * wide and np.abs(ys + y - offset - slope * (xs + x)).max() > 0.7 * letter:
            continue
        pieces.append([float(offset), float(slope), int(x), int(x + wide)])
    lines = []
    for piece in sorted(pieces, key=lambda piece: piece[2]):
        for line in lines:
            joint = (line[3] + piece[2]) / 2
            # Over a short break only: a drawing further down may happen to line up.
            if piece[2] - line[3] < 3 * letter and abs(
                    line[0] + line[1] * joint - piece[0] - piece[1] * joint) < 0.5 * letter:
                # Keep the fit of the longer one.
                if piece[3] - piece[2] > line[3] - line[2]:
                    line[:2] = piece[:2]
                line[3] = max(line[3], piece[3])
                break
        else:
            lines.append(piece)
    return lines


def hairlines(clean, letter, upright):
    """Rules as thin as a hair, gray and grainy: too pale for ink, but darker than the
    paper on both sides over a long way."""
    page = clean.T if upright else clean
    along = max(3, round(2 * letter)) | 1
    level = cv2.blur(page, (along, 1)).astype(np.int16)
    away = max(2, round(0.3 * letter))
    beside = np.full_like(level, -1)
    beside[away:-away] = np.minimum(level[2 * away:], level[:-2 * away])
    # Along a line of letters there is ink, and paper between them. Along a rule there is
    # neither: it is gray from one end to the other.
    here = cv2.erode(page, np.ones((3, 1), np.uint8))
    steady = cv2.blur((here < beside - 14).astype(np.float32), (along, 1)) > 0.85
    inky = cv2.blur((page < 100).astype(np.float32), (along, 1)) > 0.12
    pale = ((beside - level > 18) & steady & ~inky).astype(np.uint8)
    pale = cv2.morphologyEx(cv2.dilate(pale, np.ones((3, 1), np.uint8)), cv2.MORPH_CLOSE, np.ones((1, along // 3), np.uint8))
    pale = cv2.morphologyEx(pale, cv2.MORPH_OPEN, np.ones((1, round((2.5 if upright else 5) * letter)), np.uint8))
    return pale.T if upright else pale


def frame_and_grids(rules, posts, letter):
    """A frame around a table touches it here and there. Returns the lines of the frame and
    a list of (rules, posts) of the grids that stand free inside it."""
    if len(rules) < 5 or len(posts) < 4:
        return rules, posts, []
    top, bottom = min(post[2] for post in posts), max(post[3] for post in posts)
    tall = sorted((post for post in posts if post[3] - post[2] >= 0.93 * (bottom - top)), key=lambda post: post[0] + post[1] * (top + bottom) / 2)
    at = lambda line: line[0] + line[1] * (line[2] + line[3]) / 2
    grids = []
    for left, right in zip([None, *tall], [*tall, None]):
        low, high = at(left) + 0.4 * letter if left else -math.inf, at(right) - 0.4 * letter if right else math.inf
        inner = [post for post in posts if low < at(post) < high and post[2] > top + 0.4 * letter and post[3] < bottom - 0.4 * letter]
        # One that runs on into the next drawing is cut off.
        end = max((rule[3] for rule in rules if low < rule[2] and rule[3] < high), default=0)
        across = [rule for rule in rules if low < rule[2] < end - 5 * letter and top + 0.4 * letter < at(rule) < bottom - 0.4 * letter]
        if len(inner) < 3 or len(across) < 3:
            continue
        # Free on all sides, and with real air above or below.
        if max(min(map(at, across)) - top, bottom - max(map(at, across))) > 2 * letter:
            rules = [rule for rule in rules if rule not in across]
            posts = [post for post in posts if post not in inner]
            grids.append(([(*rule[:3], min(rule[3], end)) for rule in across], inner))
    return rules, posts, grids


def arrow_heads(ink, letter):
    """Middles of the solid triangles at the ends of the arrows of a diagram."""
    # Wide enough to take away the shafts, the lines of the boxes and the letters.
    thick = max(3, round(0.45 * letter))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((thick, thick), np.uint8)), 8)
    heads = []
    for number, (x, y, wide, tall, _) in enumerate(stats[1:].tolist(), 1):
        if not 0.6 * letter < max(wide, tall) < 2.2 * letter or min(wide, tall) < 0.5 * letter:
            continue
        piece = labels[y:y + tall, x:x + wide] == number
        for turned in (piece, piece[::-1], piece.T, piece.T[::-1]):
            # From the tip to the base, each row is a little wider than the one before, about one middle.
            widths = turned.sum(axis=1).astype(int)
            # The corners of the base may be blunt.
            base = len(widths) - int(widths[::-1].argmax())
            if len(widths) - base > 0.15 * letter:
                continue
            widths = widths[:base]
            middles = turned[:base].argmax(axis=1) + widths / 2
            if (0.4 * widths[-1] < len(widths) < 1.35 * widths[-1] and 0.75 * letter < widths[-1] and widths[0] < 0.6 * widths[-1] and np.diff(widths).min() >= -1
                    and np.abs(widths - np.linspace(widths[0], widths[-1], len(widths))).max() < 0.18 * widths[-1] and np.ptp(middles) < 0.2 * letter):
                heads.append((x + wide / 2, y + tall / 2))
                break
    return heads


def is_karnaugh_map(box, words, rows, columns):
    """Whether the columns are headed 00 01 11 10, whatever OCR made of the zeros."""
    x0, y0, x1, y1 = box
    lines = {}
    for text, x, y, width, height, _ in words:
        middle = (y + height / 2) * rows
        if x0 <= (x + width / 2) * columns <= x1 and y0 <= middle <= y1:
            place = next((other for other in lines if abs(other - middle) < 0.6 * height * rows), middle)
            lines.setdefault(place, []).append((x, text))
    return any("00011110" in "".join(text for _, text in sorted(line)).translate(str.maketrans("OoQlI|i!", "00011111"))
               for line in lines.values())


def find_tables(view, words, formulas, args, dpi, bold=lambda number: False, drawings=None, frames=None):
    """Tables: {"box" in page fractions, "columns" widths, "rows" of cells, "words" inside}.

    The rules give the columns and the bands; where a band holds several rows
    without rules between them, the lines of text tell them apart. Where no rules part
    the columns, open_tables looks for the gaps between them. Grids that are drawings, such
    as Karnaugh maps, are no tables: their boxes join the list of `drawings`. The lines of frames around tables
    and drawings, as (x0, y0, x1, y1), join `frames`.
    """
    small, clean, letter, _ = view
    rows, columns = clean.shape
    ink = (clean < 190).astype(np.uint8)
    across, down = (ruled_lines(ink | hairlines(clean, letter, upright), letter, upright) for upright in (False, True))
    drawing = np.zeros((rows, columns), np.uint8)
    for lines, upright in ((across, False), (down, True)):
        for offset, slope, start, end in lines:
            ends = [(start, round(offset + slope * start)), (end, round(offset + slope * end))]
            cv2.line(drawing, *(point[::-1] if upright else point for point in ends), 1, 3)
    reach = max(3, round(0.8 * letter)) | 1
    _, groups = cv2.connectedComponents(cv2.dilate(drawing, np.ones((reach, reach), np.uint8)), connectivity=8)

    def group_of(line, upright):
        middle = (line[2] + line[3]) // 2
        place = int(np.clip(round(line[0] + line[1] * middle), 0, (columns if upright else rows) - 1))
        return groups[(middle, place) if upright else (place, middle)]

    # Without its rules, the page is text only.
    bare = np.where(clean > 215, 255, clean).astype(np.uint8)
    bare[cv2.dilate(drawing, np.ones((5, 5), np.uint8)) > 0] = 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats((bare < 170).astype(np.uint8), 8)
    # What shines through from the back of the sheet has no really dark spot.
    darkest = np.full(count, 255, np.uint8)
    np.minimum.at(darkest, labels.ravel(), bare.ravel())
    marks = [(x, y, wide, tall, x + wide / 2, y + tall / 2)
             for (x, y, wide, tall, area), dark in zip(stats[1:].tolist(), darkest[1:].tolist()) if area >= 4 and dark < 125]
    strokes = [(x, y, wide, tall, x + wide / 2, y + tall / 2) for x, y, wide, tall, _ in stats[1:].tolist() if min(wide, tall) > 2 * letter]
    found, free, sketches, grids = [], [], [], []
    ruled, framing = [], []
    for group in range(1, groups.max() + 1):
        rules, posts = ([line for line in lines if group_of(line, upright) == group] for lines, upright in ((across, False), (down, True)))
        rules, posts, within = frame_and_grids(rules, posts, letter)
        ruled += [(rules, posts), *within]
        framing += [rules] if within else []
    for rules, posts in ruled:
        if len(rules) >= 2 and len(posts) >= 2:
            grids.append((min(line[2] for line in rules), min(line[2] for line in posts),
                          max(line[3] for line in rules), max(line[3] for line in posts), rules, posts))
        table = table_grid(rules, posts, marks, letter)
        if table:
            found.append(dict(table, rules=rules))
        else:
            free += rules

    def around(outer, inner):
        # A frame bends away at the edge of a page, so its end may be missing.
        shared = max(0, min(outer[2], inner[2]) - max(outer[0], inner[0])) * max(0, min(outer[3], inner[3]) - max(outer[1], inner[1]))
        size = (inner[2] - inner[0]) * (inner[3] - inner[1])
        within = outer[1] - letter < inner[1] and inner[3] < outer[3] + letter
        return shared > (0.2 if within else 0.5) * size and size < 0.7 * (outer[2] - outer[0]) * (outer[3] - outer[1])

    # Boxes joined by arrows are a diagram.
    heads = arrow_heads(ink, letter)
    diagrams = [grid for grid in grids if any(grid[0] - 2 * letter < x < grid[2] + 2 * letter and grid[1] - 2 * letter < y < grid[3] + 2 * letter
                                              for x, y in heads)]
    grids = [grid for grid in grids if grid not in diagrams]
    sketches += [grid[:4] for grid in diagrams]
    if diagrams:
        # With the boxes that stand right beside it, and whatever its arrows lead to.
        shapes = [(x, y, x + wide, y + tall) for x, y, wide, tall, _ in cv2.connectedComponentsWithStats(ink, 8)[2][1:].tolist()
                  if min(wide, tall) > 4 * letter and wide < 0.8 * columns and tall < 0.6 * rows]
        for number, box in enumerate(sketches):
            grown = None
            while grown != box:
                grown = box
                for shape in shapes:
                    if all(min(box[i + 2], shape[i + 2]) - max(box[i], shape[i]) > -2.5 * letter for i in (0, 1)):
                        box = *map(min, box[:2], shape[:2]), *map(max, box[2:], shape[2:])
            sketches[number] = box
    layouts = [grid for grid in grids if grid[4] in framing or any(len(other[4]) >= 3 and len(other[5]) >= 3 and around(grid, other) for other in grids if other is not grid)]
    grids = [grid for grid in grids if grid not in layouts]
    for x0, y0, x1, y1, rules, posts in grids:
        # A line across a corner, or a loop around some cells: too big for a letter both ways.
        shapes = [mark for mark in strokes if x0 - letter < mark[4] < x1 + letter and y0 - letter < mark[5] < y1 + letter
                  and 2 * letter < min(mark[2], mark[3]) and max(mark[2], mark[3]) < 0.9 * max(x1 - x0, y1 - y0)]
        if len(rules) >= 3 and len(posts) >= 3 and (shapes or is_karnaugh_map(
                (x0 - 3 * letter, y0 - 3 * letter, x1 + letter, y1 + letter), words, rows, columns)):
            # With the letters and numbers along its sides.
            others = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows) for _, x, y, w, h, _ in words if x * columns < x0 - 3 * letter]
            inside = [mark for mark in marks if x0 - 2.5 * letter < mark[4] < x1 + letter and y0 - 0.5 * letter < mark[5] < y1 + letter
                      and not any(a <= mark[4] <= c and b <= mark[5] <= d for a, b, c, d in others)]
            sketches.append((min([x0] + [mark[0] for mark in inside]), min([y0] + [mark[1] for mark in inside]),
                             max([x1] + [mark[0] + mark[2] for mark in inside]), max([y1] + [mark[1] + mark[3] for mark in inside])))
    # Around another grid, rules are only a frame: what else is in there is text.
    found = [table for table in found if table["rules"] not in framing and not any(around(table["box"], grid) and len(grid[4]) >= 3 and len(grid[5]) >= 3 for grid in grids) and not any(
        min(box[2], table["box"][2]) - max(box[0], table["box"][0]) > 0.5 * (table["box"][2] - table["box"][0])
        and min(box[3], table["box"][3]) - max(box[1], table["box"][1]) > 0.5 * (table["box"][3] - table["box"][1]) for box in sketches)]
    if sketches:
        # Where the page bends, lines go on that are not straight enough to be found.
        joined = ink.copy()
        for *_, rules, posts in layouts:
            for lines, upright in ((rules, False), (posts, True)):
                for offset, slope, start, end in lines:
                    ends = [(start, round(offset + slope * start)), (end, round(offset + slope * end))]
                    cv2.line(joined, *(point[::-1] if upright else point for point in ends), 0, max(3, round(0.6 * letter)))
        pieces = cv2.connectedComponentsWithStats(joined, 8)[2][1:].tolist()
        for number, (x0, y0, x1, y1) in enumerate(sketches):
            for x, y, wide, tall, _ in pieces:
                if (max(wide, tall) > 2.5 * letter and min(x + wide, x1) - max(x, x0) > 0 and min(y + tall, y1) - max(y, y0) > 0
                        and max(x1, x + wide) - min(x0, x) < 2.4 * (sketches[number][2] - sketches[number][0])
                        and max(y1, y + tall) - min(y0, y) < 1.4 * (sketches[number][3] - sketches[number][1])):
                    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + wide), max(y1, y + tall)
            sketches[number] = x0, y0, x1, y1
        # One inside the other, or joined by an arrow: a single drawing.
        air = 1.5 * letter if diagrams else 0
        merged = []
        for x0, y0, x1, y1 in sorted(sketches):
            for other in [other for other in merged if min(x1, other[2]) - max(x0, other[0]) > -air and min(y1, other[3]) - max(y0, other[1]) > -air]:
                merged.remove(other)
                x0, y0, x1, y1 = min(x0, other[0]), min(y0, other[1]), max(x1, other[2]), max(y1, other[3])
            merged.append((x0, y0, x1, y1))
        sketches = merged
    if frames is not None:
        for *_, rules, posts in layouts:
            frames += [(start / columns, (offset + slope * start) / rows, end / columns, (offset + slope * end) / rows) for offset, slope, start, end in rules]
            frames += [((offset + slope * start) / columns, start / rows, (offset + slope * end) / columns, end / rows) for offset, slope, start, end in posts]
    if sketches:
        free = [rule for rule in free if not any(box[1] - letter < rule[0] < box[3] + letter for box in sketches)]
        if drawings is not None:
            drawings += [(x0 / columns, y0 / rows, x1 / columns, y1 / rows) for x0, y0, x1, y1 in sketches]
    elsewhere = [i for i, (_, x, y, w, h, _) in enumerate(words) if not any(
        x0 <= (x + w / 2) * columns <= x1 and y0 <= (y + h / 2) * rows <= y1 for x0, y0, x1, y1 in [*(table["box"] for table in found), *sketches])]
    if elsewhere:
        # Alone on its row, a rule was erased along with the dot leaders.
        free += [rule for rule in ruled_lines((scan_image(small) < 190).astype(np.uint8), letter, False)
                 if all(abs(rule[0] - other[0]) > letter for other in across)]
        for rules, gaps in open_tables(free, [words[i] for i in elsewhere], lambda i: bold(elsewhere[i]), letter, rows, columns):
            table = table_grid(rules, gaps, marks, letter)
            if not table:
                continue
            x0, y0, x1, y1 = table["box"]
            # A drawing with its labels, or the head of a grid too bent to follow.
            if any(x0 < mark[4] < x1 and y0 < mark[5] < y1 for mark in strokes) or any(
                    x0 < offset + slope * start < x1 and start < y1 + letter and end > y1 + 5 * letter for offset, slope, start, end in down):
                continue
            found.append(table)
    if found:
        read_cells(found, bare, letter, words, formulas, args, dpi)
    for table in found:
        x0, y0, x1, y1 = table["box"]
        table["words"] = [i for i, (_, x, y, w, h, _) in enumerate(words)
                          if x0 <= (x + w / 2) * columns <= x1 and y0 <= (y + h / 2) * rows <= y1]
        table["box"] = x0 / columns, y0 / rows, x1 / columns, y1 / rows
    return found


def open_tables(across, words, bold, letter, rows, columns):
    """Tables without rules between their columns, as (rules across, unseen rules down).

    Where the same gaps run down through several lines, columns stand between them.
    `across` are the rules that belong to no other table; `bold` tells which words are.
    """
    boxes = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows, i) for i, (_, x, y, w, h, _) in enumerate(words)]
    # Specks along the rim of the page would make a column of their own.
    boxes = [box for box in boxes if re.search(r"[\w\ue000-\uf8ff+×✓✔–—-]", words[box[4]][0])]
    lines = []
    for box in sorted(boxes, key=lambda box: box[1] + box[3]):
        middle = (box[1] + box[3]) / 2
        if lines and middle - statistics.median((b[1] + b[3]) / 2 for b in lines[-1]) < 0.8 * letter:
            lines[-1].append(box)
        else:
            lines.append([box])
    lines = [sorted(line) for line in lines]
    middles = [statistics.median((b[1] + b[3]) / 2 for b in line) for line in lines]
    pitch = statistics.median(b - a for a, b in zip(middles, middles[1:])) if len(lines) > 1 else 0

    def gaps(block, least):
        """The gaps that run down through all of these lines: (start, end)."""
        block = [list(line) for line in block]
        while all(block):
            left, right = min(line[0][0] for line in block), max(b[2] for line in block for b in line)
            busy = np.zeros(int(right - left) + 2, int)
            for line in block:
                own = np.zeros(len(busy), bool)
                for b in line:
                    own[int(b[0] - left):int(b[2] - left) + 1] = True
                busy += own
            edges = np.flatnonzero(np.diff(np.concatenate([[0], busy == 0, [0]])))
            found = [(left + a, left + b) for a, b in zip(edges[::2], edges[1::2])
                     if a > 0 and b < len(busy) - 1 and b - a >= least]
            # Every column has something to say on most lines.
            sides = [left - 1] + [(a + b) / 2 for a, b in found] + [right + 1]
            held = [[[box for box in line if a < (box[0] + box[2]) / 2 < b] for line in block] for a, b in zip(sides, sides[1:])]
            poor = next((n for n, column in enumerate(held) if sum(map(bool, column)) < 0.5 * len(block)), None)
            if poor is None or not found:
                return found
            crumbs = [box for line in held[poor] for box in line]
            if poor in (0, len(held) - 1) and all(len(words[box[4]][0]) <= 2 for box in crumbs):
                block = [[box for box in line if box not in crumbs] for line in block]
                continue
            return []
        return []

    def text(line, low, high):
        return " ".join(words[b[4]][0] for b in line if low < (b[0] + b[2]) / 2 < high)

    def listing(block):
        """Titles and page numbers that grow: contents, which keep their dots and tabs."""
        entries = [re.fullmatch(r"\W*[\d.]*\s*(.*?)\W*(\d{1,4})\W*", text(line, -math.inf, math.inf)) for line in block]
        numbers = [int(entry[2]) for entry in entries if entry]
        titles = "".join(entry[1] for entry in entries if entry)
        return (len(numbers) >= 0.5 * len(block)
                and sum(a <= b for a, b in zip(numbers, numbers[1:])) >= 0.7 * (len(numbers) - 1)
                and sum(map(str.isalpha, titles)) > max(5 * len(numbers), 5 * sum(map(str.isdigit, titles))))

    def unseen(found, top, bottom):
        return [[(a + b) / 2, 0.0, top, bottom, True] for a, b in found]

    tables, used = [], []
    # Rules above, below and under the header, none between the columns.
    long_rules = sorted((line for line in across if line[3] - line[2] > 10 * letter), key=lambda line: line[0])
    sets = []
    for rule in long_rules:
        for same in sets:
            if abs(same[0][2] - rule[2]) < 2 * letter and abs(same[0][3] - rule[3]) < 2 * letter:
                same.append(rule)
                break
        else:
            sets.append([rule])
    for rules in sets:
        # The rule under the running head may be as long as those of the table.
        spans = sorted(((a, b) for a in range(len(rules)) for b in range(a + 1, len(rules))), key=lambda span: span[0] - span[1])
        for a, b in spans:
            top, bottom = (rule[0] + rule[1] * (rule[2] + rule[3]) / 2 for rule in (rules[a], rules[b]))
            if any(top < end and bottom > start for start, end in used):
                continue
            block = [[box for box in line if rules[a][2] - letter < (box[0] + box[2]) / 2 < rules[a][3] + letter]
                     for line, middle in zip(lines, middles) if top < middle < bottom]
            block = [line for line in block if line]
            if len(block) < 2 or b - a == 1 and (len(block) < 3 or bottom - top > 0.6 * rows):
                continue
            found = gaps(block, 1.2 * letter)
            for skip in range(2 if len(block) > 3 else 0):
                # A title, or a heading over two columns, may stand in a gap or cross it.
                pieces = 1 + sum(b[0] - a[2] > 2 * letter for a, b in zip(block[skip], block[skip][1:]))
                others = gaps(block[:skip] + block[skip + 1:], 1.2 * letter)
                if pieces <= len(others) and len(others) >= len(found):
                    found = others
            if found and not listing(block):
                tables.append((rules[a:b + 1], unseen(found, top, bottom)))
                used.append((top, bottom))
    # Nothing but white space.
    start = 0
    while start < len(lines):
        end = start
        split = [sum(b[0] - a[2] > 2 * letter for a, b in zip(line, line[1:])) for line in lines]
        while end < len(lines) and (end == start or middles[end] - middles[end - 1] < 2.2 * pitch) and not any(
                top < middles[end] < bottom for top, bottom in used) and (
                split[end] or end > start and lines[end][0][0] > lines[start][0][0] + 3 * letter):
            end += 1
        if end - start > 3 and listing(lines[start:end]):
            start = end
            continue
        # The longest stretch of it whose gaps line up.
        for stop in range(end, start + 3, -1):
            block = lines[start:stop]
            if listing(block):
                end = stop
                break
            found = gaps(block, 1.5 * letter) if len(block) <= 30 else []
            if not found or not split[start]:
                continue
            first = [text(line, -math.inf, found[0][1]) for line in block]
            # Two columns are more often a list, or steps with remarks, than a table.
            headed = len(found) > 1 or all(bold(b[4]) for b in lines[start]) and not any(
                all(bold(b[4]) for b in line) for line in block[1:])
            labels = sum(bool(ENUMERATOR.fullmatch(cell) or cell in BULLETS | BULLET_LOOKALIKES) for cell in first)
            if not headed or len(found) < 2 and labels > 0.5 * len(block):
                continue
            top, bottom = min(b[1] for b in block[0]) - 0.4 * letter, max(b[3] for b in block[-1]) + 0.4 * letter
            left, right = min(line[0][0] for line in block), max(b[2] for line in block for b in line)
            tables.append(([[y, 0.0, left - 0.4 * letter, right + 0.4 * letter, True] for y in (top, bottom)],
                           unseen(found, top, bottom)))
            end = stop
            break
        else:
            end = start + 1
        start = max(end, start + 1)
    return tables


def table_grid(across, down, marks, letter):
    """The cells of one ruled table, or None when the rules are a frame or a drawing."""
    unseen = all(line[4:] for line in down)
    if len(across) < 2 or not down or len(across) + len(down) < 4 and not unseen:
        return None
    x0, x1 = min(line[2] for line in across), max(line[3] for line in across)
    y0, y1 = min(line[2] for line in down), max(line[3] for line in down)
    middle_x, middle_y = (x0 + x1) / 2, (y0 + y1) / 2

    def borders(lines, middle, low, high, others):
        def open_side(place, side):
            """Whether the rules across go on beyond the last post, and not just one of them."""
            beyond = [line for line in others if (place - line[2] if side < 0 else line[3] - place) > 1.5 * letter]
            return len(beyond) >= max(2, 0.4 * len(others))

        lines = sorted(lines, key=lambda line: line[0] + line[1] * middle)
        merged = []
        for line in lines:
            place = line[0] + line[1] * middle
            if merged and place - (merged[-1][0][0] + merged[-1][0][1] * middle) < 0.9 * letter:
                merged[-1].append(line)
            else:
                merged.append([line])
        # Open sides: the rules across end where the table does.
        if open_side(merged[0][0][0] + merged[0][0][1] * middle, -1):
            merged.insert(0, [[low, 0.0, 0, 0]])
        if open_side(merged[-1][0][0] + merged[-1][0][1] * middle, 1):
            merged.append([[high, 0.0, 0, 0]])
        return merged

    ys, xs = borders(across, middle_x, y0, y1, down), borders(down, middle_y, x0, x1, across)
    if unseen:
        # The first and the last rule across are the edges, however tight the text.
        xs = [border for border in xs if x0 < border[0][0] < x1]
        xs = [[[x0, 0.0, 0, 0]], *xs, [[x1, 0.0, 0, 0]]]
    if len(xs) < 3:
        return None
    # A short rule under a few cells groups them. It does not part the rows beside it, unless
    # something there stands at its very height: a cell as tall as two.
    short = []
    for border in ys[1:-1]:
        if sum(line[3] - line[2] for line in border) < 0.35 * (x1 - x0) and not any(
                mark[1] + 0.2 * mark[3] < border[0][0] + border[0][1] * mark[4] < mark[1] + 0.8 * mark[3]
                for mark in marks if 0.5 * letter <= mark[3] <= 2.2 * letter and x0 < mark[4] < x1
                and not any(line[2] - letter < mark[4] < line[3] + letter for line in border)):
            short += border
    ys = [border for border in ys if not any(line in short for line in border)]

    def at(border, where):
        # The piece of the rule that runs here, or ends nearest.
        line = min(border, key=lambda line: max(line[2] - where, where - line[3], 0))
        return line[0] + line[1] * where

    def drawn(border, start, end):
        """How much of this stretch the rule runs along."""
        return sum(max(0, min(end, line[3]) - max(start, line[2])) for line in border if not line[4:]) / max(1, end - start)

    def crossed(column, band):
        """Whether text runs over this unseen border: a heading for both columns."""
        place = at(xs[column], (at(ys[band], middle_x) + at(ys[band + 1], middle_x)) / 2)
        near = [mark for side in (column - 1, column) for mark in held.get((band, side), ()) if mark[3] >= 0.4 * letter]
        for mark in near:
            for other in near:
                if mark[4] < place <= other[4] and other[0] - mark[0] - mark[2] < 0.9 * letter and abs(mark[5] - other[5]) < 0.7 * letter:
                    return True
        return False

    top, bottom, left, right = at(ys[0], middle_x), at(ys[-1], middle_x), at(xs[0], middle_y), at(xs[-1], middle_y)
    inside = [mark for mark in marks if left - letter < mark[4] < right + letter and top < mark[5] < bottom
              and (unseen or mark[2] < 2.2 * letter or mark[3] > 0.4 * letter + 0.1 * mark[2])]
    glyphs = [mark for mark in inside if 0.5 * letter <= mark[3] <= 2.2 * letter]
    big = [mark for mark in inside if mark[3] > 2.2 * letter or mark[2] > 12 * letter]
    if len(glyphs) < 4 or len(big) > 0.05 * len(glyphs):
        return None
    # Bits of the rules, where they bend away from the straight ones that were erased.
    inside = [mark for mark in inside if unseen or mark[3] > 0.4 * letter or mark[2] < 0.6 * letter or not any(
        abs(at(border, mark[4]) - mark[5]) < 0.8 * letter for border in ys)]
    bands, width = len(ys) - 1, len(xs) - 1
    # What stands in each cell of the rules' grid, line by line.
    held = {}
    for mark in inside:
        band = next((i for i in range(bands) if at(ys[i], mark[4]) <= mark[5] < at(ys[i + 1], mark[4])), None)
        column = next((i for i in range(width) if at(xs[i], mark[5]) <= mark[4] < at(xs[i + 1], mark[5])), None)
        if band is not None and column is not None:
            held.setdefault((band, column), []).append(mark)
    grid, above_single = [], False
    for band in range(bands):
        # A cell spans the columns no rule separates.
        cells = []
        start, end = at(ys[band], middle_x), at(ys[band + 1], middle_x)
        for column in range(width):
            if column and (crossed(column, band) if unseen else drawn(xs[column], start, end) < 0.3):
                cells[-1]["span"] += 1
            else:
                cells.append({"column": column, "span": 1})
        lines = {}
        for number, cell in enumerate(cells):
            cell["x0"] = at(xs[cell["column"]], (start + end) / 2)
            cell["x1"] = at(xs[cell["column"] + cell["span"]], (start + end) / 2)
            glyphs_here = [m for c in range(cell["column"], cell["column"] + cell["span"]) for m in held.get((band, c), ())]
            texts = []
            # Letters make the lines; dots, commas and accents join the nearest one.
            tall = [mark for mark in glyphs_here if mark[3] >= 0.65 * letter]
            for mark in sorted(tall or [mark for mark in glyphs_here if mark[2] >= 0.4 * letter], key=lambda mark: mark[5]):
                if texts and mark[5] - statistics.median(m[5] for m in texts[-1]["marks"]) < 0.7 * letter:
                    texts[-1]["marks"].append(mark)
                else:
                    texts.append({"marks": [mark]})
            # An index stands lower than its letter, but beside it: one line, not two.
            for upper, lower in list(zip(texts, texts[1:]))[::-1]:
                (upper_y, foot_y), (start_y, end_y) = ((min(m[1] for m in text["marks"]), max(m[1] + m[3] for m in text["marks"])) for text in (upper, lower))
                if min(foot_y, end_y) - max(upper_y, start_y) > 0.3 * min(foot_y - upper_y, end_y - start_y):
                    upper["marks"] += lower["marks"]
                    texts.remove(lower)
            for text in texts:
                text["mid"] = statistics.median(mark[5] for mark in text["marks"])
                # Its height on the page if the rules above and below were level.
                place = statistics.median(mark[4] for mark in text["marks"])
                over, under = at(ys[band], place), at(ys[band + 1], place)
                text["level"] = start + (text["mid"] - over) * (end - start) / max(1, under - over)
            for mark in glyphs_here if tall else ():
                if mark[3] < 0.65 * letter:
                    nearest = min(texts, key=lambda text: abs(text["mid"] - mark[5]))
                    if abs(nearest["mid"] - mark[5]) < 1.2 * letter:
                        nearest["marks"].append(mark)
            for text in texts:
                text["x0"], text["x1"] = min(m[0] for m in text["marks"]), max(m[0] + m[2] for m in text["marks"])
                text["y0"], text["y1"] = min(m[1] for m in text["marks"]), max(m[1] + m[3] for m in text["marks"])
                gaps = sorted(text["marks"])
                text["first"] = next((b[0] for a, b in zip(gaps, gaps[1:])
                                      if b[0] - a[0] - a[2] > 0.45 * letter), text["x1"]) - text["x0"]
                lines.setdefault(number, []).append(text)
        # The same line of text across the cells.
        levels = []
        for number, texts in lines.items():
            for text in texts:
                half = (text["y1"] - text["y0"]) / 2
                shift = text["level"] - text["mid"]
                level = next((level for level in levels if abs(level["mid"] - text["level"]) < 0.7 * letter or (
                    # A small index hangs lower than its line, and still beside it.
                    min(level["bottom"], text["y1"] + shift) - max(level["top"], text["y0"] + shift)
                    > min(half, (level["bottom"] - level["top"]) / 2))), None)
                if level is None:
                    levels.append(level := {"mid": text["level"], "top": text["y0"] + shift, "bottom": text["y1"] + shift, "texts": {}})
                level["texts"].setdefault(number, []).append(text)
        levels.sort(key=lambda level: level["mid"])
        # No cell with a second line, and all of them close together: one row on a bent page.
        if not unseen and len(levels) > 1 and levels[-1]["mid"] - levels[0]["mid"] < 2 * letter and all(len(texts) == 1 for texts in lines.values()):
            levels = [{"mid": statistics.median(level["mid"] for level in levels),
                       "texts": {number: texts for level in levels for number, texts in level["texts"].items()}}]
        # A line starts a new row unless all of it only wraps the line above.
        entries = []
        inner = [line for line in short if start < line[0] + line[1] * (line[2] + line[3]) / 2 < end]
        split = len(levels) > 2 or bands <= 2 or bool(inner)
        for i, level in enumerate(levels):
            wraps = i > 0 and all(
                number in levels[i - 1]["texts"]
                and levels[i - 1]["texts"][number][-1]["x1"] + 0.5 * letter + texts[0]["first"] > cells[number]["x1"] - 0.8 * letter
                for number, texts in level["texts"].items())
            # Heads wrap over a few lines. So many, all alike, are rows of narrow cells.
            wraps = wraps and not (len(levels) > 5 and len(level["texts"]) >= 3)
            if unseen and wraps:
                # Without rules only a line that leaves the first column empty can be a wrapped one.
                wraps = 0 not in level["texts"] and len(level["texts"]) == 1 and all(
                    levels[i - 1]["texts"][number][-1]["x1"] - levels[i - 1]["texts"][number][-1]["x0"] > 8 * letter
                    for number in level["texts"])
            if entries and (wraps or not split):
                entries[-1].append((level, wraps))
            else:
                entries.append([(level, False)])
        above = grid[-1] if grid else []
        single = len(entries) <= 1

        def underlined(i, cell):
            """Whether a short rule runs between this row and the next, under this cell."""
            return 0 <= i < len(entries) - 1 and any(
                entries[i][-1][0]["mid"] < line[0] + line[1] * middle_x < entries[i + 1][0][0]["mid"]
                and min(line[3], cell["x1"]) - max(line[2], cell["x0"]) > 0.6 * (cell["x1"] - cell["x0"]) for line in inner)
        for i, entry in enumerate(entries or [[]]):
            grid.append([{
                "span": cell["span"], "column": cell["column"], "x0": cell["x0"], "x1": cell["x1"],
                "lines": [(text, wraps) for level, wraps in entry for text in level["texts"].get(number, ())],
                "top": i == 0 and drawn(ys[band], cell["x0"], cell["x1"]) > 0.6 or underlined(i - 1, cell),
                "bottom": i == max(0, len(entries) - 1) and drawn(ys[band + 1], cell["x0"], cell["x1"]) > 0.6 or underlined(i, cell),
                "left": drawn(xs[cell["column"]], start, end) > 0.6,
                "right": drawn(xs[cell["column"] + cell["span"]], start, end) > 0.6,
                "merged": False,
            } for number, cell in enumerate(cells)])
        # Where the rule above stops short of a cell, it goes on from the one above.
        gaps = [drawn(ys[band], cell["x0"], cell["x1"]) < 0.2 for cell in cells]
        if band and single and above_single and not all(gaps):
            for cell, gap in zip(grid[-1], gaps):
                upper = next((other for other in above if (other["column"], other["span"]) == (cell["column"], cell["span"])), None)
                if gap and upper:
                    cell["merged"] = True
                    first = upper.get("first", upper)
                    cell["first"] = first
                    first["lines"] += cell["lines"]
                    cell["lines"] = []
        above_single = single
    cells = [cell for row in grid for cell in row if not cell["merged"]]
    filled = [cell for cell in cells if cell["lines"]]
    if len(grid) < 2 or len(filled) < 0.4 * len(cells) or len({cell["column"] for cell in filled}) < 2:
        return None
    return {"box": (left, top, right, bottom), "rows": grid,
            "columns": [at(b, middle_y) - at(a, middle_y) for a, b in zip(xs, xs[1:])], "letter": letter}


def upright_stem(piece):
    """Whether a glyph is one straight stroke between its ends: a 1, and not an f, a 7 or a 3."""
    tall = len(piece)
    middles, sides = [], []
    for row in piece[round(0.3 * tall):round(0.8 * tall)]:
        places = np.flatnonzero(row)
        if not len(places) or places[-1] - places[0] >= max(len(places) + 1, 0.4 * tall):
            return False
        middles.append((places[0] + places[-1]) / 2)
        sides.append(places[-1])
    # The flag of a 1 points to the left, the hook of an f to the right.
    if not sides or np.flatnonzero(piece[:max(1, round(0.3 * tall))].any(axis=0))[-1] > statistics.median(sides) + max(2, 0.1 * tall):
        return False
    return max(middles) - min(middles) <= max(1.5, 0.09 * tall)


def is_tick(piece):
    """Whether a glyph is a tick: a short arm down, and a long one up to the right."""
    tall, wide = piece.shape
    if not 0.6 < wide / tall < 1.7 or not piece.any(axis=0).all() or piece.mean() > 0.5:
        return False
    low = tall - 1 - piece[::-1].argmax(axis=0)
    foot = int(low.argmax())
    high = piece.argmax(axis=0)
    return (0.12 * wide < foot < 0.55 * wide and high[:max(1, foot // 2)].min() > 0.3 * tall
            and low[-1] < 0.4 * tall and high[foot:].argmin() > 0.6 * (wide - foot - 1)
            and cv2.connectedComponents(1 - cv2.copyMakeBorder(piece, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), connectivity=4)[0] == 2)


def digit_shapes(line, bare, letter):
    """The line of a cell as zeros, ones and dashes when its glyphs are nothing else, or None.
    In truth tables they stand alone, and Tesseract reads 'ol', 'Il' or a bullet. A box
    printed in their place stays one. A tick is a tick."""
    glyphs = sorted(mark for mark in line["marks"] if mark[2] * mark[3] > 0.05 * letter ** 2 or mark[2] > 0.3 * letter)
    if len(glyphs) == 1 and min(glyphs[0][2:4]) > 0.6 * letter:
        x, y, wide, tall, *_ = glyphs[0]
        if is_tick((bare[y:y + tall, x:x + wide] < 170).astype(np.uint8)):
            return "✓"
    digits, before = "", None
    # Digits set apart are all set apart.
    air = [b[0] - a[0] - a[2] for a, b in zip(glyphs, glyphs[1:])]
    apart = (0.4 if air and max(air) > 0.7 * letter else 0.7) * letter
    for x, y, wide, tall, *_ in glyphs:
        if tall < 0.35 * letter and 0.25 * letter < wide < letter:
            digits += " " * (before is not None and x - before > apart) + "-"
            before = x + wide
            continue
        if not 1.1 * letter <= tall <= 1.75 * letter or wide > 1.2 * letter:
            return None
        piece = cv2.copyMakeBorder((bare[y:y + tall, x:x + wide] < 170).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        holes = cv2.connectedComponentsWithStats(1 - piece, connectivity=4)[2][2:]
        hole = max(holes.tolist(), key=lambda hole: hole[4], default=None)
        if hole and hole[3] >= 0.55 * tall and hole[2] >= 0.25 * wide and 0.4 <= wide / tall <= 0.85:
            # A box is what a printer puts for a sign it does not have.
            digit = "□" if piece.sum() + hole[4] > 0.9 * wide * tall else "0"
        elif not hole and wide <= 0.6 * tall and upright_stem(piece[1:-1, 1:-1]):
            digit = "1"
        else:
            return None
        digits += " " * (before is not None and x - before > apart) + digit
        before = x + wide
    return digits or None


def mend_digits(lines, shapes):
    """Below its title a column of zeros and ones has no room for a J or a 185, if the shape says 1."""
    body = [line["text"] for line in lines[1:]]
    if sum(text in ("0", "1", "□") for text in body) < max(3, 0.6 * len(body)):
        return
    for line, shape in zip(lines[1:], shapes[1:]):
        if shape in ("0", "1") and line["text"] and not re.fullmatch("[2-9□]|" + shape, line["text"]):
            line["text"], line["doubt"] = shape, True


def mend_ticks(lines):
    """Where ticks stand one below the other, a 'v' as big as they are is one, too."""
    ticks = [line for line in lines if line["text"] == "✓"]
    if len(ticks) < 2:
        return
    size = [statistics.median(line[b] - line[a] for line in ticks) for a, b in (("x0", "x1"), ("y0", "y1"))]
    for line in lines:
        if len(re.sub(r"\s", "", line["text"])) <= 2 and all(0.7 * known < line[b] - line[a] < 1.4 * known
                                                             for known, (a, b) in zip(size, (("x0", "x1"), ("y0", "y1")))):
            line["text"], line["doubt"] = "✓", False


def mend_counting(lines, formulas, rows, columns):
    """A column that counts m_0, m_1, m_2: 'ms' between m_4 and m_6 is m_5."""
    if not isinstance(formulas, list) or len(lines) < 5:
        return

    def written(text):
        mark = FORMULA_MARKS.fullmatch(text)
        text = formulas[ord(text) - FORMULA_MARK][2] if mark else text
        return re.sub(r"\\(?:math|bold)[a-z]*|[\s{}_.,]", "", text)

    texts = [written(line["text"]) for line in lines]
    counted = [re.fullmatch(r"([A-Za-z])(\d{1,3})", text) for text in texts]
    names = [match[1] for match in counted if match]
    if len(names) < 4:
        return
    name = statistics.mode(names)
    first = [int(match[2]) - place for place, match in enumerate(counted) if match and match[1] == name]
    start = statistics.mode(first)
    if first.count(start) < max(4, 0.4 * len(lines)):
        return
    for place, (line, text) in enumerate(zip(lines, texts)):
        number = str(start + place)
        if start + place < 0 or text[:1].lower() != name.lower() or len(text) > len(number) + 2 or re.fullmatch(
                rf"{name}{number}", text) and FORMULA_MARKS.fullmatch(line["text"]):
            continue
        looks = text[1:].translate(str.maketrans("OoDIliJtSsgqZz", "00011111559922"))
        # Another number is another number, but for one that has its own place in the column.
        if looks != number and text[1:].isdigit() and not start <= int(text[1:]) < start + len(lines):
            continue
        formulas.append(((line["x0"] / columns, line["y0"] / rows, line["x1"] / columns, line["y1"] / rows), False,
                         f"{name} _ {{ {number} }}", 1.0 if looks == number else 0.5))
        line["text"], line["doubt"] = chr(FORMULA_MARK + len(formulas) - 1), False


def read_cells(tables, bare, letter, words, formulas, args, dpi):
    """Read every line of every cell by itself: without its rules and neighbors
    Tesseract makes fewer mistakes, and it no longer skips lone letters."""

    def spelled(text):
        """The formulas in it as plain letters, commands and all."""
        def letters(mark):
            number = ord(mark.group()) - FORMULA_MARK
            latex = formulas[number][2] if number < len(formulas) else ""
            return re.sub(r"\\(?:math|text)[a-z]*|\\[a-z]*style|\\(?:rm|bf|it|sf|tt)\b|[\s{}~]", "", latex).lstrip("_^")
        return FORMULA_MARKS.sub(letters, text)

    def bald(text):
        return "".join(ch for ch in unicodedata.normalize("NFD", text.replace("ı", "i")) if not unicodedata.combining(ch))

    rows, columns = bare.shape
    lines = [line for table in tables for row in table["rows"] for cell in row for line, _ in cell["lines"]]
    pad = max(2, round(0.4 * letter))
    patches = [(max(0, line["x0"] - pad), max(0, line["y0"] - pad), min(columns, line["x1"] + pad), min(rows, line["y1"] + pad))
               for line in lines]
    again = [[] for _ in lines]
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        for i, text, *_, confidence in read_patches(patches, bare, letter, args, dpi, directory, zoom=2):
            again[i].append((text, confidence))
    # What the whole page gave, each word to the line nearest to it.
    before = [[] for _ in lines]
    for word in words:
        x, y = (word[1] + word[3] / 2) * columns, (word[2] + word[4] / 2) * rows
        # One that reaches into the next cell is several of them run together.
        near = [(abs((y0 + y1) / 2 - y), i) for i, (x0, y0, x1, y1) in enumerate(patches) if x0 <= x <= x1 and y0 <= y <= y1
                and min(x1, (word[1] + word[3]) * columns) - max(x0, word[1] * columns) > 0.7 * word[3] * columns]
        if near:
            before[min(near)[1]].append(word)
    shapes = [digit_shapes(line, bare, letter) for line in lines]
    binary = sum(map(bool, shapes)) >= 6
    for line, reading, known, digits in zip(lines, again, before, shapes):
        known = " ".join(word[0] for word in sorted(known, key=lambda word: word[1]))
        plain = spelled(known)
        text = " ".join(text for text, _ in reading)
        sure = min((confidence for _, confidence in reading), default=0)
        letters = sum(ch.isalpha() for ch in plain)
        if len(plain.split()) > len(text.split()) and len(plain.replace(" ", "")) == len(text.replace(" ", "")):
            text = plain  # 'pveq' was 'p ve q'
        if FORMULA_MARKS.search(known) and re.search(r"[^\w\s.,()-]|[A-Za-z]\(", plain):
            line["text"] = known  # a formula worth the name
        elif bald(plain) == bald(text):
            line["text"] = max(plain, text, key=lambda text: len(unicodedata.normalize("NFD", text)) + text.count("ı"))
        elif letters >= 6 and letters >= 0.6 * len(plain) and len(plain) >= 0.7 * len(text):
            line["text"] = plain  # words read well among other words; numbers do better alone
        elif sure >= 75 or (sure >= 30 and not plain):
            line["text"] = text
        else:
            line["text"] = plain
        line["doubt"] = bool(line["text"]) and bald(plain) != bald(text) and sure < 85 and not FORMULA_MARKS.search(line["text"])
        if digits and binary and not re.search("[2-9]|^[^\\W\\dDIOQilo_]$", line["text"]) and line["text"].replace(" ", "") != digits.replace(" ", ""):
            line["text"], line["doubt"] = digits, "□" in digits
        elif binary and line["text"] in ("ı", "l", "I"):
            line["text"], line["doubt"] = "1", True
        # Alone in its cell, a Y looks like a yen to Tesseract.
        line["text"] = {"¥": "Y", "|": "1"}.get(line["text"], line["text"])
    seen = {id(line): digits for line, digits in zip(lines, shapes)}
    for table in tables:
        for column in range(len(table["columns"])):
            alone = [cell["lines"][0][0] for row in table["rows"] for cell in row
                     if cell["column"] == column and cell["span"] == 1 and len(cell["lines"]) == 1]
            mend_digits(alone, [seen[id(line)] for line in alone])
            mend_ticks(alone)
            mend_counting(alone, formulas, rows, columns)
        # A row of smudges.
        table["rows"] = [row for i, row in enumerate(table["rows"])
                         if any(cell["merged"] or cell["top"] or cell["bottom"] or any(line["text"] for line, _ in cell["lines"])
                                for cell in row)]


# ---------------------------------------------------------------------------
# The gaps of an exam paper: 'The planet ——— 58% of its species', and answers
# such as 'has lost / loses'. Tesseract throws the long dashes away as rules and
# reads the lone slashes as f, l or nothing; the finder of formulas takes them
# for an ı. So they are found by their shape, taken off the page before anybody
# reads it, and put back between the words.

BLANK = "———"


def gap_signs(rgb, rule=None):
    """The blanks and lone slashes in the text: ([(box of a blank, the full stop or comma right
    behind it)], [box of a slash], [what to paint over]), boxes in page fractions. Nothing on
    pages with fewer than three of a kind. `rule` is what parts the page into columns."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    letter = letter_height(gray)
    if not letter:
        return [], [], []
    scale = min(1.0, 24 / letter)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    ink = (without_back_side(even_ink(small, letter), letter) < 128).astype(np.uint8)
    rows, columns = ink.shape
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    left, top, wide, tall, area = (stats[:, i].astype(float) for i in range(5))
    right, bottom = left + wide, top + tall
    letters = (tall > 0.6 * letter) & (tall < 2.4 * letter) & (wide < 6 * letter) & (wide > 0.1 * letter)
    letters[0] = False
    column = np.zeros(len(left), int)
    if rule:
        middles = (top + bottom) / 2 / rows
        column = np.where((middles > rule[0]) & (middles < rule[1]), 1 + ((left + right) / 2 / columns > column_edge(rule, middles)), 0)

    def shape(number):
        """How far the ink strays from a straight line, and the lean of that line."""
        x, y, w, h = stats[number, :4]
        ys, xs = np.nonzero(labels[y:y + h, x:x + w] == number)
        if w > h:
            xs, ys = ys, xs
        lean, start = np.polyfit(ys, xs, 1)
        return float(np.percentile(np.abs(xs - start - lean * ys), 95)), float(lean)

    def row(number, reach, count=False):
        """How far the nearest letters level with a mark are from it: (on its left, on its right), None beyond `reach`."""
        middle = (top[number] + bottom[number]) / 2
        level = letters & (top + 0.15 * tall < middle) & (bottom + 0.35 * letter > middle)
        level &= column == column[number]
        level[number] = False
        before = np.flatnonzero(level & (right < left[number] + 0.3 * letter) & (right > left[number] - reach))
        after = np.flatnonzero(level & (left > right[number] - 0.3 * letter) & (left < right[number] + reach))
        if count:
            return len(before) + len(after)
        return left[number] - right[before].max() if len(before) else None, left[after].min() - right[number] if len(after) else None

    slashes = []
    for number in np.flatnonzero(letters & (tall > 0.8 * letter) & (wide > 0.2 * tall) & (wide < 0.45 * tall)):
        stray, lean = shape(number)
        if stray > 0.1 * letter or not -0.7 < lean < -0.15:
            continue
        before, after = row(number, 1.6 * letter)
        # 'and/or' and 1/2 are read well enough.
        if before is not None and after is not None and min(before, after) > (0.3 if tall[number] > 1.05 * letter else 0.2) * letter:
            slashes.append(number)
    dashes = []
    for number in np.flatnonzero((wide > 1.1 * letter) & (wide < 9 * letter) & (area < 0.3 * letter * wide) & (area > 0.03 * letter * wide)):
        stray, lean = shape(number)
        if number == 0 or stray > 0.15 * letter or abs(lean) > 0.15:
            continue
        # A bar in a fraction, or a line under a word.
        near = letters & (left < right[number]) & (right > left[number]) & (
            (np.abs(top[number] - bottom) < 0.45 * letter) | (np.abs(top - bottom[number]) < 0.8 * letter))
        near |= letters & (left < right[number] - 0.2 * letter) & (right > left[number] + 0.2 * letter) & (top < bottom[number]) & (bottom > top[number])
        if not near.any():
            dashes.append(number)
    long = [number for number in dashes if wide[number] > 2.2 * letter]
    blanks, alone, gone = [], [], []
    if len(long) >= 3:
        usual = float(np.median(wide[long]))
        halves = [number for number in dashes if wide[number] < 0.72 * usual]
        for number in dashes:
            before, after = row(number, 5 * letter)
            if number in halves or wide[number] >= 2 * usual:
                continue
            if before is not None or after is not None:
                # Beside a word, not among the grain of a wooden desk.
                if row(number, 12 * letter, True) >= 3:
                    blanks.append(number)
            else:
                alone.append(number)
        # A blank at the end of a line may be broken in two: '... of animals — | — most on'.
        for number in halves:
            before, after = row(number, 2.5 * letter)
            if before is None or after is not None:
                continue
            rest = [other for other in halves if other != number and column[other] == column[number] and 0.8 * letter < top[other] - top[number] < 3.5 * letter
                    and right[other] < left[number] and left[number] - left[other] < 40 * letter
                    and row(other, 2.5 * letter)[0] is None and row(other, 2.5 * letter)[1] is not None]
            if rest:
                blanks.append(number)
                gone.append(max(rest, key=lambda other: left[other]))
            elif wide[number] > 0.45 * usual:
                # Farther from the lens, or cut short by the end of the line.
                blanks.append(number)
    blanks, gone = (blanks, gone) if len(blanks) >= 3 else ([], [])
    # On a page with others, one may stand alone on the last line of its sentence.
    for number in alone if blanks else ():
        over = letters & (left < right[number] + letter) & (right > left[number])
        if (over & (bottom < top[number]) & (bottom > top[number] - 2.2 * letter)).sum() >= 3 and not (
                over & (top > bottom[number]) & (top < bottom[number] + 1.2 * letter)).any():
            blanks.append(number)
    # Smaller ones, farther from the lens, only among others.
    slashes = slashes if sum(tall[number] > 1.05 * letter for number in slashes) >= 3 else []

    def box(number):
        return left[number] / columns, top[number] / rows, right[number] / columns, bottom[number] / rows

    def stop(number):
        middle = (top[number] + bottom[number]) / 2
        near = np.flatnonzero((left > right[number]) & (left < right[number] + letter) & (np.maximum(wide, tall) < 0.6 * letter) & (np.maximum(wide, tall) > 0.12 * letter)
                              & (top > middle) & (bottom < middle + 1.2 * letter))
        return "" if len(near) != 1 else "," if tall[near[0]] > 1.45 * wide[near[0]] else "."

    return [(box(number), stop(number)) for number in blanks], [box(number) for number in slashes], [box(number) for number in [*blanks, *slashes, *gone]]


def without_boxes_of_ink(rgb, boxes, letter):
    """The page with bare paper in place of these thin marks. `letter` is the letter height in pixels."""
    if not boxes:
        return rgb
    rows, columns = rgb.shape[:2]
    clean = rgb.copy()
    air = max(2, round(0.12 * letter))
    around = max(3, round(0.35 * letter))
    for x0, y0, x1, y1 in boxes:
        x0, y0, x1, y1 = max(0, int(x0 * columns) - air), max(0, int(y0 * rows) - air), math.ceil(x1 * columns) + air, math.ceil(y1 * rows) + air
        frame = rgb[max(0, y0 - around):y1 + around, max(0, x0 - around):x1 + around].reshape(-1, 3)
        clean[y0:y1, x0:x1] = np.percentile(frame, 80, axis=0)
    return clean


def with_gap_signs(words, blanks, slashes, letter, rule=None):
    """Put the blanks and slashes back between the words. `letter` is the size of one in page fractions."""
    words = list(words)

    def side(x, y):
        return 1 if not rule or not rule[0] < y < rule[1] else 2 + (x > column_edge(rule, y))

    def level(x0, y0, x1, y1):
        middle, here = (y0 + y1) / 2, side((x0 + x1) / 2, (y0 + y1) / 2)
        found = [i for i, (_, x, y, width, height, _) in enumerate(words) if y - 0.4 * letter[1] < middle < y + height + 0.4 * letter[1]
                 and abs(y + height / 2 - middle) < 1.1 * letter[1] and side(x + width / 2, y + height / 2) == here]
        return found, middle, here

    for x0, y0, x1, y1 in slashes:
        beside, *_ = level(x0, y0, x1, y1)
        before = [i for i in beside if words[i][1] + words[i][3] / 2 < x0]
        if before:
            place = max(before, key=lambda i: words[i][1])
            text, x, y, width, height, line = words[place]
            words[place] = f"{text} /", x, y, max(width, x1 - x), height, line
    for number, ((x0, y0, x1, y1), stop) in enumerate(sorted(blanks, key=lambda blank: blank[0][1])):
        beside, middle, here = level(x0, y0, x1, y1)
        # Whatever was made of the dash itself.
        for i in [i for i in beside if not re.search(r"\w", words[i][0]) and words[i][1] < x1 - 0.3 * letter[0] and words[i][1] + words[i][3] > x0 + 0.3 * letter[0]]:
            words[i] = ("", *words[i][1:])
            beside.remove(i)
        text = BLANK
        after = min((i for i in beside if words[i][1] > (x0 + x1) / 2), key=lambda i: words[i][1], default=None)
        gone = None
        if after is not None and re.fullmatch(r"[.,;:?!]", words[after][0]) and words[after][1] - x1 < letter[0]:
            text += words[after][0]
            gone = after
        else:
            text += stop
        if beside:
            near = min(beside, key=lambda i: max(x0 - words[i][1] - words[i][3], words[i][1] - x1))
            _, _, top, _, height, line = words[near]
            place = max((i for i in beside if words[i][5] == line and words[i][1] < x0), default=None)
            place = near if place is None else place + 1
        else:
            top, height, line = middle - letter[1] / 2, letter[1], ("blank", str(number), "0", "0")
            above = [i for i, word in enumerate(words) if word[2] + word[4] / 2 < middle and side(word[1] + word[3] / 2, word[2] + word[4] / 2) == here]
            place = 1 + max(above, key=lambda i: (round(words[i][2] / letter[1]), i)) if above else 0
            while 0 < place < len(words) and words[place][5] == words[place - 1][5]:
                place += 1
        if gone is not None:
            words[gone] = ("", *words[gone][1:])
        words.insert(place, (text, x0, top, x1 - x0, height, line))
    return [word for word in words if word[0]]


def off_page(rgb, dark=0.25):
    """What is not the page: a hand, the desk, the dark behind the book. A map of the photo,
    at most 500 pixels long. All of it comes in from the rim. `dark` is a share of the
    light on the paper."""
    scale = min(1.0, 500 / max(rgb.shape[:2]))
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    lab = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2LAB), 7).astype(np.float32)
    # Skin sends back much more red than green, in the light and in the shade.
    linear = ((cv2.medianBlur(small, 7) / 255 + 0.055) / 1.055) ** 2.4 + 0.004
    warmth = np.log(linear[..., 0] / linear[..., 1]).astype(np.float32)
    light = lab[..., 0]
    paper = np.median(lab[light >= np.median(light)], axis=0)
    warmth -= np.median(warmth[light >= np.median(light)])
    strange = (np.hypot(lab[..., 1] - paper[1], lab[..., 2] - paper[2]) > 14) | (light < dark * paper[0]) | (warmth > 0.2)
    strange = cv2.morphologyEx(strange.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(strange, 8)
    left, top, wide, tall, area = stats.T
    rim = (left == 0) | (top == 0) | (left + wide == strange.shape[1]) | (top + tall == strange.shape[0])
    rim &= area > 0.002 * strange.size
    rim[0] = False
    for number in np.flatnonzero(rim):
        # A hand ends at once. Where one lamp takes over from another, the page only
        # changes its color little by little.
        piece = (labels == number).astype(np.uint8)
        within = (piece > 0) & (cv2.erode(piece, np.ones((13, 13), np.uint8)) == 0) & (cv2.erode(piece, np.ones((5, 5), np.uint8)) > 0)
        beyond = (cv2.dilate(piece, np.ones((13, 13), np.uint8)) > 0) & (cv2.dilate(piece, np.ones((5, 5), np.uint8)) == 0)
        if within.any() and beyond.any() and np.linalg.norm(np.median(lab[within], axis=0) - np.median(lab[beyond], axis=0)) < 14 \
                and np.median(warmth[within]) - np.median(warmth[beyond]) < 0.15:
            rim[number] = False
    return cv2.dilate(rim[labels].astype(np.uint8), np.ones((5, 5), np.uint8))


def share_in(chart, box):
    """How much of a box, in page fractions, the map covers."""
    rows, columns = chart.shape
    x0, y0, x1, y1 = box
    part = chart[max(0, int(y0 * rows)):max(1, math.ceil(y1 * rows)), max(0, int(x0 * columns)):max(1, math.ceil(x1 * columns))]
    return float(part.mean()) if part.size else 0.0


def line_runs(words, boxes, letter):
    """The words of each line as runs of [(box, text)], cut where the line has a wide gap."""
    lines = {}
    for word, box in zip(words, boxes):
        lines.setdefault(word[5], []).append((box, word[0]))
    for line in lines.values():
        line.sort()
        runs = [[line[0]]]
        for item in line[1:]:
            if item[0][0] - runs[-1][-1][0][2] > 2 * letter:
                runs.append([])
            runs[-1].append(item)
        yield runs


def captioned_drawings(view, words, formulas=(), tables=(), codes=(), beyond=None):
    """What stands between the text and the 'Figure 8.2.' under it is one drawing, however
    many pieces it has: boxes in page fractions. A table with that title stays a table.
    Nothing in it comes from `beyond` the fold, a mask of the page."""
    small, clean, letter, _ = view
    rows, columns = clean.shape
    boxes = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows) for _, x, y, w, h, _ in words]
    texts, captions, short, unsure = [], [], [], []
    for run in (run for runs in line_runs(words, boxes, letter) for run in runs):
        around = [pick(box[i] for box, _ in run) for i, pick in enumerate((min, min, max, max))]
        if len(run) > 1 and FIGURE_CAPTION.fullmatch(run[0][1]) and not TABLE_CAPTION.match(run[0][1]) and re.fullmatch(r"\d+([.-]\d+)*[a-z]?[.,:)]", run[1][1]):
            captions.append(around)
            if run[1][1].endswith(","):
                unsure.append(around)
            texts.append(around)
        elif len(run) > 3 and around[2] - around[0] > 12 * letter and sum(len(re.sub(r"[\W\d_]", "", text)) > 2 for _, text in run) >= 0.4 * len(run):
            texts.append(around)
        elif sum(len(re.sub(r"[\W\d_]", "", text)) > 2 for _, text in run) >= 0.5 * len(run):
            short.append(around)
    # Text starts at the margin or fills the page; what is written in a drawing does neither.
    wide = sorted(box[2] - box[0] for box in texts)[-max(1, len(texts) // 4)] if texts else 0
    margin = statistics.median([box[0] for box in texts if box[2] - box[0] > 0.8 * wide]) if texts else 0
    texts = [box for box in texts if box in captions or box[2] - box[0] > 0.8 * wide or abs(box[0] - margin) < 5 * letter
             or sum(abs(box[0] - other[0]) < letter for other in texts) > 3]
    # 'Figure 8.5, which ...' is a sentence, unless it stands in the middle of the page.
    captions = [box for box in captions if box not in unsure or box[0] - margin > 8 * letter]
    full = (columns, rows) * 2
    texts += [[side * size for side, size in zip(box, full)] for box in [block["box"] for block in codes]
              + [box for box, alone, *_ in formulas if alone and box[2] - box[0] > 0.4]]
    if not captions:
        return []
    # The last line of a paragraph may be a word or two.
    texts += [box for box in short if any(other not in captions and abs(box[0] - other[0]) < 2 * letter and -letter < box[1] - other[3] < letter for other in texts)]
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    window = max(3, round(30 * letter / 4)) | 1
    paper = cv2.morphologyEx(cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.MORPH_CLOSE, np.ones((window, window), np.uint8))
    paper = cv2.resize(cv2.blur(paper, (9, 9)), (columns, rows), interpolation=cv2.INTER_LINEAR)
    ink = ((clean < 170) | (gray < 0.55 * paper)).astype(np.uint8)
    if beyond is not None and beyond.any():
        # The shade beside the fold goes with it.
        wide = np.ones((1, 2 * round(letter) + 1), np.uint8)
        gone = cv2.dilate(cv2.resize(beyond.astype(np.uint8), (columns, rows), interpolation=cv2.INTER_NEAREST), wide)
        ink[gone > 0] = 0
        # What is left of it hangs on the cut.
        count, labels = cv2.connectedComponents(ink, None, 8)
        rim = labels[(cv2.dilate(gone, np.ones((1, 5), np.uint8)) > 0) & (ink > 0)]
        shade = np.bincount(rim, minlength=count) > 2 * letter
        ink[shade[labels]] = 0
    found = []
    for x0, y0, x1, y1 in captions:
        above = [box for box in texts if box[3] < y0 + 0.5 * letter and box[1] < y0 - 0.5 * letter and box[0] < x1 and box[2] > x0]
        top = max((box[3] for box in above), default=0) + 0.4 * letter
        level = [box for box in texts if box[1] < y0 - letter and box[3] > top + letter]
        left = max((box[2] for box in level if box[2] <= x0), default=0) + letter
        right = min((box[0] for box in level if box[0] >= x1), default=columns) - letter
        for a, b, c, d in captions:
            # Two drawings side by side, each with a title of its own.
            if abs(b - y0) < 2 * letter and (a, b, c, d) != (x0, y0, x1, y1):
                left, right = (max(left, (c + x0) / 2), right) if c < x0 else (left, min(right, (x1 + a) / 2))
        # Where the text of the page stands; beside it is the desk or another page.
        width = [box for box in texts if box[2] - box[0] > 20 * letter]
        if width:
            left, right = max(left, min(box[0] for box in width) - 4 * letter), min(right, max(box[2] for box in width) + 4 * letter)
        left, right, top, bottom = (int(side) for side in (left, right, top, y0 - 0.3 * letter))
        if bottom - top < 4 * letter or right - left < 8 * letter:
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats(ink[top:bottom, left:right], 8)
        parts = [(x, y, x + wide, y + tall, area) for x, y, wide, tall, area in stats[1:].tolist() if area > 0.1 * letter * letter]
        # The shade of the fold, from top to bottom.
        parts = [part for part in parts if not (part[3] - part[1] > max(0.7 * (bottom - top), 3 * (part[2] - part[0])) and part[4] > 0.5 * (part[2] - part[0]) * (part[3] - part[1])
                                                and min(part[0], right - left - part[2]) < 3 * letter)]
        # What hangs in from the text above or from beside the page is not of it.
        parts = [part for part in parts if not (part[1] == 0 and part[3] < 1.5 * letter)
                 and not ((part[0] == 0 or part[2] == right - left) and part[2] - part[0] < 2 * letter)]
        if not above:
            # At the top of the page: its running head, down to the rule under it.
            rules = [part for part in parts if part[2] - part[0] > 0.5 * (right - left) and part[3] - part[1] < 0.14 * (part[2] - part[0])
                     and part[4] < 0.4 * letter * (part[2] - part[0]) and top + part[3] < 0.16 * rows]
            for rule in rules:
                parts = [part for part in parts if part is not rule and (part[1] + part[3]) / 2 > rule[3]]
        large = [part for part in parts if max(part[2] - part[0], part[3] - part[1]) > 4 * letter and min(part[2] - part[0], part[3] - part[1]) > letter]
        if not large:
            continue
        # Dust lies further away than the labels do.
        mass = np.zeros((bottom - top, right - left), np.uint8)
        for a, b, c, d, _ in parts:
            cv2.rectangle(mass, (a, b), (c, d), 1, -1)
        near = cv2.connectedComponents(cv2.dilate(mass, np.ones((round(5 * letter) | 1,) * 2, np.uint8)))[1]
        main = {near[(part[1] + part[3]) // 2, (part[0] + part[2]) // 2] for part in large}
        parts = [part for part in parts if near[(part[1] + part[3]) // 2, (part[0] + part[2]) // 2] in main]
        box = [left + min(part[0] for part in parts), top + min(part[1] for part in parts), left + max(part[2] for part in parts), top + max(part[3] for part in parts)]
        if box[3] - box[1] < 4 * letter or box[2] - box[0] < 8 * letter:
            continue
        inside = [table for table in tables if share_within([side * size for side, size in zip(table["box"], full)], box) > 0.5]
        cells = [cell for table in inside for row in table["rows"] for cell in row]
        area = sum((table["box"][2] - table["box"][0]) * columns * (table["box"][3] - table["box"][1]) * rows for table in inside)
        beside = [part for part in parts if not any(share_within((left + part[0], top + part[1], left + part[2], top + part[3]), [
            side * size for side, size in zip(table["box"], full)]) > 0.5 for table in inside)]
        if len(beside) < 0.1 * len(parts) and area > 0.6 * (box[2] - box[0]) * (box[3] - box[1]) and sum(bool(cell["lines"]) for cell in cells) >= 0.6 * len(cells):
            continue
        found.append([side / size for side, size in zip(box, full)])
    return found


def share_within(box, other):
    """How much of a box lies in the other one."""
    wide, tall = (max(0, min(box[i + 2], other[i + 2]) - max(box[i], other[i])) for i in (0, 1))
    return wide * tall / max(1e-9, (box[2] - box[0]) * (box[3] - box[1]))


def find_figures(view, rgb, words, formulas=(), tables=(), drawings=(), frames=(), titled=()):
    """Drawings and photographs on a page: (box in page fractions, picture file, labels).

    Whatever is too big to be a letter and is neither a rule nor a table starts a
    figure; the marks and short labels close to it belong to it as well. `drawings` are
    boxes known to be figures, `titled` those with their title under them, which may be as
    dark as the desk; `frames` lines that only stand around things.
    """
    small, clean, letter, scale = view
    rows, columns = small.shape[:2]
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)

    # Photographs: patches much darker than the paper around them, with all that is
    # not paper connected to them. Shadows and the desk reach the rim; pictures do not.
    quarter = cv2.resize(small, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    window = max(3, round(30 * letter / 4)) | 1
    paper = cv2.morphologyEx(quarter, cv2.MORPH_CLOSE, np.ones((window, window), np.uint8))
    paper = cv2.blur(paper, (9, 9))
    paper_gray = cv2.resize(cv2.cvtColor(paper, cv2.COLOR_RGB2GRAY), (columns, rows), interpolation=cv2.INTER_LINEAR)
    shade = gray / np.maximum(paper_gray, 1).astype(np.float32)
    brush = np.ones((max(3, round(1.2 * letter)),) * 2, np.uint8)
    dim = cv2.morphologyEx((shade < 0.86).astype(np.uint8), cv2.MORPH_OPEN, brush)
    dark = cv2.morphologyEx((shade < 0.55).astype(np.uint8), cv2.MORPH_OPEN, brush)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dim, 8)
    left, top, wide, tall, area = stats.T
    pictures = np.minimum(wide, tall) >= 4 * letter
    pictures &= (left > 0) & (top > 0) & (left + wide < columns) & (top + tall < rows)
    pictures &= np.bincount(labels[dark > 0], minlength=len(stats)) >= 0.05 * area
    pictures[0] = False
    photos = pictures[labels]

    ink = ((clean < 170) | photos).astype(np.uint8)
    for x0, y0, x1, y1 in frames:
        cv2.line(ink, (round(x0 * columns), round(y0 * rows)), (round(x1 * columns), round(y1 * rows)), 0, max(3, round(0.9 * letter)))
    for x0, y0, x1, y1 in [*(table["box"] for table in tables), *drawings, *titled]:
        air = round(0.5 * letter)
        ink[max(0, round(y0 * rows) - air):round(y1 * rows) + air, max(0, round(x0 * columns) - air):round(x1 * columns) + air] = 0
    boxes = [(x * columns, y * rows, (x + w) * columns, (y + h) * rows) for _, x, y, w, h, _ in words]
    # A word is a label unless it stands in a row of others: that is a sentence.
    prose = np.zeros((rows, columns), np.uint8)
    label_boxes = []
    for runs in line_runs(words, boxes, letter):
        for run in runs:
            caption = FIGURE_CAPTION.match(run[0][1]) or (run is not runs[0] and FIGURE_CAPTION.match(runs[0][0][1]))
            if len(run) > 3 or caption:
                x0, y0 = (min(box[i] for box, _ in run) for i in (0, 1))
                x1, y1 = (max(box[i] for box, _ in run) for i in (2, 3))
                cv2.rectangle(prose, (int(x0), int(y0)), (int(x1), int(y1)), 1, -1)
            else:
                # No letter is that tall: a line of the drawing, read as a dash.
                label_boxes += [box for box, _ in run if box[3] - box[1] < 3 * letter]
    covered = np.zeros((rows, columns), np.uint8)
    for (x0, y0, x1, y1), word in zip(boxes, words):
        # A drawing that Tesseract read as one huge word.
        if y1 - y0 > 5 * letter and len(word[0]) > 1:
            continue
        cv2.rectangle(covered, (int(x0) - 2, int(y0) - 2), (int(x1) + 2, int(y1) + 2), 1, -1)
    for (x0, y0, x1, y1), alone, *_ in formulas:
        if not alone:
            continue  # already among the words
        cv2.rectangle(prose, (int(x0 * columns) - 3, int(y0 * rows) - 3), (int(x1 * columns) + 3, int(y1 * rows) + 3), 1, -1)

    text_x, text_y = (np.flatnonzero(prose.any(axis=axis)) for axis in (0, 1))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    left, top, wide, tall, area = stats.T
    counted = np.maximum(area, 1)
    in_word = np.bincount(labels[covered > 0], minlength=len(stats)) / counted
    in_prose = np.bincount(labels[prose > 0], minlength=len(stats)) / counted
    big = (np.maximum(wide, tall) >= 2.5 * letter) & ((in_word < 0.6) | (tall > 3 * letter)) & (in_prose < 0.5)
    rule = (tall <= 0.6 * letter + 0.03 * wide) & (wide > 8 * letter) | (wide <= 0.6 * letter + 0.03 * tall) & (tall > 12 * letter)
    # A rule bends with its page: long, low and thin all the same.
    # Some have the title of a box hanging on them.
    rule |= (wide > 12 * letter) & (tall < 4.5 * letter) & (tall < 0.11 * wide) & (area < 0.35 * wide * tall)
    # Under a running head, across the whole page, it may drop even further.
    rule |= (wide > 25 * letter) & (tall < 0.14 * wide) & (area < 0.3 * letter * wide)
    seeds = big & ~rule
    seeds[0] = False
    loose = (area >= 3) & (in_prose < 0.3) & ~rule
    loose[0] = False
    # Near neighbors melt into one figure.
    mass = (loose[labels] & (ink > 0)).astype(np.uint8)
    for x0, y0, x1, y1 in label_boxes:
        cv2.rectangle(mass, (int(x0), int(y0)), (int(x1), int(y1)), 1, -1)
    mass[prose > 0] = 0
    reach = max(3, round(2.2 * letter)) | 1
    near = cv2.dilate(mass, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach)))
    _, groups = cv2.connectedComponents(near, connectivity=8)
    started = seeds[labels] & (mass > 0)
    found = []

    def cut_out(x0, y0, x1, y1, photo, labels_inside):
        # Air around a drawing; a photograph loses its soft edge instead.
        pad = -round(0.15 * letter) if photo else round(0.4 * letter)
        x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(columns, x1 + pad), min(rows, y1 + pad)
        crop = rgb[round(y0 / scale):round(y1 / scale), round(x0 / scale):round(x1 / scale)]
        shrink = min(1.0, FIGURE_MOST_PX / max(crop.shape[:2]))
        size = max(1, round(crop.shape[1] * shrink)), max(1, round(crop.shape[0] * shrink))
        crop = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
        if not photo:
            # Back on white paper, colors and shaded areas kept; what shows through is not.
            around = paper[y0 // 4:math.ceil(y1 / 4) + 1, x0 // 4:math.ceil(x1 / 4) + 1]
            crop = cv2.divide(crop, np.maximum(cv2.resize(around, size, interpolation=cv2.INTER_LINEAR), 1), scale=280)
        file = io.BytesIO()
        with Image.fromarray(crop) as picture:
            if photo:
                picture.save(file, "JPEG", quality=88)
            else:
                picture.quantize(32).save(file, "PNG", optimize=True)
        found.append(((x0 / columns, y0 / rows, x1 / columns, y1 / rows), file.getvalue(), labels_inside))

    strange = off_page(small, 0.4)
    # What shines through from the back of the sheet is not half as dark as the print.
    print_dark = 1 - np.percentile(shade[(covered > 0) & (ink > 0)], 5) if (covered[ink > 0] > 0).sum() > 50 * letter else 0
    drawings = [[round(side * full) for side, full in zip(box, (columns, rows) * 2)]
                for box in [*(box for box in drawings if share_in(strange, box) < 0.25), *titled]]
    for group in np.unique(groups[started]):
        inside = (groups == group) & (mass > 0)
        ys, xs = np.nonzero(inside)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        width, tall = x1 - x0, y1 - y0
        start = started & inside
        if (min(width, tall) < 4 * letter or max(width, tall) < 8 * letter
                # Fingers and shadows come in from the side; big letters are a title.
                or x0 < 0.008 * columns or x1 > 0.992 * columns or y0 < 0.005 * rows or y1 > 0.995 * rows
                or covered[start].mean() > 0.6
                or 1 - np.percentile(shade[inside], 5) < 0.5 * print_dark
                # The same with a few printed words among it.
                or 1 - np.percentile(shade[start], 5) < 0.4 * print_dark
                or share_in(strange, (x0 / columns, y0 / rows, x1 / columns, y1 / rows)) > 0.25
                # Beside the text and higher than its first line: the corner of the page.
                or len(text_x) and (x1 < text_x[0] or x0 > text_x[-1]) and y0 < text_y[0]
                # A colored strip down the side of the page, with the text next to it.
                or len(text_x) and (np.flatnonzero(start.any(axis=0))[0] > text_x[-1] and x0 < text_x[-1] - 4 * letter
                                    or np.flatnonzero(start.any(axis=0))[-1] < text_x[0] and x1 > text_x[0] + 4 * letter)
                # A frame around sentences is a definition in a box, not a drawing.
                or prose[y0:y1, x0:x1].mean() > 0.25):
            continue
        labels_inside = [i for i, (a, b, c, d) in enumerate(boxes)
                         if x0 <= (a + c) / 2 <= x1 and y0 <= (b + d) / 2 <= y1 and not
                         prose[min(rows - 1, int((b + d) / 2)), min(columns - 1, int((a + c) / 2))]]
        beside = next((box for box in drawings if min(x1, box[2]) - max(x0, box[0]) > -letter and min(y1, box[3]) - max(y0, box[1]) > -letter), None)
        if beside:
            # A piece of that drawing, if it adds no text; or of the frame around it.
            whole = [min(x0, beside[0]), min(y0, beside[1]), max(x1, beside[2]), max(y1, beside[3])]
            air = round(0.15 * width), round(0.15 * tall)
            if inside[y0 + air[1]:y1 - air[1], x0 + air[0]:x1 - air[0]].sum() > 0.1 * inside.sum() and (
                    prose[whole[1]:whole[3], whole[0]:whole[2]].sum() - prose[beside[1]:beside[3], beside[0]:beside[2]].sum() < 4 * letter ** 2
                    and not any(min(whole[2], box[2] * columns) > max(whole[0], box[0] * columns) and min(whole[3], box[3] * rows) > max(whole[1], box[1] * rows)
                                for box in (table["box"] for table in tables))):
                beside[:] = whole
            continue
        cut_out(x0, y0, x1, y1, photos[y0:y1, x0:x1].mean() > 0.5, labels_inside)
    for x0, y0, x1, y1 in drawings:
        cut_out(x0, y0, x1, y1, False, [i for i, (a, b, c, d) in enumerate(boxes) if x0 <= (a + c) / 2 <= x1 and y0 <= (b + d) / 2 <= y1])
    return found


def word_styles(rgb, view, words, tables=()):
    """For each word "", "b", "i" or "bi", from the slant and the weight of its strokes.

    Tesseract does not tell. Slanted letters stand straight once the word is sheared
    back: then its columns are sharpest. Bold ones have more ink for the same outline.
    The lines in the cells of `tables` get theirs as line["style"].
    """
    scale = min(1.0, view[3] * STYLE_LETTER_PX / view[2])
    gray = scan_image(cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
    high, wide = view[1].shape
    cells = [line for table in tables for row in table["rows"] for cell in row for line, _ in cell["lines"]]
    words = list(words) + [(line["text"], line["x0"] / wide, line["y0"] / high, (line["x1"] - line["x0"]) / wide,
                            (line["y1"] - line["y0"]) / high, ("cell", number)) for number, line in enumerate(cells)]
    rows, columns = gray.shape
    shears = np.arange(-0.10, 0.51, 0.025)
    measured = []
    for text, x, y, width, height, _ in words:
        x0, x1 = max(0, int(x * columns) - 2), min(columns, int((x + width) * columns) + 3)
        y0, y1 = max(0, int(y * rows) - 2), min(rows, int((y + height) * rows) + 3)
        piece = 255 - gray[y0:y1, x0:x1].astype(np.float32)
        if min(piece.shape) < 6 or FORMULA_MARKS.search(text):
            measured.append((0.0, 0.0, 0.0))
            continue
        piece[piece < 60] = 0
        tall = piece.shape[0]
        piece = cv2.copyMakeBorder(piece, 2, 2, tall // 2, tall // 2, cv2.BORDER_CONSTANT, value=0)
        sharp = []
        for shear in shears:
            turn = np.float32([[1, shear, -shear * piece.shape[0] / 2], [0, 1, 0]])
            profile = cv2.warpAffine(piece, turn, piece.shape[::-1]).sum(axis=0)
            sharp.append(float(np.square(np.diff(profile)).sum()))
        edges = np.hypot(cv2.Sobel(piece, cv2.CV_32F, 1, 0, scale=0.125), cv2.Sobel(piece, cv2.CV_32F, 0, 1, scale=0.125))
        steep = np.percentile(edges[edges > 4], 95) if (edges > 4).any() else 1.0
        blur = float(np.percentile(piece[piece > 0], 90) / steep) if piece.any() else 0.0
        measured.append((float(shears[int(np.argmax(sharp))]), float(piece.sum() / max(1.0, edges.sum())), blur))
    letters = [sum(ch.isalnum() for ch in word[0]) for word in words]
    whole = [i for i, count in enumerate(letters) if count >= 4 and measured[i][1]]
    if len(whole) < 20:
        return [""] * (len(words) - len(cells))
    usual = statistics.median(measured[i][1] for i in whole)
    sharpness = statistics.median(measured[i][2] for i in whole)
    slanted = [slant for slant, _, _ in measured]
    # Out of focus every stroke looks thicker, and its edge wider with it.
    heavy = [weight / max(0.7 * usual, usual + 0.35 * (blur - sharpness)) for _, weight, blur in measured]
    sure = {"b": [count >= 3 and ratio >= 1.16 for count, ratio in zip(letters, heavy)],
            # v, y and 7 lean further than italics do.
            "i": [sum(ch.isalpha() for ch in word[0]) >= 4 and 0.13 <= slant <= 0.33 for word, slant in zip(words, slanted)]}
    leaning = {"b": [ratio >= (1.1 if count >= 4 else 1.2) for count, ratio in zip(letters, heavy)],
               "i": [0.13 <= slant <= 0.33 for slant in slanted]}
    styles = [""] * len(words)
    for kind in "bi":
        marked = sure[kind]
        # Too short to tell by themselves: like the words beside them.
        for alone in (True, False):
            beside = [(i > 0 and words[i - 1][5] == word[5] and marked[i - 1],
                       i + 1 < len(words) and words[i + 1][5] == word[5] and marked[i + 1]) for i, word in enumerate(words)]
            marked = [known or (any(sides) and leaning[kind][i] if alone else all(sides) and letters[i] < 4)
                      for i, (known, sides) in enumerate(zip(marked, beside))]
        styles = [style + kind * known for style, known in zip(styles, marked)]
    for line, style in zip(cells, styles[len(words) - len(cells):]):
        line["style"] = style
    return styles[:len(words) - len(cells)]


def word_colors(rgb, view, words, tables=()):
    """For each word "", or the color of its ink like "2E4DB8". The lines in the cells of
    `tables` get theirs as line["color"]."""
    high, wide = view[1].shape
    rows, columns = rgb.shape[:2]
    cells = [line for table in tables for row in table["rows"] for cell in row for line, _ in cell["lines"]]
    words = list(words) + [(line["text"], line["x0"] / wide, line["y0"] / high, (line["x1"] - line["x0"]) / wide,
                            (line["y1"] - line["y0"]) / high, ("cell", number)) for number, line in enumerate(cells)]
    measured = []
    for text, x, y, width, height, _ in words:
        piece = rgb[max(0, int(y * rows)):int((y + height) * rows) + 1, max(0, int(x * columns)):int((x + width) * columns) + 1]
        piece = piece.reshape(-1, 3).astype(np.float32)
        if len(piece) < 50 or not re.search(r"\w", FORMULA_MARKS.sub("", text)):
            measured.append((0.0, 0.0))
            continue
        light = piece.sum(axis=1)
        paper = np.median(piece[light >= np.percentile(light, 70)], axis=0)
        ink = np.median(piece[light <= np.percentile(light, 6)], axis=0)
        # Against its own paper: a yellow lamp colors both.
        red, green, blue = np.clip(ink / np.maximum(paper, 1), 0, 1).tolist()
        measured.append((max(red, green, blue) - min(red, green, blue), colorsys.rgb_to_hsv(red, green, blue)[0]))
    colored = [strength >= COLORED_INK for strength, _ in measured]
    # In the shade a color fades; the words beside it tell.
    for step in (1, -1):
        for i in range(len(words))[::step]:
            j = i - step
            if (not colored[i] and 0 <= j < len(words) and colored[j] and words[i][5] == words[j][5]
                    and measured[i][0] > max(0.055, 0.5 * measured[j][0])
                    and abs((measured[i][1] - measured[j][1] + 0.5) % 1 - 0.5) < 0.05):
                colored[i] = True
    # The same ink on every page, whatever the light: the nearest of a few.
    colors = [min(INK_COLORS, key=lambda known: abs((360 * hue - known[0] + 180) % 360 - 180))[1] if known else ""
              for (_, hue), known in zip(measured, colored)]
    for line, color in zip(cells, colors[len(words) - len(cells):]):
        line["color"] = color
    return colors[:len(words) - len(cells)]


# ---------------------------------------------------------------------------
# Pages in two columns with a rule between them, such as exam papers. Tesseract
# reads such a page line by line across the rule whenever the lines of both
# columns happen to stand level.


def column_rule(view):
    """The upright rule, solid or dashed, that parts two columns of text:
    (first row, last row, its place across at each row, letter height) in pixels of
    `view`, a reading_view. None on every other page."""
    colors, _, letter, _ = view
    gray = cv2.cvtColor(colors, cv2.COLOR_RGB2GRAY)
    rows, columns = gray.shape
    if rows < 30 * letter or columns < 30 * letter:
        return None
    # Dashes melt into a rule, and only what is darker than the paper on both sides counts.
    soft = cv2.blur(gray.astype(np.float32), (1, int(1.5 * letter) | 1))
    away = round(0.45 * letter)
    paper = np.maximum(np.minimum(np.roll(soft, away, 1), np.roll(soft, -away, 1)), 1)
    dark = 1 - soft / paper
    dark[:, :away] = dark[:, -away:] = 0
    dark = (cv2.dilate(dark, np.ones((1, 3), np.uint8)) > 0.035).astype(np.int32)
    level = np.arange(rows)
    best = None
    for slope in np.arange(-0.08, 0.081, 0.005):
        places = np.arange(0.25 * columns, 0.75 * columns, 2)
        across = np.rint(places[:, None] + slope * (level - rows / 2)).astype(int)
        seen = dark[level, across.clip(0, columns - 1)].sum(axis=1)
        number = int(seen.argmax())
        if best is None or seen[number] > best[0]:
            best = int(seen[number]), places[number], slope
    _, place, slope = best
    across = place + slope * (level - rows / 2)
    # From where to where it runs: a gap costs three times what it is long.
    total, start, run = 0, 0, (0, 0, 0)
    for row, seen in enumerate(dark[level, np.rint(across).astype(int).clip(0, columns - 1)]):
        total += 1 if seen else -3
        if total <= 0:
            total, start = 0, row + 1
        run = max(run, (total, start, row), key=lambda found: found[0])
    _, top, bottom = run
    if bottom - top < 0.5 * rows:
        return None
    # No letter stands on it, apart from an address printed along it, and no rule of a table crosses it.
    ink = (even_ink(colors, letter) < 128).astype(np.uint8)
    reach = round(1.5 * letter)
    beside = np.rint(across).astype(int)[:, None] + np.arange(-reach, reach + 1)
    band = cv2.dilate(ink, np.ones((3, 1), np.uint8))[level[:, None], beside.clip(0, columns - 1)]
    crossed = band[top + reach:bottom - reach].mean(axis=1) > 0.9
    marks = cv2.connectedComponentsWithStats(ink, 8)[2][1:].astype(float)
    left_all, high_all, wide_all, tall_all = marks[:, :4].T
    middle_all = middle = high_all + tall_all / 2
    marks = marks[(middle > top) & (middle < bottom)]
    left, high, wide, tall = marks[:, 0], marks[:, 1], marks[:, 2], marks[:, 3]
    here = np.interp(high + tall / 2, level, across)
    letters = (tall > 0.5 * letter) & (tall < 2.2 * letter) & (wide < 4 * letter)
    sides = left + wide < here - 0.3 * letter, left > here + 0.3 * letter
    over = letters & ~sides[0] & ~sides[1] & (np.maximum(here - left, left + wide - here) > 0.9 * letter)
    # Nor is it made of the stems of letters that happen to stand below each other, line after
    # line. The letters of an address stand on it as well, but all in one place.
    stems = np.sort(high[(tall > 0.5 * letter) & (tall < 2.2 * letter) & (wide > 0.3 * letter) & (left < here + 0.15 * letter) & (left + wide > here - 0.15 * letter)])
    if len(stems) > 4 and np.percentile(stems, 90) - np.percentile(stems, 10) > 0.4 * (bottom - top):
        return None
    # Dashes follow each other closer than the lines of a text do: l below l is no rule.
    # And the ink of a rule covers most of it.
    dashes = (wide <= 0.5 * letter) & (np.abs(left + wide / 2 - here) < 0.4 * letter)
    if tall[dashes].sum() < 0.4 * (bottom - top):
        return None
    starts = np.sort(high[dashes])
    steps = np.diff(starts)
    steps = np.diff(starts[np.r_[True, steps > 0.4 * letter]])
    if tall[dashes].max() < 3 * letter and len(steps) and np.median(steps) > 1.2 * letter:
        return None
    lines = [len(np.unique(np.round((high + tall)[letters & side] / (1.2 * letter)))) for side in sides]
    if crossed.any() or over.sum() > 2 or min((letters & side).sum() for side in sides) < 40 or min(lines) < 6:
        return None
    # A column may begin a line above the rule or end below it: as far as nothing stands across the
    # gap between them. The cut goes through the first bare row on the way back.
    text = letters & (sides[0] | sides[1])
    # Only the letters count, not the shadow of the fold or the rule itself.
    # Nor the text of the page beside this one.
    first, last = np.percentile(left[text], 4), np.percentile((left + wide)[text], 96)
    full = np.zeros(rows, bool)
    numbers = (tall_all > 0.5 * letter) & (tall_all < 2.2 * letter) & (wide_all < 4 * letter) & (left_all > first - letter) & (
        left_all + wide_all < last + letter) & (np.abs(left_all + wide_all / 2 - np.interp(middle_all, level, across)) > 0.5 * letter)
    for start, size in zip(high_all[numbers].astype(int), tall_all[numbers].astype(int)):
        full[start:start + size] = True
    near = np.abs(np.arange(-reach, reach + 1))
    gap = ink[level[:, None], beside[:, (near > 0.35 * letter) & (near < 0.8 * letter)].clip(0, columns - 1)].any(axis=1)

    def cut(edge, step):
        # The rule itself may fade a little before it ends.
        row = int(edge + step * 0.5 * letter)
        while 0 < row < rows - 1 and abs(row - edge) < 3.5 * letter and not gap[row]:
            row += step
        while row != edge and full[row]:
            row -= step
        return row

    top = cut(top, -1)
    bottom = cut(bottom, 1) if bottom < rows - 2 * letter else rows
    return top / rows, bottom / rows, place / columns, slope * rows / columns


def column_edge(rule, height):
    """Where the rule stands across the page at this height, all in page fractions."""
    return rule[2] + rule[3] * (height - 0.5)


def without_column_rule(rgb, rule, letter):
    """The page without the rule between its columns, and without what is printed along it.
    `letter` is the letter height in pixels."""
    rows, columns = rgb.shape[:2]
    first, last = max(0, int(rule[0] * rows)), math.ceil(rule[1] * rows)
    level = np.arange(first, last)
    across = np.rint(column_edge(rule, level / rows) * columns).astype(int)
    reach = round(1.1 * letter)
    places = (across[:, None] + np.arange(-reach, reach + 1)).clip(0, columns - 1)
    band = rgb[level[:, None], places]
    gray = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY)
    size = round(2 * letter) | 1
    paper = np.percentile(gray, 80, axis=1).astype(np.float32)
    paper = cv2.blur(cv2.morphologyEx(paper[:, None], cv2.MORPH_CLOSE, np.ones((size, 1), np.uint8)), (1, size))
    ink = (gray < 0.93 * paper).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    # What reaches the rim of the band is a letter of the text beside it.
    gone = (stats[:, 0] > 0) & (stats[:, 0] + stats[:, 2] < band.shape[1])
    gone[0] = False
    mask = cv2.dilate(gone[labels].astype(np.uint8), np.ones((5, 5), np.uint8))
    mask[:, reach - round(0.2 * letter):reach + round(0.2 * letter) + 1] = 1
    bare = np.stack([np.percentile(band[row:row + 8], 80, axis=(0, 1)) for row in range(0, len(band), 8)]).astype(np.float32)
    bare = cv2.resize(cv2.blur(cv2.morphologyEx(bare[:, None], cv2.MORPH_CLOSE, np.ones((9, 1), np.uint8)), (1, 9)).reshape(-1, 1, 3), (1, len(band)))
    clean = rgb.copy()
    clean[level[:, None], places] = np.where(mask[..., None] > 0, bare.reshape(-1, 1, 3), band).astype(np.uint8)
    return clean


def column_part(word):
    """0 for what stands above the columns, 1 and 2 for them, 3 for what follows below; None on a page without."""
    part, mark, _ = str(word[5][1]).partition("|")
    return int(part) if mark else None


def in_columns(words, rule):
    """The words with the column they belong to in the key of their line, line below line."""
    result = []
    for word in words:
        # The edge of the paper and what is left of the rule.
        if re.fullmatch(r"[|¦!]+", word[0]):
            continue
        # Specks beside a word: 'A)_', 'was_'.
        word = (word[0].strip("_") or word[0], *word[1:])
        if column_part(word) is None:
            middle = word[2] + word[4] / 2
            part = 0 if middle < rule[0] else 3 if middle > rule[1] else 1 if word[1] + word[3] / 2 < column_edge(rule, middle) else 2
            word = (*word[:5], (word[5][0], f"{part}|{word[5][1]}", *word[5][2:]))
        result.append(word)
    # Tesseract sorts its blocks in its own way; in a column they stand below each other.
    lines = {}
    for word in result:
        lines.setdefault(word[5], []).append(word[2] + word[4] / 2)
    return sorted(result, key=lambda word: (column_part(word), float(np.median(lines[word[5]]))) if column_part(word) in (1, 2) else (column_part(word), 0))


def read_columns(path, args, psm, dpi, language, rule):
    """run_tesseract, one column after the other where a page has a `rule` between them."""
    if not rule:
        yield from run_tesseract(path, args, psm, dpi, language)
        return
    with Image.open(path) as image:
        page = np.asarray(image.convert("L"))
    rows, columns = page.shape
    top, bottom = round(rule[0] * rows), round(rule[1] * rows)
    edge = column_edge(rule, np.arange(rows) / rows)[:, None] * columns
    for part, (first, last) in enumerate(((0, top), (top, bottom), (top, bottom), (bottom, rows))):
        view = page[first:last]
        if part in (1, 2):
            here = np.arange(columns) < edge[first:last]
            view = np.where(here if part == 1 else ~here, view, 255).astype(np.uint8)
        if view.shape[0] < 10 or (view < 128).sum() < 30:
            continue
        # Bare paper around it, as around a page.
        used = np.flatnonzero((view < 128).any(axis=0))
        left, right = max(0, used[0] - 40), min(columns, used[-1] + 41)
        piece = Path(path).with_name(f"column{part}.pnm")
        Image.fromarray(np.ascontiguousarray(np.pad(view[:, left:right], ((20, 20), (0, 0)), constant_values=255))).save(piece, format="PPM")
        for text, x, y, width, height, line, sure in run_tesseract(piece, args, psm, dpi, language):
            yield text, x + left, max(0, y + first - 20), width, height, (line[0], f"{part}|{line[1]}", *line[2:]), sure


def question_numbers(words, rgb, rule, letter, args, dpi):
    """The words with the numbers of the questions, which hang in the margin of a column, read
    once more by themselves. Often they are printed in a pale color with the back of the sheet
    shining through beside them, and go missing or become other numbers. The answers, A) to E),
    tell where the margin is. `letter` is the letter height in pixels."""
    rows, columns = rgb.shape[:2]
    # A colored number is darkest in one of the three colors.
    dark = rgb.min(axis=2)
    spots, patches = [], []
    for part in (1, 2):
        def is_here(word):
            middle = word[2] + word[4] / 2
            return rule[0] < middle < rule[1] and (word[1] + word[3] / 2 < column_edge(rule, middle)) == (part == 1)
        here = [word for word in words if is_here(word)]
        answers = [(word[2] * rows, word[1] * columns) for word in here if re.fullmatch(r"[A-E]\)", word[0])]
        if len(answers) < 4:
            continue
        # The margin leans a little when the page does.
        down, left = np.array(answers).T
        close = np.abs(left - np.median(left)) < 3 * letter
        slope, start = np.polyfit(down[close], left[close], 1) if close.sum() > 3 and np.ptp(down[close]) > 0.2 * rows else (0, np.median(left))
        # One group of digits per place, darker by far than the back of the sheet.
        reach = round(5.5 * letter)
        top, bottom = max(0, int(rule[0] * rows)), min(rows, math.ceil(rule[1] * rows))
        edges = np.rint(start + slope * np.arange(top, bottom)).astype(int)
        places = (edges[:, None] + np.arange(-reach, -round(0.3 * letter))).clip(0, columns - 1)
        band = dark[np.arange(top, bottom)[:, None], places]
        paper = cv2.blur(cv2.morphologyEx(cv2.medianBlur(band, 5), cv2.MORPH_CLOSE, np.ones((round(2.5 * letter),) * 2, np.uint8)), (round(letter),) * 2)
        ink = (band < 0.72 * paper).astype(np.uint8)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        x, y, wide, tall, area = stats.T
        digits = (tall > 0.8 * letter) & (tall < 2 * letter) & (wide < 1.6 * letter) & (wide > 0.15 * letter) & (x > 0) & (area > 0.15 * wide * tall)
        digits[0] = False
        groups = cv2.connectedComponentsWithStats(cv2.dilate(digits[labels].astype(np.uint8), np.ones((1, round(0.7 * letter) | 1), np.uint8)), 8)[2][1:]
        for gx, gy, gw, gh, _ in groups.tolist():
            marks = [number for number in np.flatnonzero(digits) if gx <= x[number] + wide[number] / 2 <= gx + gw and gy <= y[number] + tall[number] / 2 <= gy + gh]
            if not 1 <= len(marks) <= 3 or gh > 2 * letter:
                continue
            x0, x1 = min(x[marks]), max(x[marks] + wide[marks])
            # The dot behind it: without one it is no number of a question.
            dots = (x >= x1 - 0.1 * letter) & (x < x1 + 0.7 * letter) & (wide < 0.55 * letter) & (tall < 0.7 * letter) & (tall > 0.1 * letter) & (
                np.abs(y + tall / 2 - gy - gh) < 0.4 * letter)
            dots[0] = False
            if not dots.any():
                continue
            shift = int(places[min(gy + gh // 2, len(places) - 1), 0])
            clean = np.where(cv2.dilate(np.isin(labels, marks).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0, band, 255)
            box = clean[max(0, gy - 3):gy + gh + 3, max(0, x0 - 3):x1 + 3].astype(np.float32)
            box = np.clip((box - box.min()) * 255 / max(1, 0.8 * np.median(paper[gy:gy + gh, x0:x1]) - box.min()), 0, 255).astype(np.uint8)
            end = max((x + wide)[dots])
            spots.append((part, (shift + x0) / columns, (top + gy) / rows, (end - x0) / columns, gh / rows))
            patches.append(box)
    if not patches:
        return words
    # On one sheet, a line each.
    tallest, widest = (max(box.shape[side] for box in patches) for side in (0, 1))
    sheet = np.full((tallest * len(patches), widest), 255, np.uint8)
    for number, box in enumerate(patches):
        sheet[number * tallest:number * tallest + box.shape[0], :box.shape[1]] = box
    found = {}
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        boxes = [(0, number * tallest, box.shape[1], number * tallest + box.shape[0]) for number, box in enumerate(patches)]
        for number, text, *_, sure in read_patches(boxes, sheet, letter, args, dpi, directory, 2 * OCR_LETTER_PX / letter, only="0123456789"):
            found.setdefault(number, []).append((text, sure))
    result = list(words)
    signs = "".join(word[0][-1] for word in words if re.fullmatch(r"\d{1,3}[.)]", word[0]))
    sign = ")" if signs.count(")") > signs.count(".") else "."
    for number, (part, x, y, width, height) in enumerate(spots):
        read = found.get(number, ())
        if len(read) != 1 or read[0][1] < 80:
            continue
        there = [word for word in result if min(word[1] + word[3], x + width) - max(word[1], x) > 0.3 * min(word[3], width)
                 and abs(word[2] + word[4] / 2 - y - height / 2) < 0.6 * max(height, word[4])]
        # Run together with the word behind it, it stays as it was read.
        if any(re.search(r"\w{3}|[^\W\d_]{2}", word[0]) for word in there):
            continue
        line = there[0][5] if there else (OVERLOOKED, f"number{number}", "0", "0")
        place = next(i for i, word in enumerate(result) if word is there[0]) if there else len(result)
        result = [word for word in result if not any(word is other for other in there)]
        result.insert(place, (read[0][0] + sign, x, y, width, height, line))
        # Left of the first column's numbers is only the page before this one.
        if part == 1:
            result = [word for word in result if not (word[1] + word[3] < x - 1.5 * letter / columns and abs(word[2] + word[4] / 2 - y - height / 2) < 1.5 * height)]
    return result


def column_paragraphs(words, size, formulas, figures, tables, styles):
    """page_paragraphs for a page in columns: each with margins of its own, one after the other."""
    spots = {}
    for word in words:
        spots.setdefault(column_part(word), []).append(word)
    boxes = {part: (min(word[1] for word in found), min(word[2] for word in found), max(word[1] + word[3] for word in found),
                    max(word[2] + word[4] for word in found)) for part, found in spots.items()}

    def nearest(box):
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return min(boxes, key=lambda part: max(boxes[part][0] - x, x - boxes[part][2], 0) + max(boxes[part][1] - y, y - boxes[part][3], 0))

    result = []
    for part in sorted(boxes):
        found = page_paragraphs(words, size, formulas, [figure for figure in figures if nearest(figure[0]) == part],
                                [table for table in tables if nearest(table["box"]) == part], styles, part)
        written = sum(len(paragraph["text"].split()) for paragraph in found)
        # A few words above the columns are the running head, a few below them the foot.
        if part in (0, 3) and written <= 9 and not any({"pictures", "table", "code"} & paragraph.keys() for paragraph in found) and (
                boxes[part][3] < 0.25 if part == 0 else boxes[part][1] > 0.8):
            for paragraph in found:
                middle = (paragraph["box"][0] + paragraph["box"][2]) / 2
                paragraph.update(text=paragraph["text"].replace("\t", " "), zone="footer" if part else "header", heading=0, left=0, first=0, before=0, tabs=[],
                                 align="left" if middle < 0.4 else "right" if middle > 0.6 else "center")
        result.append(found)
    # Word wants what belongs to the head and the foot of the page at the end.
    result = [paragraph for found in result for paragraph in found]
    return [paragraph for paragraph in result if "zone" not in paragraph] + [paragraph for paragraph in result if "zone" in paragraph]


def recognize_words(image, args, effective_dpi, formulas=(), notes=(), rule=None, gaps=()):
    """The words on the page, with a mark for each formula, and which of them are in doubt.
    Adds to the list of `formulas`. `notes` are the signs of page_notes,
    `rule` is what parts the page into columns, `gaps` are the blanks and slashes of gap_signs."""
    # Resize only the recognition input; the PDF's visible image is unchanged.
    # Tesseract reads best with letters about OCR_LETTER_PX tall: on 12 MP
    # photos of a table of contents the big dot leaders broke its lines into
    # garbage, and shrunken messenger photos run their letters together.
    with image.convert("L") as gray:
        height = letter_height(np.asarray(gray))
    pixels, letters = None, None
    scale = min(2.0, max(1.0, 300 / effective_dpi))
    if height is not None and height > OCR_LETTER_PX:
        scale = max(0.25, OCR_LETTER_PX / height)
    size = (max(2, round(image.width * scale)), max(2, round(image.height * scale)))
    if min(size) < 10:
        return [], []
    # Where the words stand that a human had better look at.
    doubts = set()
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        # Uncompressed: Tesseract reads it right back, and PNG encoding took
        # about as long as recognition itself.
        path = Path(directory) / "page.pnm"
        # Recognition must not depend on the chosen visible PDF color mode.
        # Clean shadows before upscaling, just as --mode scan does for the image.
        recognition = image
        if args.ocr_preprocess == "scan" and args.mode not in ("scan", "bw"):
            rgb = np.asarray(image.convert("RGB"))
            recognition = Image.fromarray(without_back_side(even_ink(rgb, height), height) if height else scan_image(rgb))
        if height is not None:
            # Leaders are looked for at reading size: at 38 px a dot is a soft
            # blot that melts into its neighbors and the paper's grain.
            with recognition.convert("L") as gray:
                pixels = np.asarray(gray)
                if size != recognition.size:
                    pixels = np.asarray(gray.resize(size, getattr(Image, "Resampling", Image).LANCZOS))
                letters = height * scale
                pixels = erase_rim(erase_leaders(pixels, letters), letters)
            if formulas:
                # Fractions and sums on lines of their own only confuse the page layout.
                pixels = pixels.copy()
                for (x0, y0, x1, y1), alone, _, _ in formulas:
                    if alone or (y1 - y0) * size[1] > 4 * letters:
                        pixels[int(y0 * size[1]):math.ceil(y1 * size[1]),
                               int(x0 * size[0]):math.ceil(x1 * size[0])] = 255
            if recognition is not image:
                recognition.close()
            recognition = Image.fromarray(pixels)
        try:
            if size == recognition.size:
                recognition.save(path, format="PPM")
            else:
                with recognition.resize(size, getattr(Image, "Resampling", Image).LANCZOS) as enlarged:
                    enlarged.save(path, format="PPM")
        finally:
            if recognition is not image:
                recognition.close()
        with image.convert("L") as gray:
            photo = np.asarray(gray if size == gray.size else gray.resize(size, getattr(Image, "Resampling", Image).BILINEAR))
        words, doubted, trust = [], [], []
        for text, left, top, width, tall, line, sure in read_columns(path, args, args.ocr_psm, effective_dpi * scale, None, rule):
            right, bottom = min(size[0], left + width), min(size[1], top + tall)
            if right <= left or bottom <= top:
                continue
            # Normalize boxes so resizing, crop, rotation, A4 fitting and margins
            # all share the same mapping into the final page coordinates.
            # The edge of the page, read as a word standing on its side.
            if letters and len(text) > 1 and tall > max(3 * letters, 2 * width):
                continue
            # Evening out the ink can turn the shade of a crease into '(o'. The palest real
            # words are 0.2 darker than their paper; there is nothing under these.
            spot = np.percentile(photo[top:bottom, left:right], (2, 85))
            if text != "|" and spot[0] > 0.9 * spot[1]:
                continue
            # Smudges and wood grain come back as a letter or two that Tesseract itself
            # doubts. A real word among them gets a second look below.
            crumb = sure < 45 and DOUBTFUL_CRUMB.fullmatch(text) and text not in BULLETS
            # No word starts right behind a closing quote: 12"den is 12'den.
            text = re.sub(r"(?<=[\d)])[\"”](?=[a-zçğıöşü]{2})", "’", text)
            if "tur" in args.ocr_lang.split("+"):
                text = turkish_signs(text)
            (doubted if crumb else words).append((text, left / size[0], top / size[1], (right - left) / size[0],
                                                  (bottom - top) / size[1], line))
            if not crumb:
                trust.append(sure)
        if pixels is not None:
            read = reread_lines([(*word, sure) for word, sure in zip(words + doubted, trust + [-1] * len(doubted))],
                                pixels, letters, args, effective_dpi * scale, directory, formulas)
            words, doubted = [word[:6] for word in read if word[6] >= 0], [word[:6] for word in read if word[6] < 0]
            trust = [word[6] for word in read if word[6] >= 0]
            doubts = {word[1:3] for word, sure in zip(words, trust) if sure < WORD_DOUBT}
            words, icons = turkish_words(path, words + doubted, trust + [-1] * len(doubted), doubts, args, effective_dpi * scale, rule)
            words = lone_signs(words, (letters / size[0], letters / size[1]), np.asarray(image.convert("L")))
            words = solid_bullets(pixels, letters, without_end_marks(pixels, letters, words))
            again = overlooked_words(pixels, letters, words + icons, args, effective_dpi * scale, directory)
            words += without_end_marks(pixels, letters, again) + [word for word in doubted if len(word[0]) > 2 and not any(
                abs(word[1] - other[1]) < word[3] and abs(word[2] - other[2]) < word[4] for other in again)]
    words = without_shine_through(words, np.asarray(image.convert("L")))
    if letters:
        words = square_brackets(words, np.asarray(image.convert("L")))
    if "tur" in args.ocr_lang.split("+"):
        words = name_endings(words)
    words = run_together(words, np.asarray(image.convert("L")), args.ocr_lang)
    if notes and letters:
        words = with_notes(words, notes, (letters / size[0], letters / size[1]))
    if gaps and letters:
        words = with_gap_signs(words, *gaps, (letters / size[0], letters / size[1]), rule)
    if args.formulas and args.docx:
        # The finder overlooks faded ones, which come out of Tesseract as 'p(#)'.
        boxes = [(x * image.width, y * image.height, (letter_centers(text + " ", x, width)[text.index(")") + 1]) * image.width,
                  (y + height) * image.height, False)
                 for text, x, y, width, height, _ in words if FORMULA_LIKE.match(text) and not any(
                     x0 < x + width and x < x1 and y0 < y + height / 2 < y1 for (x0, y0, x1, y1), *_ in formulas)]
        if boxes:
            formulas += [found for found in page_formulas(np.asarray(image.convert("RGB")), args, boxes)
                         if FORMULA_CALL.fullmatch(re.sub(r"\\math[a-z]+|[\s{}]", "", found[2]))]
    if formulas:
        letters = letters or 0.012 * size[1]
        words = place_formulas(words, formulas, (letters / size[0], 1.3 * letters / size[1]))
    strange = off_page(np.asarray(image.convert("RGB")))
    beside = [word for word in words if share_in(strange, (word[1], word[2], word[1] + word[3], word[2] + word[4])) >= 0.6]
    # Real words are never thrown away, whatever the light makes of the paper there.
    real = [word for word in beside if re.search(r"[^\W\d_]{4}", word[0])]
    known = [word for word in real if any(speller.knows(re.sub(r"\W", "", word[0])) for speller in spellers(args.ocr_lang).values())]
    if len(real) < 4 or spellers(args.ocr_lang) and len(known) < 0.5 * len(real):
        words = [word for word in words if word not in beside]
    words = without_neighbors(words)
    if rule and height:
        words = question_numbers(words, np.asarray(image.convert("RGB")), rule, height, args, effective_dpi)
    if rule:
        words = in_columns(words, rule)
    # Read without a doubt elsewhere on the page, a word is a word.
    clear = {word[0].strip(".,;:()“”").lower() for word in words if word[1:3] not in doubts}
    doubts -= {word[1:3] for word in words if len(word[0]) > 1 and word[0].strip(".,;:()“”").lower() in clear}
    return words, [word[1:3] in doubts and bool(re.search(r"\w", FORMULA_MARKS.sub("", word[0]))) for word in words]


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
            word = word.replace(STAR, "*")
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
            formulas = [()] * len(images)
            figures = [()] * len(images)
            tables = [()] * len(images)
            styles = [()] * len(images)
            if args.ocr:
                photos = [np.asarray(image.convert("RGB")) for image in images]
                # What the readers get to see. The page itself keeps its dark boxes.
                sheets = [without_dark_boxes(rgb) for rgb in photos]
                colors = [without_next_page(rgb) for rgb in sheets]
                beyond = [(sheet[::8, ::8] != rgb[::8, ::8]).any(axis=2) for sheet, rgb in zip(sheets, colors)]
                codes = [()] * len(images)
                if args.docx:
                    # Program code is read by itself, and gone before anybody takes it for formulas or a drawing.
                    codes = [read_code(find_code(view), rgb, args, layout[2]) if view else ()
                             for rgb, layout in zip(colors, layouts) for view in [reading_view(rgb)]]
                    colors, sheets = ([without_boxes(rgb, [block["box"] for block in found]) for rgb, found in zip(looks, codes)]
                                      for looks in (colors, sheets))
                    if any(codes):
                        messages.append(say("Program code: {count} pieces kept as code", count=sum(map(len, codes))))
                rules = [column_rule(view) if view else None for rgb in colors for view in [reading_view(rgb)]]
                for number, rule in enumerate(rules):
                    if rule:
                        for looks in (colors, sheets):
                            looks[number] = without_column_rule(looks[number], rule, letter_height(cv2.cvtColor(photos[number], cv2.COLOR_RGB2GRAY)))
                        messages.append(say("Two columns, read one after the other"))
                gaps = [()] * len(images)
                for number, rgb in enumerate(colors):
                    blanks, slashes, marks = gap_signs(rgb, rules[number])
                    if marks:
                        size = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
                        gaps[number] = blanks, slashes
                        colors[number], sheets[number] = (without_boxes_of_ink(look, marks, size) for look in (rgb, sheets[number]))
                    if blanks:
                        messages.append(say("Blanks to fill in: {count}", count=len(blanks)))
                notes = [page_notes(rgb, args) for rgb in colors]
                if args.formulas:
                    formulas = [without_notes(page_formulas(rgb, args), found) for rgb, found in zip(colors, notes)]
                    # Whatever is read where a blank was is the back of the sheet.
                    formulas = [[formula for formula in found if not any(share_within(box, formula[0]) > 0.3 for box, _ in blanks)]
                                for found, (blanks, *_) in zip(formulas, [found or ((),) for found in gaps])]
                    formulas = [[] if all(is_piece_of_word(latex) for _, _, latex, _ in found) else found for found in formulas]
                words, doubts = map(list, zip(*(recognize_words(image if rgb is photo else Image.fromarray(rgb), args, layout[2], *found)
                                      for image, photo, rgb, layout, *found in zip(images, photos, colors, layouts, formulas, notes, rules, gaps))))
                messages.append(say("OCR: {count} words; {languages}", languages=args.ocr_lang,
                                    count=" + ".join(str(len(found)) for found in words))
                                if any(words)
                                else say("Warning: OCR found no readable text on this page."))
                if args.docx:
                    # Tables and drawings are looked for with the next page in sight: painted over, the
                    # shade of the fold would end before the rim and be a drawing itself. What is
                    # found on that page goes afterwards.
                    views = [reading_view(rgb) for rgb in sheets]
                    tables, drawings, frames = [], [[] for _ in images], [[] for _ in images]
                    for rgb, view, found, equations, layout, *sketches in zip(colors, views, words, formulas, layouts, drawings, frames):
                        # Only a page with something like a table needs to know this early.
                        early = functools.lru_cache(None)(lambda rgb=rgb, view=view, found=found: word_styles(rgb, view, found))
                        tables.append(find_tables(view, found, equations, args, layout[2] * view[3],
                                                  lambda number, early=early: "b" in early()[number], *sketches) if view else ())
                    tables = [[table for table in found if share_painted(table["box"], there) < 0.4 and not (
                        rule and rule[0] < (table["box"][1] + table["box"][3]) / 2 < rule[1] and table["box"][0] < column_edge(rule, table["box"][1]) < table["box"][2])]
                              for found, there, rule in zip(tables, beyond, rules)]
                    titled = [[] for _ in images]
                    if args.figures:
                        for number, (view, found, equations, code) in enumerate(zip(views, words, formulas, codes)):
                            whole = captioned_drawings(view, found, equations, tables[number], code, beyond[number]) if view and found else []
                            # What was taken for a table or a drawing of its own in there is a piece of it.
                            tables[number] = [table for table in tables[number] if not any(share_within(table["box"], box) > 0.5 for box in whole)]
                            drawings[number][:] = [box for box in drawings[number] if not any(share_within(box, other) > 0.5 for other in whole)]
                            titled[number] = whole
                    if any(tables):
                        messages.append(say("Tables: {count} rebuilt", count=sum(map(len, tables))))
                    styles = [word_styles(rgb, *page) if page[0] else [""] * len(page[1])
                              for rgb, *page in zip(colors, views, words, tables)]
                    inks = [word_colors(rgb, *page) if page[0] else [""] * len(page[1])
                            for rgb, *page in zip(colors, views, words, tables)]
                    spellings = [other_spellings(rgb, found, args.ocr_lang) if found else {} for rgb, found in zip(colors, words)]
                    # 'b?#2B4082~tıp': bold, doubtful, blue, and by its marks another word.
                    styles = [[style + "?" * doubt + ("#" + ink if ink else "") + ("~" + others[number] if number in others else "")
                               for number, (style, doubt, ink) in enumerate(zip(*page))]
                              for *page, others in zip(styles, doubts, inks, spellings)]
                if args.figures:
                    figures = [find_figures(view, *page) if view else () for view, *page in zip(
                        views, photos, words, formulas, [[*table, *code] for table, code in zip(tables, codes)], drawings, frames, titled)]
                    figures = [[figure for figure in found if share_painted(figure[0], there) < 0.4] for found, there in zip(figures, beyond)]
                    if any(figures):
                        messages.append(say("Figures: {count} placed in the document", count=sum(map(len, figures))))
                for number, found in enumerate(codes):
                    # Its words come last, so that they move no other.
                    for block in found:
                        first = len(words[number])
                        words[number] = [*words[number], *block.pop("found")]
                        block["words"] = list(range(first, len(words[number])))
                        styles[number] = [*styles[number], *[""] * len(block["words"])]
                    tables[number] = [*tables[number], *found]
                read = [confidence for found in formulas for *_, confidence in found]
                if read:
                    messages.append(say("Formulas: {count} turned into equations", count=len(read)))
                    unsure = sum(confidence < FORMULA_DOUBT for confidence in read)
                    if unsure:
                        messages[-1] += say("; {count} of them unsure, marked yellow", count=unsure)
        except BaseException:
            for image in images:
                image.close()
            raise
    except Exception as exc:
        # OpenCV/Pillow errors may not survive pickling back to the parent.
        raise ValueError(str(exc) or type(exc).__name__) from None
    source_format = "JPEG" if path.suffix.lower() in HEIF_SUFFIXES else IMAGE_FORMATS[path.suffix.lower()]
    return list(zip(images, words, layouts, formulas, figures, tables, styles)), source_format, messages, doubtful


def add_bookmarks(pdf, paragraphs, layout, page, level):
    """Bookmark the headings on the page about to be drawn. `level` is that of the last one."""
    _, (_, origin_y, _, height), _ = layout
    for number, paragraph in enumerate(paragraphs):
        title = heading_title(paragraph) if paragraph["heading"] else ""
        if title:
            # A level further down than the last one at most: PDF allows no gaps.
            level = min(paragraph["heading"] - 1, level + 1)
            pdf.bookmarkPage(f"{page}-{number}", fit="XYZ", left=0, top=origin_y + height * (1 - paragraph["box"][1]) + 12, zoom=0)
            pdf.addOutlineEntry(title, f"{page}-{number}", level)
    return level


def as_jpeg(image, source_format, args):
    return image.mode != "1" and (args.compression == "jpeg" or (args.compression == "auto" and source_format == "JPEG"))


def draw_page(pdf, image, words, layout, source_format, args):
    (page_w, page_h), (origin_x, origin_y, width, height), _ = layout
    pdf.setPageSize((page_w, page_h))
    if isinstance(image, Path):
        reader = ImageReader(str(image))  # from a book: compressed already
    elif as_jpeg(image, source_format, args):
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


# ---------------------------------------------------------------------------
# 'tip' or 'tıp'? Both are words, so no dictionary can tell. The photo can: the dot is
# there or it is not. Marks above and below the letters are counted and compared with
# what each spelling would need.
MARKS_ABOVE = {"i": ".", "j": ".", "ö": ":", "ü": ":", "ğ": "u"}
LETTERS_BELOW = set("gğpqyjşçŞÇ")
# The page is looked at with letters this tall.
MARKS_LETTER_PX = 30


def marks_wanted(word):
    """(marks above, letters that go below the line) of a word, from left to right."""
    return "".join(MARKS_ABOVE.get(letter, "") for letter in word), sum(letter in LETTERS_BELOW for letter in word)


def marks_seen(ink, box, letter):
    """The same as printed in this box of the page, or None when there are no letters."""
    x0, y0, x1, y1 = box
    top, left = max(0, int(y0 - 0.7 * letter)), max(0, int(x0 - 0.15 * letter))
    dark = ink[top:int(y1 + 0.6 * letter), left:int(x1 + 0.15 * letter)] < 150
    if min(dark.shape) < 3:
        return None
    pieces = cv2.connectedComponentsWithStats(dark.astype(np.uint8), 8)[2][1:].tolist()
    bottoms = [y + high for _, y, wide, high, _ in pieces
               if high >= 0.75 * letter and wide >= 0.12 * letter and y + high > y0 - top]
    if not bottoms:
        return None
    # Most letters stand on the line, some hang below it.
    line = max(bottoms, key=lambda place: (sum(abs(place - other) <= 0.1 * letter for other in bottoms), -place))
    above = sorted((x + wide / 2, wide, y + high / 2) for x, y, wide, high, area in pieces
                   if area >= 0.012 * letter ** 2 and high <= 0.65 * letter and wide <= 1.1 * letter
                   and y + high <= line - 0.88 * letter and y + high / 2 > line - 1.85 * letter
                   and 0.05 * letter < x + wide / 2 < dark.shape[1] - 0.05 * letter)
    marks = ""
    while above:
        middle, wide, height = above.pop(0)
        if (above and above[0][0] - middle < 0.75 * letter and abs(above[0][2] - height) < 0.18 * letter
                and max(wide, above[0][1]) < 0.4 * letter):
            above.pop(0)
            marks += ":"
        else:
            marks += "u" if wide > 0.42 * letter else "."
    hanging = dark[int(line + 0.16 * letter):int(line + 0.75 * letter)].any(axis=0).astype(int)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], hanging, [0]])))
    places = []
    for start, end in zip(edges[::2].tolist(), edges[1::2].tolist()):
        if end - start >= 0.1 * letter and (not places or (start + end) / 2 - places[-1] > 0.45 * letter):
            places.append((start + end) / 2)
    return marks, len(places)


def other_spellings(rgb, words, ocr_lang):
    """{number of a word: the word it is by its marks}, where the photo contradicts the text
    and the other spelling is a word as well."""
    turkish = page_dictionaries(" ".join(word[0] for word in words), ocr_lang)[0]
    height = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)) if turkish else None
    if height is None:
        return {}
    scale = min(1.0, MARKS_LETTER_PX / height)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter = height * scale
    ink = even_ink(small, letter)
    rows, columns = ink.shape
    found, lines = {}, {}
    for number, (text, x, y, width, tall, line) in enumerate(words):
        if number and words[number - 1][0].endswith("-"):
            continue  # the rest of a word
        match = re.fullmatch(r"(\W*)([^\W\d_]{3,})([.,;:!?]?)", text)
        # The dot of an i melts into an f before it; capitals carry their marks elsewhere.
        if match and match[2][1:].islower() and match[2][0] not in "İÖÜĞIJ" and "fi" not in match[2] and not match[1]:
            seen = marks_seen(ink, (x * columns, y * rows, (x + width) * columns, (y + tall) * rows), letter)
            if seen:
                found[number] = (match[2], seen, bool(match[3]))
                lines.setdefault(line, []).append(number)

    def fits(word, seen, punctuated):
        above, below = marks_wanted(word)
        # A comma hangs below the line too.
        return above == seen[0] and (punctuated or below == seen[1])

    result = {}
    for line in lines.values():
        for number in line:
            word, seen, punctuated = found[number]
            if fits(word, seen, punctuated) or not turkish.knows(word) and mended_word(word, turkish) != word:
                continue  # right, or put right by the dictionary alone
            choices = [ACCENT_PAIRS.get(one, one) if place else one for place, one in enumerate(word)]
            if math.prod(map(len, choices)) > 4096:
                continue
            others = [other for other in map("".join, itertools.product(*choices))
                      if other != word and fits(other, seen, punctuated) and turkish.knows(other)]
            if len(others) != 1:
                continue
            (above, below), (fewer_above, fewer_below) = marks_wanted(word), marks_wanted(others[0])
            if len(fewer_above) < len(above) or fewer_below < below:
                # Not seen is not the same as not there: only where the marks of the words
                # beside it are plain to see.
                beside = sorted((abs(words[other][1] - words[number][1]), other) for other in line
                                if other != number and marks_wanted(found[other][0])[0])[:4]
                clear = sum(marks_wanted(found[other][0])[0] == found[other][1][0] for _, other in beside)
                if len(beside) < 2 or clear < 0.75 * len(beside):
                    continue
            result[number] = words[number][0].replace(word, others[0])
    return result


# ---------------------------------------------------------------------------
# Footnotes: small raised numbers or stars in the text, a rule near the foot of the page,
# and under it a note for each. Tesseract reads the small signs as quotes and question
# marks, but they stand where no quote stands, and the notes say which ones to expect.
RAISED_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
RAISED = str.maketrans("0123456789", RAISED_DIGITS)
LOWERED = str.maketrans(RAISED_DIGITS, "0123456789")
# No other star is one of these: a line may begin with an ordinary one.
STAR = "⁎"
NOTE_SIGN = rf"(?:[{RAISED_DIGITS}]{{1,3}}|{STAR}{{1,4}})"


# Letters this tall show a hairline, and the difference between a small 6 and a star.
NOTE_LETTER_PX = 30


def small_print(rgb):
    """What footnotes are looked for in: (evened ink, letter height, boxes of its marks as
    (left, top, right, bottom)), or None."""
    letter = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if letter is None:
        return None
    scale = min(1.0, NOTE_LETTER_PX / letter)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    letter *= scale
    clean = even_ink(small, letter)
    _, _, stats, _ = cv2.connectedComponentsWithStats((clean < 170).astype(np.uint8), 8)
    x, y, wide, tall, area = stats[1:].T
    return clean, letter, np.stack([x, y, x + wide, y + tall, area], axis=1).astype(np.float64)


def note_rule(letter, marks, rows):
    """The box of the rule over the footnotes, or None: a thin line of some length, with
    text above and nothing but smaller print below."""
    wide, tall = marks[:, 2] - marks[:, 0], marks[:, 3] - marks[:, 1]
    lines = marks[(wide > 6 * letter) & (tall < 0.4 * letter + 0.12 * wide) & (marks[:, 4] < 0.3 * letter * wide)]
    glyphs = marks[(tall > 0.6 * letter) & (tall < 2.2 * letter) & (wide < 2.5 * letter) & (wide > 0.1 * letter)]
    found = None
    for x0, y0, x1, y1, _ in lines[(lines[:, 1] > 0.25 * rows) & (lines[:, 3] < 0.97 * rows)]:
        near = (glyphs[:, 2] > x0 - 5 * letter) & (glyphs[:, 0] < max(x1, x0 + 20 * letter))
        above, below = glyphs[near & (glyphs[:, 3] < y0 + 0.3 * letter)], glyphs[near & (glyphs[:, 1] > y1 - 0.8 * letter)]
        if len(above) > 80 and len(below) > 5 and (
                np.percentile(below[:, 3] - below[:, 1], 30) < 0.95 * np.percentile(above[:, 3] - above[:, 1], 30)):
            # The lowest: a table above may have rules too.
            found = max(found or (0, 0), (x0, y0, x1, y1), key=lambda box: box[1])
    return found


def raised_groups(marks, letter):
    """What stands above the line right after a letter and has the size of a footnote sign, as
    (box, number of stars or 0). A small 6 ends between the foot and the middle of the letters,
    a star above their middle; quotes and apostrophes are neither."""
    tall, wide = marks[:, 3] - marks[:, 1], marks[:, 2] - marks[:, 0]
    letters = marks[(tall > 0.6 * letter) & (tall < 2.2 * letter) & (wide < 9 * letter)]
    groups = []
    for x0, y0, x1, y1, area in sorted(marks[(tall > 0.33 * letter) & (tall < 1.25 * letter) & (wide > 0.15 * letter) & (wide < 1.4 * letter)].tolist()):
        gap = x0 - letters[:, 2]
        before = letters[(gap > -0.15 * letter) & (gap < 4.5 * letter) & (letters[:, 1] < y1 + 0.3 * letter) & (letters[:, 3] > y1 + 0.3 * letter)
                         & (letters[:, 3] < y1 + 1.7 * letter)]
        if not len(before):
            continue
        # The feet of the last letters, not of a g among them.
        base = float(np.min(before[np.argsort(before[:, 2])[-4:], 3]))
        high, size = (base - y1) / letter, (y1 - y0) / letter
        star = high > 0.95 and size < 0.6 and 0.3 * letter < x1 - x0 < 0.55 * letter and area > 0.45 * (x1 - x0) * (y1 - y0)
        if not star and not (0.5 < high < 0.95 and size > 0.75):
            continue
        under = (np.minimum(marks[:, 2], x1) - np.maximum(marks[:, 0], x0) > 0.4 * (x1 - x0)) & (
            marks[:, 1] >= y1 - 0.3 * letter) & (marks[:, 1] < base - 0.1 * letter) & (marks[:, 0] != x0)
        if under.any():
            continue
        beside = next((group for group in groups if -0.2 * letter < x0 - group[2] < 0.35 * letter and abs(group[3] - y1) < 0.25 * letter
                       and bool(group[4]) == star), None)
        if beside:
            beside[:5] = min(beside[0], x0), min(beside[1], y0), max(beside[2], x1), max(beside[3], y1), beside[4] + star
        else:
            groups.append([x0, y0, x1, y1, int(star)])
    return groups


def note_labels(marks, letter, rule):
    """The number or stars in front of each note under the rule, like raised_groups."""
    tall, wide = marks[:, 3] - marks[:, 1], marks[:, 2] - marks[:, 0]
    column = marks[(marks[:, 1] > rule[3]) & (marks[:, 2] < rule[0] - 0.1 * letter) & (marks[:, 0] > rule[0] - 4.5 * letter)
                   & (tall > 0.33 * letter) & (tall < 1.25 * letter) & (wide > 0.15 * letter)]
    groups = []
    for x0, y0, x1, y1, _ in sorted(column.tolist(), key=lambda mark: (mark[1] + mark[3]) / 2):
        star = y1 - y0 < 0.65 * letter
        if groups and (y0 + y1) / 2 < groups[-1][3] and bool(groups[-1][4]) == star:
            last = groups[-1]
            last[:] = min(last[0], x0), min(last[1], y0), max(last[2], x1), max(last[3], y1), last[4] + star
        else:
            groups.append([x0, y0, x1, y1, int(star)])
    return [group for group in groups if group[4] or group[3] - group[1] > 0.75 * letter]


def read_signs(groups, clean, letter, args, directory):
    """The sign in each group, or None."""
    signs = [STAR * group[4] if group[4] else None for group in groups]
    numbers = [place for place, group in enumerate(groups) if not group[4]]
    if numbers:
        air = round(0.12 * letter)
        rows, columns = clean.shape
        patches = [(max(0, int(x0) - air), max(0, int(y0) - air), min(columns, int(x1) + air), min(rows, int(y1) + air)) for x0, y0, x1, y1, _ in (groups[place] for place in numbers)]
        read = collections.defaultdict(str)
        for i, text, *_ in read_patches(patches, clean, letter, args, 300, directory):
            read[i] += text
        for i, text in read.items():
            text = re.sub(r"[Il|]", "1", text).strip(".,;:'’*\"“”-")
            if re.fullmatch(r"\d{1,3}", text) and text[0] != "0":
                signs[numbers[i]] = text.translate(RAISED)
    return signs


def page_notes(rgb, args):
    """The signs of the footnotes on a page as (sign, box, whether it stands before a note, the
    marks between the last letter and it), boxes as parts of the page. Nothing where the
    signs in the text are not those of the notes."""
    page = small_print(rgb)
    rule = page and note_rule(page[1], page[2], len(page[0]))
    if not rule:
        return []
    clean, letter, marks = page
    rows, columns = clean.shape
    labels = note_labels(marks, letter, rule)
    raised = raised_groups(marks[marks[:, 3] < rule[1] + 0.3 * letter], letter) if labels else ()
    if not raised:
        return []
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-ocr-") as directory:
        signs = read_signs([*labels, *raised], clean, letter, args, directory)
    notes, signs = signs[:len(labels)], signs[len(labels):]
    # Notes are numbered one after the other, so a neighbor tells what an unread one is, or a half read one.
    numbers = [int(sign.translate(LOWERED)) if sign and sign[0] != STAR else None for sign in notes]
    for order in (1, -1):
        places = range(len(notes))[::order]
        for before, place in zip(places, places[1:]):
            if not numbers[before] or notes[place] and notes[place][0] == STAR:
                continue
            due = numbers[before] + order
            if due > 0 and (numbers[place] is None or str(due) != str(numbers[place]) and str(numbers[place]) in str(due)):
                numbers[place], notes[place] = due, str(due).translate(RAISED)
    found = []
    for sign, box in zip(notes, labels):
        if not sign or any(sign == other for other, *_ in found):
            continue
        places = [place for place, other in enumerate(signs) if other == sign]
        # Of a 28 that touches the letter before it, only the 8 stands alone; 11 may look like 1.
        places = places or [place for place, other in enumerate(signs) if other and other not in notes and sign[0] != STAR
                            and len(sign) > 1 and sign.endswith(other)]
        if places:
            found += [(sign, box, True), *((sign, raised[place], False) for place in places)]
    return [(sign, (x0 / columns, y0 / rows, x1 / columns, y1 / rows), None if note else marks_before((x0, y0, x1, y1), marks, letter))
            for sign, (x0, y0, x1, y1, _), note in found]


def marks_before(box, marks, letter):
    """The punctuation between the last letter and a raised sign: "", ".", ",", "”" or ".”"."""
    x0, y0, _, y1 = box
    tall = marks[:, 3] - marks[:, 1]
    line = marks[(marks[:, 0] > x0 - 6 * letter) & (marks[:, 2] < x0 + 0.2 * letter) & (marks[:, 3] > y0 - 0.2 * letter) & (marks[:, 1] < y1 + 1.2 * letter)
                 & (marks[:, 4] > 0.02 * letter ** 2)]
    letters = marks[(tall > 0.75 * letter) & (marks[:, 0] > x0 - 9 * letter) & (marks[:, 0] < x0 - 0.2 * letter)
                    & (marks[:, 3] > y1 + 0.3 * letter) & (marks[:, 3] < y1 + 1.7 * letter) & (marks[:, 1] < y1 + 0.4 * letter)]
    if not len(letters):
        return ""
    foot, end = np.min(letters[:, 3]), np.max(letters[:, 2])
    found = ""
    for left, top, right, bottom, _ in sorted(line.tolist()):
        if (left + right) / 2 < end:
            continue
        if top > foot - 0.45 * letter:
            found += "," if bottom > foot + 0.15 * letter else "."
        elif bottom < foot - 0.55 * letter and not found.endswith("”"):
            found += "”"
    return found


def with_notes(words, notes, letter):
    """The words with the raised signs in place of what Tesseract made of them. `letter` is
    the size of one as parts of the page."""
    words = list(words)
    for sign, (x0, y0, x1, y1), before in notes:
        middle = (y0 + y1) / 2
        beside = [place for place, (_, x, y, width, height, _) in enumerate(words) if y - 0.4 * letter[1] < middle < y + height]
        if before is None:
            # In front of a note: whatever stands there goes.
            line, there = None, []
            for place in beside:
                text, x, y, width, height, number = words[place]
                if x + width > x0 and x < x1 + 0.2 * letter[0]:
                    line = number
                    if x + width < x1 + 0.7 * letter[0]:
                        there.append(place)
                    else:
                        rest = re.sub(r"^[\W\d_]+", "", text)
                        words[place] = rest or text, x1 + 0.3 * letter[0], y, x + width - x1 - 0.3 * letter[0], height, number
            right = min((place for place in beside if words[place][1] >= x1), key=lambda place: words[place][1], default=None)
            if right is None:
                continue
            line = words[right][5] if line is None else line
            words[right:right] = [(sign, x0, y0, x1 - x0, y1 - y0, line)]
            words = [word for place, word in enumerate(words) if place - (place > right) not in there or place == right]
            continue
        over = [place for place in beside if words[place][1] < x1 and words[place][1] + words[place][3] > x0 + 0.2 * (x1 - x0)]
        if any(words[place][1] + words[place][3] > x1 + 0.8 * letter[0] for place in over):
            continue
        alone = [place for place in over if words[place][1] > x0 - 0.9 * letter[0]]
        holder = max((place for place in beside if place not in alone and -0.3 * letter[0] < x1 - words[place][1] - words[place][3] < x1 - x0 + 1.6 * letter[0]),
                     key=lambda place: words[place][1], default=None)
        if holder is None:
            continue
        text, x, y, width, height, line = words[holder]
        digits = sign.translate(LOWERED)
        if re.fullmatch(r"\W*\d+\W*", text):
            core = text[:-len(digits)] if len(text) > len(digits) and text.endswith(digits) and not alone else text.rstrip("”\"'’*.,")
        else:
            core = re.sub(r"[^\w\ue000-\uf8ff)\]]+$", "", re.sub(r"(?:[^\w\ue000-\uf8ff)\]]|\d)+$", "", text))
        tail = text[len(core):]
        # The photo says whether something stands there, Tesseract what it is.
        shown = "".join(next((ch for ch in tail if ch in (".,;:!?…" if mark != "”" else "'’\"”»")), mark) for mark in before)
        words[holder] = core + shown + sign, x, y, max(width, x1 - x), height, line
        words = [word for place, word in enumerate(words) if place not in alone]
    return words


def without_notes(formulas, notes):
    """The formulas without the short ones that are a footnote sign and what it hangs on."""
    signs = [box for _, box, _ in notes]
    return [formula for formula in formulas if not any(
        formula[0][0] < (x0 + x1) / 2 < formula[0][2] and formula[0][1] < (y0 + y1) / 2 < formula[0][3]
        and formula[0][2] - formula[0][0] < 5 * (x1 - x0) for x0, y0, x1, y1 in signs)]


def linked_notes(pages):
    """The pages with each footnote taken out that a sign in their text belongs to, and those
    notes as [(sign, paragraph)]. A paragraph with such signs gets {sign: number of the note}
    as "notes". A note nobody calls stays where it is."""
    pages, notes = [list(paragraphs) for paragraphs in pages], []

    def caller(sign, paragraphs):
        return next((place for place, paragraph in enumerate(paragraphs) if not {"zone", "note", "table", "pictures", "code", "contents"} & paragraph.keys()
                     and not paragraph["heading"] and sign in re.findall(NOTE_SIGN, paragraph["text"]) and sign not in paragraph.get("notes", ())), None)

    for index, paragraphs in enumerate(pages):
        for paragraph in [paragraph for paragraph in paragraphs if "note" in paragraph]:
            sign, start = paragraph["note"], len(paragraph["note"])
            if not paragraph["text"].startswith(sign):
                continue  # corrected into something else
            # The end of the page before may have taken its sentence along.
            for page in (index, index - 1)[:1 + (index > 0)]:
                place = caller(sign, pages[page])
                if place is not None:
                    pages[page][place] = dict(pages[page][place], notes={**pages[page][place].get("notes", {}), sign: len(notes)})
                    start += len(paragraph["text"][start:]) - len(paragraph["text"][start:].lstrip())
                    kept = {key: cut_front(paragraph, start, key)[1] for key in ("styles", "doubts", "colors") if key in paragraph}
                    notes.append((sign, dict(paragraph, text=paragraph["text"][start:], left=0, first=0, before=0, tabs=[], align="both", **kept)))
                    paragraphs[:] = [other for other in paragraphs if other is not paragraph]
                    break
    return pages, notes


def plain_sign(sign):
    return sign.translate(LOWERED).replace(STAR, "*")


# ---------------------------------------------------------------------------
# Editable text: rebuild lines, paragraphs, headings, lists and tab stops from
# the OCR words, then write them as a DOCX, with the figures where they were.

# A4 with 2 cm margins, in twentieths of a point (twips).
DOCX_PAGE = (11906, 16838)
DOCX_MARGIN = 1134
DOCX_TEXT_WIDTH = DOCX_PAGE[0] - 2 * DOCX_MARGIN
DOCX_FONT_PT = 11
DOCX_LANGUAGES = {"tur": "tr-TR", "eng": "en-US", "deu": "de-DE", "fra": "fr-FR", "spa": "es-ES",
                  "ita": "it-IT", "por": "pt-PT", "nld": "nl-NL", "rus": "ru-RU"}
# Glyphs that start a list item, and what Tesseract reads small ones as.
BULLETS = set("■□▪▫●○◦•◆◇►▶➢✓✔*–—-")
BULLET_LOOKALIKES = set("mMeo)=«»>")
SPECKS = set(".,:;'`´·‚")
ENUMERATOR = re.compile(r"(\d{1,3}(?:[.,]\d{1,3})*|[a-zçğıöşü]|[ivx]{1,5})[.)]?", re.IGNORECASE)
PAGE_NUMBER = re.compile(r"[.,:;…·'‘’]*(\d{1,4}|[ivxlc]{1,7})", re.IGNORECASE)
LEADER = re.compile(r"[.,:;·…_\-–]{2,}|[.…]")
RULE_TOKEN = re.compile(r"[|=<>{}\[\]~_^`\\/]+")
DESCENDERS = set("gjpqyşçğ,;()[]{}|/")
XML_FORBIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def leader_junk(token):
    """Dot leaders read as letters: '....ssscessseecs', 'essmaesessenezer', 'eee'."""
    if LEADER.fullmatch(token):
        return True
    letters = token.strip(".,:;…·«»")
    if len(token) >= 10 and re.search(r"\.{3,}|…", token) and len(letters) >= 6:
        return True
    # No word has the same letter three times running; leaders do it constantly.
    if len(letters) >= 8 and re.search(r"(\w)\1\1", letters):
        return True
    # 'ee', 'eee.': the tail of a leader. Lowercase roman numerals are page numbers.
    if re.fullmatch(r"([a-zçğöşü])\1+\.?", token) and token[0] not in "ivxlc":
        return True
    return len(letters) >= 20 and max(map(letters.count, set(letters))) / len(letters) >= 0.3


def strip_leader(token):
    """'Doğruluğu......' -> 'Doğruluğu', '....sss' -> ''."""
    if FORMULA_MARKS.search(token):
        return token
    prefix = re.split(r"\.{2,}|…", token, maxsplit=1)[0]
    if prefix != token:
        return "" if not prefix or leader_junk(prefix) else prefix
    return "" if leader_junk(token) else token


def page_skew(lines):
    """Slope of the text lines (dy/dx), from bottoms of words without descenders."""
    slopes = []
    for words in lines:
        clean = [((w["x0"] + w["x1"]) / 2, w["y1"]) for w in words
                 if len(w["text"]) >= 2 and not DESCENDERS & set(w["text"])]
        if len(clean) < 4:
            continue
        xs, ys = zip(*clean)
        if max(xs) - min(xs) < 100:
            continue
        mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
        spread = sum((x - mean_x) ** 2 for x in xs)
        slopes.append(sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / spread)
    if len(slopes) < 3:
        return 0.0
    slope = statistics.median(slopes)
    return slope if abs(slope) < 0.08 else 0.0


def snap_groups(values, tolerance):
    """Map each value to the median of its group of near neighbors."""
    groups = []
    for value in sorted(values):
        if groups and value - groups[-1][-1] <= tolerance:
            groups[-1].append(value)
        else:
            groups.append([value])
    return {value: statistics.median(group) for group in groups for value in group}


def measure_line(line):
    words = line["words"]
    line["x0"] = min(w["x0"] for w in words)
    line["x1"] = max(w["x1"] for w in words)
    line["y0"] = min(w["y0"] for w in words)
    line["y1"] = max(w["y1"] for w in words)
    line["height"] = statistics.median(w["y1"] - w["y0"] for w in words)
    line["mid"] = statistics.median((w["y0"] + w["y1"]) / 2 for w in words)
    return line


def text_lines(words, size, styles=()):
    """Tesseract's lines with word boxes in pixels, turned level."""
    grouped = {}
    for index, ((text, left, top, width, height, key), style) in enumerate(itertools.zip_longest(words, styles, fillvalue="")):
        grouped.setdefault(key, []).append({
            "index": index, "text": text, "style": re.match("[bi]*", style)[0], "doubt": "?" * ("?" in style.partition("~")[0]), "color": style.partition("~")[0].partition("#")[2],
            "hint": style.partition("~")[2], "x0": left * size[0], "y0": top * size[1],
            "x1": (left + width) * size[0], "y1": (top + height) * size[1]})
    skew = page_skew(list(grouped.values()))
    for line in grouped.values():
        for word in line:
            # Undo the tilt of the lines and the drift of the margins together.
            dx = skew * (word["y0"] + word["y1"]) / 2
            dy = -skew * (word["x0"] + word["x1"]) / 2
            word["x0"] += dx
            word["x1"] += dx
            word["y0"] += dy
            word["y1"] += dy
    lines = [measure_line({"block": key[1], "late": key[0] == OVERLOOKED, "words": sorted(line, key=lambda w: w["x0"])})
             for key, line in grouped.items()]
    # What was read on its own afterwards goes back to the nearest text on its row.
    for line in [line for line in lines if line["late"]]:
        row = [other for other in lines if not other["late"]
               and abs(other["mid"] - line["mid"]) < 0.7 * max(other["height"], line["height"])]
        if row:
            partner = min(row, key=lambda other: max(other["x0"] - line["x1"], line["x0"] - other["x1"]))
            partner["words"] = sorted(partner["words"] + line["words"], key=lambda w: w["x0"])
            measure_line(partner)
            line["words"] = []
    lines = [line for line in lines if line["words"]]
    # 'EXAMPLE 12' in the margin, read as a column of its own: it opens the line beside it.
    long_lines = [line for line in lines if line["x1"] - line["x0"] > 0.4 * size[0]]
    margin = statistics.median(line["x0"] for line in long_lines) if len(long_lines) >= 4 else 0
    for line in lines:
        if len(line["words"]) <= 3 and line["x1"] < margin:
            row = [other for other in lines if other["words"] and other["block"] != line["block"]
                   and abs(other["x0"] - margin) < 1.5 * line["height"]
                   and abs(other["mid"] - line["mid"]) < 0.5 * max(other["height"], line["height"])]
            if row and re.search(r"\d$", line["words"][-1]["text"]):
                row[0]["words"][:0] = line["words"]
                measure_line(row[0])
                line["words"] = []
    lines = [line for line in lines if line["words"]]
    # Tesseract sometimes reads a column of section numbers, or of page numbers, as
    # a block of its own; put each number back into the line it belongs to.
    for line in lines:
        if not line["words"] or len(line["words"]) > 2 or line["x1"] - line["x0"] >= 0.08 * size[0]:
            continue
        row = [other for other in lines if other["words"] and other is not line and other["block"] != line["block"]
               and abs(other["mid"] - line["mid"]) < 0.5 * max(other["height"], line["height"])]
        after = [other for other in row if 0 <= other["x0"] - line["x1"] < 0.25 * size[0]]
        before = [other for other in row if 0 <= line["x0"] - other["x1"]]
        if after:
            partner = min(after, key=lambda other: other["x0"] - line["x1"])
            partner["words"][:0] = line["words"]
        elif before:
            partner = min(before, key=lambda other: line["x0"] - other["x1"])
            partner["words"].extend(line["words"])
        else:
            continue
        line["words"] = []
        measure_line(partner)
    return [line for line in lines if line["words"]]


def take_running_heads(lines, size, body, pitch):
    """Remove the running head and the page number from a page's lines and return them
    as (zone, text, align, words): they belong in Word's header and footer, not in the text."""
    taken = []
    for zone in ("header", "footer"):
        if len(lines) < 3:
            break
        order = sorted(lines, key=lambda line: line["mid"], reverse=zone == "footer")
        first = order[0]
        # A photo often shows a strip of the page only, so it is the gap that counts.
        beside = [line for line in order[1:] if abs(line["mid"] - first["mid"]) < 0.7 * body]
        others = [line for line in order[1:] if line not in beside]
        # A lone Roman numeral at the bottom is a page number however close it stands.
        numeral = zone == "footer" and len(first["words"]) == 1 and re.fullmatch("[ivxl]{1,7}", first["words"][0]["text"])
        if numeral:
            beside = []
        elif not others or abs(others[0]["mid"] - first["mid"]) < 1.4 * pitch:
            continue
        depth = first["mid"] / size[1]
        if (depth if zone == "header" else 1 - depth) > 0.15:
            continue
        found = sorted([word for line in [first] + beside for word in line["words"]], key=lambda word: word["x0"])
        texts = [word["text"].strip(".,-–—|") for word in found]
        numbered = [bool(re.fullmatch(r"\d{1,4}|[ivxlc]{1,7}", text)) for text in texts]
        # 'xii Önsöz', 'Önsöz xi', a lone '311'; or a title the photo cut in two.
        cut = zone == "header" and len(found) <= 2 and found[0]["x0"] <= 0.012 * size[0]
        if not cut and (len(found) > 9 or not (numbered[0] or numbered[-1]) or numbered.count(True) > 1
                        or first["height"] > 1.5 * body):
            continue
        # The end of a sentence, and a speck beside it that looks like a number.
        if not cut and len(found) > 1 and found[1]["text"][0].islower() and not numbered[-1] and re.search(r"\w[.:;,]$", found[-1]["text"]):
            continue
        middle = (found[0]["x0"] + found[-1]["x1"]) / 2 / size[0]
        taken.append((zone, " ".join(word["text"] for word in found),
                      "left" if middle < 0.4 else "right" if middle > 0.6 else "center", found))
        lines[:] = [line for line in lines if line is not first and line not in beside]
    return taken


def style_spans(text, words, key="style"):
    """Where in a paragraph's text its bold and italic words ended up: (start, end, style).
    Or, by another `key`, its doubtful ones."""
    spans, place = [], 0
    for word in words:
        token = strip_leader(word["text"])
        # Close by, or not at all: a mended or dropped word must not drag the rest along.
        found = next((text.find(part, place, place + len(part) + 30) for part in (token, token[:-1])
                      if part and (part == token or token.endswith("-"))
                      and text.find(part, place, place + len(part) + 30) >= 0), None)
        if found is None:
            continue
        end = found + len(token if text.startswith(token, found) else token[:-1])
        if word[key]:
            if spans and spans[-1][2] == word[key] and not text[spans[-1][1]:found].strip(" "):
                found = spans.pop()[0]
            spans.append((found, end, word[key]))
        place = end
    return spans


def odd_places(text, formulas):
    """What cannot be right whatever the words say: (start, end, "?") of brackets and quotes
    without their other half, 'biri-NE', a bar after a full stop."""
    found = [match.span() for match in re.finditer(r"(?<!\w)[a-zçğıöşü]+-[A-ZÇĞİÖŞÜ]\w*|(?<=[.!?])\||(?<=[a-zçğıöşü] )O(?= [a-zçğıöşü])", text)]
    opened, quoted = [], False
    for place, ch in enumerate(text):
        number = ord(ch) - FORMULA_MARK
        inside = formulas[number][2] if 0 <= number < len(formulas) else ch
        quoted = quoted or "`" in inside or ch in "“\"„«"
        if ch == "”" and not quoted or inside != ch and re.search(r'"|\\prime \\prime|”', inside) and not quoted:
            found.append((place, place + 1))
        for bracket in re.findall(r"[()\[\]]", re.sub(r"\\(?:left|right) ?[()\[\]]", "", inside)):
            if bracket in "([":
                opened.append(place)
            elif opened:
                opened.pop()
            # 'a)' and '1)' count something.
            elif not re.search(r"(?:^|\s)\w{1,3}$", text[:place]):
                found.append((place, place + 1))
    return [(start, end, "?") for start, end in found + [(place, place + 1) for place in opened]]


def merged_doubts(*lists):
    result = []
    for start, end, _ in sorted(span for spans in lists for span in spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]), "?")
        else:
            result.append((start, end, "?"))
    return result


def word_box(words, size):
    """Where these words stand on the page, in fractions of it."""
    return [min(word["x0"] for word in words) / size[0], min(word["y0"] for word in words) / size[1],
            max(word["x1"] for word in words) / size[0], max(word["y1"] for word in words) / size[1]]


def picture_paragraphs(figures, size, text_left, text_right, words):
    """A paragraph for each row of figures, as (its top in pixels, paragraph)."""
    unit = DOCX_TEXT_WIDTH / max(1.0, text_right - text_left)
    rows = []
    for (x0, y0, x1, y1), data, labels in sorted(figures, key=lambda figure: figure[0][1]):
        figure = {"x0": x0 * size[0], "x1": x1 * size[0], "y0": y0 * size[1], "y1": y1 * size[1], "data": data,
                  "about": FORMULA_MARKS.sub("", " ".join(words[i][0] for i in labels)).strip()}
        # Side by side on the page, side by side in the document.
        if rows and min(figure["y1"], rows[-1][-1]["y1"]) - max(figure["y0"], rows[-1][-1]["y0"]) > 0.5 * min(
                figure["y1"] - figure["y0"], rows[-1][-1]["y1"] - rows[-1][-1]["y0"]):
            rows[-1].append(figure)
        else:
            rows.append([figure])
    result = []
    for row in rows:
        row.sort(key=lambda figure: figure["x0"])
        width = sum(figure["x1"] - figure["x0"] for figure in row) * unit
        tall = max(figure["y1"] - figure["y0"] for figure in row) * unit
        shrink = min(1.0, (DOCX_TEXT_WIDTH - 300 * (len(row) - 1)) / width, 0.8 * (DOCX_PAGE[1] - 2 * DOCX_MARGIN) / tall)
        pictures = [{"data": figure["data"], "about": figure["about"],
                     "size": [round((figure[b] - figure[a]) * unit * shrink) for a, b in (("x0", "x1"), ("y0", "y1"))]}
                    for figure in row]
        middle = ((row[0]["x0"] + row[-1]["x1"]) / 2 - text_left) * unit / DOCX_TEXT_WIDTH
        align = None if middle < 0.35 else "right" if middle > 0.7 else "center"
        result.append((min(figure["y0"] for figure in row), {
            "text": "", "pictures": pictures, "heading": 0, "formulas": (), "align": align, "left": 0,
            "first": 0, "before": 6, "tabs": [], "box": [
                min(figure["x0"] for figure in row) / size[0], min(figure["y0"] for figure in row) / size[1],
                max(figure["x1"] for figure in row) / size[0], max(figure["y1"] for figure in row) / size[1]]}))
    return result


def table_paragraphs(tables, size, text_left, text_right, formulas):
    """Tables for docx_table, as (top in pixels, paragraph)."""
    unit = DOCX_TEXT_WIDTH / max(1.0, text_right - text_left)
    result = []
    for table in tables:
        if "code" in table:
            result.append((table["box"][1] * size[1], {
                "text": table["code"], "code": True, "heading": 0, "formulas": formulas, "align": None, "first": 0, "before": 6, "tabs": [],
                "left": 0, "styles": [], "doubts": [tuple(span) for span in table["doubts"]], "hints": [], "colors": [],
                "box": table["box"], "words": table["words"]}))
            continue
        letter = table["letter"]
        x0, y0, x1, _ = (side * full for side, full in zip(table["box"], (size[0], size[1]) * 2))
        scale = (x1 - x0) * unit / sum(table["columns"])
        widths = [width * scale for width in table["columns"]]
        # The cells were measured on a smaller copy of the page.
        grain = (x1 - x0) / sum(table["columns"])
        rows = []
        for row in table["rows"]:
            cells = []
            for cell in row:
                texts, spans, doubts, boxes, inks = [], [], [], [], []
                for line, wraps in cell["lines"]:
                    if texts and wraps:
                        cut = re.search(r"\w-$", texts[-1]) and re.match(r"[a-zçğıöşü]", line["text"])
                        texts[-1] = texts[-1][:-1] + line["text"] if cut else f"{texts[-1]} {line['text']}"
                    elif line["text"]:
                        texts.append(line["text"])
                        spans.append([])
                        doubts.append([])
                        boxes.append([1.0, 1.0, 0.0, 0.0])
                        inks.append([])
                    if line["text"]:
                        boxes[-1] = [side(old, line[name] * grain / full) for side, old, name, full in
                                     zip((min, min, max, max), boxes[-1], ("x0", "y0", "x1", "y1"), (size[0], size[1]) * 2)]
                    if line["text"] and line.get("color"):
                        inks[-1].append((len(texts[-1]) - len(line["text"]), len(texts[-1]), line["color"]))
                    if line["text"] and line.get("doubt"):
                        doubts[-1].append((len(texts[-1]) - len(line["text"]), len(texts[-1]), "?"))
                    if line["text"] and line.get("style"):
                        spans[-1].append((len(texts[-1]) - len(line["text"]), len(texts[-1]), line["style"]))
                cells.append(dict(cell, texts=texts, styles=spans, doubts=doubts, boxes=boxes, colors=inks, align=None))
            rows.append(cells)
        # Columns line up at one side or in the middle; a header may differ from them.
        for column in range(len(widths)):
            stack = [cell for cells in rows for cell in cells
                     if cell["column"] == column and cell["span"] == 1 and cell["lines"]]
            body = None
            for group in (stack[1:], stack[:1]) if len(stack) > 2 else (stack,):
                sides = [(min(line["x0"] for line, _ in cell["lines"]) - cell["x0"],
                          cell["x1"] - max(line["x1"] for line, _ in cell["lines"])) for cell in group]
                if not sides:
                    continue
                lefts, rights = zip(*sides)
                middles = sum(abs(left - right) <= max(2 * letter, 0.35 * (left + right)) for left, right in sides)
                if body and (body[0] is None and abs(lefts[0] - body[1]) < 0.8 * letter
                             or body[0] == "right" and abs(rights[0] - body[2]) < 0.8 * letter):
                    align = body[0]  # the header stands right above its column
                elif max(lefts) - min(lefts) < 0.6 * letter and max(rights) - min(rights) > 3 * letter:
                    align = None
                elif max(rights) - min(rights) < 0.35 * letter and max(lefts) - min(lefts) > 0.8 * letter:
                    align = "right"
                elif middles >= 0.8 * len(sides) and max(lefts) > 1.5 * letter:
                    align = "center"
                elif max(rights) - min(rights) <= 0.8 * letter < max(lefts) - min(lefts) or (
                        len(sides) == 1 and rights[0] < 1.5 * letter and lefts[0] > 3 * letter):
                    align = "right"
                else:
                    align = None
                body = align, statistics.median(lefts), statistics.median(rights)
                for cell in group:
                    cell["align"] = align
            # Room for the longest line, so that it does not wrap where it did not before.
            longest = max((len(text) for cell in stack for text in cell["texts"]
                           if not any(wraps for _, wraps in cell["lines"])), default=0)
            widths[column] = max(widths[column], longest * 10 * DOCX_FONT_PT + 260)
        shrink = min(1.0, DOCX_TEXT_WIDTH / sum(widths))
        widths = [round(width * shrink) for width in widths]
        room = DOCX_TEXT_WIDTH - sum(widths)
        centered = abs((x0 + x1) / 2 - (text_left + text_right) / 2) < 0.04 * (text_right - text_left)
        result.append((y0, {
            "text": "", "heading": 0, "formulas": formulas, "align": "center" if centered else None, "first": 0,
            "left": min(max(0, room), max(0, round((x0 - text_left) * unit))), "before": 6, "tabs": [],
            "table": {"rows": rows, "widths": widths}, "box": table["box"], "words": table["words"]}))
    return result


def take_titles(lines, figures, size, body):
    """The title of a picture that stands beside text shares its row with a line of that
    text. Takes the titles out of the lines; returns [(figure number, words)]."""
    titles = []
    for number, (box, *_) in enumerate(figures):
        x0, y0, x1, y1 = (side * full for side, full in zip(box, (*size, *size)))
        for before in (True, False):
            def beside(words):
                return words[-1]["x1"] <= x0 + body if before else words[0]["x0"] >= x1 - body
            if sum(y0 < line["mid"] < y1 and beside(line["words"]) for line in lines) < 2:
                continue
            for line in lines:
                if not y0 - 2.6 * body < line["mid"] < y0 + 0.3 * body:
                    continue
                words = line["words"]
                cut = max(range(1, len(words)), key=lambda i: words[i]["x0"] - words[i - 1]["x1"], default=0)
                for place in [cut] if cut else []:
                    text, title = (words[:place], words[place:]) if before else (words[place:], words[:place])
                    if (words[place]["x0"] - words[place - 1]["x1"] > 0.8 * body and beside(text) and len(title) <= 8
                            and title[0]["x0"] > x0 - 1.5 * body and title[-1]["x1"] < x1 + 1.5 * body):
                        line["words"] = text
                        line.update(measure_line(line))
                        titles.append((number, title))
    return titles


def order_beside(lines, boxes, body):
    """Tesseract reads the text beside a picture or a table in any order. Where a clean cut
    goes between them the left side comes first, each from top to bottom. Sorts the lines;
    returns [items as they follow each other] for each such place, an item being a line
    or the number of a box (x0, y0, x1, y1)."""
    items = [{"x0": line["x0"], "x1": line["x1"], "y0": line["mid"] - 0.25 * body, "y1": line["mid"] + 0.25 * body, "item": line} for line in lines]
    for number, (x0, y0, x1, y1) in enumerate(boxes):
        # Its title may share a row with the text beside it.
        near = [middle for left, right, middle in [(line["x0"], line["x1"], line["mid"]) for line in lines if len(line["words"]) <= 8]
                + [(a, c, (b + d) / 2) for a, b, c, d in boxes if d - b < 2 * body]
                if y0 - 2.6 * body < middle < y0 + 0.3 * body and left > x0 - 1.5 * body and right < x1 + 1.5 * body]
        items.append({"x0": x0 + 0.5 * body, "x1": x1 - 0.5 * body, "y0": y0 + 0.3 * body, "y1": y1 - 0.3 * body, "item": number,
                      "top": min([y0 + 0.3 * body] + [middle - 0.25 * body for middle in near])})

    def runs(items, start, end):
        """Groups with nothing but paper between them."""
        result, last = [], -math.inf
        for item in sorted(items, key=lambda item: item.get(start, item["y0"])):
            if item.get(start, item["y0"]) > last:
                result.append([])
            result[-1].append(item)
            last = max(last, item[end])
        return result

    def has_box(items):
        return any(isinstance(item["item"], int) for item in items)

    def columns(items):
        result = []
        for column in runs(items, "x0", "x1"):
            if result and not has_box(column) and not has_box(result[-1]):
                result[-1] += column
            else:
                result.append(column)
        return result

    def ordered(items):
        sides = columns(items)
        if len(sides) > 1:
            return [item for side in sides for item in ordered(side)]
        rows = runs(items, "y0", "y1")
        if len(rows) > 1:
            return [item for row in rows for item in ordered(row)]
        return sorted(items, key=lambda item: item["y0" if has_box(items) else "x0"])

    result = []
    for band in runs(items, "top", "y1"):
        beside = [item for item in band if not isinstance(item["item"], int)]
        if not beside or not has_box(band) or len(columns(band)) < 2:
            continue
        places = [i for i, line in enumerate(lines) if any(line is item["item"] for item in beside)]
        # Two columns of text, and the picture in one of them, are another matter.
        if places[-1] - places[0] + 1 != len(places):
            continue
        found = [item["item"] for item in ordered(band)]
        lines[places[0]:places[-1] + 1] = [item for item in found if not isinstance(item, int)]
        result.append(found)
    return result


def page_paragraphs(words, size, formulas=(), figures=(), tables=(), styles=(), part=None):
    """Paragraphs of one page, with indents and tab stops in twips of the DOCX text width.
    Of a page in columns, only those in this `part`."""
    if part is None and any(column_part(word) is not None for word in words or ()):
        return column_paragraphs(words, size, formulas, figures, tables, styles)
    every_word = words
    # The labels of a figure are in its picture, the words of a table in its cells.
    inside = {i for figure in figures for i in figure[2]} | {i for table in tables for i in table["words"]}
    numbers = [i for i, word in enumerate(words or ()) if i not in inside and column_part(word) == part]
    words = [words[i] for i in numbers]
    styles = [styles[i] for i in numbers if i < len(styles)]

    picture_titles = []

    def title_paragraphs(text_left, text_right):
        for number, found in picture_titles:
            x0, y0, x1, _ = figures[number][0]
            middle = ((x0 + x1) / 2 * size[0] - text_left) / (text_right - text_left)
            text = " ".join(word["text"] for word in found)
            yield y0 * size[1] - 1, {
                "text": text, "heading": 0, "formulas": formulas, "align": None if middle < 0.35 else "right" if middle > 0.7 else "center",
                "left": 0, "first": 0, "before": 6, "tabs": [], "styles": style_spans(text, found),
                "doubts": style_spans(text, found, "doubt"), "hints": style_spans(text, found, "hint"),
                "colors": style_spans(text, found, "color"), "box": word_box(found, size),
                "words": list(dict.fromkeys(numbers[word["index"]] for word in found))}

    def blocks(text_left, text_right):
        return sorted(picture_paragraphs(figures, size, text_left, text_right, every_word)
                      + list(title_paragraphs(text_left, text_right)) + table_paragraphs(tables, size, text_left, text_right, formulas), key=lambda block: block[0])

    if not words:
        return [paragraph for _, paragraph in blocks(0.1 * size[0], 0.9 * size[0])]
    lines = text_lines(words, size, styles)
    body = max(1.0, statistics.median(w["y1"] - w["y0"] for line in lines for w in line["words"]))
    # A page number glued to its dot leader ('.......311', 'Doğruluğu....372')
    # gets a box of its own at the right end, so it can become a tab stop.
    for line in lines:
        split = []
        for word in line["words"]:
            glued = re.fullmatch(r"(.*?)(?:\.{2,}|…)[.…·,\s]*(\d{1,4}|[ivxlc]{1,7})", word["text"])
            if not glued:
                split.append(word)
                continue
            title, number = glued.groups()
            right = dict(word, text=number, x0=max(word["x0"], word["x1"] - 0.6 * body * len(number)))
            if title:
                split.append(dict(word, text=title, x1=word["x0"] + 0.6 * body * len(title)))
            split.append(right)
        line["words"] = split
    # Noise: table rules and diagram arrows, crumbs cut by the photo's edge, big
    # blobs read as a letter or two, and dot leaders, read as dots, as garbage or
    # as a short word stretched across the whole gap. Without them a leader's gap
    # shows, and the page number after it becomes a tab stop.
    for line in lines:
        line["words"] = [w for w in line["words"]
                         if FORMULA_MARKS.search(w["text"]) or w["text"].startswith(BLANK) or not RULE_TOKEN.fullmatch(w["text"]) and strip_leader(w["text"])
                         and w["x1"] - w["x0"] <= 1.5 * max(body, w["y1"] - w["y0"]) * max(2, len(w["text"]))
                         and not (len(w["text"]) <= 3 and (w["x0"] <= 0.01 * size[0]
                                                           or w["x1"] >= 0.99 * size[0]))
                         and not (w["y1"] - w["y0"] > 2.5 * body and len(w["text"]) <= 2)
                         # What the upper edge of the photo cuts through.
                         and not (w["y0"] <= 0.002 * size[1] and len(w["text"]) <= 6 and w["y1"] - w["y0"] < 0.95 * body)]
        # A speck behind the end of a line looks like a comma.
        while len(line["words"]) > 1:
            last, before = line["words"][-1], line["words"][-2]
            if not (last["text"] in SPECKS and max(last["x1"] - last["x0"], last["y1"] - last["y0"]) < 0.5 * body and last["x0"] - before["x1"] > body):
                break
            line["words"].pop()
    lines = [measure_line(line) for line in lines if line["words"]]
    if not lines:
        return [paragraph for _, paragraph in blocks(0.1 * size[0], 0.9 * size[0])]
    rows = sorted(line["mid"] for line in lines)
    steps = [b - a for a, b in zip(rows, rows[1:]) if 0.7 * body < b - a < 2.5 * body]
    running = take_running_heads(lines, size, body, statistics.median(steps) if steps else 1.5 * body) if part is None else []
    picture_titles += take_titles(lines, figures, size, body)
    tab_gap = max(2.5 * body, 0.04 * size[0])

    def core_right(line):
        """Where a line ends without specks trailing it; page numbers count."""
        words = line["words"]
        end = len(words)
        while (end > 1 and words[end - 1]["x0"] - words[end - 2]["x1"] > tab_gap
               and not PAGE_NUMBER.fullmatch(words[end - 1]["text"])):
            end -= 1
        return words[end - 1]["x1"]

    # The edges of the pages below look like a 1 behind the end of a line, and like no other number.
    ones = [line for line in lines if len(line["words"]) > 3 and line["words"][-1]["text"] == "1" and line["words"][-1]["x0"] - line["words"][-2]["x1"] > 0.7 * body]
    ends = [line["words"][-1] for line in lines if len(line["words"]) > 3 and not any(line is other for other in ones)]
    ends += [line["words"][-2] for line in ones]
    if len(ones) >= 2 and all(line["words"][-1]["x0"] > max(word["x1"] for word in ends) for line in ones) and not any(
            PAGE_NUMBER.fullmatch(word["text"]) for word in ends):
        for line in ones:
            line["words"].pop()
            line.update(measure_line(line))
    wide = [line for line in lines if len(line["words"]) >= 2] or lines
    rights = sorted(core_right(line) for line in wide)
    text_right = rights[int(0.9 * (len(rights) - 1))]
    span = max(line["x1"] for line in wide) - min(line["x0"] for line in wide)
    long_lines = [line for line in wide if line["x1"] - line["x0"] >= 0.5 * span] or wide
    # The text beside a picture has a margin of its own.
    long_lines = [line for line in long_lines
                  if not any(box[1] * size[1] < line["mid"] < box[3] * size[1] for box, *_ in figures)] or long_lines
    text_left = statistics.median(line["x0"] for line in long_lines)
    # Specks past the right margin come from the book's edge or the next page.
    # A line that simply runs on that far is a long line on a page of short ones.
    for line in lines:
        words = line["words"]
        end = next((i for i, w in enumerate(words) if w["x0"] >= text_right + 1.5 * body
                    and not FORMULA_MARKS.search(w["text"])
                    and (i == 0 or w["x0"] - words[i - 1]["x1"] > 1.5 * body)), len(words))
        line["words"] = words[:end]
    # So does a sign that stands alone far left of the text.
    for line in lines:
        # Nor does a sign the size of a fingerprint belong in front of one.
        if len(line["words"]) > 3 and line["words"][0]["text"] in ("©", "®", "°") and line["words"][0]["x1"] < text_left - 0.3 * body:
            line["words"].pop(0)
    lines = [measure_line(line) for line in lines if line["words"] and not (
        len(long_lines) > 2 and len(line["words"]) == 1 and len(line["words"][0]["text"]) == 1
        and not FORMULA_MARKS.search(line["words"][0]["text"]) and line["words"][0]["x1"] < text_left - 6 * body)]
    text_width = max(text_right - text_left, 0.2 * size[0])
    pictures = blocks(text_left, text_right)
    beside = order_beside(lines, [[side * full for side, full in zip(block["box"], (*size, *size))] for _, block in pictures], body)
    spaces = [b["x0"] - a["x1"] for line in lines for a, b in zip(line["words"], line["words"][1:])]
    label_gap = max(1.8 * (statistics.median(spaces) if spaces else 0.3 * body), 0.7 * body)

    def twips(x):
        return round((x - text_left) / text_width * DOCX_TEXT_WIDTH / 20) * 20

    # A bullet or a number set apart from its text is a label; the rest splits into
    # segments at wide gaps: table columns, page numbers in a table of contents.
    for line in lines:
        first = line["words"][0]
        line["label"] = None
        if len(line["words"]) >= 2 and line["words"][1]["x0"] - first["x1"] >= label_gap and (
                first["text"] in BULLETS | BULLET_LOOKALIKES or ENUMERATOR.fullmatch(first["text"])):
            line["label"] = first["text"]
        if len(line["words"]) >= 2 and re.fullmatch(NOTE_SIGN, first["text"]):
            line["label"] = first["text"]
        rest = line["words"][1:] if line["label"] else line["words"]
        segments = [[rest[0]]]
        for a, b in zip(rest, rest[1:]):
            if b["x0"] - a["x1"] > tab_gap:
                segments.append([])
            segments[-1].append(b)
        line["segments"] = segments
        line["label_tab"] = bool(line["label"]) and rest[0]["x0"] - first["x1"] > tab_gap

    # '... yazılmış, | 12 kitaptan oluşan', and '12 kitaptan' at the beginning: the only number on the page counts nothing.
    numbered = [line for line in lines if line["label"] and re.match(r"\d", line["label"])]
    for before, line in zip([None] + lines, lines):
        if (line["label"] and line["label"].isdigit() and re.match(r"[a-zçğıöşü]{2}", line["words"][1]["text"]) and (
                len(numbered) == 1 or before and not before["label"]
                and before["x1"] >= text_right - 2.5 * body and re.search(r"[\w,’']$", before["words"][-1]["text"]))):
            line["label"], line["label_tab"] = None, False
            line["segments"][0][:0] = line["words"][:1]

    # 'FLEXIBILITY    This book has been...': a wide gap after a heading that runs into
    # its paragraph is no column, unless a line next to it starts there as well.
    for position, line in enumerate(lines):
        if (len(line["segments"]) != 2 or line["label"] or len(line["segments"][1]) < 4
                or line["x1"] < text_right - 2.5 * body):
            continue
        start = line["segments"][1][0]["x0"]
        around = lines[max(0, position - 2):position] + lines[position + 1:position + 3]
        if not any(abs(segment[0]["x0"] - start) <= 0.8 * body for other in around for segment in other["segments"]):
            line["segments"] = [line["segments"][0] + line["segments"][1]]

    # A lookalike is a bullet when the page uses it more than once, or when the
    # next line hangs under the text rather than under it.
    lookalikes = collections.Counter(line["label"].lower() for line in lines
                                     if line["label"] in BULLET_LOOKALIKES)
    for line, following in zip(lines, lines[1:] + [None]):
        if line["label"] in BULLET_LOOKALIKES and lookalikes[line["label"].lower()] < 2:
            hangs = (following is not None
                     and abs(following["x0"] - line["words"][1]["x0"]) <= 0.8 * body
                     and following["x0"] - line["x0"] > 0.8 * body)
            if not hangs:
                line["label"] = None
                line["label_tab"] = False
                line["segments"][0][:0] = line["words"][:1]
    # The same glyph where the page's bullets stand is one too, however close its text.
    bullet_lefts = [line["x0"] for line in lines if line["label"] in BULLETS | BULLET_LOOKALIKES]
    bullet_glyphs = set(lookalikes) | BULLETS
    for line in lines:
        token = line["words"][0]["text"]
        glyph = token.lower() in bullet_glyphs or (len(token) == 1 and not token.isalnum()
                                                   and not FORMULA_MARKS.match(token))
        if (not line["label"] and len(line["words"]) >= 2 and glyph
                and any(abs(line["x0"] - x) <= 0.8 * body for x in bullet_lefts)):
            line["label"] = token
            line["segments"] = [s for s in [line["segments"][0][1:]] + line["segments"][1:] if s]

    # The numbers of a bold row in a table of contents are too short to have been noticed.
    for line in lines:
        titles = [word for word in line["words"] if sum(ch.isalpha() for ch in word["text"]) >= 3]
        if titles and all("b" in word["style"] for word in titles):
            for word in line["words"]:
                if re.fullmatch(r"[\d.]+", word["text"]) and "b" not in word["style"]:
                    word["style"] = "b" + word["style"]

    # Snap every left edge to its neighbors so equal indents come out equal.
    snap = snap_groups([line["x0"] for line in lines]
                       + [line["words"][1]["x0"] for line in lines if line["label"]]
                       + [s[0]["x0"] for line in lines for s in line["segments"]], 0.8 * body)
    pitches = [b["y0"] - a["y0"] for a, b in zip(lines, lines[1:]) if 0 < b["y0"] - a["y0"] < 2.5 * body]
    pitch = statistics.median(pitches) if pitches else 1.5 * body
    margin_left = min(set(snap.values()), key=lambda value: abs(value - text_left))

    # Beside a figure the text ends where its neighbors end, not at the margin.
    for line in lines:
        line["right"] = text_right
        for x0, y0, _, y1 in [figure[0] for figure in figures] + [table["box"] for table in tables]:
            ends = [other["x1"] for other in lines
                    if y0 * size[1] < other["mid"] < y1 * size[1] and other["x1"] <= x0 * size[0]]
            # The picture keeps its distance from the line above it, too.
            if line["x1"] <= x0 * size[0] and (ends and y0 * size[1] < line["mid"] < y1 * size[1] or len(ends) > 1 and (
                    0 < y0 * size[1] - line["mid"] < 1.7 * pitch and line["x1"] > max(ends) - 1.5 * body)):
                line["right"] = min(line["right"], max(ends))

    paragraphs = []
    previous = None
    for position, line in enumerate(lines):
        texts = [" ".join(filter(None, map(strip_leader, (w["text"] for w in s)))) for s in line["segments"]]
        x0 = snap[line["x0"]]
        # A heading is short, stops well before the right margin, and either has
        # bigger letters with room around them (a diagram's labels are big because
        # of their boxes) or sticks out to the left of the text.
        above = lines[position - 1]["y1"] if position else -math.inf
        below = lines[position + 1]["y0"] if position + 1 < len(lines) else math.inf
        alone = above <= line["y0"] and below >= line["y1"]
        # A list of entries sticking out together (front matter in a table of
        # contents) is not a row of headings.
        neighbors = [lines[i] for i in (position - 1, position + 1) if 0 <= i < len(lines)]
        lone_left = all(abs(other["x0"] - line["x0"]) > 0.8 * body for other in neighbors)
        letters = sum(ch.isalpha() for w in line["words"] for ch in w["text"])
        short = (len(line["words"]) <= 8 and letters >= 3 and len(line["segments"]) == 1
                 and not PAGE_NUMBER.fullmatch(" ".join(texts))
                 and not re.search(r"[.,;:]$", line["words"][-1]["text"])
                 and line["x1"] < text_right - 0.15 * text_width
                 # Nor is an answer to a question one, or the middle of a sentence between two columns.
                 and not (part in (1, 2) and re.match(r"\(?[A-Za-z]\)|[a-zçğıöşü]", line["words"][0]["text"])))
        ratio = line["height"] / body
        heading = 0
        if short and alone and ratio >= 1.8 and not line["label"]:
            heading = 1
        elif short and not line["label"] and (
                (alone and ratio >= 1.45) or (x0 < text_left - 1.5 * body and lone_left)):
            heading = 2
        elif (short and not line["label"] and not FIGURE_CAPTION.match(line["words"][0]["text"])
              and all("b" in word["style"] for word in line["words"])
              and not any(all("b" in word["style"] for word in other["words"]) for other in neighbors)):
            # Bold from end to end between lines that are not.
            heading = 3
        # A short last segment at the right margin is a page number: right tab, dots.
        right_tab = None
        last = line["segments"][-1]
        if ((len(line["segments"]) >= 2 or line["label_tab"])
                and line["x1"] >= text_right - 1.5 * body
                and last[-1]["x1"] - last[0]["x0"] < 0.3 * text_width):
            number = PAGE_NUMBER.fullmatch(texts[-1].replace(" ", ""))
            right_tab = number.group(1) if number else texts[-1]
            texts = texts[:-1]
            # What sits between the title and the number is leader crumbs.
            while len(texts) > 1 and not FORMULA_MARKS.search(texts[-1]) and (
                    len(re.sub(r"\W", "", texts[-1])) <= 4 or re.fullmatch(r"[a-zçğıöşü]+", texts[-1])):
                texts.pop()
        texts = [text for text in texts if text]
        # Crumbs after a line of prose are specks from the margin, not a column.
        if (len(texts) >= 2 and right_tab is None and len(texts[0].split()) >= 5
                and len(re.sub(r"\W", "", "".join(texts[1:]))) <= 3
                and not FORMULA_MARKS.search("".join(texts[1:]))):
            texts = texts[:1]
        align = None
        if len(line["segments"]) == 1 and not heading:
            center = (line["x0"] + line["x1"]) / 2
            if (line["x1"] >= text_right - 1.5 * body and line["x0"] > text_left + 0.4 * text_width
                    and len(line["words"]) <= 6):
                align = "right"
            elif (abs(center - (text_left + text_right) / 2) < 0.03 * text_width
                  and line["x0"] > text_left + 0.1 * text_width):
                align = "center"
        label = line["label"]
        hanging = None
        text = "\t".join(texts)
        tabs = [("left", twips(snap[s[0]["x0"]]), None) for s in line["segments"][1:len(texts)]]
        if label:
            # Numbers and letters stay; any glyph that stands for a bullet becomes one.
            shown = label if ENUMERATOR.fullmatch(label) and label not in BULLET_LOOKALIKES or re.fullmatch(NOTE_SIGN, label) else "•"
            if texts:
                hanging = snap[line["words"][1]["x0"]]
            text = "\t".join([shown] + texts)
        if right_tab is not None:
            text = f"{text}\t{right_tab}" if text else right_tab
            # The number of an equation has no dots leading to it.
            numbered = any(FORMULA_MARKS.search(text) for text in texts) and not number
            # Nor has a running head: what looks like dots is the rule under it.
            headed = line is lines[0] and line["y1"] < 0.15 * size[1] and not number
            tabs.append(("right", DOCX_TEXT_WIDTH, None if numbered or headed else "dot"))
        if not text.strip():
            continue
        # Glue the punctuation back that Tesseract read apart from the formula.
        text = re.sub("([\ue000-\uf8ff]) (?=[.,;:)\\]](?:\\s|$))", r"\1", text)
        display = [formulas[ord(mark) - FORMULA_MARK][1] for mark in FORMULA_MARKS.findall(text)
                   if ord(mark) - FORMULA_MARK < len(formulas)]
        display = any(display) and not re.search(r"\w", FORMULA_MARKS.sub("", text))
        if display and right_tab is None and line["x0"] > text_left + 0.1 * text_width:
            align = "center"
        simple = not heading and not align and right_tab is None and len(texts) == 1 and not display
        # A line that merely wraps the previous one continues its paragraph.
        # Nor does a word end in the middle, wherever a bent page has the next line begin.
        cut = previous is not None and re.search(r"[a-zçğıöşü]-$", previous["text"]) and re.match(r"[a-zçğıöşü]", text)
        # Whatever follows a footnote belongs to it.
        noted = previous is not None and previous["label"] and re.fullmatch(NOTE_SIGN, previous["label"])
        if (previous is not None and simple and previous["simple"] and not label
                and (cut or noted or previous["last_x1"] >= previous["right"] - 2.5 * body)
                and 0 < line["y0"] - previous["last_y0"] < 1.6 * pitch
                and abs(x0 - previous["continuation"]) <= (4 if cut or noted else 0.8) * body
                # '5.5 ...' after '5.4 ...' is the next exercise.
                and not all(re.match(r"\d{1,2}\.\d{1,2}\W", start) for start in (previous["text"], text))):
            joined = previous["text"]
            if re.search(r"\w-$", joined) and re.match(r"[a-zçğıöşü]", text):
                previous["text"] = joined[:-1] + text
            elif re.search(r"\w-$", joined):
                previous["text"] = joined + text
            else:
                # A word may go on here whose hyphen nobody saw. The dictionary will tell.
                previous["breaks"].append(len(joined))
                previous["text"] = f"{joined} {text}"
            previous["words"] += line["words"]
            previous["lines"] += 1
            previous["last_x1"], previous["last_y0"], previous["right"] = line["x1"], line["y0"], line["right"]
            if previous["lines"] == 2 and previous["label"] is None:
                previous["left"] = x0
            continue
        gap = line["y0"] - previous["last_y0"] if previous and not previous["heading"] else pitch
        continuation = hanging if hanging is not None else x0
        # A first line indented by a few letters wraps back to the margin.
        if hanging is None and 0 < x0 - text_left <= 3 * body:
            continuation = margin_left
        # 'EXAMPLE 12 Show that...': the label sticks out, the next line does not.
        elif hanging is None and not heading and x0 < text_left - 1.5 * body and any(
                abs(word["x0"] - text_left) < body for word in line["words"][1:]):
            continuation = margin_left
        if (heading and previous and previous["heading"] == heading and abs(x0 - previous["left"]) <= 0.8 * body
                and 0 < line["y0"] - previous["last_y0"] < 1.7 * line["height"] and previous["lines"] == 1
                and previous["last_x1"] > line["x0"] + 0.4 * text_width):
            # A heading that takes two lines.
            previous["text"] += " " + text
            previous["words"] += line["words"]
            previous["lines"], previous["last_y0"] = 2, line["y0"]
            continue
        previous = {
            "text": text, "heading": heading, "align": align, "tabs": tabs, "label": label,
            "left": continuation if hanging is not None else x0, "first": x0,
            # Extra room above, in points, rounded to 6 so equal gaps stay equal.
            "before": min(36, max(0, round((gap - pitch) / body * DOCX_FONT_PT / 6) * 6)),
            "simple": simple, "lines": 1, "last_x1": line["x1"], "last_y0": line["y0"],
            "continuation": continuation, "top": line["y0"], "right": line["right"], "breaks": [],
            "words": (line["words"][1:] if label and shown == "•" else []) or list(line["words"]),
        }
        paragraphs.append(previous)
    if paragraphs:
        paragraphs[0]["before"] = 0
    result = []
    for paragraph in paragraphs:
        left = first = 0
        if not paragraph["heading"] and not paragraph["align"]:
            left = max(0, twips(paragraph["left"]))
            first = max(-left, twips(paragraph["first"]) - twips(paragraph["left"]))
        tabs = paragraph["tabs"] + ([("left", left, None)] if paragraph["label"] else [])
        result.append({"text": paragraph["text"], "heading": paragraph["heading"], "formulas": formulas,
                       "align": paragraph["align"] or ("both" if paragraph["lines"] >= 2 else None),
                       "left": left, "first": first, "before": paragraph["before"], "breaks": paragraph["breaks"],
                       "tabs": sorted(tabs, key=lambda tab: tab[1])})
        if paragraph["label"] and re.fullmatch(NOTE_SIGN, paragraph["label"]):
            result[-1]["note"] = paragraph["label"]
    mend_section_numbers(result)
    for paragraph, source in zip(result, paragraphs):
        paragraph["styles"] = style_spans(paragraph["text"], source["words"])
        paragraph["doubts"] = style_spans(paragraph["text"], source["words"], "doubt")
        paragraph["hints"] = style_spans(paragraph["text"], source["words"], "hint")
        paragraph["doubts"] = merged_doubts(paragraph["doubts"], odd_places(paragraph["text"], formulas),
                                            [(start, end, "?") for start, end, _ in paragraph["hints"]])
        paragraph["colors"] = style_spans(paragraph["text"], source["words"], "color")
        inks = collections.Counter(word["color"] for word in source["words"] if re.search(r"\w", word["text"]))
        if paragraph["heading"] and inks and max(inks) and 2 * inks[""] <= sum(inks.values()):
            # A heading has one color, even where the light took it.
            paragraph["colors"] = [(0, len(paragraph["text"]), max((ink for ink in inks if ink), key=inks.get))]
        paragraph["box"] = word_box(source["words"], size)
        paragraph["words"] = list(dict.fromkeys(numbers[word["index"]] for word in source["words"]))
    tops = [paragraph["top"] for paragraph in paragraphs]
    written_down = list(result)
    for top, paragraph in pictures[::-1]:
        # Before the first paragraph below its top; text beside a picture follows it.
        place = next((i for i, other in enumerate(tops) if other > top - 0.7 * body), len(tops))
        if place < len(result) and not result[place]["heading"]:
            # The room above it was the picture.
            result[place]["before"] = 6 if "table" in paragraph else min(6, result[place]["before"])
        result.insert(place, paragraph)
        tops.insert(place, top)
    owner = {id(word): paragraph for paragraph, source in zip(written_down, paragraphs) for word in source["words"]}
    for items in beside:
        found = [pictures[item][1] if isinstance(item, int) else next((owner[id(word)] for word in item["words"] if id(word) in owner), None) for item in items]
        found = [paragraph for i, paragraph in enumerate(found) if paragraph is not None and not any(paragraph is other for other in found[:i])]
        moving = [paragraph for paragraph in found if any(paragraph is block for _, block in pictures)]
        texts = [paragraph for paragraph in found if not any(paragraph is block for block in moving)]
        if not texts:
            continue
        result = [paragraph for paragraph in result if not any(paragraph is block for block in moving)]
        place = next(i for i, paragraph in enumerate(result) if paragraph is texts[0])
        result[place:place + len(texts)] = found
    for zone, text, align, found in running:
        result.append({"text": text, "heading": 0, "formulas": formulas, "align": align, "left": 0,
                       "first": 0, "before": 0, "tabs": [], "zone": zone, "styles": style_spans(text, found),
                       "doubts": style_spans(text, found, "doubt"), "colors": style_spans(text, found, "color"), "box": word_box(found, size),
                       "words": list(dict.fromkeys(numbers[word["index"]] for word in found))})
    return result


def mend_section_numbers(paragraphs):
    """Tesseract drops the tiny dot of '6.3' in a table of contents. Put it back
    where the neighbors vouch for it: between 6.2 and 6.4, '63' can only be 6.3."""
    if sum(any(tab[2] == "dot" for tab in paragraph["tabs"]) for paragraph in paragraphs) < 3:
        return
    rows = [(paragraph, re.match(r"(\d{1,2}\.\d{1,2}|\d{1,4})(?=\t)", paragraph["text"]))
            for paragraph in paragraphs]
    rows = [[paragraph, match.group(1), None] for paragraph, match in rows if match]
    for row in rows:
        if "." in row[1]:
            row[2] = tuple(int(part) for part in row[1].split("."))
    # Down the page from a number that kept its dot, then up.
    for direction in (1, -1):
        known = None
        for row in rows[::direction]:
            if row[2] is None and known is not None:
                for cut in range(1, len(row[1])):
                    chapter, section = int(row[1][:cut]), int(row[1][cut:])
                    step = (section - known[1]) * direction
                    if row[1][cut] != "0" and (
                            (chapter == known[0] and 1 <= step <= 3)
                            or (direction == 1 and chapter == known[0] + 1 and 1 <= section <= 3)
                            or (direction == -1 and chapter == known[0] - 1 and known[1] == 1)):
                        row[2] = (chapter, section)
                        row[0]["text"] = f"{chapter}.{section}" + row[0]["text"][len(row[1]):]
                        break
            known = row[2] or known
    # A misread digit: '32' and '33' between 5.1 and 5.4, a '5' after 5.4, '94' before 9.2.
    for i, row in enumerate(rows):
        if row[2] is not None or not i:
            continue
        before = rows[i - 1][2]
        after = next((j for j in range(i + 1, len(rows)) if rows[j][2]), None)
        chapter, section = rows[after][2] if after else (0, 0)
        if before and before[0] == chapter and section - before[1] == after - i + 1:
            row[2] = (chapter, before[1] + 1)
        elif before and row[1] == str(before[0]):
            row[2] = (before[0], before[1] + 1)
        elif after == i + 1 and section == 2 and len(row[1]) > 1 and row[1].startswith(str(chapter)):
            row[2] = (chapter, 1)
        if row[2]:
            row[0]["text"] = "{}.{}".format(*row[2]) + row[0]["text"][len(row[1]):]


def docx_table(paragraph, page_break=False, section=""):
    table, side = paragraph["table"], paragraph["align"]
    # Word wants a paragraph between two tables and at the end; a hairline will do.
    hairline = '<w:p><w:pPr>{}<w:spacing w:before="{}" w:line="20" w:lineRule="exact"/>{}</w:pPr></w:p>'
    rows = []
    for number, cells in enumerate(table["rows"]):
        row = []
        for cell in cells:
            below = next((other for other in table["rows"][number + 1] if other["column"] == cell["column"]),
                         None) if number + 1 < len(table["rows"]) else None
            borders = "".join(f'<w:{edge} w:val="{"single" if cell[edge] else "nil"}" w:sz="4" w:space="0" w:color="auto"/>'
                              for edge in ("top", "left", "bottom", "right"))
            merge = "<w:vMerge/>" if cell["merged"] else '<w:vMerge w:val="restart"/>' if below and below["merged"] else ""
            width = sum(table["widths"][cell["column"]:cell["column"] + cell["span"]])
            content = "".join(docx_paragraph({"text": text, "styles": spans, "colors": inks, **({"tight": paragraph["tight"]} if "tight" in paragraph else {}), "heading": 0, "formulas": paragraph["formulas"], "tabs": [],
                                              "align": cell["align"], "left": 0, "first": 0, "before": 0})
                              for text, spans, inks in zip(cell["texts"], cell["styles"], cell["colors"]))
            row.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>'
                       + (f'<w:gridSpan w:val="{cell["span"]}"/>' if cell["span"] > 1 else "")
                       + f'{merge}<w:tcBorders>{borders}</w:tcBorders></w:tcPr>{content or "<w:p/>"}</w:tc>')
        rows.append(f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(row)}</w:tr>')
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in table["widths"])
    place = '<w:jc w:val="center"/>' if side == "center" else f'<w:tblInd w:w="{paragraph["left"]}" w:type="dxa"/>'
    return (hairline.format("<w:pageBreakBefore/>" if page_break else "", round(20 * paragraph["before"] * paragraph.get("tight", TIGHTER[0])[1]), "")
            + f'<w:tbl><w:tblPr><w:tblW w:w="{sum(table["widths"])}" w:type="dxa"/>{place}<w:tblLayout w:type="fixed"/>'
            f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(rows)}</w:tbl>' + hairline.format("", 0, section))


# Size, space above and below of the three headings, in points.
HEADING_LOOKS = {1: (18, 12, 6), 2: (14, 12, 4), 3: (12, 8, 3)}
# How a page that would spill over is tightened, step by step: line spacing (240 is
# single), what is left of the room between paragraphs, and the letters in points.
TIGHTER = ((276, 1.0, 11), (258, 0.7, 11), (240, 0.6, 11), (240, 0.45, 10.5), (240, 0.4, 10), (240, 0.35, 9.5), (240, 0.3, 9))
# Points of text between the margins, less a line's worth of doubt: Word and LibreOffice
# do not break every line alike.
DOCX_ROOM = (DOCX_PAGE[1] - 2 * DOCX_MARGIN) / 20 - 12


def formula_room(latex, size):
    """About how wide and tall an equation gets, in points."""
    rows = 1 + max([part.count("\\\\") for part in re.findall(r"\\begin.*?\\end", latex)], default=0)
    tall = 2.1 if "frac" in latex else 2.4 if re.search(r"\\(?:sum|prod|bigcup|bigcap)|binom", latex) else 1.0
    # The longer half of a fraction is what counts.
    simple = re.compile(r"\\frac *\{([^{}]*)\} *\{([^{}]*)\}")
    latex = tidy_latex(latex)
    while simple.search(latex):
        latex = simple.sub(lambda parts: max(parts.groups(), key=len), latex)
    signs = len(re.findall(r"\\(?:in|notin|cap|cup|wedge|vee|lor|land|to|mid|cdot|subseteq|approx|leq?|geq?|neq)\b|[=<>+]", latex))
    plain = re.sub(r"\\[A-Za-z]+|[{}^_\\ ]", "", latex)
    return pdfmetrics.stringWidth(plain, "Times-Italic", size) + signs * 0.8 * size, max(tall, 1.25 * rows if rows > 1 else 1) * 1.2 * size


def text_height(paragraph, width, tight):
    """The height of a paragraph's lines, in points."""
    line, _, size = tight
    heading = paragraph["heading"]
    size = HEADING_LOOKS[heading][0] if heading else size
    font = "Times-Bold" if heading else "Times-Roman"
    single = 1.15 * size * line / 240
    formulas = paragraph["formulas"]
    lines, across = [single], paragraph["first"] / 20
    for word in re.findall(r"\t|[^\s]+", paragraph["text"]):
        if word == "\t":
            across += 2 * size
            continue
        wide, tall = 0, single
        for piece in FORMULA_MARKS.split(word):
            number = ord(piece) - FORMULA_MARK if len(piece) == 1 else -1
            if 0 <= number < len(formulas):
                more, high = formula_room(formulas[number][2], size)
                wide, tall = wide + more, max(tall, 1.15 * single if high < 1.5 * size else high * line / 240)
            elif piece:
                plain = "".join(ch for ch in unicodedata.normalize("NFD", piece.replace("ı", "i")) if ord(ch) < 0x250)
                wide += pdfmetrics.stringWidth(plain, font, size)
        if across + wide > width and across > 0:
            lines.append(single)
            across = 0
            while wide > width:  # equations break in the middle
                lines.append(tall)
                wide -= width
        lines[-1] = max(lines[-1], tall)
        across += wide + size / 4
    return sum(lines)


def page_height(paragraphs, tight=TIGHTER[0]):
    """About how much of a page these paragraphs fill, in points."""
    total = 0
    for paragraph in paragraphs:
        if "zone" in paragraph:
            continue
        total += paragraph["before"] * tight[1]
        if "table" in paragraph:
            widths = paragraph["table"]["widths"]
            total += 2
            for row in paragraph["table"]["rows"]:
                total += max(sum(text_height({"text": text, "heading": 0, "formulas": paragraph["formulas"], "first": 0},
                                             sum(widths[cell["column"]:cell["column"] + cell["span"]]) / 20 - 11, tight)
                                 for text in cell["texts"] or [""]) for cell in row) + 0.5
        elif "code" in paragraph:
            total += 1.14 * code_size(paragraph["text"], tight[2]) * (1 + paragraph["text"].count("\n")) + 6 * tight[1] + 9
        elif "pictures" in paragraph:
            total += max(picture["size"][1] for picture in paragraph["pictures"]) / 20 + 3
        else:
            if paragraph["heading"]:
                _, above, below = HEADING_LOOKS[paragraph["heading"]]
                total += (above * (not paragraph["before"]) + below) * tight[1]
            total += text_height(paragraph, (DOCX_TEXT_WIDTH - paragraph["left"]) / 20, tight)
    return total


def fitted(paragraphs):
    """The page, tightened just enough to stay one page. What is far too long stays as it is."""
    for tight in TIGHTER:
        if page_height(paragraphs, tight) <= DOCX_ROOM:
            return [dict(paragraph, tight=tight) for paragraph in paragraphs] if tight != TIGHTER[0] else paragraphs
    return paragraphs


def docx_contents(entries, page_break=False, section=""):
    """Word's own table of contents, filled in, so that it works before anybody updates it.
    No page numbers: how many pages a photo fills is for Word to know."""
    def field(kind, inside=""):
        return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>{inside}'

    lines = []
    for number, (level, title) in enumerate(entries, 1):
        opening = field("begin", r'<w:r><w:instrText xml:space="preserve"> TOC \o "1-3" \n \h \z \u </w:instrText></w:r>'
                        + field("separate")) if number == 1 else ""
        lines.append(f'<w:p><w:pPr><w:pStyle w:val="TOC{level}"/></w:pPr>{opening}<w:hyperlink w:anchor="_Toc{number}" w:history="1">'
                     f'<w:r><w:t xml:space="preserve">{xml_escape(XML_FORBIDDEN.sub("", title))}</w:t></w:r></w:hyperlink></w:p>')
    return ('<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/><w:docPartUnique/></w:docPartObj></w:sdtPr>'
            f'<w:sdtContent><w:p><w:pPr><w:pStyle w:val="TOCHeading"/></w:pPr><w:r><w:t>{xml_escape(say("Contents"))}</w:t></w:r></w:p>'
            f'{"".join(lines)}<w:p>{field("end")}</w:p></w:sdtContent></w:sdt>' + (f"<w:p><w:pPr>{section}</w:pPr></w:p>" if section else ""))


def heading_title(paragraph):
    return " ".join(plain_text(paragraph["text"], paragraph["formulas"]).split())


def code_size(text, size):
    """The size of letters at which the longest line of code still fits, in half points down to 6."""
    longest = max(map(len, text.split("\n")), default=1)
    # Every letter of Courier New is 0.6 of its size wide.
    return max(6, min(size - 1, math.floor(2 * (DOCX_TEXT_WIDTH / 20 - 8) / (0.6 * max(1, longest))) / 2))


def docx_code(paragraph, page_break=False, section=""):
    _, room, size = paragraph.get("tight", TIGHTER[0])
    text = XML_FORBIDDEN.sub("", paragraph["text"])
    lines = "<w:br/>".join(f'<w:t xml:space="preserve">{xml_escape(line)}</w:t>' for line in text.split("\n"))
    edges = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="4" w:color="A0A0A0"/>' for side in ("top", "left", "bottom", "right"))
    return (f'<w:p><w:pPr>{"<w:pageBreakBefore/>" * page_break}<w:pBdr>{edges}</w:pBdr>'
            f'<w:spacing w:before="{round(20 * paragraph["before"] * room)}" w:after="{round(120 * room)}" w:line="240" w:lineRule="auto"/>'
            f'<w:ind w:left="80" w:right="80"/><w:jc w:val="left"/>{section}</w:pPr><w:r><w:rPr>'
            '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/><w:noProof/>'
            f'<w:sz w:val="{round(2 * code_size(text, size))}"/></w:rPr>{lines}</w:r></w:p>')


def docx_paragraph(paragraph, page_break=False, section=""):
    if "contents" in paragraph:
        return docx_contents(paragraph["contents"], page_break, section)
    if "table" in paragraph:
        return docx_table(paragraph, page_break, section)
    if "code" in paragraph:
        return docx_code(paragraph, page_break, section)
    properties = []
    if paragraph["heading"]:
        properties.append(f'<w:pStyle w:val="Heading{paragraph["heading"]}"/>')
    if page_break:
        properties.append("<w:pageBreakBefore/>")
    if paragraph["tabs"]:
        stops = "".join(f'<w:tab w:val="{kind}"' + (f' w:leader="{leader}"' if leader else "")
                        + f' w:pos="{position}"/>' for kind, position, leader in paragraph["tabs"])
        properties.append(f"<w:tabs>{stops}</w:tabs>")
    line, room, size = paragraph.get("tight", TIGHTER[0])
    tight = "tight" in paragraph
    if paragraph["before"] or tight:
        above, below = paragraph["before"], 0
        if paragraph["heading"]:
            _, usual, below = HEADING_LOOKS[paragraph["heading"]]
            above = above or usual
        properties.append(f'<w:spacing w:before="{round(20 * above * room)}"'
                          + (f' w:after="{round(20 * below * room)}" w:line="{line}" w:lineRule="auto"' if tight else "") + "/>")
    small = f'<w:sz w:val="{round(2 * size)}"/>' if size != DOCX_FONT_PT and not paragraph["heading"] else ""
    if paragraph["left"] or paragraph["first"]:
        first = paragraph["first"]
        extra = f' w:hanging="{-first}"' if first < 0 else f' w:firstLine="{first}"' if first else ""
        properties.append(f'<w:ind w:left="{paragraph["left"]}"{extra}/>')
    if paragraph["align"]:
        properties.append(f'<w:jc w:val="{paragraph["align"]}"/>')
    runs = []
    for picture in paragraph.get("pictures", ()):
        if runs:
            runs.append('<w:r><w:t xml:space="preserve">   </w:t></w:r>')
        extent = 'cx="{}" cy="{}"'.format(*(635 * side for side in picture["size"]))
        number, about = picture["number"], xml_escape(XML_FORBIDDEN.sub("", picture["about"]), {'"': "&quot;"})
        runs.append(
            f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent {extent}/>'
            f'<wp:docPr id="{number}" name="Figure {number}" descr="{about}"/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{number}" name="Figure {number}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="picture{number}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext {extent}/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r>')
    cuts = {cut for key in ("styles", "colors") for start, end, _ in paragraph.get(key, ()) for cut in (start, end)}
    end = 0
    # LibreOffice may go on with raised letters after a sign of the book's own.
    linked, lowered = dict(paragraph.get("notes", {})), ""
    for piece in re.split(f"([\t\ue000-\uf8ff]|{NOTE_SIGN})", paragraph["text"]):
        start, end = end, end + len(piece)
        if piece == "\t":
            runs.append("<w:r><w:tab/></w:r>")
        elif FORMULA_MARKS.fullmatch(piece) and ord(piece) - FORMULA_MARK < len(paragraph["formulas"]):
            _, alone, latex, confidence = paragraph["formulas"][ord(piece) - FORMULA_MARK]
            equation = formula_xml(latex, confidence, small)
            if alone and paragraph["text"] == piece and equation.startswith("<m:"):
                side = paragraph["align"] or "left"
                equation = f'<m:oMathPara><m:oMathParaPr><m:jc m:val="{side}"/></m:oMathParaPr>{equation}</m:oMathPara>'
            runs.append(equation)
        elif piece in linked or piece.startswith(STAR) or piece and piece == paragraph.get("note"):
            counted, sign = piece in paragraph.get("counted", ()), note_mark(piece)
            if piece in linked:
                custom = "" if counted else 'w:customMarkFollows="1" '
                lowered = "" if counted else '<w:vertAlign w:val="baseline"/>'
                sign = f'<w:footnoteReference {custom}w:id="{linked.pop(piece) + 1}"/>' + ("" if counted else sign)
            elif counted:
                sign = "<w:footnoteRef/>"
            runs.append(f'<w:r><w:rPr>{small}<w:vertAlign w:val="superscript"/></w:rPr>{sign}</w:r>')
        elif piece:
            stops = sorted({start, end} | {cut for cut in cuts if start < cut < end})
            for left, right in zip(stops, stops[1:]):
                style = next((style for low, high, style in paragraph.get("styles", ()) if low <= left < high), "")
                # A heading is bold as it is.
                marks = "".join(f"<w:{kind}/>" for kind in style if kind != "b" or not paragraph["heading"])
                ink = next((ink for low, high, ink in paragraph.get("colors", ()) if low <= left < high), "")
                marks += (f'<w:color w:val="{ink}"/>' if ink else "") + small + lowered
                words = xml_escape(XML_FORBIDDEN.sub("", paragraph["text"][left:right]))
                runs.append("<w:r>" + (f"<w:rPr>{marks}</w:rPr>" if marks else "")
                            + f'<w:t xml:space="preserve">{words}</w:t></w:r>')
    properties.append(section)
    if "bookmark" in paragraph:
        number = paragraph["bookmark"]
        runs = [f'<w:bookmarkStart w:id="{number}" w:name="_Toc{number}"/>', *runs, f'<w:bookmarkEnd w:id="{number}"/>']
    return f"<w:p><w:pPr>{''.join(properties)}</w:pPr>{''.join(runs)}</w:p>"


def note_mark(sign):
    """A footnote sign that Word does not count itself. As text, LibreOffice shows it twice."""
    return "".join(f'<w:sym w:font="Symbol" w:char="F0{ord(ch):02X}"/>' for ch in plain_sign(sign))


def counted_notes(notes):
    """The signs among those of the notes that come out right when Word counts them, and the first number."""
    numbers = [int(sign.translate(LOWERED)) for sign, _ in notes if sign[0] != STAR]
    # Where a note is missing or a chapter begins with 1 again, the book's own numbers are safer.
    counts = numbers and numbers == list(range(numbers[0], numbers[0] + len(numbers)))
    return ({sign for sign, _ in notes if sign[0] != STAR}, numbers[0]) if counts else (set(), 1)


def shifted(paragraph, front, **changes):
    """The paragraph with more text in front."""
    spans = {key: [(start + len(front), end + len(front), value) for start, end, value in paragraph.get(key, ())] for key in ("styles", "colors")}
    return dict(paragraph, text=front + paragraph["text"], **spans, **changes)


def picture_kind(data):
    return "jpeg" if data[:2] == b"\xff\xd8" else "png"


def docx_bytes(pages, title, ocr_lang, contents=False):
    """A minimal Word document: one page per photo, Normal text and three heading levels."""
    pages, notes = linked_notes([fitted(paragraphs) for paragraphs in pages])
    counted, first_note = counted_notes(notes)
    for paragraph in (paragraph for paragraphs in pages for paragraph in paragraphs if "notes" in paragraph):
        paragraph["counted"] = counted
    headings = [paragraph for paragraphs in pages for paragraph in paragraphs if paragraph["heading"] and heading_title(paragraph)]
    if contents and headings:
        for number, paragraph in enumerate(headings, 1):
            paragraph["bookmark"] = number
        pages = [[{"contents": [(paragraph["heading"], heading_title(paragraph)) for paragraph in headings]}], *pages]
    namespace = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
                 ' xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
                 ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
                 ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
                 ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
                 ' xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    body, zones, media = [], {}, {}
    for picture in (picture for paragraphs in pages for paragraph in paragraphs
                    for picture in paragraph.get("pictures", ())):
        picture["number"] = len(media) + 1
        media[f"picture{picture['number']}"] = (picture_kind(picture["data"]), picture["data"])
    # Running heads differ from page to page, which in Word takes a section per page.
    sections = any("zone" in paragraph for paragraphs in pages for paragraph in paragraphs)

    def section(index):
        references = []
        for zone, tag in (("header", "hdr"), ("footer", "ftr")) if sections else ():
            content = "".join(docx_paragraph(paragraph) for paragraph in pages[index] if paragraph.get("zone") == zone)
            # An empty one too: without its own, a section repeats the one before.
            zones[f"{zone}{index + 1}"] = f"{head}<w:{tag} {namespace}>{content or '<w:p/>'}</w:{tag}>"
            references.append(f'<w:{zone}Reference w:type="default" r:id="{zone}{index + 1}"/>')
        start = f'<w:footnotePr><w:numStart w:val="{first_note}"/></w:footnotePr>' if first_note > 1 and index == 0 else ""
        return (f'<w:sectPr>{"".join(references)}{start}<w:pgSz w:w="{DOCX_PAGE[0]}" w:h="{DOCX_PAGE[1]}"/>'
                f'<w:pgMar w:top="{DOCX_MARGIN}" w:right="{DOCX_MARGIN}" w:bottom="{DOCX_MARGIN}"'
                f' w:left="{DOCX_MARGIN}" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>')

    for index, paragraphs in enumerate(pages):
        # Each photo starts a page; a photo without text still gets its empty page.
        paragraphs = [paragraph for paragraph in paragraphs if "zone" not in paragraph] or [
            {"text": "", "heading": 0, "align": None, "left": 0, "first": 0, "before": 0, "tabs": [], "formulas": ()}]
        for number, paragraph in enumerate(paragraphs):
            ends = sections and number == len(paragraphs) - 1 and index < len(pages) - 1
            body.append(docx_paragraph(paragraph, page_break=index > 0 and number == 0 and not sections,
                                       section=section(index) if ends else ""))
    if notes:
        lines = "".join(f'<w:footnote w:type="{kind}" w:id="{number}"><w:p><w:r><w:{kind}/></w:r></w:p></w:footnote>'
                        for number, kind in ((-1, "separator"), (0, "continuationSeparator")))
        lines += "".join(f'<w:footnote w:id="{number}">' + docx_paragraph(shifted(paragraph, sign + " ", note=sign, counted=counted, tight=(240, 1.0, 9))) + "</w:footnote>"
                         for number, (sign, paragraph) in enumerate(notes, 1))
        zones["footnotes"] = f"{head}<w:footnotes {namespace}>{lines}</w:footnotes>"
    document = (f"{head}<w:document {namespace}><w:body>{''.join(body)}"
                f"{section(len(pages) - 1)}</w:body></w:document>")
    language = DOCX_LANGUAGES.get(ocr_lang.split("+")[0])
    styles = (f"{head}<w:styles {namespace}><w:docDefaults><w:rPrDefault><w:rPr>"
              '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
              f'<w:sz w:val="{2 * DOCX_FONT_PT}"/>'
              + (f'<w:lang w:val="{language}"/>' if language else "")
              + '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
              '<w:spacing w:after="0" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
              '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
              '<w:name w:val="Normal"/><w:qFormat/></w:style>'
              + "".join(f'<w:style w:type="paragraph" w:styleId="Heading{level}">'
                        f'<w:name w:val="heading {level}"/><w:basedOn w:val="Normal"/>'
                        '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/>'
                        f'<w:spacing w:before="{before}" w:after="{after}"/>'
                        f'<w:outlineLvl w:val="{level - 1}"/></w:pPr>'
                        f'<w:rPr><w:b/><w:sz w:val="{size}"/></w:rPr></w:style>'
                        for level, size, before, after in ((level, 2 * size, 20 * above, 20 * below)
                                                           for level, (size, above, below) in HEADING_LOOKS.items()))
              # The title of the contents is no heading, or it would list itself.
              + '<w:style w:type="paragraph" w:styleId="TOCHeading"><w:name w:val="TOC Heading"/><w:basedOn w:val="Normal"/>'
              '<w:pPr><w:spacing w:after="160"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>'
              + "".join(f'<w:style w:type="paragraph" w:styleId="TOC{level}"><w:name w:val="toc {level}"/><w:basedOn w:val="Normal"/>'
                        f'<w:next w:val="Normal"/><w:pPr><w:spacing w:after="40"/><w:ind w:left="{(level - 1) * 280}"/></w:pPr></w:style>'
                        for level in (1, 2, 3))
              + "</w:styles>")
    package = "http://schemas.openxmlformats.org/package/2006"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    wordml = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    parts = {
        "[Content_Types].xml":
            f'{head}<Types xmlns="{package}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
            f'<Override PartName="/word/document.xml" ContentType="{wordml}.document.main+xml"/>'
            f'<Override PartName="/word/styles.xml" ContentType="{wordml}.styles+xml"/>'
            + "".join(f'<Override PartName="/word/{name}.xml" ContentType="{wordml}.{name.rstrip("0123456789")}+xml"/>'
                      for name in zones) +
            '<Override PartName="/docProps/core.xml"'
            ' ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels":
            f'{head}<Relationships xmlns="{package}/relationships">'
            f'<Relationship Id="rId1" Type="{office}/officeDocument" Target="word/document.xml"/>'
            f'<Relationship Id="rId2" Type="{package}/relationships/metadata/core-properties"'
            ' Target="docProps/core.xml"/></Relationships>',
        "word/_rels/document.xml.rels":
            f'{head}<Relationships xmlns="{package}/relationships">'
            f'<Relationship Id="rId1" Type="{office}/styles" Target="styles.xml"/>'
            + "".join(f'<Relationship Id="{name}" Type="{office}/{name.rstrip("0123456789")}" Target="{name}.xml"/>'
                      for name in zones)
            + "".join(f'<Relationship Id="{name}" Type="{office}/image" Target="media/{name}.{kind}"/>'
                      for name, (kind, _) in media.items()) + "</Relationships>",
        "word/document.xml": document,
        "word/styles.xml": styles,
        **{f"word/{name}.xml": content for name, content in zones.items()},
        **{f"word/media/{name}.{kind}": data for name, (kind, data) in media.items()},
        "docProps/core.xml":
            f'{head}<cp:coreProperties xmlns:cp="{package}/metadata/core-properties"'
            ' xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{xml_escape(XML_FORBIDDEN.sub('', title))}</dc:title>"
            f"<dc:creator>paper-exorcist {VERSION}</dc:creator></cp:coreProperties>",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            # A fixed date: the same photos give the same file.
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data if isinstance(data, bytes) else data.encode("utf-8"))
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Formulas: find them, read them as LaTeX, write them as Word equations. The two
# neural networks are optional files; `make install-formulas` fetches them.
FORMULA_FILES = ("finder.onnx", "encoder.onnx", "decoder.onnx", "tokenizer.json")
# The finder sees the page with its long side this many pixels long.
FORMULA_PAGE_PX = (1024, 1536)
FORMULA_SCORE = 0.25
FORMULA_MAX_TOKENS = 300
# Readings less certain than this are dropped, or marked for a human to check.
FORMULA_NONSENSE = 0.5
FORMULA_DOUBT = 0.8
# In the recognized text a formula is one private-use character; its number is
# the place in the page's list of formulas.
FORMULA_MARK = 0xE000
FORMULA_MARKS = re.compile("([\ue000-\uf8ff])")
FORMULA_LIKE = re.compile(r"\(?[A-Za-z]\([^\s()]{1,3}\)(?:\W|$)")
FORMULA_CALL = re.compile(r"[A-Za-z]\([\w,+-]{1,7}\)")
TURKISH_ENDING = re.compile(r"(?:n?[ıiuü]n|y[ıiuü]|[dt][ıiuü]r|[dt][ae]n|ye|n[dt][ae]n?)[.,;:)]*")

LATEX_SYMBOLS = dict(pair.split(":", 1) for pair in (
    "alpha:α beta:β gamma:γ delta:δ epsilon:ϵ varepsilon:ε zeta:ζ eta:η theta:θ vartheta:ϑ iota:ι kappa:κ "
    "lambda:λ mu:μ nu:ν xi:ξ pi:π varpi:ϖ rho:ρ varrho:ϱ sigma:σ varsigma:ς tau:τ upsilon:υ phi:ϕ varphi:φ "
    "chi:χ psi:ψ omega:ω Gamma:Γ Delta:Δ Theta:Θ Lambda:Λ Xi:Ξ Pi:Π Sigma:Σ Upsilon:Υ Phi:Φ Psi:Ψ Omega:Ω "
    "le:≤ leq:≤ leqslant:≤ ge:≥ geq:≥ geqslant:≥ ne:≠ neq:≠ equiv:≡ approx:≈ sim:∼ simeq:≃ cong:≅ propto:∝ "
    "ll:≪ gg:≫ prec:≺ succ:≻ preceq:≼ succeq:≽ preccurlyeq:≼ succcurlyeq:≽ doteq:≐ asymp:≍ models:⊨ vdash:⊢ "
    "dashv:⊣ vDash:⊨ perp:⊥ parallel:∥ mid:∣ nmid:∤ in:∈ notin:∉ ni:∋ subset:⊂ subseteq:⊆ subsetneq:⊊ "
    "supset:⊃ supseteq:⊇ supsetneq:⊋ nsubseteq:⊈ cup:∪ cap:∩ setminus:∖ smallsetminus:∖ emptyset:∅ "
    "varnothing:∅ uplus:⊎ sqcup:⊔ sqcap:⊓ land:∧ wedge:∧ lor:∨ vee:∨ lnot:¬ neg:¬ forall:∀ exists:∃ nexists:∄ "
    "top:⊤ bot:⊥ oplus:⊕ ominus:⊖ otimes:⊗ odot:⊙ to:→ rightarrow:→ longrightarrow:⟶ leftarrow:← gets:← "
    "longleftarrow:⟵ leftrightarrow:↔ longleftrightarrow:⟷ Rightarrow:⇒ Longrightarrow:⟹ implies:⟹ "
    "Leftarrow:⇐ Leftrightarrow:⇔ Longleftrightarrow:⟺ iff:⟺ mapsto:↦ longmapsto:⟼ uparrow:↑ downarrow:↓ "
    "nearrow:↗ searrow:↘ hookrightarrow:↪ rightleftharpoons:⇌ times:× div:÷ cdot:⋅ cdotp:⋅ ast:∗ star:⋆ "
    "circ:∘ bullet:∙ pm:± mp:∓ infty:∞ partial:∂ nabla:∇ prime:′ angle:∠ triangle:△ square:□ Box:□ "
    "blacksquare:■ diamond:⋄ dagger:† ell:ℓ hbar:ℏ Re:ℜ Im:ℑ aleph:ℵ imath:ı jmath:ȷ ldots:… dots:… cdots:⋯ "
    "dotsc:… dotsb:⋯ vdots:⋮ ddots:⋱ colon:: therefore:∴ because:∵ lceil:⌈ rceil:⌉ lfloor:⌊ rfloor:⌋ "
    "langle:⟨ rangle:⟩ lbrace:{ rbrace:} lbrack:[ rbrack:] vert:| lvert:| rvert:| Vert:‖ lVert:‖ rVert:‖ "
    "backslash:∖ degree:° S:§ checkmark:✓ wp:℘ bigcirc:◯ vartriangle:△ trianglelefteq:⊴ lhd:⊲ rhd:⊳").split())
LATEX_NARY = {"sum": "∑", "prod": "∏", "coprod": "∐", "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮",
              "bigcup": "⋃", "bigcap": "⋂", "bigvee": "⋁", "bigwedge": "⋀", "bigoplus": "⨁", "bigotimes": "⨂",
              "biguplus": "⨄", "bigsqcup": "⨆"}
LATEX_FUNCTIONS = set("sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln lg exp det dim ker "
                      "arg deg hom gcd lcm Pr".split())
LATEX_LIMITS = set("lim limsup liminf max min sup inf argmax argmin".split())
LATEX_ACCENTS = {"hat": "\u0302", "widehat": "\u0302", "tilde": "\u0303", "widetilde": "\u0303", "vec": "\u20d7",
                 "overrightarrow": "\u20d7", "dot": "\u0307", "ddot": "\u0308", "check": "\u030c",
                 "breve": "\u0306", "acute": "\u0301", "grave": "\u0300", "mathring": "\u030a"}
# Commands without a look of their own, and thin spaces Word sets by itself.
LATEX_IGNORED = set("displaystyle textstyle scriptstyle scriptscriptstyle limits nolimits left. right. big Big bigg "
                    "Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr bigm Bigm hline nonumber notag boldmath rm it "
                    "bf sf tt cal normalsize small large Large , ! : ; > / hfill allowbreak protect strut null "
                    "relax thinspace negthinspace mathbin mathrel mathord mathopen mathclose mathpunct".split())
LATEX_FONTS = {"mathrm": "p", "textrm": "p", "text": "p", "textnormal": "p", "mbox": "p", "hbox": "p", "mathsf": "p",
               "textsf": "p", "mathtt": "p", "texttt": "p", "operatorname": "p", "operatorname*": "p", "mathop": "p",
               "mathbf": "b", "textbf": "b", "boldsymbol": "bi", "bm": "bi", "pmb": "bi", "mathit": "i",
               "textit": "i", "emph": "i", "mathnormal": "i"}
LATEX_ALPHABETS = {"mathbb": ("𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ", ""),
                   "mathcal": ("𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵", ""),
                   "mathfrak": ("𝔄𝔅ℭ𝔇𝔈𝔉𝔊ℌℑ𝔍𝔎𝔏𝔐𝔑𝔒𝔓𝔔ℜ𝔖𝔗𝔘𝔙𝔚𝔛𝔜ℨ", "𝔞𝔟𝔠𝔡𝔢𝔣𝔤𝔥𝔦𝔧𝔨𝔩𝔪𝔫𝔬𝔭𝔮𝔯𝔰𝔱𝔲𝔳𝔴𝔵𝔶𝔷")}
LATEX_ALPHABETS["mathscr"] = LATEX_ALPHABETS["mathcal"]
LATEX_MATRICES = {"matrix": ("", ""), "array": ("", ""), "smallmatrix": ("", ""), "aligned": ("", ""),
                  "align": ("", ""), "align*": ("", ""), "split": ("", ""), "gathered": ("", ""),
                  "pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("{", "}"), "vmatrix": ("|", "|"),
                  "Vmatrix": ("‖", "‖"), "cases": ("{", "")}
LATEX_CLOSERS = {"(": ")", "[": "]", "{": "}", "⌈": "⌉", "⌊": "⌋", "⟨": "⟩"}
LATEX_NEGATED = {"=": "≠", "∈": "∉", "≡": "≢", "⊂": "⊄", "⊆": "⊈", "∃": "∄", "∣": "∤", "∼": "≁", "≤": "≰", "≥": "≱",
                 "<": "≮", ">": "≯", "≅": "≇", "→": "↛", "⇒": "⇏"}
# Where the body of a sum ends when nothing brackets it.
LATEX_RELATIONS = set("=<>≤≥≠≡≈∼≃≅∝≪≫∈∉⊂⊆⊃⊇→⇒⇔⟹⟺↔,;+−")

# These want something on both sides.
LATEX_BINARY = LATEX_RELATIONS - set(",;−") | set("∩∪∧∨×⋅·∣∖⊕")


class LatexToWord:
    """LaTeX, as the reader writes it, to Office Math markup. Raises ValueError on
    anything unknown, so that a formula is never silently mangled."""

    def __init__(self, latex, doubtful=False, small=""):
        latex = re.sub(r"` ?`", "“", re.sub(r"' ?'|\"", "”", latex))
        self.tokens = re.findall(r"\\[A-Za-z]+\*?|\\.|\S", latex)
        self.place = 0
        self.unmatched = set()
        self.run_format = ('<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/>' + small
                           + ('<w:highlight w:val="yellow"/>' if doubtful else "") + "</w:rPr>")

    def convert(self):
        result = self.row(())
        if self.place < len(self.tokens):
            raise ValueError(self.tokens[self.place])
        if not result:
            raise ValueError("empty")
        return f"<m:oMath>{result}</m:oMath>"

    def peek(self):
        return self.tokens[self.place] if self.place < len(self.tokens) else None

    def take(self, expected=None):
        token = self.peek()
        if token is None or (expected is not None and token != expected):
            raise ValueError(f"{token} instead of {expected}")
        self.place += 1
        return token

    def run(self, text, style=None):
        # Upright letters as "normal text": LibreOffice ignores the plain style.
        style = ("" if not style else "<m:rPr><m:nor/></m:rPr>" if style == "p"
                 else f'<m:rPr><m:sty m:val="{style}"/></m:rPr>')
        return f'<m:r>{style}{self.run_format}<m:t xml:space="preserve">{xml_escape(text)}</m:t></m:r>'

    def sign(self, symbol):
        """One character. '=' at the start or the end of a line has nothing on one side,
        where LibreOffice insists on operands: there it is text."""
        edge = self.place == 1 or self.place == len(self.tokens)
        return self.run("∣" if symbol == "|" else symbol, "p" if edge and symbol in LATEX_BINARY else None)

    def row(self, stops):
        """Everything up to one of the stops, which is left in place."""
        parts = []
        while self.peek() is not None and self.peek() not in stops:
            parts.append(self.scripted(stops))
        return self.joined("".join(parts))

    def joined(self, xml):
        # Neighboring plain letters become one run, as if typed together.
        start, stop = f'<m:r>{self.run_format}<m:t xml:space="preserve">', "</m:t></m:r>"
        return re.sub(f"(?:{re.escape(start)}[^<]*{stop}){{2,}}",
                      lambda runs: start + runs.group().replace(start, "").replace(stop, "") + stop, xml)

    def group(self):
        """A braced argument, or the single token that stands for one."""
        while self.peek() in ("\\,", "\\!", "\\:", "\\;", "\\displaystyle", "\\textstyle"):
            self.take()
        if self.peek() == "{":
            self.take()
            content = self.row(("}",))
            self.take("}")
            return content
        return self.atom(())[0]

    def raw_group(self):
        """The text of a braced argument, for names and column layouts."""
        self.take("{")
        depth, words = 1, []
        while depth:
            token = self.take()
            depth += (token == "{") - (token == "}")
            if depth and token not in "{}":
                words.append({"\\ ": " ", "~": " ", "\\quad": " ", "\\,": " "}.get(token, token))
        return "".join(words)

    def scripts(self):
        below = above = ""
        while self.peek() in ("^", "_", "\\limits", "\\nolimits", "'"):
            token = self.take()
            if token == "_":
                below += self.group()
            elif token == "^":
                above += self.group()
            elif token == "'":
                above += self.run("′")
        return below, above

    def scripted(self, stops):
        base, kind = self.atom(stops)
        below, above = self.scripts()
        return self.with_scripts(base, kind, below, above, stops)

    def with_scripts(self, base, kind, below, above, stops):
        # LibreOffice looks for operands around a lone sign, as in the set Z+.
        lone = re.escape(self.run("\0")).replace("\0", "([+−∗×⋅=])")
        below, above = (re.sub(f"^{lone}$", lambda sign: self.run(sign.group(1), "p"), script)
                        for script in (below, above))
        if kind == "nary" and base not in "∑∏∐∫∬∭∮":
            # It cannot draw big unions either, so those are a sign with limits.
            base, kind = self.run(base, "p"), "limit"
        if kind == "nary":
            # Word wants to know what is summed: up to the next relation or stop.
            body = []
            while (self.peek() is not None and self.peek() not in stops
                   and self.peek() not in LATEX_CLOSERS.values() and self.peek() not in ("\\}", "\\right", "&", "\\\\")
                   and LATEX_SYMBOLS.get(self.peek()[1:], self.peek().replace("-", "−")) not in LATEX_RELATIONS):
                body.append(self.scripted(stops))
            place = "subSup" if base in "∫∬∭∮" else "undOvr"
            return (f'<m:nary><m:naryPr><m:chr m:val="{base}"/><m:limLoc m:val="{place}"/>'
                    + ("" if below else '<m:subHide m:val="1"/>') + ("" if above else '<m:supHide m:val="1"/>')
                    + f"</m:naryPr><m:sub>{below}</m:sub><m:sup>{above}</m:sup>"
                      f"<m:e>{self.joined(''.join(body))}</m:e></m:nary>")
        if kind == "limit":
            if below:
                base = f"<m:limLow><m:e>{base}</m:e><m:lim>{below}</m:lim></m:limLow>"
            if above:
                base = f"<m:limUpp><m:e>{base}</m:e><m:lim>{above}</m:lim></m:limUpp>"
            return base
        if below and above:
            return f"<m:sSubSup><m:e>{base}</m:e><m:sub>{below}</m:sub><m:sup>{above}</m:sup></m:sSubSup>"
        if below:
            return f"<m:sSub><m:e>{base}</m:e><m:sub>{below}</m:sub></m:sSub>"
        if above:
            return f"<m:sSup><m:e>{base}</m:e><m:sup>{above}</m:sup></m:sSup>"
        return base

    def delimited(self, opening, closing, content):
        return (f'<m:d><m:dPr><m:begChr m:val="{xml_escape(opening)}"/><m:endChr m:val="{xml_escape(closing)}"/>'
                f"</m:dPr><m:e>{content}</m:e></m:d>")

    def delimiter(self):
        token = self.take()
        if token == ".":
            return ""
        if token == "\\|":
            return "‖"
        return LATEX_SYMBOLS.get(token[1:], token[1:]) if token.startswith("\\") else token

    def bracket(self, opening, stops):
        """A plain bracket: tall contents or an exponent need one that grows."""
        start = self.place
        closing = LATEX_CLOSERS[opening]
        names = ("\\}", "\\rbrace") if opening == "{" else (
            closing, *("\\" + name for name, symbol in LATEX_SYMBOLS.items() if symbol == closing))
        if start not in self.unmatched:
            try:
                content = self.row((*names, *stops, "}", "&", "\\\\", "\\right"))
                if self.peek() in names:
                    self.take()
                    if self.peek() in ("^", "_") or re.search("<m:(f|nary|m|limLow|rad)>", content):
                        return self.delimited(opening, closing, content)
                    return self.joined(self.run(opening) + content + self.run(closing))
            except ValueError:
                pass
            # Each lone bracket is tried once, or a row of them would take forever.
            self.unmatched.add(start)
        self.place = start
        # As text: [0, 1) is fine in Word, but LibreOffice insists on pairs.
        return self.run(opening, "p")

    def matrix(self, name):
        opening, closing = LATEX_MATRICES[name]
        if name == "array":
            if self.peek() == "[":
                while self.take() != "]":
                    pass
            self.raw_group()
        rows = [[]]
        while True:
            rows[-1].append(self.row(("&", "\\\\", "\\end")))
            token = self.take()
            if token == "\\end":
                self.raw_group()
                break
            if token == "\\\\":
                rows.append([])
        if len(rows) > 1 and not any(rows[-1]):
            rows.pop()
        width = max(map(len, rows))
        side = "left" if name in ("cases", "aligned", "align", "align*", "split") else "center"
        table = (f'<m:m><m:mPr><m:mcs><m:mc><m:mcPr><m:count m:val="{width}"/><m:mcJc m:val="{side}"/>'
                 "</m:mcPr></m:mc></m:mcs></m:mPr>"
                 + "".join("<m:mr>" + "".join(f"<m:e>{cell}</m:e>" for cell in row + [""] * (width - len(row)))
                           + "</m:mr>" for row in rows) + "</m:m>")
        return self.delimited(opening, closing, table) if opening or closing else table

    def atom(self, stops):
        """One building block and what its scripts mean: 'nary', 'limit' or None."""
        token = self.take()
        if token == "{":
            # {\sum} is still a sum, and ^ or _ after it still are its bounds.
            start = self.place
            inner, kind = self.atom(("}",)) if self.peek() not in ("}", None) else ("", None)
            if kind and self.peek() == "}":
                self.take()
                return inner, kind
            self.place = start
            content = self.row(("}",))
            self.take("}")
            return content, None
        if token in ("^", "_"):
            # A script with nothing before it: {}^{n}C.
            self.place -= 1
            return self.run("\u200b"), None
        if token in ("}", "&") or token == "\\\\":
            raise ValueError(token)
        if token in "([":
            return self.bracket(token, stops), None
        if token in ")]":
            return self.run(token, "p"), None
        if not token.startswith("\\"):
            return self.sign({"-": "−", "*": "∗", "'": "′", "~": " "}.get(token, token)), None
        return self.command(token[1:], stops)

    def command(self, name, stops):
        if name in LATEX_IGNORED:
            return "", None
        if name in ("quad", "qquad"):
            return self.run("\u2003" * (1 + (name == "qquad"))), None
        if name in (" ", "enspace", "enskip"):
            return self.run(" "), None
        if name in ("lbrace", "{", "lceil", "lfloor", "langle"):
            return self.bracket("{" if name == "{" else LATEX_SYMBOLS[name], stops), None
        if name in "%$#&_":
            return self.run(name), None
        if name == "|":
            return self.run("‖"), None
        if name == "}" or LATEX_SYMBOLS.get(name) in LATEX_CLOSERS.values():
            return self.run(LATEX_SYMBOLS.get(name, name), "p"), None
        if name in LATEX_SYMBOLS:
            return self.sign(LATEX_SYMBOLS[name]), None
        if name in LATEX_NARY:
            return LATEX_NARY[name], "nary"
        if name in LATEX_LIMITS:
            return self.run(name, "p"), "limit"
        if name in LATEX_FUNCTIONS:
            return self.run(name, "p") + ("" if self.peek() in ("^", "_", "(", "{", None) else self.run("\u2009")), None
        if name in ("bmod", "mod"):
            return self.run(" mod ", "p"), None
        if name == "pmod":
            return self.run("\u2003(mod ", "p") + self.group() + self.run(")", "p"), None
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            return f"<m:f><m:num>{self.group()}</m:num><m:den>{self.group()}</m:den></m:f>", None
        if name in ("binom", "dbinom", "tbinom", "atop"):
            return self.delimited("(", ")", '<m:f><m:fPr><m:type m:val="noBar"/></m:fPr>'
                                  f"<m:num>{self.group()}</m:num><m:den>{self.group()}</m:den></m:f>"), None
        if name == "sqrt":
            degree = ""
            if self.peek() == "[":
                self.take()
                degree = self.row(("]",))
                self.take("]")
            hidden = "" if degree else '<m:radPr><m:degHide m:val="1"/></m:radPr>'
            return f"<m:rad>{hidden}<m:deg>{degree}</m:deg><m:e>{self.group()}</m:e></m:rad>", None
        if name in ("overline", "bar", "underline"):
            place = "bot" if name == "underline" else "top"
            return f'<m:bar><m:barPr><m:pos m:val="{place}"/></m:barPr><m:e>{self.group()}</m:e></m:bar>', None
        if name in LATEX_ACCENTS:
            return (f'<m:acc><m:accPr><m:chr m:val="{LATEX_ACCENTS[name]}"/></m:accPr>'
                    f"<m:e>{self.group()}</m:e></m:acc>"), None
        if name in ("overbrace", "underbrace"):
            sign, place, against = ("⏞", "top", "bot") if name == "overbrace" else ("⏟", "bot", "top")
            return (f'<m:groupChr><m:groupChrPr><m:chr m:val="{sign}"/><m:pos m:val="{place}"/>'
                    f'<m:vertJc m:val="{against}"/></m:groupChrPr><m:e>{self.group()}</m:e></m:groupChr>'), "limit"
        if name in ("underset", "overset", "stackrel"):
            return self.stacked(name, stops)
        if name == "not":
            following = self.take()
            symbol = LATEX_SYMBOLS.get(following[1:]) if following.startswith("\\") else following
            if symbol is None:
                raise ValueError(following)
            return self.run(LATEX_NEGATED.get(symbol, symbol + "\u0338")), None
        if name == "left":
            opening, pieces = self.delimiter(), []
            while True:
                pieces.append(self.row(("\\right", "\\middle")))
                if self.take() == "\\right":
                    break
                pieces.append(self.run(self.delimiter()))
            return self.delimited(opening, self.delimiter(), "".join(pieces)), None
        if name == "begin":
            kind = self.raw_group()
            if kind not in LATEX_MATRICES:
                raise ValueError(kind)
            return self.matrix(kind), None
        if name in LATEX_FONTS or name in LATEX_ALPHABETS:
            return self.styled(name), "limit" if name == "operatorname*" else None
        if name in ("substack", "tag", "label", "phantom", "hspace", "vspace", "color"):
            inner = self.raw_group() if name != "substack" else self.group()
            return (inner if name == "substack" else self.run(f"\u2003({inner})") if name == "tag" else ""), None
        raise ValueError("\\" + name)

    def styled(self, name):
        start = self.place
        try:
            text = self.raw_group() if self.peek() == "{" else self.take()
        except ValueError:
            text = "\\"
        if "\\" in text:
            # Symbols inside: keep them, let go of the font.
            self.place = start
            return self.group()
        if text == "mod":
            return self.run(" mod ", "p")
        if name in LATEX_ALPHABETS:
            capitals, small = LATEX_ALPHABETS[name]
            text = "".join(capitals[ord(ch) - 65] if "A" <= ch <= "Z" else
                           small[ord(ch) - 97] if small and "a" <= ch <= "z" else ch for ch in text)
            return self.run(text, "p")
        return self.run(text, LATEX_FONTS[name]) if text else ""

    def stacked(self, name, stops):
        r"""\underset{i=1}{\overset{n}{\sum}} is the reader's way to write a sum."""
        extra = self.group()
        braced = self.peek() == "{"
        if braced:
            self.take()
        while self.peek() in ("\\displaystyle", "\\,", "\\!"):
            self.take()
        inner = ("",)
        if self.peek() is not None and self.peek() != "}":
            inner = (self.command(self.take()[1:], ("}",)) if self.peek().startswith("\\") else self.atom(("}",)))
        base, kind = inner if len(inner) == 2 else ("", None)
        if kind == "bounded":
            bounds, base = base
        else:
            bounds = ["", ""]
        rest = self.row(("}",)) if braced else ""
        if braced:
            self.take("}")
        bounds[name != "underset"] += extra
        if kind in ("nary", "bounded") and not rest:
            return self.finish_bounds(bounds, base, stops)
        if kind == "nary":
            base = self.run(base)
        tag = "limLow" if name == "underset" else "limUpp"
        return f"<m:{tag}><m:e>{base}{rest}</m:e><m:lim>{extra}</m:lim></m:{tag}>", "limit"

    def finish_bounds(self, bounds, base, stops):
        # Still inside another \underset: hand the bounds outwards.
        if stops == ("}",) and self.peek() == "}":
            return (bounds, base), "bounded"
        below, above = self.scripts()
        return self.with_scripts(base, "nary", bounds[0] + below, bounds[1] + above, stops), None


def formula_xml(latex, confidence, small=""):
    """The equation, or the bare LaTeX when it holds something Word cannot show."""
    doubtful = confidence < FORMULA_DOUBT
    try:
        return LatexToWord(latex, doubtful, small).convert()
    except (ValueError, IndexError):
        return (f'<w:r><w:rPr>{small}<w:highlight w:val="yellow"/></w:rPr>'
                f'<w:t xml:space="preserve">{xml_escape(latex)}</w:t></w:r>')


def plain_text(text, formulas):
    """The text with its formulas written out."""
    def written_out(mark):
        number = ord(mark.group()) - FORMULA_MARK
        equation = formula_xml(formulas[number][2], 1.0) if number < len(formulas) else ""
        return xml_unescape(re.sub("<[^>]*>", "", equation.replace("</m:num>", "/")))
    return FORMULA_MARKS.sub(written_out, text)


def plain_words(words, formulas):
    return [(plain_text(word[0], formulas), *word[1:]) for word in words] if formulas else words


def formula_html(latex):
    """The equation as MathML, which browsers draw by themselves."""
    try:
        equation = re.sub(r"<w:rPr>.*?</w:rPr>", "", LatexToWord(latex).convert())
        root = ElementTree.fromstring(re.sub(r"(</?|\s)m:", r"\1", equation))
    except (ValueError, IndexError, ElementTree.ParseError):
        return f"<code>{html.escape(latex)}</code>"

    def inside(node):
        return f"<mrow>{''.join(map(shown, node))}</mrow>" if node is not None else "<mrow></mrow>"

    def sign(text, stretchy=""):
        return f"<mo{stretchy}>{html.escape(text)}</mo>" if text else ""

    def shown(node):
        part = {child.tag: child for child in node}
        one = {name: inside(child) for name, child in part.items()}
        value = {child.tag: child.get("val") for name in part if name.endswith("Pr") for child in part[name]}
        base = one.get("e", "")
        if node.tag == "r":
            text = node.findtext("t") or ""
            if node.find("rPr/nor") is not None:
                return f"<mtext>{html.escape(text)}</mtext>"
            looks = {"b": "bold", "bi": "bold-italic", "i": "italic"}.get((node.find("rPr/sty").get("val") if node.find("rPr/sty") is not None else ""))
            looks = f' mathvariant="{looks}"' if looks else ""
            return "".join(f"<mn{looks}>{piece}</mn>" if piece[0].isdigit() else f"<mi{looks}>{html.escape(piece)}</mi>" if piece.isalpha()
                           else sign(piece) for piece in re.findall(r"\d+(?:[.,]\d+)?|\S", text))
        if node.tag == "f":
            flat = ' linethickness="0"' if value.get("type") == "noBar" else ""
            return f"<mfrac{flat}>{one['num']}{one['den']}</mfrac>"
        if node.tag in ("sSub", "sSup", "sSubSup"):
            scripts = one.get("sub", "") + one.get("sup", "")
            return f"<m{node.tag[1:].lower()}>{base}{scripts}</m{node.tag[1:].lower()}>"
        if node.tag == "nary":
            low, high = ("" if hide in part["naryPr"].attrib or part["naryPr"].find(hide) is not None else one[name]
                         for hide, name in (("subHide", "sub"), ("supHide", "sup")))
            tag = "under over" if value.get("limLoc") == "undOvr" else "sub sup"
            tag = "m" + "".join(name for name, there in zip(tag.split(), (low, high)) if there)
            big = sign(value.get("chr") or "∫")
            return (f"<{tag}>{big}{low}{high}</{tag}>" if low or high else big) + base
        if node.tag in ("limLow", "limUpp"):
            tag = "munder" if node.tag == "limLow" else "mover"
            return f"<{tag}>{base}{one['lim']}</{tag}>"
        if node.tag == "d":
            return f"<mrow>{sign(value.get('begChr', '('))}{base}{sign(value.get('endChr', ')'))}</mrow>"
        if node.tag == "m":
            rows = "".join(f"<mtr>{''.join(f'<mtd>{inside(cell)}</mtd>' for cell in row)}</mtr>" for row in node.findall("mr"))
            return f"<mtable>{rows}</mtable>"
        if node.tag == "rad":
            return f"<msqrt>{base}</msqrt>" if "degHide" in value or not len(part["deg"]) else f"<mroot>{base}{one['deg']}</mroot>"
        if node.tag == "bar":
            # Browsers draw a stretched bar too short.
            return f'<mrow class="{"under" if value.get("pos") == "bot" else "over"}">{base}</mrow>'
        if node.tag in ("acc", "groupChr"):
            below = value.get("pos") == "bot"
            mark = sign(value.get("chr"), ' stretchy="true"' if node.tag != "acc" else ' stretchy="false"')
            tag = "munder" if below else "mover"
            return f'<{tag} accent{"under" * below}="true">{base}{mark}</{tag}>'
        return inside(node) if not node.tag.endswith("Pr") else ""

    return f"<math>{inside(root)}</math>"


def load_formula_models(directory, threads):
    """ONNX sessions for finding formulas and reading them as LaTeX."""
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.log_severity_level = 3
    sessions = [onnxruntime.InferenceSession(os.path.join(directory, name), options, providers=["CPUExecutionProvider"])
                for name in FORMULA_FILES[:3]]
    with open(os.path.join(directory, FORMULA_FILES[3]), encoding="utf-8") as file:
        vocabulary = json.load(file)["model"]["vocab"]
    # Byte-level BPE writes bytes as printable characters; only a space matters here.
    return (*sessions, {number: token.replace("Ġ", " ") for token, number in vocabulary.items()})


def find_formulas(rgb, finder):
    """Boxes of formulas in pixels: (x0, y0, x1, y1, stands alone on its line)."""
    h, w = rgb.shape[:2]
    found = []
    # Small letters show at the larger size, wide formulas hold together at the smaller.
    for side in FORMULA_PAGE_PX:
        scale = side / max(h, w)
        size = round(w * scale), round(h * scale)
        canvas_h, canvas_w = (math.ceil(length / 32) * 32 for length in size[::-1])
        board = np.full((canvas_h, canvas_w, 3), 114, np.uint8)
        board[:size[1], :size[0]] = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
        rows = finder.run(None, {"images": board.transpose(2, 0, 1)[None].astype(np.float32) / 255})[0][0].T
        for x, y, bw, bh, inline, alone in rows[rows[:, 4:].max(axis=1) >= FORMULA_SCORE].tolist():
            found.append((max(0, (x - bw / 2) / scale), max(0, (y - bh / 2) / scale), min(w, (x + bw / 2) / scale),
                          min(h, (y + bh / 2) / scale), alone > inline, max(alone, inline)))

    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    def shared(a, b):
        return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))

    kept = []
    for box in sorted(found, key=lambda box: -box[5]):
        if all(shared(box, other) < 0.45 * (area(box) + area(other) - shared(box, other)) for other in kept):
            kept.append(box)
    # 'x and y' found once as a whole and once in pieces: the pieces win when they
    # fill most of it, for the word between them is not part of any formula.
    result = []
    while kept:
        box = kept.pop(kept.index(max(kept, key=area)))
        pieces = [other for other in kept if shared(box, other) > 0.7 * area(other)]
        filled = sum(piece[2] - piece[0] for piece in pieces) / (box[2] - box[0])
        if pieces and (len(pieces) > 1 and filled >= 0.7 or box[5] < 0.5 * max(piece[5] for piece in pieces)
                       # A block of formulas, and the same block with the remarks beside it.
                       or any(piece[5] > 1.25 * box[5] and area(piece) > 0.35 * area(box) for piece in pieces)):
            continue
        kept = [other for other in kept if other not in pieces]
        result.append(box[:5])
    return sorted(result, key=lambda box: (box[1], box[0]))


def fit_formulas(boxes, page, letter):
    """Make the boxes end where the formulas do. `page` is the gray page from even_ink.
    Returns the boxes, the glyphs as rows of (x0, y0, x1, y1), and the page at `scale`
    with the number of the glyph in each pixel."""
    scale = min(1.0, 20 / letter)
    small = cv2.resize(page, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    _, labels, stats, _ = cv2.connectedComponentsWithStats((small < 150).astype(np.uint8), connectivity=8)
    glyphs = np.column_stack([stats[:, :2], stats[:, :2] + stats[:, 2:4]]) / scale
    middle_x, middle_y = (glyphs[:, 0] + glyphs[:, 2]) / 2, (glyphs[:, 1] + glyphs[:, 3]) / 2
    # The first one is the paper.
    middle_x[0] = middle_y[0] = -1
    wide, tall = glyphs[:, 2] - glyphs[:, 0], glyphs[:, 3] - glyphs[:, 1]
    rows = []
    for x0, y0, x1, y1, alone in boxes:
        level = (middle_y > y0) & (middle_y < y1)
        # Steps of a proof, one above the other, with a remark beside each: every step
        # belongs on the line of its remark.
        beside = np.flatnonzero(level & (tall > 0.5 * letter) & (tall < 1.7 * letter)
                                & (middle_x > x1 + 0.5 * letter) & (middle_x < x1 + 20 * letter))
        beside = beside[np.argsort(middle_y[beside])]
        groups = [group for group in np.split(beside, np.flatnonzero(np.diff(middle_y[beside]) > 0.7 * letter) + 1) if len(group) >= 3]
        # What starts much further out is no remark but the next page.
        start = min((middle_x[group].min() for group in groups), default=0)
        lines = [float(np.median(middle_y[group])) for group in groups if middle_x[group].min() < start + 8 * letter]
        if not alone or len(lines) < 2:
            rows.append((x0, y0, x1, y1, alone))
            continue
        inside = level & (middle_x > x0) & (middle_x < x1)
        used = np.zeros(int(y1) + 2, bool)
        for top, bottom in glyphs[inside][:, [1, 3]]:
            used[int(top):int(bottom) + 1] = True
        cuts = [y0]
        for above, below in zip(lines, lines[1:]):
            # The first gap under a line: a bar over a letter belongs to the next one.
            gap = np.flatnonzero(~used[int(above + 0.5 * letter):int(below)])
            cuts.append(above + 0.5 * letter + gap[0] + 1 if len(gap) else (above + below) / 2)
        for top, bottom in zip(cuts, cuts[1:] + [y1]):
            part = glyphs[inside & (middle_y > top) & (middle_y < bottom)]
            if len(part):
                air = 0.15 * letter
                rows.append((part[:, 0].min() - air, max(top, part[:, 1].min() - air),
                             part[:, 2].max() + air, min(bottom, part[:, 3].max() + air), False))
    result = []
    for x0, y0, x1, y1, alone in rows:
        level = (middle_y > y0) & (middle_y < y1)
        # A bracket cut in half, or a bar just above, is part of it.
        cut = level & (wide < 0.6 * letter) & (tall > 1.1 * letter) & (tall < 3 * letter) & (
            np.minimum(glyphs[:, 2], x1) - np.maximum(glyphs[:, 0], x0) > 0.2 * wide)
        bar = ((middle_x > x0) & (middle_x < x1) & (wide > 0.4 * letter) & (tall < 0.3 * letter)
               & (middle_y <= y0) & (middle_y > y0 - 0.3 * letter))
        if cut.any():
            x0, x1 = min(x0, glyphs[cut, 0].min() - 1), max(x1, glyphs[cut, 2].max() + 1)
        if bar.any():
            y0 = glyphs[bar, 1].min() - 1
            level = (middle_y > y0) & (middle_y < y1)
        inside = np.flatnonzero(level & (middle_x > x0) & (middle_x < x1))
        if len(inside):
            # The apostrophe of an ending that follows, as in x'in, is not a prime.
            clear = inside[np.maximum(tall, wide)[inside] > 0.2 * letter]
            last = max(clear if len(clear) else inside, key=lambda number: glyphs[number, 2])
            after = level & (glyphs[:, 0] > middle_x[last]) & (middle_x > x1)
            marks = inside[(tall[inside] < 0.65 * letter) & (tall[inside] > 0.2 * letter) & (wide[inside] < 0.42 * letter)
                           & (glyphs[inside, 3] < 0.4 * y0 + 0.6 * y1) & (glyphs[inside, 0] > glyphs[last, 0] - 0.4 * letter)]
            # Two of them close a quotation.
            if len(marks) == 1 and marks[0] == last and after.any() and (
                    glyphs[after, 0].min() - glyphs[last, 2] < 0.6 * letter):
                x1 = glyphs[last, 0] - 1
            # Three dots before it say 'therefore'.
            before = np.flatnonzero(level & (middle_x > x0 - 3 * letter) & (middle_x < x0))
            if len(before) == 3 and (np.maximum(tall, wide)[before] < 0.4 * letter).all():
                x0 = glyphs[before, 0].min() - 1
        result.append((x0, y0, x1, y1, alone))
    glyphs[0] = 0
    return result, glyphs, labels, scale


def latex_signs(latex):
    """How many signs this puts on paper."""
    return len(re.findall(r"\\[A-Za-z]+|[^\s{}^_\\]", re.sub(
        r"\\(?:[,!:; ]|(?:math|text|operator)(?!circled)[a-z]+|begin \{[^}]*\}|end \{[^}]*\}|left|right|bf|it|rm|big+[lr]?)", " ", latex)))


def guess_tokens(written, known, count=8):
    """What probably comes next: whatever followed the same few tokens elsewhere on the page."""
    for length in (4, 3, 2, 1):
        following = known.get(tuple(written[-length:]))
        if following:
            guess = list(following[:count])
            # A guess goes on from a guess.
            while len(guess) < count:
                more = known.get(tuple((written + guess)[-length:]))
                if not more:
                    break
                guess += more[:count - len(guess)]
            return guess
    return []


def read_formulas(crops, limits, known, encoder, decoder, vocabulary):
    """LaTeX and confidence (0-1) of each cropped formula. No reading goes on for more than
    its limit of signs. `known` remembers what was read, for guess_tokens."""
    results = [("", 0.0)] * len(crops)
    # Formulas of similar length share a batch, and leave it as they finish.
    order = sorted(range(len(crops)), key=lambda number: crops[number].shape[1])
    for start in range(0, len(order), 8):
        running = order[start:start + 8]
        batch = np.stack([cv2.resize(crops[number], (384, 384), interpolation=cv2.INTER_AREA
                                     if min(crops[number].shape[:2]) > 384 else cv2.INTER_CUBIC)
                          for number in running])
        pixels = (batch.transpose(0, 3, 1, 2).astype(np.float32) / 255 - 0.5) / 0.5
        seen = encoder.run(None, {"pixel_values": pixels})[0]
        texts, doubt = [[1] for _ in running], [0.0] * len(running)
        while running:
            # The reader is asked for one token at a time, but in the same breath it can
            # confirm a guess at the next few. Only what it would have said itself counts.
            guesses = [guess_tokens(text, known) for text in texts]
            tokens = np.ones((len(running), max(len(text) + len(guess) for text, guess in zip(texts, guesses))), np.int64)
            for row, (text, guess) in enumerate(zip(texts, guesses)):
                tokens[row, :len(text) + len(guess)] = text + guess
            logits = decoder.run(None, {"input_ids": tokens, "encoder_hidden_states": seen})[0]
            going = []
            for row, (text, guess) in enumerate(zip(texts, guesses)):
                for step in range(len(guess) + 1):
                    said = logits[row, len(text) - 1]
                    following = int(said.argmax())
                    doubt[row] += float(np.log(np.exp(said - said[following]).sum()))
                    text.append(following)
                    if following == 2 or step == len(guess) or following != guess[step]:
                        break
                if text[-1] != 2:
                    # Lost: '1 2 1 2 1 2' until the end of time, read from a stain or an icon.
                    if len(text) <= FORMULA_MAX_TOKENS and latex_signs(
                            "".join(vocabulary[number] for number in text if number > 4)) <= limits[running[row]]:
                        going.append(row)
                    continue
                for length in (1, 2, 3, 4):
                    for place in range(length, len(text)):
                        known[tuple(text[place - length:place])] = text[place:place + 8]
                pieces = [vocabulary[number] for number in text if number > 4]
                # The reader forgets the backslash of these two.
                latex = "".join(" \\" + piece if piece in ("pmod", "bmod") and not before.endswith("\\") else piece
                                for before, piece in zip([""] + pieces, pieces))
                # Nothing starts with an ellipsis: these three dots are a triangle.
                latex = re.sub(r"^\s*\\ddots(?![A-Za-z])", r"\\therefore", latex)
                # Crumbs of the neighboring word look like a leading dot.
                latex = re.sub(r"^\s*(?:\\(?:cdot|quad|qquad|[,:;! ])(?![A-Za-z])\s*)+", "", latex)
                # A small fraction misread as scripts: nothing else has a bar down there.
                latex = re.sub(r"_ \{ \\overline \{ ((?:[^{}]|\{[^{}]*\})*)\} \} \^ \{ ([^{}]*)\}",
                               r"\\frac { \2} { \1}", latex)
                # A capital U between two sets joins them, and a lone raised letter is just small.
                latex = re.sub(r"(?<=[A-Z] )U(?= [A-Z])", r"\\cup", latex)
                latex = re.sub(r"^\s*(?:\{ \} )?\^ \{ ([^{}]*)\}\s*$", r"\1", latex)
                # A curly bracket in braces of its own would never find its other half.
                latex = re.sub(r"(?<![_^] )\{ (\\[{}]) \}", r"\1", latex)
                # A closing quote after a power is not in the power.
                latex = re.sub(r'\s*("|\\prime \\prime) \}\s*$', ' } "', latex)
                latex = re.sub(r"^\s*\\boldsymbol \{ ([A-Za-z]) \}\s*$", r"\1", latex)
                sure = 0.0 if "newcommand" in latex else math.exp(-doubt[row] / (len(pieces) + 1))
                results[running[row]] = latex.strip(), sure
            if len(going) < len(running):
                running, texts, doubt = ([kept[row] for row in going] for kept in (running, texts, doubt))
                seen = seen[going]
    return results


FORMULA_MODELS = None


def whole_formula(box, latex, glyphs, middles, letter):
    """The box without the words at its ends, and with the bracket it lacks."""
    x0, y0, x1, y1, alone = box
    tall, wide = glyphs[:, 3] - glyphs[:, 1], glyphs[:, 2] - glyphs[:, 0]
    level = (middles[:, 1] > y0) & (middles[:, 1] < y1)
    inside = level & (middles[:, 0] > x0) & (middles[:, 0] < x1)
    # 'p(E)'yi': the ending of the word is text.
    if re.search(r"\\(?:mathrm|operatorname|mathit|text|dim|sin)\b *(?:\{ [a-z](?: [a-z])+ \})?[ .,;:]*$", latex):
        mark = inside & (tall < 0.65 * letter) & (wide < 0.42 * letter) & (tall > 0.2 * letter) & (
            glyphs[:, 3] < 0.4 * y0 + 0.6 * y1) & (glyphs[:, 0] > x1 - 5 * letter)
        for spot in np.flatnonzero(mark)[np.argsort(-glyphs[mark, 0])]:
            # Unlike the top of a small fraction it has nothing below it.
            if not (inside & (glyphs[:, 1] > glyphs[spot, 3]) & (glyphs[:, 2] > glyphs[spot, 0])
                    & (glyphs[:, 0] < glyphs[spot, 2])).any():
                x1 = glyphs[spot, 0] - 1
                break
    word = re.match(r"\\(?:mathrm|operatorname|text) \{ ([a-z](?: [a-z])+) \}", latex)
    if word and word[1].replace(" ", "") not in LATEX_FUNCTIONS:
        first = glyphs[inside & (middles[:, 0] < x0 + letter * len(word[1]))]
        first = first[np.argsort(first[:, 0])]
        gaps = first[1:, 0] - np.maximum.accumulate(first[:, 2])[:-1]
        if len(gaps) and gaps.max() > 0.2 * letter:
            x0 = first[gaps.argmax() + 1, 0] - 1
    missing = latex.count("(") - latex.count(")")
    if missing:
        bracket = level & (tall > 1.1 * letter) & (wide < 0.7 * letter) & (
            np.abs(glyphs[:, 2] - x0) < 0.45 * letter if missing < 0 else np.abs(glyphs[:, 0] - x1) < 0.45 * letter)
        if bracket.any():
            x0, x1 = min(x0, glyphs[bracket, 0].min() - 1), max(x1, glyphs[bracket, 2].max() + 1)
    return x0, y0, x1, y1, alone


LONE_L = r"(?<![A-Za-z\\])(?<![A-Za-z0-9] )l(?![A-Za-z])(?! [A-Za-z])"


def ones_not_ells(readings):
    """The 1 of italic print is read as an l. Which one it was, the rest of the page tells."""
    together = " ; ".join(readings)
    # '[ l ]', 'l = 3', 'l - 1', 'k , l': here l is the name of something.
    named = re.search(rf"[\[|] *{LONE_L}|\( {LONE_L} \)|{LONE_L} (?:[_^=<>,|]|\\(?:in|le|ge|leq|geq|neq)\b|[-+] 1(?! \d))"
                      rf"|(?:[,=<>]|\\(?:in|le|ge|leq|geq|neq)) {LONE_L}|(?:^|; ){LONE_L}(?: ;|$)", together)
    counted = {letter for letter in re.findall(r"([A-Za-z]) _ \{ [02-9]", together)}

    def mended(latex):
        # No name stands right before a digit: m_{l4} is m_{14}.
        latex = re.sub(rf"{LONE_L}(?= \d)", "1", latex)
        if named:
            return latex
        latex = re.sub(rf"([A-Za-z]) _ \{{ {LONE_L} \}}", lambda match: f"{match[1]} _ {{ 1 }}" if match[1] in counted else match[0], latex)
        return re.sub(rf"{LONE_L}(?= [-+])|(?<=[-+] ){LONE_L}", "1", latex)

    return [mended(latex) for latex in readings]


def is_piece_of_word(latex):
    """Upright, bold or accented letters without anything to calculate, or a row of dots."""
    # '3. At' in bold, and the o of 'of' and a bold E, which are no Greek letters.
    latex = re.sub(r"^\d+ ?\.(?=.*[A-Za-z]{2})|~|\\omicron\b|\\(?=bf )", "", re.sub(r"\\mathbf \{ \\epsilon \}", r"\\mathbf { E }", latex))
    tokens = re.findall(r"\\[A-Za-z]+|[^\s{}]", latex)
    return any(token.startswith("\\") for token in tokens) and all(
        re.fullmatch(r"\\(?:math(?:rm|it|bf|tt|sf)|text[a-z]*|breve|i|c|cdots|ldots)|[A-Za-z.,^-]", token) for token in tokens)


def keep_formulas(rgb, found, languages=""):
    """The formulas that are on the page. The reader finds some in the folds of a hand, too."""
    # On a page of prose the finder sees them in italics, in 'ğı' and in three stars.
    if all(is_piece_of_word(latex) for _, _, latex, _ in found):
        return []
    strange = off_page(rgb) if found else None
    kept = []
    for (box, alone, latex, confidence), mended in zip(found, ones_not_ells([formula[2] for formula in found])):
        # A drawing full of circles.
        if len(re.findall(r"\\(?:textcircled|boxed)\b", latex)) >= 3:
            continue
        # The letters of the answers: 'D)' above 'E)'.
        if re.fullmatch(r"(?:[A-E]\))+", re.sub(r"\\(?:begin|end) ?\{ ?array ?\}(?: \{ [lcr] \})?|\\(?:mathsf|mathrm|mathbf|textsc|text)\b|[\\\s{}]", "", latex)):
            continue
        # A bent word at the end of a line: 'fizik_{sel}', 'tümle-'.
        upright = re.fullmatch(r"\\(?:mathrm|text|operatorname) \{ ((?:\\ |[a-zçğıöşü] )+(?:- )?(?:_ \{ (?:[A-Za-z] )+\} )?)\}", latex)
        word = re.sub(r"[\\\s{}_]", "", upright[1]).lower() if upright else ""
        # Two raised letters by themselves are the 'ya' of a word on a bent line.
        if re.fullmatch(r"\^ (?:\{ )?\\mathrm \{ [a-z] [a-z] \}(?: \})?", latex):
            continue
        if len(word) > 4 and (word.endswith("-") or any(speller.knows(word) for speller in spellers(languages).values())):
            continue
        if share_in(strange, box) < 0.3:
            kept.append((box, alone, mended, confidence))
    # The others may have been folds and shadows.
    return [] if all(is_piece_of_word(latex) for _, _, latex, _ in kept) else kept


def with_limits(boxes, letter, page=None):
    """What stands under a sum is found as a formula of its own now and then. It goes back."""
    boxes = list(boxes)

    def is_small(box):
        if box[3] - box[1] < 1.6 * letter:
            return True
        # A wide box with next to nothing in it.
        if page is None or box[3] - box[1] > 2.6 * letter:
            return False
        part = page[max(0, int(box[1])):int(box[3]) + 1, max(0, int(box[0])):int(box[2]) + 1]
        filled = np.flatnonzero((part < 128).sum(axis=0) > 1)
        return len(filled) > 0 and np.percentile(filled, 98) - np.percentile(filled, 2) < 0.4 * part.shape[1]

    for low in sorted(boxes, key=lambda box: box[1]):
        for number, high in enumerate(boxes):
            if (high is not low and is_small(low) and 1.6 * letter < high[3] - high[1] and -letter < low[1] - high[3] < 0.5 * letter
                    and high[0] < low[0] and low[2] < high[2] and high[4]):
                boxes[number] = (*high[:3], max(high[3], low[3]), high[4])
                boxes.remove(low)
                break
    return boxes


def page_formulas(rgb, args, boxes=None):
    """Formulas on the page, or in these boxes: (box in page fractions, stands alone, LaTeX, confidence)."""
    global FORMULA_MODELS
    if FORMULA_MODELS is None:
        # Loaded inside each worker: the runtime's threads do not survive a fork.
        FORMULA_MODELS = load_formula_models(args.formulas, max(1, (os.cpu_count() or 1) // args.page_jobs))
    h, w = rgb.shape[:2]
    boxes = boxes or find_formulas(rgb, FORMULA_MODELS[0])
    body = letter_height(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)) if boxes else None
    clear = None
    if body:
        clear = even_ink(rgb, body)
        boxes, glyphs, labels, scale = fit_formulas(with_limits(boxes, body, clear), clear, body)
        clear = np.dstack([clear] * 3)
        middles = (glyphs[:, :2] + glyphs[:, 2:]) / 2

    def cut_out(page, box, soften=False, smooth=False):
        x0, y0, x1, y1 = box[:4]
        pad = max(3, round(0.12 * min(y1 - y0, x1 - x0)))
        left, top = max(0, int(x0) - pad), max(0, int(y0) - pad)
        crop = page[top:int(y1) + pad + 1, left:int(x1) + pad + 1]
        if not body:
            return crop
        # Crumbs of the neighbors turn into dots, hats and primes.
        tall, wide = crop.shape[:2]
        part = labels[int(top * scale):int((top + tall) * scale) + 1, int(left * scale):int((left + wide) * scale) + 1]
        numbers = np.unique(part)
        strange = numbers[~((middles[numbers] > (x0, y0)) & (middles[numbers] < (x1, y1))).all(axis=1) & (numbers > 0)]
        paper = np.percentile(crop, 80, axis=(0, 1))
        if len(strange):
            crumbs = cv2.dilate(np.isin(part, strange).astype(np.uint8), np.ones((7, 7), np.uint8))
            # Up to the blur of its own letters, not of theirs.
            crumbs[np.isin(cv2.dilate(np.where(np.isin(part, strange), 0, part).astype(np.float32), np.ones((3, 3))), 0, invert=True)] = 0
            crumbs = cv2.resize(crumbs, None, fx=1 / scale, fy=1 / scale, interpolation=cv2.INTER_NEAREST)[:tall, :wide]
            crop = crop.copy()
            crop[:crumbs.shape[0], :crumbs.shape[1]][crumbs > 0] = paper
        if smooth:
            # Glare breaks the letters into grains; out of focus they are letters again.
            crop = cv2.GaussianBlur(crop, (0, 0), 0.08 * body).astype(np.float32)
            dark, light = np.percentile(crop, (3, 80))
            crop = np.clip((crop - dark) / max(1, light - dark) * 255, 0, 255).astype(np.uint8)
            paper = np.full(3, 255)
        # A single letter blown up to fill the whole picture looks like anything but itself.
        # Smaller, the grain of the paper and of pale print is gone, but so are the
        # differences between the smallest letters.
        shrink = min(1.0, 28 / body) if soften or x1 - x0 < 1.3 * body else 1.0
        crop = cv2.resize(crop, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
        side, above = (max(0, math.ceil((least * body - length) * shrink / 2)) for least, length in ((3, wide), (1.8, tall)))
        return cv2.copyMakeBorder(crop, above, above, side, side, cv2.BORDER_CONSTANT, value=paper.tolist())

    def read(page, numbers, soften=False, smooth=False):
        """Read these boxes, and believe no reading that would not fit into its box."""
        # Signs side by side that fit into the box.
        room = [4 * (boxes[i][2] - boxes[i][0] + 0.5 * body) / body if body else math.inf for i in numbers]
        answers = read_formulas([cut_out(page, boxes[i], soften, smooth) for i in numbers], [2 * signs for signs in room],
                                known, *FORMULA_MODELS[1:])
        for signs, (latex, confidence) in zip(room, answers):
            rows = 2 if re.search(r"frac|matrix|array|aligned|stack|atop|set|sum|prod|int|lim|\^.*_|_.*\^", latex) else 1
            yield latex, confidence if latex_signs(latex) <= rows * signs else 0.0

    known = {}
    readings = list(read(rgb, range(len(boxes))))
    if body:
        again = []
        for i, (latex, confidence) in enumerate(readings):
            box = whole_formula(boxes[i], latex, glyphs, middles, body)
            # Faded letters read better with their ink restored, clear ones as they are.
            if confidence < 0.9 or box != boxes[i]:
                again.append((i, box != boxes[i]))
                boxes[i] = box
        for (i, mended), reading in zip(again, read(clear, [i for i, _ in again])):
            if mended or reading[1] > readings[i][1]:
                readings[i] = reading
        for way in ({"soften": True}, {"smooth": True}):
            again = [i for i, (_, confidence) in enumerate(readings) if confidence < 0.85]
            for i, (latex, confidence) in zip(again, read(clear, again, **way)):
                if confidence > readings[i][1]:
                    # Smoothed letters look bold.
                    readings[i] = re.sub(r"\\mathbf \{ (\w) \}", r"\1", latex) if "smooth" in way else latex, confidence
    found = []
    for (x0, y0, x1, y1, alone), (latex, confidence) in zip(boxes, readings):
        plain = re.sub(r"\\(math|text|under(left|right)arrow)[a-z]*|\\[,!:; ]|[{}\s]", "", latex)
        plain = plain.strip(".,;:~`'")
        # 'xi' or '12' is a word or a number, and a block of words (an address, a
        # caption) is no formula either: OCR reads those better.
        written = sum(map(len, re.findall("[A-Za-z]{4,}", re.sub(r"\\[a-z]+|[~.]", " ", plain))))
        prose = written >= 20 and written >= 0.5 * len(re.sub(r"\\[a-z]+", "", plain))
        # 'Çözüm:' in italics: letters and nothing else.
        tokens = re.findall(r"\\[A-Za-z]+|[^\s{}]", re.sub(r"\\[,!:; ]|~", " ", latex))
        prose = prose or (sum(bool(re.match(r"[A-Za-z]|\\(?:var)?sigma", token)) for token in tokens) >= 4 and not any(
            re.fullmatch(r"[^A-Za-z.,:;\\]", token) or token.startswith("\\") and not re.match(
                r"\\(?:(?:var)?sigma|c|O|[A-Za-z]*(?:math|text)[a-z]*|operatorname|bf|it|rm|(?:dd?)ot|hat|tilde|breve)$", token)
            for token in tokens))
        # A single big letter is the initial that opens a chapter.
        tokens = re.findall(r"\\[A-Za-z]+|[^\s{}]", latex)
        letter = ((alone or body and y1 - y0 > 2.2 * body) and re.fullmatch("[A-Za-z]", (tokens or [""])[-1])
                  and all(token[1:] in {*LATEX_ACCENTS, *LATEX_FONTS, *LATEX_ALPHABETS} for token in tokens[:-1]))
        # A grid with nothing in it.
        empty = not re.search(r"\\[A-Za-z]|[^\W_]|[=<>+-]", re.sub(r"\\begin \{[^{}]*\}(?: \{[^{}]*\})?|\\end \{[^{}]*\}|\\hline|\\[hv]space \{[^{}]*\}", "", latex))
        # One sign as big as a hand: the edge of the page.
        letter = letter or body and latex_signs(latex) <= 2 and max(x1 - x0, y1 - y0) > 8 * body
        if (confidence >= FORMULA_NONSENSE and plain and not prose and not letter
                and not re.fullmatch(r"[A-Za-z]{2,}|\d[\d,]*|\^?[oO]", plain) and not empty):
            found.append(((x0 / w, y0 / h, x1 / w, y1 / h), alone, latex, confidence))
    return keep_formulas(rgb, found, args.ocr_lang)


def letter_centers(text, left, width):
    """About where in a word each of its letters stands."""
    shares = [0.55 if ch in "iıljtfrI.,:;'’!()[]" else 1.5 if ch in "mwMW" else 1 for ch in text]
    return [left + width * (sum(shares[:i]) + share / 2) / sum(shares) for i, share in enumerate(shares)]


def place_formulas(words, formulas, letter):
    """Swap the words Tesseract made of each formula for a mark that stands for it.
    `letter` is the letter size in page fractions (width, height)."""
    words = [(FORMULA_MARKS.sub("", word[0]), *word[1:]) for word in words]
    for number, ((x0, y0, x1, y1), alone, latex, _) in enumerate(formulas):
        mark = chr(FORMULA_MARK + number)
        end = re.sub(r"[\s{}]", "", latex)[-1:]
        middle = (y0 + y1) / 2
        kept, before, after = [], "", ""
        tall = y1 - y0 > 2.2 * letter[1]
        start, stop = x0, x1
        row = []
        for word in words:
            text, left, top, width, height, line = word
            shared = min(x1, left + width) - max(x0, left)
            # A tall formula swallows whatever was read inside it, sums' bounds too.
            level = top <= middle <= top + height or (
                (alone or tall or not re.search(r"\w", text)) and y0 <= top + height / 2 <= y1)
            if top <= middle <= top + height and not alone:
                row.append(word)
            if not level or shared <= 0.05 * width or not text:
                kept.append(word)
                continue
            if FORMULA_MARKS.search(text):
                kept.append(word)
                continue
            # Letters sticking out of the box belong to the sentence: (n, n'nin, x.
            centers = letter_centers(text, left, width)
            head = "".join(ch for ch, center in zip(text, centers) if center < x0)
            tail = "".join(ch for ch, center in zip(text, centers) if center > x1)
            ending = re.search(r"['’‘`´][a-zçğıöşü]{1,8}\W*$", text)
            if ending and centers[ending.start()] > x1 - 0.5 * letter[0]:
                # x'in: the ending is no formula, however little of it there is.
                head, tail = re.sub(r"[^(\[“\"]", "", head), ending.group()
            elif shared >= 0.7 * width:
                head, tail = re.sub(r"[^(\[“\"]", "", head), re.sub(r"[^)\].,;:!?”\"]", "", tail)
                if not tail and text[-1] in ",.;" and text[-1] != end and not tall and left + width > x1 - letter[0]:
                    tail = text[-1]
            elif len(text) >= 5 and not head and len(tail) >= 0.6 * len(text) and text.rstrip(".,;:").isalpha():
                # A whole word that the box only touches; or the last letter glued to it.
                tail = text[1:] if text[0] == end else text
            before, after = before + head, after + tail
            start, stop = min(start, left) if head else start, max(stop, left + width) if tail else stop
        if row:
            # Sit on the row as an ordinary word, as tall as its nearest neighbor.
            near = min(row, key=lambda word: max(x0 - word[1] - word[3], word[1] - x1))
            top, height, line = near[2], near[4], near[5]
        else:
            top, height, line = middle - letter[1] / 2, letter[1], ("formula", str(number), "0", "0")
        # 'Hern' was 'Her n', but in n'nin the ending stays attached.
        before += " " if re.search(r"\w$", before) else ""
        if after[:1] == end and end in ",.;:":
            after = after[1:]
        after = (" " if re.match(r"\w", after) else "") + after
        word = (before + mark + after, start, top, stop - start, height, line)
        place = next((i for i, other in enumerate(kept) if other[5] == line), None)
        if place is None:
            # A line of its own goes after the nearest line above it, or before the one below.
            rows = [(other[2] + other[4] / 2 - middle, i) for i, other in enumerate(kept)]
            column = [(gap, i) for gap, i in rows if kept[i][1] < x1 + 0.3 and kept[i][1] + kept[i][3] > x0]
            if column:
                # The short last line of a paragraph ends before a centered formula begins,
                # but it starts where the others do.
                beside = {kept[i][5] for _, i in column}
                left = min(other[1] for other in kept if other[5] in beside) - letter[0]
                column = [(gap, i) for gap, i in rows if left <= kept[i][1] < x1 + 0.3]
            column = column or rows
            above = max(((gap, i) for gap, i in column if gap < 0), default=None)
            below = min(((gap, i) for gap, i in column if gap >= 0), default=None)
            if above:
                place = max(i for i, other in enumerate(kept) if other[5] == kept[above[1]][5]) + 1
            elif below:
                place = min(i for i, other in enumerate(kept) if other[5] == kept[below[1]][5])
            else:
                place = len(kept)
        kept.insert(place, word)
        words = kept
    for i, word in enumerate(words):
        mark = FORMULA_MARKS.search(word[0])
        right = word[1] + word[3]
        behind = [(other[1], k) for k, other in enumerate(words) if other[5] == word[5] and other[0] and other[1] > word[1] and k != i]
        if not mark or not behind:
            continue
        left, following = min(behind)
        text, _, top, width, *rest = words[following]
        close = left - right < letter[0]
        last = re.sub(r"[\s{}]", "", formulas[ord(mark.group()) - FORMULA_MARK][2])[-1:]
        # The last letter of the formula again, stuck to the next word: 'x in B Band'.
        if close and re.fullmatch(r"[A-Z][a-zçğıöşü]{2,}\W*", text) and text[0] == last:
            words[following] = (text[1:], left, top, width, *rest)
        # An ending whose apostrophe got lost. Those that are words as well stay apart.
        elif close and word[0].endswith(mark.group()) and TURKISH_ENDING.fullmatch(text):
            words[following] = ("", left, top, width, *rest)
            words[i] = (word[0] + "’" + text, word[1], word[2], left + width - word[1], *word[4:])
    return [word for word in words if word[0]]


def worker_init():
    # Each worker handles one page; nested thread pools only oversubscribe.
    cv2.setNumThreads(1)
    os.environ["OMP_THREAD_LIMIT"] = "1"


def rendered_pages(pages, args, work):
    """Yield (page, result or exception) of `work` in input order, working ahead in parallel."""
    args.page_jobs = max(1, min(args.jobs, len(pages)))
    if args.jobs == 1 or len(pages) <= 1:
        for index, (path, label) in enumerate(pages):
            try:
                yield (path, label), work(index, path, label, args)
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
            queue.append(((path, label), pool.submit(work, index, path, label, args)))
            if len(queue) > args.jobs:
                break
        while queue:
            page, future = queue.popleft()
            try:
                outcome = future.result()
            except Exception as exc:
                outcome = exc
            for index, (path, label) in upcoming:
                queue.append(((path, label), pool.submit(work, index, path, label, args)))
                break
            yield page, outcome
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


# ---------------------------------------------------------------------------
# Paragraphs as text that a person can edit, and back: # for headings, ** for bold,
# * for italic, $ around formulas. Corrections are kept in this form.

def tidy_latex(latex):
    r"""'\\frac { 1 } { 1 8 }' as people write it: '\\frac{1}{18}'."""
    result = ""
    for token in latex.split():
        # Only a command needs a space, to keep it apart from a letter.
        result += " " * bool(re.search(r"\\[A-Za-z]+$", result) and token[0].isalpha()) + token
    return result


def marked(text, formulas, styles, escape, formula, signs):
    """Text with its bold and italic between `signs`, its formulas by `formula`, the rest by `escape`."""
    opening, closing = {}, {}
    for start, end, style in styles:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if style in signs and start < end:
            opening[start], closing[end] = signs[style]
    result, plain = [], 0
    for place in range(len(text) + 1):
        number = ord(text[place]) - FORMULA_MARK if place < len(text) else -1
        special = 0 <= number < len(formulas)
        if special or place in opening or place in closing or place == len(text):
            result += [escape(text[plain:place]), closing.get(place, ""), opening.get(place, "")]
            plain = place
        if special:
            result.append(formula(formulas[number][2]))
            plain = place + 1
    return "".join(result)


MARKDOWN_SIGNS = {"b": ("**", "**"), "i": ("*", "*"), "bi": ("***", "***")}
# Bold is what headings are anyway.
HEADING_SIGNS = {"i": ("*", "*"), "bi": ("*", "*")}


def written(text, formulas, styles=(), heading=0):
    """A paragraph or a table cell as editable text."""
    result = marked(text, formulas, styles, lambda plain: re.sub(r"([\\*$])", r"\\\1", plain),
                    lambda latex: f"${tidy_latex(latex)}$", HEADING_SIGNS if heading else MARKDOWN_SIGNS)
    if text.startswith("#"):
        result = result.replace("#", "\\#", 1)
    return "#" * heading + " " * bool(heading) + result


def unwritten(source, formulas):
    """What `written` made: (text, formulas, styles, heading). New formulas join the list."""
    formulas = list(formulas)
    heading = re.match(r"(#{1,3}) +", source)
    source = source[heading.end():] if heading else source
    text, styles, opened = "", [], {}
    # A lone star or dollar is just that.
    for piece in re.findall(r"\\[\\*$#]|\$[^$\n]+\$|\*{1,3}|.", source, re.DOTALL):
        if len(piece) > 2 and piece[0] == piece[-1] == "$":
            latex = piece[1:-1].strip()
            number = next((i for i, formula in enumerate(formulas) if tidy_latex(formula[2]) == tidy_latex(latex)), len(formulas))
            if number == len(formulas):
                formulas.append(((0, 0, 0, 0), True, latex, 1.0))
            text += chr(FORMULA_MARK + number)
        elif set(piece) == {"*"}:
            style = ("i", "b", "bi")[len(piece) - 1]
            if style in opened:
                styles.append((opened.pop(style), len(text), style))
            else:
                opened[style] = len(text)
        else:
            text += piece[1] if len(piece) == 2 else piece
    # Never closed: stars that belong to the text.
    for style, place in sorted(opened.items(), key=lambda item: -item[1]):
        stars = "*" * {"i": 1, "b": 2, "bi": 3}[style]
        text = text[:place] + stars + text[place:]
        styles = [tuple(side + len(stars) * (side >= place) for side in span[:2]) + span[2:] for span in styles]
    return text, formulas, sorted(styles), len(heading[1]) if heading else 0


def moved_spans(old, new, spans):
    """The spans of the old text in the new one: a corrected word keeps its color."""
    if not spans or old == new:
        return list(spans)
    steps = difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()

    def moved(place, last):
        # What was put in between belongs to neither side.
        for _, a, b, c, d in steps:
            if a < place <= b if last else a <= place < b:
                return d if place == b else c + min(place - a, d - c)
        return len(new)

    places = [(moved(start, False), moved(end, True), value) for start, end, value in spans]
    return [(start, end, value) for start, end, value in places if start < end]


def kept_marks(old, new, marks):
    """The marks of the old text on the words that are still the same in the new one."""
    before, after = ([match.span() for match in re.finditer(r"\S+", text)] for text in (old, new))
    same = difflib.SequenceMatcher(None, [old[a:b] for a, b in before], [new[a:b] for a, b in after], autojunk=False)
    moved = {before[a + i]: after[b + i][0] for a, b, length in same.get_matching_blocks() for i in range(length)}
    result = []
    for start, end, value in marks:
        for low, high in moved:
            a, b = max(start, low), min(end, high)
            if a < b and re.search(r"\w", old[a:b]):
                result.append((a - low + moved[low, high], b - low + moved[low, high], value))
    return sorted(result)


def marks_by_line(old, lines, marks):
    """The same for a text that a person may have cut into several lines."""
    left, start, result = kept_marks(old, "\n".join(lines), marks), 0, []
    for line in lines:
        result.append([(a - start, b - start, value) for a, b, value in left if start <= a < start + len(line)])
        start += len(line) + 1
    return result


def settled_formulas(text, formulas):
    """Text and formulas after a person said that they are right."""
    for number in {ord(ch) - FORMULA_MARK for ch in text}:
        if 0 <= number < len(formulas) and formulas[number][3] < 1:
            text = text.replace(chr(FORMULA_MARK + number), chr(FORMULA_MARK + len(formulas)))
            formulas = [*formulas, (*formulas[number][:3], 1.0)]
    return text, formulas


def is_right(fix):
    """Whether a person looked at all of it, and not only at the word they changed."""
    return fix.get("right", False) or fix["now"] == fix["was"]


def corrected(paragraphs, fixes):
    """The paragraphs with a person's corrections, and the corrections that found no place.

    A correction knows what it corrects by its text. Should a later reading differ a
    little, the most similar paragraph gets it. Each paragraph and cell learns its
    "source", and "fixed" when a person has seen it. A correction with an "order" says
    how the paragraphs, tables and pictures follow each other, one with "steps" which rows
    and columns of a table came and went. The cells of new ones have places below zero.
    What was doubtful stays so until the word is another one, or the fix says "right".
    """
    orders, shapes = [fix for fix in fixes if "order" in fix], [fix for fix in fixes if "steps" in fix]
    fresh = {fix["place"]: fix for fix in fixes if "was" in fix and fix["place"] < 0}
    fixes = [fix for fix in fixes if "was" in fix and fix["place"] >= 0]
    spots, blank = [], []
    for number, paragraph in enumerate(paragraphs):
        if "table" in paragraph:
            for row in paragraph["table"]["rows"]:
                for cell in row:
                    spots += [(number, cell, i, written(text, paragraph["formulas"], spans))
                              for i, (text, spans) in enumerate(zip(cell["texts"], cell["styles"]))]
                    if not cell["texts"] and not cell["merged"]:
                        blank.append((number, cell, 0, ""))
        elif "pictures" in paragraph:
            spots += [(number, picture, i, "![]") for i, picture in enumerate(paragraph["pictures"])]
        else:
            spots.append((number, None, 0, paragraph["text"] if "code" in paragraph else written(paragraph["text"], paragraph["formulas"], paragraph["styles"], paragraph["heading"])))
    # Empty cells can be filled. They come last, so that they move no other place.
    spots += blank
    # What each paragraph, table or picture is known by when it moves.
    keys = {}
    for place, (number, _, _, source) in enumerate(spots):
        if "zone" not in paragraphs[number] and (source or number not in keys):
            place, known = keys.get(number, (place, ""))
            keys[number] = place, f"{known}\t{source}" if known else source
    chosen, lost = {}, []
    for exact in (True, False):
        rest, lost = (fixes if exact else lost), []
        for fix in rest:
            free = [i for i in range(len(spots)) if i not in chosen]
            if exact:
                same = [i for i in free if spots[i][3] == fix["was"]]
                place = min(same, key=lambda i: abs(i - fix["place"]), default=None)
            else:
                alike = [(difflib.SequenceMatcher(None, fix["was"], spots[i][3], autojunk=False).ratio(), -abs(i - fix["place"]), i)
                         for i in free if len(fix["was"]) >= 12]
                place = max(alike)[2] if alike and max(alike)[0] > 0.8 else None
            if place is None:
                lost.append(fix)
            else:
                chosen[place] = fix
    result = {number: [paragraph] for number, paragraph in enumerate(paragraphs)}
    # From the end, so that a line added to a cell moves none still to come.
    for place in reversed(range(len(spots))):
        number, cell, i, source = spots[place]
        fix = chosen.get(place)
        now, right = (fix["now"], is_right(fix)) if fix else (None, False)
        lines = [line for line in now.split("\n") if line.strip()] if now is not None else ()
        if cell is not None and "data" in cell:
            cell["spot"] = (place, source, now)
            continue
        if cell is not None:
            table = result[number][0]
            empty = not cell["texts"]
            if right:
                cell.setdefault("settled", set()).add(place)
            cell.setdefault("spots", []).insert(0, (place, source, now, len(lines) if now is not None else int(not empty), None if empty else cell["boxes"][i]))
            if now is not None:
                parts, before, inks = [], "" if empty else cell["texts"][i], () if empty else cell["colors"][i]
                for line in lines:
                    text, table["formulas"], styles, _ = unwritten(line, table["formulas"])
                    if right:
                        text, table["formulas"] = settled_formulas(text, table["formulas"])
                    parts.append((text, styles))
                doubts = () if empty or right else cell["doubts"][i]
                cell["colors"][i:i + 1] = [moved_spans(before, text, inks) for text, _ in parts]
                cell["texts"][i:i + 1] = [text for text, _ in parts]
                cell["styles"][i:i + 1] = [styles for _, styles in parts]
                cell["doubts"][i:i + 1] = marks_by_line(before, [text for text, _ in parts], doubts)
            continue
        paragraph = result[number][0]
        if now is not None:
            result[number] = []
            before, doubts, hints = paragraph["text"], list(paragraph["doubts"]), paragraph.get("hints", ())
            # What was joined to it brings its own doubts along.
            for other, other_fix in sorted(chosen.items()):
                if spots[other][1] is None and spots[other][3] and not other_fix["now"].strip() and spots[other][3] in now:
                    joined = paragraphs[spots[other][0]]
                    doubts += [(start + len(before) + 1, end + len(before) + 1, value) for start, end, value in joined["doubts"]]
                    before += " " + joined["text"]
            if "code" in paragraph:
                # Its lines belong together, and its signs are nobody's but its own.
                doubts = [] if right else kept_marks(before, now, paragraph["doubts"])
                result[number] = [dict(paragraph, text=now.strip("\n"), doubts=doubts, spot=(place, source, now), settled=right)]
                continue
            for line in lines or [""]:
                text, formulas, styles, heading = unwritten(line, paragraph["formulas"])
                if right:
                    text, formulas = settled_formulas(text, formulas)
                result[number].append(dict(paragraph, text=text, formulas=formulas, styles=styles, heading=heading, doubts=[], hints=[],
                                           colors=moved_spans(paragraph["text"], text, paragraph.get("colors", ()))))
            if not right:
                for part, left in zip(result[number], marks_by_line(before, [part["text"] for part in result[number]], doubts)):
                    part["doubts"] = merged_doubts(left, odd_places(part["text"], part["formulas"]))
                if len(lines) == 1:
                    result[number][0]["hints"] = kept_marks(paragraph["text"], result[number][0]["text"], hints)
        for part in result[number]:
            part["spot"], part["settled"] = (place, source, now), right
    for number, key in keys.items():
        for part in result[number]:
            part["key"] = key
    tables = {number: key for number, key in keys.items() if "table" in paragraphs[number]}
    for fix in shapes:
        same = [number for number, key in tables.items() if key[1] == fix["table"]]
        number = min(same, key=lambda number: abs(tables[number][0] - fix["place"]), default=None)
        if number is None:
            alike, number = max(((difflib.SequenceMatcher(None, fix["table"], key[1], autojunk=False).ratio(), number) for number, key in tables.items()
                                 if fix["size"] == table_size(paragraphs[number]["table"])), default=(0, None))
            number = number if alike > 0.8 else None
        if number is None:
            lost.append(fix)
            continue
        del tables[number]
        paragraph = result[number][0]
        paragraph["steps"] = fix["steps"]
        paragraph["table"] = reshaped(paragraph["table"], fix["steps"])
        for cell in (cell for row in paragraph["table"]["rows"] for cell in row if cell.get("new") is not None):
            now = fresh.pop(cell["new"], {}).get("now")
            lines = [line for line in (now or "").split("\n") if line.strip()]
            cell["spots"] = [(cell["new"], "", now, len(lines), None)]
            for line in lines:
                text, paragraph["formulas"], styles, _ = unwritten(line, paragraph["formulas"])
                for name, value in (("texts", text), ("styles", styles), ("doubts", []), ("colors", [])):
                    cell[name].append(value)
    lost += fresh.values()
    sequence = sorted(result)
    for fix in orders:
        moved = in_order(keys, fix["order"])
        if moved is None:
            lost.append(fix)
        else:
            # Heads and what nobody can move keep their places.
            free = iter(moved)
            sequence = [next(free) if number in keys else number for number in sequence]
    return [paragraph for number in sequence for paragraph in result[number]], lost


def table_size(table):
    return [len(table["rows"]), len(table["widths"])]


def reshaped(table, steps):
    """A table with rows and columns put in or taken out: "row+", "row-", "column+" or
    "column-", where, and a number that names the new cells for good."""
    rows, widths = [[dict(cell) for cell in row] for row in table["rows"]], list(table["widths"])
    gone = list(table.get("gone", ()))
    empty = {"texts": (), "styles": (), "doubts": (), "colors": (), "boxes": (), "lines": ()}

    def new(cell, name, **changes):
        return dict(cell, **{key: [] for key in empty}, **{"spots": [], "merged": False, "new": -(100 * name[0] + name[1] + 1), **changes})

    for kind, at, *name in steps:
        if kind == "row+":
            model, below = rows[max(0, at - 1)], rows[at] if at < len(rows) else ()
            joined = {cell["column"] for cell in below if cell["merged"]}
            rows.insert(at, [new(cell, (name[0], i), merged=cell["column"] in joined) for i, cell in enumerate(model)])
        elif kind == "row-" and len(rows) > 1:
            row = rows.pop(at)
            gone += [spot for cell in row for spot in cell.get("spots", ())]
            below = rows[at] if at < len(rows) else ()
            for i, cell in enumerate(below):
                over = next((other for other in row if other["column"] == cell["column"]), None)
                if cell["merged"] and over and not over["merged"]:
                    # The cell that reached down here goes on without its top.
                    gone = [spot for spot in gone if spot not in over.get("spots", ())]
                    below[i] = dict(over, bottom=cell["bottom"])
            edge, side = (rows[0], "top") if at == 0 else (rows[-1], "bottom") if at == len(rows) else ((), "")
            for cell in edge:
                cell[side] = cell[side] or any(other[side] for other in row)
        elif kind == "column+":
            for number, row in enumerate(rows):
                inside = next((cell for cell in row if cell["column"] < at < cell["column"] + cell["span"]), None)
                place = sum(cell["column"] < at for cell in row)
                for cell in row:
                    cell["column"] += cell["column"] >= at
                if inside:
                    inside["span"] += 1
                else:
                    row.insert(place, new(row[max(0, place - 1)], (name[0], number), column=at, span=1))
            total = sum(widths)
            widths.insert(at, sorted(widths)[len(widths) // 2])
            widths = [round(width * total / sum(widths)) for width in widths]
        elif kind == "column-" and len(widths) > 1:
            for row in rows:
                for cell in [cell for cell in row if cell["column"] <= at < cell["column"] + cell["span"]]:
                    if cell["span"] > 1:
                        cell["span"] -= 1
                        continue
                    row.remove(cell)
                    gone += cell.get("spots", ())
                    edge, side = (row[:1], "left") if at == 0 else (row[-1:], "right") if at == len(widths) - 1 else ((), "")
                    for other in edge:
                        other[side] = other[side] or cell[side]
                for cell in row:
                    cell["column"] -= cell["column"] > at
            total = sum(widths)
            del widths[at]
            widths = [round(width * total / sum(widths)) for width in widths]
    return dict(table, rows=rows, widths=widths, gone=gone)


def in_order(keys, order):
    """The numbers of the paragraphs as a person arranged them. What a later reading
    brought along stays behind the one it follows. None if too little is left of it all."""
    found, free = [], dict(keys)
    for place, was in order:
        same = [number for number, key in free.items() if key[1] == was]
        number = min(same, key=lambda number: abs(free[number][0] - place), default=None)
        if number is None and len(was) >= 12:
            alike, number = max(((difflib.SequenceMatcher(None, was, key[1], autojunk=False).ratio(), number)
                                 for number, key in free.items()), default=(0, None))
            number = number if alike > 0.8 else None
        if number is not None:
            found.append(number)
            del free[number]
    if len(found) < 0.5 * len(order):
        return None
    for number in sorted(free):
        before = max((other for other in found if other < number), default=None)
        found.insert(found.index(before) + 1 if before is not None else 0, number)
    return found


def is_removed(spot):
    return spot[2] is not None and not spot[2].strip()


def without_removed(paragraphs):
    """What a person took out is gone from the document, not an empty line in it."""
    result = []
    for paragraph in paragraphs:
        if "pictures" in paragraph:
            pictures = [picture for picture in paragraph["pictures"] if not is_removed(picture.get("spot", ("", "", None)))]
            if pictures:
                result.append(dict(paragraph, pictures=pictures))
        elif not is_removed(paragraph.get("spot", ("", "", None))):
            result.append(paragraph)
    return result


def corrected_words(words, formulas, paragraphs):
    """The words of a page with the corrections, for the hidden text of a PDF: a new word
    stands where the old one was."""
    texts = [plain_text(word[0], formulas) for word in words]

    def replace(indices, now):
        if not indices:
            return
        new = now.split()
        for step, a, b, c, d in difflib.SequenceMatcher(None, [texts[i] for i in indices], new, autojunk=False).get_opcodes():
            if step == "equal":
                continue
            if b - a == d - c:
                for i, text in zip(indices[a:b], new[c:d]):
                    texts[i] = text
            elif a < b:
                for i in indices[a:b]:
                    texts[i] = ""
                texts[indices[a]] = " ".join(new[c:d])
            else:
                beside = indices[max(0, a - 1)]
                texts[beside] = " ".join([texts[beside], *new[c:d]] if a else [*new[c:d], texts[beside]])

    for _, group in itertools.groupby((paragraph for paragraph in paragraphs if "words" in paragraph),
                                      key=lambda paragraph: paragraph["spot"][0] if "spot" in paragraph else id(paragraph)):
        group = list(group)
        if "table" in group[0]:
            for cell in (cell for row in group[0]["table"]["rows"] for cell in row):
                line = 0
                for _, _, now, count, box in cell.get("spots", ()):
                    if now is not None and box:
                        inside = [i for i in group[0]["words"] if box[0] <= words[i][1] + words[i][3] / 2 <= box[2]
                                  and box[1] <= words[i][2] + words[i][4] / 2 <= box[3]]
                        replace(sorted(inside, key=lambda i: words[i][1]), " ".join(
                            plain_text(text, group[0]["formulas"]) for text in cell["texts"][line:line + count]))
                    line += count
        elif "spot" in group[0] and group[0]["spot"][2] is not None:
            replace(group[0]["words"], " ".join(plain_text(part["text"], part["formulas"]) for part in group))
    return [(text, *word[1:]) for text, word in zip(texts, words) if text]


# ---------------------------------------------------------------------------
# Spelling, where Hunspell's library and dictionaries are installed; LibreOffice and
# most desktops bring them along. Without them everything stays as it was read.
DICTIONARIES = {"tur": "tr_TR", "eng": "en_US"}
# What OCR confuses when it forgets an accent, both ways.
ACCENT_PAIRS = {letter: pair for pair in ("cç", "gğ", "ıi", "oö", "sş", "uü", "CÇ", "GĞ", "Iİ", "OÖ", "SŞ", "UÜ") for letter in pair}
SPELLING_LETTERS = "abcçdefgğhıijklmnoöprsştuüvyzqwx"
# Good Turkish that the dictionary does not know.
SPELLED_WELL = re.compile(r"[dD]olayısı|[kK]riptografi|[çÇ]evrimiçi|[nN]icelendirilmiş")


class Speller:
    def __init__(self, library, language):
        folder = os.environ.get("PAPER_EXORCIST_DICTIONARIES", "/usr/share/hunspell")
        files = [os.path.join(folder, f"{DICTIONARIES[language]}.{kind}") for kind in ("aff", "dic")]
        if not all(map(os.path.isfile, files)):
            raise OSError(files[1])
        self.library = library
        self.handle = ctypes.c_void_p(library.Hunspell_create(*(file.encode() for file in files)))
        self.encoding = library.Hunspell_get_dic_encoding(self.handle).decode()

    @functools.lru_cache(100000)
    def knows(self, word):
        try:
            return bool(self.library.Hunspell_spell(self.handle, word.encode(self.encoding)))
        except UnicodeEncodeError:
            return False


@functools.lru_cache(None)
def spellers(ocr_lang):
    """A Speller for each language that has a dictionary."""
    name = next(filter(None, (ctypes.util.find_library(f"hunspell-{version}") for version in ("1.7", "1.8", "1.6"))), None)
    found = {}
    if name:
        try:
            library = ctypes.CDLL(name)
            library.Hunspell_create.restype = ctypes.c_void_p
            library.Hunspell_get_dic_encoding.restype = ctypes.c_char_p
        except (OSError, AttributeError):
            return found
        for language in ocr_lang.split("+"):
            if language in DICTIONARIES:
                with contextlib.suppress(OSError, LookupError):
                    found[language] = Speller(library, language)
    return found


def mended_word(word, turkish):
    """'uzere' is üzere: the one known word that differs in nothing but accents, or the word itself."""
    choices = [ACCENT_PAIRS.get(letter, letter) for letter in word]
    if math.prod(map(len, choices)) > 4096:
        return word
    # It forgets accents, it does not invent them; and short pieces are often just that.
    known = [other for other in map("".join, itertools.product(*choices)) if len(word) >= 5 and other != word and turkish.knows(other)
             and not any(a in "çğöşüÇĞÖŞÜ" and a != b for a, b in zip(word, other))]
    return known[0] if len(known) == 1 else word


def nearly_known(word, dictionaries):
    """Whether one letter more, less or other makes it a word."""
    for place in range(len(word) + 1):
        front, back = word[:place], word[place:]
        for other in itertools.chain([front + back[1:]] if back else (), (front + letter + back for letter in SPELLING_LETTERS),
                                     (front + letter + back[1:] for letter in SPELLING_LETTERS) if back else ()):
            if len(other) > 3 and any(speller.knows(other) for speller in dictionaries):
                return True
    return False


def page_dictionaries(text, ocr_lang):
    """(Speller for Turkish or None, all of them), or none when the page speaks another language."""
    found = spellers(ocr_lang)
    letters = sum(map(str.isalpha, text))
    turkish = found.get("tur") if sum(ch in "çğışöüÇĞİŞÖÜ" for ch in text) >= 0.05 * letters else None
    words = re.findall(rf"[^\W\d_{RAISED_DIGITS}]{{4,}}", text)
    known = sum(any(speller.knows(word) for speller in found.values()) for word in words)
    return (turkish, list(found.values())) if len(words) >= 20 and known >= 0.7 * len(words) else (None, [])


def join_cut_words(paragraph, turkish, dictionaries):
    """'çıkarılmalı' at the end of a line and 'dır' on the next are one word whose hyphen was
    lost beside the fold: together they are a word, and one of them alone is none."""
    def known(word):
        return any(speller.knows(word) for speller in dictionaries)

    for place in reversed(paragraph.pop("breaks", ())):
        text = paragraph["text"]
        front, back = re.search(r"(?<![\w'’.-])[^\W\d_\ue000-\uf8ff]{2,}$", text[:place]), re.match(r"[a-zçğıöşü]{2,}(?![\w'’])", text[place + 1:])
        if text[place:place + 1] != " " or not front or not back:
            continue
        whole = front.group() + back.group()
        # Two words that are one together: 'işle|minde' is, 'ya|da' is not.
        if not (known(whole) if not known(front.group()) or not known(back.group()) else turkish and len(whole) >= 8 and turkish.knows(whole)):
            continue
        start, end = front.start(), place + 1 + back.end()
        paragraph["text"] = text[:place] + text[place + 1:]
        paragraph["doubts"] = [span for span in paragraph["doubts"] if not (start <= span[0] and span[1] <= end)]
        for key in ("styles", "doubts", "hints", "colors"):
            if key in paragraph:
                paragraph[key] = [(a - (a > place), b - (b > place), value) for a, b, value in paragraph[key]]


def spelled(paragraphs, ocr_lang):
    """The paragraphs with lost accents put back, and what is no word marked as doubtful."""
    def texts():
        for paragraph in paragraphs:
            if "table" in paragraph:
                for row in paragraph["table"]["rows"]:
                    for cell in row:
                        for i in range(len(cell["texts"])):
                            yield cell["texts"], i, cell["doubts"], i
            elif "pictures" not in paragraph and "code" not in paragraph:
                yield paragraph, "text", paragraph, "doubts"

    whole = " ".join(holder[key] for holder, key, _, _ in texts())
    turkish, dictionaries = page_dictionaries(whole, ocr_lang)
    if not dictionaries:
        return paragraphs
    for paragraph in paragraphs:
        join_cut_words(paragraph, turkish, dictionaries)
    counted = collections.Counter(re.findall(rf"[^\W\d_{RAISED_DIGITS}]+", whole))
    for holder, key, marks, mark in texts():
        text, fresh = holder[key], []
        for match in reversed(list(re.finditer(rf"(?<![\w$\\])[^\W\d_\ue000-\uf8ff{RAISED_DIGITS}]{{4,}}(?![^\W{RAISED_DIGITS}])(?!-$)", text))):
            word, (start, end) = match.group(), match.span()
            # Marks on this word alone, or on it and its punctuation.
            others = [span for span in marks[mark] if not (span[0] <= start and end <= span[1]
                                                           and re.fullmatch(r"\W*", text[span[0]:start] + text[end:span[1]]))]
            if holder is marks and any(low <= start < high for low, high, _ in holder.get("hints", ())):
                continue  # the photo has something to say about this one
            if SPELLED_WELL.match(word) or any(speller.knows(word) for speller in dictionaries):
                # A real word is hardly ever a misread one.
                marks[mark] = others
                continue
            mended = mended_word(word, turkish) if turkish else word
            if mended != word:
                text = text[:start] + mended + text[end:]
                marks[mark] = others
            elif word[0].islower() and counted[word] < 3 and nearly_known(word, dictionaries):
                fresh.append((start, end, "?"))
        holder[key] = text
        marks[mark] = merged_doubts(marks[mark], fresh)
    return paragraphs


def spelled_words(words, ocr_lang):
    """The same for the hidden text of a PDF, which has no paragraphs: only the accents."""
    turkish, _ = page_dictionaries(" ".join(word[0] for word in words or ()), ocr_lang)
    if not turkish:
        return words

    def mend(match):
        word = match.group()
        known = turkish.knows(word) or spellers(ocr_lang).get("eng", turkish).knows(word) or SPELLED_WELL.match(word)
        return word if known else mended_word(word, turkish)

    result, cut = [], False
    for word in words:
        # Half a word at the end of a line, and the other half after it, are no words.
        half = cut or word[0].endswith("-")
        cut = word[0].endswith("-")
        result.append(word if half else (re.sub(rf"(?<!\w)[^\W\d_{RAISED_DIGITS}]{{4,}}(?![^\W{RAISED_DIGITS}])", mend, word[0]), *word[1:]))
    return result


def printed_numbers(paragraphs):
    """What may be the page number the book itself gives, from the running head and foot:
    (whether it stands alone there, number)."""
    found = []
    for paragraph in paragraphs:
        if "zone" in paragraph:
            words = plain_text(paragraph["text"], paragraph["formulas"]).split()
            for word in (words[:1] + words[-1:]):
                if re.fullmatch(r"\d{1,4}", word):
                    found.append((len(words) == 1, int(word)))
                    break
                if re.fullmatch(r"[ivxlc]{1,7}", word):
                    values = [{"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}[letter] for letter in word]
                    found.append((len(words) == 1, sum(-a if a < b else a for a, b in zip(values, values[1:] + [0])) - 10000))
                    break
    return sorted(found, key=lambda item: not item[0])


def page_numbers(pages):
    """The number of each page, or None. The 9 of 'CHAPTER 9' is none: it stands on many pages."""
    found = [printed_numbers(paragraphs) for paragraphs in pages]
    seen = collections.Counter(number for numbers in found for number in {number for _, number in numbers})
    return [next((number for alone, number in numbers if alone or seen[number] == 1), None) for numbers in found]


def settle_page_numbers(pages):
    """A number alone at the foot of a page, too close to the text to be sure of it, is the
    page number when the page before or after it counts that way."""
    numbers = page_numbers(pages)
    for i, paragraphs in enumerate(pages):
        last = next((paragraph for paragraph in reversed(paragraphs) if "zone" not in paragraph), None)
        if (numbers[i] is None and last and last.get("box") and last["box"][1] > 0.8 and not last.get("fixed")
                and not any(paragraph.get("zone") == "footer" for paragraph in paragraphs) and re.fullmatch(r"\d{1,4}", last.get("text", ""))
                and (i and numbers[i - 1] == int(last["text"]) - 1 or numbers[i + 1:i + 2] == [int(last["text"]) + 1])):
            middle = (last["box"][0] + last["box"][2]) / 2
            last.update(zone="footer", heading=0, left=0, first=0, before=0, tabs=[], align="left" if middle < 0.4 else "right" if middle > 0.6 else "center")
            paragraphs.append(paragraphs.pop(next(place for place, paragraph in enumerate(paragraphs) if paragraph is last)))
            numbers[i] = int(last["text"])
    return numbers


def moved_text(target, source, count, glue):
    """Move the first `count` characters of one paragraph to the end of another."""
    formulas, numbers = list(target["formulas"]), {}
    for mark in set(FORMULA_MARKS.findall(source["text"][:count])):
        number = ord(mark) - FORMULA_MARK
        if number < len(source["formulas"]):
            numbers[mark] = chr(FORMULA_MARK + len(formulas))
            formulas.append(source["formulas"][number])
    start = len(target["text"]) + len(glue)
    moved = "".join(numbers.get(ch, ch) for ch in source["text"][:count])
    target = dict(target, text=target["text"] + glue + moved, formulas=formulas)
    rest = source["text"][count:]
    gap = len(rest) - len(rest.lstrip())
    source = dict(source, text=rest.lstrip())
    for key in ("styles", "doubts", "colors"):
        spans = source.get(key, ())
        target[key] = list(target.get(key, ())) + [(start + a, start + min(b, count), value) for a, b, value in spans if a < count]
        source[key] = [(max(0, a - count - gap), b - count - gap, value) for a, b, value in spans if b > count + gap]
    return target, source


def bare(text):
    """Only the letters, all of them small. A capital I may be either of the two Turkish ones."""
    return re.sub(r"[\W\d_]", "", re.sub("[İIı]", "i", text)).lower()


def alike(one, other):
    return difflib.SequenceMatcher(None, one, other, autojunk=False).ratio()


def most_common_text(texts):
    """The one that was read most often; of two, the one without a speck at its end."""
    counted = collections.Counter(texts)
    return max(counted, key=lambda text: (counted[text], -len(text)))


def head_words(head):
    """The words of a running head. A logo may have been read as a formula: then its letters count."""
    def letters(mark):
        number = ord(mark.group()) - FORMULA_MARK
        return re.sub(r"\\[A-Za-z]+|[^A-Za-z]", "", head["formulas"][number][2]) if number < len(head["formulas"]) else ""

    result = []
    for match in re.finditer(r"\S+", head["text"]):
        text = match.group()
        number = bool(re.fullmatch(r"\W*(?:\d[\d.]*|[ivxlc]{1,7})\W*", text)) and not FORMULA_MARKS.search(text)
        formula = bool(FORMULA_MARKS.search(text))
        result.append({"text": text, "number": number, "formula": formula, "bare": "" if number else bare(FORMULA_MARKS.sub(letters, text)),
                       "doubt": formula or any(start < match.end() and match.start() < end for start, end, _ in head.get("doubts", ()))})
    return result


def head_families(heads):
    """The heads that say the same, as far as one can tell."""
    readings = list(dict.fromkeys(head["letters"] for head in heads))
    family = {reading: reading for reading in readings}
    for i, one in enumerate(readings):
        for other in readings[:i]:
            if family[one] != family[other] and alike(one, other) >= 0.8:
                old = family[one]
                family = {reading: family[other] if name == old else name for reading, name in family.items()}
    result = {}
    for head in heads:
        result.setdefault(family[head["letters"]], []).append(head)
    return [members for members in result.values() if len(members) >= 2]


def head_slots(words, core, known):
    """What a head has besides the `core` words all of its family share: a list for the place
    before the first of them, between the first and the second, and so on. None if it is a
    head of its own after all."""
    slots, bares = [[] for _ in range(len(core) + 1)], [word["bare"] for word in words]
    for step, a, b, c, d in difflib.SequenceMatcher(None, core, bares, autojunk=False).get_opcodes():
        if step == "insert":
            slots[a] += words[c:d]
        elif step == "replace":
            # Some of these are the core words, misread; the others stand beside them.
            target = "".join(core[a:b])
            likeness, _, start, end = max((alike(target, "".join(bares[i:j])), i - j, i, j) for i in range(c, d) for j in range(i + 1, d + 1))
            if likeness < 0.5 and len(core) > 2 and (a == 0 or b == len(core)) and all(word["doubt"] for word in words[c:d] if not word["number"]):
                # Nothing like it, but Tesseract did not believe it either: a logo.
                start, end = c, d
            elif likeness < 0.5 or all(word["bare"] in known for word in words[start:end]):
                return None
            slots[a] += words[c:start]
            slots[b] += [word for word in words[start:end] if word["number"]] + words[end:d]
    return slots


def settle_head_words(slot, readings, logos, known):
    """The words of one head at one place, where the heads of its family have these `readings`."""
    words = [word for word in slot if not word["number"]]
    text = "".join(word["bare"] for word in words)
    if not words or all(word["bare"] in known for word in words):
        return slot
    # A word of the book that a bent corner spoiled on the other pages.
    better = [word for word in readings if word["bare"] in known and alike(word["bare"], text) >= 0.6]
    if better:
        best = max(better, key=lambda word: alike(word["bare"], text))
    else:
        # The publisher's logo is no word of the book. It is what most of the pages take it for.
        logo = max((name for name in logos if any(alike(word["bare"], name) >= 0.6 for word in readings)),
                   key=lambda name: len(logos[name]), default=None)
        if logo is None or len(logos[logo]) < 2 or alike(text, logo) < 0.5 and not all(word["doubt"] for word in words):
            return slot
        best = {"text": most_common_text(logos[logo])}
    place = next(i for i, word in enumerate(slot) if word is words[0])
    rest = [word for word in slot if word["number"]]
    return rest[:place] + [dict(best, doubt=False, number=False)] + rest[place:]


def settle_head_numbers(slots):
    """The same place in all heads of a family. Numbers are the business of each page, but
    the 9 of 'CHAPTER 9' is no g when the pages around it say 9."""
    numbers = [[word["text"].strip(".,;:") for word in slot if word["number"]] for slot in slots]
    ends = sum(bool(re.search(r"[.,;:]$", word["text"])) for slot in slots for word in slot if word["number"])
    for i, slot in enumerate(slots):
        around = [found for found in numbers[:i] if found][-2:] + [found for found in numbers[i + 1:] if found][:2]
        if not numbers[i] and len(around) >= 2 and all(found == around[0] for found in around):
            rest = [word for word in slot if len(word["bare"]) > 2 or not word["doubt"]]
            slots[i] = rest + [{"text": number, "number": True, "doubt": False} for number in around[0]]
        elif 2 * ends < sum(map(len, numbers)):
            slots[i] = [dict(word, text=word["text"].rstrip(".,;:")) if word["number"] else word for word in slot]


def beside_head(paragraph, head):
    """A crumb of the logo or of the head itself, read as a line of its own."""
    return (paragraph is not head and paragraph.get("text") and paragraph.get("box") and "zone" not in paragraph and not paragraph.get("fixed")
            and len(bare(paragraph["text"])) <= 6 and sum(end - start for start, end, _ in paragraph.get("doubts", ())) >= len(paragraph["text"])
            and min(paragraph["box"][3], head["box"][3]) > max(paragraph["box"][1], head["box"][1]))


def running_head(paragraphs):
    """The running head of a page, or the line at its top that may be one."""
    head = next((paragraph for paragraph in paragraphs if paragraph.get("zone") == "header"), None)
    if not head:
        top = [paragraph for paragraph in paragraphs if "zone" not in paragraph][:2]
        if len(top) == 2 and top[1].get("box") and beside_head(top[0], top[1]):
            top = top[1:]
        # Letters as big as those of a title are one.
        head = top[0] if top and top[0].get("box") and top[0]["box"][1] < 0.15 and top[0].get("heading") != 1 else None
    if not head or head.get("fixed") or not head.get("text") or "code" in head or len(head["text"]) > 80 or "\n" in head["text"]:
        return None
    return head


def head_in_picture(paragraph, heads):
    """The running head that a bent page made a picture of: low and wide, at the top, where the
    pages around have the same words. `heads` are (box, paragraph), the nearest page first."""
    if "pictures" not in paragraph or len(paragraph["pictures"]) != 1 or not paragraph.get("box"):
        return None
    left, top, right, bottom = paragraph["box"]
    if bottom > 0.12 or bottom - top > 0.05 or right - left < 3 * (bottom - top):
        return None
    near = [head for box, head in heads if abs(box[0] - left) < 0.05 and abs(box[2] - right) < 0.05 and abs(box[1] - top) < 0.04][:2]
    if len(near) < 2 or bare(near[0]["text"]) != bare(near[1]["text"]):
        return None
    # What could be read of it must not say something else.
    seen = bare(paragraph["pictures"][0].get("about", ""))
    if len(seen) >= 3 and alike(seen, bare(near[0]["text"])) < 0.6:
        return None
    # A number that is another one on the next page is unknown here.
    text = near[0]["text"] if near[0]["text"] == near[1]["text"] else " ".join(
        word for word in near[0]["text"].split() if not re.search(r"\d", word))
    return dict(near[0], text=text, box=paragraph["box"], styles=[], hints=[], colors=[], doubts=[(0, len(text), "?")], words=[])


def settle_running_heads(pages):
    """Running heads say the same on page after page. Where a bent corner made 'pYRİŞİMSEL
    AĞLAR' of one, a logo beside it is a new word each time, or it was left among the text,
    the other pages know better. They vote on each word."""
    heads = []
    for paragraphs in pages:
        head = running_head(paragraphs)
        words = head_words(head) if head else []
        letters = "".join(word["bare"] for word in words)
        if len(letters) >= 4:
            heads.append({"page": paragraphs, "head": head, "words": words, "letters": letters})
    ours = {id(head["head"]) for head in heads}
    known = {bare(word) for paragraphs in pages for paragraph in paragraphs if paragraph.get("text") and id(paragraph) not in ours
             and "zone" not in paragraph and "code" not in paragraph for word in paragraph["text"].split()}
    families, logos = [], {}
    for members in head_families(heads):
        shared = collections.Counter(word for member in members for word in {word["bare"] for word in member["words"]} - {""})
        shared = {word for word, count in shared.items() if count >= 2 and 2 * count > len(members)}
        cores = [[word["bare"] for word in member["words"] if word["bare"] in shared] for member in members]
        core = max(cores, key=lambda words: (len(set(words)), -len(words)))
        # What a page has at its top now and then, like 'Exercise 5.1', is no running head.
        if not core or not any("zone" in member["head"] for member in members) and (len(members) < 3 or len(core) < 2):
            continue
        for member in members:
            member["slots"] = head_slots(member["words"], core, known)
        members = [member for member in members if member["slots"]]
        if len(members) < 2:
            continue
        for member in members:
            for word in member["words"]:
                if (word["bare"] in (core[0], core[-1]) or any(word is other for slot in (member["slots"][0], member["slots"][-1]) for other in slot)
                        ) and len(word["bare"]) >= 3 and word["bare"] not in known:
                    logos.setdefault(word["bare"], []).extend([] if word["formula"] else [word["text"]])
        shown = [most_common_text([word["text"] for word in words if not word["formula"]] or [name])
                 for name in core for words in [[word for member in members for word in member["words"] if word["bare"] == name]]]
        families.append((members, shown))
    for members, shown in families:
        for place in range(len(shown) + 1):
            readings = [word for member in members for word in member["slots"][place] if len(word["bare"]) >= 3 and not word["formula"]]
            slots = [member["slots"][place] for member in members]
            settle_head_numbers(slots)
            if 2 * sum(any(word.get("bare") for word in slot) for slot in slots) >= len(members):
                slots = [settle_head_words(slot, readings, logos, known) for slot in slots]
            for member, slot in zip(members, slots):
                member["slots"][place] = slot
        for member in members:
            head, paragraphs = member["head"], member["page"]
            words = [word for slot, text in itertools.zip_longest(member["slots"], shown) for word in slot + ([{"text": text, "doubt": False}] if text else [])]
            text, doubts = "", []
            for word in words:
                text += " " * bool(text)
                doubts += [(len(text), len(text) + len(word["text"]), "?")] * word["doubt"]
                text += word["text"]
            if text != head["text"].strip():
                head.update(text=text, styles=[], hints=[], colors=[])
            head["doubts"] = doubts
            if head.get("box"):
                paragraphs[:] = [paragraph for paragraph in paragraphs if not beside_head(paragraph, head)]
            if "zone" not in head:
                head.update(zone="header", heading=0, left=0, first=0, before=0, tabs=[])
                middle = (head["box"][0] + head["box"][2]) / 2
                head["align"] = next((other["head"]["align"] for other in members if other is not member and "zone" in other["head"] and other["head"]["align"]),
                                     "left" if middle < 0.4 else "right" if middle > 0.6 else "center")
                # Word wants the heads behind the text.
                place = next(i for i, paragraph in enumerate(paragraphs) if paragraph is head)
                paragraphs.append(paragraphs.pop(place))
    settled = [(number, member["head"]) for members, _ in families for member in members if member["head"].get("box")
               and not FORMULA_MARKS.search(member["head"]["text"]) for number, paragraphs in enumerate(pages) if paragraphs is member["page"]]
    for number, paragraphs in enumerate(pages):
        if paragraphs and "zone" not in paragraphs[0] and not any(paragraph.get("zone") == "header" for paragraph in paragraphs):
            near = sorted(settled, key=lambda item: abs(item[0] - number))
            head = head_in_picture(paragraphs[0], [(head["box"], head) for _, head in near])
            if head:
                paragraphs[:] = paragraphs[1:] + [head]


def joined_pages(pages, whole):
    """Mend what the end of a page cut in two: only the word, for documents with pages of
    their own, or the `whole` paragraph where text just runs on."""
    pages = [[dict(paragraph) for paragraph in paragraphs] for paragraphs in pages]
    settle_running_heads(pages)
    numbers = settle_page_numbers(pages)
    # Where the sentence that may go on stands: (page, place).
    open_end = None
    for index, paragraphs in enumerate(pages):
        body = [place for place, paragraph in enumerate(paragraphs) if not {"zone", "note"} & paragraph.keys()]
        texts = [place for place in body if not {"table", "pictures", "code"} & paragraphs[place].keys()]
        number = numbers[index]
        if open_end and body and texts[:1] == body[:1]:
            page, place, before = open_end
            last, first = pages[page][place], paragraphs[body[0]]
            follows = before is None or number is None or number == before + 1
            opening = re.match(r"[a-zçğıöşü]\w*[^\s\w]*|[\ue000-\uf8ff]", first["text"])
            if follows and opening and not first["heading"] and "\t" not in first["text"] and first["first"] <= 0:
                cut = re.search(r"\w-$", last["text"])
                if cut:
                    shorter = {key: [(a, min(b, len(last["text"]) - 1), value) for a, b, value in last.get(key, ())]
                               for key in ("styles", "doubts", "colors")}
                    last = dict(last, text=last["text"][:-1], **shorter)
                if cut or whole:
                    count = len(first["text"]) if whole else opening.end()
                    pages[page][place], first = moved_text(last, first, count, "" if cut else " ")
                    paragraphs[body[0]] = first
                    if not first["text"]:
                        del paragraphs[body[0]]
                        if whole and len(texts) == 1 and len(body) == 1:
                            # The whole page was the middle of it.
                            open_end = (page, place, number)
                            continue
                        texts = [spot - 1 for spot in texts[1:]]
        # A figure at the foot of the page does not end the sentence above it.
        open_end = None
        if texts:
            last = paragraphs[texts[-1]]
            if (not last["heading"] and "\t" not in last["text"] and last["align"] in (None, "both")
                    and re.search(r"[\w,\ue000-\uf8ff-]$", re.sub(f"{NOTE_SIGN}$", "", last["text"]))):
                open_end = (index, texts[-1], number)
    return pages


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


# ---------------------------------------------------------------------------
# Markdown and LaTeX, from the same paragraphs as the DOCX.

def flat_formula(latex):
    """The formula for a text file, or None when it holds something nobody else knows either."""
    try:
        LatexToWord(latex).convert()
    except (ValueError, IndexError):
        return None
    return tidy_latex(latex)


def numbered_items(paragraphs):
    """(label or None, paragraph, text from the label on) of each."""
    for paragraph in paragraphs:
        label = re.match(r"([^\t]{1,8})\t", paragraph.get("text", ""))
        listed = label and not any(leader == "dot" for *_, leader in paragraph.get("tabs", ())) and (
            label[1] == "•" or ENUMERATOR.fullmatch(label[1])) and "code" not in paragraph
        yield label[1] if listed else None, paragraph, label.end() if listed else 0


def cut_front(paragraph, start, key="styles"):
    """Its text and styles without the first letters."""
    return paragraph["text"][start:], [(max(0, a - start), b - start, style) for a, b, style in paragraph.get(key, ()) if b > start]


def markdown_document(pages, picture):
    """`picture` keeps an image and returns its path."""
    pages, notes = linked_notes(pages)
    # Numbers that start again on the next page need the note's own number as well.
    counted = collections.Counter(sign for sign, _ in notes)
    names = [plain_sign(sign) if sign[0] != STAR and counted[sign] == 1 else f"{len(sign) * 'x' if sign[0] == STAR else plain_sign(sign)}-{number}"
             for number, (sign, _) in enumerate(notes, 1)]
    linked = {}

    def escape(text):
        text = re.sub(r"([\\*$`<|_~])", r"\\\1", text)
        text = re.sub(NOTE_SIGN, lambda sign: f"[^{names[linked[sign[0]]]}]" if sign[0] in linked else sign[0].replace(STAR, r"\*"), text)
        return text.replace("\t", " &emsp; ")

    def formula(latex):
        known = flat_formula(latex)
        # A bare | would end the cell of a table.
        return f"${known.replace('|', chr(92) + 'vert ')}$" if known else f"`{latex}`"

    def inline(text, formulas, styles, signs=MARKDOWN_SIGNS):
        return marked(text, formulas, styles, escape, formula, signs)

    blocks = []
    for paragraphs in pages:
        for zone in (paragraph for paragraph in paragraphs if paragraph.get("zone") == "header"):
            blocks.append(("comment", f"<!-- {heading_title(zone).replace('--', '––')} -->"))
        for label, paragraph, start in numbered_items(paragraph for paragraph in paragraphs if "zone" not in paragraph):
            if "table" in paragraph:
                rows = []
                for row in paragraph["table"]["rows"]:
                    cells = []
                    for cell in row:
                        lines = (inline(text, paragraph["formulas"], styles) for text, styles in zip(cell["texts"], cell["styles"]))
                        cells += ["<br>".join(lines)] + [""] * (cell["span"] - 1)
                    rows.append(f"| {' | '.join(cells)} |")
                rows.insert(1, "|" + " --- |" * len(paragraph["table"]["widths"]))
                blocks.append(("table", "\n".join(rows)))
                continue
            if "pictures" in paragraph:
                blocks.append(("picture", "\n".join("![{}](<{}>)".format(re.sub(r"[\[\]\n]", " ", one["about"]), picture(one["data"]))
                                                   for one in paragraph["pictures"])))
                continue
            if "code" in paragraph:
                fence = "`" * max(3, 1 + max(map(len, re.findall("`+", paragraph["text"])), default=0))
                blocks.append(("code", f"{fence}\n{paragraph['text']}\n{fence}"))
                continue
            text, styles = cut_front(paragraph, start)
            if not text.strip():
                continue
            linked = paragraph.get("notes", {})
            alone = FORMULA_MARKS.fullmatch(text.strip())
            known = alone and flat_formula(paragraph["formulas"][ord(alone.group()) - FORMULA_MARK][2])
            leader = any(kind == "dot" for *_, kind in paragraph["tabs"])
            if paragraph["heading"]:
                content = "#" * paragraph["heading"] + " " + inline(" ".join(text.split("\t")), paragraph["formulas"], styles, HEADING_SIGNS)
            elif label:
                content = ("- " if label == "•" else f"{label if label[-1] in '.)' else label + '.'} ") + inline(text, paragraph["formulas"], styles)
            elif known:
                content = f"$$\n{known}\n$$"
            else:
                content = inline(text, paragraph["formulas"], styles)
                # Not a list, a heading or a quotation, only a line that begins like one.
                content = re.sub(r"^(#|>|[-+](?= )|\d+(?=[.)] ))", lambda sign: (
                    sign[0] + "\\" if sign[0].isdigit() else "\\" + sign[0]), content)
            blocks.append(("item" if label else "line" if leader else "text", content + "  " * leader))
            linked = {}
    for name, (_, paragraph) in zip(names, notes):
        blocks.append(("note", f"[^{name}]: " + inline(paragraph["text"], paragraph["formulas"], paragraph.get("styles", ()))))
    result = ""
    for (before, _), (kind, content) in zip([("", "")] + blocks, blocks):
        # Items of a list and lines of contents stay together.
        result += ("" if not result else "\n" if kind == before and kind in ("item", "line") else "\n\n") + content
    return result + "\n"


LATEX_LANGUAGES = {"tur": "turkish", "eng": "english", "deu": "ngerman", "fra": "french", "spa": "spanish",
                   "ita": "italian", "por": "portuguese", "nld": "dutch"}
LATEX_ESCAPES = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "\t": r"\quad ",
                 "<": r"\textless{}", ">": r"\textgreater{}", "|": r"\textbar{}", "•": r"\textbullet{}", "…": r"\ldots{}",
                 "“": "``", "”": "''", "’": "'", "‘": "`", "–": "--", "—": "---", "\u00a0": "~",
                 **{ch: "\\" + ch for ch in "{}$&#%_"}}
# Signs outside formulas that a text font lacks.
LATEX_SIGNS = {sign: "\\" + name for name, sign in reversed(LATEX_SYMBOLS.items()) if ord(sign[0]) > 0x17f and sign not in LATEX_ESCAPES}


def latex_document(pages, picture, title, ocr_lang, contents):
    pages, notes = linked_notes(pages)
    linked = {}

    def escape(text):
        return "".join(raised(piece) if number % 2 else "".join(
            LATEX_ESCAPES.get(ch) or (f"\\ensuremath{{{LATEX_SIGNS[ch]}}}" if ch in LATEX_SIGNS else ch) for ch in piece)
                       for number, piece in enumerate(re.split(f"({NOTE_SIGN})", XML_FORBIDDEN.sub("", text))))

    def raised(sign):
        if sign not in linked:
            return f"\\textsuperscript{{{plain_sign(sign)}}}"
        paragraph = notes[linked.pop(sign)][1]
        return f"\\printednote{{{plain_sign(sign)}}}{{{inline(paragraph['text'], paragraph['formulas'], paragraph.get('styles', ()), paragraph.get('colors', ()))}}}"

    def formula(latex):
        known = flat_formula(latex)
        return f"${known}$" if known else f"\\texttt{{{escape(latex)}}}"

    signs = {"": ("", ""), "b": (r"\textbf{", "}"), "i": (r"\textit{", "}"), "bi": (r"\textbf{\textit{", "}}")}

    def inline(text, formulas, styles, colors=(), signs=signs):
        cuts = sorted({0, len(text)} | {cut for start, end, _ in [*styles, *colors] for cut in (start, end)})
        spans, looks = [], {}
        for start, end in zip(cuts, cuts[1:]):
            style, ink = (next((value for low, high, value in given if low <= start < high), "") for given in (styles, colors))
            if ink or signs.get(style, ("",))[0]:
                opening, closing = signs.get(style, ("", ""))
                looks[style, ink] = (f"\\textcolor[HTML]{{{ink}}}{{{opening}", closing + "}") if ink else (opening, closing)
                spans.append((start, end, (style, ink)))
        return marked(text, formulas, spans, escape, formula, looks)

    def table(paragraph):
        rows, widths = paragraph["table"]["rows"], paragraph["table"]["widths"]
        share = 0.96 * min(1.0, sum(widths) / DOCX_TEXT_WIDTH) / sum(widths)

        def shape(cell):
            width = share * sum(widths[cell["column"]:cell["column"] + cell["span"]])
            side = {"center": r"\centering", "right": r"\raggedleft"}.get(cell["align"], r"\raggedright")
            # The left side of a cell is the right side of the one before.
            return "|" * (cell["left"] and not cell["column"]) + f">{{{side}\\arraybackslash}}p{{{max(0.02, width - 0.025):.3f}\\linewidth}}" + "|" * cell["right"]

        def rules(cells, edge):
            if all(cell[edge] for cell in cells):
                return r"\hline"
            return "".join(f"\\cline{{{cell['column'] + 1}-{cell['column'] + cell['span']}}}" for cell in cells if cell[edge])

        # What most cells of a column look like goes to the top, the others say so themselves.
        usual = []
        for column in range(len(widths)):
            shapes = collections.Counter(shape(cell) for row in rows for cell in row if cell["column"] == column and cell["span"] == 1)
            usual.append(shapes.most_common(1)[0][0] if shapes else "l")
        lines = [r"\begin{center}\small", "\\begin{tabular}{" + "".join(usual) + "}"]
        for above, row in zip([None, *rows], rows):
            # The rule under one row is the rule above the next.
            lines.append(rules(row, "top") or (rules(above, "bottom") if above else ""))
            cells = []
            for cell in row:
                content = r"\newline ".join(inline(text, paragraph["formulas"], *looks) for text, *looks in zip(cell["texts"], cell["styles"], cell["colors"]))
                plain = cell["span"] == 1 and shape(cell) == usual[cell["column"]]
                cells.append(guarded(content) if plain else f"\\multicolumn{{{cell['span']}}}{{{shape(cell)}}}{{{content}}}")
            lines.append(" & ".join(cells) + r" \\")
        lines.append(rules(rows[-1], "bottom"))
        return "\n".join(line for line in lines + [r"\end{tabular}", r"\end{center}"] if line)

    def guarded(content):
        # After \\\\ and \\item a bracket would open an option.
        return "{}" + content if content.lstrip().startswith("[") else content

    body, listing = [], False
    for number, paragraphs in enumerate(pages):
        heads = [heading_title(paragraph) for paragraph in paragraphs if paragraph.get("zone") == "header"]
        body.append("% " + "-" * 60 + "\n% " + (" ".join(heads) or str(number + 1)))
        for label, paragraph, start in numbered_items(paragraph for paragraph in paragraphs if "zone" not in paragraph):
            if bool(label) != listing:
                body.append(r"\begin{itemize}" if label else r"\end{itemize}")
                listing = bool(label)
            if "table" in paragraph:
                body.append(table(paragraph))
                continue
            if "pictures" in paragraph:
                share = 0.95 / len(paragraph["pictures"])
                body.append("\\begin{center}\n" + "\\quad\n".join(
                    f"\\includegraphics[width={min(share, one['size'][0] / DOCX_TEXT_WIDTH):.3f}\\linewidth]{{{picture(one['data'])}}}"
                    for one in paragraph["pictures"]) + "\n\\end{center}")
                continue
            if "code" in paragraph:
                # Lines that begin at the margin, whatever stands in them.
                shown = XML_FORBIDDEN.sub("", paragraph["text"]).replace(r"\end{verbatim}", r"\end {verbatim}")
                body.append(f"{{\\small\n\\begin{{verbatim}}\n{shown}\n\\end{{verbatim}}\n}}")
                continue
            text, styles = cut_front(paragraph, start)
            colors = cut_front(paragraph, start, "colors")[1]
            linked = dict(paragraph.get("notes", {}))
            if not text.strip():
                continue
            alone = FORMULA_MARKS.fullmatch(text.strip())
            known = alone and flat_formula(paragraph["formulas"][ord(alone.group()) - FORMULA_MARK][2])
            if paragraph["heading"]:
                command = ("section", "subsection", "subsubsection")[paragraph["heading"] - 1]
                body.append(f"\\{command}{{\\texorpdfstring{{{inline(' '.join(text.split(chr(9))), paragraph['formulas'], styles, colors, {'': ('', '')})}}}"
                            f"{{{escape(heading_title(paragraph))}}}}}")
            elif label:
                body.append(r"\item" + ("" if label == "•" else f"[{escape(label)}]") + " " + guarded(inline(text, paragraph["formulas"], styles, colors)))
            elif known:
                body.append(f"\\[\n{known}\n\\]")
            elif any(leader == "dot" for *_, leader in paragraph["tabs"]):
                title_part, _, last = text.rpartition("\t")
                body.append(rf"\noindent {inline(title_part, paragraph['formulas'], styles, colors)}\dotfill {escape(last)}\par")
            else:
                content = inline(text, paragraph["formulas"], styles, colors)
                body.append(f"\\begin{{center}}\n{content}\n\\end{{center}}" if paragraph["align"] == "center" else content)
    if listing:
        body.append(r"\end{itemize}")
    languages = [LATEX_LANGUAGES[name] for name in ocr_lang.split("+")[::-1] if name in LATEX_LANGUAGES]
    head = [r"\documentclass[11pt,a4paper]{article}", r"\usepackage[T1]{fontenc}", r"\usepackage[utf8]{inputenc}",
            # Turkish babel turns = and ! into commands, which breaks other packages.
            f"\\usepackage[{','.join(languages)},shorthands=off]{{babel}}" if languages else "",
            r"\usepackage{amsmath,amssymb,mathtools,graphicx,array,xcolor}", r"\usepackage[margin=2cm]{geometry}", r"\usepackage[hidelinks]{hyperref}",
            # A footnote with the sign it has in the book.
            r"\newcommand{\printednote}[2]{\begingroup\renewcommand{\thefootnote}{#1}\footnote[1]{#2}\endgroup}" if notes else "",
            # The headings bring their own numbers.
            r"\setcounter{secnumdepth}{0}", f"\\title{{{escape(title)}}}", r"\begin{document}"]
    if contents:
        head += [r"\tableofcontents", r"\clearpage"]
    return "\n".join(line for line in head if line) + "\n\n" + "\n\n".join(body) + "\n\n\\end{document}\n"


# ---------------------------------------------------------------------------
# The check page: photo and text side by side in the browser, served to this computer
# only. Corrections go to the book.
CHECK_PAGE = r'''<!doctype html>
<html lang="@lang@"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>@title@</title><link rel="icon" href="data:,">
<style nonce="@nonce@">
:root{color-scheme:light dark;--desk:#e9e7e2;--paper:#fffefb;--ink:#22201c;--quiet:#6d675d;--line:#d5d0c6;--act:#1f5f8b;--act-ink:#fff;--doubt:#ffe08a;--done:#3c7a4b;--spot:rgba(31,95,139,.16)}
@media (prefers-color-scheme:dark){:root{--desk:#1b1a18;--paper:#26241f;--ink:#ece8df;--quiet:#a39c8f;--line:#3d3a33;--act:#7db8df;--act-ink:#12212c;--doubt:#6b5410;--done:#86c795;--spot:rgba(125,184,223,.25)}}
*{box-sizing:border-box}
body{margin:0;height:100vh;display:grid;grid-template-rows:auto minmax(0,1fr);background:var(--desk);color:var(--ink);font:15px/1.45 system-ui,sans-serif}
header{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:8px 14px;border-bottom:1px solid var(--line);background:var(--paper)}
header b{margin-right:6px}#left{color:var(--quiet);margin-left:auto;font-variant-numeric:tabular-nums}
button,select,a.button{font:inherit;color:var(--ink);background:none;border:1px solid var(--line);border-radius:6px;padding:4px 11px;cursor:pointer;text-decoration:none}
button:hover,a.button:hover{border-color:var(--act)}button[aria-pressed=true]{border-color:var(--act);color:var(--act)}button.main,a.main{background:var(--act);border-color:var(--act);color:var(--act-ink)}
:focus-visible{outline:2px solid var(--act);outline-offset:2px}button:disabled{opacity:.4;cursor:default}
main{display:grid;grid-template-columns:1fr 1fr;min-height:0}
#photo,#text{overflow:auto;min-height:0}#photo{border-right:1px solid var(--line);position:relative}
#sheet{position:relative;width:100%}#sheet img{display:block;width:100%}
#spot{position:absolute;background:var(--spot);outline:2px solid var(--act);border-radius:3px;pointer-events:none;display:none}
#zoom{position:sticky;top:8px;left:8px;z-index:2;display:flex;gap:4px;width:max-content;height:0}#zoom button{background:var(--paper);height:32px;width:36px;padding:0}
#text::after{content:"";display:block;height:55vh}#text{padding:18px clamp(12px,3vw,44px) 0;background:var(--paper);font:17px/1.5 "Liberation Serif","Times New Roman",serif}
.p{position:relative;white-space:pre-wrap;tab-size:5;padding:3px 10px;margin:0 -10px 6px;border-radius:6px;border-left:3px solid transparent;cursor:text;overflow-wrap:anywhere}
.block{position:relative}.grip{position:absolute;z-index:1;left:-30px;top:3px;padding:0 3px;border-color:transparent;color:var(--quiet);cursor:grab;opacity:0;font:16px/1.4 system-ui,sans-serif}
.block:hover>.grip,.grip:focus-visible{opacity:1}.block.above::before,.block.below::after{content:"";position:absolute;left:-10px;right:-10px;height:3px;background:var(--act);border-radius:2px}
.block.above::before{top:-5px}.block.below::after{bottom:-2px}.block.lifted{opacity:.4}@media (hover:none){.grip{opacity:.6}}
.p:hover,.p.on{background:var(--spot)}.p.fixed{border-left-color:var(--done)}.p.gone{color:var(--quiet);font-style:italic}
.h1{font-size:1.5em;font-weight:700}.h2{font-size:1.25em;font-weight:700}.h3{font-weight:700}.zone{color:var(--quiet);font-size:.9em}.center{text-align:center}.code{font:12.5px/1.4 ui-monospace,"DejaVu Sans Mono",monospace;white-space:pre;overflow-x:auto;overflow-wrap:normal;background:var(--desk);margin:8px 0}.right{text-align:right}
mark{background:var(--doubt);color:inherit;border-radius:3px;padding:0 1px}mark.on{outline:2px solid var(--act)}
.ink{color:var(--ink-color)}@media (prefers-color-scheme:dark){.ink{color:color-mix(in srgb,var(--ink-color),#fff 50%)}}
.over{border-top:1px solid;margin-inline:1px;padding-top:1px}.under{border-bottom:1px solid}
.p img{max-width:100%;max-height:340px;background:#fff}
.scroll{overflow-x:auto;margin:10px 0}table{border-collapse:collapse}td{border:1px solid var(--line);vertical-align:top;padding:2px 4px;min-width:3em}td .p{margin:0;padding:1px 6px;min-height:1.6em}td .edit{min-width:17em;margin:4px 0}.table{border-top:1px solid var(--line);padding-top:8px}
.ok{white-space:nowrap;font:13px system-ui,sans-serif;padding:1px 8px;margin-left:8px;background:var(--paper);color:var(--done)}
.hint{font:inherit;font-size:.85em;padding:0 7px;margin:0 3px;background:var(--paper);color:var(--act);border-color:var(--act)}
.drop,.undo{font:13px system-ui,sans-serif;padding:1px 8px;margin-left:8px;background:var(--paper)}.picture{cursor:default}
#offer{display:none;position:sticky;top:-18px;z-index:3;margin:-18px -10px 14px;padding:12px;background:var(--paper);border:1px solid var(--act);border-radius:0 0 8px 8px;font:14px system-ui,sans-serif}
#offer ul{max-height:9em;overflow:auto;margin:8px 0;padding-left:18px;color:var(--quiet)}#offer button{margin-right:6px}#offer a{color:var(--act);cursor:pointer}
#text.hidden #body{opacity:.35}
#retake{border-left:3px solid var(--act);padding:4px 10px;margin:0 -10px 14px;color:var(--quiet);font:14px/1.45 system-ui,sans-serif}#retake:empty{display:none}
.edit{margin:0 -10px 10px;padding:10px;border:1px solid var(--act);border-radius:8px;font:14px system-ui,sans-serif}
textarea,.marks{display:block;width:100%;font:15px/1.5 ui-monospace,"DejaVu Sans Mono",monospace;color:var(--ink);background:none;border:1px solid var(--line);border-radius:6px;padding:8px;resize:vertical;tab-size:5;white-space:pre-wrap;overflow-wrap:break-word}
.edit .field{display:block;position:relative;margin:0;background:var(--desk);border-radius:6px}textarea{position:relative}.edit .marks{position:absolute;inset:0;display:block;margin:0;overflow:hidden;color:transparent;border-color:transparent}.marks mark{padding:0}
.edit div{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.edit small{color:var(--quiet);flex-basis:100%}
#says{position:fixed;bottom:16px;left:50%;transform:translateX(-50%);background:var(--ink);color:var(--paper);padding:8px 16px;border-radius:8px;display:none}
@media (max-width:800px){main{grid-template-columns:1fr;grid-template-rows:40vh minmax(0,1fr)}#photo{border-right:0;border-bottom:1px solid var(--line)}}
</style></head><body>
<header><b>@title@</b><button id="back" aria-label="@back@">←</button><select id="pages" aria-label="@pages@"></select><button id="on" aria-label="@on@">→</button><button id="sort" aria-pressed="false" title="S">@sort@</button>
<button id="next" class="main">@next@</button><span id="left"></span><button id="look"></button><button id="hide"></button><a class="button" href="docx" download>@download@</a></header>
<main><div id="photo"><div id="zoom"><button id="less" aria-label="@less@">−</button><button id="more" aria-label="@more@">+</button></div><div id="sheet"><img alt="@photo@"><div id="spot"></div></div></div><div id="text"><div id="offer"></div><div id="retake"></div><div id="body"></div></div></main>
<div id="says" role="status"></div>
<script id="words" type="application/json">@words@</script>
<script nonce="@nonce@">
const $=id=>document.getElementById(id),W=JSON.parse($("words").textContent),photo=$("photo"),text=$("text"),page=$("body"),image=document.querySelector("#sheet img");
let list=[],at=-1,wide=1,open=null,order=[],worst=false,settled=false;
// The pages as the book has them, or the most doubtful first. That order stands still while one works through it.
function arrange(){order=list.map((_,i)=>i);if(worst)order.sort((a,b)=>list[a].hidden-list[b].hidden||list[a].looked-list[b].looked||list[b].rank-list[a].rank||a-b);settled=list.every(p=>p.doubts!==null);$("sort").setAttribute("aria-pressed",worst)}
const fill=(s,v)=>s.replace(/\{(\w+)\}/g,(_,k)=>v[k]);
function tell(s){$("says").textContent=s;$("says").style.display="block";clearTimeout(tell.t);tell.t=setTimeout(()=>$("says").style.display="none",6000)}
async function ask(path,body){const r=await fetch(path,body&&{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}).catch(()=>null);
 if(!r||!r.ok){tell(r?await r.text():W.lost);throw Error(path)}return r.json()}
async function pages(){const r=await ask("pages");list=r.pages;if(!settled)arrange();ends();const s=$("pages"),fresh=order.map(i=>[list[i],i]).map(([p,i])=>new Option(p.title+(p.hidden?" · "+W.out:p.looked?" ✓✓":p.doubts?" · "+p.doubts:p.doubts===0?" ✓":"")+(p.poor&&!p.hidden&&!p.looked?" · "+W.poor:""),i));
 s.replaceChildren(...fresh);s.value=at;const n=list.reduce((a,p)=>a+(p.hidden||p.looked?0:p.doubts||0),0);suggest(r.offer);$("left").textContent=n?fill(W.left,{count:n}):W.none;
 if(list.some(p=>p.doubts===null))setTimeout(pages,1500)}
function show(r){open=null;page.innerHTML=r.html;list[at].doubts=r.doubts;list[at].hidden=r.hidden;list[at].looked=r.looked;$("retake").textContent=r.retake;$("look").textContent=r.looked?W.unlook:W.look;text.classList.toggle("hidden",r.hidden);$("hide").textContent=r.hidden?W.back:W.leave}
function suggest(o){const b=$("offer");if(!o){b.style.display="none";b.dataset.key="";return}const key=JSON.stringify(o);if(b.dataset.key===key)return;b.dataset.key=key;b.style.display="block";
 const line=document.createElement("div"),ul=document.createElement("ul");line.textContent=fill(W.again,{old:o.old,new:o.new,count:o.places.length});
 for(const p of o.places.slice(0,60)){const li=document.createElement("li"),a=document.createElement("a");a.textContent=p.title;a.onclick=async()=>{if(p.sheet!=at)await go(p.sheet);const e=page.querySelector(`[data-place="${p.place}"]`);if(e){e.scrollIntoView({block:"center"});light(e,true)}};li.append(a," "+p.text);ul.append(li)}
 const yes=document.createElement("button"),no=document.createElement("button");yes.className="main";yes.textContent=fill(W.all,{count:o.places.length});no.textContent=W.no;
 yes.onclick=async()=>{if(open)return tell(W.first);await ask("everywhere",{old:o.old,new:o.new});const y=text.scrollTop;show(await ask("sheet/"+at));text.scrollTop=y;pages()};no.onclick=async()=>{await ask("refuse",{old:o.old,new:o.new});pages()};b.replaceChildren(line,ul,yes,no)}
function ends(){const k=order.indexOf(at);$("back").disabled=k<1;$("on").disabled=k==order.length-1;if(at>=0)history.replaceState(null,"","#"+(at+1)+(worst?"w":""))}
function step(d){const n=order[order.indexOf(at)+d];if(n!==undefined)go(n)}
async function sort(){if(open)return tell(W.first);worst=!worst;arrange();if(worst)await go(order[0]);pages()}
// Done with it, on to the next one that is not.
async function look(){if(open)return tell(W.first);const yes=!list[at].looked;show(await ask("look",{sheet:at,looked:yes}));await pages();if(!yes)return;
 const k=order.indexOf(at),n=[...order.slice(k+1),...order.slice(0,k)].find(i=>!list[i].looked&&!list[i].hidden);if(n===undefined)tell(W.finished);else go(n)}
async function go(n){if(n<0||n>=list.length)return;at=n;const r=await ask("sheet/"+n);image.src="image/"+n;$("spot").style.display="none";show(r);text.scrollTop=photo.scrollTop=0;
 $("pages").value=n;ends()}
function light(p,move){document.querySelectorAll(".p.on").forEach(e=>e.classList.remove("on"));p.classList.add("on");const b=(p.dataset.box||"").split(",").map(Number),s=$("spot");
 if(b.length<4){s.style.display="none";return}s.style.cssText=`display:block;left:${b[0]*100-.5}%;top:${b[1]*100-.3}%;width:${(b[2]-b[0])*100+1}%;height:${(b[3]-b[1])*100+.6}%`;
 if(move){const y=s.offsetTop,h=s.offsetHeight;if(y<photo.scrollTop+20||y+h>photo.scrollTop+photo.clientHeight-20)photo.scrollTop=y-Math.max(20,(photo.clientHeight-h)/3);
  const x=s.offsetLeft;if(x<photo.scrollLeft||x+s.offsetWidth>photo.scrollLeft+photo.clientWidth)photo.scrollLeft=x-20}}
async function save(p,now,right){const y=text.scrollTop,r=await ask("fix",{sheet:at,place:+p.dataset.place,was:p.dataset.was,now,right});show(r);text.scrollTop=y;pages()}
// The doubtful places show through the text field, until the word is another one.
function paint(area){const under=document.createElement("div"),field=document.createElement("div"),letter=/[\p{L}\p{N}]/u;let spots=area.spots,was=area.value;field.className="field";under.className="marks";under.setAttribute("aria-hidden","true");field.append(under,area);
 const draw=()=>{const parts=[];let at=0;for(const[a,b]of spots){if(a<at)continue;const m=document.createElement("mark");m.textContent=was.slice(a,b);parts.push(was.slice(at,a),m);at=b}parts.push(was.slice(at)+"\n");under.replaceChildren(...parts);under.style.width=area.clientWidth+2+"px";under.scrollTop=area.scrollTop};
 area.oninput=()=>{const now=area.value,most=Math.min(was.length,now.length);let a=0,z=0;while(a<most&&was[a]===now[a])a++;while(z<most-a&&was[was.length-1-z]===now[now.length-1-z])z++;
  const end=was.length-z,put=now.slice(a,now.length-z);spots=spots.filter(([s,e])=>e<a||e===a&&!letter.test(put[0]||"")||s>end||s===end&&!letter.test(put.at(-1)||"")).map(([s,e])=>e<=a?[s,e]:[s+now.length-was.length,e+now.length-was.length]);was=now;draw()};
 area.onscroll=()=>under.scrollTop=area.scrollTop;new ResizeObserver(draw).observe(area);return field}
function edit(p){if(open)open();light(p,true);const box=document.createElement("div"),area=document.createElement("textarea"),row=document.createElement("div"),old=p.dataset.now??p.dataset.was;
 box.className="edit";area.defaultValue=old;area.rows=Math.min(14,2+Math.ceil(old.length/60)+old.split("\n").length-1);
 const add=(name,does,main)=>{const b=document.createElement("button");b.textContent=name;b.onclick=does;if(main)b.className="main";row.append(b)};
 const shut=()=>{box.replaceWith(p);open=null},keep=()=>save(p,area.value);
 add(W.save,keep,1);add(W.cancel,shut);if(p.matches(".block>.p")&&!p.classList.contains("zone")&&p.parentNode.previousElementSibling)add(W.join,async()=>{const y=text.scrollTop;if(area.value!==old)await ask("fix",{sheet:at,place:+p.dataset.place,was:p.dataset.was,now:area.value});show(await ask("join",{sheet:at,place:+p.dataset.place,was:p.dataset.was}));text.scrollTop=y;pages()});if(p.dataset.now!==undefined)add(W.undo,()=>save(p,null));
 const cell=p.closest("td"),block=p.closest(".block"),grid=document.createElement("div");
 if(cell){grid.className="table";const r=+cell.dataset.row,c=+cell.dataset.column,change=(name,what,n)=>{const b=document.createElement("button");b.textContent=name;grid.append(b);
  b.onclick=async()=>{const y=text.scrollTop;if(area.value!==old)await ask("fix",{sheet:at,place:+p.dataset.place,was:p.dataset.was,now:area.value});
   show(await ask("table",{sheet:at,item:+block.dataset.item,do:what,at:n}));text.scrollTop=y;pages()}};
  change(W.above,"row+",r);change(W.below,"row+",r+1);change(W.norow,"row-",r);change(W.before,"column+",c);change(W.after,"column+",c+cell.colSpan);change(W.nocolumn,"column-",c);
  if("reshaped"in block.dataset)change(W.step,"undo",0)}
 const hint=document.createElement("small");hint.textContent=W.hint;row.append(hint);area.spots=JSON.parse(p.dataset.doubts||"[]");box.append(paint(area),row);if(cell)box.append(grid);p.replaceWith(box);area.focus();open=()=>area.value===old?shut():keep();
 area.onkeydown=e=>{if(e.key=="Escape"){e.stopPropagation();shut()}if(e.key=="Enter"&&(e.ctrlKey||e.metaKey)){e.preventDefault();keep()}}}
async function move(item,before){if(open)return tell(W.first);const y=text.scrollTop;show(await ask("move",{sheet:at,item,before}));text.scrollTop=y;const b=page.querySelector(`[data-item="${item}"]`);
 if(b){b.scrollIntoView({block:"nearest"});b.querySelector(".grip").focus();const p=b.querySelector(".p");if(p)light(p,true)}}
const blocks=()=>[...page.querySelectorAll("[data-item]")],clean=()=>blocks().forEach(b=>b.classList.remove("above","below","lifted"));let lifted=null;
function target(y){const all=blocks().filter(b=>b!==lifted);let last=null;for(const b of all){const r=b.getBoundingClientRect();if(y<r.top+r.height/2)return[b,true];last=b}return[last,false]}
page.ondragstart=e=>{const g=e.target.closest(".grip");if(!g)return;if(open){e.preventDefault();return tell(W.first)}lifted=g.parentNode;e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain","");e.dataTransfer.setDragImage(lifted,20,10);setTimeout(()=>lifted&&lifted.classList.add("lifted"))};
text.ondragover=e=>{if(!lifted)return;e.preventDefault();const b=text.getBoundingClientRect();if(e.clientY<b.top+50)text.scrollTop-=14;if(e.clientY>b.bottom-50)text.scrollTop+=14;
 const[t,above]=target(e.clientY);blocks().forEach(x=>x.classList.remove("above","below"));if(t)t.classList.add(above?"above":"below")};
text.ondrop=e=>{if(!lifted)return;e.preventDefault();const[t,above]=target(e.clientY),item=+lifted.dataset.item;clean();lifted=null;if(t)move(item,above?+t.dataset.item:null)};
page.ondragend=()=>{clean();lifted=null};
page.onkeydown=e=>{const g=e.target.closest(".grip");if(!g||e.key!="ArrowUp"&&e.key!="ArrowDown")return;e.preventDefault();const all=blocks(),i=all.indexOf(g.parentNode),up=e.key=="ArrowUp";
 if(up?i>0:i<all.length-1)move(+g.parentNode.dataset.item,up?+all[i-1].dataset.item:i+2<all.length?+all[i+2].dataset.item:null)};
async function next(){const all=[...page.querySelectorAll("mark")],i=all.findIndex(m=>m.classList.contains("on"));all.forEach(m=>m.classList.remove("on"));
 const m=all[i+1];if(m){m.classList.add("on");m.scrollIntoView({block:"center"});light(m.closest(".p"),true);return}
 for(let k=1;k<list.length;k++){const n=order[(order.indexOf(at)+k)%list.length];if(list[n].doubts!==0&&!list[n].hidden&&!list[n].looked){await go(n);if(text.querySelector("mark"))return next()}}
 if(all.length)return next.call(null,all.forEach(m=>m.classList.remove("on")));tell(W.none)}
text.onclick=e=>{if(e.target.closest(".grip"))return;const p=e.target.closest(".p");if(!p||p.dataset.was===undefined)return;const c=e.target.className;if(c=="hint")(async()=>{const y=text.scrollTop;show(await ask("hint",{sheet:at,place:+p.dataset.place,was:p.dataset.was,number:+e.target.dataset.number}));text.scrollTop=y;pages()})();else if(c=="ok")save(p,p.dataset.now??p.dataset.was,true);else if(c=="drop")save(p,"");else if(c=="undo")save(p,null);else if(p.classList.contains("picture"))light(p,true);else if(!String(getSelection()))edit(p)};
text.onmouseover=e=>{const p=e.target.closest(".p");if(p&&!open)light(p)};
$("pages").onchange=e=>go(+e.target.value);$("back").onclick=()=>step(-1);$("on").onclick=()=>step(1);$("sort").onclick=sort;$("look").onclick=look;$("next").onclick=next;$("hide").onclick=async()=>{show(await ask("hide",{sheet:at,hidden:!list[at].hidden}));pages()};
const zoom=f=>{wide=Math.min(4,Math.max(1,wide*f));$("sheet").style.width=wide*100+"%"};$("more").onclick=()=>zoom(1.4);$("less").onclick=()=>zoom(1/1.4);
onkeydown=e=>{if(/TEXTAREA|SELECT/.test(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey)return;if(e.key=="n"||e.key=="N")next();if(e.key=="s"||e.key=="S")sort();if(e.key=="d"||e.key=="D")look();if(e.key=="ArrowRight")step(1);if(e.key=="ArrowLeft")step(-1)};
onbeforeunload=e=>{if(open&&text.querySelector("textarea").value!==text.querySelector("textarea").defaultValue)e.preventDefault()};
worst=location.hash.endsWith("w");pages().then(()=>go(Math.min(list.length,Math.max(1,parseInt(location.hash.slice(1))||1))-1));
</script></body></html>
'''


def text_html(text, formulas, styles, doubts, colors=(), hints=()):
    """Text of a paragraph or cell for the check page, with its doubtful places marked."""
    cuts = sorted({0, len(text)} | {cut for start, end, _ in [*styles, *doubts, *colors, *hints] for cut in (start, end)}
                  | {i + side for i, ch in enumerate(text) if FORMULA_MARKS.match(ch) for side in (0, 1)})
    result = []
    for start, end in zip(cuts, cuts[1:]):
        number = ord(text[start]) - FORMULA_MARK
        if 0 <= number < len(formulas):
            piece = formula_html(formulas[number][2])
            doubtful = formulas[number][3] < FORMULA_DOUBT
        else:
            piece = html.escape(text[start:end])
            doubtful = any(low <= start < high for low, high, _ in doubts)
            style = next((style for low, high, style in styles if low <= start < high), "")
            for kind in style:
                piece = f"<{kind}>{piece}</{kind}>"
            ink = next((ink for low, high, ink in colors if low <= start < high), "")
            piece = f'<span class="ink" style="--ink-color:#{ink}">{piece}</span>' if ink else piece
        number = next((number for number, (_, high, _) in enumerate(hints) if high == end), None)
        result.append(f"<mark>{piece}</mark>" if doubtful else piece)
        if number is not None:
            result.append(f'<button class="hint" data-number="{number}">{html.escape(hints[number][2].strip(".,;:!?"))}?</button>')
    return re.sub("</mark>(\\s*)<mark>", r"\1", "".join(result))


def shown_source(spot):
    """The text that a person gets to edit."""
    return spot[1] if spot[2] is None else spot[2]


def doubts_in_source(source, parts):
    """Where the doubtful places of [(text, formulas, doubts)], one for each line, stand in the text a person edits."""
    result, start = [], 0
    lines = [line for line in re.finditer(r"[^\n]+", source) if line.group().strip()]
    for line, (text, formulas, doubts) in zip(lines, parts):
        pieces = [match.span() for low, high, _ in doubts for match in re.compile(r"[^\s\ue000-\uf8ff]+").finditer(text, low, high)]
        pieces += [(i, i + 1) for i, ch in enumerate(text) if 0 <= ord(ch) - FORMULA_MARK < len(formulas)
                   and formulas[ord(ch) - FORMULA_MARK][3] < FORMULA_DOUBT]
        for low, high in pieces:
            piece = text[low:high]
            shown = written(piece, formulas)
            # The same word may stand there more than once.
            found = list(itertools.islice(re.finditer(re.escape(shown), line.group()), text.count(piece, 0, low), None))
            if found:
                start = line.start() + found[0].start()
                result.append([len(source[:side].encode("utf-16-le")) // 2 for side in (start, start + len(shown))])
    return sorted(result)


def spot_html(spot, content, looks="", box=None, doubts=()):
    """A paragraph or a line of a cell that can be clicked and corrected."""
    place, was, now = spot[:3]
    empty = now is not None and not now.strip()
    known = f' data-now="{html.escape(now)}"' if now is not None else ""
    where = f' data-box="{",".join(f"{side:.4f}" for side in box)}"' if box else ""
    doubtful = f' data-doubts="{json.dumps(doubts)}"' if doubts else ""
    ok = f'<button class="ok">✓ {html.escape(say("Right as it is"))}</button>' if "<mark>" in content else ""
    return (f'<div class="p{looks}{" fixed" * (now is not None)}{" gone" * empty}" data-place="{place}"'
            f' data-was="{html.escape(was)}"{known}{where}{doubtful}>{html.escape(say("(removed)")) if empty else content}{ok}</div>')


def sheet_html(paragraphs):
    """The text side of the check page."""
    result = []
    order = {"header": 0, None: 1, "footer": 2}
    paragraphs = sorted(paragraphs, key=lambda paragraph: order[paragraph.get("zone")])
    grip = f'<button class="grip" draggable="true" title="{html.escape(say("Drag to move it, or use the arrow keys"))}">⠿</button>'
    for _, group in itertools.groupby(enumerate(paragraphs), key=lambda item: item[1]["spot"][0] if "spot" in item[1] else ~item[0]):
        group = [paragraph for _, paragraph in group]
        first = group[0]
        moves = f' data-item="{first["key"][0]}"' if "key" in first else ""
        if "table" in first:
            rows = []
            for number, row in enumerate(first["table"]["rows"]):
                cells = []
                for cell in row:
                    lines, parts = 0, []
                    for spot in cell.get("spots", ()):
                        texts = list(zip(cell["texts"][lines:lines + spot[3]], cell["styles"][lines:], cell["doubts"][lines:], cell["colors"][lines:]))
                        doubts = doubts_in_source(shown_source(spot), [(text, first["formulas"], doubts) for text, _, doubts, _ in texts])
                        parts.append(spot_html(spot, "\n".join(text_html(text, first["formulas"], *found) for text, *found in texts), "", spot[4], doubts))
                        lines += spot[3]
                    cells.append(f'<td colspan="{cell["span"]}" data-row="{number}" data-column="{cell["column"]}">{"".join(parts)}</td>')
                rows.append(f"<tr>{''.join(cells)}</tr>")
            result.append(f'<div class="block"{moves}{" data-reshaped" * bool(first.get("steps"))}>{grip * bool(moves)}<div class="scroll"><table>{"".join(rows)}</table></div></div>')
        elif "pictures" in first:
            parts = []
            for picture in first["pictures"]:
                image = (f'<img alt="{html.escape(picture["about"])}" src="data:image/{picture_kind(picture["data"])};base64,'
                         f'{base64.b64encode(picture["data"]).decode()}">')
                removed = is_removed(picture["spot"])
                button = f'<button class="{"undo" if removed else "drop"}">{html.escape(say("Put it back") if removed else say("Take it out"))}</button>'
                parts.append(spot_html(picture["spot"], image, " center picture", first["box"]).replace("</div>", f"{button}</div>"))
            result.append(f'<div class="block"{moves}>{grip * bool(moves)}{"".join(parts)}</div>')
        else:
            looks = " code" * ("code" in first) + (f" h{first['heading']}" if first["heading"] else "") + " zone" * ("zone" in first) + (
                f" {first['align']}" if first["align"] in ("center", "right") else "")
            content = "\n".join(text_html(part["text"], part["formulas"], part["styles"], part["doubts"], part["colors"], part.get("hints", ())) for part in group)
            doubts = doubts_in_source(shown_source(first["spot"]), [(part["text"], part["formulas"], part["doubts"]) for part in group])
            if "code" in first:
                # What a person edits here is the code as it is.
                doubts = [[len(first["text"][:side].encode("utf-16-le")) // 2 for side in span[:2]] for span in first["doubts"]]
            result.append(f'<div class="block"{moves}>{grip * bool(moves)}{spot_html(first["spot"], content, looks, first["box"], doubts)}</div>')
    return "".join(result)


def sheet_spots(paragraphs):
    """(place, text as read, correction or None, "text", "head", "cell", "picture" or "gone", whether a person called it right) of everything on a sheet."""
    found = {}
    for paragraph in paragraphs:
        if "table" in paragraph:
            for cell in (cell for row in paragraph["table"]["rows"] for cell in row):
                found.update({spot[0]: (*spot[:3], "cell", spot[0] in cell.get("settled", ())) for spot in cell.get("spots", ())})
            # What stood in a row that was taken out comes back with it.
            found.update({spot[0]: (*spot[:3], "gone", False) for spot in paragraph["table"].get("gone", ())})
        elif "pictures" in paragraph:
            found.update({picture["spot"][0]: (*picture["spot"], "picture", False) for picture in paragraph["pictures"]})
        else:
            found[paragraph["spot"][0]] = (*paragraph["spot"], "head" if "zone" in paragraph else "text", paragraph["settled"])
    return [found[place] for place in sorted(found)]


def whole_word(word):
    return re.compile(rf"(?<![\w\\]){re.escape(word)}(?!\w)")


def changed_words(was, now):
    """[(old, new)] of single words a correction changed, formulas aside."""
    old, new = (re.findall(r"[^\W\d_]+", re.sub(r"\$[^$\n]*\$", " ", text)) for text in (was, now))
    return [pair for step, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
            if step == "replace" and b - a == d - c for pair in zip(old[a:b], new[c:d]) if len(pair[0]) >= 4]


class Checker:
    """The book as the check page sees it."""

    def __init__(self, book, args):
        self.book, self.args, self.busy = book, args, threading.Lock()
        self.places = [(entry, number) for entry in book.settled() if not entry.get("gone")
                       for number in range(len(book.record(entry["name"])["sheets"]))]
        if not self.places:
            raise ValueError(say("The book is still empty: {path}", path=book.folder))
        # Of the sheets looked at so far: doubtful places, page number and how badly it needs a
        # look; the texts; the corrections without a place. And words that shall not be corrected elsewhere.
        self.seen, self.spots, self.lost, self.refused = {}, {}, {}, set()

    def paragraphs(self, index):
        """A sheet as it was read, with the corrections."""
        entry, number = self.places[index]
        sheet = self.book.record(entry["name"])["sheets"][number]
        words, *found = self.book.found(sheet)
        fixes = [fix for fix in self.book.corrections(entry["name"]) if fix["sheet"] == number]
        paragraphs, self.lost[index] = corrected(spelled(page_paragraphs(words, sheet["size"], *found), self.args.ocr_lang), fixes)
        self.spots[index] = sheet_spots(paragraphs)
        return paragraphs

    def sheet(self, index):
        """The text of a sheet as HTML, and how many doubtful places are left in it."""
        paragraphs = self.paragraphs(index)
        content = sheet_html(paragraphs)
        # A number of its own comes before the 9 of 'CHAPTER 9'.
        heads = sorted((paragraph["text"] for paragraph in paragraphs if "zone" in paragraph), key=lambda text: not text.strip().isdigit())
        number = next(filter(None, (re.search(r"(?<!\S)\d{1,4}(?!\S)", text) for text in heads)), None)
        doubts = content.count("<mark>")
        # A long page has more yellow for no fault of its own, and on a page of three words one
        # is no disaster. Running heads are settled later, by all pages together.
        words = sum(len(spot[1].split()) for spot in self.spots[index] if spot[3] in ("text", "cell"))
        heads = sheet_html([paragraph for paragraph in paragraphs if "zone" in paragraph]).count("<mark>")
        rank = (doubts - heads) / (words + 100) + 0.02 * bool(self.places[index][0].get("poor"))
        self.seen[index] = doubts, number and number.group(), rank
        return {"html": content, "doubts": self.seen[index][0], "hidden": bool(self.places[index][0].get("hidden")), "retake": self.retake(index),
                "looked": self.looked(index)}

    def looked(self, index):
        """Whether a person called this page done. A new reading of it is a new page."""
        entry, number = self.places[index]
        return number in entry.get("looked", ())

    def retake(self, index):
        """What to do about a poor photo. Books read before 1.10 know nothing about it."""
        entry, _ = self.places[index]
        name = (entry["member"] or entry["file"]).replace("\\", "/").split("/")[-1]
        tips = {"shrunk": say("This photo is small, so words may be missing. Messaging apps shrink photos; send the original as a file."),
                "small": say("The letters are small in this photo, so words may be missing. Take it again from closer up."),
                "blurry": say("This photo is blurry, so words may be missing. Take it again and hold still.")}
        found = [tips[kind] for kind in entry.get("poor", ()) if kind in tips]
        return " ".join([*found, say("Under the same name, {name}, the new photo takes the place of this one.", name=name)]) if found else ""

    def look_ahead(self):
        for index in range(len(self.places)):
            if index not in self.seen:
                self.sheet(index)

    def title(self, index):
        entry, number = self.places[index]
        name = Path(entry["member"].replace("\\", "/") or entry["file"]).stem + (f" ({number + 1})" if number else "")
        page = self.seen.get(index, (None, None, 0))[1]
        return f"{name} · {say('p. {page}', page=page)}" if page else name

    def pages(self):
        return {"pages": [{"title": self.title(index), "doubts": self.seen.get(index, (None, None, 0))[0], "rank": self.seen.get(index, (None, None, 0))[2], "hidden": bool(entry.get("hidden")),
                           "poor": bool(entry.get("poor")), "looked": self.looked(index)}
                          for index, (entry, _) in enumerate(self.places)], "offer": self.offer()}

    def offer(self):
        """The same mistake elsewhere: a word a person corrected, and where it still stands."""
        changes = {}
        for name in {entry["name"] for entry, _ in self.places}:
            for fix in self.book.corrections(name):
                for old, new in () if "was" not in fix else changed_words(fix["was"], fix["now"]):
                    changes.setdefault(old, set()).add(new)
        best = None
        for old, new in changes.items():
            # Corrected in two ways, or a word like any other: then only the reader can tell.
            if len(new) > 1 or old in self.refused or any(speller.knows(old) for speller in spellers(self.args.ocr_lang).values()):
                continue
            pattern, places = whole_word(old), []
            for index, spots in sorted(self.spots.items()):
                for place, source, now, kind, _ in spots:
                    found = pattern.search(source) if now is None and kind != "gone" else None
                    if found:
                        start, end = max(0, found.start() - 40), found.end() + 40
                        places.append({"sheet": index, "place": place, "title": self.title(index),
                                       "text": "…" * (start > 0) + source[start:end] + "…" * (end < len(source))})
            if places and (best is None or len(places) > len(best["places"])):
                best = {"old": old, "new": next(iter(new)), "places": places}
        return best

    def keep(self, index, changes, order=None, shapes=None, right=False):
        """Save corrections of one sheet: {(place, source): text, or None for what was read},
        the `order` of its paragraphs and the `shapes` of its tables. All of it is `right`
        when a person said so, or saved it as it was."""
        entry, number = self.places[index]
        # By the text as it is read today; an older correction may know it a little differently.
        self.sheet(index)
        now = {(place, source): text for place, source, text, _, _ in self.spots[index]}
        seen = {(place, source) for place, source, _, _, done in self.spots[index] if done}
        seen = {spot for spot in seen if spot not in changes or changes[spot] is not None}
        seen |= {spot for spot, text in changes.items() if spot in now and text is not None and (right or text == now[spot])}
        now.update((spot, text) for spot, text in changes.items() if spot in now)
        known = self.book.corrections(entry["name"])
        fixes = [fix for fix in known if fix["sheet"] != number or "order" in fix and order is None or "steps" in fix and shapes is None]
        fixes += [fix for fix in self.lost[index] if "was" in fix] + ([{"sheet": number, "order": order}] if order else []) + (shapes or [])
        fixes += [{"sheet": number, "place": place, "was": was, "now": text.replace("\r", ""),
                   **({"right": True} if (place, was) in seen and text != was else {})}
                  for (place, was), text in now.items() if text is not None]
        self.book.correct(entry["name"], fixes)

    def act(self, kind, wish):
        """What the page asks for. Returns the sheet as it is afterwards."""
        with self.busy:
            if kind in ("everywhere", "refuse"):
                offer = self.offer()
                if not offer or (offer["old"], offer["new"]) != (wish.get("old"), wish.get("new")):
                    raise ValueError("bad request")
                if kind == "refuse":
                    self.refused.add(offer["old"])
                    return {}
                pattern, touched = whole_word(offer["old"]), collections.defaultdict(dict)
                for index, spots in list(self.spots.items()):
                    for place, source, now, kind, _ in spots:
                        if now is None and kind != "gone" and pattern.search(source):
                            touched[index][place, source] = pattern.sub(lambda _: offer["new"], source)
                for index, changes in touched.items():
                    self.keep(index, changes)
                    self.sheet(index)
                return {}
            index = wish["sheet"]
            if not isinstance(index, int) or not 0 <= index < len(self.places):
                raise ValueError("bad request")
            if kind == "hide":
                entry = self.places[index][0]
                entry["hidden"] = bool(wish["hidden"])
                self.book.save()
                return self.sheet(index)
            if kind == "look":
                entry, number = self.places[index]
                looked = set(entry.get("looked", ())) - {number} | ({number} if wish["looked"] else set())
                entry["looked"] = sorted(looked)
                self.book.save()
                return self.sheet(index)
            if kind == "move":
                paragraphs = [paragraph for paragraph in self.paragraphs(index) if "key" in paragraph]
                order = [list(key) for key, _ in itertools.groupby(paragraph["key"] for paragraph in paragraphs)]
                moved = next((key for key in order if key[0] == wish["item"]), None)
                order = [key for key in order if key is not moved]
                # Before this one, or behind them all.
                place = next((i for i, key in enumerate(order) if key[0] == wish["before"]), len(order) if wish["before"] is None else None)
                if moved is None or place is None:
                    raise ValueError("bad request")
                order.insert(place, moved)
                # Back where it was read, there is nothing left to remember.
                self.keep(index, {}, order if order != sorted(order) else [])
                return self.sheet(index)
            if kind == "table":
                return self.reshape(index, wish)
            place, was = wish["place"], wish["was"]
            if not isinstance(place, int) or not isinstance(was, str):
                raise ValueError("bad request")
            if kind == "join":
                self.sheet(index)
                # As they stand on the page now, which a person may have rearranged.
                spots = [spot for spot, _ in itertools.groupby(paragraph["spot"] for paragraph in self.paragraphs(index)
                                                               if "spot" in paragraph and "zone" not in paragraph)]
                here = next(i for i, spot in enumerate(spots) if spot[:2] == (place, was))
                before = next((spot for spot in reversed(spots[:here]) if not is_removed(spot)), None)
                if before is None:
                    raise ValueError(say("There is no paragraph before it on this page."))
                if any("code" in paragraph for paragraph in self.paragraphs(index) if paragraph.get("spot") in (before, spots[here])):
                    raise ValueError(say("Program code stays a piece of its own."))
                first, second = (spot[1] if spot[2] is None else spot[2] for spot in (before, spots[here]))
                second = re.sub(r"^#+ +", "", second)
                cut = re.search(r"\w-$", first) and second[:1].islower()
                self.keep(index, {before[:2]: first[:-1] + second if cut else f"{first} {second}", (place, was): ""})
            elif kind == "hint":
                # Take the word that the marks on the letters speak for.
                paragraph = next(one for one in self.paragraphs(index) if one.get("spot", ())[:2] == (place, was))
                start, end, word = paragraph["hints"][wish["number"]]
                text = paragraph["text"][:start] + word + paragraph["text"][end:]
                self.keep(index, {(place, was): written(text, paragraph["formulas"], paragraph["styles"], paragraph["heading"])})
            elif kind == "fix" and (wish["now"] is None or isinstance(wish["now"], str)):
                self.keep(index, {(place, was): wish["now"]}, right=wish.get("right") is True)
            else:
                raise ValueError("bad request")
            return self.sheet(index)

    def reshape(self, index, wish):
        """Put a row or a column into a table or take one out, or undo the last such step."""
        entry, number = self.places[index]
        paragraph = next((one for one in self.paragraphs(index) if "table" in one and one.get("key", ())[:1] == (wish["item"],)), None)
        if paragraph is None or wish["do"] not in ("row+", "row-", "column+", "column-", "undo"):
            raise ValueError("bad request")
        shapes = [fix for fix in self.book.corrections(entry["name"]) if fix["sheet"] == number and "steps" in fix]
        mine = next((fix for fix in shapes if fix["steps"] == paragraph.get("steps")), None)
        shape = dict(mine or {"sheet": number, "place": paragraph["key"][0], "table": paragraph["key"][1], "steps": []})
        others, changes = [fix for fix in shapes if fix is not mine], {}
        if wish["do"] == "undo":
            if not shape["steps"]:
                raise ValueError("bad request")
            *shape["steps"], last = shape["steps"]
            # Its cells are gone, and so is what was written in them.
            changes = {spot[:2]: None for spot in self.spots[index] if spot[0] < 0 and -spot[0] // 100 == last[2]}
        else:
            size = table_size(paragraph["table"])[wish["do"].startswith("column")]
            at = wish["at"]
            if not isinstance(at, int) or not 0 <= at < size + wish["do"].endswith("+"):
                raise ValueError("bad request")
            if wish["do"].endswith("-") and size == 1:
                raise ValueError(say("A table keeps at least one row and one column."))
            step = 1 + max((step[2] for fix in shapes for step in fix["steps"]), default=0)
            shape["steps"] = [*shape["steps"], [wish["do"], at, step]]
        if mine is None:
            shape["size"] = table_size(paragraph["table"])
        self.keep(index, changes, shapes=others + [shape] * bool(shape["steps"]))
        return self.sheet(index)

    def picture(self, index):
        entry, number = self.places[index]
        return self.book.pages / self.book.record(entry["name"])["sheets"][number]["image"]

    def document(self):
        pages = [corrected(spelled(page_paragraphs(words, size, *found), self.args.ocr_lang), fixes)[0]
                 for _, size, words, _, _, found, fixes in self.book.sheets(self.args)]
        return docx_bytes(joined_pages(map(without_removed, pages), whole=False), self.book.folder.name, self.args.ocr_lang, self.args.contents)

    def shell(self, nonce):
        words = {"left": say("{count} doubtful places left", count="{count}"), "none": say("Nothing doubtful left"),
                 "save": say("Save (Ctrl+Enter)"), "cancel": say("Cancel (Esc)"), "undo": say("Back to what was read"),
                 "hint": say("$x^2$ is a formula, **bold**, *italic*, ## heading. A new line starts a new paragraph; empty removes it."),
                 "join": say("Join to the one before"), "above": say("Row above"), "below": say("Row below"), "norow": say("Take this row out"),
                 "before": say("Column before"), "after": say("Column after"), "nocolumn": say("Take this column out"), "step": say("Undo the last row or column"), "out": say("left out"), "poor": say("poor photo"), "look": say("Done with this page (D)"), "unlook": say("Not done with it yet"),
                 "finished": say("You are done with every page."), "leave": say("Leave this page out"), "back": say("Take this page back in"),
                 "again": say("You made “{old}” into “{new}”. It stands in {count} more places:", old="{old}", new="{new}", count="{count}"),
                 "all": say("Correct all {count}", count="{count}"), "no": say("No, leave them"), "first": say("Finish the paragraph you are editing first."),
                 "lost": say("paper-exorcist is not running anymore. Start it again with --check.")}
        fields = {"lang": LANGUAGE, "title": self.book.folder.name, "nonce": nonce, "back": say("Previous page"), "on": say("Next page"), "sort": say("Most doubtful first"),
                  "pages": say("Pages"), "next": say("Next doubtful place (N)"), "download": say("Download .docx"), "less": say("Smaller"),
                  "more": say("Bigger"), "photo": say("The page in the photo")}
        page = CHECK_PAGE
        for name, value in fields.items():
            page = page.replace(f"@{name}@", html.escape(value))
        return page.replace("@words@", json.dumps(words, ensure_ascii=False).replace("<", "\\u003c"))


def check_book(book, args):
    """Serve the check page until Ctrl+C."""
    checker, secret = Checker(book, args), secrets.token_urlsafe(18)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def answer(self, kind, data, status=200, **headers):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(data)

        def serve(self, wish=None):
            # Other pages in the same browser can knock, but know neither name nor secret.
            port = self.server.server_address[1]
            path = self.path.split("/")
            if (self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}") or len(path) < 3
                    or not secrets.compare_digest(path[1].encode(), secret.encode())):
                return self.answer("text/plain", b"", 404)
            try:
                kind, *rest = path[2:]
                if wish is not None:
                    return self.answer("application/json", as_json(checker.act(kind, wish)))
                if kind == "":
                    nonce = secrets.token_urlsafe(12)
                    return self.answer("text/html; charset=utf-8", checker.shell(nonce).encode("utf-8"), Content_Security_Policy=(
                        f"default-src 'none'; img-src 'self' data:; connect-src 'self'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                        "style-src-attr 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"))
                if kind == "pages":
                    return self.answer("application/json", as_json(checker.pages()))
                if kind == "docx":
                    return self.answer("application/vnd.openxmlformats-officedocument.wordprocessingml.document", checker.document(),
                                       Content_Disposition="attachment; filename*=UTF-8''" + quote(f"{book.folder.name}.docx"))
                if kind in ("sheet", "image") and rest and rest[0].isdigit() and int(rest[0]) < len(checker.places):
                    if kind == "sheet":
                        return self.answer("application/json", as_json(checker.sheet(int(rest[0]))))
                    picture = checker.picture(int(rest[0]))
                    return self.answer("image/png" if picture.suffix == ".png" else "image/jpeg", picture.read_bytes())
                return self.answer("text/plain", b"", 404)
            except (BrokenPipeError, ConnectionResetError):
                return None
            except Exception as exc:
                return self.answer("text/plain; charset=utf-8", str(exc).encode("utf-8"), 500)

        def do_GET(self):
            self.serve()

        def do_POST(self):
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > 1 << 20:
                return self.answer("text/plain", b"", 413)
            try:
                wish = json.loads(self.rfile.read(int(length)))
            except ValueError:
                return self.answer("text/plain", b"", 400)
            return self.serve(wish)

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        address = f"http://127.0.0.1:{server.server_address[1]}/{secret}/"
        print(say("Check page: {address}\nCorrections are saved at once. Ctrl+C ends it.", address=address), flush=True)
        for work in (checker.look_ahead, lambda: webbrowser.open(address)):
            threading.Thread(target=work, daemon=True).start()
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    print(say("Closed. For the document: paper-exorcist --book {path} -o NAME.docx", path=shlex.quote(str(book.folder))))
    return 0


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
PYTHON
