# BMT317 Algoritmalar Dönem Projesi Raporu
## Kısıtlı Bant Genişliği İçin İçerik Duyarlı Adaptif Görüntü Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru

**Ekip:** [Öğrenci 1 - Ad Soyad / No], [Öğrenci 2 - Ad Soyad / No]  
**Ders:** BMT317 Algoritmalar, Gazi Üniversitesi Teknoloji Fakültesi Bilgisayar Mühendisliği  
**Ders Sorumlusu:** Doç. Dr. Adem Tekerek  
**Tarih:** Aralık 2026

---

## Özet

Kısıtlı bir bant genişliğinde kayıtlı bir görsel veya videonun gönderileceğini düşünüyoruz. Toplam bit bütçesi bant genişliği ile sürenin çarpımından elde ediliyor. Geliştirdiğimiz motor görüntüyü 64x64 karolara ayırıyor ve her karonun içeriğini ayrı ayrı değerlendiriyor. Düz alanlara daha az, kenarlı ve dokulu bölgelere daha çok önem veriyor. Ardından her karo için farklı çözünürlük ve kalite seçeneklerini deniyor. Bu seçeneklerin gerçekten kodlanmasıyla elde edilen boyut ve kalite değerleri bir tabloya yazılıyor.

Aynı bütçe paylaştırma problemini dört farklı yöntemle çözüyoruz. Bunlar Uniform ve Binary Search, Greedy, Lagrangian RDO ve referans olarak kullandığımız DP yöntemleri. Seçilen modlar kendi yazdığımız mini-JPEG codec ile gerçek bir dosyaya dönüştürülüyor. Dosya daha sonra kendi decoder'ımızla açılıyor ve PSNR, SSIM ile WPSNR değerleri ölçülüyor. Video modunda aynı mantık zamansal bütçe paylaşımı ve tekrar eden kareleri atlama özelliğiyle birlikte çalışıyor.

Sonuçlara kısaca bakalım. Görsel modunda Modern yöntem, aynı bütçede Uniform yönteme göre belirgin biçimde daha yüksek WPSNR veriyor ve bütçenin neredeyse tamamını kullanıyor. Lagrangian RDO, tam optimal çalışan DP referansına oldukça yakın sonuçlar üretiyor. Sentetik ölçeklenebilirlik deneyinde Greedy ve Lagrangian 50.000 karoyu yarım saniyenin altında işlerken DP 10.000 karoda bellek sınırına takılıyor. Huffman kodlama ise sabit uzunluklu koda göre önemli bir kazanç sağlıyor.

> **Anahtar kelimeler:** bit bütçesi, sıkıştırma, RD tablosu, Lagrangian RDO, Greedy, dinamik programlama, Huffman kodlama, mini-JPEG.

## 1. Problem Tanımı ve Özgünlük

- **Gerçek yaşam problemi:** Kısıtlı bant genişliğinde dosya tabanlı görsel veya video iletimi. Canlı yayın ve düşük gecikme hedefi yok. Bu sayede önce analiz yapıp sonra kodlama şansımız oluyor.
- **Özgün katkı:** Görüntüyü karo bazında farklı çözünürlük ve kalite seviyelerine ayırıyoruz. Her karoyu gerçekten kodlayarak ölçüyoruz ve aynı bütçeyi dört algoritmayla paylaştırıyoruz. Sonuçta gerçek bir bit akışı üretip kendi decoder'ımızla doğruluyoruz.
- **Kapsam sınırı:** Codec basitleştirilmiş bir yapıya sahip. 8x8 DCT, kuantizasyon, zigzag, RLE ve statik Huffman adımlarını içeriyor. Video modunda yalnızca kare içi kodlama ve kare atlama var. Hareket telafisi kullanmıyoruz.

## 2. Sistem Mimarisi

Sistem baştan sona yedi adımdan oluşuyor. Önce görüntü karolara bölünüyor ve her karonun önemi çıkarılıyor. Sonra aday modlar denenip gerçek kodlamayla bir maliyet ve kalite tablosu hazırlanıyor. Bütçe bu tablo üzerinden paylaştırılıyor. Son aşamada seçilen modlarla dosya üretiliyor ve dosya yeniden açılarak kalite ölçülüyor.

