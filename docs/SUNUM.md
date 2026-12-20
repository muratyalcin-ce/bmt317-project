# Sunum Akışı ve Konuşmacı Notları (10–12 dakika)

**Proje:** Kısıtlı Bant Genişliği İçin İçerik Duyarlı Adaptif Görüntü Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru  
**Hazırlık:** `python3 server.py` → tarayıcıda `http://127.0.0.1:8000` açık olsun. İnternet gerekmez. Yedek görüntüler `docs/screenshots/` altındadır; yedek ekran kaydı: `docs/yedek_demo.mp4` (tüm sekmelerde kısa otomatik tur).

**Demo öncesi kontrol (2 dk):**
- Sunucu açık, tarayıcıda Görsel sekmesi yüklenmiş (durum: “Hazır · 192 karo × 9 mod · gerçek .bmb dosyaları decode edildi ✓”).
- Görsel sekmesinde örnek “Gece Şehri”, bütçe **47 KB (128 kbps × 3 sn)** seçili.
- Tarayıcı sekme sırası: Görsel → Video → Deneyler → Algoritmalar.

---

## Slayt 1 — Problem (0:00–0:50)

**Başlık:** Kısıtlı hatta tek bir bit bütçesi var.

**Ne anlatılır?**
- Kayıtlı bir görsel/video 64 kbps gibi dar bir hatta gönderilecek. Toplam bütçe: `B = bant genişliği × süre / 8`.
- Her bölgeye aynı kaliteyi vermek israf: düz gökyüzü az bit ister, bina/yazı/yüz çok ister.
- Hedef: aynı dosya boyutunda gözle görülür daha iyi sonuç + **gerçek sıkıştırılmış dosya** + ölçülmüş metrikler.

**Konuşmacı notu:** “Bu bir canlı yayın projesi değil; kayıtlı dosyada önce analiz edip sonra kodlama şansımız var (two-pass). Bugün göstereceğimiz şey: karolara bölüp bütçeyi dört farklı algoritmayla dağıtmak ve gerçekten sıkıştırmak.”

## Slayt 2 — Fikir ve Pipeline (0:50–1:40)

**Görsel:** Dashboard → Algoritmalar sekmesindeki pipeline diyagramı (veya slayttaki aynı 7 kutu).

1. İçerik analizi: 64×64 karolar + önem haritası `w_i`
2. Aday mod merdiveni: çözünürlük (Tam, 1/2, 1/4, 1/8) × kalite Q
3. **RD tablosu:** her (karo, mod) gerçekten kodlanarak `(R_i(m) bayt, D_i(m)=w_i·SSE_i)` ölçülür
4. Bütçe: `B = kbps × 1000 / 8 × süre`; başlık payı düşülür
5. Tahsis: Uniform+BS | Greedy | Lagrangian RDO | DP referans
6. Mini-JPEG codec: DCT → kuantizasyon → zigzag → RLE → Huffman → **`.bmb`**
7. Decoder + PSNR / SSIM / WPSNR

**Vurgu:** “Tahsis kararları tahmini bitlerle değil, gerçek kodlamayla ölçülen RD tablosuyla veriliyor. Bu tablo dört yönteme de aynı girdi olarak gidiyor; adil yarış.”

## Slayt 3 — Codec’imiz (1:40–2:30)

**Ne anlatılır?**
- 8×8 DCT `F = C f Cᵀ`, JPEG T.81 tabanlı kuantizasyon, zigzag, DC farkı + AC (run,size) RLE, 194 sembollü **kanonik Huffman** (tüm karolar/modlar için tek statik tablo).
- `.bmb` = başlık (609 B) + karo başına mod + byte hizalı karo payload’ları.
- Neden kendi codec’imiz? Yönerge “temel algoritma mantığı size ait” diyor; ayrıca gerçek dosya üretip decode edince her sayı inandırıcı oluyor. PIL/cv2 JPEG yalnızca harici referans deneyinde.
- Bilinçli tercih: **karo başına byte hizalama** → birkaç bit israf, karşılığında “dosya ≤ bütçe” garantisi kesin.
- Huffman aynı zamanda yönergedeki açgözlü yaklaşımın codec içindeki kullanımı (`heapq` min-merge).

## Slayt 4 — Üç Kademe + Referans (2:30–4:00)

**Aynı alt problem:** `min Σ D_i(m_i)` s.t. `Σ R_i(m_i) ≤ B_pay`.

