# changelog

the rectangle's medical history.

## not released yet

- a sixth stranger: an english exam book, two columns, with the back of the sheet shining through. first date: 81.6% of the words and not one of twenty questions whole, because it was read straight across both columns.
  - two columns with a rule between them are read one after the other. the address printed along the rule stays out of it.
  - blanks to fill in stay blanks: `the planet ——— 58% of its species`. one broken in two by the end of a line is one again.
  - `has lost / loses` keeps its slash, which used to be an `f`, a dotless `ı` or a formula.
  - the numbers of the questions are read once more by themselves. they hang in the margin, printed in pale red, and used to vanish together with the page next door, or turn from `1.` into `4.`. all sixty are there now.
- words that ran together are parted where the photo shows a gap and a dictionary knows the pieces: `hadfound` is `had found`, `yaşaralığına` is `yaş aralığına`. `foodborne` stays one word.
- a colored strip down the side of a page, or print shining through, is not a figure.

## 1.10.0

- on the check page a word stays yellow until it is corrected or somebody says that it is right. until now, correcting one word took the yellow off the whole paragraph. the text field shows it too. paragraphs corrected with 1.9.0 may turn yellow in places again: those are the places nobody was told about.
- when tesseract loses its way in a line and reads `BİRE A` where the photo clearly says `kullanılabileceği`, the line is read once more by itself, and the reading that is sure wins. books read before need `--reread` for this.
- what stands beside a picture or a table is read from left to right, each side from top to bottom, and the text beside a table is a paragraph again. the last line of a page is no longer sent to the footer because a speck beside it looked like a number.
- a fourth stranger, about hardware, with program code in it. it was the worst first date so far: 77.7% of the words.
  - program code in a typewriter font stays program code, line by line, with its indentation and its line numbers. courier in word, a fence in markdown, verbatim in latex. on the check page it is one piece.
  - everything between the text and a caption like `şekil 8.4` is one picture, also when it is three drawings and a table, or a screenshot as dark as the desk.
  - the crop no longer runs through the first letters of the lines, and the edge of the neighboring page is painted over before anybody reads it.
  - letters squeezed beside the fold are given their width back, where they are narrow enough to be misread.
  - `8.3*te` is `8.3'te` and `I-bitlik` is `1-bitlik`. empty grids and lone big signs are not formulas. a word cut at the end of a line finds its other half on a bent page too.
- running heads vote word by word. a publisher's logo that was `yöbel`, `Zr` or `hohj 2h`, depending on the page, is `nobel` on all of them, and the head is in the header instead of the text. a word spoiled by a bent corner is looked up in the rest of the book. a head so bent that it became a small picture is text again.
- the 9 of `chapter 9` is not the page number anymore. every right-hand page of such a book was page 9, and sentences cut by the end of a page stayed cut. a page number left at the end of the text finds its way to the footer when the next page counts on from it.
- a word cut at the end of a line is whole again when its hyphen vanished beside the fold: `işle minde` is `işleminde`. it needs hunspell's dictionaries, and books read before get it without being read again.
- the check page knows where to look first: `S` puts the most doubtful pages at the front, `D` says that you are done with a page and goes to the next. the book remembers both the pages you are done with and the photos that were too blurry or too small, and says how to take them again.
- a fifth stranger: marcus aurelius, photographed with an iphone on a shaggy carpet. not one page got in, because an iphone hides a second picture in its jpegs. now they do. a page with a printed leaf on it was taken for program code; it is a page with a leaf on it.
  - footnotes are footnotes. the small raised numbers and stars, which tesseract reads as `”`, `?` or `!`, are looked for in the photo and compared with the notes under the rule. word gets real ones, markdown `[^14]`, latex `\footnote`. books read before need `--reread` for this.
  - `[7]` is no longer `(71`, and `Rusticus”tan` is `Rusticus’tan`. the edges of the pages below are not the number 1. on a page of prose, `ğı` and three stars are not mathematics.
- a book remembers the photos of a zip by their right names in a folder like `İndirilenler`. python makes two letters of a small `İ`, so every name had lost its first one, and photos taken out of the zip stayed in the book.
- **Exorcise a book** in the right-click menu: click a folder of photos, add more photos next week, click again, and only the new ones are read. run `make install-nautilus` again to get it.
- `make deb` builds a package, and apt brings along everything it needs. the formula models still come separately.

