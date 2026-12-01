"""Cross official road-noise exposure with Census 2021 social groups in Tournai.

Uses official Statbel 2021 social polygons, not the 2026 environmental sectors.
Noise polygons are intersected by class; group counts are allocated by the
within-sector area share, assuming uniform distribution inside each sector.
"""
from __future__ import annotations
import json, re, zipfile, urllib.request
from pathlib import Path
import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
from shapely.ops import unary_union

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"site"/"data"
SOCIAL=DATA/"tournai_social_indicators_2021.geojson"
GPKG=ROOT/"data"/"raw"/"noise"/"road_noise_2022.gpkg"
URL="https://geoservices.wallonie.be/geotraitement/spwdatadownload/results/c99a0b95-33d1-47ec-b5e8-f5101a50e5c1/BRUIT_MROAD_2022_GEOPACKAGE_3812.zip"
GROUPS={"children_under_10":"population_under_10","older_65_plus":"population_65_plus","low_education":"education_low"}
INDICES={"lden":{"layer":"BRUIT_MROAD_2022__LDEN","threshold":55},"lnight":{"layer":"BRUIT_MROAD_2022__LNIGHT","threshold":50}}

def download(url):
 req=urllib.request.Request(url,headers={"User-Agent":"STA2RE-territorial-indicators/1.0"})
 with urllib.request.urlopen(req,timeout=240) as r:return r.read()

def ensure_source():
 GPKG.parent.mkdir(parents=True,exist_ok=True)
 if GPKG.exists() and GPKG.stat().st_size>1_000_000:return
 raw=download(URL)
 import io
 z=zipfile.ZipFile(io.BytesIO(raw))
 bad=z.testzip()
 if bad:raise RuntimeError(f"Archive bruit routier corrompue: {bad}")
 members=[n for n in z.namelist() if n.lower().endswith(".gpkg")]
 if len(members)!=1:raise RuntimeError(f"GeoPackage attendu unique, trouvé: {members}")
 with z.open(members[0]) as src,GPKG.open("wb") as dst:
  while chunk:=src.read(1024*1024):dst.write(chunk)

def class_lower(code):
 m=re.search(r"(?:Lden|Lnight)(\d{2})",str(code),re.I)
 if m:return int(m.group(1))
 m=re.search(r"GreaterThan(\d+)",str(code),re.I)
 if m:return int(m.group(1))
 raise RuntimeError(f"Classe sonore non reconnue: {code}")

def load_noise(index, sectors):
 layer=INDICES[index]["layer"]
 layers=[str(x[0]) for x in pyogrio.list_layers(GPKG)]
 if layer not in layers:raise RuntimeError(f"Couche {layer} absente; disponibles: {layers}")
 bounds=sectors.to_crs("EPSG:3812").total_bounds
 frame=gpd.read_file(GPKG,layer=layer,columns=["CATEGORY_CODE","CATEGORY_DESCFR"],bbox=tuple(map(float,bounds)))
 if frame.empty:raise RuntimeError(f"Aucun polygone bruit routier {index} à Tournai")
 if frame.crs is None:frame=frame.set_crs("EPSG:3812")
 frame=frame.to_crs("EPSG:31370")
 frame=frame[frame.geometry.notna()&~frame.geometry.is_empty].copy()
 frame["_code"]=frame.CATEGORY_CODE.astype(str)
 categories=[]
 for code,grp in frame.groupby("_code",sort=False):
  labels=grp.CATEGORY_DESCFR.dropna().astype(str).unique().tolist() if "CATEGORY_DESCFR" in grp else []
  categories.append({"code":code,"lower_db":class_lower(code),"label":labels[0] if labels else code})
 categories.sort(key=lambda x:(x["lower_db"],x["code"]))
 return frame,categories

