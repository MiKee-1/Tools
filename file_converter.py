"""
File Converter - converte un file in qualsiasi formato compatibile.

Uso grafico (consigliato):
    python file_converter.py

Uso da riga di comando:
    python file_converter.py --formats                 # tabella dei formati supportati
    python file_converter.py --list documento.pdf      # in cosa posso convertire questo file?
    python file_converter.py documento.pdf docx        # crea documento.docx accanto all'originale
    python file_converter.py foto.heic jpg -o out.jpg  # sceglie anche il percorso di uscita
    python file_converter.py a.png b.png c.png pdf     # piu file in un colpo solo

Ogni conversione usa una libreria diversa, importata solo quando serve:
se ne manca una, il programma dice esattamente quale comando `pip install` lanciare.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path


# ---------------------------------------------------------------------------
# Utilita
# ---------------------------------------------------------------------------

class MissingDependency(Exception):
    """Sollevata quando manca la libreria/programma necessario a una conversione."""

    def __init__(self, what, install_hint):
        super().__init__(f"Manca '{what}'. Installalo con:\n    {install_hint}")


def _require(module_name, pip_name=None):
    """Importa un modulo o spiega come installarlo."""
    import importlib

    try:
        return importlib.import_module(module_name)
    except ImportError:
        raise MissingDependency(module_name, f"pip install {pip_name or module_name}") from None


def ext_of(path):
    """Estensione normalizzata, senza punto e in minuscolo ('jpeg' -> 'jpg', 'yml' -> 'yaml')."""
    e = Path(path).suffix.lower().lstrip(".")
    return {"jpeg": "jpg", "tif": "tiff", "yml": "yaml", "htm": "html", "markdown": "md"}.get(e, e)


def numbered_paths(out_path, count):
    """Per conversioni che producono piu file (es. PDF di 5 pagine -> 5 PNG)."""
    out_path = Path(out_path)
    if count == 1:
        return [out_path]
    return [out_path.with_name(f"{out_path.stem}_p{i:03d}{out_path.suffix}") for i in range(1, count + 1)]


def unique_path(path):
    """Evita di sovrascrivere file esistenti: foto.png -> foto_1.png -> foto_2.png ..."""
    path = Path(path)
    if not path.exists():
        return path
    i = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not candidate.exists():
            return candidate
        i += 1


# ---------------------------------------------------------------------------
# Immagini (Pillow)
# ---------------------------------------------------------------------------

RASTER_IN = {"png", "jpg", "bmp", "gif", "tiff", "webp", "ico", "heic", "heif", "avif", "tga", "ppm"}
RASTER_OUT = {"png", "jpg", "bmp", "gif", "tiff", "webp", "ico", "pdf"}

PIL_FORMAT = {"jpg": "JPEG", "png": "PNG", "bmp": "BMP", "gif": "GIF", "tiff": "TIFF",
              "webp": "WEBP", "ico": "ICO", "pdf": "PDF"}
NO_ALPHA = {"jpg", "bmp", "pdf"}  # formati che non supportano la trasparenza


def _open_image(src):
    Image = _require("PIL.Image", "pillow")
    if ext_of(src) in {"heic", "heif"}:
        heif = _require("pillow_heif", "pillow-heif")
        heif.register_heif_opener()
    return Image.open(src)


def _save_image(img, dst):
    """Salva un'immagine Pillow gestendo trasparenza e limiti dei vari formati."""
    from PIL import Image

    fmt = ext_of(dst)
    if fmt in NO_ALPHA and img.mode in ("RGBA", "LA", "P"):
        # Sfondo bianco al posto della trasparenza (altrimenti diventerebbe nero).
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel("A"))
        img = bg
    elif fmt in NO_ALPHA or img.mode not in ("RGB", "RGBA", "L", "P", "LA"):
        img = img.convert("RGB")

    kwargs = {}
    if fmt == "jpg":
        kwargs = {"quality": 95, "optimize": True}
    elif fmt == "webp":
        kwargs = {"quality": 90}
    elif fmt == "ico":
        img.thumbnail((256, 256))  # le icone hanno un limite di 256x256
        kwargs = {"sizes": [s for s in [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
                            if s[0] <= max(img.size)] or [img.size]}
    img.save(dst, PIL_FORMAT[fmt], **kwargs)


def convert_raster(src, dst):
    img = _open_image(src)
    if ext_of(dst) in ("pdf", "tiff") and getattr(img, "n_frames", 1) > 1:
        # GIF/TIFF multipagina: ogni frame diventa una pagina
        from PIL import ImageSequence
        frames = [f.convert("RGB") for f in ImageSequence.Iterator(img)]
        frames[0].save(dst, PIL_FORMAT[ext_of(dst)], save_all=True, append_images=frames[1:])
    else:
        _save_image(img, dst)
    return [dst]


def convert_svg(src, dst):
    """SVG -> immagine raster o PDF. PyMuPDF legge gli SVG direttamente."""
    pymupdf = _require("pymupdf")
    doc = pymupdf.open(src)
    if ext_of(dst) == "pdf":
        Path(dst).write_bytes(doc.convert_to_pdf())
        return [dst]
    # Rendering a 2x per una risoluzione decente, poi salvataggio con Pillow
    pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=True)
    from PIL import Image
    img = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
    _save_image(img, dst)
    return [dst]


