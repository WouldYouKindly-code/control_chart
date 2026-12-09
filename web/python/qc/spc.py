"""X̄-R / X-Rs 관리도, 판정 규칙, 공정능력.

X̄-R은 교과서(품질경영기사) 방식 X̿ ± A2·R̄ 이다. 부분군 크기 n이 로트마다 다르면
σ̂ = 평균(R_i / d2(n_i))로 추정하고, 로트마다 그 로트의 n으로 R̄_i = d2(n_i)·σ̂ 와
A2(n_i)·D3(n_i)·D4(n_i)를 써서 관리한계를 계산한다 (계단형 한계).
n이 모두 같으면 X̿ ± A2·R̄, D4·R̄, D3·R̄ 와 정확히 같다.

qc_monitor 원본 방식(로트 평균의 이동범위, _limits_xbar_mr)도 analyze(method="mr")로 고를 수 있다.
"""
import numpy as np
import pandas as pd
from .config import BASELINE_N, MIN_SUBGROUPS, RULES, CPK_TARGET

# 관리도 계수표 (n = 2~10)
D2 = {2: 1.128, 3: 1.693, 4: 2.059, 5: 2.326, 6: 2.534, 7: 2.704, 8: 2.847, 9: 2.970, 10: 3.078}
D3 = {2: 0, 3: 0, 4: 0, 5: 0, 6: 0, 7: 0.076, 8: 0.136, 9: 0.184, 10: 0.223}
D4 = {2: 3.267, 3: 2.574, 4: 2.282, 5: 2.114, 6: 2.004, 7: 1.924, 8: 1.864, 9: 1.816, 10: 1.777}
A2 = {2: 1.880, 3: 1.023, 4: 0.729, 5: 0.577, 6: 0.483, 7: 0.419, 8: 0.373, 9: 0.337, 10: 0.308}


def subgroups(df):
    """로트 하나 = 부분군 하나. 날짜·로트 순으로 정렬한다."""
    g = (df.groupby("lot")
           .agg(date=("date", "min"), n=("value", "size"), mean=("value", "mean"),
                min=("value", "min"), max=("value", "max"),
                values=("value", list), parent=("parent_lot", "first"))
           .reset_index()
           .sort_values(["date", "lot"])
           .reset_index(drop=True))
    g["R"] = g["max"] - g["min"]
    g["n"] = g["n"].clip(upper=10)
    return g


def is_attribute(df):
    """대장균군처럼 0/1로 기록한 계수치 항목인지."""
    return df["unit"].iloc[0] == "음성0/양성1" or set(df["value"].unique()) <= {0, 1}


METHODS = {
    "a2r": "X̿ ± A₂R̄",
    "mr": "이동범위 (로트 간 변동 반영)",
}


def analyze(df, method="a2r"):
    """한 제품·단계·항목의 관리도 분석 결과를 돌려준다.

    method: X̄ 관리한계 계산 방식 (X̄-R 관리도에만 적용, X-Rs는 같음)
        "a2r" — X̿ ± A2·R̄ (로트 안 산포로 한계를 정함)
        "mr"  — qc_monitor 원본 방식, 로트 평균의 이동범위로 한계를 정함
    """
    if method not in METHODS:
        raise ValueError("지원하지 않는 관리한계 계산 방식입니다.")
    g = subgroups(df)
    lsl, usl = df["LSL"].dropna(), df["USL"].dropna()
    res = {"g": g, "LSL": lsl.iloc[0] if len(lsl) else None, "USL": usl.iloc[0] if len(usl) else None,
           "unit": df["unit"].iloc[0], "k": len(g), "flags": [], "spec_lots": []}

    # 규격 이탈 (개별 측정값 기준)
    for _, r in g.iterrows():
        vals = np.array(r["values"])
        out = np.zeros(len(vals), bool)
        if res["LSL"] is not None:
            out |= vals < res["LSL"]
        if res["USL"] is not None:
            out |= vals > res["USL"]
        if out.any():
            res["spec_lots"].append({"lot": r["lot"], "date": r["date"], "count": int(out.sum()),
                                     "n": len(vals), "worst": float(vals[out][0])})

    if is_attribute(df) or len(g) < 3:
        res["chart"] = None
        return res

    individual = g["n"].median() < 2
    res["chart"] = "X-Rs" if individual else "X̄-R"
    base = g.head(BASELINE_N) if len(g) >= BASELINE_N else g
    res["baseline_n"] = len(base)
    res["provisional"] = len(g) < MIN_SUBGROUPS

    res["method"] = method
    if individual:
        _limits_individual(res, g, base)
    elif method == "mr":
        _limits_xbar_mr(res, g, base)
    else:
        _limits_xbar_r(res, g, base)

    # 음수가 나올 수 없는 측정값(함량, 중금속 등)은 LCL을 0으로 둔다
    if (g["min"] >= 0).all():
        res["lcl"] = np.maximum(res["lcl"], 0)
        res["summary"]["LCL"] = max(res["summary"]["LCL"], 0)

    _apply_rules(res)
    _capability(res, df)
    return res


