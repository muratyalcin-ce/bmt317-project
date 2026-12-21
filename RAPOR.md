# BMT317 Algoritmalar Dönem Projesi Raporu
## Kısıtlı Bant Genişliği İçin İçerik Duyarlı Adaptif Görüntü Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru

**Ekip:** [Öğrenci 1 – Ad Soyad / No] · [Öğrenci 2 – Ad Soyad / No]  
**Ders:** BMT317 Algoritmalar — Gazi Üniversitesi Teknoloji Fakültesi Bilgisayar Mühendisliği  
**Ders Sorumlusu:** Doç. Dr. Adem Tekerek  
**Tarih:** Aralık 2026

---

## Özet

Kayıtlı bir görsel veya videonun kısıtlı bir bant genişliğinde (ör. 64 kbps) iletileceğini varsayıyoruz. Toplam bit bütçesi `B = bant genişliği × süre / 8` ile sabittir. Geliştirdiğimiz motor görüntüyü 64×64 karolara böler, içerik önemini (gradyan, varyans, merkez önceliği) ölçer, her karo için çözünürlük × kalite modlarından oluşan bir aday merdiveni kurar ve her `(karo, mod)` çiftini **gerçekten kodlayarak** `(R_i(m), D_i(m))` rate-distortion (RD) tablosunu üretir. Aynı alt problemi — karo başına bit tahsisi — dört farklı algoritmayla çözer: **Uniform + Binary Search** (arama), **Greedy artımlı tahsis** (açgözlü, max-heap), **Lagrangian RDO** (alt dışbükey zarf + λ, modern optimizasyon) ve referans olarak **Multiple-Choice Knapsack DP** (dinamik programlama). Tahsis sonucu kendi yazdığımız mini-JPEG codec ile gerçek `.bmb` dosyasına dönüştürülür, kendi decoder'ımızla geri açılır; PSNR, SSIM, WPSNR ve gerçek dosya boyutu ölçülür. Video modunda aynı mekanizma zamansal önem ağırlıklı bütçe paylaşımı ve skip tespiti ile 4 saniyelik klipte gösterilir.

