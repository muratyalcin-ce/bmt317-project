"""Mini-JPEG tarzı, kendi yazdığımız blok tabanlı codec (.bmb).

Akış (her karo için):
  RGB -> (isteğe bağlı küçültme) -> YCbCr 4:4:4 -> 8x8 bloklar
      -> 2B DCT (F = C f C^T) -> Q ile ölçekli kuantizasyon -> zigzag
      -> sıfır koşusu RLE -> kanonik Huffman -> byte hizalı bit akışı

Neden kendi codec'imiz?
  Yönerge "algoritmaların temel mantığı öğrenciler tarafından kodlanmalı"
  diyor. Ayrıca gerçek bir .bmb dosyası üretip decoder ile geri açarak
  ölçüm yapmak demoyu inandırıcı kılıyor. Hazır JPEG kütüphanesi yalnızca
  harici referans deneyinde kullanılıyor (bkz. benchmark.py).

Tasarım kararları:
  - Huffman tablosu TÜM karolar ve TÜM modlar üzerinden bir kez üretilir
    (statik). Böylece her mod için aynı tablo geçerli olur ve RD tablosundaki
    bit sayıları kesindir. Tablo .bmb başlığında saklanır.
  - Her karo bit akışı byte'a hizalanır. Birkaç bit israf eder ama karo
    boyutları kesin toplanabilir olur; bütçe garantisi için bilinçli tercih.
  - Tüm 194 sembole sahte frekans 1 verilir; böylece hiçbir sembolün kodu
    tanımsız kalmaz ve tablo her görüntüde eksiksiz çalışır.
"""
import heapq
import math
import struct
import numpy as np

TILE_SIZE = 64
NSYM = 194
DC_MAX = 15          # DC kategori sembolleri 0..15
AC_BASE = 16         # AC sembolleri 16..191: run(0..15) x size(1..11)
EOB = 192
ZRL = 193
MAX_AC_SIZE = 11

# Standart JPEG kuantizasyon tabanları (ITU-T T.81, Ek K)
QUANT_LUMA = np.array([
    [16, 11, 10, 16, 24, 40, 51, 61],
    [12, 12, 14, 19, 26, 58, 60, 55],
    [14, 13, 16, 24, 40, 57, 69, 56],
    [14, 17, 22, 29, 51, 87, 80, 62],
    [18, 22, 37, 56, 68, 109, 103, 77],
    [24, 35, 55, 64, 81, 104, 113, 92],
    [49, 64, 78, 87, 103, 121, 120, 101],
    [72, 92, 95, 98, 112, 100, 103, 99],
], dtype=np.float64)