# ---------------------------------------------------------------------------
# PDF (PyMuPDF, pdf2docx, pymupdf4llm)
# ---------------------------------------------------------------------------

def convert_pdf(src, dst):
    pymupdf = _require("pymupdf")
    out = ext_of(dst)

    if out == "docx":
        Converter = _require("pdf2docx", "pdf2docx").Converter
        cv = Converter(str(src))
        try:
            cv.convert(str(dst))
        finally:
            cv.close()
        return [dst]

    doc = pymupdf.open(src)

    if out in ("png", "jpg", "webp", "tiff", "bmp"):
        # Una immagine per pagina, a 200 DPI
        paths = numbered_paths(dst, len(doc))
        from PIL import Image
        for page, p in zip(doc, paths):
            pix = page.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            _save_image(img, p)
        return paths

    if out == "md":
        try:
            pymupdf4llm = _require("pymupdf4llm")
            text = pymupdf4llm.to_markdown(doc)
        except MissingDependency:
            # Ripiego: testo semplice con le pagine separate da una riga orizzontale
            text = "\n\n---\n\n".join(page.get_text() for page in doc)
        Path(dst).write_text(text, encoding="utf-8")
        return [dst]

    if out == "txt":
        Path(dst).write_text("\n\f".join(page.get_text() for page in doc), encoding="utf-8")
        return [dst]

    if out == "html":
        body = "\n".join(page.get_text("html") for page in doc)
        Path(dst).write_text(f"<!DOCTYPE html>\n<html><head><meta charset='utf-8'></head><body>\n{body}\n</body></html>",
                             encoding="utf-8")
        return [dst]

    raise ValueError(f"PDF -> {out} non supportato")


# ---------------------------------------------------------------------------
# Documenti di testo (Pandoc)
# ---------------------------------------------------------------------------

# estensione -> nome del formato per Pandoc
PANDOC_IN = {"md": "markdown", "docx": "docx", "odt": "odt", "rtf": "rtf", "html": "html",
             "epub": "epub", "tex": "latex", "txt": "markdown", "rst": "rst", "org": "org",
             "ipynb": "ipynb"}
PANDOC_OUT = {"md": "gfm", "docx": "docx", "odt": "odt", "rtf": "rtf", "html": "html",
              "epub": "epub", "tex": "latex", "txt": "plain", "rst": "rst", "pptx": "pptx"}


def _pandoc():
    """Ritorna il modulo pypandoc (che include il binario di Pandoc)."""
    pypandoc = _require("pypandoc", "pypandoc_binary")
    try:
        pypandoc.get_pandoc_version()
    except OSError:
        raise MissingDependency("pandoc", "pip install pypandoc_binary") from None
    return pypandoc


def convert_pandoc(src, dst):
    pypandoc = _pandoc()
    out = ext_of(dst)
    if out == "pdf":
        return _document_to_pdf(src, dst)

    # --resource-path: le immagini con percorso relativo vengono cercate accanto al file sorgente
    args = ["--standalone", f"--resource-path={Path(src).resolve().parent}"]
    if out == "html":
        args.append("--embed-resources")  # immagini incorporate: un solo file HTML
    pypandoc.convert_file(str(src), PANDOC_OUT[out], format=PANDOC_IN[ext_of(src)],
                          outputfile=str(dst), extra_args=args)
    return [dst]


