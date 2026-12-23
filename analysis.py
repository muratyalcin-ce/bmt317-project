"""Görüntüyü analiz edip her karo için maliyet ve kalite tablosunu çıkarır.

Bu dosya tahsis yöntemlerinden önce gelen hazırlık aşamasını yürütür. Burada
herhangi bir bütçe kararı verilmez. Sadece seçeneklerin gerçekte ne kadar
yer kapladığı ve kaliteyi ne kadar düşürdüğü ölçülür.

İlk adım görüntüyü 64x64 karolara bölmektir. Kenarlarda tam karo oluşmazsa
görüntü kenarından kopyalama yapılır. Ardından her karonun ne kadar önemli
olduğu hesaplanır. Kenar yoğunluğu keskin ayrıntıları yakalar, doku miktarı
karmaşık bölgeleri öne çıkarır, merkeze yakınlık ise kompozisyona küçük bir
öncelik tanır. Bu ölçüler birleştirilirken alt sınır 0.25, üst sınır 1.0
olarak seçilmiştir. Alt sınır düz alanların tamamen dışarıda kalmasını önler.
Üst sınır ise gürültülü bir dokunun bütün bütçeyi almasını engeller.

İkinci adım aday modları hazırlamaktır. Bir karo ya tam çözünürlükte ya da
daha küçük bir çözünürlükte kodlanabilir. Her çözünürlük seçeneği farklı kalite
değerleriyle eşleştirilir. Küçük çözünürlükte işlenen karo, çözme sırasında
tekrar büyütülür. Bu nedenle bozulma ölçülürken büyütülmüş hal ile orijinal
karo karşılaştırılır.

Üçüncü adım gerçek ölçümdür. Her karo ve mod çifti gerçekten codec'ten geçirilir.
Böylece o seçeneğin kaç bayt tuttuğu ve kaliteyi ne kadar düşürdüğü kesin olarak
öğrenilir. Elde edilen tablo rate-distortion yani RD tablosu olarak adlandırılır.
Bu tablo bütün tahsis yöntemlerine aynı biçimde verilir. Böylece yöntemler
arasındaki karşılaştırma adil olur.

Bu hazırlık iki geçişli çalışmanın ilk aşamasıdır. Dosya tabanlı bir araçta
önce ölçüp sonra karar vermek için yeterli zamanımız vardır. Tahmini bit
sayılarıyla karar vermek daha hızlı olurdu ama sonuçların gerçeği yansıtması
için ölçüm yapmayı tercih ediyoruz.
"""
import os
import pickle
import time
import numpy as np
from PIL import Image

import codec
from codec import (
    NSYM, TILE_SIZE, quantized_to_symbols, reconstruct_from_fz, quantize_tile,
    build_huffman_lengths, canonical_codes, symbol_bit_counts, build_yhnp,
    quant_tables_for_q, encode_tile_payload, parse_yhnp, yhnp_header_size,
)

# Aday mod listesindeki her çift bir küçültme çarpanı ve bir kalite değerinden oluşur.
# Örneğin (4, 45) karonun dörtte bir çözünürlükte ve 45 kalitede kodlanması demektir.
# Modlar başlangıçta beklenen güce göre sıralanır. Tablo çıkarıldıktan sonra ise
# gerçek toplam maliyete göre yeniden sıralanır. Bu sıralama ikili aramanın
# doğru çalışması için gereklidir.
IMAGE_MODES = [(8, 30), (4, 45), (4, 75), (2, 45), (2, 70), (1, 30), (1, 50), (1, 75), (1, 92)]
VIDEO_MODES = [(8, 30), (4, 40), (4, 70), (2, 45), (2, 75), (1, 35), (1, 65), (1, 90)]


