"""Build a Tournai sector-level environmental/social reference table.

The CI workflow also inspects the official Census 2021 S11 source before building.

The environmental indicators are joined from the five existing sector GeoJSONs.
This step deliberately does not fabricate sector-level age or education data:
those fields are documented in the QA file until an official compatible source
is found. Geometry and all sector-level numeric indicator fields are retained.
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "site" / "data"
OUT_GEOJSON = DATA / "tournai_sector_reference_2026.geojson"
OUT_CSV = DATA / "tournai_sector_reference_2026.csv"
OUT_QA = DATA / "tournai_sector_reference_qa_2026.json"
COMMUNE_CODE = "57081"

SOURCES = {
    "icu": "icu_exposure_sectors_2026.geojson",
    "road_noise": "road_noise_tournai_sectors_2026.geojson",
    "rail_noise": "rail_noise_tournai_sectors_2026.geojson",
    "flood": "flood_exposure_tournai_sectors_2026.geojson",
    "fire": "fire_exposure_tournai_sectors_2026.geojson",
}

IDENTITY_FIELDS = {
    "unit_type", "unit_id", "municipality_code", "municipality_name",
    "sector_name", "cd_sector", "cd_quarter", "statistical_quarter_code",
    "population_total", "population_sector_mapped", "population_unmapped",
}


def read_source(prefix: str, filename: str) -> gpd.GeoDataFrame:
    path = DATA / filename
    if not path.exists():
        raise FileNotFoundError(f"Missing sector dataset: {path}")
    frame = gpd.read_file(path)
    if "unit_id" not in frame.columns:
        raise ValueError(f"{filename}: missing unit_id; fields={list(frame.columns)}")
    frame["unit_id"] = frame["unit_id"].astype(str)
    frame = frame[frame.get("unit_type", "secteur_statistique") == "secteur_statistique"].copy()
    frame = frame[frame.get("municipality_code", "").astype(str) == COMMUNE_CODE].copy()
    if frame.empty:
        raise ValueError(f"{filename}: no sector records for Tournai ({COMMUNE_CODE})")
    if frame["unit_id"].duplicated().any():
        raise ValueError(f"{filename}: duplicate sector unit_id values")
    keep = ["unit_id"]
    for column in frame.columns:
        if column in IDENTITY_FIELDS or column == frame.geometry.name:
            continue
        if pd.api.types.is_numeric_dtype(frame[column]) or column.endswith("_label"):
            keep.append(column)
    return frame[keep].rename(
        columns={column: f"{prefix}_{column}" for column in keep if column != "unit_id"}
    )


def main() -> None:
    base = gpd.read_file(DATA / SOURCES["fire"])
    base["unit_id"] = base["unit_id"].astype(str)
    base = base[
        (base["unit_type"] == "secteur_statistique")
        & (base["municipality_code"].astype(str) == COMMUNE_CODE)
    ].copy()
    if base.empty:
        raise ValueError("The fire sector dataset contains no Tournai sectors.")
    if base["unit_id"].duplicated().any():
        raise ValueError("Duplicate sector identifiers in base layer.")

    # Keep one canonical set of geography/population attributes from the common
    # Statbel-derived sector layer embedded in the hazard outputs.
    wanted = [
        c for c in (
            "unit_type", "unit_id", "municipality_code", "municipality_name",
            "sector_name", "cd_sector", "cd_quarter", "statistical_quarter_code",
            "population_total", "population_sector_mapped", "population_unmapped",
        ) if c in base.columns
    ]
    if "population_total" not in wanted:
        raise ValueError("Base sector layer has no population_total field.")
    result = base[wanted + [base.geometry.name]].copy()
    # Area must be calculated in a metric projected CRS, not longitude/latitude.
    result["area_km2"] = result.to_crs("EPSG:31370").geometry.area / 1_000_000

    source_counts = {}
    missing_by_source = {}
    for prefix, filename in SOURCES.items():
        source = read_source(prefix, filename)
        source_counts[prefix] = int(len(source))
        missing = sorted(set(result["unit_id"]) - set(source["unit_id"]))
        extra = sorted(set(source["unit_id"]) - set(result["unit_id"]))
        missing_by_source[prefix] = {"missing_sector_ids": missing, "extra_sector_ids": extra}
        if missing or extra:
            raise ValueError(
                f"Sector mismatch for {prefix}: missing={len(missing)}, extra={len(extra)}. "
                "Refusing an incomplete environmental crosswalk."
            )
        if prefix == "fire":
            continue  # fire layer is the canonical base and already contains its own metrics
        result = result.merge(source, on="unit_id", how="left", validate="one_to_one")

    # Environmental columns are preserved as supplied; no composite hazard score.
    result = gpd.GeoDataFrame(result, geometry=base.geometry.name, crs=base.crs)
    result = result.sort_values("unit_id").reset_index(drop=True)
    result.to_file(OUT_GEOJSON, driver="GeoJSON")
    result.drop(columns=result.geometry.name).to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    qa = {
        "commune": "Tournai",
        "municipality_code": COMMUNE_CODE,
        "reference_year_population": 2026,
        "geographic_unit": "secteur_statistique",
        "sector_count": int(len(result)),
        "population_total": int(pd.to_numeric(result["population_total"]).sum()),
        "area_total_km2": float(result["area_km2"].sum()),
        "sources": SOURCES,
        "source_sector_counts": source_counts,
        "sector_join_validation": missing_by_source,
        "social_data_status": {
            "population_total": {
                "status": "available_at_sector_level",
                "year": 2026,
                "source": "Statbel - Population by Statistical sector",
            },
            "population_under_10": {
                "status": "not_yet_available_at_verified_sector_level",
                "note": "Do not derive from age bands that cross age 10.",
            },
            "population_65_plus": {
                "status": "not_yet_available_at_verified_sector_level",
                "note": "WalStat age groups are identified at statistical-quarter level; use only as an explicitly coarser fallback.",
            },
            "educational_attainment": {
                "status": "official_sector_level_dataset_verified_not_yet_joined",
                "reference": "Statbel Census 2021, Population by statistical sector of residence, sex and educational attainment (S11)",
                "download": "https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S11.zip",
                "note": "Sector-level data exists; ingestion and harmonisation with the 2026 sector geography remain to be implemented.",
            },
        },
        "method": (
            "One-to-one join of existing sector-level environmental datasets on unit_id. "
            "Population and area are retained at sector level. No social values are "
            "disaggregated from quarters or communes. Environmental hazard families "
            "remain separate; no composite risk score is calculated."
        ),
    }
    OUT_QA.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(qa, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
