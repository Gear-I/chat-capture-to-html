<p align="center"><img src="assets/logo.svg" width="128" height="128" alt="chat-capture-to-html logo: two overlapping screenshots with chat bubbles and a verified hash badge"></p>

# chat-capture-to-html

Turns a UFADE Chat capture folder into a readable chat HTML report. OCRs each screenshot, merges overlapping shots, works out the sender from bubble side and colour, and links every message back to its source screenshot and SHA-256 hash.

## What it does

1. **Reads the capture.** UFADE stores each chat as `screenshots/<app>/<chat>/<chat>_MM_DD_YYYY_HH_MM_SS[_n].png`, with a `.txt` file next to each PNG holding its SHA-256. Newer UFADE versions also write a `<name>.case.json` next to each PNG, and ALEX (UFADE's Android counterpart) writes only that; the tool reads it for the hash, the device and the capture details (see below). You can point the tool at one chat folder, or at `screenshots/` to process every chat in it.
2. **Checks every hash.** It recomputes the SHA-256 of each PNG and compares it with the `.case.json` and/or `.txt` file; when both exist, they must agree. Each shot is marked verified, Hash Mismatch, no hash file or hash file unreadable. It also lists hash files that have no PNG.
3. **Lines up the overlapping shots.** On an iPad, where the conversation list stays beside the chat, it first finds the chat pane (the columns that change from shot to shot) and works on that alone; sides are then judged within the chat, and the list is never read as messages. It compares where text and bubble edges sit, not colours, so iOS bubble shading and fixed wallpapers don't disturb it. Shots are first matched using the middle of the screen, which is always chat. Then the chat area is grown outwards over every row that moves with the scroll; the status bar, title and input bar stay put, even when they are translucent. A row counts as chat only if every part of it moves with the scroll unchanged, so on iOS 26, where the contact's name floats over the chat and the chat blurs as it slides under the title, those rows are left out of the chat area; rows at the top or bottom edge that disagree in most pairs of shots are cut as well. Photos and GIFs (large areas with grain or detail on a good part of them, unlike a smooth bubble) are not compared either, because a GIF shows a different frame in every shot; `--diagnose` says how many pictures it left out in each shot. Where two shots share little else than a still photo, they are compared again with the pictures included: the photo is the same in both and lines them up, while a GIF that changed still disagrees; `--diagnose` and the screenshot table then say “pictures compared too”. No bubbles are looked for inside a picture, so a flat patch of a GIF is not taken for a message; a real bubble sent right before or after a picture, which is surrounded by chat background, is kept and still compared. A message is in every screenshot whose chat area shows its place; one found in fewer of them (a GIF that was not recognised as a picture, an animated sticker, a typing indicator) stays in the report but is marked “seen in 1 of 3 screenshots that show this spot”, and the warnings say how many there are. A message taller than the screen is joined from the pieces each shot shows. If its top or bottom is in no screenshot (UFADE's scrolling can jump past the start of such a message; that edge reaches past the chat area in every shot that shows it, or runs into the title or input bar), it is marked “the top of this message is in no screenshot”, and the warnings and the console say how many there are. A shorter message that is cut off at the start or end of a run is not marked this way: the gap marker, or the start of the capture, already shows that the chat goes on beyond it. The report still shows pictures as they appear in the screenshots. A screenshot can catch bubbles that have not yet settled after the scroll, a few pixels from where they come to rest; a block of rows that matches once moved up to 10 pixels on its own still counts as matching, and `--diagnose` and the screenshot table say how far parts had to move. Text that really differs does not match at any such shift. This places every shot on one vertical axis, whether UFADE scrolled up or down. A match is refused if it is ambiguous, or if the screens only look alike (for example repeated automated messages). Where two shots can't be matched, the report shows a visible gap marker instead of guessing; `--diagnose` prints why.
4. **Finds the bubbles and the sender.** A bubble is a smooth area whose colour differs from the background. Right-hand bubbles are the device owner; left-hand bubbles are the other party; centred items are dates and system notices. Small text just above a left-hand bubble (group chats) is used as the sender's name. The report shows each bubble's colour and a colour legend, and warns if one colour appears on both sides.
5. **OCRs offline.** Tesseract, or RapidOCR as a fallback. Each bubble that appears in several shots is read once, from a verified shot where it is fully visible. A bubble taller than the screen is read from each part and joined. Apps that print a time inside the bubble (e.g. WhatsApp) get that time split into its own field.

   With `--no-ocr` nothing is read: each message is shown as it appears in its screenshot (see below), and Tesseract isn't needed.
6. **Writes the HTML.** Every message carries:
   - links to every screenshot it appears in; clicking one opens the shot with the bubble outlined;
   - the file name, SHA-256 and verification result of the shot its text was read from;
   - the OCR confidence.

   A coverage section sums up what the report covers: screenshots found, verified, used and skipped; messages and the lines between them; gaps where screenshots do not overlap; picture areas left out of lining up; and messages marked as seen in fewer screenshots than show their place, cut off, differing from their caption, or read with low OCR confidence. Each count links to the places it counts. It gives no share of the whole chat, since what was never captured cannot be counted.

   The header records the OCR setup, so the text can be reproduced: the OCR program and its version, the languages in the order used, the settings, and every language or model file it read with, each with its path, size and SHA-256 (hashed from the bytes on disk at the start of the run). A file that cannot be found is listed as not hashed.
   It also records the software it was made with: the Python version and system, the versions of NumPy, Pillow and OpenCV (and of RapidOCR and ONNX Runtime when RapidOCR read the text, and CustomTkinter when the dark window ran it), and the exact code of this tool: when it runs from a git checkout, the commit and whether the checkout had local changes; when it runs from an installed package, that it did, with its version (no commit can be recorded then).

   At the end is a table of all screenshots with their computed and recorded hashes. Screenshots are linked, not copied or embedded, so the report never holds an altered copy of the evidence.

The report is never written into a capture folder: an `-o` inside one, or running from inside one without `-o`, stops with a message before anything is written. A hash match shows that a screenshot is unchanged since its hash was recorded; it does not by itself show that the screenshot is authentic or the chat complete, and the report says so. Each screenshot is read once and only the bytes that were hashed are analysed: a file that changed after hashing is skipped and reported.

The exit code is `2` when any hash fails, a hash file is orphaned, a chat folder mixes devices, or a screenshot is skipped (it cannot be read or decoded, has a different screen size, or changed after it was hashed), `3` when OCR cannot start (no engine, missing Tesseract language data, or languages the engine cannot read), and `0` otherwise.

## Install (Windows)

1. Python 3.10 or newer.
2. Tesseract (not needed with `--no-ocr`): install the [UB Mannheim build](https://github.com/UB-Mannheim/tesseract/releases/tag/v5.4.0.20240606) and tick **German** under *Additional language data*. The tool finds it in `C:\Program Files\Tesseract-OCR` by itself.
3. In this folder:

```bash
py -m pip install .
```

Optional fallback engine (no Tesseract needed; weaker on umlauts and short words):

```bash
py -m pip install .[rapidocr]
```

## Use

```bash
chat-capture-to-html "C:\ufade-test\screenshots" -o C:\ufade-reports
```

This writes one `<app>_<chat>.html` per chat folder, each with its evidence manifest `<app>_<chat>.manifest.json` (see below). For a single chat you can name the file:

```bash
chat-capture-to-html "C:\ufade-test\screenshots\WhatsApp\Anna" -o C:\ufade-reports\anna.html --me "Owner name" --them "Anna"
```

Keep the report outside the capture folder, so the evidence folder holds only what UFADE wrote. The links stay relative as long as the report and the captures are on the same drive.

| Option | |
|---|---|
| `--me`, `--them` | Labels for right-hand and left-hand bubbles (default: `Device owner` and the chat folder name) |
| `--ocr auto\|tesseract\|rapidocr` | OCR engine (default `auto`: Tesseract if installed, RapidOCR only when Tesseract is not installed; the console and the report then say so) |
| `--no-ocr` | Read no text. Each message, and each date or name line between bubbles, is shown as it appears in its screenshot: the original PNG, linked and displayed through a window around the bubble, so no image is cut out or saved. Order, sender side, merging and hashes work as with OCR. The text is then not searchable, and sender names in group chats and in-bubble times are not split out (they stay visible in the bubble) |
| `--lang deu+eng` | Tesseract languages (default: `deu+eng` where installed; without German data only English is read, and the report says so). Missing language data stops the run instead of switching engine. RapidOCR accepts only `eng` and `chi_sim` |
| `--tesseract PATH` | Path to `tesseract.exe` if it is somewhere unusual |
| `--top N`, `--bottom N` | Pixels of fixed header/footer to ignore, if detection gets them wrong |
| `--left N`, `--right N` | Pixels on the left/right that are not the chat (for example the iPad conversation list), if detection gets them wrong. Read the divider's position in an image viewer that shows pixel coordinates |
| `--verified-only` | Leave out screenshots whose hash does not verify (they are still listed) |
| `--export-json` | Also write every message to `<report>.messages.json`: ID, side, text as read, OCR confidence, the screenshots it is in with their SHA-256 and the message's box, the one its text was read from, its marks and captions. See *Message IDs and export* |
| `--export-csv` | Also write the same, one row per message, to `<report>.messages.csv` (UTF-8, readable by Excel), for timeline tools |
| `--diagnose` | Print screen size, the chat area found and how each screenshot was lined up, in numbers only (no message text), so the output can be shared when something looks wrong |

## The window

For a window instead of the command line:

```bash
chat-capture-to-html-gui
```

or `py -m chat_capture_to_html.gui` on Windows, `python3 -m chat_capture_to_html.gui` elsewhere. Choose the capture folder and a reports folder, tick the options you want, and press **Run**:

- **No OCR**, **Only use screenshots whose hash verifies** and **Diagnose** are the `--no-ocr`, `--verified-only` and `--diagnose` options. The two sender labels are `--me` and `--them`. **OCR languages** is `--lang`: Tesseract language codes joined by `+`, such as `eng` or `deu+eng`; left empty, German and English are used where installed. It is ignored with No OCR. Below the field the window names the languages Tesseract has installed.
- The tool's output appears in the log as it runs. Afterwards the window says in plain words whether every hash matched, and **Open report** opens the report in your browser.
- It refuses a reports folder inside the capture folder, so the evidence folder stays as UFADE wrote it.
- The title bar shows the version, so you can tell which build ran.

It uses Tkinter, which comes with Python on Windows and macOS. On Linux, install it first, for example `sudo apt install python3-tk`.

With CustomTkinter installed, the window is dark, with a side panel, and goes one step at a time; its look follows UFADE's.

```bash
py -m pip install .[gui]
```

- **Step 1:** choose the capture folder and the reports folder.
- **Step 2:** set the same options as above, with **Back** to change the folders. The OCR languages are ticks for every language Tesseract has installed, by name, with German and English ticked by default; the field below holds the chosen codes in their order (the first is preferred where they disagree), and typing there moves the ticks. Nothing is downloaded: to add a language, install its Tesseract language data. Without Tesseract the window says so.
- **Step 3:** the run, with its log, the result and the buttons to open the report.
- **The side panel:** shows what the chosen capture holds: the chats, how many screenshots there are and how many verify, the device from the `.case.json` files, and how many screenshots carry an accessibility caption. It only reads the files; it hashes every screenshot, so it takes a moment on a large capture.
- **Without CustomTkinter:** the plain window above opens. The report is the same either way.

CustomTkinter is an optional extra so the command line keeps its three dependencies.

## Use on Linux or macOS

`scripts/run.sh` does the setup for you. It keeps its own Python environment in `.venv` inside this folder, installs the tool there, reinstalls it whenever the code changes, and checks that the version that runs is the one in this folder. Everything after its own options goes to the tool unchanged:

```bash
scripts/run.sh ~/captures/screenshots -o ~/reports --no-ocr --diagnose
```

| Option | |
|---|---|
| `--update` | `git pull` before running |
| `--open` | Open the report when done (when `-o` names one `.html` file, or a folder that receives exactly one new report) |
| `--python PY` | Python to build the environment with (default `python3`, 3.10 or later) |
| `--no-venv` | Use that Python directly instead of `.venv`; it must already have the dependencies |

It passes on the tool's exit code (`0`, `2` for a hash problem or a skipped screenshot, `3` when OCR cannot start), so it can be used in other scripts. For OCR, install Tesseract with your package manager first, for example `sudo apt install tesseract-ocr tesseract-ocr-deu` or `brew install tesseract tesseract-lang`, or use `--no-ocr`.

## Device information (`.case.json` files)

UFADE (from the version after 1.0.5) and ALEX write a `<name>.case.json` next to each screenshot: a CASE/UCO record (JSON-LD) of the acquisition. The tool reads from it:

- the screenshot's SHA-256, from the file record whose name matches the PNG;
- when the record was written (UTC), used as the capture time, and when the capture started;
- the tool and version, the extraction method and, for Chat capture, the app and chat names entered and the direction (up or down);
- the device: manufacturer, model, serial number, operating system and version, and the device ID the tool derives from the UDID (UFADE) or serial number (ALEX).
- in newer UFADE versions, the *accessibility caption of the focused element*: how iOS describes the element UFADE moved the focus to before the screenshot (usually a message: who it is from, its text, and extras such as the time or a reaction), in the device's language. The first screenshot has none.

When a capture has these files:

- Each report shows the device and how it was recorded. The screenshot table says which file each hash was checked against.
- A chat folder whose screenshots name different devices, or where some name none, gets a warning, and the exit code is `2`.
- The screenshot table shows each screenshot's accessibility caption exactly as UFADE wrote it, as a reading aid next to the screenshot. It is not read from the screenshot and is not evidence; the screenshot is. A caption that points to another file record than its screenshot is not shown; it is named in the table and the warnings, and printed by the tool.
- With OCR on, a caption that holds the text of one message in its screenshot is also shown with that message, and the table says which message. The match compares words (the message's OCR text must be nearly all in the caption, and make up a fair part of it), because UFADE does not record where the focused element is. A caption of something else, such as a button, or one that fits two messages equally well, stays with its screenshot only. With `--no-ocr` captions are not matched to messages.
- The OCR text of a matched message is then compared with its caption, leaving out spacing, emoji and the caption's other parts (who it is from, the time); curly and straight quotes and apostrophes count as the same, since iOS writes the curly ones and OCR reads straight ones. A difference is shown with the message ("differs from this caption in 2 characters: check the message against the screenshot") and counted in the warnings and on the console; the OCR text is never replaced. Agreement does not by itself show the text is right: both can share a mistake, and the screenshot remains the evidence.
- A `.case.json` that describes another file, isn't valid JSON, or holds no SHA-256 is reported as unreadable; a `.case.json` with no PNG is listed with the other orphaned hash files.
- The capture time comes from the record (UTC), not from the file names (the device's local time, with no time zone).
- When several chats are processed in one run, `index.html` in the reports folder lists them grouped by device ID, with links to each report.

Captures with only `.txt` files work as before.

## The capture run

When a capture has `.case.json` files, the report's *Capture run* section checks the records against each other, against the file names and against the way the screenshots line up. It lists:

- two consecutive screenshots that the record times and the file names put in different orders;
- screenshots with the same record time. Records written to the second, whose file names give the same second and number them (`_1`, `_2`, as UFADE does), are noted but not counted: the file names set their order;
- a pause between two consecutive record times longer than 30 seconds and longer than 10 times the run's median interval, with its length;
- `.case.json` files that record different capture directions;
- screenshots that line up against the recorded direction: with `up` (towards older messages) each screenshot should sit above the one before it in the chat, with `down` below it. When most of them line up the other way, that is one finding;
- a screenshot whose file-name time (the device's local time) minus its record time (UTC) differs by more than 2 seconds from the others'. A constant difference is just the time zone and is shown, not flagged.

Each finding names its screenshots, linked to their rows in the screenshot table, and the number of findings is in the warnings and printed by the tool. The manifest holds the same results (`capture_run`). The check only reports: it never reorders, drops or changes a screenshot. A time jump is a reason to look at those screenshots, not proof that anything is missing: the device may have been slow, or the examiner paused the run.

A capture with only `.txt` files (UFADE before 1.0.6) has no record times; the section then says that the check needs the `.case.json` files.

## Message IDs and export

Each message, and each line between messages (dates, notices), has an ID such as `M-3f9a12c4be07`, shown in the report next to its number. The number (#1, #2, …) is only its place in this report. The ID is worked out from the evidence: the SHA-256 of the screenshot the text was read from (with `--no-ocr`, the one it is shown from) and the message's box in that screenshot. The same screenshots, run with the same settings, give the same IDs; a changed screenshot, or a setting that moves the boxes (such as `--top`), gives others. The export names what each ID was worked out from (`id_from`).

`--export-json` writes `<report>.messages.json`, `--export-csv` writes `<report>.messages.csv`, both next to the report. The report and the manifest name each export with its SHA-256. For each message:

| Field | |
|---|---|
| `number`, `id` | Its place in the report, and its ID |
| `kind` | `message`, or `line between messages` |
| `side` | `left`, `right` or `center`: where the app shows it, not who typed it. Who each side is, is for the examiner to decide |
| `name_read_from_screenshot` | In group chats, the sender name read above the bubble, as OCR read it |
| `text` | The text exactly as OCR read it, lines separated by line breaks; empty with `--no-ocr` |
| `time_read_from_bubble` | A time read inside the bubble, if any |
| `ocr_confidence`, `low_ocr_confidence` | As in the report (low is under 60%); empty with `--no-ocr` |
| `gap_before` | Whether screenshots do not overlap just before it, so messages may be missing there |
| `screenshots` | Every screenshot it is in: number, file, SHA-256, check result, its box (x0, y0, x1, y1 in pixels), whether the box is complete, and whether its text was read from that one |
| `text_read_from` | The screenshot its text was read from, with SHA-256 and check result |
| `id_from` | The screenshot and box its ID was worked out from |
| `marks` | Seen in fewer screenshots than show its place, cut off (`top`, `bottom`), differs from its caption, read at a smaller size (`read_at_smaller_size`, see Limits) |
| `captions` | UFADE accessibility captions matched to it, with the number of characters the OCR text differs by |

The CSV has the same per row. The `screenshots` cell lists each screenshot as `#3 <file> sha256=… check=… box=x0,y0,x1,y1 complete=yes text_read_from=no`, joined by `; `; `id_from_file`, `id_from_sha256` and `id_from_box` say what the ID was worked out from, and each caption carries the number of characters it differs by. The text is exported exactly as read, so a message that starts with `=`, `+`, `-` or `@` can be taken for a formula by a spreadsheet: open the CSV through *Data → From Text/CSV* with the columns set to text, or use the JSON. Like the report, the exports hold the messages' text: keep them with the case material.

## The evidence manifest

Every report gets a manifest next to it: `report.html` → `report.manifest.json`, in the reports folder and never in the capture folder. It is a machine-readable record of what the report was made from. The report's header names the manifest and gives its SHA-256, so a changed manifest can be noticed.

The manifest is UTF-8 JSON. Its format is versioned by `schema_version` (now `1.3`; 1.1 added `software`, 1.2 `exports`, 1.3 `capture_run`): within a major version, fields are only added, never renamed or removed.

| Field | |
|---|---|
| `schema_version` | Format version of the manifest |
| `tool` | `name` and `version` of chat-capture-to-html |
| `software` | `python` (version and system), `packages` (name → version, as in the report's Software list) and `source`: `kind` (`git checkout` or `installed package`), `version`, `commit` and `local_changes` (`true`, `false`, or `null` when unknown; both `null` for an installed package) |
| `generated_utc` | When the manifest was written (UTC) |
| `options` | The command-line arguments of the run, as given |
| `report` | File name of the report it belongs to |
| `capture` | The capture folder (full path), app and chat names, and the devices named in `.case.json` files (model, serial number, operating system) |
| `ocr` | `engine`, whether text was read (`text_read`), and `setup`: the same list as the report's OCR setup (program, version, languages, settings, each language file with its SHA-256) |
| `exports` | The message exports written in this run (`--export-json`, `--export-csv`): `file` and `sha256` |
| `screenshots` | One entry per screenshot, in report order (see below) |
| `hash_files_without_screenshot` | `.txt` and `.case.json` files with no PNG: `file` and `sha256` |
| `coverage` | The counts of the report's Coverage section; lists hold message or screenshot numbers. `low_ocr_confidence` is `null` with `--no-ocr` |
| `capture_run` | The capture-run check: `checked` (and `reason` when it could not run), `screenshots_with_record_time`, `first_record_utc`, `last_record_utc`, `median_interval_seconds`, `pause_threshold_seconds`, `direction`, `file_name_minus_record_seconds`, `findings` (`kind`, `screenshots` by number, `text`) and `notes` |
| `warnings` | The report's warnings, as text |

Each entry in `screenshots`:

| Field | |
|---|---|
| `number`, `file` | The screenshot's number in the report and its file name |
| `size_bytes` | Size of the PNG on disk |
| `computed_sha256` | SHA-256 of the PNG's bytes, computed in this run |
| `recorded_sha256` | The SHA-256 it was checked against |
| `hash_files` | The hash files found for it: `kind` (`.case.json` or `.txt`), `file`, and the `sha256` of that hash file itself |
| `check` | `ok`, `mismatch`, `missing` or `unreadable` |
| `note` | Why the check did not pass, if it didn't (for example the two hash files disagree) |
| `captured_utc`, `device_id` | From the `.case.json`, if there is one |
| `used`, `skip_reason` | Whether the screenshot was analysed, and if not, why (for example it could not be decoded, or `--verified-only` left it out) |
| `accessibility_caption` | Whether UFADE recorded a caption for it (the caption's text is in the report, not the manifest) |

The manifest holds no message text and no caption text, but it does hold file and folder names, which can include names of people. Treat it like the report.

## Limits

- With `--no-ocr` the report shows the screenshots themselves, so it can't be searched or copied as text.
- OCR text is a reading aid; the screenshot is the evidence. Emoji are not recognised, and `I` sometimes comes out as `|`. Low-confidence messages are highlighted.
- Languages tested: German, English, French, Spanish, Russian, Portuguese, Italian, Dutch, Ukrainian, Hebrew and Hindi, each on an invented chat in a clean font, read by Tesseract 5.3.4. The character error rate was under 1.5 % in each (none in the Portuguese, Italian and Dutch chats), emoji left aside, and nearly every accented, Cyrillic, Hebrew or Devanagari letter was kept (a Spanish name lost its accents; in Ukrainian a `3` can come out as the letter `З`). This shows the logic works on known input, not how well real chats are read. Other languages work once their Tesseract data is installed, but are untested.
- Arabic: Tesseract's Arabic data reads nothing from some rows of text at the size of iPhone screenshots. Every row of ink that nothing was read from, in a bubble or between bubbles, is therefore read again on its own, at full size and then at 1/2, 2/5 and 1/3 of its size until one gives text (in memory; the screenshot is not changed). Which size works differs between Tesseract versions. Text read at a smaller size is marked in the report ("read at a smaller size"), counted under Coverage and flagged in the export. On the synthetic Arabic chat, read with `--lang ara` (adding `eng` makes Tesseract read some Arabic words as Latin letters), 3.2 % of characters differ with Tesseract 5.3.4 and 5.5.0: the Arabic comma comes out as `,` or `.`, some final full stops are lost, and a few letters are wrong or missing (#82). Check Arabic text against the screenshots.
- Chinese, Japanese and Korean: Tesseract puts spaces between most characters, writes full-width punctuation as ASCII (`！` as `!`), and misreads 8–12 % of characters on the test chats, spaces left aside (#83).
- Right-to-left text (Arabic, Hebrew) is shown right to left in the report; the side a message is on, and so its sender, comes from the screenshot and does not change with the text direction. Reading them needs their Tesseract data. Hebrew and Arabic are tested on synthetic chats (see above); neither has been run on real captures.
- RapidOCR, the fallback engine, knows Chinese and English characters only: in German and other languages it loses letters such as ä, ö, ü, ß, é or ñ. Whenever it is used, the console and the report's warnings say so. Use Tesseract with the chat's language data for anything but English.
- Photos, stickers and voice messages are not bubbles of flat colour, so they are not listed as messages. They are still visible in the linked screenshots.
- A picture is recognised by having grain or detail on a good part of it (less than 78% of it smooth, where a bubble is 85% or more). A smoother picture (a cartoon with large flat areas, a plain-coloured sticker) is compared like a bubble; if it is a GIF that changes between shots, those shots may then show a gap.
- Alignment prefers a gap over a guess: a pair of shots that only look alike, or that match equally well in two places, is not merged, so a message can then appear twice on either side of the gap marker.
- On iOS 26 the strip just under the floating title is not read: messages there are blurred or partly covered. They are read from the next shot, where they sit further down; only in the oldest shot of a chat can a message at the very top be left out. It is still visible in the linked screenshot.
- A message taller than the screen can be captured only in part: UFADE's scrolling moves from message to message, and real scrolling inside a message needs iOS 27. Such a message is marked where its top or bottom is in no screenshot, and the part not captured cannot be recovered from these screenshots.
- Captures made with ALEX (Android) have not been tested. Their `.case.json` files are read and checked like UFADE's, but lining up the shots and finding bubbles were developed on iPhone and iPad screenshots only.
- Sender is decided by side; a bubble colour on both sides is flagged, not corrected.
- Detecting the header assumes at least two screenshots of the same size. Shots of a different size are skipped and reported.

## Tests

`tests/make_fixture.py` builds synthetic captures with no real messages: iMessage-style and WhatsApp-style, with a fixed wallpaper, a clock that changes between shots, and one deliberately wrong hash. The end-to-end tests compare the result with the known conversation.

```bash
py -m pip install .[test]
```

```bash
py -m pytest
```

The source package (`.tar.gz`) of a release holds the tests, `tests/make_fixture.py`, and the scripts and assets the tests read, so the same commands work in its unpacked folder. CI checks this on every change: it builds the source package, checks its contents with `scripts/check_sdist.py`, and runs the tests from it.

Real capture data stays out of the repository (`screenshots/` is git-ignored).

## Releases

Releases are built by GitHub Actions, not on anyone's computer, so the files come from one known commit. To make one:

1. Raise the version in `pyproject.toml` and `chat_capture_to_html/__init__.py`, and write the release notes in `docs/releases/<version>.md`, in a pull request.
2. Once it is merged, open *Actions → Release → Run workflow* on `main` and enter the version (or push a tag `v<version>`).
3. The workflow checks that the version and the notes match (`scripts/release_check.py`), builds the wheel and the source package, checks the source package, installs the wheel in a clean environment and runs it, writes `SHA256SUMS.txt`, and creates a **draft** release with the files, the notes and the checksums.
4. Read the draft on the Releases page and publish it.

To check a downloaded file, compare its SHA-256 with `SHA256SUMS.txt` (on Windows: `certutil -hashfile <file> SHA256`).

## Checking a corpus of real captures

The tests show the logic works on synthetic captures. To see what a change does on real captures, keep them together in a folder outside the repository (a *corpus*), and run `scripts/corpus_check.py` over it. Each capture is processed without OCR and summed up in numbers: shots, hash problems, runs of joined shots, gaps, messages, lines between them, pictures left out, the chat area, and where each shot was placed.

```bash
py scripts\corpus_check.py C:\ufade-test --save C:\ufade-reports\corpus-0.5.0.json
```

Later, after installing another version, compare with that run:

```bash
py scripts\corpus_check.py C:\ufade-test --baseline C:\ufade-reports\corpus-0.5.0.json
```

Every change is listed per capture, for example `runs 2 -> 1; gaps 1 -> 0`. Whether a change is an improvement is for you to judge from the screenshots.

What you have confirmed by looking at the screenshots can be written down and checked on every run with `--expected FILE`, a JSON file such as `{"3f9a0c1d2e4b": {"runs": 1, "messages": 53}}`. Any field from the results can be used.

- The capture folders are only read. `--save` refuses a file inside one.
- A `--baseline` or `--expected` file that is missing or not valid JSON stops the run with a one-line message naming the file and, for JSON, the line. A byte-order mark, as Notepad or PowerShell may write, is accepted.
- Captures are named by an ID made from their screenshots' SHA-256 values, never by chat or file names, so the output can be shared. `--show-paths` adds the folders, for your own use.
- The script uses only the tool's basic functions, so it also runs with older installed versions. To compare two versions, copy the script out of the repository first, then install each version and run the copy.
- The exit code is `1` when anything differs from the baseline or the expected values, and `0` otherwise.

When two shots are refused as "only looks alike", `scripts/pair_check.py CAPTURE A B SHIFT` shows, in numbers only, which rows and columns differ, whether each part matches when moved by a few pixels on its own, and how the large areas in both shots measure against the picture rules. Take A, B and SHIFT from the `--diagnose` line (`#B: ... best match ... at SHIFT px`).

UFADE can write the accessibility text of the element it focused before a screenshot (`uco-core:statement`, in the device's language) into the `.case.json`. `scripts/statement_check.py CAPTURE` shows where each file holds it, its length and how many comma-separated parts it has, without printing the text; `--show` prints the text too, for your own eyes only. The files are only read.

## Acknowledgements

This script utilizes the following projects:

- [UFADE](https://github.com/prosch88/UFADE) and [ALEX](https://github.com/prosch88/ALEX) by Christian Peter (prosch88): they make the captures this tool reads, with the `.case.json` records and the accessibility captions it uses, and the window's look follows UFADE's. chat-capture-to-html contains none of their code.
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract): reads the text in the screenshots.
- [RapidOCR](https://github.com/RapidAI/RapidOCR): the fallback OCR engine (optional).
- [NumPy](https://numpy.org), [Pillow](https://python-pillow.org) and [OpenCV](https://opencv.org): read the screenshots, find the bubbles and line up the shots.
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter): the dark window (optional), built on Tkinter from the Python standard library.
- [pytest](https://pytest.org): the tests.

Their licences are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

GNU General Public License v3.0, see [LICENSE](LICENSE). The packages it uses, and their licences, are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Author: Dielle De Noon (@Gear-I), with Claude
