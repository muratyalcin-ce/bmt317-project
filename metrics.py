"""Kalite ölçümleri: PSNR, SSIM ve ağırlıklı PSNR (WPSNR).

Bir sıkıştırma sisteminde "dosya küçüldü" demek tek başına yeterli değildir.
Dosyanın karşılığında görüntüden ne kadar ödün verdiğimizi de ölçmemiz gerekir.
Bu dosyadaki üç metrik bu soruya farklı açılardan cevap verir.

PSNR, piksel değerleri arasındaki ortalama farkın logaritmik karşılığıdır.
Değer desibel cinsinden yazılır ve yükseldikçe görüntü orijinale yaklaşır.
Hesabı çok basittir ama insan gözünün yapıyı nasıl algıladığını pek dikkate almaz.

SSIM, insan gözünün görüntüyü değerlendirirken parlaklık, kontrast ve yapıya
baktığını kabul eder. Küçük pencerelerde bu üç özelliği karşılaştırır ve
sonuçları 0 ile 1 arasında bir ortalamaya çevirir. 1'e yakın değerler
iki görüntünün yapısal olarak birbirine benzediğini gösterir.

WPSNR, bu projenin içerik duyarlı yaklaşımını ölçmek için eklediğimiz metriktir.
Normal PSNR bütün piksellere eşit davranır. Oysa bizim sistemimizde bir karonun
önem puanı yüksekse oradaki hata daha ağır sayılır. WPSNR de hata karelerini
bu önem puanlarıyla çarparak ağırlıklı bir PSNR hesaplar. Böylece "önemli
bölgelerde kalite korunuyor mu" sorusuna sayısal bir cevap alırız.
"""
import numpy as np

MAX_VAL = 255.0


def _safe_psnr(mse):
    """Ortalama karesel hatadan PSNR üretir.

    Hata sıfır olduğunda logaritma tanımsız hale gelir ve sonuç sonsuz olur.
    Bu değer JSON içinde gösterilemeyeceği için 100 dB gibi güvenli bir
    üst sınır kullanıyoruz. Pratikte 100 dB zaten kayıpsız kabul edilir.
    """
    if mse <= 1e-12:
        return 100.0
    return float(10.0 * np.log10((MAX_VAL ** 2) / mse))


def psnr(orig, recon):
    """Orijinal ve çözülmüş RGB görüntüler arasındaki PSNR değerini hesaplar.

    Önce bütün renk kanallarındaki piksel farklarının karesi alınır.
    Bunların ortalaması ortalama karesel hatayı verir. Yüksek hata küçük
    bir PSNR değerine, düşük hata ise büyük bir PSNR değerine karşılık gelir.
    """
    a = np.asarray(orig, dtype=np.float64)
    b = np.asarray(recon, dtype=np.float64)
    mse = float(np.mean((a - b) ** 2))
    return _safe_psnr(mse)


def _gauss_kernel(size=11, sigma=1.5):
    """SSIM hesabında kullanılan Gauss penceresini üretir.

    Pencere merkezde en yüksek ağırlığa sahiptir ve kenarlara doğru yumuşakça
    azalır. Böylece bir pikselin çevresindeki komşuları, uzaktaki piksellere
    göre daha fazla etkiler. Toplam ağırlık 1 olacak şekilde normalize edilir.
    """
    ax = np.arange(size, dtype=np.float64) - (size - 1) / 2.0
    k = np.exp(-(ax ** 2) / (2.0 * sigma ** 2))
    return k / k.sum()


def _sep_gauss(img, k):
    """Gauss filtresini iki ayrı tek boyutlu geçişle uygular.

    Bir Gauss penceresini doğrudan iki boyutta uygulamak pahalıdır. Filtre
    ayrılabilir olduğu için önce satırlar boyunca, sonra sütunlar boyunca
    gezmek aynı sonucu çok daha az işlemle verir. Görüntü kenarlarında
    pencere dışarı taşmasın diye kenardaki pikseller kopyalanır.
    """
    r = len(k) // 2
    p = np.pad(img, ((r, r), (0, 0)), mode="edge")
    tmp = np.zeros_like(img, dtype=np.float64)
    for i, w in enumerate(k):
        tmp += w * p[i:i + img.shape[0], :]
    p = np.pad(tmp, ((0, 0), (r, r)), mode="edge")
    out = np.zeros_like(img, dtype=np.float64)
    for i, w in enumerate(k):
        out += w * p[:, i:i + img.shape[1]]
    return out


