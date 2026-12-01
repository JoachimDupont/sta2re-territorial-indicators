"""Estimate social-group exposure to AWAC urban heat islands in Tournai.

Census 2021 population groups are allocated within their own 2021 statistical
sector polygons in proportion to the share of ICU raster pixels (pixel-centre
method). Environmental 2026 sector IDs/geometries are not used.
"""
from __future__ import annotations
import io, json, urllib.request, zipfile
from pathlib import Path
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask, geometry_window
from rasterio.windows import transform as window_transform
from shapely.geometry import mapping

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"site"/"data"
SOCIAL=DATA/"tournai_social_indicators_2021.geojson"
RASTER_URL="https://geoservices.wallonie.be/geotraitement/spwdatadownload/results/4073341b-8587-4d71-bf07-b1f07c678b9d/AWAC_ALEAS_CHALEUR_ICU_GEOTIFF_31370.zip"
GROUPS={
 "children_under_10":"population_under_10",
 "older_65_plus":"population_65_plus",
 "low_education":"education_low",
}
def download(url):
 req=urllib.request.Request(url,headers={"User-Agent":"STA2RE-territorial-indicators/1.0"})
 with urllib.request.urlopen(req,timeout=180) as r: return r.read()
def locate_quarter_column(gdf):
 for c in ["cd_quarter","CD_QUARTER","cd_quartier","CD_QUARTIER","cd_quarter_stat","CD_QUARTER_STAT"]:
  if c in gdf.columns: return c
 # Statbel sector identifiers start with the statistical quarter identifier
 # (municipality + district letter); validate that the prefix is populated.
 if "sector_code_2021" in gdf.columns:
  return None
 raise RuntimeError("Champ de secteur Census 2021 absent.")
def count_classes(ds, geom):
 try: win=geometry_window(ds,[mapping(geom)],boundless=False)
 except Exception: return (0,0,0)
 arr=ds.read(1,window=win,masked=False)
 inside=geometry_mask([mapping(geom)],out_shape=arr.shape,
  transform=window_transform(win,ds.transform),invert=True,all_touched=False)
 vals=arr[inside]
 return tuple(int(np.count_nonzero(vals==v)) for v in (0,1,2))
