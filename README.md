# Receipt Organizer

Receipt Organizer reads receipt images and PDFs, sends them to a local Ollama vision/text model such as Gemma, and writes categorized JSON/CSV results. It is tuned for Danish building-project receipts, including searchable PDFs, Gmail-printed order confirmations, invoices, and phone photos.

The app is local-first: receipt files stay on your machine, and generated outputs are ignored by Git.

## Setup

```powershell
python -m pip install -r requirements.txt
```

Make sure Ollama is running and your local model is installed. If your model name is different, pass it with `--model`.

## Desktop GUI

Start the GUI with:

```powershell
python receipt_gui.py
```

GUI elements:

- `Input`: folder containing receipt PDFs/images.
- `Output`: folder where `receipts.json`, `receipts.csv`, and the processing index are written.
- `Organized`: folder where categorized copies can be placed.
- `Project`: optional project/trip/build label used under the organized folder.
- `Model`: local Ollama model name, for example `gemma4:latest`.
- `Ollama`: Ollama API URL, normally `http://localhost:11434`.
- `Timeout`: maximum seconds to wait for one Ollama request.
- `Context`: Ollama context window. Smaller values are often faster for receipts.
- `Max output`: maximum response tokens from the model.
- `Image side`: longest image side sent to the model after resizing.
- `Quality`: JPEG quality for optimized image input.
- `PDF chars`: maximum extracted PDF text characters sent to the model prompt.
- `No copy`: write JSON/CSV only; do not copy receipts into organized folders.
- `Reprocess`: ignore cached successful results and read files again.
- `Reset index`: start with an empty processing index.
- `PDF as images`: render PDFs to images before sending them to the model. Use mainly for scanned/image-only PDFs.
- `Original images`: send original image bytes instead of optimized JPEGs. This can be much slower.
- `Dry Run`: show which files are new, cached, stale, or previous errors without calling the model.
- `Process`: start reading and categorizing receipts.
- `Stop`: stop after the current model request finishes.
- `Rerun Selected`: rerun only the selected rows in the result table. Use `Dry Run` first to populate the table, select one or more receipts, then press this button.
- `Build BOM`: build `output/bom.html` and `output/bom.csv` from the persistent receipt index and open the HTML report.
- Result table: live status, merchant, date, category, amount, currency, confidence, input mode, and sent image size.
- `Gemma Prompt`: exact prompt sent to the local model for the selected receipt.
- `Gemma Output`: raw model response for the selected receipt.
- `Parsed JSON`: final normalized result saved for the selected receipt.
- `Log`: run progress and errors.

## Command Line

Basic run:

```powershell
python receipt_organizer.py --input-dir receipts --project build-project --model gemma4:latest
```

Outputs:

- `output/receipts.json`: full structured extraction
- `output/receipts.csv`: summary table
- `output/receipt_index.json`: remembers files that have already been processed
- `organized/<project>/<category>/<subcategory>/`: categorized copies of the original files

Useful options:

```powershell
python receipt_organizer.py --dry-run
python receipt_organizer.py --input-dir receipts --project build-project --limit 2
python receipt_organizer.py --input-dir receipts --project build-project --no-copy
python receipt_organizer.py --input-dir receipts --project build-project --reprocess
python receipt_organizer.py --input-dir receipts --project build-project --reset-index
python receipt_organizer.py --input-dir receipts --project build-project --rerun-file receipt.pdf
python receipt_organizer.py --input-dir receipts --project build-project --force-pdf-images
```

`--reprocess` ignores old results for the run. `--reset-index` starts the cache over from empty.

Use `--only-file` to process a specific file or `--rerun-file` to process a specific file and force it to run again. Repeat the option for multiple receipts.

## Bill Of Materials

Build a local HTML/CSV bill of materials from the persistent receipt index:

```powershell
python bom_report.py --index-file output/receipt_index.json --project build-project
```

Outputs:

- `output/bom.html`: styled report with project totals, category summary, and material lines.
- `output/bom.csv`: spreadsheet-friendly BOM line export.

The BOM uses the index instead of only the latest run, so rerunning one corrected receipt updates the project report without rerunning every file.

## Categorization

The model prompt uses Danish construction categories such as foundation, timber/construction, roof, insulation, facade/windows/doors, floor/wall/ceiling, electrical, plumbing/bath/kitchen, heating/energy, tools, garden/outdoor areas, transport/delivery, contractor work, and inventory/cleaning.

The app keeps controlled category folder names so output stays tidy. If the model thinks the list is missing something, it can fill `suggested_category` and `suggested_subcategory` in the JSON/CSV.

When the category profile changes, old cached results show as `cached-old-category-profile` in dry run and are reprocessed automatically.

## PDF Handling

For searchable PDFs, keep `PDF as images` turned off. The deterministic text parser is faster and more accurate for Danish amount patterns such as `Total`, `Ordre total`, `Totalbeløb`, `Momsbeløb`, `Moms udgør`, and common invoice total tables.

Use `PDF as images` only for scanned PDFs where the text layer is missing or unreadable.

## Speed Notes

Phone photos are resized and recompressed before they are sent to the model. The original receipt files are not changed.

Defaults:

```powershell
--image-max-side 1200 --image-quality 78 --num-ctx 2048 --num-predict 1600
```

If images are slow or time out:

```powershell
python receipt_organizer.py --input-dir receipts --project build-project --image-max-side 1000 --image-quality 75 --timeout 600
```

For maximum detail, increase `--image-max-side`, but processing will be slower.

## Privacy

This repository is intended to contain code and documentation only. Real receipts, generated outputs, organized copies, local caches, images, and PDFs are ignored in `.gitignore`.

Before publishing or sharing, check:

```powershell
git status --short
git ls-files
```

## Windows Smart App Control

Smart App Control can block unsigned Python extension files from packages such as image/PDF libraries. Do not disable Windows security just for this project. Open `Windows Sikkerhed > Virus & trusselsbeskyttelse > Beskyttelsesoversigt` and check which exact file was blocked.

If it names a Python package file, try reinstalling official binary wheels:

```powershell
python -m pip install --upgrade --force-reinstall --only-binary=:all: Pillow PyMuPDF
```

If it blocks Pillow and you want to keep running anyway, check `Original images` in the GUI or use `--no-image-optimize`. That avoids Pillow, but image processing will be slower.
