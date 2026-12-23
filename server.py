"""Dashboard için küçük bir web sunucusu.

Bu dosya Python'un standart http.server modülünü kullanır. Ek bir web
çerçevesi kurmamıza gerek kalmaz. Sunucunun iki görevi vardır. Birincisi
web klasöründeki arayüz dosyalarını tarayıcıya göndermek. İkincisi arayüzün
ihtiyaç duyduğu hesaplama sonuçlarını JSON olarak sunmak.

Çalıştırmak için:
    python3 server.py
    python3 server.py --port 8080

Arayüzün kullandığı adresler:
    /api/meta       örnek görseller, hazır ayarlar ve yöntem bilgileri
    /api/image      bir görsel ve bütçe için dört yöntemin sonucu
    /api/video      seçilen bütçe için video sonuçları
    /api/experiments  benchmark.py tarafından üretilen deney dosyası

Sunucu ayrıca assets, cache ve results klasörlerindeki dosyaları doğrudan
tarayıcıya sunar. Hesaplama sonuçları bellekte kısa süreliğine tutulur.
Böylece aynı görsel ve bütçe tekrar istendiğinde işlem baştan yapılmaz.
"""
import argparse
import json
import mimetypes
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import config
import pipeline_image as pimg
import pipeline_video as pvid

_IMAGE_MEM_CACHE = {}
_VIDEO_MEM_CACHE = {}
_LOCK = threading.Lock()
_META_CACHE = None

MIME_OVERRIDE = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".mp4": "video/mp4",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".yhnv": "application/octet-stream",
    ".yhnp": "application/octet-stream",
}


def build_meta():
    global _META_CACHE
    if _META_CACHE is not None:
        return _META_CACHE
    samples = []
    for s in config.SAMPLES:
        ctx = pimg.get_context(s["id"])
        min_kb, max_kb = pimg._wbounds(ctx)
        samples.append({
            "id": s["id"], "title": s["title"], "desc": s["desc"], "source": s["source"],
            "width": ctx["width"], "height": ctx["height"],
            "rows": ctx["rows"], "cols": ctx["cols"], "n_tiles": ctx["n_tiles"],
            "n_modes": ctx["n_modes"],
            "min_budget_kb": min_kb, "max_budget_kb": max_kb,
            "default_budget_kb": 47,
            "image_url": "/assets/samples/%s" % s["file"],
            "modes": [{"label": m["label"], "scale": m["scale"], "q": m["q"], "down": m["down"]} for m in ctx["modes"]],
        })
    presets = []
    for p in config.BANDWIDTH_PRESETS:
        b_kb = int(round(p["kbps"] * 1000.0 / 8.0 * config.IMAGE_DURATION_S / 1024.0))
        presets.append({"label": p["label"], "kbps": p["kbps"], "budget_kb": b_kb})
    _META_CACHE = {
        "samples": samples,
        "default_sample": "gece_sokak",
        "default_budget_kb": 47,
        "presets": presets,
        "duration_s": config.IMAGE_DURATION_S,
        "methods": config.METHOD_LABELS,
        "video": {
            "id": config.VIDEO["id"], "title": config.VIDEO["title"], "desc": config.VIDEO["desc"],
            "budgets_kb": config.VIDEO["budgets_kb"],
            "default_budget_kb": config.VIDEO["default_budget_kb"],
            "width": config.VIDEO["width"], "height": config.VIDEO["height"],
            "fps": config.VIDEO["fps"], "frames": config.VIDEO["frames"],
            "duration_s": config.VIDEO["duration_s"],
            "original_mp4": "/assets/kedi_video.mp4",
            "source": config.VIDEO.get("source", ""),
            "note": "Intra + skip; hareket telafisi/inter prediction yoktur.",
        },
        "methods_meta": {
            "uniform": {"title": "Uniform + Binary Search", "tier": "Kademe 1, İlkel",
                        "approach": "Arama (Binary Search)", "color": "#f59e0b",
                        "complexity": "O(T log L)"},
            "greedy": {"title": "Greedy Artımlı Tahsis", "tier": "Kademe 2, Orta",
                       "approach": "Açgözlü (Greedy)", "color": "#38bdf8",
                       "complexity": "O(T * L log T)"},
            "lagrangian": {"title": "Lagrangian RDO", "tier": "Kademe 3, Modern",
                           "approach": "Dışbükey zarf + lambda (RDO)", "color": "#a78bfa",
                           "complexity": "~O(T * L * K)"},
            "dp": {"title": "DP Referans", "tier": "Referans, Optimal",
                   "approach": "Dinamik Programlama (Knapsack)", "color": "#34d399",
                   "complexity": "O(T * B * L)"},
        },
    }
    return _META_CACHE