Bütçeyi hesaplarken bant genişliğini saniye cinsinden süreyle çarpıp sekize bölüyoruz. Çıkan bayt miktarından dosya başlığı için gereken payı düşüyoruz. Kalan kısım karoların kodlanması için kullanılıyor.

![Şekil 1. Sistem mimarisi ve işlem hattı](docs/figures/fig_pipeline.png)

### 2.1 İçerik Analizi

Görüntü 64x64 piksellik karolara bölünüyor. Kenarlarda tam karo oluşmazsa görüntü kenarından kopyalama yapılıyor. Çözüm sırasında bu fazlalık tekrar kırpılıyor.

Her karonun önemi üç basit ölçüte bakılarak belirleniyor. Kenar yoğunluğu keskin geçişleri yakalıyor. Doku miktarı karonun ne kadar hareketli olduğunu gösteriyor. Merkeze yakınlık ise kompozisyonun ortasına küçük bir öncelik tanıyor. Bu üç değer birleştirilip 0.25 ile 1.0 arasında bir önem puanına dönüştürülüyor. Alt sınır düz alanların tamamen dışarıda kalmamasını sağlıyor. Üst sınır da gürültülü bir dokunun bütçenin tamamını kendine çekmesini engelliyor.

### 2.2 Aday Modlar ve RD Tablosu

Her karo için sekizde bir, dörtte bir, yarım ve tam çözünürlük seçenekleri var. Bu seçenekler farklı kalite değerleriyle eşleştiriliyor. Görselde dokuz, videoda sekiz aday mod kullanılıyor. Küçük çözünürlükte kodlanan karolar çözme sırasında tekrar büyütülüyor.

Bir karonun bir moddaki gerçek boyutunu ve bozulmasını öğrenmek için o karo gerçekten kodlanıyor. Bu işlem bütün karolar ve modlar için bir kez yapılıyor. Ortaya çıkan tabloda her seçeneğin kaç bayt tuttuğu ve kaliteyi ne kadar düşürdüğü yer alıyor. Bozulma hesaplanırken karonun önem puanı da hesaba katılıyor. Böylece önemli bölgelerdeki hatalar daha ağır sayılıyor.

Huffman tablosu bütün karolar ve modlar için tek seferde hazırlanıyor. Her karonun verisi bayt sınırına hizalanıyor. Bu durum karo başına birkaç bitlik küçük bir kayba yol açıyor. Karşılığında dosya boyutunu önceden kesin olarak hesaplayabiliyoruz ve bütçe garantisi kolayca sağlanıyor.

### 2.3 Tahsis Yöntemleri

Bütün yöntemler aynı soruya cevap arıyor. Elimizdeki bütçeyi karolara dağıtırken toplam bozulmayı en aza indirmek istiyoruz. Dört yöntem bu işi farklı yollarla yapıyor.

1. **Uniform ve Binary Search:** Bütün karolara aynı modu veriyoruz. Modlar maliyete göre sıralı olduğu için bütçeye uyan en yüksek modu binary search ile buluyoruz. Yöntem içerikten habersiz olduğu için iyi bir başlangıç noktası sayılır. Ancak bütçenin bir kısmı çoğu zaman boşta kalır.
2. **Greedy:** Her karo en ucuz modda başlıyor. Daha sonra eklenen her bayta karşılık en çok kazancı getiren yükseltme seçiliyor. Bu seçim için bir öncelik kuyruğu kullanılıyor. Bütçe bir sonraki yükseltmeye yetmediğinde yöntem duruyor. Hızlı çalışıyor ama her zaman en iyi sonucu bulamıyor.
3. **Lagrangian RDO:** Her karo için maliyet ve kalite noktalarından aşağı doğru dışbükey bir zarf çıkarılıyor. Ardından lambda adı verilen bir fiyat değeriyle her karo için en uygun mod seçiliyor. Lambda büyüdükçe daha az bit harcanıyor. Bütçeye uyan en küçük lambda değeri binary search ile bulunuyor. Artan bütçe kalırsa zarf üzerindeki sonraki noktalarla küçük bir tamamlama yapılıyor. Bu yöntem modern codec'lerin kullandığı mantığa yakın.
4. **DP Referansı:** Bütçe küçük birimlere bölünüyor. Her karo ve bütçe birimi için en düşük bozulmayı tutan bir tablo dolduruluyor. Sonunda seçimler geriye doğru izlenerek çözüm kuruluyor. Gerçek görselde birim bir bayt seçildiği için yöntem tam optimal sonucu veriyor. Tablo boyutu karo sayısı ve bütçe birimi sayısıyla büyüdüğü için büyük problemlerde belleği zorluyor.

