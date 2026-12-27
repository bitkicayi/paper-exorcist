# Word, Markdown and LaTeX documents

- [What you get](#what-you-get)
- [Text and headings](#text-and-headings)
- [Formulas](#formulas)
- [Pictures](#pictures)
- [Two columns and exam questions](#two-columns-and-exam-questions)
- [Tables](#tables)
- [Program code](#program-code)
- [Footnotes](#footnotes)
- [Markdown and LaTeX](#markdown-and-latex)
- [What is not carried over](#what-is-not-carried-over)

## What you get

If the `-o` name ends in `.docx`, `.md` or `.tex`, you get the text of the photos as an editable document instead of a PDF of the pages. This needs OCR, so it cannot be combined with `--no-ocr`.

The document is only as good as the OCR behind it. See [Accuracy](accuracy.md) for measured results, and use the [check page](books.md#the-check-page) to correct it next to the photos.

## Text and headings

- **Paragraphs.** Wrapped lines are joined into paragraphs, and words divided at the end of a line or page are put back together. Justified text stays justified.
- **Headings.** Larger letters with space around them, a line that sticks out to the left, or a short line entirely in bold become Word headings and appear in the navigation pane.
- **Bold and italic.** Both are measured in the photo. Words of one or two letters are too short to measure and follow their neighbors.
- **Colors.** Colored text gets the nearest of eight colors. Only blue has been tested on real photos. `--no-colors` makes all text black.
- **Lists.** Bulleted lists are kept, with a hanging indent.
- **Headers and footers.** Running heads and page numbers move into Word's header and footer. The pages of a book compare their running heads word by word, so a head that is misread on one page is mended from the others.
- **Printed tables of contents.** They keep their dot leaders and right-aligned page numbers.
- **Pages.** Each photo starts a new page. If the text is a few lines too long, line spacing and then letter size are reduced slightly. The estimate was checked in LibreOffice; Word may differ by a line or two.

`--contents` adds a clickable table of contents, made from the headings, at the beginning of the document. It has no page numbers. In a PDF, headings always become bookmarks.

## Formulas

```bash
make install-formulas
```

After this optional download of about 250 MB, formulas in a `.docx` become Word equations that you can click and edit: fractions, sums, roots, matrices and quantifiers, within a sentence or on a line of their own. In `.md` and `.tex` files they are written as LaTeX. Everything runs on your computer and takes about half a second per formula.

Formulas the program is unsure about are marked yellow. It can also be wrong without noticing, so compare formulas with the photo. `--no-formulas` turns this feature off.

Fractions, sets, quantifiers, probabilities, sums and products have been tested on real photos. Matrices have only been tested on a synthetic photo. On synthetic photos, floor brackets (`⌊x⌋`) and large union signs were read incorrectly.

**License note.** The two neural networks come from [Pix2Text](https://github.com/breezedeus/Pix2Text). They are downloaded during installation and are not part of this repository. Both model pages state the MIT license, but the file of the formula finder itself states AGPL-3.0. Keep this in mind if you want to redistribute it. The files are in `~/.local/share/paper-exorcist/formulas`, and `make uninstall` removes them.

## Pictures

Drawings, plots and photographs are cut out and placed between the same paragraphs as on the page. Labels inside a drawing stay part of the picture; the caption below it becomes text. Everything between the text and a caption such as "Şekil 8.4" or "Figure 3" is kept as one picture, even if it consists of several drawings or contains a small table. Karnaugh maps and boxes connected by arrows are also kept as pictures. Definitions in a frame are treated as text.

Hands, the desk and the edge of the neighboring page are recognized and left out in most cases.

Known limits:

- A figure that is cut off by the edge of the photo may be mistaken for a finger and left out.
- Word shows text and pictures one after the other, not side by side. Of what stands side by side on the page, the left side comes first. If nothing separates the two sides clearly, the order can be wrong.

`--no-figures` leaves out all pictures.

## Two columns and exam questions

If a solid or dashed line separates two columns of text, the left column is read to its end before the right one. Columns without such a line are not recognized.

Blanks to fill in are kept as `———`, and so are the slashes in answers such as "has lost / loses". Both are found by their shape, and only on pages that have at least three of them.

The numbers of the questions are read a second time by themselves, because they are often printed in a pale color. The program finds them to the left of the answers `A)` to `E)`, so this works only on pages with such answers in two columns.

## Tables

Tables with ruled lines become Word tables with the same columns, borders, merged cells and alignment. Every cell is read a second time by itself, which makes numbers more reliable. Zeros and ones in truth tables are recognized by their shape. Check the numbers anyway, because a wrong digit is hard to notice.

Tables without vertical lines are recognized if the gaps between the columns run through every row. They need at least three columns, or two columns with bold headings. This has been tested on only a few tables from real books.

## Program code

Listings printed in a typewriter font, where every letter is equally wide, are kept as code: line by line, with their indentation, in Courier New inside a frame. In Markdown they become a fenced block, in LaTeX a `verbatim` environment. If the lines are numbered, a badly read number is corrected from its neighbors.

- A listing needs at least five lines, or it is treated as normal text.
- Code printed in a font with letters of different widths is not recognized as code.
- On the check page, a listing is corrected as one piece.
- This has been developed with VHDL from one book. Other programming languages have not been tried.
- Compare code with the photo before you run it. One wrong character is enough to break it.

## Footnotes

Small raised numbers or stars in the text become real footnotes, with the note they belong to at the foot of the page. In Markdown they are `[^14]`, in LaTeX `\footnote`.

- A page has footnotes when there is a thin rule in its lower part, smaller print below it, and a sign in front of a note that also stands raised in the text. Otherwise nothing is changed.
- The number or star has to stand out to the left of its note. Notes that begin with a raised number inside the first line are not recognized yet and stay normal paragraphs.
- If the numbers in your photos run on without a gap, Word counts them itself, starting with the first one. Otherwise, and for stars, the sign printed in the book is kept.
- A note whose sign was not found in the text stays a paragraph at the end of the page.
- A note that continues on the next page is not joined.
- This has been developed with one book, on 13 pages with notes.

## Markdown and LaTeX

```bash
paper-exorcist -o notes.md photos.zip
paper-exorcist -o notes.tex photos.zip
```

Both contain the same paragraphs, headings, lists, tables and formulas as the Word document. Pictures are saved in a folder beside the file, such as `notes-images/`. Both formats also work with `--book`, including your corrections.

The `.tex` file has its own preamble and uses only common packages. It has never been compiled by the author; if it causes errors, please open an issue. Markdown files contain no colors.

## What is not carried over

Fonts and letter sizes are not kept, except that headings are larger. The `.docx` files are checked in LibreOffice. An earlier version was also opened in Microsoft Word and Google Docs, where the result was good but not perfect.
