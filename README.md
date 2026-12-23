# Kısıtlı Bant Genişliği İçin İçerik Duyarlı Adaptif Görüntü Sıkıştırma ve Bit Bütçesi Optimizasyon Motoru

BMT317 Algoritmalar Dönem Projesi, Gazi Üniversitesi Bilgisayar Mühendisliği

Bu projede kısıtlı bir bant genişliğinde gönderilecek kayıtlı görselleri ve videoları sıkıştıran bir araç geliştirdik. Araç görüntüyü 64x64 karolara ayırıyor ve her karonun içeriğine göre bir önem puanı hesaplıyor. Düz alanlara daha az, kenarlı ve dokulu bölgelere daha çok önem veriyor. Her karo için farklı çözünürlük ve kalite seçenekleri deneniyor. Bu seçeneklerin gerçekten kodlanmasıyla elde edilen boyut ve hata değerleri bir tabloya yazılıyor. Ardından toplam bit bütçesi dört farklı algoritmayla karolara dağıtılıyor.

Seçilen modlar kendi yazdığımız mini-JPEG codec ile gerçek bir `.yhnp` veya `.yhnv` dosyasına dönüştürülüyor. Dosya daha sonra kendi decoder'ımızla açılıyor. PSNR, SSIM ve WPSNR değerleri ile gerçek dosya boyutu ölçülüyor.

## Kurulum ve çalıştırma

Gerekenler Python 3.10 veya üzeri, numpy, Pillow ve imageio-ffmpeg.

```bash
python3 -m pip install --user -r requirements.txt
```

Sunucuyu başlatmak için:

```bash
python3 server.py
```

Ardından tarayıcıda `http://127.0.0.1:8000` adresini açın. Başka bir port için `python3 server.py --port 8080` yazabilirsiniz. Arayüz tamamen çevrimdışı çalışır, internet bağlantısı gerekmez.

Demo önbelleklerini yeniden hazırlamak isterseniz:

```bash
python3 prepare_demo.py
python3 prepare_demo.py --force --video --benchmark
```

Testleri çalıştırmak için:

```bash
python3 tests/test_codec.py
python3 tests/test_allocators.py
python3 tests/test_pipeline.py
```

## Demo akışı

Görsel sekmesinde örnek bir görsel ve bütçe seçilir. Önem haritası açılarak hangi bölgelerin daha değerli olduğu görülebilir. Orijinal görüntü üzerinde bir dikdörtgen seçilince aynı bölge beş yöntemde büyütülür. Kaplama düğmeleriyle kalite, çözünürlük veya mod dağılımı incelenebilir. Greedy animasyonu bütçenin adım adım nasıl dolduğunu gösterir. RD düzleminde aday modlar, dışbükey zarf ve lambda değerine bağlı teğet çizilir. Bütçe değiştirildiğinde bütün sonuçlar gerçek kodlamayla yeniden hesaplanır.

Video sekmesinde orijinal, Uniform ve Modern sürümler yan yana oynatılır. Zaman ve karo haritası hangi karonun hangi karede hangi modu aldığını gösterir. Gri sütunlar atlanan karelerdir. Kare başına bit ve PSNR grafikleri de aynı sayfada bulunur.

Deneyler sekmesi `results/experiments.json` dosyasındaki sonuçları gösterir. Burada ölçeklenebilirlik, optimalite farkı, Pillow JPEG karşılaştırması ve Huffman kazancı yer alır. Algoritmalar sekmesinde karmaşıklık tablosu, tasarım gerekçeleri ve sınırlamalar anlatılır.

## Dosya yapısı

```
proje/
  README.md
  requirements.txt
  prepare_demo.py
  server.py
  config.py
  codec.py
  analysis.py
  allocators.py
  metrics.py
  pipeline_image.py
  pipeline_video.py
  benchmark.py
  tests/test_codec.py
  tests/test_allocators.py
  tests/test_pipeline.py
  web/index.html
  web/style.css
  web/app.js
  web/vendor/
  assets/samples/
  assets/kedi_video.mp4
  cache/
  results/experiments.json
```

`cache/` altında önceden hesaplanmış RD tabloları, eğriler ve video sonuçları bulunur. `cache/decoded/` klasörü çalışma sırasında üretilir ve git tarafından takip edilmez.

## Sistem nasıl çalışıyor?

### İçerik analizi

