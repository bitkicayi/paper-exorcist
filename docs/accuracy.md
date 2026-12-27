# Accuracy

The program makes mistakes. This page shows how many were found in real books, and what kind.

## First contact with an unknown book

The measurements use phone photos of six books, five in Turkish and one in English, taken by hand. The result was compared with text typed from the pages.

- **Book 1**, discrete mathematics, is the book the program was developed with.
- **Book 2**, Boolean algebra, was new to the program: 44 pages with truth tables, Karnaugh maps and circuits.
- **Book 3**, deep learning, was also new: 19 pages with diagrams, and with print showing through from the back of the paper.
- **Book 4**, digital design with FPGAs, was new as well: 11 pages with VHDL program code, circuits and screenshots.
- **Book 5**, the *Meditations* of Marcus Aurelius, was new too: 19 pages of prose with footnotes, photographed with an iPhone on a shaggy carpet.
- **Book 6**, an English exam book, was new as well: 12 pages with two columns of questions, blanks to fill in, and print showing through from the back.

For books 2, 3, 5 and 6, four pages each were chosen for measuring before anyone looked at the result. Of book 4, all 11 pages were measured. It has almost no formulas, so it is not in the table: **77.7% of its words were found at first contact**. Program code was the main reason, because the program did not know it yet.

Of book 5, **not a single page was read at first contact**: the program refused the photos, because an iPhone stores a second picture inside its JPEG files. With only that fixed, 98.6% of the words were found, more than in any other new book. Plain prose is the easiest case. The footnotes were the hard part: 2 of the 15 raised numbers and stars on the measured pages were right, and one page with a printed ornament was turned into program code.

Of book 6, **81.6% of the words were found at first contact, and none of the 20 questions on the measured pages was completely right**. The program read straight across both columns, lost 32 of the 35 blanks and took slashes for formulas.

| | Book 1 (used for development) | Book 2 (first contact) | Book 3 (first contact) |
| :--- | :--- | :--- | :--- |
| Formulas exactly right | 130 of 131 | 32 of 42 | 39 of 49 |
| Words found in the document | 98.6% | 96.8% | 97.4% |
| Pages that looked fine at a glance | not counted | about 29 of 44 | about 8 of 19 |

**Expect results like those of books 2 and 3**, or worse if your book contains something the program has not seen, as books 4 and 6 did. Typical problems were fingers read as formulas, diagrams turned into tables, and missing letters near the binding.

## After the corrections

Most of these problems have been fixed since. The table shows the same pages with the current version. Because the fixes were made with these pages in view, the numbers say little about the next book.

| | Book 2 | Book 3 | Book 4 | Book 5 | Book 6 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Formulas exactly right | 38 of 42 | 44 of 49 | not counted | has none | has none |
| Raised footnote signs right | has none | has none | has none | 15 of 15 | has none |
| Words found in the document | 98.0% | 99.1% | 97.7% | 99.1% | 98.5% |

All six books were read again from the original photos on 27 December 2026, after the work on book 6. Books 1, 3 and 4 gave the same words on the measured pages as before it, and books 2 and 5 two more each, because words that had run together were parted.

Of the 20 questions on the measured pages of book 6, 19 are now completely right, with all their answers, and all 35 blanks are there. The other eight pages were not typed out, only looked through. Their questions and answers came out in the right order, with all blanks and slashes, but some answers contain a misread word. All 60 question numbers in the whole book are right. At first four of them were lost and one was wrong; this was corrected with these same pages in view, so another book may do worse.

The 39 numbered footnotes of book 5 are all linked to the right place in the text.

In the 17 truth tables of book 2, all zeros and ones that list the cases are right. In two places where the book itself has a misprint, an empty box instead of a digit, the program wrote 0.

Book 4 has 129 lines of program code on the measured pages. 100 of them are exactly as printed, including the spaces, and another 21 differ only in their spaces. A comparison of three listings side by side, printed as a table without rules, is not counted; it is kept as one piece of code. All eleven figures are kept as pictures.

## Known mistakes

- Letters that Turkish does not use are misread in names: `Quintus` became `Ouintus`, and `Aquileia` became `Aguileia`.
- A page number close to the footnotes is sometimes lost or stays in the text. This happened on several pages of book 5.
- `[7]` can still become `(71`, when a bracket touches its number. This happened twice in 17 numbers.
- Program code: an `if` was read as `Gf`, and `uyg83` as `uygs3`. An underscore in normal text gets lost: `ara_reg` became `ara reg`.
- A small drawing can be lost when it is read as a word. In book 2, this happened to one logic gate.
- Running heads are mended by comparing pages with each other. A misread head stays as it is when there is only one page with it. A logo beside it becomes the word most pages take it for, so it can still be a wrong one. The check page, and the hidden text of a PDF, show each head as it was read on its own page.
- Words at the edge of a page that bends into the binding are the first to be misread.
- Text that wraps closely around a picture can end up in the wrong order.
- Small indices in table cells are misread: `m₅` becomes `ms`, and `m₆` becomes `M6`.
- Circled numbers become `©` or a dot.
- Equations of several lines, aligned at the equals sign, show a red `¿` in LibreOffice. They have not been checked in Word.
- Bold single letters can come out in lower case, for example `v` instead of `V`.
- Punctuation in equation numbers can get lost: `(9.8)` became `(98)`.
- On strongly curved pages, a paragraph can be split in two, and a drawing can lose the letters at its edge.
- Bold text, headings and paragraphs are recognized by sizes and gaps, so a heading that looks like normal text becomes normal text.

- White letters on a colored bar are lost, such as the title of a chapter in book 6. A title in fancy letters is kept as a picture.
- Print shining through from the back of the sheet can add a short false formula or a stray sign.

## Not tested

- Languages other than Turkish and English
- Columns without a line between them, as in most articles, and receipts longer than a page
- Right-to-left and vertical scripts
- Handwriting, which is not expected to work

## Before you use the result

Even if 99.4% of the letters are right, a full page still contains about fifteen wrong ones. Proofread anything you hand in, and compare numbers and formulas with the photo. Also check that the last line of each page is there: an earlier version once cut it off. This has been fixed and is covered by a test.