Bütün yöntemler yalnızca bütçeye sığan bir seçim döndürüyor. Bu nedenle üretilen dosya her zaman verilen sınırın altında kalıyor.

### 2.4 Mini-JPEG Codec

Codec sekiz pikselden oluşan bloklar üzerinde çalışıyor. Her blokta önce DCT dönüşümü uygulanıyor. Ardından katsayılar kalite değerine göre kuantize ediliyor. Katsayılar zigzag sırasına diziliyor ve sıfır tekrarları kısa sembollerle yazılıyor. Son adımda kanonik Huffman kodlaması kullanılıyor.

Üretilen dosyanın uzantısı `.bmb`. Dosyanın başında görüntü boyutu, karo düzeni, mod bilgileri ve Huffman kod uzunlukları bulunuyor. Arkasından her karonun kısa bir başlığı ve kodlanmış verisi geliyor. Decoder bu dosyayı okuyup görüntüyü yeniden oluşturuyor. Testlerde çözülen katsayıların kodlananlarla birebir aynı olduğu doğrulanıyor.

### 2.5 Video Modu

Video denemelerinde 4 saniyelik, 10 fps hızında ve 512x288 boyutunda bir klip kullanıyoruz. Klip 40 kareden oluşuyor ve her kare 40 karoya bölünüyor. Bir kare önceki kareye çok benziyorsa hiç kodlanmıyor. Bu kareler için yalnızca bir baytlık atlama işareti yazılıyor. Toplamda 16 kare atlanıyor.

Kareler arasındaki bütçe paylaşımı iki ölçüte göre yapılıyor. Karmaşıklık karenin ne kadar detaylı olduğunu, hareket ise önceki kareden ne kadar farklı olduğunu gösteriyor. Bu değerler birkaç karelik hareketli ortalamayla yumuşatılıyor. Böylece kalite kareden kareye gereksiz biçimde zıplamıyor. Kare içinde Modern yöntem Lagrangian RDO kullanıyor. Uniform yöntem ise bütçeyi eşit paylaştırıp her kareye tek mod veriyor.

Video dosyasının uzantısı `.bmv`. İzleme kolaylığı için ayrıca mp4 kopyası üretiliyor. Ancak rapordaki boyutlar her zaman `.bmv` dosyasından okunuyor. Video modunda hareket telafisi ve kareler arası tahmin bulunmuyor.

### 2.6 Kalite Metrikleri

Üç metrik kullanıyoruz. PSNR, görüntüler arasındaki ortalama piksel hatasına bakar. SSIM ise parlaklık, kontrast ve yapı benzerliğini birlikte değerlendirir. WPSNR, PSNR'nin karo önem puanlarıyla ağırlıklandırılmış halidir. Önemli bölgelerdeki kaliteyi ölçmek için WPSNR değerine özellikle bakıyoruz.

### 2.7 Dashboard ve Kullanım

Arayüz tek sayfalık ve tamamen çevrimdışı çalışıyor. Açık temalı, Türkçe ve IBM Plex yazı tiplerini kullanan sade bir tasarımı var. Sunucu Python standart kütüphanesiyle çalışıyor, grafikler yerel Chart.js kopyasıyla çiziliyor. Dört sekme bulunuyor.

- **Görsel sekmesi:** Örnek görsel, bütçe ve dört yöntemin sonuçları burada gösteriliyor. Önem haritası, senkron zoom, Greedy animasyonu, RD eğrisi ve RD düzlemi aynı sayfada yer alıyor.
- **Video sekmesi:** Üç video senkron oynatılıyor. Kare kare inceleme, zaman ve karo haritası, bit ve PSNR grafikleri burada bulunuyor.
- **Deneyler sekmesi:** Ölçeklenebilirlik, optimalite farkı, Pillow JPEG karşılaştırması ve Huffman kazancı gösteriliyor.
- **Algoritmalar sekmesi:** Karmaşıklık tablosu, tasarım gerekçeleri, gerçek dünya karşılıkları ve sınırlamalar anlatılıyor.

