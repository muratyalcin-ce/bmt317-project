# Kısıtlı Bant Genişliği İçin İçerik Duyarlı Adaptif Görüntü Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru

**BMT317 Algoritmalar Dönem Projesi — Gazi Üniversitesi Bilgisayar Mühendisliği**

Kayıtlı bir görsel veya videonun toplam bit bütçesi (ör. 64 kbps × 4 sn) bellidir. Motor görüntüyü 64×64 karolara böler, içeriğine göre önem ağırlığı çıkarır, her karoya farklı **çözünürlük + kalite** modu atar ve bütçeyi dört farklı algoritmayla karolara dağıtır. Sonuç **gerçekten sıkıştırılmış bir `.bmb` / `.bmv` bit akışı** olarak üretilir, kendi decoder'ımızla geri açılır; PSNR / SSIM / WPSNR ve gerçek dosya boyutu ölçülür.

> **Tek cümlelik fikir:** YouTube'un ve modern codec'lerin örtük yaptığı içerik-duyarlı bit tahsisini karo bazında, dört algoritmayla açık, ölçülebilir ve gerçek bir bit akışı üzerinde gösteriyoruz.

---

## 1. Hızlı Başlangıç

### Gereksinimler
- Python 3.10+ (bu makinede 3.14.10 ile çalıştırıldı)
- `numpy`, `Pillow`, `imageio-ffmpeg` (mp4 okuma/yazma için ffmpeg ikilisini paketle birlikte getirir)

```bash
python3 -m pip install --user -r requirements.txt
# Bu makinede pip yoktu; gerekirse önce:
#   curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
#   python3 /tmp/get-pip.py --user --break-system-packages
```

> **Sunumda internet gerekmez.** Tüm bağımlılıklar ve Chart.js (`web/vendor/chart.umd.min.js`) yereldir; veriler `cache/` ve `results/` altında hazırdır.

### Çalıştırma

```bash
# 1) (İsteğe bağlı) Demo önbelleklerini doğrula / yeniden üret
python3 prepare_demo.py                    # eksik olanları hazırlar
python3 prepare_demo.py --force --video --benchmark   # her şeyi baştan üretir (~30-40 sn)

# 2) Sunucuyu başlat
python3 server.py            # http://127.0.0.1:8000
# port değiştirmek için: python3 server.py --port 8080

# 3) (İsteğe bağlı) Testler
python3 tests/test_codec.py
python3 tests/test_allocators.py
python3 tests/test_pipeline.py
```

Sunucu yalnızca Python standart kütüphanesi `http.server` kullanır (Flask/Streamlit yok). Arayüz tamamen Türkçe ve koyu temalıdır; projeksiyonda okunaklıdır.

### Raporu (DOCX / PDF) yeniden üretmek

Raporun kaynağı `RAPOR.md` dosyasıdır; kapak, içindekiler (sayfa numaralı), tablolar, formüller ve şekillerle birlikte Word/PDF çıktısı `docs/` altındadır:

- `docs/BMT317_Proje_Raporu.docx` — teslim edilecek Word raporu
- `docs/BMT317_Proje_Raporu.pdf` — aynı raporun PDF kopyası
- `docs/figures/` — raporda kullanılan mimari diyagramı ve dashboard bölüm görüntüleri

```bash
python3 -m pip install --user -r requirements-report.txt   # python-docx + pymupdf (yalnızca rapor üretimi için)
python3 tools/build_report_docx.py                         # DOCX + PDF (PDF için LibreOffice/soffice gerekir)
python3 tools/build_report_docx.py --no-pdf                # yalnızca DOCX
python3 tools/make_pipeline_figure.py                      # mimari diyagramı yeniden çizer
```

> Kapaktaki `[Öğrenci 1 …]` / `[Öğrenci 2 …]` alanlarını teslimden önce kendi adınız ve numaranızla değiştirin: `RAPOR.md` içindeki `**Ekip:**` satırını düzenleyip `tools/build_report_docx.py` dosyasını yeniden çalıştırmak yeterlidir (kapak bilgisi oradan okunur).

---

## 2. Demo Akışı (sunumda 5 dakikalık tur)

