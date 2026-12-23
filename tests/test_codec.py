"""Codec ve kalite metriklerinin doğruluğunu sınayan testler.

Burada Huffman kodlarının geçerli olduğu, bir karonun kodlanıp çözüldüğünde
aynı katsayıları geri verdiği ve .yhnp dosya yapısının doğru kurulduğu kontrol
edilir. Metriklerin de bilinen temel özellikleri sağlaması beklenir. Testleri
çalıştırmak için python3 tests/test_codec.py komutunu kullanabilirsiniz.
"""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import codec
from codec import (
    NSYM, quant_tables_for_q, quantize_tile, reconstruct_from_fz,
    quantized_to_symbols, build_huffman_lengths, canonical_codes,
    symbol_bit_counts, encode_symbol_stream, decode_tile_from_stream,
    build_decode_table, build_yhnp, parse_yhnp, yhnp_header_size,
    quant_tables_for_q, TILE_SIZE,
)
from metrics import psnr, ssim, wpsnr


def _huff_for(tile, modes):
    hist = np.zeros(NSYM, dtype=np.int64)
    items = []
    for (d, q) in modes:
        fz, s = quantize_tile(tile, d, q)
        syms, al, av = quantized_to_symbols(fz)
        hist += np.bincount(syms, minlength=NSYM)
        tt = quant_tables_for_q(q)
        rec = reconstruct_from_fz(fz, s, (tt[0], tt[1], tt[1]))
        items.append((d, q, fz, s, syms, al, av, rec))
    lengths = build_huffman_lengths(hist)
    codes = canonical_codes(lengths)
    return lengths, codes, items


def test_metrics():
    rng = np.random.default_rng(3)
    a = rng.integers(0, 256, (48, 64, 3), dtype=np.uint8)
    assert psnr(a, a) == 100.0
    assert abs(ssim(a, a) - 1.0) < 1e-9
    b = np.clip(a.astype(np.int16) + 5, 0, 255).astype(np.uint8)
    assert 0 < psnr(a, b) < 50
    assert 0 < ssim(a, b) <= 1.0
    w = np.ones((1, 1))
    assert wpsnr(a[:8, :8], a[:8, :8], w, 8) == 100.0
    print("[PASS] metrikler (PSNR/SSIM/WPSNR)")


def test_quant_and_huffman():
    ql30, qc30 = quant_tables_for_q(30)
    ql90, qc90 = quant_tables_for_q(90)
    assert ql30.min() >= ql90.min() and ql30.sum() > ql90.sum()
    # Huffman: tüm semboller tanımlı, kodlar prefix-free
    rng = np.random.default_rng(1)
    tile = rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)
    lengths, codes, _ = _huff_for(tile, [(8, 30), (1, 92)])
    assert lengths.min() >= 1
    pairs = sorted((int(lengths[s]), codes[s], s) for s in range(NSYM))
    for i in range(len(pairs) - 1):
        l1, c1, _ = pairs[i]
        l2, c2, _ = pairs[i + 1]
        assert (c2 >> (l2 - l1)) != c1, "prefix çakışması"
        assert c1 < (1 << l1) and c2 < (1 << l2)
    print("[PASS] kuantizasyon tabloları + Huffman prefix-free")


def test_tile_roundtrip():
    rng = np.random.default_rng(7)
    tile = rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)
    tile[:24, :32] = 120  # düz alan
    modes = [(8, 30), (4, 55), (2, 70), (1, 92)]
    lengths, codes, items = _huff_for(tile, modes)
    dec_table, max_len = build_decode_table(lengths, codes)
    present = set(int(x) for x in np.unique(lengths))
    psnrs = []
    for (d, q, fz, s, syms, al, av, rec) in items:
        assert len(syms) == len(al) == len(av)
        hb, fb, ns, ab = symbol_bit_counts(syms, al, lengths)
        payload = encode_symbol_stream(syms, al, av, lengths, codes)
        assert len(payload) == (hb + 7) // 8
        assert len(encode_symbol_stream(syms, al, av, lengths, codes)) == len(payload)
        tt = quant_tables_for_q(q)
        rec2, consumed, fz2 = decode_tile_from_stream(
            payload, 0, d, (tt[0], tt[1], tt[1]), dec_table, present, max_len, return_coeffs=True)
        assert consumed == len(payload)
        assert np.array_equal(rec, rec2)
        assert all(np.array_equal(a, b) for a, b in zip(fz, fz2))
        psnrs.append(psnr(tile, rec2))
    assert psnrs[-1] > psnrs[0]
    print("[PASS] karo roundtrip (gerçek bit akışı -> decoder), PSNR Q30=%.2f Q92=%.2f" % (psnrs[0], psnrs[-1]))


def test_yhnp_container():
    rng = np.random.default_rng(11)
    h, w = 70, 130  # 64'ün katı değil: dolgu + kırpma testi
    padded = rng.integers(0, 256, (128, 192, 3), dtype=np.uint8)
    # gerçek görüntüyü padded içine yerleştir
    padded[:h, :w] = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
    rows, cols = 2, 3
    modes = [(8, 30), (1, 75), (1, 92)]
    # Huffman tablosunu karolardan üret
    hist = np.zeros(NSYM, dtype=np.int64)
    for r in range(rows):
        for c in range(cols):
            tile = padded[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64]
            for (d, q) in modes:
                fz, s = quantize_tile(tile, d, q)
                syms, al, av = quantized_to_symbols(fz)
                hist += np.bincount(syms, minlength=NSYM)
    lengths = build_huffman_lengths(hist)
    codes = canonical_codes(lengths)
    selection = [2 if (i % 3 == 0) else (1 if i % 3 == 1 else 0) for i in range(rows * cols)]

    def tile_encoder(tile, m):
        d, q = modes[int(m)]
        fz, s = quantize_tile(tile, d, q)
        syms, al, av = quantized_to_symbols(fz)
        return encode_symbol_stream(syms, al, av, lengths, codes)

    data, hdr_len, payloads = build_yhnp(
        padded, w, h, 64, rows, cols, modes, selection, lengths, codes, tile_encoder=tile_encoder)
    assert data[:4] == b"YHNP"
    assert hdr_len == yhnp_header_size(rows * cols, len(modes))
    assert len(data) == hdr_len + sum(len(p) for p in payloads)
    dec, info = parse_yhnp(data)
    assert dec.shape == (h, w, 3)
    assert info["header_bytes"] == hdr_len
    assert info["selection"] == selection
    assert len(info["payload_sizes"]) == rows * cols
    assert sum(info["payload_sizes"]) == sum(len(p) for p in payloads)
    assert psnr(padded[:h, :w], dec) > 15
    print("[PASS] .yhnp kapsayıcı: başlık=%d B, toplam=%d B, PSNR=%.2f" %
          (hdr_len, len(data), psnr(padded[:h, :w], dec)))


if __name__ == "__main__":
    test_metrics()
    test_quant_and_huffman()
    test_tile_roundtrip()
    test_yhnp_container()
    print("\nTÜM CODEC TESTLERİ GEÇTİ")
