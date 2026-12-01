"""Inspect the official Statbel Census 2021 S11 sector education file."""
from __future__ import annotations

import io
import urllib.request
import zipfile

URL = "https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S11.zip"


def main() -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "STA2RE-territorial-indicators/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = response.read()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        print("ARCHIVE_FILES:", names)
        for name in names:
            if name.lower().endswith((".txt", ".csv")):
                raw = archive.read(name)
                for encoding in ("utf-8-sig", "cp1252", "latin-1"):
                    try:
                        sample = raw.decode(encoding)
                        break
                    except UnicodeDecodeError:
                        continue
                print("DATA_FILE:", name, "ENCODING:", encoding)
                print("HEADER_AND_SAMPLE:")
                print("\\n".join(sample.splitlines()[:8]))
                return
    raise RuntimeError("No TXT/CSV data file found in the Statbel S11 archive.")


if __name__ == "__main__":
    main()
