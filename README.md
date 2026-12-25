# paper-exorcist

i wanted a pdf. my phone offered a haunted rectangle.

so i put python inside a bash script and told the shadows to find a job.
it crops document photos, corrects perspective, flattens curved book pages, reduces shadows, and turns images or zip archives into one pdf. now the words can leave the rectangle too: ocr adds searchable, selectable text, or retypes the page into a word, markdown or latex file you can edit. for a whole book it remembers what it read, and lets you proofread it next to the photos.
it makes mistakes. [how many](#how-good-is-it-really) is written down below.
it comes with a man page, tab completion and two languages, because even exorcists need documentation.

![a tilted, shadowed photo of a page next to the clean pdf page it became](docs/demo.jpg)

made this for myself. use it if you want ([mit](LICENSE)). bring your own coffee.

## summon it (ubuntu 22.04)

```bash
sudo apt update
sudo apt install python3 python3-opencv python3-pil python3-reportlab
sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core
sudo apt install libhunspell-1.7-0 hunspell-tr hunspell-en-us      # optional: spelling, for ocr's forgotten accents
pip install --user pillow-heif      # optional: iphone heic photos, newer iphones included

git clone https://github.com/bitkicayi/paper-exorcist.git
cd paper-exorcist
make install
```

`make install` puts it in `~/.local/bin`, with a man page (`man paper-exorcist`) and tab completion for options, their choices and photos. open a new terminal for the tab to wake up.
if your terminal still forgets the command, add `$HOME/.local/bin` to its `PATH`.
`make uninstall` sends it back. you can also skip installation and run `bash paper-exorcist.sh` with the same options.

the clone is ahead of the last release: `--book`, `--check`, markdown, latex, colors, spelling, tables without rules and **Exorcise to Word** came after 1.8.0.

## or don't open a terminal at all

```bash
make install-nautilus
```

select photos, a zip or a folder in Files, right-click, **Scripts → Exorcise to PDF**.
the **(scan)** one also evicts the shadows, and **Exorcise to Word** makes an editable document. a progress bar keeps you company, a notification tells you when it's over.

the result lands next to what you picked: one photo is named after itself, several get a timestamp, and nothing gets overwritten.
it turns sideways pages upright and skips the cursed ones. if things go badly, the error and the full log (`~/.cache/paper-exorcist/last-run.log`) come to you.
closing the progress bar cancels the ritual cleanly. no half-born documents.

## feed it rectangles

a zip of lecture photos, one of them sideways, becomes a searchable pdf. the log, the corners and the pages are what the script really produced:

![a terminal runs paper-exorcist on a zip of three lecture photos; each photo is found, cropped and turned upright, and grep then finds a word inside the finished pdf](docs/demo.gif)

```bash
# one photo, one pdf. it even names the child: photo.pdf
paper-exorcist photo.png

# or choose the name yourself
paper-exorcist -o document.pdf photo.png

# phone photos with shadow-related emotional baggage
paper-exorcist --mode scan -o document.pdf photos.zip

# straight from an iphone, heic and all
paper-exorcist --mode scan -o receipts.pdf IMG_4021.HEIC IMG_4022.HEIC

# photographed sideways because the table was in the way
paper-exorcist --rotate auto -o document.pdf sideways.jpg

# english text, searchable and selectable (ocr is on by default)
paper-exorcist --ocr-lang eng --mode scan -o searchable.pdf photos.zip

# turkish books deserve their own dictionary
paper-exorcist --ocr-lang tur -o book.pdf page.png

# labels scattered around a diagram
paper-exorcist --ocr-psm 11 -o diagram.pdf diagram.png

# sometimes a rectangle just wants to remain a rectangle
paper-exorcist --no-ocr -o image-only.pdf photo.png

# several offerings, one pdf, in the order you give them
paper-exorcist -o combined.pdf page1.png page2.jpg archive.zip

# the words without the rectangle: an editable word document
paper-exorcist -o notes.docx photos.zip

# an open book, two pages per photo: cut at the gutter
paper-exorcist --split --mode scan -o book.pdf spreads.zip

# a whole book, over weeks: stop, go on, add pages, it reads each photo once
paper-exorcist --book math -o math.docx ./photos

# a folder, including its basement
paper-exorcist --recursive --mode scan -o document.pdf ./photos

# 300 photos, one of them cursed: skip it, keep the rest
paper-exorcist --keep-going -o semester.pdf lectures.zip

# already cropped? let the corners rest
paper-exorcist --no-auto-crop -o document.pdf scans.zip

# manual eviction: x,y,width,height in pixels
paper-exorcist --crop 120,80,1000,1400 -o document.pdf photo.png

# the remaining knobs, briefly or at length
paper-exorcist --help
man paper-exorcist
```

png, jpeg, webp, bmp, heic and single-page tiff work. zip subfolders are included automatically.
folder and archive contents use natural filename order. one image becomes one pdf page.
pages are processed in parallel, up to four at a time. `--jobs 1` for a quiet laptop, `--jobs 8` if you have cores to burn.

`--mode scan` reduces shadows and produces grayscale. the default keeps colors.
existing output? add `--force`. failed detection keeps the full image; `--strict` stops instead.

it speaks english, or turkish when your locale is turkish: messages, `--help` and the man page alike.
`PAPER_EXORCIST_LANG=tr` or `PAPER_EXORCIST_LANG=en` overrules the locale. the paper doesn't mind either way.

## a whole book

900 photos take hours: on a four-core laptop, 14 pages took two and a half minutes, and 44 pages full of formulas and tables took fourteen. laptops close, batteries die, and next week there are 50 more pages.

```bash
paper-exorcist --book math -o math.docx ./photos      # first evening
paper-exorcist --book math -f -o math.docx ./photos   # again: goes on, or reads only what is new
paper-exorcist --book math -o math.pdf                # no photos at all: the same book as a pdf
```

`math/` keeps every page the moment it has been read, about 2 mb each, with its picture at 4000 px at most (some 340 dpi on a4). run the same command again and only new or changed photos are read; the rest comes out of the folder: 600 pages make a `.docx` in eight seconds and a pdf in a minute and a half.

- a photo is known by its content, so renaming or moving the folder costs nothing.
- a better photo under the old name replaces the page. a new photo lands after the one it follows in its folder; another folder goes to the end.
- delete a photo and give its folder again, and the page leaves the document. it stays in the book, in case you change your mind.
- a page keeps the options it was read with, and the mistakes of the version that read it. after an update, `--reread` with the photos reads them again; your corrections stay. `--reread --crop 120,80,1000,1400 IMG_7.HEIC` reads that one again.

### proofreading

```bash
paper-exorcist --book math --check
```

opens the book in your browser: the photo on the left, the text on the right, with everything the ocr had doubts about in yellow. press `n` to jump from one to the next. click a paragraph or a table cell to correct it; `$x^2$` is a formula, `**bold**`, `*italic*`, `## heading`. "right as it is" takes the yellow away.

corrections are saved at once, in the book, and end up in every `.docx`, `.md` and `.tex` made from it. they find their paragraph again after a better photo or a new reading, as long as it still reads much the same; if one doesn't, the log says so. a pdf shows the photo itself; the hidden text under it, the one you search and copy, gets your corrections too.

correct a word that no dictionary knows, and it asks about the same word everywhere else in the book: a list of the places, one button for all of them, one for none. it never asks about words that are words.

**not every mistake is yellow, and not everything yellow is a mistake.** it catches broken words, lonely brackets and what the ocr itself doubted. it can still walk past a wrong word that is a word. a page that matters deserves a real look.

`tip` or `tıp`? both are words, so no dictionary can tell. the photo can: the dots above the letters and the tails below them are counted, and where they speak for the other word, a button offers it. on fourteen real pages it never argued with a word that was right. when 243 such words were misspelled on purpose, it found 190 and never made a third word out of them. it only suggests, needs `hunspell-tr`, and gives up where the print is too faint.

you can correct text, formulas, headings and table cells, join a paragraph to the one before it, take out a picture that is none, and leave out a whole page. all of it can be undone.

paragraphs, tables and pictures move: point at one and drag it by the handle on its left, or focus the handle and use the arrow keys. click a table cell and there are buttons for a row above or below, a column on either side, or one less of either; the last step can be taken back. things move within their page only, and cells can't be merged or split. that is still what word is for.

the page is served by your own computer to your own computer, under an address nobody can guess. `ctrl+c` closes the shop.

`-f` replaces the document, so don't edit the only copy of `math.docx` in word and then run it again.

## ocr

ocr runs locally with [tesseract](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html). the default languages are `tur+eng`; for a single-language document, choose `--ocr-lang tur` or `--ocr-lang eng`. other languages need their tesseract language pack. `tesseract --list-langs` lists installed languages.
ocr follows cropping and rotation. it cleans shadows in its own working copy by default, even when the pdf keeps its original colors. use `--mode scan` to clean the visible page too, or `--ocr-preprocess none` if the cleanup makes your particular image worse.
invisible, selectable text follows the recognized lines so copying a sentence does not turn it into word soup. `--no-ocr` skips recognition and does not require tesseract.
`--ocr-psm 3` handles page layout automatically; try `6` for one text block or `11` for scattered labels. slow page? raise `--ocr-timeout 120`.

## the words without the photo

give `-o` a name ending in `.docx` and you get the text instead of the picture: paragraphs, headings, bulleted lists and tables of contents, typed out straight as if somebody had retyped the page in word. the photo was crooked; the document isn't. running heads and page numbers move into word's own header and footer, so they stop interrupting the sentences.

- lines that only wrap become one paragraph again, `yön-` and `lendirmiştir` become one word, and justified prose comes back justified. a word cut in two by the end of a page is put together as well; markdown and latex have no pages, so there the whole paragraph runs on.
- bigger letters with room around them, a line sticking out to the left, or a short line in bold from end to end, become headings: real word headings, so the navigation pane lists them.
- **bold** and *italic* words stay bold and italic. tesseract has no opinion on that, so the slant and the thickness of the strokes are measured on the photo; blur that fattens the letters is taken into account. words of one or two letters are too short to measure and go along with their neighbors.
- **colored** words keep their color, more or less: the ink is compared with the paper around it and becomes the nearest of eight colors. blue has been tried on real photos, the other seven only on made-up ones. `--no-colors` writes everything in black.
- a photo that would spill onto a second page by a few lines gets its lines a little closer together, then its letters a little smaller. how much fits is an estimate, checked in libreoffice; word may disagree by a line or two. what is far too long takes two pages.
- bullets come back as bullets with a hanging indent, even when tesseract read the tiny `■` as an `m`.
- a table of contents keeps its dot leaders and right-aligned page numbers as a tab stop, and the garbage tesseract reads from the dots (`....ssscessseec`) goes in the bin.
- indents are snapped to each other, so things that were meant to line up do. each photo starts a new page.

`--contents` puts a table of contents in front: word's own, clickable, made from the headings. it shows no page numbers, because a long photo can still fill two pages and only word knows. a pdf gets its headings as bookmarks without asking.

### formulas

```bash
make install-formulas      # optional, about 250 mb
```

after that, formulas in a `.docx` become real word equations: fractions, sums, roots, matrices, quantifiers, in the middle of a sentence or on a line of their own. click one and edit it. nothing leaves your computer.

two neural networks from [pix2text](https://github.com/breezedeus/Pix2Text) do the looking and the reading, about half a second per formula. they are downloaded, never shipped here: both model pages say mit, but the finder's own file says agpl-3.0 (it's an ultralytics yolo), so mind that if you plan to redistribute it. everything lives in `~/.local/share/paper-exorcist/formulas`, away from your other python packages, and `make uninstall` takes it along.

on three photographed pages of a discrete math book it got 130 of 131 formulas exactly right (sets, quantifiers, probabilities, small fractions). the rules were tuned on those very pages, so expect less from yours. two other books, unseen, got [32 of 42 and 39 of 49](#how-good-is-it-really). sums and products have met real photos since; matrices and floor brackets have not. on a made-up photo a matrix came out right, `⌊x⌋` and a big union did not. a 1 in italics used to be read as an `l`; the page around it settles that now, mostly. turkish endings stay outside: `p(E)`'yi is an equation and a suffix.

the ones it isn't sure about are marked yellow. **it can also be wrong with great confidence**, so check the formulas against the photo before you hand in homework. `--no-formulas` turns it off.

### pictures

graphs, trees, venn diagrams, plots and the portrait of a bearded mathematician are cut out of the page and put back between the same paragraphs. drawings land on white paper, photographs keep their shades, and two figures side by side stay side by side. labels inside a drawing stay in the picture; the caption under it is text.

definitions in a box are text, not pictures. karnaugh maps are pictures too, since a table cannot draw a loop around its cells, and so are boxes joined by arrows. the hand that holds the book, the desk and the ends of lines from the next page are recognized and left out, most of the time. a figure the page edge cuts through is taken for a finger as well, and text that ran beside a picture now runs below it, sometimes with its first line left behind above. `--no-figures` leaves them all behind.

### tables

a table with ruled lines becomes a real word table: same columns, same borders, merged cells merged, numbers lined up on the right if they were. rows don't need rules between them; the lines of text tell them apart. every cell is read a second time by itself, because next to its neighbors `9.1, 9.3, 9.5` tends to come out as `9493505`. zeros and ones in truth tables are told apart by their shape, since tesseract reads them as `ol` and `Il`. check them anyway: a wrong digit looks exactly like a right one.

tables without rules between the columns count too, as long as the same gaps run down through every line: rules only above and below, or nothing but white space. those need three columns, or two under bold headings, because two bare columns are more often a list. contents pages keep their dots. this one has met few tables in real books; the rest of its education is synthetic.

### markdown and latex

```bash
paper-exorcist -o notes.md photos.zip      # obsidian, github, anything that eats markdown
paper-exorcist -o notes.tex photos.zip     # overleaf
```

the same paragraphs, headings, tables, lists and formulas, only written differently. formulas stay latex, `$\frac{7}{18}$` and all. pictures go to `notes-images/` beside the file. works with `--book` too, corrections included.

the `.tex` uses common packages only and brings its own preamble. **it has never been compiled**: there is no latex where it was written, so only its braces have been counted. if it chokes, open an issue. markdown carries no colors.

### what stays behind

fonts and letter sizes (apart from headings). and the docx is only as good as the ocr under it: every word tesseract read is kept, typos included; only specks of a letter or two that tesseract itself doubts are swept out. needs ocr, so not with `--no-ocr`. it is plain office open xml, checked in libreoffice after every change; an earlier version was opened in microsoft word and google docs, where one human found it good, not perfect.

## how good is it, really

measured on phone photos of three turkish textbooks, taken by hand, compared with text typed off the page.

the first book is the one everything was tuned on. the second was 44 pages it had never seen, boolean algebra full of truth tables, karnaugh maps, circuits and the fingers that held the book. the third was 19 pages about deep learning: arrows, circles, more fingers, and a back side that shines through. four pages of each stranger were picked for measuring before anybody looked at the result:

| | the book it grew up with | a stranger, first contact | another one, first contact |
| :--- | :--- | :--- | :--- |
| formulas exactly right | 130 of 131 | **32 of 42** | **39 of 49** |
| words found in the document | 98.6% | **96.8%** | **97.4%** |
| pages that looked fine at a glance | nobody counted | **about 29 of 44** | **about 8 of 19** |

the strangers' columns are what to expect from your book. note that the third one met everything learned from the second and still looked worse at a glance: thumbs were read as equations, diagrams became tables, and lines lost their first letters at the binding. most of that is fixed by now, looking at those very pages, so the next numbers prove little about the next book:

| today, on the same pages | second book | third book |
| :--- | :--- | :--- |
| formulas exactly right | 37 of 42 | 43 of 49 |
| words found in the document | 97.8% | 98.9% |

the zeros and ones that list the cases are right in all 17 truth tables of the second book. two of its own misprints, an empty box where a digit should be, came out as a polite 0.

what they still get wrong:

- text beside a picture or a karnaugh map can end up in the wrong order, last line first.
- small indices in table cells: `m₅` tends to become `ms`, and `m₆` an `M6`. circled numbers become `©` or a dot.
- equations of several lines, lined up at their `=`, show a red `¿` in libreoffice. nobody has looked at them in word yet.
- bold single letters: a `V` for a tensor comes out small now and then. `(9.8)` became `(98)`.
- where a page bends hard, a paragraph can fall into two, and a drawing can lose the letters at its edge to the text below it.

now the small print, which is not small:

- it is **three books, one language, one kind of phone photo**.
- 99.4% of the letters still means some fifteen wrong ones on a full page. proofread what you hand in.
- the crop used to cut the last line off one of those pages, and it took a human to notice. there is a rule and a test against it now. look at the bottom of your pages anyway.
- not tried on real photos: two-column articles, handwriting, exam sheets, receipts longer than a page, right-to-left or vertical scripts, languages other than turkish and english. handwriting won't work; the others might surprise either of us.
- bold, headings and paragraphs are guesses from sizes and gaps. a heading that looks like text becomes text.
- the check page was tested in brave only. its equations need a browser from 2023 or later.

## when the exorcism fails

**the crop ate half the page.** the rectangle had ambitions. `--no-auto-crop` keeps everything. run with `--debug-dir debug/` and look at `debug/0001-*-detect.jpg`: green is what it believed was paper. the log also prints a `--crop` suggestion you can adjust and reuse.

**it kept the whole photo instead of the page.** on purpose, probably. a desk glowing under a purple led strip, or light wood, can look as bright as paper; when the edge of what it found isn't the page's own color, it refuses to call it paper rather than bend your text. move the page onto something darker, or show it where the page is with `--crop`.

**`--split` left a spread in one piece.** it cuts where the binding casts a shadow, so a book scanned perfectly flat has no fold to find. it says so in a warning instead of guessing, because a table of contents also has a quiet column and nobody wants it cut in half. crop each page with `--crop` instead.

**the book refused to lie flat.** it doesn't have to anymore: lines that bend towards the spine are straightened, picture and all, and the log says by how much. it needs at least five lines of text to know which way is straight. if a drawing on such a page comes out stretched, `--no-dewarp` lets the page keep its curves.

**the page came out sideways.** add `--rotate auto`. pages with very little text keep their orientation, because guessing is how hauntings start. `--rotate 90` when you know better.

**ocr wrote "Satir" instead of "Satır".** tesseract is still learning turkish. aren't we all. with `hunspell-tr` installed, a word that is wrong without its accents and right with them gets them back. `satir` stays, though: it is in the dictionary too, half man, half goat. use `--ocr-lang tur` for turkish-only pages; blur, handwriting and tiny text stay hard.

**iphone photo refused.** it's heic. `pip install --user pillow-heif` and try again. `sudo apt install libheif-examples` also works for older iphones, but ubuntu 22.04's libheif is too old for newer ones (`Too many auxiliary image references`); pillow-heif brings its own. portrait-mode depth maps are ignored; they were never part of the document.

**one bad photo killed the whole zip.** `--keep-going` skips it, including damaged zips and damaged files inside them, finishes the pdf and exits with `2` so scripts can tell. a mistyped path or a `--zip-max-*` limit still stops the run, and `--strict` refuses to share a command with it.

**half the words are missing.** the photo is the usual suspect, and the log will say so: tiny letters and blur each get a warning, and a count at the end. whatsapp shrinks photos to about 0.8 megapixels; send them as a document instead. keep the whole page in frame, the hand out of it, and the purple gaming light off. ocr reads letters, not vibes.

**tab does nothing, or `man` says no manual entry.** open a new terminal first. tab needs the `bash-completion` package (ubuntu has it unless someone removed it) and the default `make install`; with another `PREFIX`, point `XDG_DATA_DIRS` at it. `man` finds the page through `~/.local/bin` being in your `PATH`.

**it's slow.** reading is most of the time: ocr, a second look at turkish pages, and formulas above all. `--no-formulas` saves the most, `--jobs` uses more cores, `--no-ocr` skips the reading entirely. with `--book` you only wait once.

this is still a coffee-powered script, not a resurrection service.

## poking the machine

`paper-exorcist.sh` is one file, so that you can download it and run it. nobody should have to edit it like that: the source is in `src/`, cut by topic, and `make build` puts it together. change a file there, not the script; a test complains if the two disagree.

```bash
make build  # src/ → paper-exorcist.sh
make test   # fakes phone photos, runs the real script, reads the pdf back
make lint   # shellcheck + pyflakes on the python hiding in the heredoc
make demo   # redraws docs/demo.jpg and docs/demo.gif
```

tests need `poppler-utils`; the man page and tab tests also use `groff-base` and `bash-completion` when they're around. lint needs `shellcheck` and `python3-pyflakes`. ci does all of it on ubuntu 22.04.
the tests also refuse a message without a turkish translation, and an option that help, the man pages and tab completion don't all know about.
history lives in [CHANGELOG.md](CHANGELOG.md).