1. **Görsel sekmesi** açılır; “Gece Şehri” örneği, **128 kbps → 47 KB** varsayılan bütçeyle otomatik hesaplanır.
   - “Önem haritası” kutusu işaretlenir: gökyüzü düşük, bina siluetleri/kenarlar yüksek ağırlık.
   - Orijinal görüntü üzerinde bir **dikdörtgen sürüklenir** → alttaki “Senkron zoom” şeridinde aynı bölge 5 yöntemde yan yana büyütülür.
   - `Kaplama: Kalite haritası / Etkin çözünürlük / Mod haritası` ile karoların nasıl farklılaştığı görülür.
2. **Greedy animasyonu**: `Başlat` → karolar sırayla en düşük moddan yükselir, bütçe çubuğu dolar; her adımda karo, eski/yeni mod, +bayt, oran görünür.
3. **RD düzlemi**: karolar arasında gezinilir (veya orijinalde bir karoya tıklanır); aday mod noktaları, alt dışbükey zarf, eğimi −λ/A olan teğet ve λ görülür. “λ = bitin gölge fiyatı.”
4. **Bütçe değiştirilir** (12 KB / 47 KB / 188 KB veya slider): RD eğrisi, mod dağılımı, waterfall ve tüm metrikler yeniden gerçek kodlamayla hesaplanır.
5. **Video sekmesi**: 4 sn kısa klip, 3 senkron oynatıcı (Orijinal / Uniform / Modern). Zaman × karo mod haritasında gökyüzü şeridinde düşük çözünürlük, bina şeridinde tam çözünürlük; gri sütunlar **skip** kareleri (1 bayt). 32 KB’de Modern %97 bütçe kullanımıyla 23.02 dB, Uniform %37 ile 21.66 dB.
6. **Deneyler sekmesi**: ölçeklenebilirlik grafiği (DP 10.000 karoda bellek sınırına takılır; Greedy/Lagrangian 50.000’de <0.4 sn), DP’ye göre optimalite farkı, Pillow JPEG referansı, Huffman kazancı %42.7.
7. **Algoritmalar sekmesi**: mimari, karmaşıklık tablosu, tasarım gerekçeleri, gerçek dünya eşlemesi, sınırlamalar.

Örnek görseller: alacakaranlık şehir, portre, fiyort manzarası, e-kitap sayfası ve çilek dokusu (5 örnek). Her biri `assets/samples/` altındadır.

---

## 3. Dosya Yapısı

```
proje/
  README.md                  # bu dosya
  RAPOR.md                   # rapor kaynağı (Markdown)
  docs/BMT317_Proje_Raporu.docx  # teslim edilecek Word raporu (kapak, içindekiler, tablolar, şekiller)
  docs/BMT317_Proje_Raporu.pdf   # aynı raporun PDF kopyası
  docs/SUNUM.md              # slayt slayt 10–12 dk sunum akışı + olası sorular
  docs/screenshots/          # yedek ekran görüntüleri (6 adet)
  docs/figures/              # raporda kullanılan mimari diyagramı + dashboard figürleri
  docs/yedek_demo.mp4        # yedek ekran kaydı (tüm sekmelerde kısa tur)
  tools/build_report_docx.py # RAPOR.md -> DOCX/PDF (python-docx + LibreOffice + PyMuPDF)
  tools/make_pipeline_figure.py # mimari diyagramı üretir
  requirements.txt           # uygulama bağımlılıkları
  requirements-report.txt    # yalnızca rapor üretimi için ek bağımlılıklar
  prepare_demo.py            # RD bağlamları, eğriler, video, benchmark önbelleği
  server.py                  # stdlib http.server + /api/* + statik dosyalar
  config.py                  # örnekler, video sabitleri, yollar
  codec.py                   # mini-JPEG: DCT, kuantizasyon, zigzag, RLE, Huffman, .bmb
  analysis.py                # karo ızgarası, önem haritası, mod merdiveni, RD tablosu
  allocators.py              # uniform_bs, greedy, lagrangian, dp_reference
  metrics.py                 # PSNR, SSIM (11×11 Gauss), WPSNR
  pipeline_image.py          # görsel uçtan uca + .bmb encode/decode + önbellek
  pipeline_video.py          # video uçtan uca (intra+skip) + .bmv + mp4 + önbellek
  benchmark.py               # deneyler -> results/experiments.json
  tests/test_codec.py        # codec + metrik testleri
  tests/test_allocators.py   # tahsis testleri (brute-force DP, zarf, bütçe)
  tests/test_pipeline.py     # uçtan uca bütçe garantisi, RD eğrisi, video
  web/                       # index.html, style.css, app.js, vendor/chart.umd.min.js
  assets/                    # örnek görseller + clip.mp4
  cache/                     # önceden hesaplanmış RD tabloları, eğriler ve video sonuçları
                             # (cache/decoded/ çalışma zamanında üretilir; .gitignore'da hariçtir)
  results/experiments.json   # benchmark çıktısı (dashboard bunu okur)
```

