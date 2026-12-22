"""Demo için gereken önbellek dosyalarını hazırlar.

Uygulama açıldığında her görsel için karo ve mod tablosunu baştan hesaplamak
zaman alır. Bu yüzden RD tablolarını, bütçe eğrilerini, video sonuçlarını ve
deney çıktılarını bir kez hesaplayıp cache klasörüne kaydediyoruz. Demo
sırasında bu dosyalar doğrudan okunur ve ekran hızlı açılır.

Kullanım:
    python3 prepare_demo.py                 eksik olanları hazırlar
    python3 prepare_demo.py --force         RD bağlamlarını ve eğrileri yeniden üretir
    python3 prepare_demo.py --video         video bağlamı ve üç bütçe sonucunu da hazırlar
    python3 prepare_demo.py --benchmark     benchmark.py dosyasını çalıştırır
    python3 prepare_demo.py --force --video --benchmark

Depoyla gelen cache ve results dosyaları bu betiğin çıktısıdır. Demo için
yeniden çalıştırmak zorunlu değildir. Rastgelelik sabit tohumlarla belirlendiği
için aynı komutlar aynı sonuçları üretir.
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