PDF_CSS = """
body { font-family: sans-serif; font-size: 11pt; line-height: 1.4; }
h1 { font-size: 20pt; } h2 { font-size: 16pt; } h3 { font-size: 13pt; }
pre, code { font-family: monospace; font-size: 9.5pt; background-color: #f2f2f2; }
table { border-collapse: collapse; } td, th { border: 1px solid #999; padding: 3px; }
blockquote { color: #555; margin-left: 15px; }
"""


def _document_to_pdf(src, dst):
    """Documento -> PDF.

    1. Se e installato LibreOffice lo usa (fedelta massima per docx/odt/rtf).
    2. Altrimenti: Pandoc converte in HTML e PyMuPDF impagina l'HTML in un PDF A4.
       Non serve LaTeX; l'impaginazione e semplice ma pulita.
    """
    if ext_of(src) in OFFICE_IN and find_soffice():
        return convert_office(src, dst)

    pymupdf = _require("pymupdf")
    pypandoc = _pandoc()
    with tempfile.TemporaryDirectory() as tmp:
        # --extract-media salva le immagini in tmp, cosi PyMuPDF puo trovarle
        html = pypandoc.convert_file(str(Path(src).resolve()), "html", format=PANDOC_IN[ext_of(src)],
                                     extra_args=["--extract-media=.",
                                                 f"--resource-path={Path(src).resolve().parent}"],
                                     cworkdir=tmp)
        story = pymupdf.Story(html=html, user_css=PDF_CSS, archive=tmp)
        writer = pymupdf.DocumentWriter(str(dst))
        page_rect = pymupdf.paper_rect("a4")
        content_rect = page_rect + (50, 50, -50, -50)  # margini di ~1.8 cm
        more = True
        while more:
            device = writer.begin_page(page_rect)
            more, _ = story.place(content_rect)
            story.draw(device)
            writer.end_page()
        writer.close()
    return [dst]


# ---------------------------------------------------------------------------
# Office (LibreOffice, opzionale)
# ---------------------------------------------------------------------------

OFFICE_IN = {"docx", "doc", "odt", "rtf", "pptx", "ppt", "odp", "xlsx", "xls", "ods"}
OFFICE_OUT = {
    "docx": {"pdf", "odt", "doc"}, "doc": {"pdf", "docx", "odt"}, "odt": {"pdf", "docx", "doc"},
    "rtf": {"pdf", "docx", "odt"}, "pptx": {"pdf", "odp", "ppt"}, "ppt": {"pdf", "pptx", "odp"},
    "odp": {"pdf", "pptx", "ppt"}, "xlsx": {"pdf", "ods"}, "xls": {"pdf", "ods"}, "ods": {"pdf"},
}


def find_soffice():
    """Cerca LibreOffice nel PATH e nei percorsi di installazione standard."""
    for name in ("soffice", "libreoffice"):
        if shutil.which(name):
            return shutil.which(name)
    for p in (r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if os.path.exists(p):
            return p
    return None


def convert_office(src, dst):
    soffice = find_soffice()
    if not soffice:
        raise MissingDependency("LibreOffice", "scaricalo da https://www.libreoffice.org/download/")
    out = ext_of(dst)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--convert-to", out, "--outdir", tmp, str(src)],
                       check=True, capture_output=True, timeout=300)
        produced = Path(tmp) / f"{Path(src).stem}.{out}"
        if not produced.exists():
            raise RuntimeError("LibreOffice non ha prodotto alcun file.")
        shutil.move(str(produced), dst)
    return [dst]


# ---------------------------------------------------------------------------
# Tabelle (pandas)
# ---------------------------------------------------------------------------

TABLE_IN = {"csv", "tsv", "xlsx", "xls", "ods", "json", "parquet"}
TABLE_OUT = {"csv", "tsv", "xlsx", "json", "html", "md"}