Görüntü 64x64 karolara bölünür. Kenarlarda eksik kalan kısımlar görüntü kenarından kopyalanır. Her karonun önem puanı kenar yoğunluğu, doku miktarı ve merkeze yakınlık ölçülerek çıkarılır. Puan 0.25 ile 1.0 arasında sınırlandırılır. Alt sınır düz alanların tamamen dışarıda kalmamasını sağlar. Üst sınır gürültülü bir dokunun bütçenin tamamını almasını engeller.

### Aday modlar ve RD tablosu

Görselde dokuz, videoda sekiz aday mod vardır. Modlar farklı çözünürlük ve kalite değerlerinden oluşur. Her karo ve mod çifti gerçekten kodlanır. Böylece o seçeneğin kaç bayt tuttuğu ve kaliteyi ne kadar düşürdüğü ölçülür. Bozulma hesaplanırken karonun önem puanı da kullanılır. Aynı tablo bütün tahsis yöntemlerine verilir.

### Tahsis yöntemleri

| Yöntem | Yaklaşım | Zaman | Kısa açıklama |
|---|---|---|---|
| Uniform ve Binary Search | Arama | O(T log L) | Bütün karolara tek mod verir. Bütçeye uyan en yüksek modu ikili aramayla bulur. |
| Greedy | Açgözlü | O(T * L * log T) | En ucuz moddan başlar. Her adımda eklenen bayt başına en çok kazancı getiren yükseltmeyi seçer. |
| Lagrangian RDO | Dışbükey zarf | O(T * L * K) | Her karo için dışbükey zarf çıkarır. Lambda değerine göre en uygun modu seçer. Bütçeye uyan en küçük lambda değerini arar. |
| DP referansı | Dinamik programlama | O(T * B * L) | Bütçeyi birimlere böler ve tablo doldurarak en düşük bozulmayı bulur. Gerçek görselde birim 1 bayttır ve sonuç tam optimaldir. |

T ve L sırasıyla karo ve mod sayısını, B bütçe birimi sayısını gösterir. Bütün yöntemler yalnızca bütçeye sığan bir seçim üretir. Bu nedenle dosya boyutu hiçbir zaman verilen sınırı aşmaz.

### Mini-JPEG codec

Codec 8x8 bloklar üzerinde çalışır. Önce DCT dönüşümü uygulanır. Katsayılar kalite değerine göre kuantize edilir, zigzag sırasına dizilir ve sıfır tekrarları kısa sembollerle yazılır. Son adımda kanonik Huffman kodlaması kullanılır. Dosyanın uzantısı `.yhnp` olur. Decoder dosyayı okuyup görüntüyü yeniden oluşturur. Her karonun verisi bayt sınırına hizalanır. Bu durum küçük bir boyut kaybına yol açar ama bütçe hesabını kesinleştirir.

### Video modu

Video 4 saniyelik, 10 fps hızında ve 512x288 boyutunda bir kliptir. Klip 40 kareden oluşur ve her kare 40 karoya bölünür. Önceki kareye çok benzeyen kareler kodlanmaz. Bu kareler için yalnızca bir baytlık atlama işareti yazılır. Yeni kedi klibinde kareler arasındaki fark eşiğin üzerinde kaldığı için 40 karenin tamamı normal kare olarak kodlanır. Kareler arasındaki bütçe paylaşımı kare karmaşıklığına ve harekete göre yapılır. Değerler hareketli ortalamayla yumuşatılır. Video modunda hareket telafisi yoktur. Yalnızca kare içi kodlama ve kare atlama kullanılır.

Video kaynağı: Wikimedia Commons, `Gatita negra Julio del 2012.ogv`, CC0 lisansı.

### Kalite metrikleri

PSNR ortalama piksel hatasına bakar. SSIM parlaklık, kontrast ve yapı benzerliğini ölçer. WPSNR ise PSNR değerinin karo önem puanlarıyla ağırlıklandırılmış halidir.

## Deney sonuçları

Bütün sayılar `benchmark.py` çalıştırılarak üretilir ve `results/experiments.json` dosyasına yazılır.

### Ölçeklenebilirlik