## 1.9.0

- after a first look at a book it had never seen:
  - karnaugh maps are pictures, not shredded tables, and the text beside them stays text. a frame around tables and drawings is only a frame.
  - zeros and ones in truth tables are read by their shape. `ol/ol` and `\omicron` are gone, and a box printed in place of a digit stays a box, marked.
  - a lone 1, 0 or f in a sentence no longer vanishes as a bar, turns into an O or a slash.
  - fingers, desk and the edge of the next page are neither pictures nor formulas. paper that only changes its color with the lamp is still paper, and real words are never thrown away.
  - the dictionary leaves pieces of divided words alone.
- the leftovers of that book:
  - the italic 1 of a formula is not an l anymore, unless the page uses l as a name. bent words at the end of a line are not formulas.
  - tables: rules as pale as a hair, rules that climb with the page and short rules under a few cells are seen for what they are. a table of sixteen rows and the three-column marathon of quine and mccluskey come out as tables, with their ticks and dashes. a column that counts m₀, m₁, m₂ helps out where one of them was read as `ms`.
  - a title above a picture no longer cuts through the sentence beside it, and `theorem 5.18`, white on a dark bar, gets read.
- a third stranger, about deep learning, with thumbs:
  - fingers are known by their color next to the paper's. they no longer turn into formulas.
  - pages that dive steeply into the binding are flattened to the last letter, and lines keep their beginnings.
  - what shines through from the back of a sheet is neither read nor taken for a picture.
  - boxes joined by arrows are one picture, not a table with opinions. a running head with a bent rule under it is a running head.
  - running heads agree with each other through the book. the limits of a sum go back under it.
- on the check page paragraphs, tables and pictures move: drag them by the handle on their left, or use the arrow keys. rows and columns of a table can be put in and taken out, and empty cells can be filled. it holds after a new reading, in word, markdown and latex.
- `tip` or `tıp`: where both are turkish words, the marks on the letters are counted in the photo, and the check page offers the other word when they speak for it.
- the source lives in `src/` now, cut into files by topic. `make build` makes the one script out of them, which is still all you need to download.
- **Exorcise to Word** in the right-click menu. run `make install-nautilus` again to get it.
- the check page finds the same mistake elsewhere and offers to correct all of them, joins paragraphs, takes out pictures and leaves out pages. corrections reach the hidden text of a pdf as well.
- with hunspell's dictionaries installed (`hunspell-tr`, `hunspell-en-us`; most desktops have them), words that only lost their accents are put right: `uzere` is `üzere`. what is nearly a word is marked on the check page, what is one is not marked anymore. on fourteen real pages it mended five words, all correctly.
- a word cut in two by the end of a page is whole again in a docx; in markdown and latex the whole paragraph runs on. not when the printed page numbers say that a page is missing.
- `--book FOLDER` keeps every page as soon as it is read. an interrupted run goes on where it stopped, photos can be added over weeks, a better photo replaces its page, and the same book becomes a docx or a pdf without reading anything twice. `--reread` insists.
- `--check` opens the book in the browser: photo and text side by side, doubtful words marked, equations drawn as equations. corrections go to the book and into every docx made from it, and they survive a better photo as long as the paragraph still reads much the same.
- `-o notes.md` and `-o notes.tex` write markdown and latex: headings, lists, tables, formulas as latex, pictures in a folder beside the file.
- headings become bookmarks in a pdf. `--contents` starts a docx with word's own clickable table of contents.
- tables without rules between their columns become word tables too: rules only above and below, or white space alone. a heading over two columns spans them. contents pages, lists and steps with remarks stay text.
- formulas are read faster: the reader confirms guesses at what comes next instead of spelling out every token, gives up on readings that cannot fit their box, and a single page gets all the cores. the answers are the same. the slowest of three real pages went from 77 to 40 seconds, and the three together from 110 to 86.
- turkish pages are read a second time in turkish only, and the two readings settle it word by word: `¢ikar` is `çıkar` again, faded words come back, icons in the margin stop posing as letters.
- faded formulas the finder overlooked (`p(#)`) get read after all, and formulas broken into grains by glare are smoothed first.
- a formula in the middle of the page no longer jumps ahead of the short line above it.
- colored print keeps its color in a docx, a tex and on the check page: the ink is measured against the paper around it and becomes the nearest of eight colors. `--no-colors` turns it off.
- a page that would spill over by a few lines in a docx is set a little tighter and stays one page. on fourteen real pages, three used to spill; none does now, in libreoffice.
- better marks on the check page: brackets and quotes without their other half, `biri-NE` and the like are marked; words that were read without a doubt elsewhere on the page are not.
- fixed: shading behind the last line of a page could pass for its edge, and the crop went right through the text. on one of fourteen real pages it did. an edge that crosses print is refused or moved out now.
- words tesseract sees in a crease, with no ink under them, are left out.