def _read_table(src):
    pd = _require("pandas")
    e = ext_of(src)
    if e == "csv":
        return {"Sheet1": pd.read_csv(src, sep=None, engine="python")}  # rileva da solo , ; o tab
    if e == "tsv":
        return {"Sheet1": pd.read_csv(src, sep="\t")}
    if e in ("xlsx", "xls", "ods"):
        _require({"xlsx": "openpyxl", "xls": "xlrd", "ods": "odf"}[e],
                 {"xlsx": "openpyxl", "xls": "xlrd", "ods": "odfpy"}[e])
        return pd.read_excel(src, sheet_name=None)  # tutti i fogli
    if e == "json":
        # json_normalize appiattisce gli oggetti annidati: {"a": {"b": 1}} -> colonna "a.b"
        data = json.loads(Path(src).read_text(encoding="utf-8"))
        return {"Sheet1": pd.json_normalize(data if isinstance(data, list) else [data])}
    if e == "parquet":
        _require("pyarrow")
        return {"Sheet1": pd.read_parquet(src)}
    raise ValueError(e)


def convert_table(src, dst):
    sheets = _read_table(src)
    out = ext_of(dst)

    if out == "xlsx":
        _require("openpyxl")
        import pandas as pd
        with pd.ExcelWriter(dst) as w:
            for name, df in sheets.items():
                df.to_excel(w, sheet_name=str(name)[:31], index=False)
        return [dst]

    # I formati "piatti" contengono un solo foglio: se ce ne sono piu, un file per foglio.
    names = list(sheets)
    if len(names) == 1:
        targets = [Path(dst)]
    else:
        targets = [Path(dst).with_name(f"{Path(dst).stem}_{n}{Path(dst).suffix}") for n in names]

    for name, path in zip(names, targets):
        df = sheets[name]
        if out == "csv":
            df.to_csv(path, index=False)
        elif out == "tsv":
            df.to_csv(path, sep="\t", index=False)
        elif out == "json":
            df.to_json(path, orient="records", indent=2, force_ascii=False)
        elif out == "html":
            df.to_html(path, index=False)
        elif out == "md":
            _require("tabulate")
            path.write_text(df.to_markdown(index=False), encoding="utf-8")
    return targets


# ---------------------------------------------------------------------------
# Dati strutturati (JSON / YAML / TOML / XML)
# ---------------------------------------------------------------------------

DATA_FMT = {"json", "yaml", "toml", "xml"}


def convert_data(src, dst):
    text = Path(src).read_text(encoding="utf-8")
    e = ext_of(src)
    if e == "json":
        data = json.loads(text)
    elif e == "yaml":
        data = _require("yaml", "pyyaml").safe_load(text)
    elif e == "toml":
        import tomllib
        data = tomllib.loads(text)
    else:
        data = _require("xmltodict").parse(text)

    out = ext_of(dst)
    if out == "json":
        result = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    elif out == "yaml":
        result = _require("yaml", "pyyaml").safe_dump(data, sort_keys=False, allow_unicode=True)
    elif out == "toml":
        if not isinstance(data, dict):
            raise ValueError("TOML richiede un oggetto (dizionario) alla radice, non una lista.")
        result = _require("tomli_w", "tomli-w").dumps(data)
    else:
        # XML ha bisogno di un unico elemento radice
        if not (isinstance(data, dict) and len(data) == 1):
            data = {"root": data}
        result = _require("xmltodict").unparse(data, pretty=True)
    Path(dst).write_text(result, encoding="utf-8")
    return [dst]


# ---------------------------------------------------------------------------
# Audio e video (FFmpeg)
# ---------------------------------------------------------------------------

VIDEO_IN = {"mp4", "mkv", "avi", "mov", "webm", "flv", "wmv", "m4v", "mpeg", "3gp", "gif"}
VIDEO_OUT = {"mp4", "mkv", "avi", "mov", "webm", "gif"}
AUDIO_IN = {"mp3", "wav", "flac", "ogg", "m4a", "aac", "wma", "opus"}
AUDIO_OUT = {"mp3", "wav", "flac", "ogg", "m4a", "aac", "opus"}

