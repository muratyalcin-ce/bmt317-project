"""Kendi yazdığımız mini-JPEG codec'i.

Bu dosya bir görüntü karosunu sıkıştırıp tekrar açan adımları içerir. Amaç
hazır bir JPEG kütüphanesi kullanmak değil, sıkıştırmanın arkasındaki fikirleri
kendimiz uygulamak ve ölçmek. Bir karo sırasıyla şu adımlardan geçer.

Önce renk kanalları parlaklık ve renk farkı kanallarına ayrılır. İnsan gözü
parlaklıktaki değişimlere renk değişimlerinden daha duyarlıdır. Bu yüzden
görüntüyü YCbCr biçimine çevirmek sıkıştırmayı kolaylaştırır.

Sonra karo 8x8 piksel bloklara bölünür. Her bloğa iki boyutlu DCT uygulanır.
DCT, bir bloktaki pikselleri frekans bileşenlerine dönüştürür. Doğal
görüntülerde enerjinin büyük kısmı düşük frekanslarda toplanır. Yüksek
frekanslar ise genellikle küçük katsayılarla temsil edilir.

Kuantizasyon adımında katsayılar kalite değerine göre yuvarlanır. Buradaki
amaç gözün fark edemediği küçük ayrıntıları atmaktır. Düşük kalite seçildiğinde
bölme sayısı büyür ve daha çok katsayı sıfıra yaklaşır. Yüksek kalitede ise
katsayılar daha hassas korunur.

Zigzag taraması katsayıları düşük frekanstan yüksek frekansa doğru sıraya
dizer. Böylece sondaki sıfırlar uzun bir kuyruk oluşturur ve run-length
kodlaması bu kuyruğu kısa sembollerle anlatabilir. Ardından Huffman kodlaması
sık görülen sembollere kısa kodlar verir. Sonuçta ortaya gerçek bir bit akışı
çıkar ve bu akış .yhnp dosyasına yazılır.

Tasarımımızdaki iki önemli karar:
1. Huffman tablosu bütün karolar ve modlar için bir kez hazırlanır. Böylece
   RD tablosundaki bit sayıları kesin olur ve tablo dosyada tek kez taşınır.
2. Her karonun bit akışı bayt sınırına hizalanır. Bu birkaç bitlik bir kayba
   yol açar ama karo boyutlarının kesin toplanmasını sağlar. Bütçe garantisi
   bu sayede kolayca kanıtlanır.
"""
import heapq
import math
import struct
import numpy as np

TILE_SIZE = 64
NSYM = 194
DC_MAX = 15          # DC katsayı farkının bit uzunluğu en fazla 15 olabilir
AC_BASE = 16         # AC sembolleri 16 ile 191 arasındadır. Her sembol bir sıfır koşusu ve bit uzunluğu taşır.
EOB = 192
ZRL = 193
MAX_AC_SIZE = 11

# JPEG standardındaki klasik kuantizasyon tabloları. Düşük frekanslar daha az,
# yüksek frekanslar daha çok kırpılır. Kalite değeri bu tabloları ölçekler.
QUANT_LUMA = np.array([
    [16, 11, 10, 16, 24, 40, 51, 61],
    [12, 12, 14, 19, 26, 58, 60, 55],
    [14, 13, 16, 24, 40, 57, 69, 56],
    [14, 17, 22, 29, 51, 87, 80, 62],
    [18, 22, 37, 56, 68, 109, 103, 77],
    [24, 35, 55, 64, 81, 104, 113, 92],
    [49, 64, 78, 87, 103, 121, 120, 101],
    [72, 92, 95, 98, 112, 100, 103, 99],
], dtype=np.float64)

