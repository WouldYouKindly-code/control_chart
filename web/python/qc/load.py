"""CSV 읽기와 입력 점검 (데이터 명세서 기준). 기능성분 행만 남긴다.

qc_monitor의 load.py와 점검 규칙이 같다. 폴더를 읽는 대신 브라우저에서 올린
CSV 문자열 목록 [(파일 이름, 내용)]을 받는다. (인코딩은 JavaScript에서 UTF-8/CP949로 해석)
"""
import io

import pandas as pd
from .config import COLUMNS, STAGES, FUNCTIONAL_UNIT


def _read_csv(text):
    return pd.read_csv(io.StringIO(text.lstrip("﻿")), dtype=str, keep_default_na=False)


def load_texts(files):
    """올린 CSV를 모두 읽어 점검한다.

    돌려주는 값: (분석할 데이터, 점검 결과 목록, 건너뛴 행 수)
    """
    issues, frames, skipped = [], [], 0
    if not files:
        issues.append(_issue("오류", "-", "-", "-", "CSV 파일이 없습니다"))
    for name, text in files:
        try:
            raw = _read_csv(text)
        except (ValueError, pd.errors.ParserError) as e:
            issues.append(_issue("오류", name, "-", "-", f"CSV를 읽을 수 없습니다: {e}"))
            continue
        raw.columns = [str(c).strip() for c in raw.columns]
        missing = [c for c in COLUMNS if c not in raw.columns]
        if missing:
            issues.append(_issue("오류", name, "-", ", ".join(missing),
                                 "필수 열이 없어 이 파일을 건너뜁니다"))
            continue
        raw = raw[COLUMNS].apply(lambda s: s.str.strip())
        raw["_row"] = raw.index + 2               # 엑셀 기준 행 번호 (헤더 = 1행)
        keep = raw["unit"] == FUNCTIONAL_UNIT     # 기능성분만 분석
        skipped += int((~keep).sum())
        df, file_issues = _validate(raw[keep].copy(), name)
        issues += file_issues
        frames.append(df)

    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    issues += _cross_checks(data)
    return data, issues, skipped


def _issue(level, file, row, field, msg):
    return {"level": level, "file": file, "row": row, "field": field, "message": msg}


def _validate(df, fname):
    issues = []
    df["_file"] = fname
    bad = pd.Series(False, index=df.index)

    def flag(mask, field, msg, level="오류"):
        nonlocal bad
        mask = mask.fillna(False).astype(bool)
        for r in df.loc[mask, "_row"].head(20):
            issues.append(_issue(level, fname, int(r), field, msg))
        if mask.sum() > 20:
            issues.append(_issue(level, fname, "…", field, f"{msg} 외 {mask.sum() - 20}건"))
        if level == "오류":
            bad |= mask

    for col in ["date", "product", "lot", "stage", "item", "sample_no", "value", "spec_basis"]:
        flag(df[col] == "", col, "필수 값이 비어 있음")

    txt = df["date"]
    df["date"] = pd.to_datetime(txt, format="%Y-%m-%d", errors="coerce")
    flag((txt != "") & df["date"].isna(), "date", "날짜 형식 오류 (YYYY-MM-DD)")

    txt = df["sample_no"]
    df["sample_no"] = pd.to_numeric(txt, errors="coerce")
    flag((txt != "") & (df["sample_no"].isna() | (df["sample_no"] < 1) | (df["sample_no"] % 1 != 0)),
         "sample_no", "1 이상의 정수가 아님")

    for col in ["value", "LSL", "USL"]:
        txt = df[col]
        df[col] = pd.to_numeric(txt.where(txt != ""), errors="coerce")
        flag((txt != "") & df[col].isna(), col, "숫자가 아님")

    flag((df["stage"] != "") & ~df["stage"].isin(STAGES), "stage", f"허용 값이 아님 {STAGES}")
    flag(df["LSL"].isna() & df["USL"].isna(), "LSL/USL", "하한·상한이 모두 비어 있음")
    flag(df["LSL"] >= df["USL"], "LSL/USL", "LSL이 USL보다 크거나 같음")
    flag(df["stage"].isin(["반제품", "완제품"]) & (df["parent_lot"] == ""),
         "parent_lot", "반제품·완제품은 parent_lot이 필요함")

    df = df[~bad].copy()
    df["sample_no"] = df["sample_no"].astype(int)
    return df, issues


def _cross_checks(df):
    issues = []
    if df.empty:
        return issues
    dup = df.duplicated(["product", "stage", "lot", "item", "sample_no"], keep=False)
    for _, r in df[dup].head(20).iterrows():
        issues.append(_issue("경고", r["_file"], int(r["_row"]), "sample_no",
                             f"{r['lot']} 시료 번호 {r['sample_no']} 중복"))
    lots = set(df["lot"])
    orphan = df[(df["parent_lot"] != "") & ~df["parent_lot"].isin(lots)]
    for p in orphan["parent_lot"].unique()[:20]:
        issues.append(_issue("경고", "-", "-", "parent_lot", f"상위 로트 {p}가 데이터에 없음"))
    items = df.groupby("product")["item"].nunique()
    for p in items[items > 1].index:
        names = ", ".join(sorted(df.loc[df["product"] == p, "item"].unique()))
        issues.append(_issue("경고", "-", "-", "item", f"{p}: 기능성분 이름이 여러 개 ({names})"))
    return issues
