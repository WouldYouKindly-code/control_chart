"""관리도 그리기: qc_monitor의 matplotlib 관리도를 같은 모양의 Plotly 그래프(JSON)로 만든다.

- 위: X̄(X) 관리도. UCL·LCL(빨간 점선), CL(초록 실선), 규격 LSL·USL(검은 실선)
- 아래: R(Rs) 관리도
- 이상점(빨강: X̄ 규칙·규격 이탈, 주황: R 관리도 이탈). 로트·값·판정 규칙은 마우스를 올리면 표시
- UCL·LCL은 로트별 n으로 계산하므로 n이 다르면 계단 모양이 된다
브라우저에서 확대·축소할 수 있도록 PNG 대신 Plotly 설정을 돌려준다.
"""
import math
from html import escape

import numpy as np

from .config import RULE_TEXT

INK, MUTED = "#1f2933", "#7b8794"
BLUE, RED, ORANGE, GRAY, GREEN = "#2f6fdf", "#d64545", "#e08a1e", "#9aa5b1", "#1f9d68"
GRID = "#e4e7eb"


def _list(values):
    """NaN을 None(빈 칸)으로 바꾼 JSON용 숫자 목록."""
    out = []
    for v in np.asarray(values, dtype=float):
        out.append(None if not math.isfinite(v) else float(v))
    return out


def _fmt(v, digits=4):
    return f"{v:.{digits}g}"


def _hline(axis, y, color, dash="solid", width=1.2):
    return {"type": "line", "xref": f"x{axis} domain", "yref": f"y{axis}", "x0": 0, "x1": 1,
            "y0": y, "y1": y, "line": {"color": color, "width": width, "dash": dash}}


def _label(axis, x, y, text, color, anchor="left"):
    return {"x": x, "y": y, "xref": f"x{axis}", "yref": f"y{axis}", "text": text, "showarrow": False,
            "xanchor": anchor, "yanchor": "middle", "font": {"size": 11, "color": color},
            "bgcolor": "rgba(255,255,255,0.8)"}


def _line_trace(axis, x, y, color, dash="solid", width=1.2, shape="hvh"):
    return {"type": "scatter", "mode": "lines", "xaxis": f"x{axis}", "yaxis": f"y{axis}",
            "x": x, "y": _list(y), "line": {"color": color, "width": width, "dash": dash, "shape": shape},
            "hoverinfo": "skip", "showlegend": False}