---

## 4. Yöntem Özeti

### 4.1 İçerik analizi
- Görüntü 64×64 karolara bölünür; kenarlar kopyalanarak 64’ün katına tamamlanır, çözümde kırpılır.
- Karo önem ağırlığı: `w_i = 0.25 + 0.75·normalize(0.45·gradyan + 0.35·varyans + 0.20·merkez)`.
  - Taban 0.25: düz alanlara sıfır önem verip bantlaşmayı önler.
  - Tavan 1.0: gürültülü dokunun tüm bütçeyi sömürmesini engeller.

### 4.2 Aday mod merdiveni
`(down, Q)` çifti: `down ∈ {1,2,4,8}` (karo çözünürlüğü 64/piksel), `Q ∈ {30..92}`. Görselde 9 mod: `1/8 Q30, 1/4 Q45, 1/4 Q75, 1/2 Q45, 1/2 Q70, Tam Q30, Tam Q50, Tam Q75, Tam Q92` (maliyete göre sıralanır). Videoda 8 mod (Q35…Q90).

### 4.3 RD tablosu (iki geçişli, gerçek ölçüm)
Her `(karo, mod)` çifti gerçekten kodlanır: `F = C f Cᵀ` 8×8 DCT → JPEG taban tablolarının Q ile ölçeklenmiş haliyle kuantizasyon → zigzag → sıfır koşusu RLE → semboller. Tüm sembol frekanslarından **tek bir statik kanonik Huffman tablosu** üretilir. Her çift için:
- `R_i(m)`: byte hizalı payload baytı (`ceil(bit/8)`),
- `D_i(m) = w_i · SSE_i(m)` (ağırlıklı bozulma; SSE RGB üzerinde gerçek decode çıktısıyla ölçülür).

Bu tablo tüm tahsis yöntemlerine **aynı girdi** olarak verilir → adil karşılaştırma. Görselde 192 karo × 9 mod ≈ 1536 kodlama; önbellekli analiz ~0.8 sn.

### 4.4 Dört tahsis yöntemi (aynı alt problem)
Bütçe `B = round(kbps × 1000 / 8 × süre)` bayt; başlık payı düşülür. Payload bütçesi `B_pay = B − başlık`.