FFMPEG_ARGS = {
    # video: dimensioni pari obbligatorie per yuv420p (compatibilita con tutti i player)
    "mp4": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:a", "aac", "-movflags", "+faststart"],
    "mov": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:a", "aac"],
    "mkv": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac"],
    "avi": ["-c:v", "mpeg4", "-q:v", "4", "-c:a", "mp3"],
    "webm": ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "33", "-deadline", "realtime",
             "-cpu-used", "8", "-row-mt", "1", "-c:a", "libopus"],
    # GIF: palette calcolata sul video, max 480 px di larghezza e 12 fps per tenere il file leggero
    "gif": ["-vf", "fps=12,scale='min(480,iw)':-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
            "-loop", "0"],
    # audio (-vn = scarta l'eventuale traccia video)
    "mp3": ["-vn", "-c:a", "libmp3lame", "-q:a", "2"],
    "wav": ["-vn", "-c:a", "pcm_s16le"],
    "flac": ["-vn", "-c:a", "flac"],
    "ogg": ["-vn", "-c:a", "libvorbis", "-q:a", "5"],
    "opus": ["-vn", "-c:a", "libopus", "-b:a", "128k"],
    "m4a": ["-vn", "-c:a", "aac", "-b:a", "192k"],
    "aac": ["-vn", "-c:a", "aac", "-b:a", "192k"],
}


def find_ffmpeg():
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg  # contiene un ffmpeg gia compilato, niente installazioni manuali
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise MissingDependency("ffmpeg", "pip install imageio-ffmpeg") from None


def convert_media(src, dst):
    ffmpeg = find_ffmpeg()
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *FFMPEG_ARGS[ext_of(dst)], str(dst)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg ha restituito un errore:\n{res.stderr.strip()[-800:]}")
    return [dst]


# ---------------------------------------------------------------------------
# Registro delle conversioni
# ---------------------------------------------------------------------------
# Ogni "rotta" dice: da questi formati, verso questi formati, con questa funzione.
# Se piu rotte coprono la stessa coppia (es. docx -> pdf), vince la prima disponibile.

def _office_targets():
    return set().union(*OFFICE_OUT.values())


ROUTES = [
    # (nome,        ingressi,                 uscite,                               funzione,        disponibile?)
    ("Immagini",    RASTER_IN,                RASTER_OUT,                           convert_raster,  None),
    ("SVG",         {"svg"},                  {"png", "jpg", "webp", "bmp", "tiff", "pdf"}, convert_svg, None),
    ("PDF",         {"pdf"},                  {"docx", "md", "txt", "html", "png", "jpg", "webp", "tiff"},
                                                                                     convert_pdf,     None),
    ("Office",      OFFICE_IN,                _office_targets(),                    convert_office,  find_soffice),
    ("Documenti",   set(PANDOC_IN),           set(PANDOC_OUT) | {"pdf"},            convert_pandoc,  None),
    ("Tabelle",     TABLE_IN,                 TABLE_OUT,                            convert_table,   None),
    ("Dati",        DATA_FMT,                 DATA_FMT,                             convert_data,    None),
    ("Video",       VIDEO_IN,                 VIDEO_OUT | AUDIO_OUT,                convert_media,   None),
    ("Audio",       AUDIO_IN,                 AUDIO_OUT,                            convert_media,   None),
]


def _route_ok(src_ext, dst_ext, route):
    name, ins, outs, _, available = route
    if src_ext not in ins or dst_ext not in outs or src_ext == dst_ext:
        return False
    if name == "Office" and dst_ext not in OFFICE_OUT.get(src_ext, set()):
        return False
    if name == "Video" and src_ext == "gif" and dst_ext in AUDIO_OUT:
        return False  # una GIF non ha audio
    return available is None or bool(available())


def targets_for(path):
    """Formati in cui un file puo essere convertito, in ordine alfabetico."""
    src_ext = ext_of(path)
    found = set()
    for route in ROUTES:
        found |= {o for o in route[2] if _route_ok(src_ext, o, route)}
    return sorted(found)


def convert(src, dst):
    """Converte src in dst (il formato e dedotto dall'estensione di dst). Ritorna i file creati."""
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise FileNotFoundError(f"File non trovato: {src}")
    s, d = ext_of(src), ext_of(dst)
    for route in ROUTES:
        if _route_ok(s, d, route):
            dst.parent.mkdir(parents=True, exist_ok=True)
            return [Path(p) for p in route[3](src, dst)]
    raise ValueError(f"Conversione {s.upper()} -> {d.upper()} non supportata.\n"
                     f"Formati disponibili per .{s}: {', '.join(targets_for(src)) or 'nessuno'}")