QUANT_CHROMA = np.array([
    [17, 18, 24, 47, 99, 99, 99, 99],
    [18, 21, 26, 66, 99, 99, 99, 99],
    [24, 26, 56, 99, 99, 99, 99, 99],
    [47, 66, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
    [99, 99, 99, 99, 99, 99, 99, 99],
], dtype=np.float64)

# Zigzag sırası katsayıları düşük frekanstan yüksek frekansa doğru gezer.
# Böylece sıfırlar dizinin sonunda toplanır ve RLE daha verimli çalışır.
ZIGZAG = np.array([
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
], dtype=np.int64)


def _make_dct_matrix():
    c = np.zeros((8, 8), dtype=np.float64)
    for u in range(8):
        alpha = math.sqrt(1.0 / 8.0) if u == 0 else math.sqrt(2.0 / 8.0)
        for x in range(8):
            c[u, x] = alpha * math.cos((2 * x + 1) * u * math.pi / 16.0)
    return c


DCT_MAT = _make_dct_matrix()
DCT_T = DCT_MAT.T


# --------------------------------------------------------------------------
# Kuantizasyon tabloları
# --------------------------------------------------------------------------
def scaled_quant_table(q, chroma=False):
    """JPEG kalite değerini 8x8 kuantizasyon tablosuna çevirir.

    Kalite değeri 1 ile 100 arasında tutulur. Düşük kalite seçildiğinde
    tablodaki bölenler büyür ve daha çok katsayı sıfıra yaklaşır. Bu da
    dosyayı küçültürken görüntüde daha çok kayba yol açar. Yüksek kalitede
    bölenler küçülür ve katsayılar daha hassas korunur. Renk kanalları için
    ayrı bir tablo kullanılır çünkü insan gözü renk farklarına parlaklık
    kadar duyarlı değildir.
    """
    base = QUANT_CHROMA if chroma else QUANT_LUMA
    q = float(min(100, max(1, q)))
    if q < 50:
        scale = 5000.0 / q
    else:
        scale = 200.0 - 2.0 * q
    table = np.floor((base * scale + 50.0) / 100.0)
    return np.clip(table, 1.0, 255.0)


def quant_tables_for_q(q):
    return scaled_quant_table(q, False), scaled_quant_table(q, True)


# --------------------------------------------------------------------------
# Renk dönüşümü ve yeniden boyutlandırma
# --------------------------------------------------------------------------
def rgb_to_ycbcr(rgb):
    """RGB renk değerlerini YCbCr biçimine dönüştürür.

    Y kanalı parlaklığı, Cb ve Cr kanalları ise renk farklarını taşır.
    Çevrimde JFIF standardındaki katsayılar ve tam aralık kullanılır.
    Girdi 0 ile 255 arasında ondalıklı değerler içerir. Çıktı da aynı
    biçimde ondalıklı bir dizi olarak döner.
    """
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return np.stack([y, cb, cr], axis=-1)


def ycbcr_to_rgb(ycc):
    y, cb, cr = ycc[..., 0], ycc[..., 1] - 128.0, ycc[..., 2] - 128.0
    r = y + 1.402 * cr
    g = y - 0.344136 * cb - 0.714136 * cr
    b = y + 1.772 * cb
    return np.stack([r, g, b], axis=-1)


def downscale_tile(tile, down):
    """Karoyu kutulu ortalama yöntemiyle küçültür.

    Küçültme çarpanı 1, 2, 4 veya 8 olabilir. Çarpan 1 ise karo olduğu gibi
    döner. Diğer durumlarda görüntü bloklara ayrılır ve her bloğun ortalama
    rengi alınır. Örneğin çarpan 4 ise 64x64 bir karo 16x16 boyutuna iner.
    Küçük çözünürlük seçenekleri az bayt harcar ama çözme sırasında tekrar
    büyütüldüğü için ayrıntıları kaybeder.
    """
    if down == 1:
        return np.asarray(tile, dtype=np.float64)
    s = tile.shape[0] // down
    return tile.reshape(s, down, s, down, 3).mean(axis=(1, 3))


def upsample_tile(img, target=64):
    """Küçük çözünürlükteki karoyu bilinear yöntemle büyütür.

    Bilinear yöntem her yeni pikselin değerini yakındaki dört eski pikselin
    ağırlıklı ortalamasından bulur. Bu sayede büyütülmüş görüntü basamaklı
    değil yumuşak görünür. Decoder da aynı fonksiyonu kullandığı için RD
    tablosundaki bozulma tahmini gerçek çözme sonucuyla birebir uyuşur.
    """
    s = img.shape[0]
    if s == target:
        return img
    coords = (np.arange(target, dtype=np.float64) + 0.5) * (s / float(target)) - 0.5
    coords = np.clip(coords, 0.0, s - 1.0)
    i0 = np.floor(coords).astype(np.int64)
    i1 = np.minimum(i0 + 1, s - 1)
    w = coords - i0
    tmp = img[i0, :, :] * (1.0 - w)[:, None, None] + img[i1, :, :] * w[:, None, None]
    out = tmp[:, i0, :] * (1.0 - w)[None, :, None] + tmp[:, i1, :] * w[None, :, None]
    return out


# --------------------------------------------------------------------------
# DCT + kuantizasyon + yeniden kurma
# --------------------------------------------------------------------------
def _to_blocks(plane):
    """Tek kanallı bir düzlemi 8x8 bloklara böler.

    Bloklar önce soldan sağa sonra yukarıdan aşağı sırayla dizilir. Dönüş
    dizisinin şekli blok sayısı x 8 x 8 olur. DCT işlemi her bloğun içinde
    ayrı ayrı uygulanacağı için bu düzen gereklidir.
    """
    s = plane.shape[0]
    nb = s // 8
    return plane.reshape(nb, 8, nb, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)


def _from_blocks(blocks, s):
    """8x8 blok dizisini yeniden tek bir kare düzleme birleştirir.

    Bu işlem _to_blocks fonksiyonunun tersidir. Bloklar satır ve sütun
    düzenine geri yerleştirilir ve sonuçta s x s boyutunda bir görüntü
    düzlemi elde edilir.
    """
    nb = s // 8
    return blocks.reshape(nb, nb, 8, 8).transpose(0, 2, 1, 3).reshape(s, s)


def dct_blocks(blocks):
    """Bir blok dizisine iki boyutlu DCT uygular.

    Dönüşüm matrisi satırlara ve sütunlara ayrı ayrı uygulanır. Böylece her
    8x8 bloktaki pikseller frekans katsayılarına çevrilir. İşlem aynı anda
    bütün bloklar üzerinde yapıldığı için Python döngüsüne göre hızlıdır.
    """
    return DCT_MAT @ blocks @ DCT_T


def idct_blocks(blocks):
    """DCT katsayılarını ters dönüşümle piksel değerlerine çevirir.

    Kuantizasyon sonrası katsayılar geri çarpıldığında bu fonksiyon devreye
    girer. Elde edilen değerler hala merkezlenmiş haldedir. Yani gerçek
    parlaklık için sonradan 128 eklenmesi gerekir.
    """
    return DCT_T @ blocks @ DCT_MAT


def quantize_tile(tile, down, q, tables=None):
    """Bir karoyu sıkıştırmaya hazır kuantize katsayılara çevirir.

    İşlem sırası şöyledir. Karo önce istenen küçük boyuta indirilir. Sonra
    RGB değerleri YCbCr biçimine çevrilir ve merkezlenir. Her kanal 8x8
    bloklara bölünüp DCT uygulanır. Katsayılar kuantizasyon tablosuna
    bölünüp en yakın tam sayıya yuvarlanır. Son olarak zigzag sırasına
    dizilir. Dönüş değeri üç kanal için int16 dizilerinden oluşan bir liste
    ve küçültülmüş karonun kenar uzunluğudur.
    """
    # Karo önce istenen küçük boyuta indirilir. Renk değerleri ondalıklı kalır ki
    # yuvarlama kaynaklı ek hata oluşmasın.
    small = downscale_tile(tile, down)
    s = small.shape[0]
    ycc = rgb_to_ycbcr(small) - 128.0
    if tables is None:
        ql, qc = quant_tables_for_q(q)
    elif len(tables) == 2:
        ql, qc = tables
    else:
        # Kuantizasyon tabloları iki biçimde gelebilir. Tek tablo çifti ya da
        # parlaklık ve iki renk kanalı için üçlü liste kabul edilir.
        ql, qc = tables[0], tables[1]
    tables_ch = (ql, qc, qc)
    out = []
    for ch in range(3):
        blocks = _to_blocks(ycc[..., ch])
        coeff = dct_blocks(blocks)
        qd = coeff / tables_ch[ch][None, :, :]
        # Katsayılar en yakın tam sayıya yuvarlanır. Buradaki küçük kayıp
        # kuantizasyonun bilinçli olarak kabul ettiği kayıptır.
        qz = np.rint(qd).astype(np.int16)
        n = qz.shape[0]
        flat = qz.reshape(n, 64)
        # Katsayılar zigzag sırasına dizilir ve her kanal ayrı bir dizi olarak
        # saklanır.
        out.append(flat[:, ZIGZAG].copy())
    return out, s


def reconstruct_from_fz(fz_channels, s, tables, target=TILE_SIZE):
    """Kuantize katsayılardan RGB karoyu yeniden oluşturur.

    Önce zigzag sırası normal kare düzene çevrilir. Ardından katsayılar
    kuantizasyon tablosuyla çarpılır ve ters DCT uygulanır. Merkezleme
    için eklenen 128 geri konur. Üç kanal birleştirilip RGB'ye çevrilir.
    Gerekirse karo tekrar hedef boyuta büyütülür ve değerler 0 ile 255
    arasına sıkıştırılıp uint8 türüne dönüştürülür. Kuantize katsayılar
    kayıpsız taşındığı için bu çıktı gerçek bit akışından çözülenle aynıdır.
    """
    ycc = np.zeros((s, s, 3), dtype=np.float64)
    for ch in range(3):
        fz = fz_channels[ch]
        n = fz.shape[0]
        flat = np.zeros((n, 64), dtype=np.float64)
        flat[:, ZIGZAG] = fz
        qz = flat.reshape(n, 8, 8)
        deq = qz * tables[ch][None, :, :]
        blocks = idct_blocks(deq)
        plane = _from_blocks(blocks, s) + 128.0
        ycc[..., ch] = plane
    rgb = ycbcr_to_rgb(ycc)
    rgb = upsample_tile(rgb, target)
    return np.clip(np.rint(rgb), 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------
# Sembol üretimi (RLE) ve Huffman
# --------------------------------------------------------------------------
def quantized_to_symbols(fz_channels):
    """Kuantize katsayıları Huffman kodlamasına uygun sembollere çevirir.

    Her blokta ilk katsayı DC bileşenidir ve bloklar arasında komşuluk
    gösterir. Bu yüzden DC değeri doğrudan yazılmaz. Önceki blokla aradaki
    fark saklanır ve her kanalın başında bu fark sıfırdan başlar. Kalan AC
    katsayılarında ardışık sıfırlar sayılır. Sıfır koşusu ile sıfır olmayan
    katsayının bit uzunluğu tek bir sembolde birleştirilir. JPEG'de
    kullanılan bu yaklaşım uzun sıfır dizilerini çok kısa anlatmamızı sağlar.

    Fonksiyon üç ayrı dizi döndürür. Bunlar semboller, ek bit uzunlukları
    ve ek bitlerin değerleridir. Üç dizi de aynı uzunluktadır.
    """
    syms = []
    amp_lens = []
    amp_vals = []

    def emit(sym, alen=0, aval=0):
        # Sembol, ek bit uzunluğu ve ek bit değeri aynı sırada ilerler. Bir
        # sembolün ek biti yoksa bu dizilerde sıfır olarak görünür.
        syms.append(sym)
        amp_lens.append(alen)
        amp_vals.append(aval)

    for fz in fz_channels:
        prev_dc = 0
        for row in fz.tolist():
            dc = row[0]
            diff = dc - prev_dc
            prev_dc = dc
            s = abs(diff).bit_length()
            if s > DC_MAX:
                raise ValueError("DC kategori sınırı aşıldı")
            if s:
                emit(s, s, diff if diff > 0 else diff + (1 << s) - 1)
            else:
                emit(0)
            zeros = 0
            last_nonzero = 0
            for k in range(1, 64):
                a = row[k]
                if a == 0:
                    zeros += 1
                else:
                    last_nonzero = k
                    while zeros >= 16:
                        emit(ZRL)
                        zeros -= 16
                    sz = abs(a).bit_length()
                    if sz > MAX_AC_SIZE:
                        raise ValueError("AC kategori sınırı aşıldı: %d" % sz)
                    emit(AC_BASE + zeros * MAX_AC_SIZE + (sz - 1), sz,
                         a if a > 0 else a + (1 << sz) - 1)
                    zeros = 0
            if last_nonzero < 63:
                # Blok bittiğinde geriye sıfır kaldıysa veya hiç AC katsayısı
                # yoksa blok sonu sembolü yazılır.
                emit(EOB)
    return (np.asarray(syms, dtype=np.uint16),
            np.asarray(amp_lens, dtype=np.uint8),
            np.asarray(amp_vals, dtype=np.uint16))


def build_huffman_lengths(freqs, nsym=NSYM):
    """Sembol frekanslarından kanonik Huffman kod uzunluklarını üretir.

    Huffman ağacı en az kullanılan iki düğümü sürekli birleştirerek kurulur.
    Öncelik kuyruğu bu birleştirmelerin her zaman en küçük frekanslarla
    yapılmasını sağlar. Sık görülen semboller ağacın köküne yakın kalır ve
    kısa kodlar alır. Seyrek görülenler ise uzun kodlarla temsil edilir.

    Her sembole en az bir birim sahte frekans eklenir. Bu sayede o görüntüde
    hiç geçmeyen bir sembol bile tanımsız kalmaz ve tablo her durumda
    eksiksiz çalışır. Fonksiyon her sembolün kod uzunluğunu döndürür.
    """
    heap = []
    counter = 0
    for s in range(nsym):
        f = int(freqs[s]) + 1
        heapq.heappush(heap, (f, counter, s))
        counter += 1
    # Ağaçta yapraklar sembolleri temsil eder. İç düğümler ise iki çocuğunu
    # bir arada tutar. Küçük frekanslı düğümler önce birleştirilir.
    left = {}
    right = {}
    next_id = nsym
    while len(heap) > 1:
        f1, _, a = heapq.heappop(heap)
        f2, _, b = heapq.heappop(heap)
        left[next_id] = a
        right[next_id] = b
        heapq.heappush(heap, (f1 + f2, counter, next_id))
        counter += 1
        next_id += 1
    root = heap[0][2]
    lengths = np.zeros(nsym, dtype=np.int32)
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        if node < nsym:
            lengths[node] = max(1, depth)
        else:
            stack.append((left[node], depth + 1))
            stack.append((right[node], depth + 1))
    return lengths.astype(np.uint8)


def canonical_codes(lengths):
    """Kod uzunluklarından kanonik Huffman kodlarını hesaplar.

    Semboller önce kod uzunluğuna, aynı uzunluktakiler ise sembol numarasına
    göre sıralanır. Kodlar bu sırada birer artırılarak verilir ve uzunluk
    değiştiğinde sola kaydırma yapılır. Böylece kodlar prefix-free kalır.
    Bu yöntemin güzel yanı decoder'ın ağacı tekrar kurmasına gerek olmamasıdır.
    Dosyadaki uzunluklar yeterlidir ve aynı kodlar burada yeniden üretilir.
    """
    n = len(lengths)
    order = sorted(range(n), key=lambda s: (int(lengths[s]), s))
    codes = [0] * n
    code = 0
    prev_len = 0
    for s in order:
        ln = int(lengths[s])
        code <<= (ln - prev_len)
        codes[s] = code
        code += 1
        prev_len = ln
    return codes


def build_decode_table(lengths, codes):
    """Kod uzunluklarını ve değerlerini hızlı bir arama tablosuna çevirir.

    Decoder bit akışını okurken her olası bit dizisi için hangi sembolün
    karşılık geldiğini bilmek zorundadır. Bu yüzden anahtarı uzunluk ve kod
    değeri olan bir sözlük hazırlanır. Fonksiyon bu tabloyu ve en uzun kodun
    kaç bit olduğunu birlikte döndürür.
    """
    table = {}
    max_len = 1
    for s in range(len(lengths)):
        ln = int(lengths[s])
        table[(ln, codes[s])] = s
        if ln > max_len:
            max_len = ln
    return table, max_len


def symbol_bit_counts(syms, amp_lens, lengths):
    """Bir karo ve mod için Huffman ile sabit kodun bit sayılarını hesaplar.

    Huffman tarafında her sembolün kod uzunluğu ve ek bit uzunluğu toplanır.
    Karşılaştırma için aynı sembollerin her biri 8 bit kullanılarak da
    hesaplanır. İki değer arasındaki fark entropi kodlamasının sağladığı
    kazancı gösterir. Ek bitler her iki yöntemde de aynı olduğu için bu
    karşılaştırma yalnızca sembol kodlarını kapsar.
    """
    lentab = np.asarray(lengths, dtype=np.int64)
    huff_bits = int(lentab[np.asarray(syms, dtype=np.int64)].sum()) + int(np.asarray(amp_lens, dtype=np.int64).sum())
    amp_bits = int(np.asarray(amp_lens, dtype=np.int64).sum())
    n_syms = int(len(syms))
    fixed_bits = n_syms * 8 + amp_bits
    return huff_bits, fixed_bits, n_syms, amp_bits


def encode_symbol_stream(syms, amp_lens, amp_vals, lengths, codes):
    """Sembolleri bayt sınırına hizalanmış Huffman bit akışına yazar.

    Bitler bir tamsayı tamponunda biriktirilir. Tampon sekiz bite ulaştıkça
    oluşan bayt çıktıya eklenir. Kodun ardından varsa ek bitler de aynı
    biçimde yazılır. İşlem sonunda açıkta kalan bitler varsa son bayt
    sıfırlarla doldurulur. Böylece her karo tam bayt sayısında yer kaplar
    ve karo boyutları bütçe hesabında kesin olarak toplanabilir.
    """
    out = bytearray()
    acc = 0
    nbits = 0
    for sym, alen, aval in zip(syms.tolist(), amp_lens.tolist(), amp_vals.tolist()):
        ln = int(lengths[sym])
        acc = (acc << ln) | codes[sym]
        nbits += ln
        while nbits >= 8:
            nbits -= 8
            out.append((acc >> nbits) & 0xFF)
        if alen:
            acc = (acc << alen) | int(aval)
            nbits += alen
            while nbits >= 8:
                nbits -= 8
                out.append((acc >> nbits) & 0xFF)
        # Tamponda yalnızca henüz yazılmamış bitler kalmalıdır. Bu temizlik
        # sayının gereksiz yere büyümesini engeller.
        if nbits:
            acc &= (1 << nbits) - 1
        else:
            acc = 0
    if nbits:
        out.append((acc << (8 - nbits)) & 0xFF)
    return bytes(out)


def _decode_symbol(data, bitpos, dec_table, lengths_present, max_len):
    """Bit akışından tek bir Huffman sembolü okur.

    Bitler soldan sağa tek tek toplanır ve her adımda geçerli bir kod oluşup
    oluşmadığına bakılır. Oluşan kod arama tablosunda bulunduğunda sembol
    döndürülür ve okuma konumu güncellenir. Akış beklenmedik biçimde biter
    ya da geçersiz bir kod oluşursa hata yükseltilir.
    """
    code = 0
    for ln in range(1, max_len + 1):
        if bitpos >= len(data) * 8:
            raise ValueError("Bit akışı beklenmedik şekilde bitti")
        byte = data[bitpos >> 3]
        bit = (byte >> (7 - (bitpos & 7))) & 1
        bitpos += 1
        code = (code << 1) | bit
        if ln in lengths_present:
            sym = dec_table.get((ln, code))
            if sym is not None:
                return sym, bitpos
    raise ValueError("Geçersiz Huffman kodu")


def _read_bits(data, bitpos, n):
    """Bit akışından istenen sayıda ham bit okur.

    Ek bitler doğrudan katsayı değerinin bir parçası olduğu için burada
    arama tablosuna bakılmaz. Fonksiyon okunan bitlerden oluşan tamsayıyı
    ve bit akışındaki yeni konumu birlikte döndürür.
    """
    val = 0
    for _ in range(n):
        if bitpos >= len(data) * 8:
            raise ValueError("Bit akışı beklenmedik şekilde bitti")
        byte = data[bitpos >> 3]
        val = (val << 1) | ((byte >> (7 - (bitpos & 7))) & 1)
        bitpos += 1
    return val, bitpos


def _sign_extend(val, size):
    # JPEG negatif katsayıları ikiye tümleyen biçiminde saklamaz. Bunun yerine
    # aynı bit uzunluğundaki pozitif aralığın üst yarısını negatif değerlere
    # ayırır. Bu yardımcı fonksiyon okunan ham bitleri bu düzenden gerçek
    # işaretli değere çevirir. Böylece negatif katsayılar da küçük sayılarla
    # temsil edilebilir.
    if val < (1 << (size - 1)):
        return val - (1 << size) + 1
    return val


def decode_tile_from_stream(data, offset, down, tables, dec_table, lengths_present, max_len, target=TILE_SIZE,
                            return_coeffs=False):
    """Bayt sınırına hizalanmış bir karo akışını çözer.

    Her renk kanalı için DC farkları geri toplanır ve AC katsayıları sıfır
    koşularına göre yerlerine yazılır. Bu işlem sonunda kuantize katsayılar
    elde edilir. Ardından karo RGB biçimine yeniden kurulur. Fonksiyon
    çözülmüş karoyu ve bir sonraki karonun başladığı bayt konumunu döndürür.
    İstenirse ara katsayılar da çağırana geri verilir.
    """
    s = target // down
    nb = (s // 8) * (s // 8)
    bitpos = offset * 8
    fz_channels = []
    for ch in range(3):
        prev_dc = 0
        rows = np.zeros((nb, 64), dtype=np.int16)
        for b in range(nb):
            sym, bitpos = _decode_symbol(data, bitpos, dec_table, lengths_present, max_len)
            if sym > DC_MAX:
                raise ValueError("DC sembolü beklenmiyordu")
            size = sym
            if size:
                bits, bitpos = _read_bits(data, bitpos, size)
                diff = _sign_extend(bits, size)
            else:
                diff = 0
            prev_dc += diff
            row = rows[b]
            row[0] = prev_dc
            pos = 1
            while pos < 64:
                sym, bitpos = _decode_symbol(data, bitpos, dec_table, lengths_present, max_len)
                if sym == EOB:
                    break
                if sym == ZRL:
                    pos += 16
                    if pos > 64:
                        raise ValueError("ZRL blok sonunu aştı")
                    continue
                idx = sym - AC_BASE
                run = idx // MAX_AC_SIZE
                size = (idx % MAX_AC_SIZE) + 1
                pos += run
                if pos >= 64:
                    raise ValueError("AC koşusu blok sonunu aştı")
                bits, bitpos = _read_bits(data, bitpos, size)
                row[pos] = _sign_extend(bits, size)
                pos += 1
        fz_channels.append(rows)
    new_offset = (bitpos + 7) // 8
    tile = reconstruct_from_fz(fz_channels, s, tables, target)
    if return_coeffs:
        return tile, new_offset, fz_channels
    return tile, new_offset


def encode_tile_payload(tile, down, q, lengths, codes, tables=None):
    """Tek bir karoyu kodlayıp bayt sınırına hizalanmış veri üretir.

    Karonun önce kuantize katsayıları çıkarılır, sonra bu katsayılar
    sembollere dönüştürülür ve Huffman kodlarıyla bit akışına yazılır.
    Fonksiyon oluşan bayt dizisini ve hesaplama sırasında elde edilen ara
    değerleri döndürür. Bu ara değerler RD tablosunu kurarken tekrar
    kullanıldığı için ikinci kez hesaplanmaz.
    """
    tt = tables if tables is not None else quant_tables_for_q(q)
    fz, s = quantize_tile(tile, down, q, tt)
    syms, al, av = quantized_to_symbols(fz)
    payload = encode_symbol_stream(syms, al, av, lengths, codes)
    return payload, (syms, al, av, fz, s)


# --------------------------------------------------------------------------
# .yhnp kapsayıcısı
# --------------------------------------------------------------------------
MAGIC = b"YHNP"
_FIXED_HDR = struct.Struct("<4sBHHBBBB")  # Dosya imzası, sürüm, boyut, karo ve ızgara bilgisi


def yhnp_header_size(n_tiles, n_modes):
    return _FIXED_HDR.size + 2 * n_modes + NSYM + 2 * n_tiles


def build_yhnp(padded_rgb, width, height, tile_size, rows, cols, mode_specs, selection,
              lengths, codes, tile_encoder=None):
    """Gerçek .yhnp dosyasının baytlarını üretir.

    Dosyanın başında sabit bir başlık bulunur. Bu başlıkta görüntü boyutu,
    karo ızgarası, mod listesi, Huffman kod uzunlukları ve her karonun
    seçilen modu yer alır. Başlığın arkasına karoların sıkıştırılmış
    verileri eklenir. mode_specs listesi her modun küçültme çarpanını ve
    kalite değerini taşır. selection ise her karo için hangi modun
    seçildiğini gösterir. tile_encoder verilirse karoların verisi bu
    fonksiyondan alınır. Böylece daha önce hesaplanan semboller yeniden
    kullanılabilir ve kodlama hızlanır.
    """
    n_tiles = rows * cols
    n_modes = len(mode_specs)
    hdr = _FIXED_HDR.pack(MAGIC, 1, int(width), int(height), int(tile_size), int(cols), int(rows), n_modes)
    hdr += b"".join(struct.pack("<BB", int(d), int(q)) for d, q in mode_specs)
    hdr += bytes(int(x) for x in lengths)
    hdr += b"".join(struct.pack("<H", int(m)) for m in selection)
    payloads = []
    for idx in range(n_tiles):
        r, c = divmod(idx, cols)
        tile = padded_rgb[r * tile_size:(r + 1) * tile_size, c * tile_size:(c + 1) * tile_size]
        m = int(selection[idx])
        payloads.append(tile_encoder(tile, m))
    return hdr + b"".join(payloads), len(hdr), payloads


def parse_yhnp(data, return_payloads=False):
    """Kendi ürettiğimiz .yhnp dosyasını baştan sona çözer.

    Önce sabit başlık okunur ve dosyanın gerçekten bu biçime ait olduğu
    doğrulanır. Ardından mod listesi, Huffman uzunlukları ve karo seçimleri
    okunur. Huffman kodları yalnızca uzunluklardan yeniden hesaplanır. Her
    karo seçilen moda göre çözülür ve büyük görüntü ızgarasındaki yerine
    yazılır. Sonunda tamamlanmış görüntü kırpılarak istenen boyuta getirilir.
    Fonksiyon görüntüyü ve çözme işlemine ait başlık bilgilerini döndürür.
    """
    if len(data) < _FIXED_HDR.size:
        raise ValueError("Dosya çok kısa")
    magic, ver, width, height, tile_size, cols, rows, n_modes = _FIXED_HDR.unpack_from(data, 0)
    if magic != MAGIC or ver != 1:
        raise ValueError("Geçersiz .yhnp başlığı")
    pos = _FIXED_HDR.size
    mode_specs = []
    for _ in range(n_modes):
        d, q = struct.unpack_from("<BB", data, pos)
        pos += 2
        mode_specs.append((int(d), int(q)))
    lengths = np.frombuffer(data, dtype=np.uint8, count=NSYM, offset=pos).astype(np.int32)
    pos += NSYM
    n_tiles = rows * cols
    selection = list(struct.unpack_from("<%dH" % n_tiles, data, pos))
    pos += 2 * n_tiles
    header_bytes = pos
    codes = canonical_codes(lengths)
    dec_table, max_len = build_decode_table(lengths, codes)
    lengths_present = set(int(x) for x in np.unique(lengths))
    # Her modun kuantizasyon tablosu bir kez hazırlanır. Aynı mod birden çok
    # karoda kullanıldığı için bu tabloları tekrar tekrar hesaplamaya gerek yoktur.
    mode_tables = {}
    for mi, (d, q) in enumerate(mode_specs):
        if (d, q) not in mode_tables:
            ql, qc = quant_tables_for_q(q)
            mode_tables[(d, q)] = (ql, qc, qc)
    padded_h, padded_w = rows * tile_size, cols * tile_size
    out = np.zeros((padded_h, padded_w, 3), dtype=np.uint8)
    payload_sizes = []
    for idx in range(n_tiles):
        r, c = divmod(idx, cols)
        d, q = mode_specs[selection[idx]]
        start = pos
        tile, pos = decode_tile_from_stream(
            data, pos, d, mode_tables[(d, q)], dec_table, lengths_present, max_len, tile_size)
        out[r * tile_size:(r + 1) * tile_size, c * tile_size:(c + 1) * tile_size] = tile
        payload_sizes.append(pos - start)
    image = out[:height, :width].copy()
    info = {
        "width": width, "height": height, "tile_size": tile_size,
        "cols": cols, "rows": rows, "mode_specs": mode_specs,
        "selection": selection, "huff_lengths": lengths, "header_bytes": header_bytes,
        "payload_sizes": payload_sizes, "padded_rgb": out if return_payloads else None,
    }
    return image, info
