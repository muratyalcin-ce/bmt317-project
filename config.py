"""Projenin ortak ayarları burada tutulur.

Örnek görsellerin adları ve açıklamaları, video testi için kullanılan sabitler
ve klasör yolları tek bir yerde toplanır. Böylece sunucu, analiz kodu ve
dashboard aynı bilgileri kullanır. Örneğin yeni bir görsel eklemek istediğimizde
sadece bu dosyadaki listeyi güncellememiz yeterli olur.
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(BASE_DIR, "assets")
SAMPLE_DIR = os.path.join(ASSET_DIR, "samples")
CACHE_DIR = os.path.join(BASE_DIR, "cache")
DECODED_DIR = os.path.join(CACHE_DIR, "decoded")
RD_DIR = os.path.join(CACHE_DIR, "rd")
CURVE_DIR = os.path.join(CACHE_DIR, "curves")
VIDEO_CACHE_DIR = os.path.join(CACHE_DIR, "video")
RESULT_DIR = os.path.join(BASE_DIR, "results")
WEB_DIR = os.path.join(BASE_DIR, "web")

# Görsel modunda bant genişliğini bit cinsinden bir süreyle çarparak toplam bütçeyi buluyoruz.
# Arayüzdeki hazır ayarlar 3 saniyelik bir iletim süresi varsayar.
IMAGE_DURATION_S = 3.0
BANDWIDTH_PRESETS = [
    {"label": "32 kbps", "kbps": 32},
    {"label": "128 kbps", "kbps": 128},
    {"label": "512 kbps", "kbps": 512},
]

SAMPLES = [
    {
        "id": "gece_sokak",
        "title": "Gece Şehri",
        "desc": "Alacakaranlıkta çekilmiş bir şehir manzarası. Gökyüzü düz ve sakin, binalar ise kenarları ve ince detaylarıyla dikkat çekiyor.",
        "file": "gece_sokak.jpg",
        "source": "Picsum Photos #1067 (Unsplash lisansı)",
    },
    {
        "id": "portre",
        "title": "Portre",
        "desc": "Yumuşak bir arka planın önünde duran bir köpek portresi. Yüz detayı merkezde; arka plan ise düşük frekanslı olduğu için kolay sıkıştırılıyor.",
        "file": "portre.jpg",
        "source": "Picsum Photos #1025 (Unsplash lisansı)",
    },
    {
        "id": "manzara",
        "title": "Manzara (Fiyort)",
        "desc": "Fiyort manzarası. Gökyüzü geniş ve düz, dağlar ve su yansıması ise içerik-duyarlı tahsisin farkını göstermek için güzel bir örnek.",
        "file": "manzara.jpg",
        "source": "Picsum Photos #1015 (Unsplash lisansı)",
    },
    {
        "id": "metin",
        "title": "E-kitap Sayfası",
        "desc": "İnternetten alınmış bir e-kitap okuyucu fotoğrafı. Ekrandaki yazılar keskin kenarlar oluştururken çevredeki kumaş ve doğa dokusu yumuşak kalıyor.",
        "file": "metin.jpg",
        "source": "Picsum Photos #367 (Unsplash lisansı)",
    },
    {
        "id": "doku",
        "title": "Dokulu Sahne",
        "desc": "Yakın plandan çekilmiş çilekler. Yoğun doku ve yüksek varyans sayesinde içerik analizinin en çok zorlandığı örneklerden biri.",
        "file": "doku.jpg",
        "source": "Picsum Photos #1080 (Unsplash lisansı)",
    },
]

VIDEO = {
    "id": "gece_pan",
    "title": "Gece Şehri - yatay kaydırma ve sabit bekleme",
    "desc": "4 saniyelik kısa bir klip: ilk 7 ve son 10 kare sabit duruyor, aradaki karelerde görüntü yavaşça yatay kayıyor.",
    "file": "clip.mp4",
    "width": 512, "height": 288, "fps": 10, "frames": 40,
    "duration_s": 4.0,
    "budgets_kb": [32, 64, 128],   # Video deneyindeki 4 saniyelik klip için bu bütçeler yaklaşık 64, 128 ve 256 kbps hıza karşılık gelir.
    "default_budget_kb": 32,
    "tile_size": 64,
    "skip_diff_threshold": 0.8,     # İki kare arasındaki ortalama fark bu değerin altında kalırsa kare hiç kodlanmaz ve atlanır.
    "skip_overhead_bytes": 2,       # Atlanan kareyi göstermek için bit akışına yazılan küçük işaretin bayt cinsinden maliyeti.
}

METHOD_LABELS = {
    "uniform": "Uniform + Binary Search",
    "greedy": "Greedy Artımlı Tahsis",
    "lagrangian": "Lagrangian RDO",
    "dp": "DP Referans (Knapsack)",
}