| T (karo) | Greedy (ms) | Lagrangian (ms) | DP durumu |
|---:|---:|---:|---|
| 100 | 0.57 | 0.98 | tamamlandı |
| 500 | 2.67 | 3.53 | tamamlandı |
| 1.000 | 5.42 | 7.54 | tamamlandı |
| 5.000 | 27.12 | 35.52 | tamamlandı |
| 10.000 | 55.81 | 78.50 | bellek sınırı |
| 50.000 | 281.62 | 349.18 | bellek sınırı |

DP 10.000 karoda 200 MB bellek sınırına takılıyor. Greedy ve Lagrangian ise 50.000 karoyu yarım saniyenin altında işliyor. Büyük karo sayılarında Lagrangian ile DP aynı seçimi buluyor. Bunun nedeni dışbükey zarf çözümünün bu örneklerde tam sayılı çözümle aynı noktaya gelmesi. Küçük ve zor örneklerde ise Lagrangian DP'nin yüzde 4 ile 18 arasında gerisinde kalıyor. Greedy ise yüzde 33 ile 52 daha kötü.

### Optimalite farkı

Gece Şehri görseli üzerinde 48 KB bütçede WPSNR değerleri şöyle: Uniform 25.30, Greedy 29.37, Lagrangian 29.45, DP 29.52. Lagrangian bütün bütçelerde DP'ye en fazla 0.094 dB uzak kalıyor. Amaç değerindeki fark ise en fazla yüzde 2.19. Uniform bütçenin yalnızca yüzde 50 ile 94 arasındaki kısmını kullanabiliyor.

### Pillow JPEG karşılaştırması

Pillow JPEG dosyayı aynı bütçeye sığdıracak şekilde ayarlandı. 72 KB bütçesinde Modern yöntem 33.63 dB ile JPEG'in 32.70 dB değerinin önüne geçiyor. Diğer bütçelerin çoğunda JPEG daha iyi. Bunun nedenleri kaba mod listesi, karoların bağımsız kodlanması ve kroma alt örnekleme kullanılmaması.

### Huffman kazancı

64 KB bütçesinde Huffman kodlama 64.594 bayt tutuyor. Aynı semboller 8 bit sabit kodla 112.626 bayt oluyor. Kazanç yüzde 42.7.

### Video sonuçları

32 KB bütçesinde Uniform yöntem 12.035 bayt ve 21.66 dB üretiyor. Modern yöntem 31.839 bayt ve 23.02 dB üretiyor. 128 KB bütçesinde Modern 25.36 dB değerine ulaşırken Uniform 23.97 dB değerinde kalıyor.

## Kullanılan hazır kütüphaneler

- numpy dizi işlemleri, DCT hesapları ve DP döngüsü için kullanılır.
- Pillow görsel okuma, yazma ve JPEG karşılaştırması için kullanılır.
- imageio-ffmpeg video karelerini okumak ve mp4 üretmek için kullanılır.
- Chart.js grafikleri çizmek için yerel kopya olarak kullanılır.
- Python standart kütüphanesi öncelik kuyruğu, JSON ve HTTP sunucusu için kullanılır.

Codec'in ve tahsis yöntemlerinin temel mantığı bize ait. DCT dönüşümü, kuantizasyon, zigzag, RLE, Huffman ağacı, dışbükey zarf, Greedy ve DP adımlarını kendimiz yazdık. PIL veya OpenCV JPEG'i çekirdek codec olarak kullanmıyoruz.

Örnek görseller Picsum Photos kaynaklıdır ve Unsplash lisansına sahiptir. Ayrıntılar `config.py` içinde yazılıdır.

## Testler

Üç test dosyası da geçmektedir. Codec testi dosya yapısını ve karo kodlama çözme işlemini doğrular. Tahsis testi dört yöntemin bütçe sınırını aşmadığını ve DP'nin küçük problemlerde brute-force ile aynı sonucu verdiğini kontrol eder. Pipeline testi gerçek `.yhnp` dosyasının bütçeye sığdığını, kalite metriklerini ve video sonuçlarını doğrular.

## Sınırlamalar

- Codec 4:4:4 renk formatında çalışır. Kroma alt örnekleme yoktur.
- Huffman tablosu statik ve bütün kareler için aynıdır.
- Video modunda hareket telafisi ve kareler arası tahmin yoktur.
- DP büyük problemlerde bellek ihtiyacı nedeniyle zorlanır.
- VMAF gibi algısal metrikler ve quadtree bölütleme kapsam dışındadır.
- Dashboard tek kullanıcılı ve çevrimdışı bir demo olarak tasarlanmıştır.