| Yöntem | Yaklaşım | Zaman | Bellek | Özet |
|---|---|---|---|---|
| **Uniform + Binary Search** | Arama | `O(T log L)` | `O(1)` ek | Tüm karolara aynı mod; toplamı bütçeye sığan en yüksek modu binary search ile bulur. Baseline. |
| **Greedy Artımlı** | Açgözlü + max-heap | `O(T·L·log T)` | `O(T·L)` | En düşük moddan başlar; `ΔD/ΔR` oranı en yüksek yükseltmeyi yapar, bütçe yetmeyince durur. |
| **Lagrangian RDO** | Dışbükey zarf + λ | `~O(T·L·K)` | `O(T·L)` | Her karo için alt dışbükey zarf (stack); `min D + λR` seçimi; bütçeyi aşmayan en küçük λ binary search; kalan bütçeye zarf üzerinde küçük greedy tamamlama. |
| **DP Referans** | Dinamik Programlama (Multiple-Choice Knapsack) | `O(T·B_u·L)` pseudo-poly | `O(T·B_u)` | Bütçe `u` baytlık birimlere bölünür (maliyetler yukarı yuvarlanır); `dp[t][b] = min_m(dp[t−1][b−c] + D)`; geri izleme. Gerçek görselde `u = 1 B` (≈220 KB'a kadar tam optimal; daha büyük bütçede `u = ceil(B_pay / 220000)`), sentetikte 64 B. |

**Bütçe garantisi:** Her yöntem yalnızca `sum R_i(seçilen) ≤ B_pay` olan çözüm döndürür; dosya = başlık + karo payload’ları olduğundan üretilen `.bmb` her zaman `≤ B` bayttır (test edilir).

### 4.5 Mini-JPEG codec (`.bmb`)
- RGB → YCbCr 4:4:4 → 8×8 bloklar → DCT → kuantizasyon → zigzag → RLE → kanonik Huffman → byte hizalı bit akışı.
- Semboller (194): DC kategorileri 0..15, AC `(run 0..15, size 1..11)` + EOB + ZRL; her sembole sahte frekans 1 eklenir (tanımsız kod kalmaz).
- **Kapsayıcı:** `BMB1` sihirli baytı, sürüm, genişlik/yükseklik (uint16), karo boyu, ızgara (satır/sütun), mod sayısı, mod tablosu `(down,q)`, 194 Huffman kod uzunluğu, karo başına mod indeksi (uint16) ve karo payload’ları. Görselde başlık 609 bayt.
- **Karo başına byte hizalama** bilinçli tercih: birkaç bit israf eder ama karo boyutları kesin toplanır ve bütçe garantisi kanıtlanır.
- Decoder aynı kodu kullanır (`decode_tile_from_stream`) ve bit akışından katsayıları birebir geri üretir (test: katsayı eşitliği + PSNR).

### 4.6 Video modu (intra + skip)
- 4 sn, 10 fps, 512×288, 40 kare. Kare farkı ortalaması (0..255) eşiğin (<0.8) altındaysa kare **skip** edilir (önceki decode karenin kopyası, 1 bayt). 16 kare skip (ilk 6 sabit + son 10 sabit).
- Normal kareler için RD tabloları gerçek kodlamayla çıkarılır; tüm kareler için **tek global Huffman tablosu**.
- **Zamansal bütçe:** frame önem skoru = `0.5·normalize(karmaşıklık) + 0.5·normalize(hareket)`; 5 karelik hareketli ortalama ile yumuşatılır; önem = `0.35 + 0.65·normalize(skor)`. Önce her kareye minimum payload garanti edilir (water-filling), kalan bütçe önem oranında paylaştırılır.
- **Kare içi:** Modern = Lagrangian RDO; Uniform baseline = normal karelere eşit bütçe + kare içinde tek mod (binary search).
- Gerçek bit akışı `.bmv`: global başlık (230 B: 15 + 16 mod + 194 Huffman + 5 skip bit kümesi) + normal kare başlığı (1 + 40 bayt mod indeksi) + karo payload’ları + skip işareti (1 bayt). Decoder kareleri geri üretir; izleme için ffmpeg/libx264 ile mp4 yazılır (mp4 sadece görüntüleme, ölçülen boyut `.bmv`).
- **Dürüst sınır:** hareket telafisi / inter-frame prediction yoktur.

### 4.7 Metrikler
- **PSNR:** RGB MSE üzerinden `10·log10(255²/MSE)`.
- **SSIM:** gri seviye, 11×11 Gauss (σ=1.5), ayrılabilir filtre (kendi kodumuz).
- **WPSNR:** `10·log10(255² / (Σ w_i·SSE_i / Σ w_i·A_i))` — “önemli bölgelerde kalite”yi ölçer.

---

## 5. Deneysel Sonuçlar (özet)

Ayrıntılı ve güncel sayılar `results/experiments.json` içindedir; dashboard **Deneyler** sekmesi bunu okur. Aşağıdaki özet bu dosyadan alınmıştır (makine: x86_64 Linux, 24 çekirdek, Python 3.14.10, NumPy 2.5.5).

### A) Ölçeklenebilirlik (sentetik RD tabloları, 8 mod, DP birimi 64 B)
| T (karo) | Greedy (ms) | Lagrangian (ms) | DP durum | DP süre (ms) | DP tahmini işlem | L – DP |
|---:|---:|---:|---|---:|---:|---|
| 100 | 0.57 | 0.98 | ok | 2.87 | 320.000 | 3/100 karo · %0.66 |
| 500 | 2.67 | 3.53 | ok | 19.86 | 7.656.000 | aynı seçim |
| 1.000 | 5.42 | 7.54 | ok | 58.13 | 31.144.000 | aynı seçim |
| 5.000 | 27.12 | 35.52 | ok | 750.74 | 780.440.000 | aynı seçim |
| 10.000 | 55.81 | 78.50 | bellek sınırı (200 MB) | — | 3.128.080.000 | — |
| 50.000 | 281.62 | 349.18 | bellek sınırı (200 MB) | — | 77.831.600.000 | — |

Greedy ve Lagrangian ~`T log T` / `T` ölçeklenirken DP'nin geri izleme tablosu `T·B_u` ile büyür; 10.000 karoda 200 MB sınırı aşılır. **Modern yöntemin gerekliliğinin deneysel kanıtı budur.** Büyük T'de Lagrangian ile DP'nin aynı seçimi bulması beklenen bir sonuçtur: Lagrangian dışbükey zarf üzerinde LP gevşetmesini, DP ise tam sayılı problemi çözer; T arttıkça integralite açığı ~`O(1/T)` küçülür ve bu sette T ≥ 500'de LP çözümü integral çıkar. Bu ölçekte asıl fark kalitede değil, süre ve bellektedir.

**Zor küçük örnekler** (kaba maliyet adımları, dışbükey olmayan ara modlar, sıkı bütçe; DP 1 B birimle tam optimal):
| Örnek | T | Bütçe (B) | Greedy – DP (%) | Lagrangian – DP (%) | Farklı seçim | DP'nin zarf dışı seçimi |
|---|---:|---:|---:|---:|---:|---:|
| zor-1 | 16 | 2.136 | 51.91 | 17.87 | 2/16 | 0/16 |
| zor-2 | 24 | 3.306 | 37.45 | 9.36 | 2/24 | 0/24 |
| zor-3 | 32 | 4.475 | 33.36 | 6.96 | 4/32 | 0/32 |
| zor-4 | 48 | 6.766 | 35.74 | 3.99 | 2/48 | 1/48 |

Bu örneklerde Lagrangian yalnızca zarf noktalarını kullanabildiği için DP'nin %3.99–17.87 gerisinde kalıyor; Greedy ise %33–52 daha kötü. `zor-4`'te DP'nin zarf dışı bir modu bütçeyi tam doldurmak için seçmesi, iki yöntemin farklı arama uzaylarına baktığını gösterir.

### B) Optimalite farkı — “Gece Şehri” (1024×768, 192 karo, 9 mod, başlık 609 B; DP 1 B birimle tam optimal)
| Bütçe | Uniform WPSNR | Greedy | Lagrangian | DP | Uniform kullanım | Greedy | Lagrangian | DP |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 KB | 22.39 | 23.69 | 23.83 | 23.86 | 65.6% | 99.1% | 98.5% | 100.0% |
| 24 KB | 22.78 | 25.62 | 25.94 | 26.01 | 50.4% | 98.7% | 98.3% | 100.0% |
| 48 KB | 25.30 | 29.37 | 29.45 | 29.52 | 77.8% | 100.0% | 98.9% | 100.0% |
| 72 KB | 25.30 | 32.84 | 33.20 | 33.23 | 51.9% | 99.8% | 99.7% | 100.0% |
| 100 KB | 30.07 | 40.49 | 40.63 | 40.72 | 73.4% | 100.0% | 99.8% | 100.0% |
| 140 KB | 47.21 | 47.52 | 47.66 | 47.66 | 94.4% | 99.8% | 99.9% | 100.0% |
| 180 KB | 47.21 | 48.74 | 48.74 | 48.74 | 73.4% | 99.9% | 99.9% | 99.9% |

Lagrangian, DP'ye WPSNR'de en fazla 0.094 dB, amaç değerinde %2.19 uzak; 140 ve 180 KB'de ikisi aynı WPSNR'ye ulaşıyor. Greedy amaç değerinde %0–9.59 daha kötü; Uniform 0.45–10.65 dB geride kalıyor ve bütçenin yalnızca %50–94'ünü kullanabiliyor. Seçimler 24–100 KB arasında 4–19 karoda farklı (192 karonun %90–98'i aynı); bu beklenen bir sonuç, çünkü iki yöntem de aynı dışbükey zarf noktalarını aday görüyor ve fark bütçe sınırındaki birkaç karodan geliyor. Aradaki farkı net görmek için yukarıdaki zor örnekler daha açıklayıcı.

