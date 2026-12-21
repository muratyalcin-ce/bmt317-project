"""Bit bütçesi tahsisçileri — aynı alt problem için 4 yöntem.

Girdi sözleşmesi (hepsi aynı):
    costs : (T, M) int   — karo i'nin mod m'yi kodlamak için gereken PAYLOAD baytı
    dists : (T, M) float — karo i'nin mod m'deki AĞIRLIKLI bozulması D_i(m) = w_i * SSE_i(m)
    budget: int          — payload için kullanılabilir bayt (başlık düşülmüş)

Dönüş: seçilen mod indeksleri (T,) ve gerçekleşen toplam maliyet/bozulma.

Yöntemler:
  1) uniform_bs      : tüm karolara aynı mod; uygun en yüksek mod binary search ile.
                       Arama yaklaşımı, T * log L (mod sırası toplam maliyete göre artan).
  2) greedy          : en düşük moddan başla, max-heap ile "bit başına kazanç"
                       oranı en yüksek yükseltmeyi yap. Açgözlü yaklaşım, O(T L log T).
  3) lagrangian      : her karo için alt dışbükey zarf + Lagrange çarpanı lambda.
                       RDO yaklaşımı, ~O(T L K), K = lambda denemesi (~55).
  4) dp_reference    : çoktan seçmeli knapsack DP (referans optimal).
                       Dinamik programlama, O(T * B_units * L), pseudo-polynomial.
"""
import heapq
import math
import time
import numpy as np

INF = 1e300


def adaptive_dp_unit(payload_budget, max_units=220000):
    """Gerçek görsel DP'si için birim boyutu.

    Varsayılan üst sınır 220.000 durumdur: ~220 KB'a kadar payload bütçesinde
    birim 1 bayt kalır, yani DP gerçek bayt bütçesi üzerinde tam optimal
    çalışır. Daha büyük bütçelerde birim yükselir; böylece bellek ve süre
    sınırlı kalır. Sentetik ölçeklenebilirlik deneyi birimi açıkça 64 B verir.
    """
    return max(1, int(math.ceil(max(1, payload_budget) / float(max_units))))


# --------------------------------------------------------------------------
# 1) Uniform + Binary Search
# --------------------------------------------------------------------------
def uniform_bs(costs, dists, budget):
    costs = np.asarray(costs)
    dists = np.asarray(dists, dtype=np.float64)
    T, M = costs.shape
    # Mod sütunlarının toplam maliyeti artan sırada olmalı (sözleşme).
    # Binary search: her probe O(T), toplam O(T log M).
    lo, hi, best = 0, M - 1, -1
    probes = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        probes += 1
        total = int(costs[:, mid].sum())
        if total <= budget:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    exceeded = best < 0
    if exceeded:
        best = 0  # en düşük mod; bütçe yetersiz (çağıran uyarı bayrağını gösterir)
    sel = np.full(T, best, dtype=np.int64)
    total_cost = int(costs[:, best].sum())
    total_dist = float(dists[:, best].sum())
    return {
        "sel": sel, "total_cost": total_cost, "total_dist": total_dist,
        "exceeded": exceeded, "probes": probes, "mode": int(best),
    }


# --------------------------------------------------------------------------
# 2) Greedy artımlı tahsis (max-heap)
# --------------------------------------------------------------------------
def _build_tile_chains(costs, dists):
    """Her karo için maliyeti artan, bozulması kesin azalan aday zinciri."""
    T, M = costs.shape
    chains = []
    for t in range(T):
        order = sorted(range(M), key=lambda m: (int(costs[t, m]), float(dists[t, m]), m))
        chain = []
        last_r = None
        last_d = None
        for m in order:
            r = int(costs[t, m])
            d = float(dists[t, m])
            if last_r is None:
                chain.append(m)
                last_r, last_d = r, d
            elif r > last_r and d < last_d:
                chain.append(m)
                last_r, last_d = r, d
            # aynı maliyet ya da daha kötü bozulma: domine, zincire girmez
        chains.append(chain)
    return chains


