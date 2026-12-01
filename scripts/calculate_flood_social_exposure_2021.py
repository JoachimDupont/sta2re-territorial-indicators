"""Cross official Walloon flood-hazard raster with Census 2021 social groups in Tournai.

The official 2 m raster is sampled by pixel centre in each Statbel 2021 sector.
Social group counts are allocated by the share of valid sector pixels in each
hazard class, assuming uniform distribution within each sector.
"""
from __future__ import annotations
import json, urllib.request, zipfile
from pathlib import Path
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask, geometry_window
from rasterio.windows import transform as window_transform
from shapely.geometry import mapping
from shapely.ops import unary_union

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"site"/"data"
SOCIAL=DATA/"tournai_social_indicators_2021.geojson"
RASTER=ROOT/"data"/"raw"/"flood"/"wallonia_flood_hazard_2020_31370.tif"
URL="https://geoservices.wallonie.be/geotraitement/spwdatadownload/results/68cfc9ff-651a-4757-b792-6bde0e238c2f/ALEA_INOND_2020__ALEA_MAP_GEOTIFF_31370.zip"
GROUPS={"children_under_10":"population_under_10","older_65_plus":"population_65_plus","low_education":"education_low"}
LEVELS=("very_low","low","medium","high")
LABELS={"very_low":"Aléa très faible","low":"Aléa faible","medium":"Aléa moyen","high":"Aléa élevé"}
CODES={101:("overflow","very_low"),110:("overflow","low"),120:("overflow","medium"),130:("overflow","high"),
       201:("runoff","very_low"),210:("runoff","low"),220:("runoff","medium"),230:("runoff","high"),
       301:("combined","very_low"),310:("combined","low"),320:("combined","medium"),330:("combined","high")}
SIMPLE={1:"very_low",10:"low",20:"medium",30:"high"}
def ensure_raster():
 RASTER.parent.mkdir(parents=True,exist_ok=True)
 if RASTER.exists() and RASTER.stat().st_size>1_000_000:return
 req=urllib.request.Request(URL,headers={"User-Agent":"STA2RE-territorial-indicators/1.0"})
 with urllib.request.urlopen(req,timeout=300) as r:raw=r.read()
 import io
 z=zipfile.ZipFile(io.BytesIO(raw))
 bad=z.testzip()
 if bad:raise RuntimeError(f"Archive aléa inondation corrompue: {bad}")
 members=[n for n in z.namelist() if n.lower().endswith((".tif",".tiff"))]
 if not members:raise RuntimeError("Aucun GeoTIFF dans l'archive officielle.")
 member=max(members,key=lambda n:z.getinfo(n).file_size)
 tmp=RASTER.with_suffix(".tif.part")
 with z.open(member) as src,tmp.open("wb") as dst:
  while chunk:=src.read(1024*1024):dst.write(chunk)
 tmp.replace(RASTER)
def count_sector(ds,geom):
 try:win=geometry_window(ds,[mapping(geom)],boundless=False)
 except Exception:return {}
 arr=ds.read(1,window=win,masked=False)
 inside=geometry_mask([mapping(geom)],out_shape=arr.shape,transform=window_transform(win,ds.transform),invert=True,all_touched=False)
 vals=arr[inside]
 if ds.nodata is not None:vals=vals[vals!=ds.nodata]
 vals=vals[vals>=0]
 unique,counts=np.unique(vals,return_counts=True)
 return {int(k):int(v) for k,v in zip(unique,counts)}