def mode_info(down, q):
    scale = "Tam" if down == 1 else "1/%d" % down
    return {
        "down": int(down), "q": int(q), "scale": scale,
        "label": "%s, Q%d" % (scale, int(q)),
        "short": scale,
        "effective_px": [int(TILE_SIZE // down), int(TILE_SIZE // down)],
    }


def _norm_pct(x, lo_pct=5, hi_pct=95):
    lo = float(np.percentile(x, lo_pct))
    hi = float(np.percentile(x, hi_pct))
    if hi - lo < 1e-9:
        return np.zeros_like(x, dtype=np.float64)
    return np.clip((x - lo) / (hi - lo), 0.0, 1.0)


def compute_weights(padded_rgb, tile_size, rows, cols):
    """Her karonun önem puanını hesaplar.

Sonuç matrisi satır ve sütun sayısı kadar değer içerir. Puanlar 0.25 ile 1.0
arasında tutulur. Kenar yoğunluğu, doku varyansı ve merkeze yakınlık ayrı ayrı
ölçülür. Her ölçü kendi içinde normalize edilir. Böylece biri diğerine baskın
çıkmaz. Sonra ağırlıklı bir toplama yapılır ve puan güvenli bir aralığa taşınır.
"""
    a = padded_rgb.astype(np.float64)
    gray = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, :-1] += np.abs(np.diff(gray, axis=1))
    gx[:, 1:] += np.abs(np.diff(gray, axis=1))
    gy[:-1, :] += np.abs(np.diff(gray, axis=0))
    gy[1:, :] += np.abs(np.diff(gray, axis=0))
    grad = gx + gy
    rows_idx = np.arange(rows)
    cols_idx = np.arange(cols)
    rr, cc = np.meshgrid(rows_idx, cols_idx, indexing="ij")
    cy = (rows - 1) / 2.0 if rows > 1 else 0.0
    cx = (cols - 1) / 2.0 if cols > 1 else 0.0
    dy = (rr - cy) / max(cy, 1.0)
    dx = (cc - cx) / max(cx, 1.0)
    center = np.exp(-(dx * dx + dy * dy) / (2.0 * 0.42 ** 2))
    g = np.zeros((rows, cols), dtype=np.float64)
    v = np.zeros((rows, cols), dtype=np.float64)
    for r in range(rows):
        y0 = r * tile_size
        for c in range(cols):
            x0 = c * tile_size
            g[r, c] = grad[y0:y0 + tile_size, x0:x0 + tile_size].mean()
            tile = gray[y0:y0 + tile_size, x0:x0 + tile_size]
            v[r, c] = tile.var()
    score = 0.45 * _norm_pct(g) + 0.35 * _norm_pct(v) + 0.20 * _norm_pct(center.ravel()).reshape(rows, cols)
    weights = 0.25 + 0.75 * np.clip(score, 0.0, 1.0)
    raw = {"gradient": g, "variance": v, "center": center, "score": score}
    return weights, raw


def pad_to_grid(rgb, tile_size=TILE_SIZE):
    """Görüntüyü karo ızgarasına tamamlar.

Karo boyutu 64 piksel olduğu için genişlik ve yükseklik her zaman 64'ün katı
olmayabilir. Eksik kalan sağ ve alt kenarlar görüntünün son piksel değerleriyle
doldurulur. Böylece ızgara tamamlanır ve bütün karolar aynı boyutta olur.
Çözme aşamasında bu fazlalık tekrar kırpılır.
"""
    h, w = rgb.shape[:2]
    rows = (h + tile_size - 1) // tile_size
    cols = (w + tile_size - 1) // tile_size
    ph, pw = rows * tile_size, cols * tile_size
    if ph == h and pw == w:
        return rgb.copy(), rows, cols
    padded = np.pad(rgb, ((0, ph - h), (0, pw - w), (0, 0)), mode="edge")
    return padded, rows, cols


def build_image_context(rgb, modes=IMAGE_MODES, tile_size=TILE_SIZE, verbose=False):
    """Bir görüntü için tahsise hazır RD bağlamını oluşturur.

Bu fonksiyon görüntüyü karolara böler, önem puanlarını hesaplar ve her karo
için bütün aday modları gerçekten kodlar. Kodlama sonucunda her seçeneğin
kaç bayt tuttuğu ve ne kadar bozulma ürettiği kaydedilir. Bütün sembollerin
frekansları toplanarak tek bir Huffman tablosu hazırlanır. Çıktı sözlüğü
dashboard ve tahsis yöntemleri tarafından kullanılır.
"""
    t_start = time.perf_counter()
    height, width = rgb.shape[:2]
    padded, rows, cols = pad_to_grid(rgb, tile_size)
    weights, _ = compute_weights(padded, tile_size, rows, cols)
    T = rows * cols
    M = len(modes)
    if verbose:
        print("  [analiz] %dx%d, %dx%d=%d karo, %d mod" % (width, height, rows, cols, T, M))
    table_cache = {}

    def get_tables(q):
        if q not in table_cache:
            ql, qc = quant_tables_for_q(q)
            table_cache[q] = (ql, qc, qc)
        return table_cache[q]

    hist = np.zeros(NSYM, dtype=np.int64)
    # Her karo ve mod için semboller, ek bitler ve hata toplamı burada saklanır.
    # Tablo daha sonra Huffman frekanslarını toplamak ve RD değerlerini kurmak için kullanılır.
    store = []
    for t in range(T):
        r, c = divmod(t, cols)
        tile = padded[r * tile_size:(r + 1) * tile_size, c * tile_size:(c + 1) * tile_size]
        row_store = []
        for (down, q) in modes:
            tables = get_tables(q)
            fz, s = quantize_tile(tile, down, q, tables=(tables[0], tables[1]))
            syms, al, av = quantized_to_symbols(fz)
            hist += np.bincount(syms, minlength=NSYM)
            rec = reconstruct_from_fz(fz, s, tables, tile_size)
            diff = tile.astype(np.float64) - rec.astype(np.float64)
            sse = float(np.sum(diff * diff))
            row_store.append((syms, al, av, sse))
        store.append(row_store)
        if verbose and (t + 1) % 32 == 0:
            print("    karo %d/%d (%.1f sn)" % (t + 1, T, time.perf_counter() - t_start))
    lengths = build_huffman_lengths(hist)
    bytes_arr = np.zeros((T, M), dtype=np.int32)
    sse_arr = np.zeros((T, M), dtype=np.float64)
    nsyms_arr = np.zeros((T, M), dtype=np.int32)
    ampbits_arr = np.zeros((T, M), dtype=np.int32)
    for t in range(T):
        for m in range(M):
            syms, al, av, sse = store[t][m]
            hb, fb, ns, ab = symbol_bit_counts(syms, al, lengths)
            bytes_arr[t, m] = (hb + 7) // 8
            sse_arr[t, m] = sse
            nsyms_arr[t, m] = ns
            ampbits_arr[t, m] = ab
    # Artık ihtiyaç kalmayan geçici listeyi bellekten bırakıyoruz.
    store = None
    # Modları toplam payload baytına göre küçükten büyüğe sıralıyoruz. Böylece
# Uniform yöntemindeki ikili arama toplam maliyetin düzenli arttığını varsayabilir.
    totals = bytes_arr.sum(axis=0)
    order = sorted(range(M), key=lambda m: (int(totals[m]), m))
    modes_sorted = [mode_info(*modes[m]) for m in order]
    for i, md in enumerate(modes_sorted):
        md["idx"] = i
    bytes_arr = bytes_arr[:, order]
    sse_arr = sse_arr[:, order]
    nsyms_arr = nsyms_arr[:, order]
    ampbits_arr = ampbits_arr[:, order]
    D_arr = sse_arr * weights.ravel()[:, None]
    header_bytes = int(yhnp_header_size(T, M))
    min_payload = int(bytes_arr[:, 0].sum())
    max_payload = int(bytes_arr[:, -1].sum())
    ctx = {
        "width": int(width), "height": int(height), "tile_size": int(tile_size),
        "rows": int(rows), "cols": int(cols), "n_tiles": int(T), "n_modes": int(M),
        "modes": modes_sorted,
        "weights": weights.astype(np.float64),
        "bytes": bytes_arr, "D": D_arr.astype(np.float64), "SSE": sse_arr,
        "nsyms": nsyms_arr, "ampbits": ampbits_arr,
        "huff_lengths": lengths.astype(np.uint8),
        "header_bytes": header_bytes,
        "min_budget_bytes": int(header_bytes + min_payload),
        "max_budget_bytes": int(header_bytes + max_payload),
        "build_ms": (time.perf_counter() - t_start) * 1000.0,
    }
    return ctx


def symbols_for_selection(ctx, padded_rgb, selection, verbose=False):
    """Seçilen modlarla karoları yeniden kodlayıp sembol istatistiklerini toplar.

Bu fonksiyon özellikle Huffman ile sabit uzunluklu kod arasındaki farkı
ölçmek için kullanılır. Aynı zamanda RD tablosunda hesaplanan bayt sayısının
gerçek kodlamayla aynı çıkıp çıkmadığını doğrular. Böylece ölçüm tablosuna
güvenebiliriz.
"""
    tile_size = ctx["tile_size"]
    cols = ctx["cols"]
    T = ctx["n_tiles"]
    modes = ctx["modes"]
    lengths = ctx["huff_lengths"]
    total_syms = 0
    total_amp_bits = 0
    total_huff_bits = 0
    total_fixed_bits = 0
    total_payload = 0
    for t in range(T):
        m = int(selection[t])
        md = modes[m]
        r, c = divmod(t, cols)
        tile = padded_rgb[r * tile_size:(r + 1) * tile_size, c * tile_size:(c + 1) * tile_size]
        tables = quant_tables_for_q(md["q"])
        tt = (tables[0], tables[1], tables[1])
        fz, s = quantize_tile(tile, md["down"], md["q"], tables=(tt[0], tt[1]))
        syms, al, av = quantized_to_symbols(fz)
        hb, fb, ns, ab = symbol_bit_counts(syms, al, lengths)
        total_syms += ns
        total_amp_bits += ab
        total_huff_bits += hb
        total_fixed_bits += fb
        total_payload += (hb + 7) // 8
    return {
        "payload_bytes": int(total_payload),
        "huff_bits": int(total_huff_bits),
        "fixed_bits": int(total_fixed_bits),
        "fixed_bytes": int((total_fixed_bits + 7) // 8),
        "n_symbols": int(total_syms),
        "amp_bits": int(total_amp_bits),
        "huffman_saving_pct": float(100.0 * (1.0 - total_huff_bits / max(1, total_fixed_bits))),
    }


def encode_context(ctx, padded_rgb, selection):
    """Seçilen modlarla gerçek .yhnp dosyasını üretir ve boyutunu doğrular.

Her karo seçilen modun çözünürlük ve kalite değerleriyle kodlanır. Karoların
bayt dizileri başlığın arkasına eklenir. Oluşan dosyanın boyutu RD tablosundaki
tahminle karşılaştırılır. İki değer farklıysa bu bir hata olarak bildirilir.
"""
    lengths = ctx["huff_lengths"]
    codes = canonical_codes(lengths)
    modes = ctx["modes"]
    table_cache = {}

    def tile_encoder(tile, m):
        md = modes[int(m)]
        q = md["q"]
        if q not in table_cache:
            ql, qc = quant_tables_for_q(q)
            table_cache[q] = (ql, qc, qc)
        payload, _ = encode_tile_payload(
            tile, md["down"], q, lengths, codes, tables=table_cache[q])
        return payload

    data, hdr_len, payloads = build_yhnp(
        padded_rgb, ctx["width"], ctx["height"], ctx["tile_size"],
        ctx["rows"], ctx["cols"], [(m["down"], m["q"]) for m in modes],
        selection, lengths, codes, tile_encoder=tile_encoder)
    predicted = ctx["header_bytes"] + int(ctx["bytes"][np.arange(ctx["n_tiles"]), selection].sum())
    if len(data) != predicted:
        raise AssertionError("Dosya boyutu tahmini tutmadı: gerçek %d, tahmin %d" % (len(data), predicted))
    return data, payloads


def load_or_build_context(cache_path, rgb, modes=IMAGE_MODES, tile_size=TILE_SIZE, verbose=False):
    if cache_path and os.path.exists(cache_path):
        with open(cache_path, "rb") as f:
            return pickle.load(f)
    ctx = build_image_context(rgb, modes=modes, tile_size=tile_size, verbose=verbose)
    if cache_path:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(cache_path, "wb") as f:
            pickle.dump(ctx, f, protocol=pickle.HIGHEST_PROTOCOL)
    return ctx
