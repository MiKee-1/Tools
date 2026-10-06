from pathlib import Path

import qrcode
from PIL import Image, ImageDraw
from qrcode.image.styledpil import StyledPilImage
from qrcode.image.styles.moduledrawers import RoundedModuleDrawer
from qrcode.image.styles.colormasks import SolidFillColorMask

# --- Percorsi (relativi alla posizione dello script, funzionano sempre) ---
BASE_DIR = Path(__file__).resolve().parent
logo_path = BASE_DIR / "image001.png"
qr_output_path = BASE_DIR / "qr_parco_valcorba.png"

# --- Dati e impostazioni QR ---
qr_data = "https://www.parcovalcorba.com/wp-content/uploads/2026/09/mappa-finale-2026-1.pdf"

qr = qrcode.QRCode(
    version=4,  # punto di partenza: viene alzata in automatico da fit=True se serve
    error_correction=qrcode.constants.ERROR_CORRECT_H,  # alta tolleranza, necessaria per il logo
    box_size=10,
    border=4,
)
qr.add_data(qr_data)
qr.make(fit=True)

# --- Generazione QR con stile (moduli arrotondati + colore pieno) ---
qr_img = qr.make_image(
    image_factory=StyledPilImage,
    module_drawer=RoundedModuleDrawer(),
    color_mask=SolidFillColorMask(front_color=(20, 20, 20), back_color=(255, 255, 255)),
).convert("RGB")

qr_width, qr_height = qr_img.size

# --- Preparazione logo ---
logo_size = 150
logo = Image.open(logo_path).convert("RGBA")
logo = logo.resize((logo_size, logo_size), Image.LANCZOS)

# --- Sfondo bianco arrotondato dietro al logo (evita moduli tagliati a meta') ---
padding = 16
backdrop_size = logo_size + padding * 2
backdrop = Image.new("RGBA", (backdrop_size, backdrop_size), (0, 0, 0, 0))
draw = ImageDraw.Draw(backdrop)
draw.rounded_rectangle(
    [(0, 0), (backdrop_size - 1, backdrop_size - 1)],
    radius=24,
    fill=(255, 255, 255, 255),
)

backdrop_pos = ((qr_width - backdrop_size) // 2, (qr_height - backdrop_size) // 2)
qr_img.paste(backdrop, backdrop_pos, mask=backdrop)

logo_pos = ((qr_width - logo_size) // 2, (qr_height - logo_size) // 2)
qr_img.paste(logo, logo_pos, mask=logo)

# --- Didascalia sotto il QR ---
caption_text = "Inquadra per la mappa del Parco"
caption_height = 60
final_img = Image.new("RGB", (qr_width, qr_height + caption_height), (255, 255, 255))
final_img.paste(qr_img, (0, 0))

draw_final = ImageDraw.Draw(final_img)
text_bbox = draw_final.textbbox((0, 0), caption_text)
text_w = text_bbox[2] - text_bbox[0]
text_h = text_bbox[3] - text_bbox[1]
text_pos = ((qr_width - text_w) // 2, qr_height + (caption_height - text_h) // 2 - text_bbox[1])
draw_final.text(text_pos, caption_text, fill=(20, 20, 20))

# --- Salvataggio ---
final_img.save(qr_output_path)
print(f"QR salvato in: {qr_output_path}")