def main():
 DATA.mkdir(parents=True,exist_ok=True)
 if not SOCIAL.exists():raise FileNotFoundError(SOCIAL)
 ensure_raster()
 social=gpd.read_file(SOCIAL).to_crs("EPSG:31370")
 required=["sector_code_2021",*GROUPS.values()]
 missing=[c for c in required if c not in social.columns]
 if missing:raise RuntimeError(f"Champs Census manquants: {missing}")
 social["quarter_code_2021"]=social.sector_code_2021.astype(str).str[:7]
 rows=[];observed=set();pixel_area=None;resolution=None
 with rasterio.open(RASTER) as ds:
  if ds.crs is None or ds.crs.to_epsg()!=31370:raise RuntimeError(f"CRS raster attendu EPSG:31370, reçu {ds.crs}")
  pixel_area=abs(ds.transform.a*ds.transform.e-ds.transform.b*ds.transform.d)
  resolution=[abs(float(ds.transform.a)),abs(float(ds.transform.e))]
  print(f"Raster aléa: {ds.width}x{ds.height}, résolution={resolution}, nodata={ds.nodata}",flush=True)
  for n,(_,sector) in enumerate(social.iterrows(),1):
   counts=count_sector(ds,sector.geometry);observed.update(counts)
   unknown=sorted(k for k in counts if k>0 and k not in CODES and k not in SIMPLE)
   if unknown:raise RuntimeError(f"Codes aléa inconnus dans {sector.sector_code_2021}: {unknown}")
   valid=sum(counts.values())
   level_counts={level:0 for level in LEVELS}
   for code,count in counts.items():
    if code in CODES:level_counts[CODES[code][1]]+=count
    elif code in SIMPLE:level_counts[SIMPLE[code]]+=count
   total_hazard=sum(level_counts.values())
   medium_high=level_counts["medium"]+level_counts["high"]
   row={"sector_code_2021":str(sector.sector_code_2021),"quarter_code_2021":str(sector.quarter_code_2021),
        "commune_code":"57081","commune_name":"Tournai","raster_pixels_valid":int(valid),
        "raster_pixels_hazard":int(total_hazard),"flood_raster_coverage_area_km2":valid*pixel_area/1e6,
        "flood_exposed_area_km2":total_hazard*pixel_area/1e6,
        "flood_exposed_pct":100*total_hazard/valid if valid else 0,
        "flood_medium_high_pct":100*medium_high/valid if valid else 0}
   for level in LEVELS:
    row[f"flood_{level}_area_km2"]=level_counts[level]*pixel_area/1e6
    row[f"flood_{level}_share_pct"]=100*level_counts[level]/valid if valid else 0
   for group,col in GROUPS.items():
    pop=float(pd.to_numeric(pd.Series([sector[col]]),errors="coerce").fillna(0).iloc[0])
    row[f"{group}_population_2021"]=pop
    row[f"{group}_exposed_est"]=pop*total_hazard/valid if valid else 0.0
    row[f"{group}_medium_high_exposed_est"]=pop*medium_high/valid if valid else 0.0
    for level in LEVELS:row[f"{group}_{level}_exposed_est"]=pop*level_counts[level]/valid if valid else 0.0
   rows.append(row)
   if n%25==0 or n==len(social):print(f"Secteurs {n}/{len(social)}",flush=True)
 out=pd.DataFrame(rows)
 def aggregate(group,unit_type,unit_id,name):
  row={"unit_type":unit_type,"unit_id":str(unit_id),"unit_name":str(name),"commune_code":"57081","commune_name":"Tournai",
       "sector_count":len(group),"raster_pixels_valid":int(group.raster_pixels_valid.sum()),
       "raster_pixels_hazard":int(group.raster_pixels_hazard.sum()),
       "flood_raster_coverage_area_km2":float(group.flood_raster_coverage_area_km2.sum()),
       "flood_exposed_area_km2":float(group.flood_exposed_area_km2.sum())}
  for col in group.columns:
   if col.endswith(("_population_2021","_exposed_est")) or col.endswith("_area_km2"):
    if col not in row:row[col]=float(group[col].sum())
  valid=row["raster_pixels_valid"];hazard=row["raster_pixels_hazard"]
  row["flood_exposed_pct"]=100*hazard/valid if valid else 0
  mh=sum(row.get(f"flood_{level}_area_km2",0) for level in ("medium","high"))
  row["flood_medium_high_pct"]=100*mh/(valid*pixel_area/1e6) if valid else 0
  for group_name in GROUPS:
   pop=row[f"{group_name}_population_2021"]
   exp=row[f"{group_name}_exposed_est"];mh_exp=row[f"{group_name}_medium_high_exposed_est"]
   row[f"{group_name}_exposed_pct"]=100*exp/pop if pop else None
   row[f"{group_name}_medium_high_exposed_pct"]=100*mh_exp/pop if pop else None
   for level in LEVELS:
    val=row[f"{group_name}_{level}_exposed_est"]
    row[f"{group_name}_{level}_exposed_pct"]=100*val/pop if pop else None
  for level in LEVELS:row[f"flood_{level}_share_pct"]=100*row[f"flood_{level}_area_km2"]/(valid*pixel_area/1e6) if valid else 0
  return row
 summaries=[]
 for q,g in out.groupby("quarter_code_2021",sort=True):summaries.append(aggregate(g,"quartier_statistique",q,q))
 summaries.append(aggregate(out,"commune","57081","Tournai"))
 summary=pd.DataFrame(summaries)
 features=[]
 for unit_type,col in [("quartier_statistique","quarter_code_2021"),("commune",None)]:
  groups=[(str(k),g) for k,g in social.groupby(col,sort=True)] if col else [("57081",social)]
  for unit_id,g in groups:
   match=summary[(summary.unit_type==unit_type)&(summary.unit_id.astype(str)==unit_id)]
   if match.empty:raise RuntimeError(f"Résumé géométrique absent: {unit_type} {unit_id}")
   geom=gpd.GeoSeries(g.geometry,crs=social.crs).to_crs("EPSG:4326")
   features.append({"type":"Feature","geometry":mapping(unary_union(list(geom))),"properties":json.loads(match.iloc[0].to_json())})
 (DATA/"flood_social_exposure_tournai_aggregated_2021.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features},ensure_ascii=False),encoding="utf-8")
 out.to_csv(DATA/"flood_social_exposure_tournai_sectors_2021.csv",index=False)
 summary.to_csv(DATA/"flood_social_exposure_tournai_summary_2021.csv",index=False)
 qa={"commune_code":"57081","commune_name":"Tournai","social_reference_year":2021,"flood_hazard_reference":"ALEA_INOND_2020","sector_count":len(out),
     "quarter_count":int(out.quarter_code_2021.nunique()),"sector_count_without_valid_raster":int((out.raster_pixels_valid==0).sum()),
     "observed_raster_codes":sorted(observed),"raster":{"file":RASTER.name,"resolution_m":resolution,"pixel_area_m2":pixel_area,"crs":"EPSG:31370"},
     "levels":LABELS,"aggregated_geometry_features":len(features),
     "method":{"spatial_basis":"Polygones Statbel Census 2021, EPSG:31370","hazard_source":"SPW Wallonie ALEA_INOND_2020, GeoTIFF officiel 2 m","pixel_rule":"Centre du pixel dans le secteur (all_touched=False)","allocation":"Pour chaque secteur, effectif Census 2021 de chaque groupe multiplié par la part de pixels raster valides classés en aléa; hypothèse de répartition uniforme dans le secteur.","classes":"Aléas très faible, faible, moyen et élevé. Les codes combinant débordement et ruissellement sont comptés une seule fois dans le total.","education":"Faible niveau = NONE + ISCED11_1 + ISCED11_2; inconnus et NAP exclus."},
     "caveats":"Estimations exploratoires et non localisation individuelle. Le raster officiel décrit l'aléa cartographié, pas une prévision d'inondation. Les secteurs environnementaux 2026 ne sont pas modifiés."}
 (DATA/"flood_social_exposure_tournai_qa_2021.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({"qa":qa,"commune":summary.tail(1).round(2).to_dict(orient="records")},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
