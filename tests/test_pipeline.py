"""Görsel ve video akışının baştan sona doğruluğunu sınayan testler.

Testler gerçek .yhnp ve .yhnv dosyalarının bütçeyi aşmadığını, ölçülen kalite
değerlerinin tutarlı olduğunu ve içerik duyarlı yöntemlerin Uniform yönteme
göre daha iyi sonuç verdiğini kontrol eder. İlk çalıştırmada RD bağlamı
cache klasöründe yoksa bir kez hesaplanır. Testleri çalıştırmak için
python3 tests/test_pipeline.py komutunu kullanabilirsiniz.
"""
import json
import os
import sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config
import pipeline_image as pimg
import pipeline_video as pvid
from metrics import psnr, ssim, wpsnr


def test_image_pipeline_budget_guarantee():
    sid = "gece_sokak"
    ctx = pimg.get_context(sid)
    budgets = [ctx["min_budget_bytes"] / 1024.0, 24.0, 48.0, 100.0]
    seen = set()
    for b in budgets:
        b_kb = round(max(b, 2.5), 2)
        if b_kb in seen:
            continue
        seen.add(b_kb)
        r = pimg.solve_image(sid, b_kb, include_curves=False)
        budget = int(round(b_kb * 1024))
        assert len(r["methods"]) == 4
        for m in ("uniform", "greedy", "lagrangian", "dp"):
            e = r["methods"][m]
            assert e["status"] == "ok", (m, e.get("status"), e.get("note"))
            assert not e["exceeded"], (m, e["file_bytes"], budget)
            assert e["file_bytes"] <= budget
            assert e["file_bytes"] == e["header_bytes"] + e["payload_bytes"]
            assert 0 < e["psnr"] <= 100
            assert 0 < e["wpsnr"] <= 100
            assert 0.0 < e["ssim"] <= 1.0001
            # gerçek ölçüm ile RD tablosu tahmini örtüşmeli
            assert abs(e["psnr"] - e["pred_psnr"]) <= 0.05, (m, e["psnr"], e["pred_psnr"])
            assert abs(e["wpsnr"] - e["pred_wpsnr"]) <= 0.1, (m, e["wpsnr"], e["pred_wpsnr"])
            assert e["budget_pct"] <= 100.0 + 1e-9
            assert os.path.exists(os.path.join(config.DECODED_DIR, os.path.basename(e["image_url"])))
            assert len(e["tile_modes"]) == ctx["n_tiles"]
            assert all(0 <= x < ctx["n_modes"] for x in e["tile_modes"])
        # greedy animasyon adımları bütçe içinde artan
        g = r["methods"]["greedy"]
        assert g["upgrades"] == len(g["steps"])
        if g["steps"]:
            cum = [s["cum_bytes"] for s in g["steps"]]
            assert cum == sorted(cum) and cum[-1] <= budget
        # Lagrangian lambda ve DP birim bilgisi
        assert r["methods"]["lagrangian"]["lam"] is not None
        assert r["methods"]["dp"]["unit_bytes"] >= 1
        assert r["methods"]["dp"]["budget_units"] >= 1
    print("[PASS] görsel pipeline: %d bütçede gerçek .yhnp <= bütçe, PSNR/WPSNR/SSIM tutarlı" % len(seen))


def test_image_content_awareness():
    sid = "gece_sokak"
    r = pimg.solve_image(sid, 48.0, include_curves=False)
    w = np.asarray(pimg.get_context(sid)["weights"]).ravel()
    for m in ("greedy", "lagrangian", "dp"):
        modes = np.asarray(r["methods"][m]["tile_modes"])
        # en yüksek modlar düşük ağırlıklı karolarda da olabilir; ama ağırlıklı
        # ortalama mod, uniform'un tek modundan içerik farkını göstermeli:
        assert len(set(modes.tolist())) >= 2, "içerik-duyarlı yöntem tek mod seçmemeli"
    u = r["methods"]["uniform"]
    assert len(set(u["tile_modes"])) == 1
    # Modern yöntem uniform'dan daha iyi WPSNR üretmeli (aynı bütçe)
    assert r["methods"]["lagrangian"]["wpsnr"] > u["wpsnr"] + 1.0
    assert r["methods"]["dp"]["wpsnr"] > u["wpsnr"] + 1.0
    print("[PASS] içerik-duyarlılık: Uniform WPSNR %.2f < Greedy %.2f, Modern %.2f, DP %.2f" % (
        u["wpsnr"], r["methods"]["greedy"]["wpsnr"], r["methods"]["lagrangian"]["wpsnr"], r["methods"]["dp"]["wpsnr"]))


def test_dp_optimality_on_real_context():
    from allocators import uniform_bs, greedy, lagrangian, dp_reference, adaptive_dp_unit
    ctx = pimg.get_context("gece_sokak")
    costs, dists = ctx["bytes"], ctx["D"]
    header = ctx["header_bytes"]
    for b_kb in (24, 48, 100):
        payload = int(b_kb * 1024) - header
        r_d = dp_reference(costs, dists, payload, unit=adaptive_dp_unit(payload), time_limit=10.0)
        r_l = lagrangian(costs, dists, payload)
        r_g = greedy(costs, dists, payload, record_steps=False)
        r_u = uniform_bs(costs, dists, payload)
        assert r_d["status"] == "ok"
        # DP referansı en iyi amaç değerine sahip olmalı (küçük yuvarlama payıyla)
        assert r_d["total_dist"] <= r_g["total_dist"] + 1e-6
        assert r_d["total_dist"] <= r_l["total_dist"] * 1.01
        assert r_l["total_dist"] <= r_g["total_dist"] * 1.05
        assert r_u["total_dist"] >= r_l["total_dist"] - 1e-6
    print("[PASS] gerçek RD tablosunda DP <= Lagrangian ~ Greedy < Uniform (amaç değeri)")