QUANT_CHROMA = np.array([
    [17, 18, 24, 47, 99, 99, 99, 99],
    [18, 21, 26, 66, 99, 99, 99, 99],
    [24, 26, 56, 99, 99, 99, 99, 99],
    [47, 66, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
], dtype=np.float64)

# Zigzag tarama sırası: tarama indeksi -> satır-major (0..63) indeks
ZIGZAG = np.array([
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
], dtype=np.int64)


def _make_dct_matrix():
    c = np.zeros((8, 8), dtype=np.float64)
    for u in range(8):
        alpha = math.sqrt(1.0 / 8.0) if u == 0 else math.sqrt(2.0 / 8.0)
        for x in range(8):
            c[u, x] = alpha * math.cos((2 * x + 1) * u * math.pi / 16.0)
    return c


DCT_MAT = _make_dct_matrix()
DCT_T = DCT_MAT.T


# --------------------------------------------------------------------------
# Kuantizasyon tabloları
# --------------------------------------------------------------------------
def scaled_quant_table(q, chroma=False):
    """JPEG kalite Q (1..100) -> ölçekli kuantizasyon tablosu (8x8)."""
    base = QUANT_CHROMA if chroma else QUANT_LUMA
    q = float(min(100, max(1, q)))
    if q < 50:
        scale = 5000.0 / q
    else:
        scale = 200.0 - 2.0 * q
    table = np.floor((base * scale + 50.0) / 100.0)
    return np.clip(table, 1.0, 255.0)


def quant_tables_for_q(q):
    return scaled_quant_table(q, False), scaled_quant_table(q, True)


# --------------------------------------------------------------------------
# Renk dönüşümü ve yeniden boyutlandırma
# --------------------------------------------------------------------------
def rgb_to_ycbcr(rgb):
    """RGB (0..255, float) -> YCbCr (float). JFIF tam aralık."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return np.stack([y, cb, cr], axis=-1)


def ycbcr_to_rgb(ycc):
    y, cb, cr = ycc[..., 0], ycc[..., 1] - 128.0, ycc[..., 2] - 128.0
    r = y + 1.402 * cr
    g = y - 0.344136 * cb - 0.714136 * cr
    b = y + 1.772 * cb
    return np.stack([r, g, b], axis=-1)


def downscale_tile(tile, down):
    """Kutulu (box) ortalama ile 64x64 -> 64/down. down: 1,2,4,8."""
    if down == 1:
        return np.asarray(tile, dtype=np.float64)
    s = tile.shape[0] // down
    return tile.reshape(s, down, s, down, 3).mean(axis=(1, 3))


def upsample_tile(img, target=64):
    """Bilinear yukarı ölçekleme (s x s -> target x target). Decoder da aynı
    fonksiyonu kullanır; böylece RD tablosundaki bozulma gerçek decode ile
    birebir aynı olur."""
    s = img.shape[0]
    if s == target:
        return img
    coords = (np.arange(target, dtype=np.float64) + 0.5) * (s / float(target)) - 0.5
    coords = np.clip(coords, 0.0, s - 1.0)
    i0 = np.floor(coords).astype(np.int64)
    i1 = np.minimum(i0 + 1, s - 1)
    w = coords - i0
    tmp = img[i0, :, :] * (1.0 - w)[:, None, None] + img[i1, :, :] * w[:, None, None]
    out = tmp[:, i0, :] * (1.0 - w)[None, :, None] + tmp[:, i1, :] * w[None, :, None]
    return out


# --------------------------------------------------------------------------
# DCT + kuantizasyon + yeniden kurma
# --------------------------------------------------------------------------
def _to_blocks(plane):
    """(s,s) -> (n,8,8) blok dizisi (bloklar satır-satır)."""
    s = plane.shape[0]
    nb = s // 8
    return plane.reshape(nb, 8, nb, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)


def _from_blocks(blocks, s):
    nb = s // 8
    return blocks.reshape(nb, nb, 8, 8).transpose(0, 2, 1, 3).reshape(s, s)


def dct_blocks(blocks):
    """2B DCT: F = C f C^T (blok dizisi üzerinde vektörize)."""
    return DCT_MAT @ blocks @ DCT_T


def idct_blocks(blocks):
    return DCT_T @ blocks @ DCT_MAT


def quantize_tile(tile, down, q, tables=None):
    """Karo -> (3 kanal için zigzag sıralı kuantize katsayılar, küçük boyut).

    Fz: int16, şekil (n_blok, 64), zigzag taranmış sırada.
    """
    small = downscale_tile(tile, down)          # float RGB, s x s x 3
    s = small.shape[0]
    ycc = rgb_to_ycbcr(small) - 128.0
    if tables is None:
        ql, qc = quant_tables_for_q(q)
    elif len(tables) == 2:
        ql, qc = tables
    else:
        # (luma, chroma, chroma) biçimi de kabul edilir
        ql, qc = tables[0], tables[1]
    tables_ch = (ql, qc, qc)
    out = []
    for ch in range(3):
        blocks = _to_blocks(ycc[..., ch])
        coeff = dct_blocks(blocks)
        qd = coeff / tables_ch[ch][None, :, :]
        qz = np.rint(qd).astype(np.int16)       # (n,8,8) satır-major
        n = qz.shape[0]
        flat = qz.reshape(n, 64)
        out.append(flat[:, ZIGZAG].copy())      # zigzag sıralı
    return out, s


def reconstruct_from_fz(fz_channels, s, tables, target=TILE_SIZE):
    """Kuantize katsayılardan (decoder ile aynı yol) RGB karo üretir.

    Dönüş: uint8 (target, target, 3). Kuantize katsayılar kayıpsız geri
    yüklendiği için bu çıktı, gerçek bit akışından decode edilenle aynıdır.
    """
    ycc = np.zeros((s, s, 3), dtype=np.float64)
    for ch in range(3):
        fz = fz_channels[ch]
        n = fz.shape[0]
        flat = np.zeros((n, 64), dtype=np.float64)
        flat[:, ZIGZAG] = fz
        qz = flat.reshape(n, 8, 8)
        deq = qz * tables[ch][None, :, :]
        blocks = idct_blocks(deq)
        plane = _from_blocks(blocks, s) + 128.0
        ycc[..., ch] = plane
    rgb = ycbcr_to_rgb(ycc)
    rgb = upsample_tile(rgb, target)
    return np.clip(np.rint(rgb), 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------
# Sembol üretimi (RLE) ve Huffman
# --------------------------------------------------------------------------
def quantized_to_symbols(fz_channels):
    """Zigzag kuantize katsayılar -> (semboller, ek bit uzunlukları, ek bit değerleri).

    DC: ardışık bloklar arası fark (kanal başına, karo başında sıfırlanır).
    AC: sıfır koşusu + sıfır olmayan katsayının bit uzunluğu (JPEG tarzı).
    """
    syms = []
    amp_lens = []
    amp_vals = []

    def emit(sym, alen=0, aval=0):
        # üç dizi her zaman paraleldir: her sembol için bir ek-bit kaydı
        syms.append(sym)
        amp_lens.append(alen)
        amp_vals.append(aval)

    for fz in fz_channels:
        prev_dc = 0
        for row in fz.tolist():
            dc = row[0]
            diff = dc - prev_dc
            prev_dc = dc
            s = abs(diff).bit_length()
            if s > DC_MAX:
                raise ValueError("DC kategori sınırı aşıldı")
            if s:
                emit(s, s, diff if diff > 0 else diff + (1 << s) - 1)
            else:
                emit(0)
            zeros = 0
            last_nonzero = 0
            for k in range(1, 64):
                a = row[k]
                if a == 0:
                    zeros += 1
                else:
                    last_nonzero = k
                    while zeros >= 16:
                        emit(ZRL)
                        zeros -= 16
                    sz = abs(a).bit_length()
                    if sz > MAX_AC_SIZE:
                        raise ValueError("AC kategori sınırı aşıldı: %d" % sz)
                    emit(AC_BASE + zeros * MAX_AC_SIZE + (sz - 1), sz,
                         a if a > 0 else a + (1 << sz) - 1)
                    zeros = 0
            if last_nonzero < 63:
                # blok sonunda hâlâ sıfır varsa (veya hiç AC yoksa) EOB
                emit(EOB)
    return (np.asarray(syms, dtype=np.uint16),
            np.asarray(amp_lens, dtype=np.uint8),
            np.asarray(amp_vals, dtype=np.uint16))


def build_huffman_lengths(freqs, nsym=NSYM):
    """Kanonik Huffman kod uzunlukları (min-heap ile greedy birleştirme).

    Her sembole en az 1 sahte frekans eklenir; tanımsız sembol kalmaz.
    """
    heap = []
    counter = 0
    for s in range(nsym):
        f = int(freqs[s]) + 1
        heapq.heappush(heap, (f, counter, s))
        counter += 1
    # Ağaç düğümleri: yaprak -> negatif olmayan sembol; iç düğüm -> (sol, sağ)
    left = {}
    right = {}
    next_id = nsym
    while len(heap) > 1:
        f1, _, a = heapq.heappop(heap)
        f2, _, b = heapq.heappop(heap)
        left[next_id] = a
        right[next_id] = b
        heapq.heappush(heap, (f1 + f2, counter, next_id))
        counter += 1
        next_id += 1
    root = heap[0][2]
    lengths = np.zeros(nsym, dtype=np.int32)
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        if node < nsym:
            lengths[node] = max(1, depth)
        else:
            stack.append((left[node], depth + 1))
            stack.append((right[node], depth + 1))
    return lengths.astype(np.uint8)


def canonical_codes(lengths):
    """Kanonik Huffman kod değerleri (uzunluğa göre sıralı, artan kod)."""
    n = len(lengths)
    order = sorted(range(n), key=lambda s: (int(lengths[s]), s))
    codes = [0] * n
    code = 0
    prev_len = 0
    for s in order:
        ln = int(lengths[s])
        code <<= (ln - prev_len)
        codes[s] = code
        code += 1
        prev_len = ln
    return codes


def build_decode_table(lengths, codes):
    """(uzunluk, kod) -> sembol sözlüğü ve en uzun kod uzunluğu."""
    table = {}
    max_len = 1
    for s in range(len(lengths)):
        ln = int(lengths[s])
        table[(ln, codes[s])] = s
        if ln > max_len:
            max_len = ln
    return table, max_len


def symbol_bit_counts(syms, amp_lens, lengths):
    """Bir karo/mod için kesin bit sayıları (Huffman ve 8 bit sabit kod)."""
    lentab = np.asarray(lengths, dtype=np.int64)
    huff_bits = int(lentab[np.asarray(syms, dtype=np.int64)].sum()) + int(np.asarray(amp_lens, dtype=np.int64).sum())
    amp_bits = int(np.asarray(amp_lens, dtype=np.int64).sum())
    n_syms = int(len(syms))
    fixed_bits = n_syms * 8 + amp_bits
    return huff_bits, fixed_bits, n_syms, amp_bits


def encode_symbol_stream(syms, amp_lens, amp_vals, lengths, codes):
    """Sembol dizisini byte hizalı Huffman bit akışına yazar."""
    out = bytearray()
    acc = 0
    nbits = 0
    for sym, alen, aval in zip(syms.tolist(), amp_lens.tolist(), amp_vals.tolist()):
        ln = int(lengths[sym])
        acc = (acc << ln) | codes[sym]
        nbits += ln
        while nbits >= 8:
            nbits -= 8
            out.append((acc >> nbits) & 0xFF)
        if alen:
            acc = (acc << alen) | int(aval)
            nbits += alen
            while nbits >= 8:
                nbits -= 8
                out.append((acc >> nbits) & 0xFF)
        # acc'yi sadece kalan bitlerle sınırla (büyümeyi önle)
        if nbits:
            acc &= (1 << nbits) - 1
        else:
            acc = 0
    if nbits:
        out.append((acc << (8 - nbits)) & 0xFF)
    return bytes(out)


def _decode_symbol(data, bitpos, dec_table, lengths_present, max_len):
    """Bit akışından tek Huffman sembolü okur. Dönüş: (sembol, yeni_bitpos)."""
    code = 0
    for ln in range(1, max_len + 1):
        if bitpos >= len(data) * 8:
            raise ValueError("Bit akışı beklenmedik şekilde bitti")
        byte = data[bitpos >> 3]
        bit = (byte >> (7 - (bitpos & 7))) & 1
        bitpos += 1
        code = (code << 1) | bit
        if ln in lengths_present:
            sym = dec_table.get((ln, code))
            if sym is not None:
                return sym, bitpos
    raise ValueError("Geçersiz Huffman kodu")


def _read_bits(data, bitpos, n):
    val = 0
    for _ in range(n):
        if bitpos >= len(data) * 8:
            raise ValueError("Bit akışı beklenmedik şekilde bitti")
        byte = data[bitpos >> 3]
        val = (val << 1) | ((byte >> (7 - (bitpos & 7))) & 1)
        bitpos += 1
    return val, bitpos


def _sign_extend(val, size):
    # JPEG tarzı işaret genişletme: küçük yarı negatif değerleri temsil eder
    if val < (1 << (size - 1)):
        return val - (1 << size) + 1
    return val


def decode_tile_from_stream(data, offset, down, tables, dec_table, lengths_present, max_len, target=TILE_SIZE,
                            return_coeffs=False):
    """Byte hizalı karo akışını çözer. Dönüş: (RGB karo uint8, sonraki_offset)."""
    s = target // down
    nb = (s // 8) * (s // 8)
    bitpos = offset * 8
    fz_channels = []
    for ch in range(3):
        prev_dc = 0
        rows = np.zeros((nb, 64), dtype=np.int16)
        for b in range(nb):
            sym, bitpos = _decode_symbol(data, bitpos, dec_table, lengths_present, max_len)
            if sym > DC_MAX:
                raise ValueError("DC sembolü beklenmiyordu")
            size = sym
            if size:
                bits, bitpos = _read_bits(data, bitpos, size)
                diff = _sign_extend(bits, size)
            else:
                diff = 0
            prev_dc += diff
            row = rows[b]
            row[0] = prev_dc
            pos = 1
            while pos < 64:
                sym, bitpos = _decode_symbol(data, bitpos, dec_table, lengths_present, max_len)
                if sym == EOB:
                    break
                if sym == ZRL:
                    pos += 16
                    if pos > 64:
                        raise ValueError("ZRL blok sonunu aştı")
                    continue
                idx = sym - AC_BASE
                run = idx // MAX_AC_SIZE
                size = (idx % MAX_AC_SIZE) + 1
                pos += run
                if pos >= 64:
                    raise ValueError("AC koşusu blok sonunu aştı")
                bits, bitpos = _read_bits(data, bitpos, size)
                row[pos] = _sign_extend(bits, size)
                pos += 1
        fz_channels.append(rows)
    new_offset = (bitpos + 7) // 8
    tile = reconstruct_from_fz(fz_channels, s, tables, target)
    if return_coeffs:
        return tile, new_offset, fz_channels
    return tile, new_offset


def encode_tile_payload(tile, down, q, lengths, codes, tables=None):
    """Tek karoyu kodlayıp byte hizalı payload döndürür."""
    tt = tables if tables is not None else quant_tables_for_q(q)
    fz, s = quantize_tile(tile, down, q, tt)
    syms, al, av = quantized_to_symbols(fz)
    payload = encode_symbol_stream(syms, al, av, lengths, codes)
    return payload, (syms, al, av, fz, s)


# --------------------------------------------------------------------------
# .bmb kapsayıcısı
# --------------------------------------------------------------------------
MAGIC = b"BMB1"
_FIXED_HDR = struct.Struct("<4sBHHBBBB")  # magic, ver, w, h, tile, cols, rows, n_modes


def bmb_header_size(n_tiles, n_modes):
    return _FIXED_HDR.size + 2 * n_modes + NSYM + 2 * n_tiles


def build_bmb(padded_rgb, width, height, tile_size, rows, cols, mode_specs, selection,
              lengths, codes, tile_encoder=None):
    """Gerçek .bmb dosya baytlarını üretir.

    mode_specs: [(down, q), ...]; selection: karo başına mod indeksi (rows*cols).
    tile_encoder(tile_rgb, mode_index) -> payload bytes (pipeline tarafından
    önbellekli sembollerle verilebilir).
    """
    n_tiles = rows * cols
    n_modes = len(mode_specs)
    hdr = _FIXED_HDR.pack(MAGIC, 1, int(width), int(height), int(tile_size), int(cols), int(rows), n_modes)
    hdr += b"".join(struct.pack("<BB", int(d), int(q)) for d, q in mode_specs)
    hdr += bytes(int(x) for x in lengths)
    hdr += b"".join(struct.pack("<H", int(m)) for m in selection)
    payloads = []
    for idx in range(n_tiles):
        r, c = divmod(idx, cols)
        tile = padded_rgb[r * tile_size:(r + 1) * tile_size, c * tile_size:(c + 1) * tile_size]
        m = int(selection[idx])
        payloads.append(tile_encoder(tile, m))
    return hdr + b"".join(payloads), len(hdr), payloads


def parse_bmb(data, return_payloads=False):
    """Kendi ürettiğimiz .bmb dosyasını çözer."""
    if len(data) < _FIXED_HDR.size:
        raise ValueError("Dosya çok kısa")
    magic, ver, width, height, tile_size, cols, rows, n_modes = _FIXED_HDR.unpack_from(data, 0)
    if magic != MAGIC or ver != 1:
        raise ValueError("Geçersiz .bmb başlığı")
    pos = _FIXED_HDR.size
    mode_specs = []
    for _ in range(n_modes):
        d, q = struct.unpack_from("<BB", data, pos)
        pos += 2
        mode_specs.append((int(d), int(q)))
    lengths = np.frombuffer(data, dtype=np.uint8, count=NSYM, offset=pos).astype(np.int32)
    pos += NSYM
    n_tiles = rows * cols
    selection = list(struct.unpack_from("<%dH" % n_tiles, data, pos))
    pos += 2 * n_tiles
    header_bytes = pos
    codes = canonical_codes(lengths)
    dec_table, max_len = build_decode_table(lengths, codes)
    lengths_present = set(int(x) for x in np.unique(lengths))
    # mod başına kuantizasyon tabloları ve yeniden kullanılabilir decode verisi
    mode_tables = {}
    for mi, (d, q) in enumerate(mode_specs):
        if (d, q) not in mode_tables:
            ql, qc = quant_tables_for_q(q)
            mode_tables[(d, q)] = (ql, qc, qc)
    padded_h, padded_w = rows * tile_size, cols * tile_size
    out = np.zeros((padded_h, padded_w, 3), dtype=np.uint8)
    payload_sizes = []
    for idx in range(n_tiles):
        r, c = divmod(idx, cols)
        d, q = mode_specs[selection[idx]]
        start = pos
        tile, pos = decode_tile_from_stream(
            data, pos, d, mode_tables[(d, q)], dec_table, lengths_present, max_len, tile_size)
        out[r * tile_size:(r + 1) * tile_size, c * tile_size:(c + 1) * tile_size] = tile
        payload_sizes.append(pos - start)
    image = out[:height, :width].copy()
    info = {
        "width": width, "height": height, "tile_size": tile_size,
        "cols": cols, "rows": rows, "mode_specs": mode_specs,
        "selection": selection, "huff_lengths": lengths, "header_bytes": header_bytes,
        "payload_sizes": payload_sizes, "padded_rgb": out if return_payloads else None,
    }
    return image, info