## 3. Doğruluk, Testler ve Veri

### 3.1 Testler

**Tablo 1. Test dosyaları ve doğruladıkları**

| Test dosyası | Neyi doğrular? | Sonuç |
|---|---|---|
| `tests/test_codec.py` | Metriklerin temel özelliklerini, Huffman kodlarının geçerliliğini, karo kodlama ve çözme işleminin birebir aynı sonucu vermesini ve `.bmb` dosya yapısını kontrol eder. | Geçti |
| `tests/test_allocators.py` | Dört tahsis yönteminin bütçe sınırını aşmadığını, Greedy adımlarının tutarlı olduğunu, DP'nin küçük problemlerde brute-force ile aynı sonucu verdiğini ve bellek sınırı durumunun doğru işaretlendiğini kontrol eder. | Geçti |
| `tests/test_pipeline.py` | Gerçek `.bmb` dosyasının bütçeye sığdığını, ölçülen kalite değerlerinin tutarlı olduğunu, içerik duyarlılığını, RD eğrisini ve video sonuçlarını kontrol eder. | Geçti |

Testlerin tamamı geçiyor. Ayrıca dashboard bütün sekmelerde tarayıcı üzerinde denenmiş ve konsolda hata alınmamıştır.

### 3.2 Test Verileri ve Deney Koşulları

**Tablo 2. Test verileri ve kaynakları**

| Veri | Tür | Boyut | Kaynak | Kullanım |
|---|---|---|---|---|
| Gece Şehri (`gece_sokak.jpg`) | Görsel | 1024x768 | Picsum #1067, Unsplash lisansı | Ana test görseli |
| Portre (`portre.jpg`) | Görsel | 1024x768 | Picsum #1025, Unsplash lisansı | Demo çeşitliliği |
| Manzara (`manzara.jpg`) | Görsel | 1024x768 | Picsum #1015, Unsplash lisansı | Demo çeşitliliği |
| E-kitap Sayfası (`metin.jpg`) | Görsel | 1024x768 | Picsum #367, Unsplash lisansı | Demo çeşitliliği |
| Dokulu Sahne (`doku.jpg`) | Görsel | 1024x768 | Picsum #1080, Unsplash lisansı | Demo çeşitliliği |
| Gece Şehri klibi (`clip.mp4`) | Video | 512x288, 10 fps, 40 kare | `gece_sokak.jpg` görselinden üretildi | Video modu |
| Sentetik problemler | Sayısal | 100 ile 50.000 arası karo, 8 mod | `benchmark.py` | Ölçeklenebilirlik deneyi |

Deneyler x86_64 Linux üzerinde 24 çekirdekli bir işlemcide yapıldı. Python 3.14.10, NumPy 2.5.5 ve Pillow 13.0.0 kullanıldı. Sentetik deneyde bütçe, taban maliyetlerin toplamının 1.30 katı olarak belirlendi. Greedy ve Lagrangian için birkaç tekrarın medyanı alındı. DP tek seferde ölçüldü ve kendisine 5 saniye süre ile 200 MB bellek sınırı kondu. Bütün ham sayılar `results/experiments.json` dosyasında bulunuyor.

## 4. Karmaşıklık Analizi

Aşağıdaki tabloda T karo sayısını, L aday mod sayısını, B bütçe birimi sayısını ve P piksel sayısını gösteriyor.

**Tablo 3. Algoritmaların zaman ve bellek karmaşıklıkları**

