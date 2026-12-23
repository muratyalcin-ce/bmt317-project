"""Kısa video klipleri için bütçe paylaşımını ve kodlamayı yürütür.

Bu dosya gerçek bir video codec'i değil, projenin video üzerindeki mantığını
gösteren çevrimdışı bir düzenek. Kareler tek tek kodlanır. Hareket telafisi
ve kareler arası artık kodlama yoktur. Amaç bütçenin zaman içinde ve kare
içindeki karolar arasında nasıl paylaştırıldığını göstermektir.

Çalışma sırası şöyledir. Önce video kareleri okunur. Bir kare önceki kareyle
neredeyse aynıysa hiç kodlanmaz ve yalnızca bir baytlık atlama işareti alır.
Buna skip denir. Normal kareler için karo önem puanları ve RD tabloları
çıkarılır. Bütün kareler aynı Huffman tablosunu kullanır. Böylece dosya
başlığı tekrar tekrar taşınmaz.

Zamansal bütçe dağıtımında her karenin karmaşıklığına ve hareketine bakılır.
Bu değerler birkaç karelik hareketli ortalamayla yumuşatılır. Amaç kareden
kareye ani kalite sıçramalarını önlemektir. Her kareye önce en az bir pay
ayrılır. Artan bütçe önem puanına göre paylaştırılır ve sonra kare içinde
Lagrangian RDO ile karolara dağıtılır. Uniform yöntem ise karşılaştırma için
karelere eşit bütçe verir ve her kareye tek mod uygular.

Gerçek sıkıştırılmış çıktı .yhnv uzantılı kendi bit akışımızdır. İzleme
kolaylığı için ayrıca mp4 kopyası üretilir. Ancak raporda ve ölçümlerde
kullanılan dosya boyutu her zaman .yhnv akışının bayt sayısıdır.
"""
import json
import math
import os
import pickle
import struct
import subprocess
import time
import numpy as np
from PIL import Image

import config
from analysis import (
    VIDEO_MODES, mode_info, compute_weights, pad_to_grid,
)
from codec import (
    NSYM, quantize_tile, quantized_to_symbols, reconstruct_from_fz,
    build_huffman_lengths, canonical_codes, symbol_bit_counts,
    build_decode_table, decode_tile_from_stream, quant_tables_for_q,
    encode_tile_payload,
)
from allocators import uniform_bs, lagrangian, build_hulls, greedy
from metrics import psnr, ssim

VIDEO_CTX_PATH = os.path.join(config.VIDEO_CACHE_DIR, "video_rd.pkl")
_FRAMES_MEM = None

# Video akışının başında yer alan sabit başlık. Dosya imzası, sürüm, görüntü
# boyutu, kare hızı, kare sayısı ve karo ızgarası gibi bilgileri taşır.
V_HDR = struct.Struct("<4sBHHBBBBBB")
VMAGIC = b"YHNV"