def _xbar_width(n, sigma_w):
    """X̄ 관리한계의 폭 A2(n)·R̄(n). R̄(n) = d2(n)·σ̂. (측정 1회 로트는 A2가 없어 3σ̂/√1)"""
    return A2[n] * D2[n] * sigma_w if n >= 2 else 3 * sigma_w


def _r_limit(n, factor, sigma_w):
    """R 관리도 한계 factor(n)·R̄(n). n<2 로트는 R을 구할 수 없어 R 관리도에서 뺀다."""
    return factor[n] * D2[n] * sigma_w if n >= 2 else np.nan


def _limits_xbar_r(res, g, base):
    """로트 안의 반복 측정 = 부분군. X̿ ± A2·R̄ (n이 다르면 로트별 n으로 계단형 한계).

    σ̂ = 평균(R_i / d2(n_i)), R̄_i = d2(n_i)·σ̂  (n이 같으면 R̄_i = R̄)
    X̄: CL = X̿, UCL/LCL = X̿ ± A2(n_i)·R̄_i
    R : CL = R̄_i, UCL = D4(n_i)·R̄_i, LCL = D3(n_i)·R̄_i
    기준 구간에서 한계를 벗어난 로트는 빼고 한 번 더 계산한다 (개정 관리한계).
    """
    keep = pd.Series(True, index=base.index)
    for _ in range(2):
        b = base[keep] if keep.sum() > 2 else base
        b2 = b[b["n"] >= 2]
        sigma_w = float(np.mean([r / D2[n] for r, n in zip(b2["R"], b2["n"])]))
        cl = float(b["mean"].mean())
        width = np.array([_xbar_width(n, sigma_w) for n in base["n"]])
        r_ucl = np.array([_r_limit(n, D4, sigma_w) for n in base["n"]])
        keep = ((base["mean"] - cl).abs().to_numpy() <= width) & ~(base["R"].to_numpy() > r_ucl)
        keep = pd.Series(keep, index=base.index)
    res["excluded"] = list(base.loc[~keep, "lot"])

    n = g["n"]
    width = np.array([_xbar_width(k, sigma_w) for k in n])
    # 공정능력의 σ는 교과서 방식대로 군내 산포 σ̂ = R̄ / d2
    res.update(sigma=sigma_w, sigma_w=sigma_w, cl=cl, n_mode=int(n[n >= 2].mode()[0]))
    res["sig_i"] = width / 3                      # X̄의 1σ (판정 규칙의 ±2σ 구역에 사용)
    res["ucl"] = cl + width
    res["lcl"] = cl - width
    res["x"] = g["mean"].to_numpy()
    res["r"] = np.where(n >= 2, g["R"], np.nan)
    res["r_cl"] = np.array([D2[k] * sigma_w if k >= 2 else np.nan for k in n])
    res["r_ucl"] = np.array([_r_limit(k, D4, sigma_w) for k in n])
    res["r_lcl"] = np.array([_r_limit(k, D3, sigma_w) for k in n])
    res["r_label"] = "R"
    nm = res["n_mode"]
    rbar = D2[nm] * sigma_w
    res["summary"] = {"n": nm, "UCL": cl + A2[nm] * rbar, "CL": cl, "LCL": cl - A2[nm] * rbar,
                      "R_UCL": D4[nm] * rbar, "R_CL": rbar, "R_LCL": D3[nm] * rbar,
                      "A2": A2[nm], "Rbar": rbar, "uniform": bool((n[n >= 2] == nm).all())}