| Kademe | Yöntem | Yaklaşım | Karmaşıklık | Rol |
|---|---|---|---|---|
| 1 | Uniform + Binary Search | Arama | `O(T log L)` | İlkel baseline; tüm karolara tek mod |
| 2 | Greedy artımlı | Açgözlü + max-heap | `O(T·L·log T)` | İlk akıllı adım; hızlı, animasyonu güzel, optimal değil |
| 3 | Lagrangian RDO | Dışbükey zarf + λ | `~O(T·L·K)` | Modern: H.264/AV1 RDO, YouTube per-title mantığı |
| Ref | Multiple-Choice Knapsack DP | Dinamik Programlama | `O(T·B_u·L)` pseudo-poly | Optimal referans; bellek duvarı ile ölçeklenmez |

**Lagrangian’ı tek cümleyle:** “Her karo bağımsız olarak `D + λR`’yi minimize eder. λ büyükse bit pahalı → az bit; küçükse bit ucuz → çok bit. Toplam bit λ ile azalır; bütçeyi aşmayan en küçük λ’yı binary search ile buluruz.”

**Greedy neden optimal değil?** Yükseltmeler birbirine bağımlıdır (bir karonun ucuz ama düşük kazançlı ilk basamağını almadan ikinci basamağına geçemezsin) ve bütçe sonunda açgözlü seçim sığmayabilir. Lagrangian zarf sayesinde ara noktayı atlayabilir.

**DP neden pseudo-polynomial?** Karmaşıklık `T·B_u·L`; `B_u = B/u` bütçenin sayısal büyüklüğüne bağlı. Lagrange ise bütçe biriminden bağımsız.

## Slayt 5 — Canlı Demo: Görsel (4:00–7:00)

1. **Görsel sekmesi açıkken:** “Gece Şehri, 47 KB bütçe.” Kartlara işaret et: Uniform 38.2 KB (%77.9) WPSNR 25.30 dB; Greedy 46.9 KB (%99.7) 29.37 dB; Modern 46.9 KB (%99.1) 29.45 dB; DP 47.0 KB (%99.8) 29.51 dB. “Aynı bütçede Uniform’a göre ~4 dB, yani gözle görülür fark.”
2. **Önem haritası:** checkbox’ı aç. “Gökyüzü düşük ağırlık, binalar yüksek. Taban 0.25 bantlaşmayı önler, tavan 1.0 dokunun bütçeyi sömürmesini engeller.”
3. **Zoom:** orijinal görüntüde binaların olduğu yere dikdörtgen sürükle. Alt şeritte 5 yöntem aynı bölgeyi büyütmüş halde; Uniform bulanık, Modern keskin.
4. **Kaplama:** “Etkin çözünürlük” seç → Uniform tek renk (tek mod), Modern karışık renk (gökyüzü 1/4, bina Tam). “İçerik-duyarlılık burada gözle görülüyor.”
5. **Greedy animasyonu:** “Anında bitir” seçili olsun ya da 10× hız → Başlat. “Karolar sırayla yükseliyor, bütçe çubuğu doluyor.” (Sunumda 10× veya anında bitir; yavaşını istersen 3×.)
6. **RD düzlemi:** en yüksek önemli karoya gel (slider zaten orada). “Mor noktalar aday modlar; zarf üzerindekiler aday. Turuncu kesikli teğetin eğimi −λ/A; teğet zarfın seçilen noktasından geçiyor. λ = 2.28e3, yani bitin gölge fiyatı.”
7. **Bütçeyi değiştir:** 12 KB preset’ine bas. “Uniform yine aynı moda sıkışıp bütçenin %65’ini kullanıyor; Modern %98.5’ini kullanıp 1.4 dB daha iyi.” (İstenirse 188 KB’ye bas: Uniform %73’te takılır, Modern %99.9.)
8. **Waterfall:** “Ham 2.3 MB → kuantize katsayı → 8-bit sabit kod → Huffman payload → 65 KB dosya.” (Not: 47 KB bütçede bu değerler değişir; ekrandaki gerçek sayıyı oku.)

## Slayt 6 — Canlı Demo: Video (7:00–8:15)