def greedy(costs, dists, budget, record_steps=True):
    costs = np.asarray(costs)
    dists = np.asarray(dists, dtype=np.float64)
    T, M = costs.shape
    chains = _build_tile_chains(costs, dists)
    sel = np.array([ch[0] for ch in chains], dtype=np.int64)
    level = np.zeros(T, dtype=np.int64)
    total_cost = int(sum(int(costs[t, sel[t]]) for t in range(T)))
    total_dist = float(sum(float(dists[t, sel[t]]) for t in range(T)))
    base_dist = total_dist
    exceeded = total_cost > budget
    heap = []
    counter = 0
    if not exceeded:
        for t in range(T):
            ch = chains[t]
            if len(ch) > 1:
                r0, d0 = int(costs[t, ch[0]]), float(dists[t, ch[0]])
                r1, d1 = int(costs[t, ch[1]]), float(dists[t, ch[1]])
                ratio = (d0 - d1) / max(1, (r1 - r0))
                heapq.heappush(heap, (-ratio, t, counter))
                counter += 1
    steps = []
    while heap:
        neg_ratio, t, _ = heapq.heappop(heap)
        ch = chains[t]
        lv = int(level[t])
        if lv + 1 >= len(ch):
            continue
        cur, nxt = ch[lv], ch[lv + 1]
        delta = int(costs[t, nxt]) - int(costs[t, cur])
        gain = float(dists[t, cur]) - float(dists[t, nxt])
        if delta <= 0 or gain <= 0:
            continue
        if total_cost + delta > budget:
            # Oranı en yüksek yükseltme bütçeye sığmıyor: açgözlü durur.
            break
        sel[t] = nxt
        level[t] = lv + 1
        total_cost += delta
        total_dist -= gain
        if record_steps:
            steps.append({
                "tile": int(t), "from_mode": int(cur), "to_mode": int(nxt),
                "delta_bytes": int(delta), "gain": float(gain),
                "ratio": float(-neg_ratio), "cum_bytes": int(total_cost),
                "cum_gain": float(base_dist - total_dist),
            })
        if lv + 2 < len(ch):
            nxt2 = ch[lv + 2]
            d2 = int(costs[t, nxt2]) - int(costs[t, nxt])
            if d2 > 0:
                g2 = float(dists[t, nxt]) - float(dists[t, nxt2])
                if g2 > 0:
                    heapq.heappush(heap, (-(g2 / d2), t, counter))
                    counter += 1
    return {
        "sel": sel, "total_cost": total_cost, "total_dist": total_dist,
        "exceeded": exceeded, "steps": steps, "upgrades": len(steps),
    }


# --------------------------------------------------------------------------
# 3) Lagrangian RDO (alt dışbükey zarf + lambda binary search)
# --------------------------------------------------------------------------
def lower_convex_hull(costs_row, dists_row):
    """Bir karonun (R, D) noktalarından alt dışbükey zarf.

    Dönüş: (zarf üzerindeki mod indeksleri, R listesi, D listesi)
    Mantık: artan R'de D kesin azalan (domine olmayan) noktaları seç;
    ardından eğimlerin kesin arttığı alt dışbükey zinciri stack ile kur.
    """
    m = len(costs_row)
    order = sorted(range(m), key=lambda k: (int(costs_row[k]), float(dists_row[k]), k))
    pts = []
    best_d = None
    for k in order:
        r = int(costs_row[k])
        d = float(dists_row[k])
        if pts and r == pts[-1][1]:
            # aynı R: daha düşük D'li olanı tut (sıralama gereği ilk en iyisi)
            continue
        if best_d is None or d < best_d - 1e-12:
            pts.append((k, r, d))
            best_d = d
    hull = []
    for p in pts:
        while len(hull) >= 2:
            _, r1, d1 = hull[-2]
            _, r2, d2 = hull[-1]
            _, r3, d3 = p
            # eğim(1,2) >= eğim(2,3) ise orta nokta dışbükey zarfın üstünde kalır
            if (d2 - d1) * (r3 - r2) >= (d3 - d2) * (r2 - r1):
                hull.pop()
            else:
                break
        hull.append(p)
    modes = [p[0] for p in hull]
    rs = [p[1] for p in hull]
    ds = [p[2] for p in hull]
    return modes, rs, ds


def build_hulls(costs, dists):
    T = costs.shape[0]
    hulls = []
    for t in range(T):
        hulls.append(lower_convex_hull(costs[t], dists[t]))
    return hulls