def _limits_xbar_mr(res, g, base):
    """qc_monitor 원본 방식: X̄ 관리한계를 로트 평균의 이동범위로 계산 (로트 간 변동을 정상 산포로 인정).

    로트 내 R은 측정·혼합 오차만 담고 로트 간 변동은 담지 않아, X̿ ± A2·R̄는 한계가 너무 좁아질 수 있다.
    → σ_X̄ = MR̄ / 1.128 (이웃 로트 평균 차이), σ_w = 평균(R_i / d2(n_i))
    → n 반영: 로트 평균의 분산 = σ_b² + σ_w²/n 이므로, σ_b² = σ_X̄² − σ_w²/n̄ 로 나눈 뒤
      로트마다 σ_i = √(σ_b² + σ_w²/n_i)로 한계를 계산한다 (n이 같으면 σ_i = σ_X̄, 원본과 같음).
    → R 관리도는 a2r 방식과 같다 (D3·D4, 로트별 n).
    기준 구간에서 한계를 벗어난 로트는 빼고 한 번 더 계산한다 (개정 관리한계).
    """
    def sigmas(ns, sigma_w, sigma_xbar, n_bar):
        between2 = max(0.0, sigma_xbar ** 2 - sigma_w ** 2 / n_bar)
        return np.array([np.sqrt(between2 + sigma_w ** 2 / max(k, 1)) for k in ns]), between2

    keep = pd.Series(True, index=base.index)
    for _ in range(2):
        b = base[keep] if keep.sum() > 2 else base
        b2 = b[b["n"] >= 2]
        sigma_w = float(np.mean([r / D2[n] for r, n in zip(b2["R"], b2["n"])]))
        mr = np.abs(np.diff(b["mean"].to_numpy()))
        sigma_xbar = float(np.mean(mr)) / 1.128 if len(mr) and mr.mean() > 0 else float(b["mean"].std())
        n_bar = float(b2["n"].mean())
        cl = float(b["mean"].mean())
        sig_base, _ = sigmas(base["n"], sigma_w, sigma_xbar, n_bar)
        r_ucl = np.array([_r_limit(n, D4, sigma_w) for n in base["n"]])
        keep = ((base["mean"] - cl).abs().to_numpy() <= 3 * sig_base) & ~(base["R"].to_numpy() > r_ucl)
        keep = pd.Series(keep, index=base.index)
    res["excluded"] = list(base.loc[~keep, "lot"])

    n = g["n"]
    sig_i, between2 = sigmas(n, sigma_w, sigma_xbar, n_bar)
    # 개별 제품 하나의 산포 = 로트 간 + 로트 내 (GMP 무작위 수거에 해당)
    sigma_total = float(np.sqrt(between2 + sigma_w ** 2))
    res.update(sigma=sigma_total, sigma_w=sigma_w, sigma_xbar=sigma_xbar, cl=cl,
               n_mode=int(n[n >= 2].mode()[0]))
    res["sig_i"] = sig_i
    res["ucl"] = cl + 3 * sig_i
    res["lcl"] = cl - 3 * sig_i
    res["x"] = g["mean"].to_numpy()
    res["r"] = np.where(n >= 2, g["R"], np.nan)
    res["r_cl"] = np.array([D2[k] * sigma_w if k >= 2 else np.nan for k in n])
    res["r_ucl"] = np.array([_r_limit(k, D4, sigma_w) for k in n])
    res["r_lcl"] = np.array([_r_limit(k, D3, sigma_w) for k in n])
    res["r_label"] = "R"
    nm = res["n_mode"]
    rbar = D2[nm] * sigma_w
    s_nm = float(np.sqrt(between2 + sigma_w ** 2 / nm))
    res["summary"] = {"n": nm, "UCL": cl + 3 * s_nm, "CL": cl, "LCL": cl - 3 * s_nm,
                      "R_UCL": D4[nm] * rbar, "R_CL": rbar, "R_LCL": D3[nm] * rbar,
                      "MRbar": sigma_xbar * 1.128, "Rbar": rbar, "uniform": bool((n[n >= 2] == nm).all())}


