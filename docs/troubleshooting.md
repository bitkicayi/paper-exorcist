# Troubleshooting

## Cropping and pages

### Part of the page was cut off

Use `--no-auto-crop` to keep the whole photo. To see what was recognized as the page, run the command with `--debug-dir debug/` and open `debug/0001-*-detect.jpg`: the green outline is the detected page. The log also suggests a `--crop` value that you can adjust.

### The photo was not cropped

If the page cannot be told from its surroundings with certainty, the whole photo is kept. This happens on light wood or under strong colored light. Put the page on a darker surface, or crop by hand with `--crop`.

### `--split` did not divide the pages

The photo is divided where the binding casts a shadow. Books scanned completely flat have no such shadow; in that case you get a warning and one undivided page. Crop each page with `--crop` instead.

### A curved page was not flattened, or a drawing is distorted

Flattening needs at least five lines of text on the page. If it distorts a drawing, turn it off with `--no-dewarp`.

### The page is sideways

Add `--rotate auto`. Pages with very little text keep their orientation; turn them by a fixed angle, for example with `--rotate 90`.

## Text recognition

### Many words are missing

The cause is usually the photo. The log warns about blur and very small letters.

- Keep the whole page in the frame and your hand out of it.
- Avoid colored light.
- WhatsApp reduces photos to about 0.8 megapixels. Send them as documents instead.

### Turkish letters are wrong ("Satir" instead of "Satır")

- Use `--ocr-lang tur` for pages that are entirely in Turkish.
- Install `hunspell-tr`. Words that are only wrong because of missing accents are then corrected. Words that also exist without the accents stay as they are, and `satir` is one of them.

### It is slow

Most of the time goes into OCR and formulas. `--no-formulas` saves the most. `--jobs 8` processes more pages at the same time, and `--no-ocr` skips reading altogether. With [`--book`](books.md), every page is read only once. If the computer becomes too slow for other work, use `--jobs 1`.

## Files and installation

### An iPhone photo is refused

HEIC photos need an additional package:

```bash
pip install --user pillow-heif
```

`sudo apt install libheif-examples` is an alternative for photos from older iPhones. The version in Ubuntu 22.04 cannot read those from newer ones and reports `Too many auxiliary image references`.

### One damaged photo stops the whole run

Use `--keep-going`. Damaged photos and archives are skipped, the document is finished, and the exit code is `2`. A mistyped path or an exceeded `--zip-max-*` limit still stops the run. `--keep-going` cannot be combined with `--strict`.

### Tab completion or the man page does not work

Open a new terminal first. Tab completion needs the `bash-completion` package. If you installed with a different `PREFIX`, add its `share` folder to `XDG_DATA_DIRS`. For the man page, `~/.local/bin` must be in your `PATH`.
