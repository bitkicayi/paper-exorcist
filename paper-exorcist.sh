#!/usr/bin/env bash
# Ubuntu 22.04: Bash entry point with an embedded Python image-processing engine.
set -euo pipefail

python_bin="${PAPER_EXORCIST_PYTHON:-/usr/bin/python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
    printf 'Hata: Python bulunamadı: %s\n' "$python_bin" >&2
    printf 'Kurulum: sudo apt install python3 python3-opencv python3-pil python3-reportlab\n' >&2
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

VERSION = "1.5.3"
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
# Exit status when --keep-going skipped pages but still produced a PDF.
EXIT_PARTIAL = 2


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
        raise ValueError(
            f"Eksik Python bağımlılığı: {exc}.\n"
            "Kurulum: sudo apt install python3-opencv python3-pil python3-reportlab\n"
            "Özel Python ortamı kullanıyorsanız PAPER_EXORCIST_PYTHON değişkenini kontrol edin."
        ) from exc
    # ASCII85 turns image streams into text and makes every page ~25% larger.
    rl_config.useA85 = 0


def crop_argument(value):
    try:
        x, y, width, height = map(int, value.split(","))
        if min(x, y) < 0 or min(width, height) < 2:
            raise ValueError
        return x, y, width, height
    except ValueError:
        raise argparse.ArgumentTypeError(
            "Kırpma X,Y,GENİŞLİK,YÜKSEKLİK biçiminde olmalı; "
            "X/Y >= 0, genişlik/yükseklik >= 2."
        )


def default_jobs():
    # Tesseract already uses a few threads per page; more than four
    # processes mostly trades memory for little extra speed.
    return max(1, min(4, os.cpu_count() or 1))