| Algoritma | Zaman | Bellek | Kısa açıklama |
|---|---|---|---|
| İçerik analizi | O(P) | O(T) | Her piksel bir kez taranır. |
| RD tablosu ve codec | O(T * L) | O(T * L) | Blok boyu sabit olduğu için iş karo ve mod sayısıyla çoğalır. |
| Huffman ağacı | O(S log S) | O(S) | S sembol sayısıdır. |
| Huffman kodlama ve çözme | O(N) | O(1) ek | N sembol sayısıdır. |
| Uniform ve Binary Search | O(T log L) | O(1) ek | Mod listesinde ikili arama yapılır. |
| Greedy | O(T * L * log T) | O(T * L) | Her yükseltme öncelik kuyruğundan seçilir. |
| Dışbükey zarf kurma | O(T * L log L) | O(T * L) | Her karo için aday noktalar sıralanır. |
| Lagrangian RDO | O(T * L * K) | O(T * L) | K yaklaşık 40 ile 55 arasında lambda denemesidir. |
| DP referansı | O(T * B * L) | O(T * B) | Bütçe birimi sayısıyla büyür, bu yüzden pseudo-polynomial sayılır. |
| Kalite metrikleri | O(P) | O(P) | SSIM filtresi sabit boyutlu bir penceredir. |

DP'nin maliyeti bütçe birimi sayısına bağlı olduğu için büyük problemlerde hızla ağırlaşıyor. 10.000 karoda 200 MB bellek sınırına takılması bunun deneysel göstergesi. Lagrangian RDO ise bütçe biriminin büyüklüğünden bağımsız çalışıyor.

## 5. Deneysel Sonuçlar

### 5.1 Ölçeklenebilirlik

**Tablo 4. Farklı karo sayılarında süreler ve DP durumu**

| T (karo) | Greedy (ms) | Lagrangian (ms) | DP durumu | DP süre (ms) | DP tablo boyutu | L ile DP farkı |
|---:|---:|---:|---|---:|---:|---|
| 100 | 0.57 | 0.98 | tamamlandı | 2.87 | 0.04 MB | 3 karo farklı, Lagrangian %0.66 daha kötü |
| 500 | 2.67 | 3.53 | tamamlandı | 19.86 | 0.91 MB | aynı seçim |
| 1.000 | 5.42 | 7.54 | tamamlandı | 58.13 | 3.71 MB | aynı seçim |
| 5.000 | 27.12 | 35.52 | tamamlandı | 750.74 | 93.04 MB | aynı seçim |
| 10.000 | 55.81 | 78.50 | bellek sınırı | yok | yok | yok |
| 50.000 | 281.62 | 349.18 | bellek sınırı | yok | yok | yok |

Greedy ve Lagrangian karo sayısı arttıkça makul bir hızda büyüyor. DP ise 10.000 karoda bellek sınırına takılıyor. Tablodaki DP bellek değerleri geri izleme tablosunun hesaplanan boyutunu gösteriyor. Süreler gerçek ölçümlerden geliyor.

Büyük karo sayılarında Lagrangian ile DP aynı seçimi buluyor. Bu durum beklenen bir sonuç. Lagrangian çözümü dışbükey zarf üzerinden ilerliyor, DP ise tam sayılı problemi çözüyor. Karo sayısı arttıkça aradaki fark küçülüyor ve bu deneyde 500 karodan itibaren iki yöntem aynı noktaya geliyor. Yani bu ölçekte asıl fark kalitede değil, süre ve bellekte ortaya çıkıyor.

**Tablo 5. Küçük ama zor sentetik örnekler**

| Örnek | T | Bütçe (B) | Greedy DP'den ne kadar kötü? | Lagrangian DP'den ne kadar kötü? | Farklı seçim | DP'nin zarf dışı seçimi |
|---|---|---:|---:|---:|---:|---:|
| zor-1 | 16 | 2.136 | %51.91 | %17.87 | 2 / 16 | 0 / 16 |
| zor-2 | 24 | 3.306 | %37.45 | %9.36 | 2 / 24 | 0 / 24 |
| zor-3 | 32 | 4.475 | %33.36 | %6.96 | 4 / 32 | 0 / 32 |
| zor-4 | 48 | 6.766 | %35.74 | %3.99 | 2 / 48 | 1 / 48 |

Bu örneklerde maliyet adımları daha kaba, bazı ara modlar zarfın dışında ve bütçe daha sıkı. DP bir baytlık birimle tam optimal çalışıyor. Lagrangian yalnızca zarf noktalarını kullanabildiği için DP'nin %3.99 ile %17.87 arasında gerisinde kalıyor. Greedy ise %33 ile %52 arasında daha kötü. `zor-4` örneğinde DP'nin zarf dışında kalan bir modu seçmesi, iki yöntemin farklı arama uzaylarına baktığını açıkça gösteriyor.

