"""Generate synthetic Indonesian receipt/label example images for StrukRapi.

These are clearly-labelled synthetic stand-ins so the pipeline can be tested
before real photos are available. They are NOT presented as real receipts.
"""
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import os

OUT = os.path.join(os.path.dirname(__file__), "examples")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONTB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

def receipt(lines, path, w=640, blur=0, rotate=0, bg=(252, 252, 248)):
    f = ImageFont.truetype(FONT, 22)
    fb = ImageFont.truetype(FONTB, 24)
    h = 60 + 34 * len(lines)
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    y = 28
    for i, line in enumerate(lines):
        d.text((36, y), line, font=fb if i == 0 else f, fill=(25, 25, 25))
        y += 34
    if rotate:
        img = img.rotate(rotate, expand=True, fillcolor=(230, 230, 225))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    img.save(path)
    print(path, img.size)

# 1) Clear minimarket receipt
receipt([
    "TOKO BERKAH JAYA",
    "Jl. Merdeka No. 12, Bandung",
    "25/12/2026 09:41  Kasir: Rina",
    "--------------------------------",
    "Beras Premium 5kg    1 x 68.000",
    "Minyak Goreng 2L     1 x 42.500",
    "Telur Ayam 1kg       2 x 28.000",
    "Gula Pasir 1kg       1 x 17.500",
    "--------------------------------",
    "Subtotal                 184.000",
    "Diskon member             -5.000",
    "TOTAL                    179.000",
    "Tunai                    200.000",
    "Kembali                   21.000",
    "Terima kasih, sampai jumpa lagi",
], f"{OUT}/01-struk-jelas.png")

# 2) Blurry, tilted warung note (hard case)
receipt([
    "WARUNG BU SARI",
    "Nasi campur    2 x 15.000",
    "Es teh manis   2 x  5.000",
    "Gorengan       4 x  1.500",
    "Kerupuk        1 x  2.000",
    "--------------------------",
    "TOTAL              48.000",
    "Bayar              50.000",
    "Kembali             2.000",
], f"{OUT}/02-struk-buram.png", blur=1.6, rotate=2.5, bg=(246, 242, 230))

# 3) Confusing product label (hard case: two prices, promo vs normal)
receipt([
    "SUSU UHT COKLAT 1L",
    "Harga normal   Rp 21.900",
    "PROMO HARI INI Rp 16.900",
    "Hemat 5.000 (maks 2 pcs)",
    "Exp: 14/03/2027",
    "BPOM RI MD 402931001234",
    "Simpan di tempat sejuk",
], f"{OUT}/03-label-membingungkan.png", bg=(255, 248, 225))