def arguments():
    parser = argparse.ArgumentParser(
        prog="paper-exorcist",
        description="Resim veya ZIP içindeki belgeleri kırp, perspektiflerini düzelt ve PDF oluştur.",
        epilog="Örnek: paper-exorcist -o belgeler.pdf taramalar.zip sayfa1.png",
    )
    parser.add_argument("inputs", nargs="+", metavar="RESİM_ZIP_KLASÖR")
    parser.add_argument("-o", "--output", metavar="PDF",
                        help="Çıktı PDF yolu; tek girdide varsayılan: bu klasörde GİRDİ_ADI.pdf")
    parser.add_argument("-r", "--recursive", action="store_true", help="Klasörlerin altına da bak")
    parser.add_argument("-f", "--force", action="store_true", help="Mevcut PDF'in üzerine yaz")
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs(), metavar="SAYI",
                        help="Aynı anda işlenecek sayfa sayısı (varsayılan: çekirdek sayısı, en fazla 4)")
    parser.add_argument("-k", "--keep-going", action="store_true",
                        help="İşlenemeyen sayfaları atla; PDF'i kalan sayfalarla oluştur (çıkış kodu 2)")
    parser.add_argument("--debug-dir", metavar="KLASÖR",
                        help="Algılanan köşeleri ve son sayfa görüntüsünü bu klasöre kaydet")
    crop = parser.add_mutually_exclusive_group()
    crop.add_argument("--crop", type=crop_argument, metavar="X,Y,W,H", help="Piksel cinsinden elle kırp")
    crop.add_argument("--no-auto-crop", action="store_true", help="Görüntünün tamamını kullan")
    parser.add_argument("--strict", action="store_true", help="Belge algılanamazsa PDF oluşturmadan dur")
    parser.add_argument("--min-area", type=float, default=0.15, metavar="ORAN",
                        help="Belgenin kaplaması gereken en küçük alan oranı (varsayılan: 0.15)")
    parser.add_argument("--mode", choices=("color", "gray", "bw", "scan"), default="color",
                        help="Renkli, gri, siyah-beyaz veya gölge azaltılmış tarama (varsayılan: color)")
    parser.add_argument("--compression", choices=("auto", "lossless", "jpeg"), default="auto",
                        help="PDF resim sıkıştırması; auto: JPEG/HEIC kaynakları yeniden sıkıştır (varsayılan: auto)")
    parser.add_argument("--jpeg-quality", type=int, default=92, metavar="1-100",
                        help="JPEG sıkıştırma kalitesi (varsayılan: 92)")
    parser.add_argument("--rotate", choices=("0", "90", "180", "270", "auto"), default="0",
                        help="Kırpmadan sonra saat yönünde döndür; auto: Tesseract yönü tahmin eder")
    parser.add_argument("--paper", choices=("a4", "letter", "image"), default="a4",
                        help="Sayfa boyutu; image: görüntü/DPI (varsayılan: a4)")
    parser.add_argument("--dpi", type=int, default=300, help="image modunun DPI değeri (varsayılan: 300)")
    parser.add_argument("--margin-mm", type=float, default=5.0, metavar="MM",
                        help="PDF sayfa kenar boşluğu (varsayılan: 5 mm)")
    parser.add_argument("--zip-max-mb", type=int, default=1024, metavar="MiB",
                        help="ZIP'lerden açılacak toplam resim boyutu sınırı (varsayılan: 1024 MiB)")
    parser.add_argument("--zip-max-files", type=int, default=5000, metavar="SAYI",
                        help="ZIP'lerden açılacak toplam resim sayısı sınırı (varsayılan: 5000)")
    ocr = parser.add_mutually_exclusive_group()
    ocr.add_argument("--ocr", dest="ocr", action="store_true", help="Seçilebilir metin ekle (varsayılan)")
    ocr.add_argument("--no-ocr", dest="ocr", action="store_false", help="OCR yapmadan yalnızca görüntüyü ekle")
    parser.set_defaults(ocr=True)
    parser.add_argument("--ocr-lang", default="tur+eng", metavar="DİL",
                        help="Tesseract dilleri; örnek: tur+eng veya eng (varsayılan: tur+eng)")
    parser.add_argument("--ocr-psm", type=int, choices=(3, 4, 6, 11), default=3,
                        help="OCR yerleşimi: 3 otomatik, 4 sütun, 6 metin bloğu, 11 dağınık metin")
    parser.add_argument("--ocr-preprocess", choices=("scan", "none"), default="scan",
                        help="OCR için gölge temizliği; PDF görüntüsünü değiştirmez (varsayılan: scan)")
    parser.add_argument("--ocr-timeout", type=float, default=120, metavar="SANİYE",
                        help="Sayfa başına OCR süre sınırı (varsayılan: 120 saniye)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    args = parser.parse_args()
    if not math.isfinite(args.min_area) or not 0.01 <= args.min_area < 0.95:
        parser.error("--min-area 0.01 ile 0.95 arasında olmalı (0.95 hariç).")
    if not 36 <= args.dpi <= 1200:
        parser.error("--dpi 36 ile 1200 arasında olmalı.")
    if not math.isfinite(args.margin_mm) or not 0 <= args.margin_mm <= 50:
        parser.error("--margin-mm 0 ile 50 arasında olmalı.")
    if args.strict and (args.crop or args.no_auto_crop):
        parser.error("--strict yalnızca otomatik kırpma ile kullanılabilir.")
    if args.strict and args.keep_going:
        parser.error("--strict ilk sorunda durur, --keep-going devam eder; birlikte kullanılamaz.")
    if args.zip_max_mb < 1 or args.zip_max_files < 1:
        parser.error("--zip-max-mb ve --zip-max-files en az 1 olmalı.")
    if not 1 <= args.jpeg_quality <= 100:
        parser.error("--jpeg-quality 1 ile 100 arasında olmalı.")
    if not 1 <= args.jobs <= 64:
        parser.error("--jobs 1 ile 64 arasında olmalı.")
    if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", args.ocr_lang):
        parser.error("--ocr-lang dil kodları tur+eng biçiminde olmalı.")
    if not math.isfinite(args.ocr_timeout) or args.ocr_timeout <= 0:
        parser.error("--ocr-timeout pozitif ve sonlu olmalı.")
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
                raise ValueError(f"Klasörde desteklenen resim veya ZIP bulunamadı: {path}")
        elif path.is_file() and path.suffix.lower() in supported:
            candidates = [path]
        else:
            raise ValueError(f"Desteklenen resim, ZIP veya klasör bulunamadı: {path}")
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(candidate)
    return files


def skip_page(label, reason, args, prefix=""):
    print(f"{prefix}Atlandı: {label}: {reason}", file=sys.stderr)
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
                    raise ValueError("Arşivde desteklenen resim bulunamadı.")
                if total_files + len(members) > args.zip_max_files:
                    raise ArchiveLimitError("ZIP resim sayısı sınırı aşıldı; --zip-max-files ile artırabilirsiniz.")
                if total_size + sum(info.file_size for info in members) > limit:
                    raise ArchiveLimitError("Açılmış ZIP boyutu sınırı aşıldı; --zip-max-mb ile artırabilirsiniz.")
                for info in members:
                    total_files += 1
                    suffix = Path(info.filename.replace("\\", "/")).suffix.lower()
                    # Never use archive paths on disk: even ../ or absolute member
                    # names become generated flat filenames inside a private temp dir.
                    destination = directory / f"{total_files:06d}{suffix}"
                    label = f"{path}!{info.filename}"
                    try:
                        if info.flag_bits & 1:
                            raise ValueError("Şifreli ZIP resmi desteklenmiyor.")
                        with archive.open(info) as source, destination.open("xb") as target:
                            while True:
                                chunk = source.read(1024 * 1024)
                                if not chunk:
                                    break
                                total_size += len(chunk)
                                if total_size > limit:
                                    raise ArchiveLimitError("Açılmış ZIP boyutu sınırı aşıldı (--zip-max-mb).")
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
            raise ValueError(f"ZIP açılamadı: {path}: {exc}") from exc
        except Exception as exc:
            if not args.keep_going:
                raise ValueError(f"ZIP açılamadı: {path}: {exc}") from exc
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
                raise ValueError(f"İçerik {expected} biçiminde değil: {label}")
            if getattr(source, "n_frames", 1) > 1:
                raise ValueError(f"Animasyonlu/çok sayfalı resim desteklenmiyor: {label}")
            if min(source.size) < 2:
                raise ValueError(f"Görüntü en az 2 x 2 piksel olmalı: {label}")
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
            raise ValueError("HEIC dönüştürme zaman aşımı.") from exc
        if result.returncode:
            raise ValueError(f"HEIC dönüştürülemedi: {(result.stderr or result.stdout).strip()}")
        # heif-convert also writes auxiliary images such as page-depth.png for
        # portrait photos; only top-level images (page.png, page-N.png) are pages.
        images = sorted((p for p in Path(directory).iterdir()
                         if re.fullmatch(r"page(?:-\d+)?\.png", p.name)), key=natural_key)
        if not images:
            raise ValueError("HEIC dönüştürücü resim üretmedi.")
        if len(images) > 1:
            messages.append(f"Uyarı: HEIC içinde {len(images)} resim var; yalnızca ilki kullanılıyor.")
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


def debug_name(index, label):
    stem = re.sub(r"[^\w.-]+", "_", Path(label.split("!")[-1]).stem).strip("._")[:60]
    return f"{index + 1:04d}-{stem or 'page'}"


def save_debug(index, label, rgb, corners, note, image, args):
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
    page = image.convert("L") if image.mode == "1" else image
    page.save(directory / f"{name}-page.jpg", quality=85)
    return directory / f"{name}-detect.jpg"


def process_page(index, path, label, args, messages):
    if path.suffix.lower() in HEIF_SUFFIXES:
        rgb = read_heif(path, label, args, messages)
    else:
        rgb = read_rgb(path, label)
    source = rgb
    original_h, original_w = rgb.shape[:2]
    status = "tam görüntü"
    corners, note = None, "auto crop off"
    if args.crop:
        x, y, width, height = args.crop
        if x + width > original_w or y + height > original_h:
            raise ValueError(f"Kırpma görüntü sınırlarını aşıyor: {label} ({original_w}x{original_h})")
        rgb = rgb[y:y + height, x:x + width].copy()
        corners = np.float32([[x, y], [x + width, y], [x + width, y + height], [x, y + height]])
        status, note = "elle kırpıldı", None
    elif not args.no_auto_crop:
        corners = detect_document(rgb, args.min_area)
        if corners is None:
            message = "Belge sınırı algılanamadı"
            if args.strict:
                raise ValueError(message)
            messages.append(f"Uyarı: {message}; tam görüntü kullanılıyor.")
            note = "no document found"
        else:
            rgb = warp_document(rgb, corners)
            status, note = "belge kırpıldı / perspektif düzeltildi", None
            if args.debug_dir:
                x, y = (int(v) for v in np.floor(corners.min(axis=0)))
                right, bottom = (int(v) for v in np.ceil(corners.max(axis=0)))
                messages.append(f"Köşeler: {', '.join(f'{px:.0f},{py:.0f}' for px, py in corners)}; "
                                f"--crop önerisi: {x},{y},{right - x},{bottom - y}")
    if args.rotate == "auto":
        rotate, confidence = detect_rotation(rgb, args)
        if confidence is None:
            messages.append("Yön: metin az, olduğu gibi bırakıldı.")
        elif rotate and confidence < 1.5:
            messages.append(f"Yön: {rotate}° önerildi ama güven düşük ({confidence:.1f}); döndürülmedi.")
            rotate = 0
        elif rotate:
            messages.append(f"Yön: {rotate}° döndürüldü (güven {confidence:.1f}).")
    else:
        rotate = int(args.rotate)
    if rotate:
        rgb = np.ascontiguousarray(np.rot90(rgb, -(rotate // 90)))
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
    else:
        image = Image.fromarray(rgb)
    if args.debug_dir:
        messages.append(f"Hata ayıklama: {save_debug(index, label, source, corners, note, image, args)}")
    messages.insert(0, f"{original_w}x{original_h} -> {image.width}x{image.height}; {status}")
    return image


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
            "Seçilebilir metin ve --rotate auto için Tesseract gerekli.\n"
            "Kurulum: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\n"
            "Yalnızca görüntü içeren PDF için --no-ocr kullanabilirsiniz."
        )
    try:
        result = subprocess.run([args.tesseract, "--list-langs"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Tesseract dil listesi alınırken zaman aşımı oluştu.") from exc
    if result.returncode:
        raise ValueError(f"Tesseract başlatılamadı: {result.stderr.strip()}")
    available = set(result.stdout.splitlines())
    missing = languages - available
    if missing:
        raise ValueError(
            f"OCR dil paketi eksik: {', '.join(sorted(missing))}.\n"
            "Türkçe/İngilizce kurulumu: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\n"
            "--rotate auto için: sudo apt install tesseract-ocr-osd\n"
            "Yüklü dilleri görmek için: tesseract --list-langs"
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
        raise ValueError("OCR metin fontu bulunamadı. Kurulum: sudo apt install fonts-dejavu-core")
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
            raise ValueError("OCR zaman aşımı: --ocr-timeout ile süreyi artırabilirsiniz.") from exc
    if result.returncode:
        raise ValueError(f"Tesseract OCR başarısız: {result.stderr.strip()}")
    reader = csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "page_num", "block_num", "par_num", "line_num",
                "left", "top", "width", "height", "text"}
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError("Tesseract geçerli TSV metin verisi döndürmedi.")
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
            raise ValueError("Tesseract geçersiz sözcük koordinatları döndürdü.") from exc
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
        raise ValueError("Kenar boşluğu sayfa için fazla büyük.")
    factor = min(content_w / image.width, content_h / image.height)
    width, height = image.width * factor, image.height * factor
    # Page size, image box (x, y, width, height) and the effective DPI for OCR.
    return (page_w, page_h), ((page_w - width) / 2, (page_h - height) / 2, width, height), 72 / factor


def render_page(index, path, label, args):
    """Everything per page except PDF drawing; safe to run in a worker process."""
    messages = []
    try:
        image = process_page(index, path, label, args, messages)
        try:
            layout = page_layout(image, args)
            words = None
            if args.ocr:
                words = recognize_words(image, args, layout[2])
                messages.append(f"OCR: {len(words)} sözcük; {args.ocr_lang}" if words
                                else "Uyarı: Bu sayfada OCR ile okunabilir metin bulunamadı.")
        except BaseException:
            image.close()
            raise
    except Exception as exc:
        # OpenCV/Pillow errors may not survive pickling back to the parent.
        raise ValueError(str(exc) or type(exc).__name__) from None
    source_format = "JPEG" if path.suffix.lower() in HEIF_SUFFIXES else IMAGE_FORMATS[path.suffix.lower()]
    return image, words, layout, source_format, messages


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
        raise ValueError("Birden fazla girdi için -o ile çıktı PDF yolu verin.")
    # abspath also gives '.' and '..' a real name.
    path = Path(os.path.abspath(Path(inputs[0]).expanduser()))
    name = path.name if path.is_dir() else path.stem
    if not name:
        raise ValueError("Çıktı adı türetilemedi; -o ile çıktı PDF yolu verin.")
    return f"{name}.pdf"


def create_pdf(args):
    files = collect_inputs(args.inputs, args.recursive)
    output = Path(args.output or default_output(args.inputs)).expanduser().absolute()
    if output.suffix.lower() != ".pdf":
        raise ValueError("Çıktı dosyasının uzantısı .pdf olmalı.")
    if not output.parent.is_dir():
        raise ValueError(f"Çıktı klasörü mevcut değil: {output.parent}")
    if output.is_symlink():
        raise ValueError(f"Çıktı sembolik bağlantı olamaz: {output}")
    if output.exists() and (not args.force or not output.is_file()):
        raise ValueError(f"Çıktı zaten var: {output}. Değiştirmek için --force kullanın.")
    resolved_output = output.resolve()
    for path in files:
        if path.resolve() == resolved_output or (output.exists() and os.path.samefile(path, output)):
            raise ValueError("Çıktı bir girdi dosyasıyla aynı olamaz.")
    if args.debug_dir:
        args.debug_dir = str(Path(args.debug_dir).expanduser().absolute())
        Path(args.debug_dir).mkdir(parents=True, exist_ok=True)
    args.skipped = []
    with tempfile.TemporaryDirectory(prefix="paper-exorcist-zip-") as directory:
        pages = expand_archives(files, Path(directory), args)
        if args.heif_convert is None and any(p.suffix.lower() in HEIF_SUFFIXES for p, _ in pages):
            raise ValueError("HEIC/HEIF resimleri için heif-convert gerekli.\n"
                             "Kurulum: sudo apt install libheif-examples")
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
    drawn = 0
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
                        raise ValueError(f"İşlenemedi: {label}: {outcome}")
                    skip_page(label, outcome, args, f"{prefix} ")
                    continue
                image, words, layout, source_format, messages = outcome
                print(f"{prefix} {label}: {messages[0]}", file=sys.stderr)
                for message in messages[1:]:
                    print(f"    {message}", file=sys.stderr)
                with image:
                    draw_page(pdf, image, words, layout, source_format, args)
                drawn += 1
                # ReportLab's readers sit in reference cycles, each holding a page's raw pixels.
                gc.collect()
        if not drawn:
            raise ValueError("Hiçbir sayfa işlenemedi; PDF oluşturulmadı.")
        pdf.save()
        if args.force:
            os.replace(temporary, output)
        else:
            # Hard-link is atomic and refuses an output created during processing.
            try:
                os.link(temporary, output)
            except FileExistsError as exc:
                raise ValueError(f"Çıktı işlem sırasında oluşturuldu: {output}") from exc
            except OSError:
                # FAT/exFAT USB sticks have no hard links: reserve the name, then replace.
                try:
                    os.close(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
                except FileExistsError as exc:
                    raise ValueError(f"Çıktı işlem sırasında oluşturuldu: {output}") from exc
                os.replace(temporary, output)
        print(f"Hazır: {output} ({drawn} sayfa)")
        if args.skipped:
            print(f"Uyarı: {len(args.skipped)} öğe atlandı: {', '.join(args.skipped)}", file=sys.stderr)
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
        print("\nİşlem iptal edildi.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
PYTHON
