"""Proje yapılandırması: örnek görseller, video ayarları, yollar."""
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

# Görsel modu: 3 saniyelik iletim penceresi varsayımı (bant genişliği x süre)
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
        "desc": "Alacakaranlık gökyüzü, bina siluetleri, ışıklar. Düz alan + keskin kenar + doku bir arada.",
        "file": "gece_sokak.jpg",
        "source": "Picsum Photos #1067 (Unsplash lisansı)",
    },
    {
        "id": "portre",
        "title": "Portre",
        "desc": "Yüz detayı ve yumuşak arka plan: önemli bölge merkezde, arka plan düşük frekanslı.",
        "file": "portre.jpg",
        "source": "Picsum Photos #1025 (Unsplash lisansı)",
    },
    {
        "id": "manzara",
        "title": "Manzara (Fiyort)",
        "desc": "Geniş gökyüzü, dağ dokusu ve su yansıması: içerik-duyarlı tahsisin klasik örneği.",
        "file": "manzara.jpg",
        "source": "Picsum Photos #1015 (Unsplash lisansı)",
    },
    {
        "id": "metin",
        "title": "Ekran Görüntüsü / Metin",
        "desc": "Keskin yazı kenarları ve düz koyu alanlar: metin bölgeleri tam çözünürlük ister.",
        "file": "metin.jpg",
        "source": "Yerel ekran görüntüsünden 1024x768'e ölçeklendi",
    },
    {
        "id": "doku",
        "title": "Dokulu Sahne",
        "desc": "Yüksek frekanslı çilek dokusu: yüksek gradyan enerjisi, yüksek varyans.",
        "file": "doku.jpg",
        "source": "Picsum Photos #1080 (Unsplash lisansı)",
    },
]

VIDEO = {
    "id": "gece_pan",
    "title": "Gece Şehri — yatay kaydırma + sabit bekleme",
    "desc": "4 sn, 10 fps, 512x288. İlk 7 ve son 10 kare sabit (skip adayı), arada yavaş pan.",
    "file": "clip.mp4",
    "width": 512, "height": 288, "fps": 10, "frames": 40,
    "duration_s": 4.0,
    "budgets_kb": [32, 64, 128],   # 64 kbps, 128 kbps, 256 kbps x 4 sn
    "default_budget_kb": 32,
    "tile_size": 64,
    "skip_diff_threshold": 0.8,     # ortalama mutlak fark (0..255) bu değerin altındaysa skip
    "skip_overhead_bytes": 2,       # skip karesi için bit akışındaki küçük işaret baytı
}

METHOD_LABELS = {
    "uniform": "Uniform + Binary Search",
    "greedy": "Greedy Artımlı Tahsis",
    "lagrangian": "Lagrangian RDO",
    "dp": "DP Referans (Knapsack)",
}