# ---------------------------------------------------------------------------
# Interfaccia grafica (tkinter)
# ---------------------------------------------------------------------------

def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    # Drag & drop opzionale: funziona solo se e installato tkinterdnd2
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
        root = TkinterDnD.Tk()
        dnd = True
    except ImportError:
        root = tk.Tk()
        dnd = False

    root.title("File Converter")
    root.geometry("560x420")
    root.minsize(480, 360)

    files = []  # file selezionati

    frm = ttk.Frame(root, padding=14)
    frm.pack(fill="both", expand=True)

    # --- 1. Selezione file ---
    ttk.Label(frm, text="1. File da convertire", font=("", 10, "bold")).pack(anchor="w")
    hint = "Clicca 'Scegli file...'" + (" oppure trascina qui i file" if dnd else "")
    file_list = tk.Listbox(frm, height=6, activestyle="none")
    file_list.pack(fill="both", expand=True, pady=(4, 4))
    file_list.insert("end", hint)

    btns = ttk.Frame(frm)
    btns.pack(fill="x")

    # --- 2. Formato di destinazione ---
    ttk.Label(frm, text="2. Converti in", font=("", 10, "bold")).pack(anchor="w", pady=(12, 0))
    fmt_var = tk.StringVar()
    fmt_box = ttk.Combobox(frm, textvariable=fmt_var, state="disabled", width=20)
    fmt_box.pack(anchor="w", pady=4)

    # --- 3. Avvio ---
    go_btn = ttk.Button(frm, text="3. Converti", state="disabled")
    go_btn.pack(anchor="w", pady=(12, 4))
    progress = ttk.Progressbar(frm, mode="indeterminate")
    status = ttk.Label(frm, text="", foreground="#555")
    status.pack(anchor="w")

    def set_files(paths):
        paths = [Path(p) for p in paths if Path(p).is_file()]
        if not paths:
            return
        files[:] = paths
        file_list.delete(0, "end")
        for p in paths:
            file_list.insert("end", f"{p.name}   ({ext_of(p).upper() or '?'})")

        # Con piu file mostriamo solo i formati validi per TUTTI
        common = set(targets_for(paths[0]))
        for p in paths[1:]:
            common &= set(targets_for(p))
        options = sorted(common)
        fmt_box["values"] = options
        if options:
            fmt_box.configure(state="readonly")
            fmt_var.set(options[0])
            go_btn.configure(state="normal")
            status.configure(text=f"{len(options)} formati disponibili.", foreground="#555")
        else:
            fmt_box.configure(state="disabled")
            fmt_var.set("")
            go_btn.configure(state="disabled")
            status.configure(text="Nessuna conversione disponibile per questa selezione.", foreground="#b00")

    def choose_files():
        paths = filedialog.askopenfilenames(title="Scegli uno o piu file da convertire")
        set_files(paths)

    def clear():
        files.clear()
        file_list.delete(0, "end")
        file_list.insert("end", hint)
        fmt_box.configure(state="disabled", values=[])
        fmt_var.set("")
        go_btn.configure(state="disabled")
        status.configure(text="")

    ttk.Button(btns, text="Scegli file...", command=choose_files).pack(side="left")
    ttk.Button(btns, text="Svuota", command=clear).pack(side="left", padx=6)

    if dnd:
        file_list.drop_target_register(DND_FILES)
        file_list.dnd_bind("<<Drop>>", lambda e: set_files(root.tk.splitlist(e.data)))

    def start():
        target = fmt_var.get()
        if not files or not target:
            return

        # Un file: "Salva con nome". Piu file: scelta della cartella.
        if len(files) == 1:
            out = filedialog.asksaveasfilename(
                title="Salva il file convertito come...",
                initialdir=files[0].parent,
                initialfile=f"{files[0].stem}.{target}",
                defaultextension=f".{target}",
                filetypes=[(target.upper(), f"*.{target}"), ("Tutti i file", "*.*")],
            )
            if not out:
                return
            jobs = [(files[0], Path(out))]
        else:
            folder = filedialog.askdirectory(title="Scegli la cartella dove salvare i file", initialdir=files[0].parent)
            if not folder:
                return
            jobs = [(f, unique_path(Path(folder) / f"{f.stem}.{target}")) for f in files]

        go_btn.configure(state="disabled")
        progress.pack(fill="x", pady=4, before=status)
        progress.start(12)

        def work():
            created, errors = [], []
            for i, (src, dst) in enumerate(jobs, 1):
                root.after(0, lambda i=i, s=src: status.configure(
                    text=f"Conversione {i}/{len(jobs)}: {s.name}...", foreground="#555"))
                try:
                    created += convert(src, dst)
                except Exception as exc:
                    errors.append(f"{src.name}: {exc}")
            root.after(0, lambda: done(created, errors))

        threading.Thread(target=work, daemon=True).start()

    def done(created, errors):
        progress.stop()
        progress.pack_forget()
        go_btn.configure(state="normal")
        if errors:
            status.configure(text=f"Completato con {len(errors)} errori.", foreground="#b00")
            messagebox.showerror("Errore", "\n\n".join(errors))
        if created:
            if not errors:
                status.configure(text=f"Fatto! {len(created)} file creati.", foreground="#080")
            shown = "\n".join(str(p) for p in created[:10]) + ("\n..." if len(created) > 10 else "")
            if messagebox.askyesno("Conversione completata", f"File creati:\n{shown}\n\nAprire la cartella?"):
                open_folder(created[0].parent)

    go_btn.configure(command=start)

    # Se il programma viene lanciato con file come argomento (es. "Apri con..."), li precarica
    if len(sys.argv) > 1:
        set_files(sys.argv[1:])

    root.mainloop()


