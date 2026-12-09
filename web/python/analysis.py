"""JavaScript ↔ qc 패키지 연결. 브라우저(Pyodide)에서 실행됩니다.

요청 종류
    load  : {"files": [{"name", "text"}]}  → 제품 목록, 입력 점검 결과
    chart : {"product", "stage"}           → 관리도(Plotly), 요약, 이상점 목록
"""
import json
import math

import numpy as np
import pandas as pd

from qc import spc, charts
from qc.config import STAGES, RULE_TEXT, SEVERITY, SEVERITY_ORDER, CPK_TARGET, BASELINE_N
from qc.load import load_texts

MAX_BYTES = 5 * 1024 * 1024   # app.js의 MAX_FILE_BYTES와 같게 유지

_data = None


def _num(v):
    """JSON에 넣을 숫자 (NaN·None → None)."""
    if v is None:
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def _date(v):
    return None if v is None or pd.isna(v) else v.strftime("%Y-%m-%d")


def load(files):
    global _data
    if sum(len(f["text"].encode("utf-8")) for f in files) > MAX_BYTES:
        raise ValueError("CSV는 합쳐서 5 MB 이하로 올려주세요.")
    data, issues, skipped = load_texts([(f["name"], f["text"]) for f in files])
    products = []
    for name, d in data.groupby("product", sort=True):
        products.append({
            "name": name,
            "item": d["item"].value_counts().index[0],
            "unit": d["unit"].iloc[0],
            "stages": [s for s in STAGES if (d["stage"] == s).any()],
            "lots": {s: int(d.loc[d["stage"] == s, "lot"].nunique()) for s in STAGES},
            "period": [_date(d["date"].min()), _date(d["date"].max())],
        })
    _data = data
    return {
        "products": products,
        "stages": STAGES,
        "rows": int(len(data)),
        "skipped": int(skipped),
        "issues": [{**i, "row": str(i["row"])} for i in issues],
        "baselineN": BASELINE_N,
    }


def _alarms(res):
    """qc_monitor analysis._alarms_from과 같은 규칙으로 이 단계의 알람을 만든다."""
    out = []

    def add(lot, date, rules, detail):
        rules = sorted(rules, key=lambda r: (SEVERITY_ORDER[SEVERITY[r]], r))
        out.append({"severity": SEVERITY[rules[0]], "lot": lot, "date": _date(date),
                    "rule": ", ".join(RULE_TEXT[r] for r in rules), "detail": detail})

    for s in res["spec_lots"]:
        lim = " / ".join(f"{k} {res[k]:g}" for k in ("LSL", "USL") if res[k] is not None)
        add(s["lot"], s["date"], ["SPEC"], f"{s['n']}개 중 {s['count']}개 이탈 (값 {s['worst']:g}, {lim})")
    if not res.get("chart"):
        return out
    g = res["g"]
    by_point = {}
    for i, rule in res["flags"]:
        by_point.setdefault(i, set()).add(rule)
    for i, rules in sorted(by_point.items()):
        parts = []
        if any(r != "RCHART" for r in rules):
            parts.append(f"평균 {res['x'][i]:.4g} (UCL {res['ucl'][i]:.4g}, LCL {res['lcl'][i]:.4g})")
        if "RCHART" in rules:
            parts.append(f"{res['r_label']} {res['r'][i]:.3g} > UCL {res['r_ucl'][i]:.3g}")
        add(g.loc[i, "lot"], g.loc[i, "date"], rules, " · ".join(parts))
    cap = res["cap"]
    if cap["Cpk"] is not None and cap["Cpk"] < CPK_TARGET:
        add("—", None, ["CPK"], f"Cpk {cap['Cpk']:.2f} ({cap['grade']}) < {CPK_TARGET}")
    out.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["date"] or "9999"))
    return out


def chart(product, stage, method="a2r"):
    if _data is None:
        raise ValueError("먼저 CSV를 불러오세요.")
    if stage not in STAGES:
        raise ValueError("지원하지 않는 단계입니다.")
    d = _data[_data["product"] == product]
    if d.empty:
        raise ValueError("선택한 제품의 데이터가 없습니다.")
    item = d["item"].value_counts().index[0]
    part = d[(d["stage"] == stage) & (d["item"] == item)]
    if part.empty:
        raise ValueError(f"{stage} 단계의 기능성분 데이터가 없습니다.")

    res = spc.analyze(part, method)
    result = {
        "product": product, "stage": stage, "item": item, "unit": res["unit"], "k": int(res["k"]),
        "method": method, "methodLabel": spc.METHODS[method],
        "chart": res["chart"], "LSL": _num(res["LSL"]), "USL": _num(res["USL"]),
        "alarms": _alarms(res),
    }
    if not res["chart"]:
        result["message"] = "로트가 3개 미만이거나 계수치 항목이라 관리도를 그리지 않았습니다."
        return result
    figure = charts.control_chart(res)       # spec_hidden도 여기서 정해진다
    cap = res["cap"]
    result.update(
        figure=figure,
        summary={k: int(v) if k == "n" else bool(v) if k == "uniform" else _num(v)
                 for k, v in res["summary"].items()},
        rLabel=res["r_label"],
        cap={"Cpk": _num(cap["Cpk"]), "Cp": _num(cap["Cp"]), "grade": cap["grade"], "side": cap["side"]},
        specHidden=res["spec_hidden"],
        excluded=[str(v) for v in res["excluded"]],
        provisional=bool(res["provisional"]),
        baselineN=int(res["baseline_n"]),
    )
    return result


def handle_request(payload):
    """JavaScript 요청을 분석 함수에 연결하고 JSON 문자열로 응답합니다."""
    try:
        request = json.loads(payload)
        action = request["action"]
        if action == "load":
            result = load(request["files"])
        elif action == "chart":
            result = chart(request["product"], request["stage"], request.get("method", "a2r"))
        else:
            raise ValueError("지원하지 않는 분석 요청입니다.")
        return json.dumps({"ok": True, "result": result}, ensure_ascii=False, allow_nan=False)
    except (ValueError, KeyError, TypeError) as error:
        return json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False)