1. **Video sekmesi:** varsayılan **32 KB (≈64 kbps × 4 sn)**. Üç oynatıcı: Orijinal / Uniform / Modern. “Oynat”a bas, 2–3 sn izlet, duraklat.
2. Sonuç: Uniform 12.0 KB (%36.7) 21.66 dB; Modern 31.8 KB (%97.2) 23.02 dB. “Uniform eşit kare bütçesi + tek mod yüzünden bütçeyi kullanamıyor.”
3. **Zaman × karo mod haritası:** “Gökyüzü karoları düşük mod (mavi), şehir/kenar karoları yüksek mod (yeşil/turuncu). Gri sütunlar skip: sabit kareler 1 bayt.”
4. Kareye tıkla veya haritada bir hücreye tıkla: “Seçili kare yan yana; kare başına bit ve PSNR grafiği.”
5. “64 ve 128 KB’ye de geçebiliriz; 128 KB’de Modern %95 kullanımla 25.36 dB, Uniform %47’de 23.97 dB’de kalıyor.”
6. **Dürüst sınır:** “Bu video modu intra + skip; hareket telafisi/inter prediction yok. Amaç AV1 oranına yetişmek değil, mekanizmayı göstermek.”

## Slayt 7 — Deneyler (8:15–10:00)

1. **A · Ölçeklenebilirlik:** “T=100’den 50.000 karoya. Greedy ve Lagrangian ~0.3 sn’de bitiriyor. DP 5.000’de 736 ms, 10.000’de 200 MB geri izleme tablosu sınırına takılıyor — pseudo-polynomial duvarı. Bu yüzden modern yöntem gerekli.”
2. **B · Optimalite:** Tablo/grafik: “Lagrangian DP’ye en fazla 0.07 dB uzak (amaç değerinde %0.5–1.5); Greedy amaçta %3–9 daha kötü; Uniform 1.5–10.6 dB geride.”
3. **C · Pillow JPEG:** “Aynı dosya boyutuna binary search ile eşitlenmiş JPEG. 72 KB’de bizim Modern önde (33.63 vs 32.70 dB); düşük ve yüksek bütçelerde olgun JPEG önde. Neden? Kaba mod merdiveni, karo bağımsızlığı + byte hizalama, 4:2:0 yok. Bu dürüst referansı koymak zorundayız; hocanın ‘kendi codec’in gerçek dünyada nerede?’ sorusunun cevabı.”
4. **D · Huffman:** “Aynı sembol akışı 8-bit sabit kodla 112.6 KB, Huffman ile 64.6 KB → %42.7 kazanç.”

## Slayt 8 — Algoritmalar Özeti, Sınırlamalar, Kapanış (10:00–11:00)

- **Algoritmalar sekmesi:** karmaşıklık tablosu + “Neyi neden yaptık?” + gerçek dünya eşlemesi.
- **Yönerge eşlemesi:** ≥3 algoritma (Uniform+BS, Greedy, Lagrangian, DP, Huffman, zarf/binary search); ≥2 tasarım yaklaşımı (arama, açgözlü, DP, dışbükey optimizasyon); aynı alt problem 4 yöntemle; Big-O; doğruluk/süre/kalite/ölçeklenebilirlik; kendi kodumuz + kütüphane gerekçeleri.
- **Sınırlamalar:** 4:4:4, statik Huffman, video intra+skip (hareket telafisi yok), VMAF yok, DP bellek duvarı.
- **Gelecek:** quadtree bölütleme, kroma 4:2:0, hareket telafisi, SSIM ısı haritası, VMAF.
- **Kapanış cümlesi (Algoritmalar sekmesindeki):** “YouTube’un ve modern codec’lerin örtük yaptığı içerik-duyarlı bit tahsisini; karo bazında, dört farklı algoritmayla açık, ölçülebilir ve gerçek bir bit akışı üzerinde gösterdik.”

---

## Olası Sorular ve Kısa Cevaplar

**S: Greedy neden optimal değil?**  
C: Karoların mod zincirleri arasında bağımlılık var; ucuz/verimsiz bir ara basamak olmadan sonraki büyük kazanca geçemez. Ayrıca kalan bütçe bir sonraki en yüksek oranlı yükseltmeye yetmeyince durabilir; bu yüzden bazen bütçeyi tam kullanamaz. Ölçümde DP’ye göre amaç değeri %3–9 daha kötü.

**S: DP neden pseudo-polynomial, Lagrangian neden ölçeklenir?**  
C: DP `O(T·B_u·L)`; `B_u = B/u` bütçenin büyüklüğüne ve seçilen birime bağlı. Bütçe iki katına çıkınca durum sayısı iki katına çıkar; ayrıca `T×B_u` geri izleme tablosu belleği patlar (10.000 karoda >200 MB). Lagrangian’da durum uzayı yok; sadece λ için ~40–55 değerlendirme × `T·L_h` işlem.