def get_image_result(sample_id, budget_kb):
    key = (sample_id, round(float(budget_kb), 2))
    with _LOCK:
        if key in _IMAGE_MEM_CACHE:
            return _IMAGE_MEM_CACHE[key]
    t0 = time.perf_counter()
    res = pimg.solve_image(sample_id, key[1], include_curves=True)
    res["computed_in_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    with _LOCK:
        # Bellekte çok fazla sonuç birikmesin diye önbelleği 60 kayıtla sınırlıyoruz.
        if len(_IMAGE_MEM_CACHE) > 60:
            _IMAGE_MEM_CACHE.clear()
        _IMAGE_MEM_CACHE[key] = res
    return res


def get_video_result(budget_kb):
    key = round(float(budget_kb), 2)
    with _LOCK:
        if key in _VIDEO_MEM_CACHE:
            return _VIDEO_MEM_CACHE[key]
    path = pvid.video_result_path(budget_kb)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            res = json.load(f)
    else:
        res = pvid.run_video_budget(float(budget_kb), verbose=False, use_cache=True)
    with _LOCK:
        _VIDEO_MEM_CACHE[key] = res
    return res


class Handler(BaseHTTPRequestHandler):
    server_version = "BMT317Demo/1.0"

    def log_message(self, fmt, *args):
        if "/api/" in fmt % args or " 500 " in fmt % args:
            sys.stderr.write("[server] %s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_error_json(self, message, status=400):
        self._send_json({"error": message}, status=status)

    def _serve_file(self, path):
        if not os.path.isfile(path):
            self._send_error_json("Dosya bulunamadı", 404)
            return
        ext = os.path.splitext(path)[1].lower()
        ctype = MIME_OVERRIDE.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        try:
            size = os.path.getsize(path)
            start, end = 0, size - 1
            partial = False
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                try:
                    a, b = rng[6:].split(",")[0].split("-")
                    if a == "":
                        # İstenen aralık dosyanın sonundan başlıyorsa kalan baytlar gönderilir.
                        n = int(b)
                        start = max(0, size - n)
                        end = size - 1
                    else:
                        start = int(a)
                        end = int(b) if b else size - 1
                    end = min(end, size - 1)
                    if start < 0 or start > end or start >= size:
                        self.send_response(416)
                        self.send_header("Content-Range", "bytes */%d" % size)
                        self.end_headers()
                        return
                    partial = True
                except Exception:
                    start, end, partial = 0, size - 1, False
            length = end - start + 1
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            if partial:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.end_headers()
            with open(path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            if path == "/api/meta":
                self._send_json(build_meta())
                return
            if path == "/api/image":
                sid = (qs.get("id") or ["gece_sokak"])[0]
                try:
                    budget_kb = float((qs.get("budget_kb") or ["47"])[0])
                except ValueError:
                    self._send_error_json("budget_kb sayı olmalı", 400)
                    return
                if sid not in [s["id"] for s in config.SAMPLES]:
                    self._send_error_json("Bilinmeyen görsel: %s" % sid, 404)
                    return
                ctx = pimg.get_context(sid)
                min_kb, max_kb = pimg._wbounds(ctx)
                if budget_kb < 1 or budget_kb > max_kb * 2:
                    self._send_error_json("Bütçe aralık dışında (%s-%s KB önerilir)" % (min_kb, max_kb), 400)
                    return
                self._send_json(get_image_result(sid, budget_kb))
                return
            if path == "/api/video":
                try:
                    budget_kb = float((qs.get("budget_kb") or [str(config.VIDEO["default_budget_kb"])])[0])
                except ValueError:
                    self._send_error_json("budget_kb sayı olmalı", 400)
                    return
                try:
                    self._send_json(get_video_result(budget_kb))
                except ValueError as e:
                    self._send_error_json(str(e), 400)
                return
            if path == "/api/experiments":
                fpath = os.path.join(config.RESULT_DIR, "experiments.json")
                if not os.path.isfile(fpath):
                    self._send_error_json("experiments.json yok; önce python3 benchmark.py çalıştırın", 404)
                    return
                with open(fpath, "r", encoding="utf-8") as f:
                    self._send_json(json.load(f))
                return
            if path == "/api/health":
                self._send_json({"ok": True, "time": time.time()})
                return
            # API dışındaki istekler statik dosya olarak sunulur.
            if path == "/" or path == "":
                self._serve_file(os.path.join(config.WEB_DIR, "index.html"))
                return
            if path.startswith("/assets/"):
                root = config.ASSET_DIR
                rel = path[len("/assets/"):]
            elif path.startswith("/cache/"):
                root = config.CACHE_DIR
                rel = path[len("/cache/"):]
            elif path.startswith("/results/"):
                root = config.RESULT_DIR
                rel = path[len("/results/"):]
            else:
                root = config.WEB_DIR
                rel = path.lstrip("/")
            rel = os.path.normpath(rel).lstrip("/")
            full = os.path.abspath(os.path.join(root, rel))
            root_abs = os.path.abspath(root)
            if not (full == root_abs or full.startswith(root_abs + os.sep)):
                self._send_error_json("Yasak yol", 403)
                return
            self._serve_file(full)
        except Exception as e:
            traceback.print_exc()
            try:
                self._send_json({"error": "Sunucu hatası: %s" % e}, status=500)
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser(description="BMT317 mini codec dashboard sunucusu")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print("=" * 62)
    print("  BMT317 - İçerik Duyarlı Adaptif Sıkıştırma ve Bit Bütçesi Motoru")
    print("  Dashboard : http://%s:%d" % (args.host, args.port))
    print("  Durdurmak : Ctrl+C")
    print("=" * 62)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatılıyor...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