Sonuçlar: Görsel modda aynı bütçede Modern (Lagrangian RDO) yöntem Uniform'a göre 0.5–10.6 dB daha yüksek WPSNR üretir ve bütçenin %98–100'ünü kullanır (Uniform mod sıçramaları yüzünden %50–94'te kalır). Lagrangian, 1 baytlık birimle tam optimal çalışan DP referansına WPSNR'de en fazla 0.09 dB (amaç değerinde %2.19) uzaktır; bazı bütçelerde ikisi aynı sonuca ulaşır. Sentetik ölçeklenebilirlik deneyinde 50.000 karoda Greedy 282 ms, Lagrangian 349 ms iken DP 10.000 karoda 200 MB geri izleme tablosu sınırına takılır. Huffman kodlama aynı sembol akışında 8-bit sabit koda göre %42.7 kazanç sağlar.

> **Anahtar kelimeler:** bit bütçesi optimizasyonu, rate-distortion optimizasyonu (RDO), Lagrange çarpanı, dışbükey zarf, açgözlü tahsis, dinamik programlama, Huffman kodlama, mini-JPEG codec, içerik-duyarlı sıkıştırma.

## 1. Problem Tanımı ve Özgünlük

- **Gerçek yaşam problemi:** Kısıtlı bant genişliğinde dosya tabanlı (offline) görsel/video iletimi. Canlı yayın veya düşük gecikme hedefi yoktur; bu bize iki geçişli analiz ve önbellekleme imkânı verir.
- **Özgün katkı:** (1) Karo bazında çözünürlük + kalite mod merdiveni (YouTube per-title çözünürlük merdiveninin karo bazına indirgenmesi), (2) gerçek kodlamayla ölçülmüş RD tablosu, (3) aynı tahsis problemini dört algoritmayla aynı girdi üzerinde yarıştırma, (4) gerçek `.bmb`/`.bmv` bit akışı ve kendi decoder'ımızla doğrulama, (5) her sayıyı koddan üreten çevrimdışı Türkçe dashboard.
- **Kapsam sınırı:** Basitleştirilmiş codec (H.264/AV1 değil): 8×8 DCT, standart JPEG tabanlı kuantizasyon, zigzag + RLE + statik kanonik Huffman, 4:4:4. Video intra + skip; hareket telafisi yoktur.

## 2. Sistem Mimarisi

Sistem uçtan uca yedi aşamadan oluşur. Analiz ve RD tablosu iki geçişli (two-pass) çalışır: önce her karo ve aday mod gerçekten kodlanıp maliyet/bozulma ölçülür, sonra bütçe tahsisi yapılır ve seçilen modlarla nihai bit akışı üretilir.

![Şekil 1 — Sistem mimarisi ve işlem hattı](docs/figures/fig_pipeline.png)

$$B = \frac{\text{bant genişliği (bps)} \times \text{süre (sn)}}{8} \quad [\text{bayt}], \qquad B_{pay} = B - \text{başlık payı}$$

### 2.1 İçerik Analizi

Görüntü 64×64 karolara bölünür; kenarlar kopyalanarak 64'ün katına tamamlanır, çözümde kırpılır. Karo önem ağırlığı:

$$w_i = 0.25 + 0.75 \cdot \text{normalize}\left(0.45 \cdot \text{gradyan}_i + 0.35 \cdot \text{varyans}_i + 0.20 \cdot \text{merkez}_i\right)$$

Gradyan enerjisi `|dx| + |dy|` ortalaması, varyans gri seviye varyansı, merkez önceliği Gauss çanıdır. Normalizasyon %5–95 yüzdelik kırpmalı min-max'tir. **Taban 0.25** düz bölgelerde bantlaşmayı önler; **tavan 1.0** gürültülü dokunun tüm bütçeyi sömürmesini engeller. Hesaplama karo başına doğrusal `O(piksel)` karmaşıklıktadır.

### 2.2 Aday Mod Merdiveni ve RD Tablosu

Görsel modları (maliyete göre sıralı): `1/8 Q30, 1/4 Q45, 1/4 Q75, 1/2 Q45, 1/2 Q70, Tam Q30, Tam Q50, Tam Q75, Tam Q92`. Videoda 8 mod kullanılır (`1/8 Q30` … `Tam Q90`). Küçültme kutulu ortalama, büyütme bilinear'dir; decoder aynı büyütmeyi kullanır.

Her `(karo, mod)` çifti için DCT → kuantizasyon → zigzag → RLE → sembol histogramı çıkarılır; tüm karolar ve modlar üzerinden tek statik Huffman tablosu üretilir. Mod başına maliyet, byte hizalı payload baytıdır: `R_i(m) = ceil(bit_i(m) / 8)`. Bozulma, gerçek decode çıktısı ile orijinal karo arasındaki RGB SSE'nin ağırlıklı halidir: `D_i(m) = w_i · SSE_i(m)`. Böylece tahsis kararları tahmine değil ölçüme dayanır ve dört yönteme de aynı tablo girdi olur.

### 2.3 Tahsis Yöntemleri

Ortak problem: `min Σ D_i(m_i)` öyle ki `Σ R_i(m_i) ≤ B_pay`.

1. **Uniform + Binary Search (Arama):** Tek mod `m`; `Σ R_i(m)` mod sırasına göre monotondur (modlar toplam maliyete göre sıralı) → binary search. Zaman `O(T log L)`, ek bellek `O(1)`.
2. **Greedy (Açgözlü):** Her karo en ucuz modda başlar; her karo için maliyeti artan, bozulması azalan aday zinciri kurulur. Max-heap `(D_cur − D_next) / (R_next − R_cur)` oranı en yüksek yükseltmeyi verir; bütçe yetmezse durur. Her karo en fazla `L − 1` kez yükseltilir → `O(T · L · log T)`, bellek `O(T · L)`.
3. **Lagrangian RDO (Dışbükey Zarf + λ):** Her karo için `(R, D)` noktalarından domine olmayanlar seçilir, ardından eğimlerin kesin arttığı alt dışbükey zarf stack ile kurulur (`O(L log L)` karo başına). Verilen `λ ≥ 0` için her karo bağımsız `D_i(m) + λ · R_i(m)` ifadesini minimize eder; toplam maliyet λ arttıkça azalır. `λ = 0` bütçeye sığıyorsa en yüksek kalite seçilir; değilse λ üzerinde binary search ile bütçeyi aşmayan en küçük λ bulunur (40–55 iterasyon). Kalan bütçe, zarf üzerindeki sonraki noktalardan oranı en yüksek olanlarla küçük bir greedy tamamlama ile kullanılır. Zaman `O(T · L + K · T · L_h) ≈ O(T · L · K)`, bellek `O(T · L)`.
4. **DP Referans (Multiple-Choice Knapsack):** Bütçe `u` baytlık birimlere bölünür (`B_u = floor(B_pay / u)`), maliyetler yukarı yuvarlanır `c = ceil(R / u)`. `dp[t][b] = min_m (dp[t−1][b − c_{t,m}] + D_{t,m})`; `choice[t][b]` ile geri izleme yapılır. Zaman `O(T · B_u · L)` pseudo-polynomial, bellek `O(T · B_u)`. Gerçek görselde ve optimalite deneyinde `u = 1 B` kullanılır; yaklaşık 220 KB'a kadar tüm bütçelerde DP gerçek bayt bütçesi üzerinde tam optimal çalışır (daha büyük bütçelerde `u = ceil(B_pay / 220000)`). Sentetik ölçeklenebilirlik deneyinde sabit 64 B, zor küçük örneklerde 1 B kullanılır.

**Bütçe garantisi:** Tüm yöntemler yalnızca `Σ R_i ≤ B_pay` olan seçim döndürür; dosya boyutu `başlık + Σ R_i` olduğundan `.bmb ≤ B` kanıtlanır. DP'de yukarı yuvarlama muhafazakârdır: `Σ R_i ≤ Σ c_i · u ≤ B_u · u ≤ B_pay`.

### 2.4 Mini-JPEG Codec (`.bmb`)

- 8×8 DCT `F = C · f · Cᵀ` (C ortogonal kosinüs matrisi); Q ile ölçeklenmiş JPEG T.81 tabanlı kuantizasyon; zigzag; DC farkı + AC `(run, size)` RLE (ZRL/EOB); 194 sembollü kanonik Huffman (tüm sembollere sahte frekans 1; kod uzunlukları başlıkta).
- Kapsayıcı: `BMB1`, sürüm, genişlik/yükseklik (uint16), karo boyu, ızgara, mod sayısı, mod tablosu `(down, q)`, 194 kod uzunluğu, karo başına mod (uint16), byte hizalı karo payload'ları. 1024×768 görselde 192 karo, 9 mod, başlık 609 B'dir.
- **Karo başına byte hizalama:** birkaç bit israf eder; karo boyutları kesin toplanır ve bütçe garantisi kanıtlanır. Bilinçli mühendislik tercihidir.
- Decoder bit akışından katsayıları birebir geri üretir; testte orijinal kuantize katsayılar ve decode çıktısı karşılaştırılır.

### 2.5 Video Modu (İntra + Skip)

- 4 sn, 10 fps, 512×288, 40 kare; 5×8 = 40 karo, 8 mod. Ortalama mutlak kare farkı 0.8'in altında olan kareler skip edilir (önceki decode karenin kopyası, 1 bayt). Toplam 16 skip kare (6 başlangıç + 10 son).
- Tüm kareler için tek global Huffman tablosu. Normal kareler için RD tablosu gerçek kodlamayla çıkarılır.
- Zamansal önem: `0.5 · normalize(karmaşıklık) + 0.5 · normalize(hareket)` → 5 karelik hareketli ortalama → `önem = 0.35 + 0.65 · normalize(skor)`. Her normal kareye minimum payload garanti edilir (water-filling), kalan payload önem oranında paylaştırılır. Kare içinde Modern = Lagrangian RDO; Uniform baseline = eşit kare bütçesi + kare içi tek mod (binary search).
- `.bmv`: 230 B global başlık + normal kare başlığı (1 + 40 B) + karo payload'ları + skip işareti (1 B). İzleme için ffmpeg/libx264 ile mp4 yazılır; ölçülen sıkıştırılmış boyut `.bmv`'dir.
- **Sınır:** Hareket telafisi, inter-frame tahmin, B/P kare yoktur; video yalnızca intra + skip'tir.

### 2.6 Metrikler

- **PSNR:** RGB MSE üzerinden `10 · log10(255² / MSE)`.
- **SSIM:** Gri seviye (Rec.601 luma), 11×11 Gauss penceresi (σ = 1.5), ayrılabilir filtre; C1 = (0.01·255)², C2 = (0.03·255)² (Wang et al., 2004).
- **WPSNR:** `10 · log10(255² / (Σ w_i · SSE_i / Σ w_i · A_i))` — önemli bölgelerdeki kaliteyi ölçer.

### 2.7 Dashboard ve Kullanım

Tek sayfalık, tamamen çevrimdışı, Türkçe ve koyu temalı web arayüzü Python standart kütüphanesi `http.server` ile sunulur. Grafikler yerel Chart.js kopyasıyla çizilir; CDN veya internet gerekmez. Dört sekme bulunur:

- **Görsel:** örnek seçici, bant genişliği ön ayarları ve bütçe slider'ı; orijinal görüntü + karo ızgarası + önem haritası; dört yöntemin gerçek decode edilmiş görüntüleri; kalite / etkin çözünürlük / mod kaplamaları; orijinalde dikdörtgen seçerek senkron zoom; Greedy adım animasyonu; RD eğrisi, tahsis süresi, mod dağılımı ve bit akışı waterfall grafikleri; RD düzlemi (aday modlar, dışbükey zarf, λ teğeti).
- **Video:** 32 / 64 / 128 KB bütçeleri; orijinal, Uniform ve Modern oynatıcılarının senkron oynatılması; seçili kareyi yan yana inceleme; zaman × karo mod haritası; skip kareleri; kare başına bit, PSNR ve zamansal önem grafikleri.
- **Deneyler:** `results/experiments.json` dosyasından ölçeklenebilirlik (log-log), DP'ye göre optimalite farkı, Pillow JPEG referansı ve Huffman kazancı.
- **Algoritmalar:** mimari diyagramı, zaman/bellek karmaşıklığı tablosu, “neyi neden yaptık?” kartları, gerçek dünya eşlemesi ve sınırlamalar.

## 3. Doğruluk, Testler ve Veri

### 3.1 Testler

**Tablo 1 — Test dosyaları ve doğruladıkları**

| Test dosyası | Neyi doğrular? | Sonuç |
|---|---|---|
| `tests/test_codec.py` | PSNR/SSIM/WPSNR temel özellikleri; Huffman prefix-free ve tüm semboller tanımlı; karo kodla → decode katsayı birebir eşit; `.bmb` başlık boyutu, kırpma, payload toplamı | Geçti |
| `tests/test_allocators.py` | Uniform BS doğru mod + probe sayısı; Greedy adım/kümülatif maliyet/bütçe; zarf eğimleri kesin artan; Lagrangian feasible; DP vs brute-force birebir optimum; DP ≤ Greedy; `skipped_memory` / `infeasible` işaretleri | Geçti |
| `tests/test_pipeline.py` | 4 bütçede 4 yöntem: gerçek `.bmb ≤ bütçe`, dosya = başlık + payload, PSNR/WPSNR/SSIM koddan ve tahminle tutarlı; içerik-duyarlılık; DP ≤ Lagr ~ Greedy < Uniform; RD eğrisi/düzlemi; video `.bmv ≤ bütçe`, skip = 16, mp4 ve kare önbellekleri | Geçti |

Ek doğrulamalar: 1024×768 görselde dört yöntemin `.bmb` dosyası decode edilmiş ve PSNR değerleri RD tablosu tahminiyle 0.01 dB içinde örtüşmüştür. Dashboard tüm sekmelerde otomatik tarayıcı testiyle (Playwright) çalıştırılmış, konsol hatası alınmamıştır.

### 3.2 Test Verileri ve Deney Koşulları

**Tablo 2 — Test verileri ve kaynakları**

| Veri | Tür | Boyut | Kaynak / lisans | Kullanım |
|---|---|---|---|---|
| Gece Şehri (`gece_sokak.jpg`) | Görsel | 1024×768 | Picsum Photos #1067 (Unsplash lisansı) | Ana test görseli (benchmark, demo, video kaynağı) |
| Portre (`portre.jpg`) | Görsel | 1024×768 | Picsum Photos #1025 (Unsplash lisansı) | Demo çeşitliliği |
| Manzara — Fiyort (`manzara.jpg`) | Görsel | 1024×768 | Picsum Photos #1015 (Unsplash lisansı) | Demo çeşitliliği |
| E-kitap Sayfası (`metin.jpg`) | Görsel | 1024×768 | Picsum Photos #367 (Unsplash lisansı) | Demo çeşitliliği (keskin yazı kenarları ve yumuşak doku) |
| Dokulu Sahne (`doku.jpg`) | Görsel | 1024×768 | Picsum Photos #1080 (Unsplash lisansı) | Demo çeşitliliği (yüksek frekanslı doku) |
| Gece Şehri pan klibi (`clip.mp4`) | Video | 512×288, 10 fps, 40 kare, 4 sn | `gece_sokak.jpg` üzerinden pan/zoom ile üretildi | Video modu demo ve testleri |
| Sentetik RD problemleri | Sayısal | T ∈ {100, 1.000, 5.000, 10.000, 50.000} ve 500; 8 mod | `benchmark.py`, seed = 2026 + T | Ölçeklenebilirlik deneyi |

**Deney koşulları:** x86_64 Linux, 24 mantıksal CPU, Python 3.14.10, NumPy 2.5.5, Pillow 13.0.0, imageio-ffmpeg 0.8.2. Sentetik ölçeklenebilirlikte T ∈ {100, 500, 1.000, 5.000, 10.000, 50.000}, 8 mod, bütçe birimi = `floor(1.30 · Σ taban birim)`. Greedy/Lagrangian için 2–3 tekrarın medyanı, DP için tek tekrar; DP'de 5 sn süre ve 200 MB bellek sınırı uygulanır. Görsel modu istatistikleri 1024×768 görüntü, 192 karo, 9 mod, başlık 609 B üzerindendir. Tüm ham sayılar `results/experiments.json` dosyasındadır.

## 4. Karmaşıklık Analizi

**Tablo 3 — Algoritmaların zaman ve bellek karmaşıklıkları**

| Algoritma | Zaman | Bellek | Not |
|---|---|---|---|
| İçerik analizi (karo ağırlıkları) | `O(P)` piksel | `O(T)` | Gradyan + varyans + merkez |
| DCT + kuantizasyon + RLE (RD tablosu) | `O(T · L · B_k)` blok | `O(T · L)` | Blok boyu 8 sabit; gerçek kodlama; byte hizalı R ve SSE |
| Huffman ağacı kurma | `O(σ log σ)` | `O(σ)` | σ = 194; `heapq` min-merge öncelik kuyruğu |
| Huffman kodlama / çözme | `O(N)` sembol | `O(1)` ek | Kanonik kod tablosu |
| Uniform + Binary Search | `O(T log L)` | `O(1)` ek | Mod sırası toplam maliyete göre artan |
| Greedy artımlı tahsis | `O(T · L · log T)` | `O(T · L)` | Heap boyutu ≤ T; her karo ≤ L − 1 yükseltme |
| Zarf kurma (Lagrangian ön işlem) | `O(T · L log L)` | `O(T · L)` | Karo başına sıralama + stack |
| Lagrangian RDO | `O(K · T · L_h + T · L log L)` ≈ `O(T · L · K)` | `O(T · L)` | K ≈ 40–55 λ iterasyonu; L_h ≤ L zarf noktası |
| DP Referans | `O(T · B_u · L)` pseudo-poly | `O(T · B_u)` | `B_u = B_pay / u`; gerçek görselde `u = 1 B` (≈220 KB'a kadar tam optimal) |
| PSNR / SSIM / WPSNR | `O(P)` / `O(11 · P)` / `O(P)` | `O(P)` | SSIM ayrılabilir 11×11 Gauss |

DP'nin pseudo-polynomial olması, ölçeklenebilirlik deneyinde 10.000 karoda 200 MB geri izleme tablosu sınırına takılmasıyla deneysel olarak da gösterilmiştir. Lagrangian RDO bütçe biriminin büyüklüğünden bağımsızdır. Bellek değerlendirmesinde DP için geri izleme tablosunun boyutu `T · (B_u + 1)` bayt üzerinden hesaplanır; Greedy ve Lagrangian'ın bellek karmaşıklığı teorik olarak `O(T · L)`'dir.

## 5. Deneysel Sonuçlar

### 5.1 Ölçeklenebilirlik (Sentetik RD Tabloları)

**Tablo 4 — T = 100 → 50.000 karo için süreler ve DP durumu**

| T (karo) | Greedy (ms) | Lagrangian (ms) | DP durumu | DP süre (ms) | DP tablo boyutu (hesap.) | Tahmini DP işlemi | L – DP |
|---:|---:|---:|---|---:|---:|---:|---|
| 100 | 0.57 | 0.98 | ok | 2.87 | 0.04 MB | 320.000 | 3/100 karo · %0.66 |
| 500 | 2.67 | 3.53 | ok | 19.86 | 0.91 MB | 7.656.000 | aynı seçim |
| 1.000 | 5.42 | 7.54 | ok | 58.13 | 3.71 MB | 31.144.000 | aynı seçim |
| 5.000 | 27.12 | 35.52 | ok | 750.74 | 93.04 MB | 780.440.000 | aynı seçim |
| 10.000 | 55.81 | 78.50 | bellek sınırı | — | — | 3.128.080.000 | — |
| 50.000 | 281.62 | 349.18 | bellek sınırı | — | — | 77.831.600.000 | — |

Greedy ve Lagrangian ~`T log T` ve ~`T` ölçeklenirken DP `T · B_u` nedeniyle iki kat karo sayısında 200 MB geri izleme tablosu sınırına takılır. **Sonuç:** Modern yöntem (Lagrangian RDO) ölçeklenebilirlik için gereklidir. Tablodaki DP bellek değerleri geri izleme tablosunun hesaplanan boyutudur; süreler gerçek ölçümdür.

Büyük T'de Lagrangian ile DP'nin aynı seçimi bulması beklenen bir sonuçtur: Lagrangian dışbükey zarf üzerinde LP gevşetmesini, DP ise tam sayılı problemi çözer. Karo sayısı arttıkça integralite açığı tek bir karonun maliyetiyle sınırlı kaldığı için göreli fark ~`O(1/T)` kadar küçülür; bu sette T ≥ 500'de LP çözümü integral çıkmıştır. Yani bu ölçekte asıl fark kalitede değil, süre ve bellekte ortaya çıkar. İki yöntemin gerçekten farklı arama uzaylarına baktığını görmek için küçük ama zor örnekler aşağıdadır.

**Tablo 5 — Küçük ama zor sentetik örnekler (DP 1 baytlık birimle tam optimal)**

| Örnek | T | Bütçe (B) | Greedy – DP (%) | Lagrangian – DP (%) | Farklı seçim | DP'nin zarf dışı seçimi |
|---|---|---:|---:|---:|---:|---:|
| zor-1 | 16 | 2.136 | 51.91 | 17.87 | 2/16 | 0/16 |
| zor-2 | 24 | 3.306 | 37.45 | 9.36 | 2/24 | 0/24 |
| zor-3 | 32 | 4.475 | 33.36 | 6.96 | 4/32 | 0/32 |
| zor-4 | 48 | 6.766 | 35.74 | 3.99 | 2/48 | 1/48 |

Bu örneklerde maliyet adımları kaba, bazı ara modlar dışbükey zarfın dışında ve bütçe sıkı tutuldu (7 mod; bütçe = taban + artış aralığının %55'i). DP 1 baytlık birimle tam optimal çalışırken Lagrangian yalnızca zarf noktalarını kullanabildiği ve artan bütçeyi zarf üzerinde tamamlayabildiği için %3.99–17.87 daha kötü amaç değerine ulaşıyor; Greedy ise %33.36–51.91 daha kötü. `zor-4` örneğinde DP'nin zarf dışında kalan bir modu bütçeyi tam doldurmak için seçmesi, iki yöntemin farklı arama uzaylarına baktığının somut kanıtıdır.

### 5.2 Optimalite Farkı — “Gece Şehri”

**Tablo 6 — Aynı bütçelerde WPSNR (dB) ve bütçe kullanımı (DP 1 B birimle tam optimal)**

| Bütçe | Uniform | Greedy | Lagrangian | DP | Uniform kullanım | Greedy | Lagrangian | DP |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 KB | 22.39 | 23.69 | 23.83 | 23.86 | 65.6% | 99.1% | 98.5% | 100.0% |
| 24 KB | 22.78 | 25.62 | 25.94 | 26.01 | 50.4% | 98.7% | 98.3% | 100.0% |
| 48 KB | 25.30 | 29.37 | 29.45 | 29.52 | 77.8% | 100.0% | 98.9% | 100.0% |
| 72 KB | 25.30 | 32.84 | 33.20 | 33.23 | 51.9% | 99.8% | 99.7% | 100.0% |
| 100 KB | 30.07 | 40.49 | 40.63 | 40.72 | 73.4% | 100.0% | 99.8% | 100.0% |
| 140 KB | 47.21 | 47.52 | 47.66 | 47.66 | 94.4% | 99.8% | 99.9% | 100.0% |
| 180 KB | 47.21 | 48.74 | 48.74 | 48.74 | 73.4% | 99.9% | 99.9% | 99.9% |

DP bu deneyde 1 baytlık birimle çalıştığı için gerçek bayt bütçesi üzerinde tam optimal sonucu verir ve hiçbir bütçede Lagrangian'dan daha kötü olamaz. Lagrangian, DP'ye WPSNR'de en fazla 0.094 dB, amaç değerinde %2.19 uzaktır; 140 KB ve 180 KB'de iki yöntem aynı WPSNR'ye ulaşır. Greedy amaç değerinde %0–9.59 daha kötüdür; Uniform ise 0.45–10.65 dB geride kalır ve bütçenin yalnızca %50–94'ünü kullanabilir. Lagrangian ile DP'nin seçimleri 24–100 KB arasında 4–19 karoda farklıdır (192 karonun %90–98'i aynı); bu yakınlık beklenen bir sonuçtur. İki yöntem de aynı dışbükey zarf noktalarını aday görür ve fark yalnızca bütçe sınırında kalan karolarda, birkaç karonun yer değiştirmesiyle ortaya çıkar. DP'nin üstünlüğü küçük ama zor problemlerde belirginleşir (Tablo 5).

### 5.3 Harici Referans: Pillow JPEG

**Tablo 7 — Aynı dosya boyutuna binary search ile eşitlenmiş Pillow JPEG karşılaştırması**

| Bütçe | JPEG q | JPEG PSNR / SSIM | Modern PSNR / SSIM | Uniform PSNR |
|---:|---:|---|---|---:|
| 24 KB | 12 | 27.94 / 0.8641 | 27.47 / 0.8310 | 24.85 |
| 48 KB | 34 | 32.09 / 0.9404 | 30.66 / 0.9016 | 27.40 |
| 72 KB | 49 | 32.70 / 0.9515 | **33.63** / 0.9352 | 27.40 |
| 100 KB | 78 | 45.63 / 0.9965 | 40.07 / 0.9764 | 31.87 |
| 140 KB | 94 | 50.72 / 0.9993 | 48.65 / 0.9987 | 48.13 |
| 180 KB | 95 | 51.35 / 0.9995 | 49.96 / 0.9989 | 48.13 |

Dürüst değerlendirme: Olgun Pillow JPEG (4:2:0 kroma alt örnekleme, optimize edilmiş standart kuantizasyon) çoğu noktada öndedir; Modern yöntemimiz 72 KB'de öne geçer, yüksek bütçede 1–5 dB geride kalır. Nedenleri: kaba mod merdiveni, karo bağımsızlığı + byte hizalama, kroma alt örnekleme olmaması. Buna karşın kendi codec'imiz Uniform'a göre 5–13 dB kazanır.

### 5.4 Huffman vs 8-bit Sabit Kod

**Tablo 8 — 64 KB Modern seçimi üzerinde entropi kodlama kazancı**

| Ölçüt | Değer |
|---|---:|
| Sembol sayısı | 94.775 |
| Ek bit (DC/AC genlik) | 142.803 |
| Huffman payload | 64.594 B |
| 8-bit sabit kod karşılığı | 112.626 B |
| Huffman kazancı (bit düzeyinde) | **%42.7** |

### 5.5 Video Sonuçları

**Tablo 9 — 4 sn, 512×288, 40 kare, 16 skip kare üzerinde Uniform ve Modern**

| Bütçe | Uniform boyut / kullanım / PSNR | Modern boyut / kullanım / PSNR |
|---:|---|---|
| 32 KB | 12.035 B / %36.7 / 21.66 dB | **31.839 B / %97.2 / 23.02 dB** |
| 64 KB | 61.385 B / %93.7 / 23.97 dB | 63.485 B / %96.9 / 24.00 dB |
| 128 KB | 61.385 B / %46.8 / 23.97 dB | **124.886 B / %95.3 / 25.36 dB** |

Zaman × karo mod haritasında Modern yöntem gökyüzü şeridinde düşük çözünürlük, bina/şehir şeridinde tam çözünürlük seçer; Uniform tüm kareye tek mod verir ve düşük bütçede bütçenin yalnızca %37'sini kullanabilir. Skip kareleri 1 bayt ile geçilir.

### 5.6 Dashboard Görselleri

Çalışan uygulamadan alınan ekran görüntüleri aşağıdadır. Tüm sekmeler çevrimdışı çalışır; konsolda hata yoktur.

![Şekil 2 — Görsel sekmesi: bütçe kontrolleri, orijinal görüntü ve karo ızgarası](docs/figures/fig_gorsel.png)

![Şekil 3 — Dört tahsis yönteminin karşılaştırması (etkin çözünürlük kaplaması; mavi = 1/2, yeşil = Tam, kırmızı/turuncu = 1/8–1/4)](docs/figures/fig_kartlar.png)

![Şekil 4 — RD düzlemi: aday modlar, alt dışbükey zarf ve eğimi −λ/A olan teğet](docs/figures/fig_rdplane.png)

![Şekil 5 — Greedy adım adım tahsis animasyonu](docs/figures/fig_greedy.png)

![Şekil 6 — Video: zaman × karo mod haritası (Uniform ve Modern; gri sütunlar skip kareleri)](docs/figures/fig_video_maps.png)

![Şekil 7 — Deneyler sekmesi: ölçeklenebilirlik grafiği ve tablosu](docs/figures/fig_scalability.png)

![Şekil 8 — Deneyler sekmesi: optimalite karşılaştırması ve DP'ye göre farklar](docs/figures/fig_optimality.png)

## 6. Hazır Kütüphaneler ve Gerekçeleri

**Tablo 10 — Kullanılan hazır bileşenler ve gerekçeleri**

| Bileşen | Nerede kullanıldı? | Gerekçe | Çekirdek algoritma mı? |
|---|---|---|---|
| **numpy** | DCT matris çarpımı, dizi işlemleri, DP iç döngüsü vektörizasyonu, SSIM filtreleri | Algoritma mantığı (DCT matrisi, kuantizasyon, RLE, Huffman, zarf, DP, tahsisçiler) tarafımızca yazıldı; numpy yalnızca sayısal dizi altyapısıdır | Hayır |
| **Pillow** | Görsel dosyası okuma/yazma + yalnızca harici JPEG referansı | Çekirdek codec değildir; PIL JPEG yalnızca referans deneyinde kullanılır | Hayır |
| **imageio-ffmpeg** | mp4 kare okuma/yazma, izleme mp4'ü üretme | Sıkıştırma algoritması değil; girdi/çıktı ve görüntüleme amaçlı ffmpeg ikilisi | Hayır |
| **Chart.js 4.4.1** (yerel) | Grafik çizimi | Sunum görselliği; CDN yok, `web/vendor/` altında yerel kopya; tüm veri sunucudan JSON olarak gelir | Hayır |
| **Python standart kütüphanesi:** `heapq`, `struct`, `json`, `http.server` | Öncelik kuyruğu, ikili kapsayıcı, JSON, HTTP sunucusu | `heapq` Huffman ağacı ve Greedy için min/max öncelik kuyruğudur; birleştirme ve tahsis mantığı bize aittir. `http.server` ek framework kurulum riskini ortadan kaldırır | Yardımcı |
| **Python `sorted` (Timsort)** | L ≤ 9 aday modun sıralanması, 194 kod uzunluğunun kanonik sıralaması, dosya listeleri | Ana algoritma değildir; küçük, sabit boyutlu listeler için standart sıralama kullanılmıştır | Yardımcı |

**Core algoritmalar bize aittir:** 2B DCT matrisi ve blok dönüşümü, JPEG kuantizasyon ölçekleme, zigzag, DC/AC RLE, kanonik Huffman ağacı + kodlama/çözme, `.bmb` / `.bmv` kapsayıcı, önem haritası, alt dışbükey zarf, λ binary search, greedy heap tahsisi, DP knapsack, PSNR/SSIM/WPSNR. `cv2.imencode` veya PIL JPEG çekirdek codec olarak kullanılmaz.

## 7. Yönerge Şartlarına Uygunluk

**Tablo 11 — Yönerge maddeleri ve projedeki karşılıkları**

| Yönerge şartı | Projedeki karşılığı | Kanıt |
|---|---|---|
| Gerçek yaşam / endüstriyel problem | Kısıtlı bant genişliğinde dosya tabanlı görsel/video iletimi | §1 |
| En az 3 farklı algoritma | Binary Search, Greedy + Huffman, 0/1 Knapsack DP, Lagrangian RDO, dışbükey zarf | §2.3, §2.4, Tablo 3 |
| En az 2 algoritma tasarım yaklaşımı | Arama, açgözlü, dinamik programlama, dışbükey optimizasyon / Lagrange | §2.3, §4 |
| Aynı alt problemin ≥ 2 yöntemle çözümü | Aynı RD tablosu ve bütçe üzerinde 4 tahsis yöntemi | §5.2, Tablo 6 |
| Big-O zaman ve bellek karmaşıklığı | Algoritma tablosu ve panel gösterimi | §4, Tablo 3 |
| Doğruluk, süre, çalışma kalitesi, ölçeklenebilirlik | Testler, benchmark, PSNR/SSIM/WPSNR, DP'ye göre fark | §3, §5 |
| Temel mantığın öğrencilere ait olması; hazır fonksiyon gerekçeleri | Codec ve tahsisçiler kendi kodumuz; kütüphaneler gerekçeli | §6, Tablo 10 |
| Test verileri ve deney koşullarının belgelenmesi | Örnek veri tablosu, lisanslar, koşullar | §3.2, Tablo 2 |
| Çalışan uygulama, kaynak kodu ve rapor | Dashboard + CLI testler + bu rapor | `server.py`, `tests/`, `docs/` |
| Önerilen veri büyüklükleri (100 → 50.000) | Sentetik ölçeklenebilirlik seti | §5.1, Tablo 4 |
| Optimal çözüme uzaklık | DP'ye göre WPSNR ve amaç değeri farkı; brute-force doğrulama | §3.1, §5.2 |

## 8. Sınırlamalar ve Gelecek Çalışmalar

- Codec 4:4:4'tür (kroma alt örnekleme yok); Huffman statik ve tek tablodur (bağlamsal/aritmetik kodlama yok).
- Karolar bağımsız kodlanır ve karo başına byte hizalanır (küçük bit israfı, büyük bütçe garantisi kolaylığı).
- Video yalnızca intra + skip'tir; hareket telafisi, P/B kare ve artık kodlama yoktur. Oranlar H.264/AV1'in gerisindedir.
- DP bütçe birimi yuvarlaması nedeniyle gerçek görselde tam optimal olmayabilir (küçük birimle optimala yaklaşır; bellek `T · B_u` ile büyür). 10.000+ karoda sentetik deneyde 200 MB sınırına takılır.
- Pillow JPEG referansı, olgun standart JPEG'in düşük/yüksek bütçelerde bizden daha iyi olabildiğini göstermektedir; bu dürüst bir sınırlamadır.
- VMAF gibi algısal metrikler, quadtree bölütleme, 4:2:0 kroma ve hareket telafisi gelecek işlerdir.
- Dashboard tek kullanıcılı çevrimdışı demo içindir; canlı yayın / gerçek zamanlı akış hedefi yoktur.

## 9. Sonuç

Aynı bit tahsisi alt problemini dört algoritmayla çözen, içerik-duyarlı mod seçimi yapan, gerçek bit akışı üreten ve tüm iddiaları ölçülebilir metriklerle kanıtlayan çalışan bir sistem geliştirdik. Yönerge şartları (≥ 3 algoritma, ≥ 2 tasarım yaklaşımı, aynı alt problemin ≥ 2 yöntemle çözümü, Big-O analizi, doğruluk/süre/kalite/ölçeklenebilirlik, kendi kodumuz + gerekçeli kütüphaneler, testler ve rapor) karşılanmıştır. Proje, modern codec'lerin örtük yaptığı RD optimizasyonunu ve bitin gölge fiyatı λ'yı açık ve görsel biçimde ortaya koymaktadır.

## Kaynaklar

- ITU-T T.81 (JPEG), *Information technology – Digital compression and coding of continuous-tone still images*, 1992.
- Wang, Z., Bovik, A. C., Sheikh, H. R., Simoncelli, E. P. (2004). *Image Quality Assessment: From Error Visibility to Structural Similarity*. IEEE Transactions on Image Processing, 13(4), 600–612.
- Wiegand, T., Sullivan, G. J., Bjontegaard, G., Luthra, A. (2003). *Overview of the H.264/AVC Video Coding Standard*. IEEE Transactions on Circuits and Systems for Video Technology, 13(7), 560–576.
- Kellogg, S., Ogden, M., Jara, D. (2020). *Optimizing 360/YouTube per-title encoding*. YouTube Engineering Blog.
- Gazi Üniversitesi Teknoloji Fakültesi Bilgisayar Mühendisliği Bölümü, *2026-2027 BMT317 – Algoritmalar Dönem Projesi Yönergesi* (Doç. Dr. Adem Tekerek).
