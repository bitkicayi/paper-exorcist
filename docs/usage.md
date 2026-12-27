# Using paper-exorcist

- [Installing](#installing)
- [The right-click menu](#the-right-click-menu)
- [Examples](#examples)
- [Input and output](#input-and-output)
- [Cropping, rotating and cleaning](#cropping-rotating-and-cleaning)
- [OCR](#ocr)
- [Language of the program](#language-of-the-program)

Every option is described in `paper-exorcist --help` and, at length, in `man paper-exorcist`.

## Installing

These are the packages for Ubuntu 22.04:

```bash
sudo apt update
sudo apt install python3 python3-opencv python3-pil python3-reportlab
sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core
```

Optional extras:

| For | Command |
| :--- | :--- |
| Restoring missing accents and marking misspelled words | `sudo apt install libhunspell-1.7-0 hunspell-tr hunspell-en-us` |
| iPhone photos (HEIC) | `pip install --user pillow-heif` |
| Formulas as Word equations, about 250 MB (see [Formulas](documents.md#formulas)) | `make install-formulas` |

Then install the program itself:

```bash
git clone https://github.com/bitkicayi/paper-exorcist.git
cd paper-exorcist
make install
```

This installs the command in `~/.local/bin`, together with a man page and tab completion. Open a new terminal for tab completion to take effect. If the command is not found, add `$HOME/.local/bin` to your `PATH`.

To update, run `git pull && make install`. To remove everything, including the formula models, run `make uninstall`.

### As a package

On Ubuntu and Debian you can install a package instead. Download the `.deb` file from the [releases page](https://github.com/bitkicayi/paper-exorcist/releases/latest), or build it yourself with `make deb`. `apt` then installs everything the program needs, including the dictionaries:

```bash
sudo apt install ./paper-exorcist_*_all.deb
```

`sudo apt remove paper-exorcist` takes it away again. Three things to know:

- If you ran `make install` before, that copy in `~/.local/bin` comes first. Run `make uninstall` to remove it, but note that this also removes the formula models and the right-click menu.
- The formula models are not in the package. They still need `make install-formulas`.
- Files looks for right-click scripts only in your own folder. Copy them there once:

```bash
mkdir -p ~/.local/share/nautilus/scripts && cp /usr/share/paper-exorcist/scripts/* ~/.local/share/nautilus/scripts/
```

### Without installing

You can also skip the installation and run `bash paper-exorcist.sh` with the same options.

## The right-click menu

```bash
make install-nautilus
```

This adds four entries to the **Scripts** menu of Files (Nautilus). Select photos, a ZIP archive or a folder, right-click, and choose one:

| Entry | Result |
| :--- | :--- |
| Exorcise to PDF | A searchable PDF in the original colors |
| Exorcise to PDF (scan) | The same, in grayscale and with reduced shadows |
| Exorcise to Word | An editable Word document |
| Exorcise a book | A Word document from a folder of photos that may grow |

The result is saved next to the files you selected. A single photo gives its name to the document; several photos get a timestamp. Existing files are never overwritten.

**Exorcise a book** keeps what it read in a folder of its own: for the folder `math` that is `math (book)`, beside it. Put more photos into `math`, click again, and only the new ones are read. Each click makes a new document (`math.docx`, `math (2).docx`), so one that you edited is safe. If you stop it, the next click goes on from there. The folder `math (book)` is an ordinary [book](books.md), so you can [proofread it in the browser](books.md#the-check-page), and right-clicking it makes a document with your corrections.

Sideways pages are turned upright, and photos that cannot be read are skipped. If something fails, you see the error, and the full log is in `~/.cache/paper-exorcist/last-run.log`. Closing the progress bar cancels the run without leaving a partial file behind.

## Examples

```bash
# One photo; the result is photo.pdf
paper-exorcist photo.png

# Choose the name of the result
paper-exorcist -o document.pdf photo.png

# Reduce shadows and convert to grayscale
paper-exorcist --mode scan -o document.pdf photos.zip

# iPhone photos
paper-exorcist --mode scan -o receipts.pdf IMG_4021.HEIC IMG_4022.HEIC

# Turn sideways pages upright
paper-exorcist --rotate auto -o document.pdf sideways.jpg

# English text only
paper-exorcist --ocr-lang eng -o searchable.pdf photos.zip

# Several inputs, in the order given
paper-exorcist -o combined.pdf page1.png page2.jpg archive.zip

# An editable Word document
paper-exorcist -o notes.docx photos.zip

# An open book with two pages per photo
paper-exorcist --split --mode scan -o book.pdf spreads.zip

# A folder with its subfolders
paper-exorcist --recursive -o document.pdf ./photos

# Skip damaged photos instead of stopping
paper-exorcist --keep-going -o semester.pdf lectures.zip

# Images only, without OCR
paper-exorcist --no-ocr -o image-only.pdf photo.png
```

For anything longer than a few dozen photos, see [Whole books](books.md).

## Input and output

- PNG, JPEG, WebP, BMP, HEIC and single-page TIFF files are accepted, as are ZIP archives and folders. Subfolders inside a ZIP archive are always included; subfolders of a folder only with `--recursive`.
- Files in folders and archives are sorted in natural order, so `page2` comes before `page10`.
- Each photo becomes one page, or two with `--split`.
- The ending of the `-o` name decides the format: `.pdf`, `.docx`, `.md` or `.tex`.
- An existing output file is only replaced with `--force` (`-f`).
- Up to four pages are processed at the same time. Change this with `--jobs`.

## Cropping, rotating and cleaning

- The page is found, cropped, and its perspective corrected. If no page is found, the whole photo is kept; with `--strict` the run stops instead.
- `--no-auto-crop` keeps the whole photo. `--crop x,y,width,height` crops by hand, in pixels.
- `--rotate auto` turns pages upright by their text. `--rotate 90` turns them by a fixed angle.
- Pages that curve towards the binding are flattened. `--no-dewarp` turns this off.
- `--mode scan` reduces shadows and produces grayscale. By default, colors are kept.

## OCR

OCR runs on your computer with [Tesseract](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html). It adds an invisible text layer to the PDF, so that you can search the document and copy from it.

- **Languages.** The default is `tur+eng`. For a document in one language, `--ocr-lang tur` or `--ocr-lang eng` gives better results. Other languages need their Tesseract package; `tesseract --list-langs` shows what is installed.
- **Cleaning.** OCR works on its own copy of the page with the shadows removed, even if the PDF keeps its colors. If that makes a particular photo worse, use `--ocr-preprocess none`.
- **Layout.** `--ocr-psm 3`, the default, detects the layout by itself. Try `6` for a single block of text or `11` for labels scattered over a diagram.
- **Time limit.** Raise it for slow pages with `--ocr-timeout 120`.
- **Off.** `--no-ocr` skips OCR. Tesseract is not needed then.

## Language of the program

Messages, `--help` and the man page are in Turkish if your locale is Turkish, and in English otherwise. Set `PAPER_EXORCIST_LANG=tr` or `PAPER_EXORCIST_LANG=en` to choose the language of the messages yourself.