### 5.2 Optimalite Farkı

Bu deneyi "Gece Şehri" görseli üzerinde yaptık. Görsel 1024x768 boyutunda ve 192 karodan oluşuyor. DP bir baytlık birimle çalıştığı için sonuçları tam optimal.

**Tablo 6. Aynı bütçelerde WPSNR değerleri ve bütçe kullanımı**

| Bütçe | Uniform | Greedy | Lagrangian | DP | Uniform kullanım | Greedy | Lagrangian | DP |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 KB | 22.39 | 23.69 | 23.83 | 23.86 | %65.6 | %99.1 | %98.5 | %100.0 |
| 24 KB | 22.78 | 25.62 | 25.94 | 26.01 | %50.4 | %98.7 | %98.3 | %100.0 |
| 48 KB | 25.30 | 29.37 | 29.45 | 29.52 | %77.8 | %100.0 | %98.9 | %100.0 |
| 72 KB | 25.30 | 32.84 | 33.20 | 33.23 | %51.9 | %99.8 | %99.7 | %100.0 |
| 100 KB | 30.07 | 40.49 | 40.63 | 40.72 | %73.4 | %100.0 | %99.8 | %100.0 |
| 140 KB | 47.21 | 47.52 | 47.66 | 47.66 | %94.4 | %99.8 | %99.9 | %100.0 |
| 180 KB | 47.21 | 48.74 | 48.74 | 48.74 | %73.4 | %99.9 | %99.9 | %99.9 |

Lagrangian, DP'ye WPSNR'de en fazla 0.094 dB uzak kalıyor. Amaç değerindeki fark ise en fazla %2.19. 140 KB ve 180 KB bütçelerinde iki yöntem aynı kaliteye ulaşıyor. Greedy amaç değerinde %0 ile %9.59 arasında daha kötü. Uniform ise 0.45 ile 10.65 dB arasında geride kalıyor ve bütçenin yalnızca %50 ile %94 arasındaki kısmını kullanabiliyor.

Lagrangian ile DP seçimleri 24 ile 100 KB arasında 4 ile 19 karoda farklılaşıyor. Yani 192 karonun %90 ile %98 kadarı aynı modu alıyor. Bu yakınlık doğal. İki yöntem de aynı zarf noktalarını aday görüyor. Fark yalnızca bütçe sınırında kalan birkaç karoda ortaya çıkıyor. DP'nin avantajı küçük ve zor problemlerde daha belirgin hale geliyor.

### 5.3 Pillow JPEG Karşılaştırması

**Tablo 7. Aynı dosya boyutuna getirilmiş Pillow JPEG ile karşılaştırma**

| Bütçe | JPEG kalitesi | JPEG PSNR / SSIM | Modern PSNR / SSIM | Uniform PSNR |
|---:|---:|---|---|---:|
| 24 KB | 12 | 27.94 / 0.8641 | 27.47 / 0.8310 | 24.85 |
| 48 KB | 34 | 32.09 / 0.9404 | 30.66 / 0.9016 | 27.40 |
| 72 KB | 49 | 32.70 / 0.9515 | **33.63** / 0.9352 | 27.40 |
| 100 KB | 78 | 45.63 / 0.9965 | 40.07 / 0.9764 | 31.87 |
| 140 KB | 94 | 50.72 / 0.9993 | 48.65 / 0.9987 | 48.13 |
| 180 KB | 95 | 51.35 / 0.9995 | 49.96 / 0.9989 | 48.13 |

Pillow JPEG kalitesini binary search ile ayarlayıp dosyayı verilen bütçeye sığdırdık. JPEG çoğu bütçede bizden daha iyi sonuç veriyor. Modern yöntemimiz 72 KB bütçesinde öne geçiyor. Yüksek bütçelerde ise 1 ile 5 dB arasında geride kalıyor. Bunun nedenleri kaba mod listesi, karoların birbirinden bağımsız kodlanması ve kroma alt örnekleme kullanılmaması. Buna rağmen kendi codec'imiz Uniform'a göre 5 ile 13 dB arasında kazanç sağlıyor.

### 5.4 Huffman Kodlama Kazancı

**Tablo 8. 64 KB bütçesinde Modern seçim üzerinde Huffman kazancı**

