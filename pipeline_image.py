"""Görsel modunu baştan sona çalıştıran yardımcı katman.

Dashboard bir görsel ve bütçe istediğinde bu dosya devreye girer. Önce görselin
RD bağlamı önbellekten yüklenir. Sonra seçilen yöntemlerle bütçe karolara
dağıtılır. Her yöntem için gerçek bir .yhnp dosyası üretilir. Bu dosya kendi
decoder'ımızla tekrar açılır ve PSNR, SSIM ile WPSNR değerleri bu çözülmüş
görüntüden ölçülür. Dosya boyutu da gerçek bayt sayısıdır. Böylece ekranda
görünen bütün sayılar koddan ve gerçek işlemlerden gelir.

RD eğrisi grafiğindeki ara noktalar RD tablosundan hızlıca tahmin edilir.
Çünkü on bütçenin her biri için ayrıca dosya üretip çözmek demoyu yavaşlatır.
Seçili bütçenin sonuçları ise her zaman gerçek kodlama ve çözme işlemiyle
doğrulanır.
"""
import json
import os
import time
import numpy as np
from PIL import Image

import config
from analysis import (
    build_image_context, pad_to_grid, encode_context, symbols_for_selection,
)
from allocators import (
    uniform_bs, greedy, lagrangian, dp_reference, build_hulls, adaptive_dp_unit,
)
from codec import parse_yhnp
from metrics import psnr, ssim, wpsnr, wpsnr_from_tile_sse

_CACHE = {}
_CURVE_MEM = {}


def get_sample(sample_id):
    for s in config.SAMPLES:
        if s["id"] == sample_id:
            return s
    raise KeyError("Bilinmeyen görsel: %s" % sample_id)


def load_rgb(sample):
    path = os.path.join(config.SAMPLE_DIR, sample["file"])
    return np.asarray(Image.open(path).convert("RGB"))


def context_pickle(sample_id):
    return os.path.join(config.RD_DIR, "%s.pkl" % sample_id)


def get_context(sample_id, verbose=False):
    """Görselin RD bağlamını önbellekten yükler, yoksa yeniden hesaplar.

RD bağlamı görüntünün bütün karoları ve modları için ölçüm sonuçlarını tutar.
Bu tabloyu her istekte baştan çıkarmak zaman alır. Bu yüzden ilk hesaptan
sonra hem bellekte hem de diskte saklanır. Disk önbelleği sayesinde sunucu
yeniden başlasa bile aynı görsel için bekleme süresi kısalır.
"""
    if sample_id in _CACHE:
        return _CACHE[sample_id]
    sample = get_sample(sample_id)
    rgb = load_rgb(sample)
    path = context_pickle(sample_id)
    ctx = None
    if os.path.exists(path):
        import pickle
        with open(path, "rb") as f:
            ctx = pickle.load(f)
    else:
        ctx = build_image_context(rgb, verbose=verbose)
        os.makedirs(config.RD_DIR, exist_ok=True)
        import pickle
        with open(path, "wb") as f:
            pickle.dump(ctx, f, protocol=pickle.HIGHEST_PROTOCOL)
    _CACHE[sample_id] = ctx
    return ctx


def padded_image(sample_id):
    rgb = load_rgb(get_sample(sample_id))
    padded, _, _ = pad_to_grid(rgb)
    return padded


def _wbounds(ctx):
    header = ctx["header_bytes"]
    min_kb = max(1, int(np.ceil(ctx["min_budget_bytes"] / 1024.0)))
    max_kb = max(200, int(np.ceil(ctx["max_budget_bytes"] / 1024.0)) + 4)
    return min_kb, max_kb


def _predicted_metrics(ctx, sel):
    """Seçilen modlar için RD tablosundan hızlı bir kalite tahmini yapar.

Buradaki değerler gerçek bir dosya üretilmeden yalnızca tablodaki hata
toplamlarından hesaplanır. Grafikleri çizerken ve bütçe eğrisini oluştururken
bu hızlı tahmin kullanılır. Seçili bütçenin nihai sonucu ise gerçek kodlama
ve çözme ile ayrıca ölçülür.
"""
    T = ctx["n_tiles"]
    ts = ctx["tile_size"]
    idx = np.arange(T)
    sse_sum = float(ctx["SSE"][idx, sel].sum())
    d_sum = float(ctx["D"][idx, sel].sum())
    mse = sse_sum / (T * 3.0 * ts * ts)
    p = 100.0 if mse <= 1e-12 else float(10.0 * np.log10(255.0 ** 2 / mse))
    wmse = d_sum / (float(ctx["weights"].sum()) * 3.0 * ts * ts)
    wp = 100.0 if wmse <= 1e-12 else float(10.0 * np.log10(255.0 ** 2 / wmse))
    return p, wp


