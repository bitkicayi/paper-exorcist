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