## 1.8.0

- a book page that spills over the frame now gets cropped at the edges that do show. an edge has to be a step in brightness or color along the whole side with no text beyond it, so wood grain, the phone's own shadow and lines of text no longer pass for one. on eleven photos of a real book, four used to keep the desk and one kept the reader's knees; now all eleven are cropped, and no title loses its hat.
- ocr takes a second look at what it skipped. tesseract likes to drop whole columns of page numbers and lone chapter digits; those are cut out, put on a sheet of their own and read again. slivers of the next page along the rim are erased first, because they started it.
- running heads and page numbers go to the header and footer of the docx instead of the middle of the text. a heading that runs into its paragraph stays in it, and stray letters tesseract itself doubts (`O`, `EE`, `ae`) are swept out.
- section numbers with a misread digit are mended when both neighbors agree: `32` and `33` between 5.1 and 5.4 are 5.2 and 5.3.
- bold and italic words stay that way in a `.docx`, in tables too. slant and stroke width are measured on the photo and corrected for blur. on eleven photos of a real book no plain word was marked by mistake, every italic word was found, and 95% of the bold ones. a short line that is all bold becomes a heading.
- ruled tables become real word tables in a `.docx`, with their borders, merged cells and alignment. rows without rules between them are told apart by their text, and each cell gets a second reading of its own, which brings back dots, lone letters and numbers tesseract had skipped.
- drawings and photographs come along into the `.docx`, at their place in the text: drawings on white paper, photographs with their shades, neighbors side by side. framed definitions, fingers and shadows are not figures. `--no-figures` leaves them out.
- print that fades towards the fold or into glare is evened out before reading, so the words there no longer go missing.
- on turkish pages, words that came out without their accents ("cokca kullanilir") are read a second time in turkish only.
- "example 12" labels in the margin open their paragraph instead of floating off, headings of two lines stay one heading, and the little triangle that ends a proof is no longer read as a 4.
- formulas become editable word equations in a `.docx`, inside sentences and on lines of their own. optional: `make install-formulas` fetches two pix2text models (about 250 mb with the runtime), and everything runs locally. unsure readings are marked yellow; `--no-formulas` turns it off. on three photographed pages of a real book, 129 of 131 formulas came out exactly right; matrices, big sums, floor brackets and truth tables were not among them and are untested on real photos.
- fixed: on a page of mostly short lines, the end of the one long line was taken for specks beyond the margin and dropped from the docx.
- curved book pages lie down. the lines of text (and the dot leaders, which are rulers somebody already drew) are traced, one smooth surface is fitted through all of them, and the page is unrolled along it, picture included. on four hand-transcribed photos of a real book, the words that reached the docx in the right order went from 65% to 97%, together with the ocr fixes below. flat pages are left exactly as they were, and `--no-dewarp` leaves everything curved.
- square bullets are found by looking at the picture, because tesseract takes a column of `■` for a drawing and drops it.
- a table of contents gets its lost dots back: `63` between 6.2 and 6.4 becomes `6.3`. only when the neighbors agree.
- `-o notes.docx` retypes the photos into an editable word document instead of a pdf: paragraphs with their wrapped lines joined and hyphenated words glued back, headings (word's own, so they show up in the navigation pane), bulleted lists with hanging indents, and tables of contents with dot leaders and right-aligned page numbers. indents snap to each other, so what was crooked in the photo comes out straight. one page per photo.
- garbage tesseract reads from dot leaders is thrown away; every real word stays. on the book photos that started this, 99.8% of the recognized words made it into the document, and what didn't was leader soup.
- a docx needs ocr, so `--no-ocr` refuses it.
- the `-o` placeholder is now `FILE`, since it isn't always a pdf.
- ocr on big photos got better. tesseract stumbles on letters 40 px tall, so large text is now shrunk to about 15 px before reading (small text is still enlarged as before), and dot leaders are erased from the copy it reads, even when a soft photo melted the dots together. on 12 mp photos of a table of contents, the titles went from garbage to readable and most page numbers came back.
- fixed: the small-text warning counted the dots of a table of contents as letters and called 45 px text 7 px, with a blur warning on top.
- heic from newer iphones works: when the `pillow-heif` python package is installed it decodes them, since ubuntu 22.04's heif-convert refuses them with `Too many auxiliary image references`. without it, that error now says what to install.

## 1.7.0

- photos that will cost words now say so: letters only a few pixels tall (with the megapixels, and a hint that messaging apps shrink photos) and blur each get a warning, and a count at the end. the right-click notification repeats it. thresholds come from real phone photos, not vibes.
- `--split` cuts open-book spreads into two pages at the gutter. it looks for the binding's shadow, so a table of contents with a quiet column stays whole, and so does anything else without a fold, with a warning.
- `--debug-dir` saves both halves of a split spread.

## 1.6.0

- `man paper-exorcist`, in english and in turkish. every option, every exit code, and advice for photos that came out cursed.
- tab completion: options, `--mode scan`-style choices, installed ocr languages (`tur+e<Tab>`), and only the files it can eat.
- bilingual: english by default, turkish when the locale is turkish (`PAPER_EXORCIST_LANG` decides otherwise). argparse learned some turkish too, and so did the right-click menu.
- `--help` got examples, exit codes and a pointer to the man page.
- `make install` brings the man pages and completion along; `make uninstall` takes them back.

## 1.5.3

- fixed: a light wooden desk got the same treatment the purple one did in 1.5.2: mistaken for more paper, swallowed, bent. wood is too polite to count as "strongly colored", so the rim is now compared with the page's own color instead of a fixed idea of vivid. paper under a warm lamp still counts as paper.
- on the retaken book photos that brought the worst page from 70% of the words back to 86%, as good as cropping it by hand.

## 1.5.2

- fixed: a desk glowing under an led strip, brighter than the paper itself, was mistaken for more paper. the crop swallowed it, the warp bent the lines and ocr read about half the words. paper is boring and grey; anything with a colored rim is now refused as paper and the full photo is kept.
- on a real book photo that brought ocr from 41% of the words back to 82%.

## 1.5.1

- about 30% faster with ocr: tesseract now gets an uncompressed image instead of waiting for a png nobody keeps.
- pdfs are about 20% smaller: image streams are no longer translated into ascii85 for no reason.
- photos without transparency skip the transparency ritual.
- same text, same pixels. checked in every mode.

## 1.5.0

- right-click exorcism: `make install-nautilus` adds *Exorcise to PDF* and *Exorcise to PDF (scan)* to the Files scripts menu, with a progress bar and a notification at the end.
- closing that progress bar, or a plain `kill`, cleans up like Ctrl-C instead of leaving a half-born pdf behind.

## 1.4.2

- fixed: raw pixels of finished pages piled up in memory. a long zip no longer needs a bigger laptop.
- fewer finished pages wait in line during parallel runs.
- `--keep-going` now survives damaged zips and damaged zip members too. safety limits still stop the run.
- `--strict` and `--keep-going` can no longer be combined: one stops, the other doesn't. pick a personality.
- `.gitignore` now knows about heic and about phones that shout `IMG_0001.JPG`.

## 1.4.1

- `-o` is optional for a single input: `photo.jpg` becomes `photo.pdf` right here.
- fixed: fat/exfat usb sticks have no hard links, so the finished pdf died on the doorstep.
- a missing `osd` language pack now tells you what to install.

## 1.4.0

- heic/heif photos work through `heif-convert`; iphone depth maps are politely ignored.
- `--rotate auto` asks tesseract which way is up.
- `--debug-dir` shows where the corners were found and suggests a `--crop`.
- pages are processed in parallel (`--jobs`, default: cores, at most 4). roughly 3x faster on big zips.
- `--keep-going` skips broken pages and exits with 2 instead of abandoning everyone.
- progress counter: `[17/40]`, so silence no longer looks like death.
- fixed: the pdf was born readable only by its owner (`0600`). it now follows your umask.
- tests, ci, `make install`, a license.

## 1.3.1

- ocr cleans shadows in its own working copy and keeps sentences in reading order.

## 1.0.0

- summoned.