| Ölçüt | Değer |
|---|---:|
| Sembol sayısı | 94.775 |
| Ek bit sayısı | 142.803 |
| Huffman ile payload | 64.594 B |
| 8 bit sabit kodla karşılığı | 112.626 B |
| Kazanç | **%42.7** |

Aynı sembolleri sabit uzunluklu kod yerine Huffman ile yazmak dosyayı belirgin biçimde küçültüyor. Aradaki fark tamamen entropi kodlamasından geliyor.

### 5.5 Video Sonuçları

**Tablo 9. 4 saniyelik klipte Uniform ve Modern sonuçları**

| Bütçe | Uniform boyut / kullanım / PSNR | Modern boyut / kullanım / PSNR |
|---:|---|---|
| 32 KB | 12.035 B / %36.7 / 21.66 dB | **31.839 B / %97.2 / 23.02 dB** |
| 64 KB | 61.385 B / %93.7 / 23.97 dB | 63.485 B / %96.9 / 24.00 dB |
| 128 KB | 61.385 B / %46.8 / 23.97 dB | **124.886 B / %95.3 / 25.36 dB** |

Modern yöntem kare içinde gökyüzüne düşük çözünürlük, binalara tam çözünürlük veriyor. Uniform yöntem bütün kareye tek mod uyguluyor. Bu yüzden özellikle düşük bütçede bütçenin büyük kısmı boşta kalıyor. Değişmeyen kareler ise yalnızca bir bayt harcanarak atlanıyor.

### 5.6 Dashboard Görselleri

Çalışan uygulamadan alınan ekran görüntüleri aşağıda yer alıyor.

![Şekil 2. Görsel sekmesi, bütçe kontrolleri ve orijinal görüntü](docs/figures/fig_gorsel.png)

![Şekil 3. Dört yöntemin etkin çözünürlük haritasıyla karşılaştırılması](docs/figures/fig_kartlar.png)

![Şekil 4. RD düzleminde aday modlar, dışbükey zarf ve teğet](docs/figures/fig_rdplane.png)

![Şekil 5. Greedy yönteminin adım adım ilerleyişi](docs/figures/fig_greedy.png)

![Şekil 6. Video için zaman ve karo mod haritası](docs/figures/fig_video_maps.png)

![Şekil 7. Deneyler sekmesinde ölçeklenebilirlik sonuçları](docs/figures/fig_scalability.png)

![Şekil 8. Deneyler sekmesinde optimalite karşılaştırması](docs/figures/fig_optimality.png)

## 6. Hazır Kütüphaneler ve Gerekçeleri

**Tablo 10. Kullanılan hazır bileşenler**

| Bileşen | Nerede kullanıldı? | Gerekçe | Çekirdek algoritma mı? |
|---|---|---|---|
| numpy | Dizi işlemleri, DCT hesapları ve DP döngüsü | Sayısal altyapı sağlar. Codec ve tahsis mantığı bize aittir. | Hayır |
| Pillow | Görsel okuma, yazma ve JPEG karşılaştırması | Yalnızca dosya işlemleri ve harici referans için kullanılır. | Hayır |
| imageio-ffmpeg | Video karelerini okuma ve mp4 üretme | Girdi çıktı kolaylığı sağlar. Sıkıştırma mantığı bize aittir. | Hayır |
| Chart.js | Grafik çizimi | Yerel kopya olarak kullanılır, internet gerektirmez. | Hayır |
| Python standart kütüphanesi | Öncelik kuyruğu, dosya yapısı, JSON ve sunucu | `heapq` ve `http.server` gibi araçlar işleri kolaylaştırır. | Yardımcı |

Codec'in ve tahsis yöntemlerinin temel mantığı bize ait. DCT dönüşümü, kuantizasyon, zigzag, RLE, Huffman ağacı, dışbükey zarf, Greedy ve DP adımlarını kendimiz yazdık. PIL veya OpenCV JPEG'i çekirdek codec olarak kullanmıyoruz.

## 7. Yönerge Şartlarına Uygunluk

**Tablo 11. Yönerge maddeleri ve karşılıkları**

