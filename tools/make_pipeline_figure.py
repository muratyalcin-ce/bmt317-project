#!/usr/bin/env python3
"""Rapor için mimari (işlem hattı) diyagramını üretir.

Çıktı: docs/figures/fig_pipeline.png
Kullanım: python3 tools/make_pipeline_figure.py
"""
import os
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "docs", "figures", "fig_pipeline.png")
os.makedirs(os.path.dirname(OUT), exist_ok=True)


def find_font(names, fallback):
    for n in names:
        for root in ("/usr/share/fonts", "/usr/local/share/fonts"):
            for dp, _, files in os.walk(root):
                if n in files:
                    return os.path.join(dp, n)
    return fallback


FONT_REG = find_font(["DejaVuSans.ttf", "LiberationSans-Regular.ttf"], "DejaVuSans.ttf")
FONT_BOLD = find_font(["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"], FONT_REG)


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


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


def main():
    W, H = 2400, 700
    img = Image.new("RGB", (W, H), "#FFFFFF")
    d = ImageDraw.Draw(img)

    # Başlık
    title = "İçerik Duyarlı Adaptif Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru — İşlem Hattı"
    d.text((W // 2, 48), title, font=font(36, True), fill="#0B2545", anchor="mm")

    steps = [
        ("Görsel / Video", "RGB kareler; 5 örnek görsel, 4 sn klip", "#0EA5E9", "#EFF8FE"),
        ("İçerik Analizi", "64×64 karo ızgarası + önem haritası w_i\n(gradyan, varyans, merkez)", "#14B8A6", "#EFFBF8"),
        ("Aday Mod Merdiveni", "Çözünürlük (Tam, 1/2, 1/4, 1/8) × kalite Q\nGörselde 9, videoda 8 mod", "#8B5CF6", "#F5F1FF"),
        ("RD Tablosu", "Her (karo, mod) gerçekten kodlanır:\nR_i(m) bayt, D_i(m) = w_i·SSE_i", "#6366F1", "#F1F2FF"),
        ("Bütçe Tahsisi", "Uniform+BS · Greedy · Lagrangian RDO\nDP referans (Knapsack)", "#F59E0B", "#FFF8EB"),
        ("Mini-JPEG Codec", "DCT → kuantizasyon → zigzag → RLE\n→ kanonik Huffman → .bmb / .bmv", "#EF4444", "#FFF2F2"),
        ("Decoder + Metrikler", "Kendi decoder'ımız → görüntü\nPSNR · SSIM · WPSNR · gerçek boyut", "#10B981", "#ECFDF6"),
    ]
    n = len(steps)
    margin = 44
    arrow = 46
    box_w = (W - 2 * margin - (n - 1) * arrow) // n
    y0, y1 = 104, 590
    box_h = y1 - y0
    f_num = font(26, True)
    f_title = font(24, True)
    f_desc = font(18)
    f_arrow = font(34, True)

    for i, (stitle, sdesc, color, tint) in enumerate(steps):
        x0 = margin + i * (box_w + arrow)
        x1 = x0 + box_w
        # gölge / zemin
        d.rounded_rectangle((x0 + 5, y0 + 6, x1 + 5, y1 + 6), radius=22, fill="#E2E8F0")
        d.rounded_rectangle((x0, y0, x1, y1), radius=22, fill=tint, outline=color, width=3)
        # üst renk şeridi
        d.rounded_rectangle((x0, y0, x1, y0 + 78), radius=22, fill=color)
        d.rectangle((x0, y0 + 56, x1, y0 + 78), fill=color)
        # numara dairesi
        cx, cy, r = x0 + 44, y0 + 39, 26
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#FFFFFF")
        d.text((cx, cy), str(i + 1), font=f_num, fill=color, anchor="mm")
        # başlık
        lines_t = wrap(d, stitle, f_title, box_w - 96)
        ty = y0 + 29 - (len(lines_t) - 1) * 14
        for ln in lines_t:
            d.text((x0 + 80, ty), ln, font=f_title, fill="#FFFFFF", anchor="lm")
            ty += 28
        # açıklama
        yy = y0 + 110
        for part in sdesc.split("\n"):
            for ln in wrap(d, part, f_desc, box_w - 40):
                d.text((x0 + 20, yy), ln, font=f_desc, fill="#1E293B")
                yy += 27
            yy += 4
        # ok
        if i < n - 1:
            ax0 = x1 + 8
            ax1 = x1 + arrow - 8
            ay = (y0 + y1) // 2
            d.line((ax0, ay, ax1 - 10, ay), fill="#64748B", width=6)
            d.polygon([(ax1, ay), (ax1 - 16, ay - 14), (ax1 - 16, ay + 14)], fill="#64748B")

    # Alt bilgi bandı
    bar = (margin, 622, W - margin, 676)
    d.rounded_rectangle(bar, radius=16, fill="#0B2545")
    foot = "B = bant genişliği × süre / 8  −  başlık payı     ·     Aynı RD tablosu → dört tahsis yöntemi → tek gerçek bit akışı     ·     Tüm sayılar koddan"
    d.text((W // 2, (bar[1] + bar[3]) // 2), foot, font=font(22, True), fill="#E2E8F0", anchor="mm")

    img.save(OUT, optimize=True)
    print("yazıldı:", OUT, img.size)


if __name__ == "__main__":
    main()