def control_chart(res):
    g = res["g"]
    k = len(g)
    idx = list(range(k))
    lots = [str(v) for v in g["lot"]]
    safe = [escape(v) for v in lots]
    dates = [d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else "" for d in g["date"]]
    x_label = "X̄" if res["chart"] == "X̄-R" else "X"
    r_label = res["r_label"]

    x_flag = sorted({i for i, r in res["flags"] if r != "RCHART"})
    r_flag = sorted({i for i, r in res["flags"] if r == "RCHART"})
    spec_lots = {s["lot"] for s in res["spec_lots"]}
    s_flag = [i for i in idx if g.loc[i, "lot"] in spec_lots and i not in x_flag]
    marks = sorted(x_flag + s_flag)

    traces, shapes, notes = [], [], []
    hover = [f"로트 {safe[i]}<br>날짜 {dates[i]}<br>n = {int(g.loc[i, 'n'])}" for i in idx]
    # 이상점은 마우스를 올렸을 때 걸린 판정 규칙도 보여 준다 (그래프 위 라벨 박스는 쓰지 않음).
    reasons = {}
    for i, rule in res["flags"]:
        reasons.setdefault(i, []).append(RULE_TEXT[rule])
    for i in s_flag + [i for i in x_flag if g.loc[i, "lot"] in spec_lots]:
        reasons.setdefault(i, []).append(RULE_TEXT["SPEC"])
    flagged = [hover[i] + "<br><b>이상: " + ", ".join(dict.fromkeys(reasons.get(i, []))) + "</b>" for i in idx]

    # ---- X̄ (X) 관리도 ----
    traces.append(_line_trace("", idx, res["ucl"], RED, "dash", 1))
    traces.append(_line_trace("", idx, res["lcl"], RED, "dash", 1))
    shapes.append(_hline("", res["cl"], GREEN))
    traces.append({
        "type": "scatter", "mode": "lines+markers", "xaxis": "x", "yaxis": "y",
        "x": idx, "y": _list(res["x"]), "text": hover, "name": x_label,
        "line": {"color": BLUE, "width": 1.6}, "marker": {"color": BLUE, "size": 6},
        "hovertemplate": "%{text}<br>" + x_label + " = %{y:.4g}<extra></extra>",
    })
    if marks:
        traces.append({
            "type": "scatter", "mode": "markers", "xaxis": "x", "yaxis": "y",
            "x": marks, "y": _list(res["x"][marks]), "text": [flagged[i] for i in marks],
            "marker": {"color": RED, "size": 11, "line": {"color": "white", "width": 1}},
            "hovertemplate": "%{text}<br>" + x_label + " = %{y:.4g}<extra></extra>",
        })

    lo, hi = float(np.nanmin(res["lcl"])), float(np.nanmax(res["ucl"]))
    span = hi - lo
    res["spec_hidden"] = []
    for name in ("LSL", "USL"):
        lim = res[name]
        if lim is None:
            continue
        if lo - 1.2 * span <= lim <= hi + 1.2 * span:
            shapes.append(_hline("", lim, INK, width=1.5))
            notes.append(_label("", -0.6, lim, f"{name} {lim:g}", INK))
        else:
            res["spec_hidden"].append(name)

    for y, text, color in [(res["ucl"][-1], "UCL", RED), (res["cl"], "CL", GREEN), (res["lcl"][-1], "LCL", RED)]:
        notes.append(_label("", k - 0.5, float(y), f" {text} {_fmt(y)}", color))

    # ---- R (Rs) 관리도 ----
    traces.append(_line_trace("2", idx, res["r_ucl"], RED, "dash", 1))
    traces.append(_line_trace("2", idx, res["r_cl"], GREEN, "solid", 1))
    traces.append({
        "type": "scatter", "mode": "lines+markers", "xaxis": "x2", "yaxis": "y2",
        "x": idx, "y": _list(res["r"]), "text": hover, "name": r_label, "connectgaps": False,
        "line": {"color": GRAY, "width": 1.4}, "marker": {"color": GRAY, "size": 5},
        "hovertemplate": "%{text}<br>" + r_label + " = %{y:.3g}<extra></extra>",
    })
    if r_flag:
        traces.append({
            "type": "scatter", "mode": "markers", "xaxis": "x2", "yaxis": "y2",
            "x": r_flag, "y": _list(res["r"][r_flag]), "text": [hover[i] + "<br><b>이상: R 관리도 이탈</b>" for i in r_flag],
            "marker": {"color": ORANGE, "size": 10, "line": {"color": "white", "width": 1}},
            "hovertemplate": "%{text}<br>" + r_label + " = %{y:.3g}<extra></extra>",
        })

    # 가로축 = 로트. 로트가 많으면 일정 간격으로만 라벨을 붙인다.
    step = max(1, k // 15)
    ticks = idx[::step]
    right = k - 0.5 + max(2.2, k * 0.13)
    axis_common = {"gridcolor": GRID, "zeroline": False, "range": [-0.8, right], "showgrid": False}

    def y_range(values, limits, margin, floor=None):
        arr = np.concatenate([np.asarray(v, dtype=float).ravel() for v in (values, *limits)])
        arr = arr[np.isfinite(arr)]
        if not arr.size:
            return None
        a, b = float(arr.min()), float(arr.max())
        pad = (b - a) * margin or abs(a) * 0.05 or 1
        low = a - pad if floor is None else max(a - pad, floor)
        return [low, b + pad]

    spec_shown = [res[n] for n in ("LSL", "USL") if res[n] is not None and n not in res["spec_hidden"]]
    return {
        "data": traces,
        "layout": {
            "autosize": True,
            "margin": {"l": 70, "r": 20, "t": 20, "b": 60},
            "paper_bgcolor": "transparent",
            "plot_bgcolor": "transparent",
            "font": {"family": "system-ui, sans-serif", "color": INK, "size": 12},
            "showlegend": False,
            "hovermode": "closest",
            "dragmode": "zoom",
            "xaxis": {**axis_common, "anchor": "y", "matches": "x2", "showticklabels": False},
            "xaxis2": {**axis_common, "anchor": "y2", "title": {"text": "로트"}, "tickmode": "array",
                       "tickvals": ticks, "ticktext": [safe[i] for i in ticks], "tickangle": -45,
                       "automargin": True},
            "yaxis": {"domain": [0.42, 1], "title": {"text": x_label}, "gridcolor": GRID, "zeroline": False,
                      "range": y_range(res["x"], (res["ucl"], res["lcl"], spec_shown), 0.4), "automargin": True},
            "yaxis2": {"domain": [0, 0.34], "title": {"text": r_label}, "gridcolor": GRID, "zeroline": False,
                       "range": y_range(res["r"], (res["r_ucl"], res["r_cl"], [0]), 0.45,
                                        floor=-0.05 * float(np.nanmax(res["r_ucl"]))),  # R은 음수가 없음
                       "automargin": True},
            "shapes": shapes,
            "annotations": notes,
        },
        "config": {"responsive": True, "displaylogo": False, "scrollZoom": False},
    }
