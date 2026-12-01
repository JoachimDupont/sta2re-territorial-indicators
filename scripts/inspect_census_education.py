"""Inspect Statbel Census 2021 S11 sector-level education structure."""
from __future__ import annotations

import io
import urllib.request
import zipfile

import pandas as pd

URL = "https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S11.zip"


def main() -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "STA2RE-territorial-indicators/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = response.read()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        print("ARCHIVE_FILES:", names)
        data_name = next((name for name in names if name.lower().endswith((".txt", ".csv"))), None)
        if data_name is None:
            raise RuntimeError("No TXT/CSV data file found in Statbel S11 archive.")
        frame = pd.read_csv(archive.open(data_name), sep="|", dtype=str, encoding="utf-8-sig")
    required = {"CD_REFNIS_LVL_4", "CD_SECTOR", "CD_SEX", "CD_EDU", "MS_POP"}
    missing = required - set(frame.columns)
    if missing:
        raise RuntimeError(f"S11 schema changed; missing {sorted(missing)}; columns={list(frame.columns)}")
    tournai = frame[frame["CD_REFNIS_LVL_4"].astype(str).str.zfill(5) == "57081"].copy()
    print("TOURNAI_ROWS:", len(tournai))
    print("TOURNAI_SECTOR_COUNT:", tournai["CD_SECTOR"].nunique())
    for column in ("CD_SEX", "TX_SEX_DESCR_FR", "CD_EDU", "TX_EDU_DESCR_FR"):
        if column in tournai:
            print(f"TOURNAI_{column}_VALUES:", sorted(tournai[column].dropna().unique().tolist()))
    print("TOURNAI_SAMPLE:")
    print(tournai.head(15).to_string(index=False))


if __name__ == "__main__":
    main()