### C) Harici referans: Pillow JPEG (aynı dosya boyutuna binary search)
| Bütçe | JPEG q | JPEG PSNR / SSIM | Modern PSNR / SSIM | Uniform PSNR |
|---:|---:|---|---|---|
| 24 KB | 12 | 27.94 / 0.8641 | 27.47 / 0.8310 | 24.85 |
| 48 KB | 34 | 32.09 / 0.9404 | 30.66 / 0.9016 | 27.40 |
| 72 KB | 49 | 32.70 / 0.9515 | **33.63** / 0.9352 | 27.40 |
| 100 KB | 78 | 45.63 / 0.9965 | 40.07 / 0.9764 | 31.87 |
| 140 KB | 94 | 50.72 / 0.9993 | 48.65 / 0.9987 | 48.13 |
| 180 KB | 95 | 51.35 / 0.9995 | 49.96 / 0.9989 | 48.13 |

Dürüst sonuç: Olgun Pillow JPEG (4:2:0 + optimize edilmiş standart tablolar) çoğu noktada önde; Modern yöntemimiz 72 KB’de öne geçer, 100+ KB’de 1–5 dB geride kalır. Bunun nedenleri: bizim mod merdivenimizin kaba olması (Tam Q30→Q50→Q75→Q92), 64×64 karo bağımsızlığı + byte hizalama ve kroma alt örnekleme olmaması. Buna karşın kendi codec’imizle Uniform’a karşı 5–13 dB kazanç sağlıyoruz.