def compute_curves(sample_id, force=False):
    """Farklı bütçelerde dört yöntemin kalite eğrisini hazırlar.

Bütçe aralığı en düşük ve en yüksek dosya boyutları arasında logaritmik
olarak örneklenir. Her örnek bütçe için dört tahsis yöntemi çalıştırılır.
Kalite değerleri RD tablosundan hızlıca hesaplanır. Ortaya çıkan eğri
dashboarddaki bütçe ve kalite grafiğinde kullanılır.
"""
    if not force and sample_id in _CURVE_MEM:
        return _CURVE_MEM[sample_id]
    path = os.path.join(config.CURVE_DIR, "%s.json" % sample_id)
    if not force and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        _CURVE_MEM[sample_id] = data
        return data
    ctx = get_context(sample_id)
    costs = ctx["bytes"]
    dists = ctx["D"]
    header = ctx["header_bytes"]
    T = ctx["n_tiles"]
    ts = ctx["tile_size"]
    sumw = float(ctx["weights"].sum())
    min_b = ctx["min_budget_bytes"]
    max_b = ctx["max_budget_bytes"]
    # En düşük modun sığdığı bütçe taban noktasıdır. Eğriye biraz üstünden
    # başlıyoruz ki ilk noktalar boş ya da anlamsız kalmasın.
    lo_kb = max(min_b / 1024.0, 1.0) * 1.03
    hi_kb = max_b / 1024.0
    budgets_kb = sorted(set(round(float(x), 2) for x in np.geomspace(lo_kb, hi_kb, 10)))
    hull_cache = build_hulls(costs, dists)
    idx = np.arange(T)

    def metrics_for(sel, total_dist):
        sse = float(ctx["SSE"][idx, sel].sum())
        mse = sse / (T * 3.0 * ts * ts)
        p = 100.0 if mse <= 1e-12 else float(10.0 * np.log10(65025.0 / mse))
        wmse = total_dist / (sumw * 3.0 * ts * ts)
        wp = 100.0 if wmse <= 1e-12 else float(10.0 * np.log10(65025.0 / wmse))
        return p, wp

    out = {
        "budgets_kb": budgets_kb,
        "uniform": {"psnr": [], "wpsnr": [], "used_kb": []},
        "greedy": {"psnr": [], "wpsnr": [], "used_kb": []},
        "lagrangian": {"psnr": [], "wpsnr": [], "used_kb": []},
        "dp": {"psnr": [], "wpsnr": [], "used_kb": []},
        "note": "RD tablosundan hesaplanmıştır (seçili bütçe ayrıca gerçek kodlama+decode ile doğrulanır).",
    }
    for b_kb in budgets_kb:
        budget = int(round(b_kb * 1024))
        payload = budget - header
        r_u = uniform_bs(costs, dists, payload)
        r_g = greedy(costs, dists, payload, record_steps=False)
        r_l = lagrangian(costs, dists, payload, hull_cache=hull_cache)
        unit = adaptive_dp_unit(payload)
        r_d = dp_reference(costs, dists, payload, unit=unit, time_limit=8.0)
        for name, r in (("uniform", r_u), ("greedy", r_g), ("lagrangian", r_l), ("dp", r_d)):
            if r["sel"] is None:
                out[name]["psnr"].append(None)
                out[name]["wpsnr"].append(None)
                out[name]["used_kb"].append(None)
                continue
            p, wp = metrics_for(r["sel"], r["total_dist"])
            out[name]["psnr"].append(round(p, 2))
            out[name]["wpsnr"].append(round(wp, 2))
            out[name]["used_kb"].append(round((header + r["total_cost"]) / 1024.0, 2))
    os.makedirs(config.CURVE_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    _CURVE_MEM[sample_id] = out
    return out


def solve_allocation(method, costs, dists, payload, hull_cache=None):
    if method == "uniform":
        return uniform_bs(costs, dists, payload)
    if method == "greedy":
        return greedy(costs, dists, payload, record_steps=True)
    if method == "lagrangian":
        return lagrangian(costs, dists, payload, return_hulls=True, hull_cache=hull_cache)
    if method == "dp":
        unit = adaptive_dp_unit(payload)
        return dp_reference(costs, dists, payload, unit=unit, time_limit=15.0)
    raise KeyError("Bilinmeyen yöntem: %s" % method)


def solve_image(sample_id, budget_kb, methods=("uniform", "greedy", "lagrangian", "dp"),
                save_images=True, include_curves=True, decode_images=True):
    """Bir görsel ve bütçe için dört yöntemin sonucunu üretir.

Her yöntem için şu adımlar izlenir. Önce tahsis yöntemi karoların modlarını
seçer. Seçilen modlarla gerçek .yhnp dosyası kodlanır. Dosya hemen çözülür ve
kalite metrikleri ölçülür. Sonuçlar dashboardun kullanacağı biçimde bir
sözlükte toplanır. Ayrıca RD düzlemindeki noktalar ve bütçe eğrileri gibi
görselleştirme verileri de bu yanıta eklenir.
"""
    sample = get_sample(sample_id)
    ctx = get_context(sample_id)
    rgb = load_rgb(sample)
    padded = padded_image(sample_id)
    header = ctx["header_bytes"]
    T = ctx["n_tiles"]
    ts = ctx["tile_size"]
    weights = ctx["weights"]
    costs = ctx["bytes"]
    dists = ctx["D"]
    budget_bytes = int(round(float(budget_kb) * 1024))
    payload = budget_bytes - header
    hull_cache = build_hulls(costs, dists)
    idx = np.arange(T)
    os.makedirs(config.DECODED_DIR, exist_ok=True)
    results = {}
    for method in methods:
        t0 = time.perf_counter()
        alloc = solve_allocation(method, costs, dists, payload, hull_cache=hull_cache)
        alloc_ms = (time.perf_counter() - t0) * 1000.0
        sel = alloc["sel"]
        if sel is None:
            results[method] = {
                "label": config.METHOD_LABELS[method],
                "status": alloc.get("status", "failed"),
                "exceeded": False, "file_bytes": None,
                "note": alloc.get("note", "Bu bütçede çözüm üretilemedi."),
                "alloc_ms": round(alloc_ms, 2),
            }
            continue
        sel = np.asarray(sel, dtype=np.int64)
        t0 = time.perf_counter()
        data, payloads = encode_context(ctx, padded, sel)
        encode_ms = (time.perf_counter() - t0) * 1000.0
        file_bytes = len(data)
        # Dosyayı sanki diskten okunuyormuş gibi baştan çözüyoruz. Metrikler
        # bu gerçek çözme çıktısı üzerinden hesaplanır.
        t0 = time.perf_counter()
        decoded, info = parse_yhnp(data, return_payloads=True)
        decode_ms = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        actual_psnr = psnr(rgb, decoded)
        actual_ssim = ssim(rgb, decoded)
        actual_wpsnr = wpsnr(padded, info["padded_rgb"], weights, ts)
        metric_ms = (time.perf_counter() - t0) * 1000.0
        pred_p, pred_wp = _predicted_metrics(ctx, sel)
        sym_stats = symbols_for_selection(ctx, padded, sel)
        # Arayüzde karo haritasını ve kalite katmanını çizebilmek için her
        # karonun seçilen modunu, boyutunu ve hatasını da yanıta ekliyoruz.
        tile_sse = ctx["SSE"][idx, sel]
        tile_modes = sel.astype(int).tolist()
        tile_bytes = ctx["bytes"][idx, sel].astype(int).tolist()
        rel_url = None
        if save_images:
            fname = "%s_%s_%s.png" % (sample_id, str(budget_kb).replace(".", "p"), method)
            fpath = os.path.join(config.DECODED_DIR, fname)
            Image.fromarray(decoded).save(fpath, optimize=False)
            rel_url = "/cache/decoded/" + fname
        entry = {
            "label": config.METHOD_LABELS[method],
            "file_bytes": int(file_bytes),
            "payload_bytes": int(sum(len(p) for p in payloads)),
            "budget_bytes": int(budget_bytes),
            "budget_kb": float(budget_kb),
            "budget_pct": round(100.0 * file_bytes / budget_bytes, 2) if budget_bytes > 0 else 0.0,
            "header_bytes": int(info["header_bytes"]),
            "psnr": round(float(actual_psnr), 2),
            "wpsnr": round(float(actual_wpsnr), 2),
            "ssim": round(float(actual_ssim), 4),
            "pred_psnr": round(float(pred_p), 2),
            "pred_wpsnr": round(float(pred_wp), 2),
            "alloc_ms": round(alloc_ms, 2),
            "encode_ms": round(encode_ms, 2),
            "decode_ms": round(decode_ms, 2),
            "metric_ms": round(metric_ms, 2),
            "time_ms": round(alloc_ms + encode_ms, 2),
            "total_ms": round(alloc_ms + encode_ms + decode_ms + metric_ms, 2),
            "exceeded": bool(file_bytes > budget_bytes),
            "image_url": rel_url,
            "tile_modes": tile_modes,
            "tile_bytes": tile_bytes,
            "tile_sse": [round(float(x), 2) for x in tile_sse],
            "symbol_stats": sym_stats,
            "status": "ok",
            "_decoded_padded": info["padded_rgb"] if save_images else None,
        }
        if method == "uniform":
            entry["mode_index"] = int(alloc["mode"])
            entry["mode_label"] = ctx["modes"][int(alloc["mode"])]["label"]
            entry["probes"] = int(alloc["probes"])
        elif method == "greedy":
            entry["steps"] = alloc["steps"]
            entry["upgrades"] = int(alloc["upgrades"])
        elif method == "lagrangian":
            entry["lam"] = float(alloc["lam"]) if alloc["lam"] is not None else None
            entry["iterations"] = int(alloc["iterations"])
            entry["evals"] = int(alloc.get("evals", 0))
            entry["completion_steps"] = int(alloc.get("completion_steps", 0))
        elif method == "dp":
            entry["unit_bytes"] = int(alloc.get("unit_bytes", 1))
            entry["budget_units"] = int(alloc.get("budget_units", 0))
            entry["status"] = alloc.get("status", "ok")
            entry["memory_mb"] = round(float(alloc.get("memory_mb", 0.0)), 3)
            entry["note"] = alloc.get("note")
        results[method] = entry
    # Yanıt JSON olarak tarayıcıya gönderilir. Bu yüzden yalnızca gerekli
    # alanlar kalmalı. Büyük geçici dizileri yanıttan çıkarıyoruz.
    for m in results:
        results[m].pop("_decoded_padded", None)
    # RD düzleminde her karonun maliyet ve bozulma noktaları gösterilecek.
    # Hangi noktaların dışbükey zarf üzerinde olduğunu da burada işaretliyoruz.
    hulls = hull_cache
    rd_tiles = []
    for t in range(T):
        modes_h, _, _ = hulls[t]
        hull_set = set(int(x) for x in modes_h)
        pts = []
        for m in range(ctx["n_modes"]):
            r = int(costs[t, m])
            dval = float(dists[t, m])
            pts.append({"m": int(m), "r": r, "d": dval, "hull": bool(m in hull_set)})
        pts.sort(key=lambda p: (p["r"], p["d"]))
        rd_tiles.append({
            "tile": t, "weight": round(float(weights.ravel()[t]), 4),
            "area_rgb": 3 * ts * ts, "points": pts,
        })
    modes_meta = [dict(m) for m in ctx["modes"]]
    response = {
        "sample": sample,
        "image": {
            "id": sample_id, "title": sample["title"], "desc": sample["desc"],
            "width": ctx["width"], "height": ctx["height"],
            "image_url": "/assets/samples/%s" % sample["file"],
            "tile_size": ts, "rows": ctx["rows"], "cols": ctx["cols"],
            "n_tiles": T, "n_modes": ctx["n_modes"],
            "weights": [[round(float(w), 4) for w in row] for row in weights],
            "header_bytes": header,
            "min_budget_kb": _wbounds(ctx)[0], "max_budget_kb": _wbounds(ctx)[1],
            "build_ms": round(float(ctx["build_ms"]), 1),
        },
        "budget": {
            "kb": float(budget_kb), "bytes": int(budget_bytes),
            "payload_bytes": int(payload), "presets": config.BANDWIDTH_PRESETS,
            "duration_s": config.IMAGE_DURATION_S,
        },
        "modes": modes_meta,
        "methods": results,
        "rd_tiles": rd_tiles,
        "curves": compute_curves(sample_id) if include_curves else None,
        "lambda": results.get("lagrangian", {}).get("lam") if "lagrangian" in results else None,
    }
    return response


def huffman_fixed_for_selection(sample_id, selection):
    """Aynı sembolleri Huffman ve sabit uzunluklu kodla karşılaştırır.

Deney sekmesinde Huffman kodlamanın ne kadar kazanç sağladığını göstermek
için bu fonksiyon kullanılır. Semboller bir kez sabit kodla, bir kez de
Huffman kodlarıyla hesaplanır. Aradaki fark yalnızca entropi kodlamasından
gelir.
"""
    ctx = get_context(sample_id)
    padded = padded_image(sample_id)
    return symbols_for_selection(ctx, padded, np.asarray(selection, dtype=np.int64))