def test_rd_plane_and_curves():
    r = pimg.solve_image("portre", 48.0, include_curves=True)
    cur = r["curves"]
    assert cur is not None and len(cur["budgets_kb"]) >= 5
    for m in ("uniform", "greedy", "lagrangian", "dp"):
        assert len(cur[m]["wpsnr"]) == len(cur["budgets_kb"])
        # eğri genel olarak artan olmalı (küçük dalgalanmalara tolerans)
        vals = [v for v in cur[m]["wpsnr"] if v is not None]
        assert vals[-1] >= vals[0]
    # RD düzlemi: her karo için noktalar, zarf üyeleri işaretli
    assert len(r["rd_tiles"]) == r["image"]["n_tiles"]
    t0 = r["rd_tiles"][0]
    assert len(t0["points"]) == r["image"]["n_modes"]
    assert any(p["hull"] for p in t0["points"])
    assert r["lambda"] is not None and r["lambda"] >= 0
    modalities = {m: r["methods"][m]["mode_label"] for m in ["uniform"]}
    assert "Q" in modalities["uniform"]
    print("[PASS] RD eğrileri (%d bütçe) + RD düzlemi noktaları/zarf" % len(cur["budgets_kb"]))


def test_sample_assets():
    sample_ids = {s["id"] for s in config.SAMPLES}
    assert "kedi" in sample_ids
    for s in config.SAMPLES:
        assert os.path.exists(os.path.join(config.SAMPLE_DIR, s["file"])), s["file"]
    video_path = os.path.join(config.ASSET_DIR, config.VIDEO["file"])
    assert os.path.exists(video_path), video_path
    print("[PASS] örnek varlıklar: %d görsel ve 1 video mevcut" % len(config.SAMPLES))


def test_video_cached_results():
    ctx = pvid.build_video_context(verbose=False)
    n_frames = ctx["n_frames"]
    n_tiles = ctx["n_tiles"]
    n_skip = sum(ctx["skip"])
    n_normal = len(ctx["normal_frames"])
    assert n_frames == config.VIDEO["frames"]
    assert n_tiles == ctx["rows"] * ctx["cols"]
    assert n_skip + n_normal == n_frames
    for b in config.VIDEO["budgets_kb"]:
        path = pvid.video_result_path(b)
        assert os.path.exists(path), "önce pipeline_video.py çalıştırılmalı: %s" % path
        with open(path, "r", encoding="utf-8") as f:
            r = json.load(f)
        budget = int(round(b * 1024))
        assert r["video"]["original_mp4"] == "/assets/%s" % config.VIDEO["file"]
        assert os.path.exists(os.path.join(ROOT, r["video"]["original_mp4"].lstrip("/")))
        for m in ("uniform", "lagrangian"):
            e = r["methods"][m]
            assert e["file_bytes"] <= budget, (b, m, e["file_bytes"], budget)
            assert e["budget_pct"] <= 100.0
            # dosya boyutu = global başlık + kare baytları toplamı
            assert e["file_bytes"] == r["budget"]["global_header_bytes"] + sum(fr["bytes"] for fr in e["frames"])
            assert len(e["frames"]) == n_frames
            assert sum(1 for fr in e["frames"] if fr["skip"]) == n_skip
            assert all(len(fr["modes"]) == n_tiles for fr in e["frames"] if not fr["skip"])
            assert e["psnr_mean"] > 18 and 0 < e["ssim_mean"] <= 1.0
            assert os.path.exists(os.path.join(ROOT, e["mp4_url"].lstrip("/")))
            assert e["stream_url"].endswith(".yhnv")
            stream_path = os.path.join(ROOT, e["stream_url"].lstrip("/"))
            assert os.path.exists(stream_path)
            with open(stream_path, "rb") as sf:
                assert sf.read(4) == b"YHNV"
            # skip kareleri sonraki/önceki ile aynı decode görüntüyü kullanır (bit = 1 bayt)
            for fr in e["frames"]:
                if fr["skip"]:
                    assert fr["bytes"] == 1 and fr["modes"] is None
        # 32 KB'de modern'un uniform'dan belirgin üstün olması beklenir
        if b == 32:
            assert r["methods"]["lagrangian"]["psnr_mean"] > r["methods"]["uniform"]["psnr_mean"] + 0.5
    print("[PASS] video: %d bütçede 2 yöntem, .yhnv <= bütçe, skip=%d, mp4/kare önbelleği mevcut" % (
        len(config.VIDEO["budgets_kb"]), n_skip))


if __name__ == "__main__":
    test_sample_assets()
    test_image_pipeline_budget_guarantee()
    test_image_content_awareness()
    test_dp_optimality_on_real_context()
    test_rd_plane_and_curves()
    test_video_cached_results()
    print("\nTÜM PIPELINE TESTLERİ GEÇTİ")