def build_index(social,index):
 noise,categories=load_noise(index,social)
 threshold=INDICES[index]["threshold"]

 # Expensive topology unions are performed once per noise class for the whole
 # Tournai extract, not repeatedly for every sector.
 class_geometries={}
 for cat in categories:
  parts=noise.loc[noise["_code"]==cat["code"],"geometry"]
  if len(parts):
   class_geometries[cat["code"]]=unary_union(list(parts))
  else:
   class_geometries[cat["code"]]=None

 all_union=unary_union([g for g in class_geometries.values() if g is not None])
 high_union=unary_union([
  class_geometries[c["code"]] for c in categories
  if c["lower_db"]>=threshold and class_geometries.get(c["code"]) is not None
 ]) if any(c["lower_db"]>=threshold and class_geometries.get(c["code"]) is not None for c in categories) else None

 rows=[]
 for _,sector in social.iterrows():
  geom=sector.geometry
  area=float(geom.area)
  all_area=float(geom.intersection(all_union).area) if all_union is not None else 0.0
  high_area=float(geom.intersection(high_union).area) if high_union is not None else 0.0
  row={"sector_code_2021":str(sector.sector_code_2021),
       "quarter_code_2021":str(sector.sector_code_2021)[:7],
       "commune_code":"57081","commune_name":"Tournai",
       f"road_noise_{index}_sector_area_km2":area/1e6,
       f"road_noise_{index}_area_exposed_km2":all_area/1e6,
       f"road_noise_{index}_exposed_pct":100*all_area/area if area else 0,
       f"road_noise_{index}_threshold_db":threshold,
       f"road_noise_{index}_threshold_area_km2":high_area/1e6,
       f"road_noise_{index}_threshold_pct":100*high_area/area if area else 0}
  row[f"road_noise_{index}_exposed_share"]=all_area/area if area else 0
  row[f"road_noise_{index}_threshold_share"]=high_area/area if area else 0
  for i,cat in enumerate(categories,1):
   class_geom=class_geometries.get(cat["code"])
   class_area=float(geom.intersection(class_geom).area) if class_geom is not None else 0.0
   row[f"road_noise_{index}_class_{i}_area_km2"]=class_area/1e6
   row[f"road_noise_{index}_class_{i}_label"]=cat["label"]
   row[f"road_noise_{index}_class_{i}_lower_db"]=cat["lower_db"]
  for group,col in GROUPS.items():
   pop=float(pd.to_numeric(pd.Series([sector[col]]),errors="coerce").fillna(0).iloc[0])
   row[f"{group}_population_2021"]=pop
   row[f"{group}_exposed_est"]=pop*row[f"road_noise_{index}_exposed_share"]
   row[f"{group}_threshold_exposed_est"]=pop*row[f"road_noise_{index}_threshold_share"]
  rows.append(row)
 return pd.DataFrame(rows),categories

def aggregate(rows,unit_type,unit_id,name):
 r={"unit_type":unit_type,"unit_id":str(unit_id),"unit_name":str(name),"commune_code":"57081","commune_name":"Tournai","sector_count":len(rows)}
 for col in rows.columns:
  if col in ("sector_code_2021","quarter_code_2021","commune_code","commune_name"):continue
  if pd.api.types.is_numeric_dtype(rows[col]) and not col.endswith(("_share","_threshold_db","_lower_db")):r[col]=float(rows[col].sum())
 for index in INDICES:
  area=r.get(f"road_noise_{index}_sector_area_km2",0)
  exposed_area=r.get(f"road_noise_{index}_area_exposed_km2",0)
  threshold_area=r.get(f"road_noise_{index}_threshold_area_km2",0)
  r[f"road_noise_{index}_exposed_pct"]=100*exposed_area/area if area else None
  r[f"road_noise_{index}_threshold_pct"]=100*threshold_area/area if area else None
  for group in GROUPS:
   pop=r.get(f"{group}_population_2021",0)
   exp=r.get(f"{group}_exposed_est",0)
   high=r.get(f"{group}_threshold_exposed_est",0)
   r[f"{group}_exposed_pct"]=100*exp/pop if pop else None
   r[f"{group}_threshold_exposed_pct"]=100*high/pop if pop else None
 return r

