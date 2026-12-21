#!/usr/bin/env python3
"""Rapor için sade, siyah beyaz sistem mimarisi şemasını üretir.

Çıktı: docs/figures/fig_pipeline.png (2400x700)
Kullanım: python3 tools/make_pipeline_figure.py

Tasarım notları:
- Raporun sade biçimiyle uyumlu olması için renk, gölge, yuvarlak köşe ve
  süsleme kullanılmaz. Yalnızca beyaz zemin, ince siyah çerçeveler, düz
  oklar ve serif yazı tipi vardır.
- Şema iki satıra yayılır. Üst satır soldan sağa ilerler, sağ uçtan aşağı
  iner ve alt satır sağdan sola devam eder.
- Görselin içinde başlık yoktur, başlık raporun şekil altyazısında verilir.
"""
import os
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "docs", "figures", "fig_pipeline.png")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

S = 2  # supersampling: 4800x1400 ciz, 2400x700'e indir
W, H = 2400, 700
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)


def find_font(names, fallback):
    for n in names:
        for root in ("/usr/share/fonts", "/usr/local/share/fonts"):
            for dp, _, files in os.walk(root):
                if n in files:
                    return os.path.join(dp, n)
    return fallback


FONT_REG = find_font(
    ["LiberationSerif-Regular.ttf", "Times_New_Roman.ttf", "DejaVuSerif.ttf"],
    "DejaVuSerif.ttf",
)
FONT_BOLD = find_font(
    ["LiberationSerif-Bold.ttf", "Times_New_Roman_Bold.ttf", "DejaVuSerif-Bold.ttf"],
    FONT_REG,
)


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(round(size * S)))


def wrap(draw, text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if draw.textlength(cand, font=fnt) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def px(v):
    return int(round(v * S))


def rect(draw, x0, y0, x1, y1, width=3):
    draw.rectangle([px(x0), px(y0), px(x1), px(y1)], outline=BLACK, width=px(width))


def arrow(draw, x0, y0, x1, y1, width=3, head=13, wing=9):
    """Duz siyah ok. Uc (x1, y1) noktasindadir."""
    draw.line([px(x0), px(y0), px(x1), px(y1)], fill=BLACK, width=px(width))
    if x1 > x0 and y1 == y0:  # saga
        pts = [(x1, y1), (x1 - head, y1 - wing), (x1 - head, y1 + wing)]
    elif x1 < x0 and y1 == y0:  # sola
        pts = [(x1, y1), (x1 + head, y1 - wing), (x1 + head, y1 + wing)]
    elif y1 > y0 and x1 == x0:  # asagi
        pts = [(x1, y1), (x1 - wing, y1 - head), (x1 + wing, y1 - head)]
    else:  # yukari
        pts = [(x1, y1), (x1 - wing, y1 + head), (x1 + wing, y1 + head)]
    draw.polygon([(px(a), px(b)) for a, b in pts], fill=BLACK)


def box(draw, x0, y0, x1, y1, num, title, desc):
    rect(draw, x0, y0, x1, y1, width=3)
    f_num = font(24, True)
    f_title = font(28, True)
    f_desc = font(20, False)
    cx = (x0 + x1) / 2.0
    # Numara, kutunun sol ust kosesinde sade bir etiket olarak durur.
    draw.text((px(x0 + 16), px(y0 + 11)), "%d." % num, font=f_num, fill=BLACK)
    # Baslik ortalanmis
    draw.text((px(cx), px(y0 + 58)), title, font=f_title, fill=BLACK, anchor="mm")
    # Aciklama, satirlara bolunmus ve ortalanmis
    lines = wrap(draw, desc, f_desc, px(x1 - x0 - 50))
    total_h = len(lines) * 27
    ty = y0 + 118 + (90 - total_h) / 2.0
    for ln in lines:
        draw.text((px(cx), px(ty)), ln, font=f_desc, fill=BLACK, anchor="mm")
        ty += 27


def main():
    img = Image.new("RGB", (W * S, H * S), WHITE)
    d = ImageDraw.Draw(img)

    margin = 70
    gap = 60
    box_w = (W - 2 * margin - 3 * gap) // 4  # 520
    row1_y0, row1_y1 = 50, 270
    row2_y0, row2_y1 = 430, 650
    xs = [margin + i * (box_w + gap) for i in range(4)]  # 70, 650, 1230, 1810

    # Ust satir: 1 -> 2 -> 3 -> 4 (soldan saga)
    box(d, xs[0], row1_y0, xs[0] + box_w, row1_y1, 1, "Görsel / Video",
        "RGB görüntü veya video kareleri")
    box(d, xs[1], row1_y0, xs[1] + box_w, row1_y1, 2, "İçerik Analizi",
        "64x64 karolar ve her karonun önem puanı")
    box(d, xs[2], row1_y0, xs[2] + box_w, row1_y1, 3, "Aday Modlar",
        "Çözünürlük ve kalite seçenekleri")
    box(d, xs[3], row1_y0, xs[3] + box_w, row1_y1, 4, "RD Tablosu",
        "Her karo ve mod için gerçek kodlama, boyut ve hata")

    cy1 = (row1_y0 + row1_y1) / 2.0
    for i in range(3):
        arrow(d, xs[i] + box_w, cy1, xs[i + 1], cy1)

    # Alt satir: 5 -> 6 -> 7 (sagdan sola ilerler)
    box(d, xs[3], row2_y0, xs[3] + box_w, row2_y1, 5, "Bütçe Tahsisi",
        "Uniform, Greedy, Lagrangian RDO ve DP")
    box(d, xs[2], row2_y0, xs[2] + box_w, row2_y1, 6, "Mini-JPEG Codec",
        "DCT, kuantizasyon, zigzag, RLE ve Huffman")
    box(d, xs[1], row2_y0, xs[1] + box_w, row2_y1, 7, "Decoder ve Metrikler",
        "PSNR, SSIM, WPSNR ve gerçek dosya boyutu")

    # 4 -> 5 dikey ok
    cx4 = xs[3] + box_w / 2.0
    arrow(d, cx4, row1_y1, cx4, row2_y0)

    # 5 -> 6 ve 6 -> 7 (sola dogru)
    cy2 = (row2_y0 + row2_y1) / 2.0
    arrow(d, xs[3], cy2, xs[2] + box_w, cy2)
    arrow(d, xs[2], cy2, xs[1] + box_w, cy2)

    img = img.resize((W, H), Image.LANCZOS)
    img.save(OUT, optimize=True)
    print("yazıldı:", OUT, img.size)


if __name__ == "__main__":
    main()