### D) Huffman vs 8-bit sabit kod (64 KB, Modern seçimi)
- 94.775 sembol + 142.803 ek bit
- Huffman payload: **64.594 B**; 8-bit sabit kod: 112.626 B → **%42.7 kazanç** (bit düzeyinde, byte hizalamasız)

### Video (4 sn, 512×288, 40 kare, 16 skip)
| Bütçe | Uniform dosya / kullanım / PSNR | Modern dosya / kullanım / PSNR |
|---:|---|---|
| 32 KB | 12.035 B / %36.7 / 21.66 dB | **31.839 B / %97.2 / 23.02 dB** |
| 64 KB | 61.385 B / %93.7 / 23.97 dB | 63.485 B / %96.9 / 24.00 dB |
| 128 KB | 61.385 B / %46.8 / 23.97 dB | **124.886 B / %95.3 / 25.36 dB** |

---

## 6. Hazır Kütüphaneler ve Gerekçeleri

| Kütüphane | Nerede? | Neden meşru? |
|---|---|---|
| **numpy** | DCT matris çarpımı, dizi işlemleri, DP iç döngüsü vektörizasyonu, SSIM | Algoritma mantığı (DCT matrisi, kuantizasyon, RLE, Huffman, zarf, DP, tahsisler) tarafımızca yazıldı; numpy yalnızca sayısal dizi altyapısı. |
| **Pillow** | Görsel dosyası okuma/yazma + **yalnızca harici JPEG referansı** | Çekirdek codec değildir; `cv2.imencode`/PIL JPEG çekirdekte kullanılmaz. |
| **imageio-ffmpeg** | mp4 kare okuma/yazma (video modu) | Sıkıştırma algoritması değil; girdi/çıktı ve izleme amaçlı H.264 mp4 üretimi. |
| **Chart.js (yerel)** | Grafik çizimi | Sunum görselliği; CDN yok, `web/vendor/` altında yerel kopya. `web/app.js` tüm hesaplamayı sunucudan alır. |
| **Python `http.server`** | Dashboard sunucusu | Standart kütüphane; ek framework kurulum riski yok. |
| **Python `heapq`, `struct`, `json`** | Öncelik kuyruğu (Huffman, greedy), ikili kapsayıcı, JSON | Standart kütüphane. |