def ssim(orig, recon):
    """Gri seviyede ortalama SSIM değerini hesaplar.

    Önce RGB görüntüler insan gözünün parlaklığa duyarlılığını yansıtan
    Rec.601 ağırlıklarıyla gri seviyeye çevrilir. Sonra her pikselin
    çevresindeki yerel ortalama, varyans ve kovaryans Gauss penceresiyle
    hesaplanır. Bu değerlerden SSIM haritası çıkarılır ve bütün piksellerin
    ortalaması alınır. Formüldeki küçük sabitler sıfıra bölünmeyi önler.
    """
    a = np.asarray(orig, dtype=np.float64)
    b = np.asarray(recon, dtype=np.float64)
    ya = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    yb = 0.299 * b[..., 0] + 0.587 * b[..., 1] + 0.114 * b[..., 2]
    k = _gauss_kernel(11, 1.5)
    mu1 = _sep_gauss(ya, k)
    mu2 = _sep_gauss(yb, k)
    mu1_sq, mu2_sq, mu1_mu2 = mu1 * mu1, mu2 * mu2, mu1 * mu2
    s1 = _sep_gauss(ya * ya, k) - mu1_sq
    s2 = _sep_gauss(yb * yb, k) - mu2_sq
    s12 = _sep_gauss(ya * yb, k) - mu1_mu2
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    m = ((2 * mu1_mu2 + c1) * (2 * s12 + c2)) / ((mu1_sq + mu2_sq + c1) * (s1 + s2 + c2))
    return float(np.mean(m))


def wpsnr_from_tile_sse(tile_sse, weights, tile_size):
    """Karo hatalarından ağırlıklı PSNR hesaplar.

    Her karonun hata kareleri toplamı ile önem ağırlığı çarpılır. Böylece
    önemli bir karonun hatası sonucu daha çok etkiler. Ağırlıklı ortalama
    hata bulunurken toplam ağırlık göz önünde bulundurulur. Bu hesap, dosya
    kodlanmadan önce RD tablosundan hızlı bir kalite tahmini yapmak için de
    kullanılır. Gerçek kodlama sonrasında aynı değer decode edilmiş
    görüntüden tekrar ölçülür.
    """
    sse = np.asarray(tile_sse, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    area = 3.0 * tile_size * tile_size
    denom = float(np.sum(w) * area)
    if denom <= 0:
        return 0.0
    wmse = float(np.sum(w * sse) / denom)
    return _safe_psnr(wmse)


def wpsnr(orig_padded, recon_padded, weights_grid, tile_size):
    """Kodlanmış görüntüler üzerinden gerçek WPSNR değerini ölçer.

    Görüntü kenarları karo ızgarasına tamamlandığı için burada da aynı
    tamamlanmış kopyalar kullanılır. Her karonun piksel farkları toplanır
    ve ağırlıklı PSNR hesabına gönderilir. Bu fonksiyon dashboardda kart
    üzerinde gösterilen WPSNR değerini üretir.
    """
    h, w, _ = orig_padded.shape
    rows, cols = weights_grid.shape
    sse = np.zeros((rows, cols), dtype=np.float64)
    for r in range(rows):
        for c in range(cols):
            y0, x0 = r * tile_size, c * tile_size
            a = orig_padded[y0:y0 + tile_size, x0:x0 + tile_size].astype(np.float64)
            b = recon_padded[y0:y0 + tile_size, x0:x0 + tile_size].astype(np.float64)
            sse[r, c] = float(np.sum((a - b) ** 2))
    return wpsnr_from_tile_sse(sse.ravel(), weights_grid.ravel(), tile_size)
