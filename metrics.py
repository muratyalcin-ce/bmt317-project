"""Metrikler: PSNR, SSIM (gri, 11x11 Gauss) ve ağırlıklı PSNR (WPSNR).

Tüm metrikler kendi kodumuzla, numpy dizi işlemleriyle hesaplanır.
- PSNR: RGB üzerinden standart tanım.
- SSIM: gri seviye, 11x11 Gauss penceresi (sigma=1.5) — Wang et al. 2004.
- WPSNR: karo önem ağırlıklarıyla ağırlıklandırılmış MSE'den PSNR.
  "Önemli bölgelerde kalite" iddiasını ölçmek için ek metrik.
"""
import numpy as np

MAX_VAL = 255.0


def _safe_psnr(mse):
    # mse=0 ise sonsuz PSNR olur; JSON için 100 dB ile sınırlıyoruz.
    if mse <= 1e-12:
        return 100.0
    return float(10.0 * np.log10((MAX_VAL ** 2) / mse))


def psnr(orig, recon):
    """RGB görüntüler arasında PSNR (dB)."""
    a = np.asarray(orig, dtype=np.float64)
    b = np.asarray(recon, dtype=np.float64)
    mse = float(np.mean((a - b) ** 2))
    return _safe_psnr(mse)


def _gauss_kernel(size=11, sigma=1.5):
    ax = np.arange(size, dtype=np.float64) - (size - 1) / 2.0
    k = np.exp(-(ax ** 2) / (2.0 * sigma ** 2))
    return k / k.sum()


def _sep_gauss(img, k):
    """Ayrılabilir Gauss filtresi; kenarlar 'edge' ile uzatılır (kendi kodumuz)."""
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
    """Gri seviyede ortalama SSIM (11x11 Gauss, sigma=1.5)."""
    a = np.asarray(orig, dtype=np.float64)
    b = np.asarray(recon, dtype=np.float64)
    # Rec.601 luma; gri seviye SSIM standart yaklaşımı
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
    """Karo SSE'leri ve önem ağırlıklarından WPSNR.

    D_i = w_i * SSE_i (ağırlıklı bozulma). Ağırlıklı MSE:
        sum(w_i * SSE_i) / sum(w_i * A_i),  A_i = 3 * tile_size^2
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
    """Kodlanmış (padded) görüntülerden gerçek WPSNR hesabı."""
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
