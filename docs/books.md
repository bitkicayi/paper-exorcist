# Whole books and proofreading

- [Reading a book](#reading-a-book)
- [Adding, replacing and removing pages](#adding-replacing-and-removing-pages)
- [The check page](#the-check-page)
- [What the marks mean](#what-the-marks-mean)
- [Where corrections go](#where-corrections-go)

## Reading a book

Reading takes time: on a four-core laptop, 14 pages took two and a half minutes, and 44 pages full of formulas and tables took fourteen. Most of that goes into formulas: on eight pages with many of them it was about 60% of the work, so `--no-formulas` helps if your book has none. With `--book`, every page is stored in a folder as soon as it has been read, so nothing is read twice.

```bash
# The first run
paper-exorcist --book math -o math.docx ./photos

# Later: continues an interrupted run, or reads only the new photos
paper-exorcist --book math -f -o math.docx ./photos

# Without photos: another format, made from the same book
paper-exorcist --book math -o math.pdf
```

The folder `math/` needs about 2 MB per page. Page images are stored at up to 4000 pixels, about 340 dpi on A4. Once the pages are stored, 600 of them become a `.docx` in eight seconds and a PDF in a minute and a half.

`-f` replaces the output file. If you have edited the document in Word, save it under another name first.

## Adding, replacing and removing pages

- **Recognizing photos.** A photo is recognized by its content. You can rename or move the photo folder without anything being read again.
- **Adding.** A new photo is placed after the one it follows in its folder. Photos from another folder go to the end.
- **Replacing.** A better photo with the same file name replaces the page.
- **Removing.** If you delete a photo and give the folder again, its page is left out of the document. It stays in the book in case you want it back.
- **Reading again.** A page keeps the options and the mistakes of the version that read it. After an update, add `--reread` and give the photos to read them again. Your corrections are kept. This also works for one photo:

```bash
paper-exorcist --book math --reread --crop 120,80,1000,1400 -f -o math.docx IMG_7.HEIC
```

## The check page

```bash
paper-exorcist --book math --check
```

This opens the book in your browser, with the photo on the left and the text on the right. The page is served by your own computer and can only be opened from it. Press `Ctrl+C` in the terminal when you are done.

| To do this | Do that |
| :--- | :--- |
| Go to the next doubtful place | Press `N` |
| See the most doubtful pages first, or the pages in order | Press `S` or click **Most doubtful first** |
| Call a page done and go to the next one | Press `D` or click **Done with this page** |
| Correct a paragraph, heading, formula or table cell | Click it |
| Confirm that a marked place is right | Click **Right as it is** |
| Save or cancel | `Ctrl+Enter` or `Esc` |
| Split a paragraph | Start a new line in it |
| Remove a paragraph | Save it empty |
| Join a paragraph to the one before it | Click it, then use the button |
| Move a paragraph, table or picture | Drag the handle on its left, or select the handle and use the arrow keys |
| Add or remove a row or column of a table | Click a cell, then use the buttons below the text |
| Fill an empty cell | Click it |
| Remove a picture | Use the button below it |
| Leave out a page | Use the button at the top |

Inside a text box, `$x^2$` is a formula, `**bold**` and `*italic*` set the style, and `## ` at the beginning of a line makes a heading.

Everything can be undone. For tables, the last added or removed row or column is undone first.

If you correct a word that no dictionary knows, the page lists the other places in the book with the same word and offers to correct them all. It never does so for words that exist.

**Where to look first.** The order goes by yellow places for the length of the page, and a blurry photo or tiny letters count too. On the eleven measured pages of one book, the two pages with the most missing words came first and the page without a mistake last. On eight pages of two other books the order said little, because the words missing there had left no yellow behind. So a page at the end of the list is not proven right.

A page you are done with goes to the end of that order, `N` skips it, and its yellow places no longer count. The book remembers it until the page is read again.

**Poor photos.** If a photo was blurry or its letters small, a note above the text says how to take a better one. Give the new photo the same file name and it replaces the page. Pages read with 1.9.0 or earlier have no such note until they are read again.

**Limits.** Things can only be moved within their page. Cells cannot be merged or split. The page has only been tested in Brave, and its equations need a browser from 2023 or later.

## What the marks mean

Places are marked yellow when OCR was unsure, when a word is not in the dictionary, or when a bracket or quotation mark has no partner. A mark stays, also in the text box while you edit, until you correct that word. **Right as it is** removes all marks of the paragraph, and so does saving it without a change.

Not every mistake is marked, and not everything marked is a mistake. In particular, a wrong word that exists, such as "form" instead of "from", is not noticed. Read important pages in full.

For Turkish words that differ only in their dots and tails, such as `tip` and `tıp`, the program counts these marks in the photo. If they speak for the other word, a button offers it. On 14 real pages this never questioned a correct word. Out of 243 words that were misspelled on purpose, it found 190 and never suggested a third word. It needs `hunspell-tr` and does not work where the print is too faint.

## Where corrections go

Corrections are saved immediately, in the book folder. They appear in every `.docx`, `.md` and `.tex` file made from the book afterwards. A PDF shows the photo itself, so there the corrections go into the hidden text that you search and copy.

After a new reading or a better photo, a correction is applied again if its paragraph still reads much the same. If it no longer finds its place, the log says so.