| Yönerge şartı | Projedeki karşılığı | Kanıt |
|---|---|---|
| Gerçek yaşam problemi | Kısıtlı bant genişliğinde görsel ve video iletimi | Bölüm 1 |
| En az üç algoritma | Binary Search, Greedy, Huffman, DP ve Lagrangian RDO | Bölüm 2.3, Tablo 3 |
| En az iki tasarım yaklaşımı | Arama, açgözlü, dinamik programlama ve dışbükey optimizasyon | Bölüm 2.3 ve 4 |
| Aynı alt problemin iki yöntemle çözümü | Aynı bütçe problemi dört yöntemle çözülüyor | Tablo 6 |
| Zaman ve bellek karmaşıklığı | Karmaşıklık tablosu hazırlandı | Tablo 3 |
| Doğruluk, süre, kalite ve ölçeklenebilirlik | Testler, deneyler ve kalite metrikleri yapıldı | Bölüm 3 ve 5 |
| Temel mantığın bize ait olması | Codec ve tahsis yöntemleri kendi kodumuz | Bölüm 6 |
| Test verileri ve koşulların belgelenmesi | Veri tablosu ve deney koşulları yazıldı | Tablo 2 |
| Çalışan uygulama, kaynak kodu ve rapor | Dashboard, testler ve bu rapor teslim edildi | `server.py`, `tests/` |
| 100 ile 50.000 arası veri büyüklükleri | Sentetik ölçeklenebilirlik deneyi yapıldı | Tablo 4 |
| Optimal çözüme uzaklık | DP'ye göre kalite ve amaç farkı ölçüldü | Tablo 5 ve 6 |

## 8. Sınırlamalar ve Gelecek Çalışmalar

- Codec 4:4:4 renk formatında çalışıyor. Kroma alt örnekleme kullanmıyoruz. Huffman tablosu statik ve bütün kareler için aynı.
- Karolar birbirinden bağımsız kodlanıyor ve bayt sınırına hizalanıyor. Bu durum küçük bir boyut kaybına yol açıyor.
- Video modunda hareket telafisi ve kareler arası tahmin yok. Bu yüzden sıkıştırma oranları H.264 ve AV1'in gerisinde kalıyor.
- DP gerçek görselde tam optimal çalışıyor. Ancak büyük problemlerde bellek ihtiyacı karo ve bütçe birimi sayısıyla birlikte hızla artıyor. Sentetik deneyde 10.000 karoda 200 MB sınırına takılıyor.
- Pillow JPEG düşük ve yüksek bütçelerin çoğunda bizden daha iyi. Bunu dürüst bir referans olarak rapora ekledik.
- VMAF gibi algısal metrikler, quadtree bölütleme, 4:2:0 kroma ve hareket telafisi gelecek çalışmalar arasında.
- Dashboard tek kullanıcılı ve çevrimdışı bir demo olarak tasarlandı. Canlı yayın hedefi bulunmuyor.

## 9. Sonuç

Aynı bit bütçesini dört farklı algoritmayla paylaştıran çalışan bir sistem geliştirdik. Sistem içerik önemine göre karo seçiyor, gerçek bit akışı üretiyor ve sonuçları ölçülebilir metriklerle gösteriyor. Yönergenin istediği algoritma çeşitliliği, karmaşıklık analizi, doğruluk testleri ve performans karşılaştırmaları tamamlandı. Proje, modern codec'lerin içerik duyarlı bit paylaşımı mantığını anlaşılır ve görsel bir biçimde sunuyor.

## Kaynaklar

- ITU-T T.81, JPEG standardı, 1992.
- Wang, Z., Bovik, A. C., Sheikh, H. R. ve Simoncelli, E. P. (2004). Image Quality Assessment: From Error Visibility to Structural Similarity. IEEE Transactions on Image Processing, 13(4), 600-612.
- Wiegand, T., Sullivan, G. J., Bjontegaard, G. ve Luthra, A. (2003). Overview of the H.264/AVC Video Coding Standard. IEEE Transactions on Circuits and Systems for Video Technology, 13(7), 560-576.
- Kellogg, S., Ogden, M. ve Jara, D. (2020). Optimizing 360/YouTube per-title encoding. YouTube Engineering Blog.
- Gazi Üniversitesi Teknoloji Fakültesi Bilgisayar Mühendisliği Bölümü, 2026-2027 BMT317 Algoritmalar Dönem Projesi Yönergesi.