def lagrangian(costs, dists, budget, max_iter=55, return_hulls=False, hull_cache=None):
    costs = np.asarray(costs)
    dists = np.asarray(dists, dtype=np.float64)
    T, M = costs.shape
    hulls = hull_cache if hull_cache is not None else build_hulls(costs, dists)
    max_k = max(len(h[0]) for h in hulls) if T else 1
    h_cost = np.full((T, max_k), INF, dtype=np.float64)
    h_dist = np.full((T, max_k), INF, dtype=np.float64)
    h_mode = np.full((T, max_k), -1, dtype=np.int64)
    h_len = np.zeros(T, dtype=np.int64)
    rows = np.arange(T)
    for t, (modes, rs, ds) in enumerate(hulls):
        k = len(modes)
        h_len[t] = k
        h_mode[t, :k] = modes
        h_cost[t, :k] = rs
        h_dist[t, :k] = ds
    # En düşük maliyetli zarf noktası (lambda -> sonsuz)
    base_idx = np.zeros(T, dtype=np.int64)
    base_cost = int(h_cost[rows, base_idx].sum())
    if base_cost > budget:
        sel = h_mode[rows, base_idx].copy()
        return {
            "sel": sel, "total_cost": base_cost,
            "total_dist": float(h_dist[rows, base_idx].sum()),
            "exceeded": True, "lam": None, "iterations": 0,
            "hulls": hulls if return_hulls else None,
        }
    evals = 0

    def evaluate(lam):
        nonlocal evals
        evals += 1
        obj = h_dist + lam * h_cost
        idx = np.argmin(obj, axis=1)  # eşitlikte daha düşük maliyetli (önceki) seçilir
        c = int(h_cost[rows, idx].sum())
        d = float(h_dist[rows, idx].sum())
        return idx, c, d

    idx0, c0, d0 = evaluate(0.0)
    if c0 <= budget:
        # Tüm bütçe en yüksek kaliteye yetiyor: lambda = 0
        lam = 0.0
        cur_idx, total_cost, total_dist = idx0, c0, d0
        iterations = 0
    else:
        lo_l, hi_l = 0.0, 1.0
        _, chi, _ = evaluate(hi_l)
        guard = 0
        while chi > budget and guard < 80:
            hi_l *= 4.0
            _, chi, _ = evaluate(hi_l)
            guard += 1
        iterations = 0
        for _ in range(max_iter):
            mid = 0.5 * (lo_l + hi_l)
            _, cm, _ = evaluate(mid)
            iterations += 1
            if cm <= budget:
                hi_l = mid
            else:
                lo_l = mid
            if hi_l - lo_l <= 1e-12 * max(1.0, hi_l):
                break
        lam = hi_l
        cur_idx, total_cost, total_dist = evaluate(lam)
    sel = h_mode[rows, cur_idx].copy()
    # Kalan bütçe için zarf üzerindeki sonraki noktalarla küçük greedy tamamlama
    completion = 0
    if total_cost < budget:
        heap = []
        counter = 0
        for t in range(T):
            k = int(cur_idx[t])
            if k + 1 < int(h_len[t]):
                dc = h_cost[t, k + 1] - h_cost[t, k]
                dg = h_dist[t, k] - h_dist[t, k + 1]
                if dc > 0 and dg > 0:
                    heapq.heappush(heap, (-(dg / dc), t, counter))
                    counter += 1
        while heap:
            neg_ratio, t, _ = heapq.heappop(heap)
            k = int(cur_idx[t])
            if k + 1 >= int(h_len[t]):
                continue
            dc = int(h_cost[t, k + 1] - h_cost[t, k])
            dg = float(h_dist[t, k] - h_dist[t, k + 1])
            if dc <= 0 or dg <= 0:
                continue
            if total_cost + dc > budget:
                break
            cur_idx[t] = k + 1
            sel[t] = int(h_mode[t, k + 1])
            total_cost += dc
            total_dist -= dg
            completion += 1
            if k + 2 < int(h_len[t]):
                dc2 = h_cost[t, k + 2] - h_cost[t, k + 1]
                dg2 = h_dist[t, k + 1] - h_dist[t, k + 2]
                if dc2 > 0 and dg2 > 0:
                    heapq.heappush(heap, (-(dg2 / dc2), t, counter))
                    counter += 1
    return {
        "sel": sel, "total_cost": int(total_cost), "total_dist": float(total_dist),
        "exceeded": False, "lam": float(lam), "iterations": int(iterations),
        "evals": int(evals), "completion_steps": int(completion),
        "hulls": hulls if return_hulls else None,
    }


