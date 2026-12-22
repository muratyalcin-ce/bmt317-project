"""Tahsis yöntemlerinin doğruluğunu sınayan testler.

Bu testler her yöntemin bütçe sınırını aştığında ya da altında kaldığında
nasıl davrandığını kontrol eder. Greedy adımlarının maliyet hesabıyla
tutarlı olması, dışbükey zarfın gerçekten dışbükey olması ve DP'nin küçük
problemlerde brute-force çözümüyle aynı sonucu vermesi sınanır. Testleri
çalıştırmak için python3 tests/test_allocators.py komutunu kullanabilirsiniz.
"""
import itertools
import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from allocators import (
    uniform_bs, greedy, lagrangian, dp_reference, lower_convex_hull,
    build_hulls, adaptive_dp_unit,
)


def make_problem(T=30, M=8, seed=5, budget_factor=1.5):
    rng = np.random.default_rng(seed)
    costs = np.zeros((T, M), dtype=np.int64)
    dists = np.zeros((T, M), dtype=np.float64)
    for t in range(T):
        base = int(rng.integers(300, 900))
        inc = rng.integers(80, 400, size=M - 1)
        costs[t, 0] = base
        # Mod maliyetleri kesin olarak artmalı ki aday sıralaması anlamlı olsun.
        costs[t, 1:] = base + np.cumsum(inc)
        # Bozulma azalırken her adımda aynı oranda azalmaz. Bu durum dışbükey olmayan
        # bir eğri oluşturur ve Greedy yöntemini zorlar.
        drops = rng.uniform(10, 100, size=M)
        if t % 2 == 0:
            drops[: M // 2] *= 0.25
        d = 5000.0 - np.cumsum(drops)
        dists[t] = np.maximum(d, 1.0) * rng.uniform(0.5, 1.5)
        dists[t] = np.minimum.accumulate(dists[t])
    budget = int(costs[:, 0].sum() * budget_factor)
    return costs, dists, budget


def test_uniform_bs():
    costs, dists, _ = make_problem()
    total0 = int(costs[:, 0].sum())
    budget = total0 + 5000
    r = uniform_bs(costs, dists, budget)
    # Bütün karolar için toplam maliyeti bütçeyi aşmayan en yüksek mod beklenir.
    expected = max(m for m in range(costs.shape[1]) if int(costs[:, m].sum()) <= budget)
    assert r["mode"] == expected
    assert r["total_cost"] == int(costs[:, expected].sum())
    assert np.all(r["sel"] == expected)
    assert not r["exceeded"]
    assert r["probes"] <= int(np.ceil(np.log2(costs.shape[1]))) + 1
    # Bütçe en düşük moda bile yetmiyorsa yöntem bunu exceeded bayrağıyla bildirmelidir.
    r2 = uniform_bs(costs, dists, 10)
    assert r2["exceeded"] and r2["mode"] == 0
    print("[PASS] uniform_bs: doğru mod, %d probe, exceeded bayrağı" % r["probes"])


def test_greedy():
    costs, dists, budget = make_problem()
    r = greedy(costs, dists, budget)
    T = costs.shape[0]
    idx = np.arange(T)
    assert not r["exceeded"]
    assert r["total_cost"] == int(costs[idx, r["sel"]].sum())
    assert r["total_cost"] <= budget
    assert abs(r["total_dist"] - float(dists[idx, r["sel"]].sum())) < 1e-6
    # Animasyon için tutulan adım kayıtları maliyet ve bütçe açısından tutarlı olmalıdır.
    if r["steps"]:
        prev = int(costs[:, 0].sum())
        for st in r["steps"]:
            assert st["cum_bytes"] <= budget
            assert st["cum_bytes"] >= prev
            assert st["ratio"] > 0 and st["delta_bytes"] > 0 and st["gain"] > 0
            prev = st["cum_bytes"]
        assert r["steps"][-1]["cum_bytes"] == r["total_cost"]
    # Başlangıç maliyeti bütçeyi aşıyorsa hiç yükseltme yapılmamalıdır.
    r2 = greedy(costs, dists, int(costs[:, 0].sum()) - 1)
    assert r2["exceeded"] and len(r2["steps"]) == 0
    # Bütçe çok bolsa her karo en iyi kaliteyi veren son moda ulaşmalıdır.
    r3 = greedy(costs, dists, int(costs[:, -1].sum()) * 2)
    assert np.all(r3["sel"] == costs.shape[1] - 1)
    print("[PASS] greedy: bütçe uyumu, %d yükseltme adımı, tutarlı animasyon" % len(r["steps"]))


def test_hull_and_lagrangian():
    costs, dists, budget = make_problem()
    # Alt dışbükey zarfta ardışık parçaların eğimleri kesin olarak artmalıdır.
    for t in range(costs.shape[0]):
        modes, rs, ds = lower_convex_hull(costs[t], dists[t])
        assert len(modes) >= 1
        slopes = [(ds[i + 1] - ds[i]) / (rs[i + 1] - rs[i]) for i in range(len(rs) - 1)]
        for i in range(len(slopes) - 1):
            assert slopes[i] < slopes[i + 1] + 1e-12
        assert all(rs[i] < rs[i + 1] for i in range(len(rs) - 1))
        assert all(ds[i] > ds[i + 1] - 1e-12 for i in range(len(ds) - 1))
    r = lagrangian(costs, dists, budget, return_hulls=True)
    T = costs.shape[0]
    idx = np.arange(T)
    assert not r["exceeded"]
    assert r["total_cost"] <= budget
    assert r["total_cost"] == int(costs[idx, r["sel"]].sum())
    assert abs(r["total_dist"] - float(dists[idx, r["sel"]].sum())) < 1e-6
    assert r["lam"] is not None and r["lam"] >= 0
    # Bütçe bütün en iyi modlara yetiyorsa lambda sıfır olmalı ve her karo en iyi modu almalıdır.
    r_big = lagrangian(costs, dists, int(costs[:, -1].sum()) * 2)
    assert r_big["lam"] == 0.0 and not r_big["exceeded"]
    # Lambda büyüdükçe toplam maliyet azalmalıdır. Burada kaba bir üst ve alt sınır karşılaştırması yapıyoruz.
    r_hi = lagrangian(costs, dists, int(costs[:, 0].sum()))
    assert r_hi["total_cost"] <= r_big["total_cost"]
    assert r_hi["total_cost"] <= budget
    print("[PASS] lagrangian: dışbükey zarf, lambda=%.4g, iter=%d, completion=%d" %
          (r["lam"], r["iterations"], r["completion_steps"]))


def test_dp_vs_bruteforce():
    rng = np.random.default_rng(9)
    T, M = 5, 4
    costs = np.sort(rng.integers(1, 12, size=(T, M)), axis=1)
    dists = rng.uniform(1, 10, size=(T, M))
    budget = int(costs.min(axis=1).sum()) + 6
    r = dp_reference(costs, dists, budget, unit=1)
    assert r["status"] == "ok"
    assert r["total_cost"] <= budget
    best = min(sum(dists[t, sel[t]] for t in range(T))
               for sel in itertools.product(range(M), repeat=T)
               if sum(costs[t, sel[t]] for t in range(T)) <= budget)
    assert abs(r["total_dist"] - best) < 1e-9
    # Geri izleme sonunda bulunan seçimlerin maliyeti ve bozulması tabloyla aynı olmalıdır.
    idx = np.arange(T)
    assert r["total_cost"] == int(costs[idx, r["sel"]].sum())
    assert abs(r["total_dist"] - float(dists[idx, r["sel"]].sum())) < 1e-9
    print("[PASS] dp_reference: brute-force optimum ile birebir (objective=%.4f)" % best)


def test_dp_vs_others_random():
    for seed in (1, 2, 3):
        costs, dists, budget = make_problem(seed=seed, budget_factor=1.6)
        T = costs.shape[0]
        idx = np.arange(T)
        rg = greedy(costs, dists, budget, record_steps=False)
        rl = lagrangian(costs, dists, budget)
        unit = 4
        rd = dp_reference(costs, dists, budget, unit=unit)
        if rd["status"] != "ok":
            continue
        assert rd["total_cost"] <= budget
        assert rd["total_cost"] == int(costs[idx, rd["sel"]].sum())
        # DP kendi birim modelinde en iyi sonucu vermelidir. Yuvarlama payı için küçük tolerans kullanıyoruz.
        assert rd["total_dist"] <= rg["total_dist"] + 1e-6
        assert rd["total_dist"] <= rl["total_dist"] + 0.02 * max(1.0, rl["total_dist"])
        # Lagrangian çözümü de DP'ye yakın olmalıdır. Aradaki fark büyük olmamalıdır.
        assert rl["total_dist"] <= rd["total_dist"] * 1.15 + 1e-6
    print("[PASS] dp_reference <= greedy; lagrangian DP'ye yakın (3 rastgele problem)")


def test_dp_limits():
    costs, dists, budget = make_problem(T=40, seed=4)
    # Bütçe en düşük maliyetlere bile yetmiyorsa çözüm olmadığı bildirilmelidir.
    r = dp_reference(costs, dists, 1, unit=64)
    assert r["status"] in ("infeasible", "skipped_memory") or r.get("exceeded")
    # Bellek sınırı çok küçük verilirse yöntem çökmemeli ve durumu açıkça bildirmelidir.
    r2 = dp_reference(costs, dists, budget, unit=1, memory_limit_mb=0.001)
    assert r2["status"] == "skipped_memory" and r2["sel"] is None
    # Uyarlanabilir birim hesabı bütçe büyüdükçe birimi büyütmelidir.
    assert adaptive_dp_unit(1000, 100) == 10
    assert adaptive_dp_unit(50, 100) == 1
    print("[PASS] dp_reference: infeasible + bellek sınırı dürüst işaretleme")


if __name__ == "__main__":
    test_uniform_bs()
    test_greedy()
    test_hull_and_lagrangian()
    test_dp_vs_bruteforce()
    test_dp_vs_others_random()
    test_dp_limits()
    print("\nTÜM TAHSİS TESTLERİ GEÇTİ")
