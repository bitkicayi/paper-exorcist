# Accuracy

The program makes mistakes. This page shows how many were found in real books, and what kind.

## First contact with an unknown book

The measurements use phone photos of three Turkish textbooks, taken by hand. The result was compared with text typed from the pages.

- **Book 1**, discrete mathematics, is the book the program was developed with.
- **Book 2**, Boolean algebra, was new to the program: 44 pages with truth tables, Karnaugh maps and circuits.
- **Book 3**, deep learning, was also new: 19 pages with diagrams, and with print showing through from the back of the paper.

For books 2 and 3, four pages each were chosen for measuring before anyone looked at the result.

| | Book 1 (used for development) | Book 2 (first contact) | Book 3 (first contact) |
| :--- | :--- | :--- | :--- |
| Formulas exactly right | 130 of 131 | 32 of 42 | 39 of 49 |
| Words found in the document | 98.6% | 96.8% | 97.4% |
| Pages that looked fine at a glance | not counted | about 29 of 44 | about 8 of 19 |

**Expect results like those of books 2 and 3.** Typical problems were fingers read as formulas, diagrams turned into tables, and missing letters near the binding.

## After the corrections

Most of these problems have been fixed since. The table shows the same pages with the current version. Because the fixes were made with these pages in view, the numbers say little about the next book.

| | Book 2 | Book 3 |
| :--- | :--- | :--- |
| Formulas exactly right | 37 of 42 | 43 of 49 |
| Words found in the document | 97.8% | 99.3% |

In the 17 truth tables of book 2, all zeros and ones that list the cases are right. In two places where the book itself has a misprint, an empty box instead of a digit, the program wrote 0.

## Known mistakes

- Text that wraps closely around a picture can end up in the wrong order.
- Small indices in table cells are misread: `m₅` becomes `ms`, and `m₆` becomes `M6`.
- Circled numbers become `©` or a dot.
- Equations of several lines, aligned at the equals sign, show a red `¿` in LibreOffice. They have not been checked in Word.
- Bold single letters can come out in lower case, for example `v` instead of `V`.
- Punctuation in equation numbers can get lost: `(9.8)` became `(98)`.
- On strongly curved pages, a paragraph can be split in two, and a drawing can lose the letters at its edge.
- Bold text, headings and paragraphs are recognized by sizes and gaps, so a heading that looks like normal text becomes normal text.

## Not tested

- Languages other than Turkish and English
- Two-column articles, exam sheets, and receipts longer than a page
- Right-to-left and vertical scripts
- Handwriting, which is not expected to work

## Before you use the result

Even if 99.4% of the letters are right, a full page still contains about fifteen wrong ones. Proofread anything you hand in, and compare numbers and formulas with the photo. Also check that the last line of each page is there: an earlier version once cut it off. This has been fixed and is covered by a test.