# --------------------------------------------------------------------------
# 4) Referans: Multiple-Choice Knapsack DP (pseudo-polynomial)
# --------------------------------------------------------------------------
def dp_reference(costs, dists, budget, unit=64, time_limit=None, memory_limit_mb=200):
    """Çoktan seçmeli knapsack DP.

    Maliyetler yukarı yuvarlanır: c_u = ceil(c / unit). Bütçe birimi B_u =
    floor(budget / unit). Böylece seçilen çözümün GERÇEK bayt toplamı her
    zaman bütçeyi aşmaz (muhafazakâr yuvarlama).
    """
    t0 = time.perf_counter()
    costs = np.asarray(costs)
    dists = np.asarray(dists, dtype=np.float64)
    T, M = costs.shape
    unit = max(1, int(unit))
    B_u = int(budget // unit)
    c_u = np.maximum(1, np.ceil(costs / float(unit)).astype(np.int64))
    min_units = int(c_u.min(axis=1).sum())
    estimated_choice_bytes = T * (B_u + 1)
    projected_ops = int(T) * int(B_u + 1) * int(M)
    base = {
        "unit_bytes": unit, "budget_units": B_u, "projected_ops": projected_ops,
        "choice_bytes": int(estimated_choice_bytes),
    }
    if B_u < 0 or min_units > B_u:
        sel = np.argmin(costs, axis=1).astype(np.int64)
        base.update({
            "sel": sel, "total_cost": int(costs[np.arange(T), sel].sum()),
            "total_dist": float(dists[np.arange(T), sel].sum()),
            "exceeded": True, "status": "infeasible", "time_ms": (time.perf_counter() - t0) * 1000.0,
        })
        return base
    if estimated_choice_bytes > memory_limit_mb * 1024 * 1024:
        base.update({
            "sel": None, "total_cost": None, "total_dist": None, "exceeded": False,
            "status": "skipped_memory", "time_ms": 0.0,
            "note": "Geri izleme tablosu bellek sınırını aşıyor (%d MB)" % memory_limit_mb,
        })
        return base
    dp = np.full(B_u + 1, INF, dtype=np.float64)
    dp[0] = 0.0
    choice = np.zeros((T, B_u + 1), dtype=np.uint8)
    status = "ok"
    for t in range(T):
        if time_limit is not None and (t & 15) == 0 and t > 0:
            if time.perf_counter() - t0 > time_limit:
                status = "timeout"
                break
        new_dp = np.full(B_u + 1, INF, dtype=np.float64)
        new_choice = np.zeros(B_u + 1, dtype=np.uint8)
        for m in range(M):
            cu = int(c_u[t, m])
            if cu > B_u:
                continue
            cand = dp[:B_u + 1 - cu] + float(dists[t, m])
            target = new_dp[cu:]
            better = cand < target
            if np.any(better):
                idxs = np.nonzero(better)[0] + cu
                new_dp[idxs] = cand[better]
                new_choice[idxs] = m
        dp = new_dp
        choice[t] = new_choice
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if status != "ok":
        base.update({
            "sel": None, "total_cost": None, "total_dist": None, "exceeded": False,
            "status": status, "time_ms": float(elapsed_ms),
            "note": "Süre sınırı aşıldı (%s sn)" % time_limit,
        })
        return base
    b_best = int(np.argmin(dp))
    if not np.isfinite(dp[b_best]):
        base.update({
            "sel": None, "total_cost": None, "total_dist": None, "exceeded": True,
            "status": "infeasible", "time_ms": float(elapsed_ms),
        })
        return base
    sel = np.zeros(T, dtype=np.int64)
    b = b_best
    for t in range(T - 1, -1, -1):
        m = int(choice[t, b])
        sel[t] = m
        b -= int(c_u[t, m])
    total_cost = int(costs[np.arange(T), sel].sum())
    total_dist = float(dists[np.arange(T), sel].sum())
    base.update({
        "sel": sel, "total_cost": total_cost, "total_dist": total_dist,
        "exceeded": total_cost > budget, "status": "ok",
        "time_ms": float(elapsed_ms), "units_used": int(b_best),
        "memory_mb": float(estimated_choice_bytes / (1024.0 * 1024.0)),
    })
    return base