def main():
 DATA.mkdir(parents=True,exist_ok=True)
 if not SOCIAL.exists(): raise FileNotFoundError(SOCIAL)
 social=gpd.read_file(SOCIAL)
 required=["sector_code_2021",*GROUPS.values()]
 missing=[c for c in required if c not in social.columns]
 if missing: raise RuntimeError(f"Champs Census manquants: {missing}")
 social=social.to_crs("EPSG:31370")
 qcol=locate_quarter_column(social)
 if qcol:
  social["quarter_code_2021"]=social[qcol].astype(str)
 else:
  # Official Statbel sector code hierarchy: municipality + district letter + quarter digit.
  social["quarter_code_2021"]=social["sector_code_2021"].astype(str).str[:7]
 if social["quarter_code_2021"].isna().any(): raise RuntimeError("Codes quartiers 2021 manquants.")
 raw=download(RASTER_URL); z=zipfile.ZipFile(io.BytesIO(raw))
 tifs=[n for n in z.namelist() if n.lower().endswith((".tif",".tiff"))]
 if not tifs: raise RuntimeError("Aucun GeoTIFF trouvé dans l'archive ICU AWAC.")
 preferred=[n for n in tifs if Path(n).name.upper()=="ICU_PRESENCE.TIF"]
 if not preferred: preferred=[n for n in tifs if "ICU_PRESENCE" in Path(n).name.upper()]
 raster_member=preferred[0] if preferred else tifs[0]
 raster_bytes=z.read(raster_member)
 rows=[]
 pixel_class_counts={"0":0,"1":0,"2":0}
 with rasterio.MemoryFile(raster_bytes) as mem:
  with mem.open() as ds:
   if ds.crs is None or ds.crs.to_epsg()!=31370: raise RuntimeError(f"CRS ICU inattendu: {ds.crs}")
   pixel_area=abs(ds.transform.a*ds.transform.e-ds.transform.b*ds.transform.d)
   for _,r in social.iterrows():
    n0,n1,n2=count_classes(ds,r.geometry)
    pixel_class_counts["0"]+=n0; pixel_class_counts["1"]+=n1; pixel_class_counts["2"]+=n2
    covered=n0+n1+n2
    share=(n1+n2)/covered if covered else 0.0
    very=n1/covered if covered else 0.0
    intense=n2/covered if covered else 0.0
    row={
     "sector_code_2021":str(r["sector_code_2021"]),
     "quarter_code_2021":str(r["quarter_code_2021"]),
     "commune_code":"57081","commune_name":"Tournai",
     "raster_pixels_covered":covered,
     "icu_raster_coverage_area_km2":covered*pixel_area/1e6,
     "icu_share_pct":share*100,
     "icu_very_intense_share_pct":very*100,
     "icu_intense_share_pct":intense*100,
    }
    for label,col in GROUPS.items():
     total=float(pd.to_numeric(pd.Series([r[col]]),errors="coerce").fillna(0).iloc[0])
     row[f"{label}_population_2021"]=total
     row[f"{label}_exposed_est"]=total*share
     row[f"{label}_very_intense_exposed_est"]=total*very
     row[f"{label}_intense_exposed_est"]=total*intense
    rows.append(row)
 out=pd.DataFrame(rows)
 # Sectors without a usable raster footprint remain in the table with zero
 # exposure estimate and are counted separately in QA.
 def aggregate(group,unit_type,unit_id,name):
  row={"unit_type":unit_type,"unit_id":str(unit_id),"unit_name":str(name),
       "commune_code":"57081","commune_name":"Tournai",
       "sector_count":int(len(group)),
       "raster_pixels_covered":int(group.raster_pixels_covered.sum()),
       "icu_raster_coverage_area_km2":float(group.icu_raster_coverage_area_km2.sum())}
  covered_area=group.icu_raster_coverage_area_km2.sum()
  for label in GROUPS:
   total=group[f"{label}_population_2021"].sum()
   exp=group[f"{label}_exposed_est"].sum()
   very=group[f"{label}_very_intense_exposed_est"].sum()
   intense=group[f"{label}_intense_exposed_est"].sum()
   row[f"{label}_population_2021"]=float(total)
   row[f"{label}_exposed_est"]=float(exp)
   row[f"{label}_exposed_pct"]=float(exp/total*100) if total else None
   row[f"{label}_very_intense_exposed_est"]=float(very)
   row[f"{label}_intense_exposed_est"]=float(intense)
  row["icu_share_pct"]=float(
   (group.icu_share_pct*group.icu_raster_coverage_area_km2).sum()/covered_area
  ) if covered_area else None
  return row
 summaries=[]
 for q,g in out.groupby("quarter_code_2021",dropna=False):
  summaries.append(aggregate(g,"quartier_statistique",q,q))
 summaries.append(aggregate(out,"commune","57081","Tournai"))
 summary=pd.DataFrame(summaries)
 # Build genuinely dissolved quarter and commune geometries. Keeping each
 # sector polygon as a MultiPolygon part would leave internal sector borders
 # visible and make the higher-scale map look unaggregated.
 from shapely.ops import unary_union
 aggregate_features=[]
 for unit_type, group_col in [("quartier_statistique","quarter_code_2021"),("commune",None)]:
  if group_col:
   grouped=[(str(key),group) for key,group in social.groupby(group_col,dropna=False)]
  else:
   grouped=[("57081",social)]
  for unit_id,geom_group in grouped:
   match=summary[(summary.unit_type==unit_type)&(summary.unit_id.astype(str)==unit_id)]
   if match.empty:
    raise RuntimeError(f"Résumé absent pour {unit_type} {unit_id}")
   properties=json.loads(match.iloc[0].to_json())
   # The analysis uses EPSG:31370, but Leaflet GeoJSON must be exported in WGS84.
   geometry_wgs84=gpd.GeoSeries(geom_group.geometry,crs=social.crs).to_crs("EPSG:4326")
   geometry=unary_union(list(geometry_wgs84))
   aggregate_features.append({"type":"Feature","geometry":mapping(geometry),"properties":properties})
 aggregate_geojson={"type":"FeatureCollection","name":"icu_social_exposure_tournai_aggregated_2021","features":aggregate_features}
 (DATA/"icu_social_exposure_tournai_aggregated_2021.geojson").write_text(
  json.dumps(aggregate_geojson,ensure_ascii=False),encoding="utf-8"
 )
 # Publish sector and summary tables; leave all source environmental files untouched.
 out.to_csv(DATA/"icu_social_exposure_tournai_sectors_2021.csv",index=False)
 summary.to_csv(DATA/"icu_social_exposure_tournai_summary_2021.csv",index=False)
 qa={
  "commune_code":"57081","commune_name":"Tournai",
  "social_reference_year":2021,"icu_raster_updated":"2024-11-14",
  "sector_count":int(len(out)),"quarter_count":int(out.quarter_code_2021.nunique()),
  "sector_count_without_raster_pixels":int((out.raster_pixels_covered==0).sum()),
  "raster_member":raster_member,
  "raster_pixel_class_counts":pixel_class_counts,
  "census_totals":{label:float(out[f"{label}_population_2021"].sum()) for label in GROUPS},
  "exposed_estimates":{label:float(out[f"{label}_exposed_est"].sum()) for label in GROUPS},
  "aggregated_geometry_features":int(len(aggregate_features)),
  "aggregation_geometry_method":"Dissolved sector geometries using shapely unary_union, independently for each Census 2021 statistical quarter and Tournai commune.",
  "method":{
   "spatial_basis":"Official Statbel Census 2021 statistical-sector polygons, EPSG:31370",
   "icu_source":"SPW-AWAC / ISSeP ICU_PRESENCE GeoTIFF, raster updated 2024-11-14",
   "pixel_classes":{"0":"Pas d'ICU","1":"ICU très intense","2":"ICU intense"},
   "pixel_inclusion":"pixel centre inside each 2021 sector polygon (all_touched=False)",
   "allocation":"Within each 2021 sector, each social-group count is multiplied by the share of covered ICU raster pixels classified 1 or 2. This assumes a uniform distribution of each group within the sector.",
   "aggregation":"Sector estimates summed to 2021 statistical quarter and Tournai municipality; percentages use the corresponding Census 2021 group total.",
   "education":"Low education = NONE + ISCED11_1 + ISCED11_2; unknown and not-applicable categories excluded.",
   "caveats":"Estimates, not individual geolocations. The raster has approximately 83.5 m pixels. Sector without geometry is not included in spatial estimates. No 2026 environmental sector reference was modified."
  }
 }
 (DATA/"icu_social_exposure_tournai_qa_2021.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({"qa":qa,"summary":summary.round(2).to_dict(orient="records")},ensure_ascii=False,indent=2))
if __name__=="__main__": main()