**S: λ nedir, nasıl seçiliyor?**  
C: Bitin gölge fiyatı; bozulma birimi / bayt. Verilen λ’da her karo bağımsız `D+λR` minimize eder. Toplam maliyet λ arttıkça monoton azalır; bütçeyi aşmayan en küçük λ’yı binary search ile buluruz. Kalan bütçe zarf üzerinde greedy tamamlanır.

**S: Karo byte hizalaması neden?**  
C: Her karo bit akışı byte’a yuvarlanır (`ceil(bit/8)`). Birkaç bit israf eder (karo başına <8 bit), karşılığında karo payload’ları kesin tam sayı bayt olur; bütçe garantisi `başlık + Σ bayt ≤ B` basitçe kanıtlanır. Hizalamasız birleştirmede son karo taşması vb. riskler doğardı; ayrıca rastgele erişim/paralel kodlama kolaylaşır.

**S: Neyi basitleştirdiniz?**  
C: Kroma 4:2:0 yok (4:4:4), Huffman statik/bağlamsal değil, bloklar arası tahmin yok, video intra+skip (hareket telafisi yok), VMAF gibi algısal metrik yok. Bunlar bilinçli kapsam kararları; yönerge 3+ algoritma ve 1 günlük demo hedefi.

**S: Hangi hazır kütüphaneler, neden?**  
C: NumPy dizi/matris aritmetiği ve DP iç döngüsü vektörizasyonu; Pillow görsel I/O + yalnızca harici JPEG referansı; imageio-ffmpeg mp4 okuma/yazma (içindeki ffmpeg ikilisi); Chart.js yalnızca grafik (yerel). http.server standart kütüphane. Çekirdek codec ve algoritmalar bize ait; PIL/cv2 JPEG çekirdekte kullanılmıyor.

**S: Codec’in hangi kısımları size ait?**  
C: DCT matrisi ve blok dönüşümü, kuantizasyon tablosu ölçekleme, zigzag, DC/AC RLE, kanonik Huffman ağacı/kodlama/çözme, başlık/kapsayıcı `.bmb` ve `.bmv`, decoder, önem haritası, alt dışbükey zarf, λ binary search, greedy heap tahsisi, DP knapsack, PSNR/SSIM/WPSNR.

**S: Bütçe garantisini nasıl kanıtlıyorsunuz?**  
C: RD tablosundaki `R_i(m)` değerleri gerçek byte hizalı payload uzunlukları. Başlık sabit (`609 B` görsel). Tahsisçiler yalnızca `Σ R_i ≤ B − başlık` olan seçim döndürür. Encode sonrası dosya boyutu tahminle birebir karşılaştırılır (`assert`) ve tüm test bütçelerinde `≤ B` doğrulanır.

**S: SSIM’i nasıl hesapladınız?**  
C: Gri seviyeye (Rec.601 luma) çevirip 11×11 Gauss (σ=1.5) ayrılabilir filtreyi kendi kodumuzla uyguladık: yerel ortalamalar, varyanslar, kovaryans; C1=(0.01·255)², C2=(0.03·255)². Standart Wang et al. 2004.

**S: Neden Uniform bazen daha yüksek PSNR ama düşük WPSNR?**  
C: PSNR tüm pikselleri eşit ağırlıkla ölçer; WPSNR önemli bölgeleri `w_i` ile ağırlıklandırır. İçerik-duyarlı yöntemler bütçeyi önemli bölgelere kaydırdığı için WPSNR’de fark daha net; bazı bütçelerde unweighted PSNR farkı küçük kalabilir. Kartlarda her ikisi de gösteriliyor.

**S: Tekrarlanabilirlik?**  
C: Sentetik deneylerde `seed = 2026 + T`; görsel/video sonuçları deterministik. Tüm ham sayılar `results/experiments.json`; `prepare_demo.py --force --video --benchmark` ile her şey yeniden üretilebilir (`tests/` ile doğrulanır).

---

## Sunum süresi dağılımı (öneri)
| Bölüm | Süre |
|---|---:|
| Problem + fikir + pipeline | 0:00–1:40 |
| Codec + algoritmalar + karmaşıklık | 1:40–4:00 |
| Canlı demo: Görsel | 4:00–7:00 |
| Canlı demo: Video | 7:00–8:15 |
| Deneyler | 8:15–10:00 |
| Kapanış + sorular | 10:00–12:00 |