def open_folder(path):
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)])
    else:
        subprocess.run(["xdg-open", str(path)])


# ---------------------------------------------------------------------------
# Riga di comando
# ---------------------------------------------------------------------------

def print_formats():
    print("Conversioni supportate:\n")
    for name, ins, outs, _, available in ROUTES:
        note = "" if available is None or available() else "   (richiede LibreOffice, non trovato)"
        print(f"  {name:<10} {', '.join(sorted(ins))}")
        print(f"  {'':<10} -> {', '.join(sorted(outs))}{note}\n")


def main():
    # Nessun argomento, oppure solo file senza formato (es. trascinati sull'icona dello script): GUI
    if len(sys.argv) == 1 or all(Path(a).is_file() for a in sys.argv[1:]):
        run_gui()
        return

    parser = argparse.ArgumentParser(
        description="Converte file tra formati. Senza argomenti apre l'interfaccia grafica.",
        epilog="Esempi:\n  python file_converter.py doc.pdf docx\n"
               "  python file_converter.py foto.jpg png -o out/foto.png\n"
               "  python file_converter.py --list video.mp4",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("items", nargs="*", help="uno o piu file di input seguiti dal formato di destinazione")
    parser.add_argument("-o", "--output", help="percorso di uscita (solo con un file in input)")
    parser.add_argument("-l", "--list", metavar="FILE", help="mostra in quali formati puo essere convertito FILE")
    parser.add_argument("-f", "--formats", action="store_true", help="mostra tutte le conversioni supportate")
    parser.add_argument("--gui", action="store_true", help="apre l'interfaccia grafica")
    args = parser.parse_args()

    if args.gui:
        run_gui()
        return
    if args.formats:
        print_formats()
        return
    if args.list:
        t = targets_for(args.list)
        print(f".{ext_of(args.list)} -> {', '.join(t)}" if t else f"Nessuna conversione disponibile per .{ext_of(args.list)}")
        return
    if len(args.items) < 2:
        parser.error("servono almeno un file e un formato di destinazione (es. 'doc.pdf docx')")

    *inputs, target = args.items
    target = target.lower().lstrip(".")
    if args.output and len(inputs) > 1:
        parser.error("-o si puo usare solo con un singolo file in input")

    failed = 0
    for src in map(Path, inputs):
        dst = Path(args.output) if args.output else unique_path(src.with_suffix(f".{target}"))
        try:
            for p in convert(src, dst):
                print(f"OK  {src.name} -> {p}")
        except Exception as exc:
            failed += 1
            print(f"ERR {src.name}: {exc}", file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