def main():
 if not SOCIAL.exists():raise FileNotFoundError(SOCIAL)
 ensure_source()
 social=gpd.read_file(SOCIAL).to_crs("EPSG:31370")
 if social.empty:raise RuntimeError("Géométries sociales Census 2021 absentes.")
 social["quarter_code_2021"]=social.sector_code_2021.astype(str).str[:7]
 all_frames=[];metadata={}
 for index in INDICES:
  frame,categories=build_index(social,index)
  all_frames.append(frame);metadata[index]=categories
 out=all_frames[0]
 for frame in all_frames[1:]:out=out.merge(frame,on=["sector_code_2021","quarter_code_2021","commune_code","commune_name"],how="inner",validate="one_to_one")
 out.to_csv(DATA/"road_noise_social_exposure_tournai_sectors_2021.csv",index=False)
 summaries=[]
 for q,g in out.groupby("quarter_code_2021",sort=True):
  summaries.append(aggregate(g,"quartier_statistique",q,q))
 summaries.append(aggregate(out,"commune","57081","Tournai"))
 summary=pd.DataFrame(summaries)
 summary.to_csv(DATA/"road_noise_social_exposure_tournai_summary_2021.csv",index=False)
 from shapely.geometry import mapping
 from shapely.ops import unary_union
 features=[]
 for unit_type,col in [("quartier_statistique","quarter_code_2021"),("commune",None)]:
  groups=[(str(k),g) for k,g in social.groupby(col,sort=True)] if col else [("57081",social)]
  for unit_id,g in groups:
   match=summary[(summary.unit_type==unit_type)&(summary.unit_id.astype(str)==unit_id)]
   if match.empty:raise RuntimeError(f"Géométrie sans agrégat: {unit_type} {unit_id}")
   geom=gpd.GeoSeries(g.geometry,crs=social.crs).to_crs(4326)
   features.append({"type":"Feature","geometry":mapping(unary_union(list(geom))),"properties":json.loads(match.iloc[0].to_json())})
 (DATA/"road_noise_social_exposure_tournai_aggregated_2021.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features},ensure_ascii=False),encoding="utf-8")
 qa={"commune_code":"57081","commune_name":"Tournai","social_reference_year":2021,"noise_reference_year":2022,"noise_observation_year":2021,"source":"https://geoportail.wallonie.be/catalogue/c99a0b95-33d1-47ec-b5e8-f5101a50e5c1.html","source_geopackage":"BRUIT_MROAD_2022_GEOPACKAGE_3812.zip","sector_count":len(out),"quarter_count":int(out.quarter_code_2021.nunique()),"aggregated_geometry_features":len(features),"indices":{k:{"threshold_db":INDICES[k]["threshold"],"categories":metadata[k],"exposed_area_km2":float(out[f"road_noise_{k}_area_exposed_km2"].sum()),"threshold_area_km2":float(out[f"road_noise_{k}_threshold_area_km2"].sum())} for k in INDICES},"method":{"spatial_basis":"Polygones officiels Statbel Census 2021, EPSG:31370","noise_source":"SPW-Wallonie bruit stratégique routier 2022, observation 2021; couches Lden et Lnight","allocation":"Pour chaque secteur social 2021, effectif du groupe × part de la surface du secteur intersectée par l'union des polygones de bruit routier. Répartition uniforme supposée dans le secteur.","thresholds":"Lden ≥55 dB; Lnight ≥50 dB. Les classes officielles restent disponibles séparément dans les sorties.","education":"Faible niveau = NONE + ISCED11_1 + ISCED11_2; inconnus et NAP exclus du total de référence.","aggregation":"Somme des estimations par secteur vers les quartiers statistiques 2021 puis la commune de Tournai; géométries dissoutes et exportées en EPSG:4326."},"caveats":"Estimations surfaciques, pas de géolocalisation individuelle. Les secteurs Census 2021 restent indépendants des référentiels environnementaux 2026. Un secteur sans polygone social officiel est absent de cette analyse spatiale."}
 (DATA/"road_noise_social_exposure_tournai_qa_2021.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({"qa":qa,"summary":summary.round(2).to_dict(orient="records")},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