**Core algoritmalar bize ait:** 2B DCT matrisi, JPEG kuantizasyon ölçekleme, zigzag, DC/AC RLE, kanonik Huffman ağacı + kodlama/çözme, `.bmb`/`.bmv` kapsayıcı, önem haritası, alt dışbükey zarf, λ binary search, greedy heap tahsisi, DP knapsack, PSNR/SSIM/WPSNR.

**Varlık lisansları:** `gece_sokak` (Picsum #1067), `portre` (#1025), `manzara` (#1015), `metin` — e-kitap sayfası (#367), `doku` (#1080) — Unsplash lisansı; `clip.mp4` `gece_sokak` görselinden pan/zoom ile üretildi. Ayrıntılar `config.py` içindedir.

---

## 7. Testler

```bash
python3 tests/test_codec.py       # metrikler, Huffman prefix-free, karo roundtrip (birebir katsayı), .bmb başlık/kırpma
python3 tests/test_allocators.py  # uniform BS doğruluğu, greedy adım tutarlılığı, zarf dışbükeyliği,
                                  # DP vs brute-force (birebir optimum), DP <= greedy, bellek sınırı işaretleme
python3 tests/test_pipeline.py    # 4 bütçede gerçek .bmb <= bütçe; PSNR/WPSNR/SSIM tutarlılığı; içerik-duyarlılık;
                                  # RD eğrisi/RD düzlemi; video sonuçları ve skip sayısı; dosya boyutu = başlık + kareler
```

Tüm testler bu makinede geçmektedir. `test_pipeline.py` hızlıdır (~10 sn); video testi `cache/video/result_*.json` dosyalarını doğrular.

---

## 8. Bilinen Sınırlamalar / Gelecek İşler

- Codec 4:4:4’tür (kroma alt örnekleme yok); Huffman statik ve tek tablodur (bağlamsal/aritmetik kodlama yok).
- Karolar bağımsız kodlanır, karo başına byte hizalanır (küçük bit israfı, büyük bütçe garantisi kolaylığı).
- Video yalnızca intra + skip’tir; hareket telafisi, P/B kare, artık (residual) kodlama yoktur. Oranlar H.264/AV1’in gerisindedir.
- DP bütçe birimi yuvarlaması nedeniyle gerçek görselde tam optimal olmayabilir (küçük birimle optimala yaklaşır; bellek `T·B_u` ile büyür). 10.000+ karoda sentetik deneyde bellek sınırına takılır.
- VMAF gibi algısal metrikler ve quadtree bölütleme kapsam dışıdır (gelecek iş).
- Dashboard sunucusu tek kullanıcılı demo için tasarlanmıştır; canlı yayın / gerçek zamanlı akış hedefi yoktur (offline iki geçişli).

---

## 9. “Bitti” Kontrol Listesi

- [x] `tests/test_codec.py`, `tests/test_allocators.py`, `tests/test_pipeline.py` geçer.
- [x] Her yöntem için gerçek `.bmb` üretilir, decode edilir; dosya boyutu ≤ bütçe; PSNR/SSIM/WPSNR koddan hesaplanır.
- [x] `python3 server.py` sonrası dashboard çevrimdışı (internet kapalıyken) tüm sekmelerle çalışır; konsolda hata yoktur.
- [x] Demo akışı: görsel seç → bütçe değiştir → yöntemleri yan yana gör → zoom → Greedy animasyonu → RD düzlemi → Deneyler sekmesi.
- [x] `README.md`, `RAPOR.md`, `docs/BMT317_Proje_Raporu.docx`, `docs/BMT317_Proje_Raporu.pdf`, `docs/SUNUM.md`, yedek ekran görüntüleri (`docs/screenshots/`, `docs/figures/`) ve yedek demo videosu mevcut.
- [x] Yönerge şartları: ≥3 algoritma (Uniform+BS, Greedy, Lagrangian RDO, DP, Huffman), ≥2 tasarım yaklaşımı (arama, açgözlü, dinamik programlama, dışbükey zarf/RDO), aynı alt problem 4 yöntemle, Big-O tablosu, doğruluk/süre/kalite/ölçeklenebilirlik analizi, temel mantık koda ait + hazır kütüphane gerekçeleri.
