"""Demo önbelleklerini hazırlar (RD tabloları, eğriler, video, deneyler).

Kullanım:
    python3 prepare_demo.py                 # eksik olanları hazırlar
    python3 prepare_demo.py --force         # RD bağlamlarını ve eğrileri yeniden üretir
    python3 prepare_demo.py --video         # video bağlamı + 3 bütçe sonucu da hazırlanır
    python3 prepare_demo.py --benchmark     # benchmark.py çalıştırılır (results/experiments.json)
    python3 prepare_demo.py --force --video --benchmark

Not: Depo ile birlikte gelen cache/ ve results/ dosyaları bu betiğin çıktısıdır;
demo için yeniden çalıştırmak zorunlu değildir. Yeniden üretim tamamen deterministiktir
(sabit rastgele tohumlar kullanılır).
"""
import argparse
import os
import sys
import time

import config
import pipeline_image as pimg
import pipeline_video as pvid


def main():
    ap = argparse.ArgumentParser(description="BMT317 demo önbellek hazırlığı")
    ap.add_argument("--force", action="store_true", help="RD bağlamlarını ve eğrileri baştan üret")
    ap.add_argument("--video", action="store_true", help="Video bağlamı ve sonuçlarını üret")
    ap.add_argument("--benchmark", action="store_true", help="Deney motorunu çalıştır")
    args = ap.parse_args()
    t0 = time.perf_counter()
    os.makedirs(config.RD_DIR, exist_ok=True)
    os.makedirs(config.CURVE_DIR, exist_ok=True)
    os.makedirs(config.DECODED_DIR, exist_ok=True)
    for s in config.SAMPLES:
        t = time.perf_counter()
        pkl = pimg.context_pickle(s["id"])
        if args.force and os.path.exists(pkl):
            os.remove(pkl)
        ctx = pimg.get_context(s["id"], verbose=False)
        pimg.compute_curves(s["id"], force=args.force)
        print("[hazır] görsel %-11s %dx%d, %d karo x %d mod, %.1f sn" % (
            s["id"], ctx["width"], ctx["height"], ctx["n_tiles"], ctx["n_modes"], time.perf_counter() - t))
    if args.video:
        t = time.perf_counter()
        pvid.precompute_video(verbose=False)
        print("[hazır] video bağlamı + %d bütçe sonucu, %.1f sn" % (len(config.VIDEO["budgets_kb"]), time.perf_counter() - t))
    if args.benchmark:
        import subprocess
        print("[hazır] benchmark.py çalıştırılıyor...")
        subprocess.run([sys.executable, os.path.join(config.BASE_DIR, "benchmark.py")], check=True)
    print("[hazır] bitti (%.1f sn)" % (time.perf_counter() - t0))


if __name__ == "__main__":
    main()