def _ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def load_frames():
    """Klip karelerini bellekte kullanılabilir bir diziye yükler.

Kareler önce hazırlanmış npy dosyasından okunur. Bu dosya yoksa klip ffmpeg
ile ham RGB karelere ayrılır. Kareler uint8 türünde ve N x H x W x 3
boyutundadır. Bir kez yüklendikten sonra aynı süreç içinde tekrar okunmaz.
"""
    global _FRAMES_MEM
    if _FRAMES_MEM is not None:
        return _FRAMES_MEM
    npy = os.path.join(config.VIDEO_CACHE_DIR, "src_frames.npy")
    if os.path.exists(npy):
        _FRAMES_MEM = np.load(npy)
        return _FRAMES_MEM
    # Hazır npy dosyası bulunamazsa klibi ffmpeg ile ham RGB kareler halinde okuyoruz.
    v = config.VIDEO
    path = os.path.join(config.ASSET_DIR, v["file"])
    cmd = [_ffmpeg_exe(), "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
    arr = np.frombuffer(raw, dtype=np.uint8)
    frames = arr.reshape(-1, v["height"], v["width"], 3).copy()
    _FRAMES_MEM = frames
    return frames


def pad_frame(frame, tile_size=64):
    padded, _, _ = pad_to_grid(frame, tile_size)
    return padded


def _frame_diffs(frames):
    diffs = [0.0]
    for i in range(1, len(frames)):
        a = frames[i].astype(np.int16)
        b = frames[i - 1].astype(np.int16)
        diffs.append(float(np.abs(a - b).mean()))
    return diffs


def _smooth_moving_average(x, window=5):
    x = np.asarray(x, dtype=np.float64)
    r = window // 2
    p = np.pad(x, (r, r), mode="edge")
    out = np.zeros_like(x)
    for i in range(len(x)):
        out[i] = p[i:i + window].mean()
    return out


def _norm01(x):
    x = np.asarray(x, dtype=np.float64)
    lo, hi = float(x.min()), float(x.max())
    if hi - lo < 1e-9:
        return np.zeros_like(x)
    return (x - lo) / (hi - lo)


def _pad_gradient_mean(frame):
    a = frame.astype(np.float64)
    gray = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    gx = np.abs(np.diff(gray, axis=1)).mean()
    gy = np.abs(np.diff(gray, axis=0)).mean()
    return float(gx + gy)


def build_video_context(force=False, verbose=False):
    """Video için gereken bütün ölçüm verilerini hazırlar.

Normal karelerin her biri için karo ağırlıkları ve RD tabloları çıkarılır.
Bütün karelerin sembolleri tek bir frekans tablosunda toplanır. Böylece
video boyunca aynı Huffman kodları kullanılır. Ayrıca karelerin karmaşıklık
ve hareket değerleri hesaplanır. Bu değerler hareketli ortalamayla yumuşatılıp
zamansal bütçe paylaşımına hazır hale getirilir. Sonuçlar diskteki bir pickle
dosyasında saklanır ki demo sırasında tekrar hesaplanmasın.
"""
    if not force and os.path.exists(VIDEO_CTX_PATH):
        with open(VIDEO_CTX_PATH, "rb") as f:
            return pickle.load(f)
    t0 = time.perf_counter()
    v = config.VIDEO
    frames = load_frames()
    N, H, W, _ = frames.shape
    ts = v["tile_size"]
    rows = int(math.ceil(H / ts))
    cols = int(math.ceil(W / ts))
    T = rows * cols
    M = len(VIDEO_MODES)
    diffs = _frame_diffs(frames)
    skip = [bool(i > 0 and diffs[i] < v["skip_diff_threshold"]) for i in range(N)]
    normal = [i for i in range(N) if not skip[i]]
    complexity = [_pad_gradient_mean(frames[i]) for i in range(N)]
    if verbose:
        print("[video] %d kare, %d normal, %d skip, %dx%d=%d karo, %d mod" %
              (N, len(normal), N - len(normal), rows, cols, T, M))
    table_cache = {}

    def get_tables(q):
        if q not in table_cache:
            ql, qc = quant_tables_for_q(q)
            table_cache[q] = (ql, qc, qc)
        return table_cache[q]

    hist = np.zeros(NSYM, dtype=np.int64)
    store = {}
    frame_meta = [None] * N
    for i in range(N):
        if skip[i]:
            frame_meta[i] = {"skip": True, "diff": diffs[i], "complexity": complexity[i]}
            continue
        padded = pad_frame(frames[i], ts)
        weights, raw = compute_weights(padded, ts, rows, cols)
        fstore = []
        for t in range(T):
            r, c = divmod(t, cols)
            tile = padded[r * ts:(r + 1) * ts, c * ts:(c + 1) * ts]
            row = []
            for (down, q) in VIDEO_MODES:
                tables = get_tables(q)
                fz, s = quantize_tile(tile, down, q, tables=(tables[0], tables[1]))
                syms, al, av = quantized_to_symbols(fz)
                hist += np.bincount(syms, minlength=NSYM)
                rec = reconstruct_from_fz(fz, s, tables, ts)
                diff = tile.astype(np.float64) - rec.astype(np.float64)
                row.append((syms, al, av, float(np.sum(diff * diff))))
            fstore.append(row)
        store[i] = fstore
        frame_meta[i] = {
            "skip": False, "diff": diffs[i], "complexity": complexity[i],
            "weights": weights, "mean_weight": float(weights.mean()),
        }
        if verbose:
            print("  [video] kare %d/%d analiz edildi (%.1f sn)" % (i + 1, N, time.perf_counter() - t0))
    lengths = build_huffman_lengths(hist)
    # Her karo ve mod için Huffman kod uzunluklarına göre kesin bayt sayısı ve hata hesaplanır.
    totals = np.zeros(M, dtype=np.int64)
    for i in normal:
        fstore = store[i]
        ba = np.zeros((T, M), dtype=np.int32)
        sa = np.zeros((T, M), dtype=np.float64)
        for t in range(T):
            for m in range(M):
                syms, al, av, sse = fstore[t][m]
                hb, fb, ns, ab = symbol_bit_counts(syms, al, lengths)
                ba[t, m] = (hb + 7) // 8
                sa[t, m] = sse
        frame_meta[i]["bytes"] = ba
        frame_meta[i]["SSE"] = sa
        totals += ba.sum(axis=0)
    store = None
    # Modları toplam bayta göre küçükten büyüğe sıralıyoruz. Uniform yönteminin ikili araması bu sıraya güvenir.
    order = sorted(range(M), key=lambda m: (int(totals[m]), m))
    modes_sorted = [mode_info(*VIDEO_MODES[m]) for m in order]
    for k, md in enumerate(modes_sorted):
        md["idx"] = k
    for i in normal:
        ba = frame_meta[i]["bytes"][:, order]
        sa = frame_meta[i]["SSE"][:, order]
        frame_meta[i]["bytes"] = ba
        frame_meta[i]["D"] = sa * frame_meta[i]["weights"].ravel()[:, None]
        frame_meta[i]["SSE"] = sa
    # Bir karenin önemini karmaşıklığı ve hareketi belirler. Değerleri 5 karelik
# hareketli ortalamayla yumuşatıyoruz. Böylece bütçe ani iniş çıkış yapmaz.
    comp_n = _norm01(np.array(complexity))
    mot_n = _norm01(np.array(diffs))
    raw_score = 0.5 * comp_n + 0.5 * mot_n
    smooth = _smooth_moving_average(raw_score, 5)
    norm_idx = np.array(normal)
    s_min, s_max = float(smooth[norm_idx].min()), float(smooth[norm_idx].max())
    imp_norm = (smooth[norm_idx] - s_min) / (s_max - s_min) if s_max - s_min > 1e-9 else np.zeros(len(normal))
    importance = 0.35 + 0.65 * imp_norm
    # Global başlık sabit alanlar, mod tablosu, Huffman uzunlukları ve skip bayraklarından oluşur.
    global_header_bytes = V_HDR.size + 2 * M + NSYM + int(math.ceil(N / 8.0))
    normal_frame_header = 1 + T
    skip_frame_header = 1
    ctx = {
        "width": W, "height": H, "fps": v["fps"], "n_frames": N,
        "tile_size": ts, "rows": rows, "cols": cols, "n_tiles": T, "n_modes": M,
        "modes": modes_sorted,
        "frames": frame_meta,
        "huff_lengths": lengths.astype(np.uint8),
        "diffs": diffs, "skip": skip, "normal_frames": normal,
        "complexity": complexity, "raw_score": raw_score.tolist(),
        "smooth_score": smooth.tolist(), "importance_normal": importance.tolist(),
        "skip_threshold": v["skip_diff_threshold"],
        "global_header_bytes": global_header_bytes,
        "normal_frame_header_bytes": normal_frame_header,
        "skip_frame_header_bytes": skip_frame_header,
        "build_ms": (time.perf_counter() - t0) * 1000.0,
    }
    os.makedirs(config.VIDEO_CACHE_DIR, exist_ok=True)
    with open(VIDEO_CTX_PATH, "wb") as f:
        pickle.dump(ctx, f, protocol=pickle.HIGHEST_PROTOCOL)
    return ctx


def _waterfill(scores, total_extra, minimums):
    """Artık bütçeyi karelerin önem puanına göre paylaştırır.

Her kareye önce en düşük modları kullanabilmesi için gereken minimum pay
verilir. Kalan bütçe önem puanları oranında dağıtılır. Böylece yüksek puanlı
kareler daha çok bit alırken hiçbir kare açıkta kalmaz. Fonksiyon her kare
için ayrılacak toplam bayt miktarını döndürür.
"""
    n = len(scores)
    scores = np.asarray(scores, dtype=np.float64)
    minimums = np.asarray(minimums, dtype=np.float64)
    extra = np.zeros(n, dtype=np.float64)
    remaining = float(total_extra)
    active = np.ones(n, dtype=bool)
    for _ in range(n + 1):
        if remaining <= 1e-9 or not active.any():
            break
        wsum = scores[active].sum()
        if wsum <= 0:
            add = remaining / active.sum()
            extra[active] += add
            remaining = 0.0
            break
        shares = remaining * scores[active] / wsum
        # Karelerin alabileceği bir üst sınır tanımlamadığımız için paylaşım tek turda tamamlanır.
        extra[active] += shares
        remaining = 0.0
    return minimums + extra


def plan_video_budget(ctx, budget_kb):
    """Toplam bütçeyi zamana ve karolara iki yöntem için ayrı ayrı dağıtır.

Önce dosya başlıkları ve skip işaretleri için gereken sabit maliyetler bütçeden
düşülür. Kalan bütçe modern yöntemde kare önem puanlarına göre paylaştırılır.
Her karenin içinde Lagrangian RDO çalıştırılır. Uniform yöntemde ise bütçe
normal karelere eşit bölünür ve her karede tek bir mod seçilir. Fonksiyonun
çıktısı hem kodlama hem de dashboard için gerekli seçim ve bütçe bilgileridir.
"""
    v = config.VIDEO
    N = ctx["n_frames"]
    T = ctx["n_tiles"]
    M = ctx["n_modes"]
    normal = ctx["normal_frames"]
    n_normal = len(normal)
    n_skip = N - n_normal
    skip_cost = n_skip * ctx["skip_frame_header_bytes"]
    normal_hdr = n_normal * ctx["normal_frame_header_bytes"]
    payload_total = int(round(budget_kb * 1024)) - ctx["global_header_bytes"] - skip_cost - normal_hdr
    # Her karenin en ucuz modlarla bile olsa ihtiyaç duyduğu en küçük payload miktarını buluyoruz.
    mins = []
    for i in normal:
        mins.append(int(ctx["frames"][i]["bytes"].min(axis=1).sum()))
    min_needed = int(sum(mins))
    if payload_total < min_needed:
        raise ValueError(
            "Bütçe çok düşük: minimum payload %d B, kullanılabilir %d B. En az ~%.1f KB gerekli." %
            (min_needed, payload_total, (min_needed + ctx["global_header_bytes"] + skip_cost + normal_hdr) / 1024.0))
    imp = np.asarray(ctx["importance_normal"], dtype=np.float64)
    # Modern yöntemde kare bütçesi en az pay ile önem puanına göre eklenen paydan oluşur.
    extra = payload_total - min_needed
    budgets_modern = _waterfill(imp, extra, mins)
    modern_sel = [None] * N
    modern_lam = [None] * N
    modern_alloc = [None] * N
    modern_plans = {}
    for k, i in enumerate(normal):
        cost = ctx["frames"][i]["bytes"]
        dist = ctx["frames"][i]["D"]
        b = int(math.floor(budgets_modern[k]))
        r = lagrangian(cost, dist, b)
        modern_sel[i] = r["sel"]
        modern_lam[i] = r["lam"]
        modern_alloc[i] = r["total_cost"]
        modern_plans[i] = r
    # Uniform karşılaştırma yöntemi bütçeyi karelere eşit böler ve her karede tek mod kullanır.
    uniform_budget = payload_total // max(1, n_normal)
    uniform_sel = [None] * N
    uniform_probe = {}
    for i in normal:
        cost = ctx["frames"][i]["bytes"]
        dist = ctx["frames"][i]["D"]
        r = uniform_bs(cost, dist, uniform_budget)
        uniform_sel[i] = r["sel"]
        uniform_probe[i] = {"mode": int(r["mode"]), "cost": int(r["total_cost"]), "exceeded": bool(r["exceeded"])}
    return {
        "budget_bytes": int(round(budget_kb * 1024)),
        "global_header_bytes": ctx["global_header_bytes"],
        "skip_overhead_bytes": skip_cost,
        "normal_header_bytes": normal_hdr,
        "payload_budget_bytes": payload_total,
        "payload_min_bytes": min_needed,
        "uniform_frame_budget_bytes": uniform_budget,
        "frame_budgets_modern": {str(i): int(modern_alloc[i]) for i in normal},
        "frame_budgets_modern_share": {str(i): round(float(budgets_modern[k]), 1) for k, i in enumerate(normal)},
        "modern": {"sel": modern_sel, "lam": modern_lam, "budget_per_frame": {str(i): round(float(budgets_modern[k]), 1) for k, i in enumerate(normal)}},
        "uniform": {"sel": uniform_sel, "probe": {str(k): v for k, v in uniform_probe.items()}},
        "plans": {"modern": modern_plans, "uniform": uniform_sel},
    }


def _skip_bitset(skip):
    nbytes = int(math.ceil(len(skip) / 8.0))
    out = bytearray(nbytes)
    for i, s in enumerate(skip):
        if s:
            out[i >> 3] |= (1 << (i & 7))
    return bytes(out)


def encode_video_stream(ctx, selection_by_frame, mode_specs, lengths, codes, original_frames, verbose=False):
    """Kendi .yhnv bit akışımızı üretir.

Akışın başında global başlık bulunur. Ardından her kare için bir işaret gelir.
Atlanan karelerde yalnızca bu işaret yazılır. Normal karelerde kare başlığı,
karoların mod indeksleri ve karoların Huffman ile kodlanmış baytları yer alır.
Dönen ikinci değer her karenin toplam kaç bayt tuttuğunu gösterir.
"""
    N = ctx["n_frames"]
    T = ctx["n_tiles"]
    ts = ctx["tile_size"]
    rows, cols = ctx["rows"], ctx["cols"]
    M = len(mode_specs)
    header = V_HDR.pack(VMAGIC, 1, ctx["width"], ctx["height"], ctx["fps"], N, ts, rows, cols, M)
    header += b"".join(struct.pack("<BB", int(d), int(q)) for d, q in mode_specs)
    header += bytes(int(x) for x in lengths)
    header += _skip_bitset(ctx["skip"])
    assert len(header) == ctx["global_header_bytes"], (len(header), ctx["global_header_bytes"])
    table_cache = {}

    def tables_for(q):
        if q not in table_cache:
            ql, qc = quant_tables_for_q(q)
            table_cache[q] = (ql, qc, qc)
        return table_cache[q]

    chunks = [header]
    frame_bytes = []
    for i in range(N):
        if ctx["skip"][i]:
            chunks.append(b"\x00")
            frame_bytes.append(1)
            continue
        sel = selection_by_frame[i]
        if sel is None:
            raise ValueError("Normal kare için seçim yok: %d" % i)
        padded = pad_frame(original_frames[i], ts)
        sel_list = [int(x) for x in sel]
        parts = [b"\x01", bytes(sel_list)]
        for t in range(T):
            m = sel_list[t]
            down, q = mode_specs[m]
            r, c = divmod(t, cols)
            tile = padded[r * ts:(r + 1) * ts, c * ts:(c + 1) * ts]
            payload, _ = encode_tile_payload(tile, down, q, lengths, codes, tables=tables_for(q))
            pred = int(ctx["frames"][i]["bytes"][t, m])
            if len(payload) != pred:
                raise AssertionError("Video karo boyutu tahmini tutmadı: kare %d karo %d gerçek %d tahmin %d" %
                                     (i, t, len(payload), pred))
            parts.append(payload)
        chunk = b"".join(parts)
        chunks.append(chunk)
        frame_bytes.append(len(chunk))
        if verbose and (i + 1) % 10 == 0:
            print("    [video encode] kare %d/%d (%d B)" % (i + 1, N, len(chunk)))
    return b"".join(chunks), frame_bytes


def decode_video_stream(stream, verbose=False):
    """Kendi ürettiğimiz .yhnv akışını baştan sona çözer.

Decoder global başlığı okur ve Huffman tablosunu kurar. Her karedeki işarete
bakar. Kare atlanmışsa önceki çözülmüş kareyi kopyalar. Normal karede ise
karoların modlarını ve bit akışını okuyup görüntüyü yeniden oluşturur.
Fonksiyon çözülmüş kareleri ve başlık bilgilerini geri döndürür.
"""
    magic, ver, width, height, fps, N, ts, rows, cols, M = V_HDR.unpack_from(stream, 0)
    if magic != VMAGIC or ver != 1:
        raise ValueError("Geçersiz .yhnv başlığı")
    pos = V_HDR.size
    mode_specs = []
    for _ in range(M):
        d, q = struct.unpack_from("<BB", stream, pos)
        pos += 2
        mode_specs.append((int(d), int(q)))
    lengths = np.frombuffer(stream, dtype=np.uint8, count=NSYM, offset=pos).astype(np.int32)
    pos += NSYM
    nbitset = int(math.ceil(N / 8.0))
    bitset = stream[pos:pos + nbitset]
    pos += nbitset
    skip = [bool((bitset[i >> 3] >> (i & 7)) & 1) for i in range(N)]
    codes = canonical_codes(lengths)
    dec_table, max_len = build_decode_table(lengths, codes)
    lengths_present = set(int(x) for x in np.unique(lengths))
    T = rows * cols
    table_cache = {}

    def tables_for(q):
        if q not in table_cache:
            ql, qc = quant_tables_for_q(q)
            table_cache[q] = (ql, qc, qc)
        return table_cache[q]

    decoded_padded = []
    prev = None
    for i in range(N):
        marker = stream[pos]
        pos += 1
        if marker == 0:
            if prev is None:
                raise ValueError("İlk kare skip olamaz")
            decoded_padded.append(prev.copy())
            continue
        sel = list(stream[pos:pos + T])
        pos += T
        frame = np.zeros((rows * ts, cols * ts, 3), dtype=np.uint8)
        for t in range(T):
            m = sel[t]
            d, q = mode_specs[m]
            r, c = divmod(t, cols)
            tile, pos = decode_tile_from_stream(stream, pos, d, tables_for(q), dec_table, lengths_present, max_len, ts)
            frame[r * ts:(r + 1) * ts, c * ts:(c + 1) * ts] = tile
        decoded_padded.append(frame)
        prev = frame
    if pos != len(stream):
        raise AssertionError("Akış sonunda artık bayt var: %d / %d" % (pos, len(stream)))
    frames = np.stack([f[:height, :width] for f in decoded_padded])
    return frames, {"width": width, "height": height, "fps": fps, "n_frames": N,
                    "mode_specs": mode_specs, "skip": skip, "tile_size": ts}


def write_mp4(frames, path, fps=10):
    ff = _ffmpeg_exe()
    N, H, W, _ = frames.shape
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cmd = [ff, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-preset", "medium", "-crf", "12", "-movflags", "+faststart", path]
    p = subprocess.run(cmd, input=frames.tobytes(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg mp4 yazamadı: " + p.stderr.decode()[-500:])


def _write_frame_jpegs(frames, folder, quality=88):
    os.makedirs(folder, exist_ok=True)
    for i in range(len(frames)):
        Image.fromarray(frames[i]).save(os.path.join(folder, "f_%02d.jpg" % i), quality=quality)


def budget_key(budget_kb):
    """Bütçe değerini dosya adında kullanılacak sabit bir anahtara çevirir.

Aynı bütçe bazen 32 bazen 32.0 olarak gelebilir. İki değer için de aynı
dosya adının kullanılması gerekir. Bu fonksiyon tam sayı olan değerleri
noktasız yazar. Küsuratlı değerlerde nokta yerine p harfi kullanılır.
"""
    b = float(budget_kb)
    if abs(b - round(b)) < 1e-9:
        return str(int(round(b)))
    return str(b).replace(".", "p")


def video_result_path(budget_kb):
    return os.path.join(config.VIDEO_CACHE_DIR, "result_%s.json" % budget_key(budget_kb))


def run_video_budget(budget_kb, verbose=False, use_cache=True):
    """Bir video bütçesi için Uniform ve Modern yöntemlerini çalıştırır.

Her yöntem için gerçek bit akışı üretilir, çözülür ve kare kare PSNR ve SSIM
değerleri ölçülür. İzleme kolaylığı için çözülmüş kareler mp4 dosyasına ve
JPEG karelere de yazılır. Bütün sonuçlar daha sonra dashboardun okuyacağı bir
JSON dosyasında saklanır.
"""
    if use_cache:
        path = video_result_path(budget_kb)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    ctx = build_video_context(verbose=False)
    frames = load_frames()
    N = ctx["n_frames"]
    lengths = ctx["huff_lengths"]
    codes = canonical_codes(lengths)
    mode_specs = [(m["down"], m["q"]) for m in ctx["modes"]]
    plan = plan_video_budget(ctx, budget_kb)
    budget_bytes = plan["budget_bytes"]
    t_start = time.perf_counter()
    out = {
        "video": {
            "id": config.VIDEO["id"], "title": config.VIDEO["title"], "desc": config.VIDEO["desc"],
            "width": ctx["width"], "height": ctx["height"], "fps": ctx["fps"],
            "n_frames": N, "duration_s": N / float(ctx["fps"]),
            "rows": ctx["rows"], "cols": ctx["cols"], "n_tiles": ctx["n_tiles"],
            "tile_size": ctx["tile_size"], "budgets_kb": config.VIDEO["budgets_kb"],
            "original_mp4": "/assets/kedi_video.mp4", "source": config.VIDEO.get("source", ""), "note": "Intra + skip; hareket telafisi/inter prediction yoktur.",
        },
        "budget": {
            "kb": float(budget_kb), "bytes": budget_bytes,
            "global_header_bytes": plan["global_header_bytes"],
            "skip_overhead_bytes": plan["skip_overhead_bytes"],
            "normal_header_bytes": plan["normal_header_bytes"],
            "payload_budget_bytes": plan["payload_budget_bytes"],
            "payload_min_bytes": plan["payload_min_bytes"],
            "uniform_frame_budget_bytes": plan["uniform_frame_budget_bytes"],
            "frame_budgets_modern_share": plan["frame_budgets_modern_share"],
            "frame_budgets_modern_used": plan["frame_budgets_modern"],
        },
        "modes": ctx["modes"],
        "skip": {
            "flags": ctx["skip"], "diffs": [round(float(d), 3) for d in ctx["diffs"]],
            "threshold": ctx["skip_threshold"],
            "count": int(sum(ctx["skip"])),
        },
        "temporal": {
            "complexity": [round(float(x), 3) for x in ctx["complexity"]],
            "diff": [round(float(x), 3) for x in ctx["diffs"]],
            "raw_score": [round(float(x), 4) for x in ctx["raw_score"]],
            "smooth_score": [round(float(x), 4) for x in ctx["smooth_score"]],
            "importance": {str(i): round(float(ctx["importance_normal"][k]), 4) for k, i in enumerate(ctx["normal_frames"])},
        },
        "methods": {},
    }
    os.makedirs(os.path.join(config.VIDEO_CACHE_DIR, "frames", "original"), exist_ok=True)
    _write_frame_jpegs(frames, os.path.join(config.VIDEO_CACHE_DIR, "frames", "original"))
    frame_url_prefix = "/cache/video/frames"
    for method_key, impl_name in (("uniform", "uniform"), ("lagrangian", "lagrangian")):
        sel = plan["uniform"]["sel"] if method_key == "uniform" else plan["modern"]["sel"]
        t0 = time.perf_counter()
        stream, frame_bytes = encode_video_stream(
            ctx, sel, mode_specs, lengths, codes, frames, verbose=verbose)
        encode_ms = (time.perf_counter() - t0) * 1000.0
        total_bytes = len(stream)
        if total_bytes > budget_bytes:
            raise AssertionError("Video bütçe aşıldı: %d > %d" % (total_bytes, budget_bytes))
        t0 = time.perf_counter()
        decoded, dinfo = decode_video_stream(stream)
        decode_ms = (time.perf_counter() - t0) * 1000.0
        # Kalite metrikleri kırpılmış orijinal kare boyutunda hesaplanır.
        frame_infos = []
        psnrs = []
        ssims = []
        for i in range(N):
            p = psnr(frames[i], decoded[i])
            s = ssim(frames[i], decoded[i])
            psnrs.append(p)
            ssims.append(s)
            sel_i = sel[i]
            frame_infos.append({
                "i": i, "skip": bool(ctx["skip"][i]),
                "bytes": int(frame_bytes[i]),
                "bits": int(frame_bytes[i] * 8),
                "psnr": round(float(p), 2),
                "ssim": round(float(s), 4),
                "modes": None if sel_i is None else [int(x) for x in sel_i],
                "image_url": "%s/%s_%s/f_%02d.jpg" % (frame_url_prefix, method_key, budget_key(budget_kb), i),
            })
        # mp4 ve JPEG kareler yalnızca sonucu izlemek için üretilir. Ölçülen boyut .yhnv dosyasıdır.
        key = budget_key(budget_kb)
        mp4_path = os.path.join(config.VIDEO_CACHE_DIR, "%s_%s.mp4" % (method_key, key))
        write_mp4(decoded, mp4_path, fps=ctx["fps"])
        _write_frame_jpegs(decoded, os.path.join(config.VIDEO_CACHE_DIR, "frames", "%s_%s" % (method_key, key)))
        # Sıkıştırılmış asıl çıktı olan .yhnv bit akışını da diskte saklıyoruz.
        with open(os.path.join(config.VIDEO_CACHE_DIR, "%s_%s.yhnv" % (method_key, key)), "wb") as f:
            f.write(stream)
        entry = {
            "label": "Uniform baseline" if method_key == "uniform" else "Modern: Lagrangian RDO",
            "file_bytes": int(total_bytes),
            "budget_bytes": int(budget_bytes),
            "budget_pct": round(100.0 * total_bytes / budget_bytes, 2),
            "payload_bytes": int(sum(int(ctx["frames"][i]["bytes"][np.arange(ctx["n_tiles"]), sel[i]].sum())
                                    for i in ctx["normal_frames"])),
            "psnr_mean": round(float(np.mean(psnrs)), 2),
            "ssim_mean": round(float(np.mean(ssims)), 4),
            "encode_ms": round(encode_ms, 1),
            "decode_ms": round(decode_ms, 1),
            "mp4_url": "/cache/video/%s_%s.mp4" % (method_key, key),
            "stream_url": "/cache/video/%s_%s.yhnv" % (method_key, key),
            "frames": frame_infos,
        }
        out["methods"][method_key] = entry
        if verbose:
            print("  [video %s @ %s KB] dosya=%d B (%.1f%%), PSNR=%.2f, SSIM=%.4f, enc=%.0f ms" %
                  (method_key, budget_kb, total_bytes, entry["budget_pct"], entry["psnr_mean"], entry["ssim_mean"], encode_ms))
    out["timing_ms"] = round((time.perf_counter() - t_start) * 1000.0, 1)
    path = video_result_path(budget_kb)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    return out


def precompute_video(budgets_kb=None, verbose=True):
    ctx = build_video_context(force=True, verbose=verbose)
    if verbose:
        print("[video] RD baglami hazir: %.1f sn" % (ctx["build_ms"] / 1000.0))
    for b in (budgets_kb or config.VIDEO["budgets_kb"]):
        if verbose:
            print("[video] butce %s KB isleniyor..." % b)
        run_video_budget(b, verbose=verbose, use_cache=False)


if __name__ == "__main__":
    import sys
    if "--rebuild" in sys.argv or not os.path.exists(VIDEO_CTX_PATH):
        precompute_video(verbose=True)
    else:
        for b in config.VIDEO["budgets_kb"]:
            run_video_budget(b, verbose=True, use_cache=False)
