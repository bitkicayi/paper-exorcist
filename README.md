# paper-exorcist

i wanted a pdf. my phone offered a haunted rectangle.

so i put python inside a bash script and told the shadows to find a job.
now it crops photos of paper, straightens them, flattens books that refuse to lie flat, and hands you one searchable pdf. if you ask nicely, the words leave the rectangle altogether and move into word, markdown or latex.

![a tilted, shadowed photo of a page next to the clean pdf page it became](docs/demo.jpg)

made this for myself. use it if you want ([mit](LICENSE)). bring your own coffee.

## summon it (ubuntu 22.04)

```bash
sudo apt install python3 python3-opencv python3-pil python3-reportlab \
  tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core

git clone https://github.com/bitkicayi/paper-exorcist.git
cd paper-exorcist
make install
```

iphone photos, spelling and formulas need [a few more candles](docs/usage.md#installing). `make uninstall` sends everything back.

afraid of terminals? `make install-nautilus`, then right-click your photos: **Scripts → Exorcise to PDF**.

## feed it rectangles

```bash
# one photo. it even names the child: photo.pdf
paper-exorcist photo.png

# phone photos with shadow-related emotional baggage
paper-exorcist --mode scan -o document.pdf photos.zip

# photographed sideways because the table was in the way
paper-exorcist --rotate auto -o document.pdf sideways.jpg

# the words without the rectangle
paper-exorcist -o notes.docx photos.zip
```

![a terminal runs paper-exorcist on a zip of three lecture photos; each photo is found, cropped and turned upright, and grep then finds a word inside the finished pdf](docs/demo.gif)

## possess a whole book

```bash
paper-exorcist --book math -o math.docx ./photos   # stop, sleep, come back with 50 more pages
paper-exorcist --book math --check                 # the photo on the left, its confession on the right
```

it remembers every page it has read, because laptops close and batteries die. the second line opens a red pen in your browser: fix words and formulas, drag paragraphs around, give a table the row it always wanted.

everything happens on your own computer. the ghosts are not uploaded anywhere.

## does it work

often. it met four books it had never seen. two of the first dates went like this:

| | a logic book | a deep learning book |
| :--- | :--- | :--- |
| words found | 96.8% | 97.4% |
| formulas exactly right | 32 of 42 | 39 of 49 |
| pages that looked fine at a glance | about 29 of 44 | about 8 of 19 |

the third book was about hardware, with program code in it. the exorcist found 77.7% of the words and the book did not call back. code stays code now.

the fourth was marcus aurelius on a shaggy carpet. the exorcist refused to look at a single page, because an iphone hides a second picture in every photo. then it found 98.6% of the words and remained calm about it. footnotes are footnotes now.

it read a thumb as an equation. we talked about it, and it does better on those pages now, but your book has thumbs of its own. **proofread what you hand in.** the whole confession is in [accuracy](docs/accuracy.md).

handwriting won't work. it can't read yours either.

## the serious papers

somebody sober wrote these:

- [using it](docs/usage.md): installation, options, ocr, the right-click menu
- [whole books and proofreading](docs/books.md)
- [word, markdown and latex](docs/documents.md): formulas, pictures, tables
- [accuracy](docs/accuracy.md): what it gets wrong, with numbers
- [when the exorcism fails](docs/troubleshooting.md)
- [poking the machine](docs/development.md): source, tests
- [the rectangle's medical history](CHANGELOG.md)

there is also `man paper-exorcist`, in english and turkish, because even exorcists need documentation.

this is still a coffee-powered script, not a resurrection service.
