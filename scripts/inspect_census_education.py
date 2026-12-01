"""Inspect Statbel Census 2021 sector-level education and age sources.

The report deliberately checks sector-code compatibility before any social join.
"""
from __future__ import annotations

import io
import json
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "site" / "data"
REPORT = DATA / "census_2021_sector_source_inspection.json"
COMMUNE = "57081"
SOURCES = {
    "education_s11": "https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S11.zip",
    "age_s01": "https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S01.zip",
}


def fetch_table(url: str) -> tuple[pd.DataFrame, list[str]]:
    request = urllib.request.Request(url, headers={"User-Agent": "STA2RE-territorial-indicators/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = response.read()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        member = next((n for n in names if n.lower().endswith((".txt", ".csv", ".xlsx", ".xls"))), None)
        if member is None:
            raise RuntimeError(f"No tabular file found in {names}")
        raw = archive.read(member)
    if member.lower().endswith((".xlsx", ".xls")):
        frame = pd.read_excel(io.BytesIO(raw), dtype=str)
    else:
        frame = pd.read_csv(io.BytesIO(raw), sep="|", dtype=str, encoding="utf-8-sig")
    return frame, names


def norm(values: pd.Series) -> set[str]:
    return set(values.dropna().astype(str).str.strip())


def inspect(name: str, url: str, reference_codes: set[str]) -> dict:
    try:
        frame, archive_files = fetch_table(url)
    except Exception as exc:
        return {"status": "download_or_parse_failed", "error": str(exc)}
    muni_col = next((c for c in ("CD_REFNIS_LVL_4", "CD_REFNIS", "CD_MUN") if c in frame), None)
    if muni_col:
        selected = frame[frame[muni_col].astype(str).str.zfill(5) == COMMUNE].copy()
    else:
        selected = frame.iloc[0:0].copy()
    sector_col = next((c for c in ("CD_SECTOR", "CD_STAT_SECTOR", "CD_SECTEUR") if c in frame), None)
    census_codes = norm(selected[sector_col]) if sector_col else set()
    matched = census_codes & reference_codes
    report = {
        "status": "downloaded",
        "url": url,
        "archive_files": archive_files,
        "row_count_tournai": int(len(selected)),
        "columns": list(frame.columns),
        "municipality_column": muni_col,
        "sector_column": sector_col,
        "sector_count": len(census_codes),
        "reference_sector_count": len(reference_codes),
        "exact_sector_code_matches": len(matched),
        "census_only_sector_codes": sorted(census_codes - reference_codes)[:30],
        "reference_only_sector_codes": sorted(reference_codes - census_codes)[:30],
    }
    for col in ("CD_SEX", "CD_EDU", "CD_AGE", "CD_AGE_GROUP", "CD_AGECLASS", "TX_AGE_DESCR_FR", "TX_EDU_DESCR_FR"):
        if col in selected:
            report[col + "_values"] = sorted(selected[col].dropna().astype(str).unique().tolist())
    for col in ("CD_EDU", "CD_AGE", "CD_AGE_GROUP", "CD_AGECLASS"):
        if col in selected:
            report[col + "_population_totals"] = {
                str(k): int(pd.to_numeric(v, errors="coerce").fillna(0).sum())
                for k, v in selected.groupby(col)["MS_POP"]
            } if "MS_POP" in selected else {}
    report["sample_rows"] = selected.head(8).fillna("").to_dict(orient="records")
    return report


def main() -> None:
    reference = pd.read_csv(DATA / "tournai_sector_reference_2026.csv", dtype=str)
    reference_codes = norm(reference["cd_sector"])
    results = {
        "commune_code": COMMUNE,
        "reference_year": 2026,
        "reference_sector_count": len(reference_codes),
        "sources": {name: inspect(name, url, reference_codes) for name, url in SOURCES.items()},
        "interpretation": "No social data are joined by this inspection. Exact sector-code matches are a prerequisite; any mismatch requires an official crosswalk.",
    }
    REPORT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
