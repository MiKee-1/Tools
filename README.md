# Tools
# protection.py

This simple Python script allows you to secure any PDF file with a password, making it ideal for protecting sensitive or private documents.

### 📄 Description

The script reads an input PDF, copies all its pages, and saves a new password-protected version. It's useful for automating PDF security in personal, academic, or business environments.

### ⚙️ Requirements

* Python 3.x
* [PyPDF2](https://pypi.org/project/PyPDF2/)

Install the required library with:

```bash
pip install PyPDF2
```

### 🚀 Usage

```bash
python3 script.py <input_pdf> <output_pdf> <password>
```

**Example:**

```bash
python3 script.py myfile.pdf protected_file.pdf mySecret123
```

### 📌 Features

* Adds password protection to existing PDF files.
* Handles common errors like missing files or invalid PDFs.
* Easy to use from the command line.

# QrCodeGen.py

# QR Code Generator with Center Logo

This Python script generates a QR code and places a logo at its center.
It uses a high error correction level to keep the QR code readable even with the logo overlay.

---

## Features

* Generate a QR code from a URL or text
* Add a centered logo image
* Supports transparent PNG logos
* High error correction (`ERROR_CORRECT_H`)

---

## Requirements

* Python 3.7+
* Libraries:

  * `qrcode`
  * `Pillow`

---

## Installation

```bash
pip install qrcode[pil] pillow
```

---

## Configuration

Edit these variables in the script:

```python
logo_path = "/path/to/logo.png"
qr_data = "https://www.example.com"
qr_output_path = "/path/to/output.png"
```

---

## Usage

Run the script and the QR code image will be saved to the specified output path.

---
# merge_pdf.py

This Python script merges an arbitrary number of PDF files into a single output PDF using **PyPDF2**. You can pick the files through a graphical dialog (no code editing needed) or pass them on the command line.

---

## Features

* Merge **any number** of PDF files in the selected order
* **Graphical file picker** — select the PDFs and the output location with a dialog, no code changes required
* Optional command-line usage for scripting
* Uses `PyPDF2.PdfMerger`

---

## Requirements

* Python 3.7+
* Library:

  * `PyPDF2`
* `tkinter` (included with most Python installations) for the graphical file picker

---

## Installation

```bash
pip install PyPDF2
```

---

## Usage

**Graphical mode (recommended):** just run the script with no arguments. A window opens to select the PDFs (hold `Ctrl` to pick several) and another to choose where to save the merged file.

```bash
python merge_pdf.py
```

**Command-line mode:** pass the output file first, then the input PDFs.

```bash
python merge_pdf.py merged.pdf file1.pdf file2.pdf file3.pdf
```

The merged PDF will be saved to the specified output file.


# file_converter.py

# Universal File Converter

Convert a file into any compatible format, from a small window (no paths to type) or from the command line.

---

## Supported conversions

| Category | Input | Output |
|---|---|---|
| Images | png, jpg/jpeg, bmp, gif, tiff, webp, ico, heic/heif, avif, tga, ppm | png, jpg, bmp, gif, tiff, webp, ico, pdf |
| SVG | svg | png, jpg, webp, bmp, tiff, pdf |
| PDF | pdf | docx, md, txt, html, png/jpg/webp/tiff (one image per page) |
| Documents | md, docx, odt, rtf, html, epub, tex, txt, rst, org, ipynb | md, docx, odt, rtf, html, epub, tex, txt, rst, pptx, pdf |
| Office (with LibreOffice) | docx, doc, odt, rtf, pptx, ppt, odp, xlsx, xls, ods | pdf, plus doc/docx/odt, ppt/pptx/odp, ods |
| Tables | csv, tsv, xlsx, xls, ods, json, parquet | csv, tsv, xlsx, json, html, md |
| Data | json, yaml, toml, xml | json, yaml, toml, xml |
| Video | mp4, mkv, avi, mov, webm, flv, wmv, m4v, mpeg, 3gp, gif | mp4, mkv, avi, mov, webm, gif, and audio extraction (mp3, wav, ...) |
| Audio | mp3, wav, flac, ogg, m4a, aac, wma, opus | mp3, wav, flac, ogg, m4a, aac, opus |

Run `python file_converter.py --formats` to see the list for your installation.

**Notes**
* **PowerPoint/Excel → PDF** and **.doc/.ppt/.xls** files need [LibreOffice](https://www.libreoffice.org/download/) installed (detected automatically). Without it, `docx/odt/rtf → pdf` still works through a built-in simplified layout.
* **PDF → DOCX/MD** rebuilds the layout from the PDF: simple documents come out well, complex layouts may need retouching. Scanned PDFs (images only) contain no text to extract.
* Multi-page outputs (e.g. a 5-page PDF → PNG) produce `name_p001.png`, `name_p002.png`, ...
* Excel files with several sheets → CSV/JSON/... produce one file per sheet.
* Raster images cannot be converted *to* SVG: that would be vectorization, not conversion.

---

## Installation

```bash
pip install pillow pillow-heif pymupdf pymupdf4llm pdf2docx pypandoc_binary pandas openpyxl xlrd odfpy tabulate pyyaml tomli-w xmltodict imageio-ffmpeg
```

Optional, to enable drag & drop in the window:

```bash
pip install tkinterdnd2
```

Pandoc and FFmpeg are bundled in `pypandoc_binary` and `imageio-ffmpeg`, so nothing else needs installing by hand. Every dependency is loaded only when needed: if one is missing, the tool prints the exact `pip install` command.

---

## Usage

**Graphical mode (recommended):**

```bash
python file_converter.py
```

1. Click **Scegli file...** and pick one or more files (or drag them in, if `tkinterdnd2` is installed).
2. Choose the target format from the menu: it lists only the formats valid for the selected files.
3. Click **Converti**: with one file you choose where to save it, with several files you choose a folder.

**Command-line mode:**

```bash
python file_converter.py --formats                  # all supported conversions
python file_converter.py --list report.pdf          # what can report.pdf become?
python file_converter.py report.pdf docx            # creates report.docx next to the original
python file_converter.py photo.heic jpg -o out.jpg  # custom output path
python file_converter.py a.png b.png c.png pdf      # batch: three PDFs
```

Existing files are never overwritten in batch/default mode (`name_1.ext`, `name_2.ext`, ...).