def _limits_individual(res, g, base):
    x_base = base["mean"].to_numpy()
    keep = np.ones(len(x_base), bool)
    for _ in range(2):
        xs = x_base[keep] if keep.sum() > 2 else x_base
        mrbar = float(np.mean(np.abs(np.diff(xs))))
        sigma = mrbar / 1.128 if mrbar > 0 else float(np.std(xs, ddof=1))
        cl = float(xs.mean())
        keep = np.abs(x_base - cl) <= 3 * sigma
    res["excluded"] = list(base.loc[~keep, "lot"])

    x = g["mean"].to_numpy()
    mr = np.r_[np.nan, np.abs(np.diff(x))]
    res.update(sigma=sigma, cl=cl, n_mode=1)
    res["sig_i"] = np.full(len(x), sigma)
    res["ucl"] = cl + 3 * res["sig_i"]
    res["lcl"] = cl - 3 * res["sig_i"]
    res["x"], res["r"] = x, mr
    mrbar = 1.128 * sigma
    res["r_cl"] = np.full(len(x), mrbar)
    res["r_ucl"] = np.full(len(x), 3.267 * mrbar)
    res["r_lcl"] = np.zeros(len(x))
    res["r_label"] = "Rs"
    res["summary"] = {"n": 1, "UCL": cl + 3 * sigma, "CL": cl, "LCL": cl - 3 * sigma,
                      "R_UCL": 3.267 * mrbar, "R_CL": mrbar, "R_LCL": 0.0}


def _apply_rules(res):
    x, cl, s = res["x"], res["cl"], res["sig_i"]
    z = (x - cl) / np.where(s > 0, s, np.nan)
    flags = []
    for i in range(len(x)):
        if RULES["R1"] and abs(z[i]) > 3:
            flags.append((i, "R1"))
        if RULES["R2"] and i >= 8:
            w = z[i - 8:i + 1]
            if (w > 0).all() or (w < 0).all():
                flags.append((i, "R2"))
        if RULES["R3"] and i >= 5:
            d = np.diff(x[i - 5:i + 1])
            if (d > 0).all() or (d < 0).all():
                flags.append((i, "R3"))
        if RULES["R5"] and i >= 2:
            w = z[i - 2:i + 1]
            if (w > 2).sum() >= 2 or (w < -2).sum() >= 2:
                flags.append((i, "R5"))
        r = res["r"][i]
        if not np.isnan(r) and not np.isnan(res["r_ucl"][i]) and r > res["r_ucl"][i] * 1.0000001:
            flags.append((i, "RCHART"))
    res["flags"] = flags


def grade(cpk):
    if cpk is None:
        return "-"
    for lim, name in [(1.67, "0등급"), (1.33, "1등급"), (1.00, "2등급"), (0.67, "3등급")]:
        if cpk >= lim:
            return name
    return "4등급"


def _capability(res, df):
    sigma, mean = res["sigma"], res["cl"]
    lsl, usl = res["LSL"], res["USL"]
    cp = cpu = cpl = None
    if sigma and sigma > 0:
        if lsl is not None and usl is not None:
            cp = (usl - lsl) / (6 * sigma)
        if usl is not None:
            cpu = (usl - mean) / (3 * sigma)
        if lsl is not None:
            cpl = (mean - lsl) / (3 * sigma)
    cpk = min(v for v in [cpu, cpl] if v is not None) if (cpu is not None or cpl is not None) else None
    res["cap"] = {"Cp": cp, "Cpk": cpk, "grade": grade(cpk),
                  "side": "양쪽" if cp is not None else ("상한" if usl is not None else "하한"),
                  "ok": cpk is not None and cpk >= CPK_TARGET}
