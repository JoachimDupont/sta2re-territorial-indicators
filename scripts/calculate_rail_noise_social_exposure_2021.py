"""Cross official rail-noise exposure with Census 2021 social groups in Tournai.

Uses official Statbel 2021 social polygons, not the 2026 environmental sectors.
Noise polygons are rasterized once on a local 10 m grid; group counts are
allocated by each sector's exposed-pixel share, assuming uniform distribution.
"""
from __future__ import annotations
import json, re, zipfile, urllib.request
from pathlib import Path
import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"site"/"data"
SOCIAL=DATA/"tournai_social_indicators_2021.geojson"
GPKG=ROOT/"data"/"raw"/"noise"/"rail_noise_2022.gpkg"
URL="https://geoservices.wallonie.be/geotraitement/spwdatadownload/results/ce880380-2b83-467c-88b7-cfea74e4f255/BRUIT_MRAIL_2022_GEOPACKAGE_3812.zip"
GROUPS={"children_under_10":"population_under_10","older_65_plus":"population_65_plus","low_education":"education_low"}
INDICES={"lden":{"layer":"BRUIT_MRAIL_2022__LDEN","threshold":55}}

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

def build_index(social,index,resolution_m=10):
 noise,categories=load_noise(index,social)
 threshold=INDICES[index]["threshold"]

 # Rasterize once on a common 10 m grid. This replaces repeated vector
 # unions/intersections for every social sector and scales to many communes.
 sectors=social.sort_values("sector_code_2021").reset_index(drop=True).copy()
 sector_ids={str(code):i+1 for i,code in enumerate(sectors.sector_code_2021)}
 bounds=sectors.total_bounds
 xmin=np.floor(bounds[0]/resolution_m)*resolution_m
 ymin=np.floor(bounds[1]/resolution_m)*resolution_m
 xmax=np.ceil(bounds[2]/resolution_m)*resolution_m
 ymax=np.ceil(bounds[3]/resolution_m)*resolution_m
 width=int(round((xmax-xmin)/resolution_m))
 height=int(round((ymax-ymin)/resolution_m))
 transform=from_origin(xmin,ymax,resolution_m,resolution_m)
 out_shape=(height,width)

 # Sector IDs are burned into the same grid; pixels are assigned by centre.
 sector_shapes=((geom,sector_ids[str(code)]) for geom,code in zip(sectors.geometry,sectors.sector_code_2021))
 sector_grid=rasterize(sector_shapes,out_shape=out_shape,transform=transform,
                       fill=0,dtype="int32",all_touched=False)

 # A pixel belongs to its highest overlapping Lden class, avoiding double
 # counting. Categories are burned from low to high threshold.
 cat_id={cat["code"]:i+1 for i,cat in enumerate(categories)}
 noise_order=noise.assign(_class_id=noise["_code"].map(cat_id)).sort_values("_class_id")
 noise_shapes=((geom,int(class_id)) for geom,class_id in zip(noise_order.geometry,noise_order["_class_id"])
               if geom is not None and not geom.is_empty)
 noise_grid=rasterize(noise_shapes,out_shape=out_shape,transform=transform,
                      fill=0,dtype="uint8",all_touched=False)

 n_sectors=len(sectors)
 n_classes=len(categories)
 sector_pixels=np.bincount(sector_grid.ravel(),minlength=n_sectors+1)
 combined=(sector_grid.astype(np.int64)*(n_classes+1)+noise_grid.astype(np.int64)).ravel()
 class_counts=np.bincount(combined,minlength=(n_sectors+1)*(n_classes+1)).reshape(n_sectors+1,n_classes+1)
 exposed_pixels=class_counts[:,1:].sum(axis=1)
 threshold_class_ids=[cat_id[c["code"]] for c in categories if c["lower_db"]>=threshold]
 threshold_pixels=class_counts[:,threshold_class_ids].sum(axis=1) if threshold_class_ids else np.zeros(n_sectors+1,dtype=np.int64)
 pixel_area=resolution_m*resolution_m

 rows=[]
 for pos,sector in sectors.iterrows():
  sid=pos+1
  denom=int(sector_pixels[sid])
  all_count=int(exposed_pixels[sid])
  high_count=int(threshold_pixels[sid])
  all_share=all_count/denom if denom else 0.0
  high_share=high_count/denom if denom else 0.0
  row={"sector_code_2021":str(sector.sector_code_2021),
       "quarter_code_2021":str(sector.sector_code_2021)[:7],
       "commune_code":"57081","commune_name":"Tournai",
       f"rail_noise_{index}_sector_area_km2":float(sector.geometry.area)/1e6,
       f"rail_noise_{index}_area_exposed_km2":all_count*pixel_area/1e6,
       f"rail_noise_{index}_exposed_pct":100*all_share,
       f"rail_noise_{index}_threshold_db":threshold,
       f"rail_noise_{index}_threshold_area_km2":high_count*pixel_area/1e6,
       f"rail_noise_{index}_threshold_pct":100*high_share,
       f"rail_noise_{index}_exposed_share":all_share,
       f"rail_noise_{index}_threshold_share":high_share,
       "raster_pixel_count_sector":denom}
  for i,cat in enumerate(categories,1):
   class_count=int(class_counts[sid,i])
   row[f"rail_noise_{index}_class_{i}_area_km2"]=class_count*pixel_area/1e6
   row[f"rail_noise_{index}_class_{i}_label"]=cat["label"]
   row[f"rail_noise_{index}_class_{i}_lower_db"]=cat["lower_db"]
  for group,col in GROUPS.items():
   pop=float(pd.to_numeric(pd.Series([sector[col]]),errors="coerce").fillna(0).iloc[0])
   row[f"{group}_population_2021"]=pop
   row[f"{group}_exposed_est"]=pop*all_share
   row[f"{group}_threshold_exposed_est"]=pop*high_share
  rows.append(row)
 grid_meta={"resolution_m":resolution_m,"width":width,"height":height,
            "pixel_area_m2":pixel_area,"crs":"EPSG:31370",
            "pixel_rule":"centre","overlap_rule":"highest Lden class wins"}
 return pd.DataFrame(rows),categories,grid_meta

def aggregate(rows,unit_type,unit_id,name):
 r={"unit_type":unit_type,"unit_id":str(unit_id),"unit_name":str(name),"commune_code":"57081","commune_name":"Tournai","sector_count":len(rows)}
 for col in rows.columns:
  if col in ("sector_code_2021","quarter_code_2021","commune_code","commune_name"):continue
  if pd.api.types.is_numeric_dtype(rows[col]) and not col.endswith(("_share","_threshold_db","_lower_db")):r[col]=float(rows[col].sum())
 for index in INDICES:
  area=r.get(f"rail_noise_{index}_sector_area_km2",0)
  exposed_area=r.get(f"rail_noise_{index}_area_exposed_km2",0)
  threshold_area=r.get(f"rail_noise_{index}_threshold_area_km2",0)
  r[f"rail_noise_{index}_exposed_pct"]=100*exposed_area/area if area else None
  r[f"rail_noise_{index}_threshold_pct"]=100*threshold_area/area if area else None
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
  frame,categories,grid_meta=build_index(social,index)
  all_frames.append(frame);metadata[index]=categories
 out=all_frames[0]
 for frame in all_frames[1:]:out=out.merge(frame,on=["sector_code_2021","quarter_code_2021","commune_code","commune_name"],how="inner",validate="one_to_one")
 out.to_csv(DATA/"rail_noise_social_exposure_tournai_sectors_2021.csv",index=False)
 summaries=[]
 for q,g in out.groupby("quarter_code_2021",sort=True):
  summaries.append(aggregate(g,"quartier_statistique",q,q))
 summaries.append(aggregate(out,"commune","57081","Tournai"))
 summary=pd.DataFrame(summaries)
 summary.to_csv(DATA/"rail_noise_social_exposure_tournai_summary_2021.csv",index=False)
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
 (DATA/"rail_noise_social_exposure_tournai_aggregated_2021.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features},ensure_ascii=False),encoding="utf-8")
 qa={"commune_code":"57081","commune_name":"Tournai","social_reference_year":2021,"noise_reference_year":2022,"noise_observation_year":2021,"source":"https://geoportail.wallonie.be/catalogue/ce880380-2b83-467c-88b7-cfea74e4f255.html","source_geopackage":"BRUIT_MRAIL_2022_GEOPACKAGE_3812.zip","sector_count":len(out),"quarter_count":int(out.quarter_code_2021.nunique()),"aggregated_geometry_features":len(features),"raster_grid":grid_meta,"indices":{k:{"threshold_db":INDICES[k]["threshold"],"categories":metadata[k],"exposed_area_km2":float(out[f"rail_noise_{k}_area_exposed_km2"].sum()),"threshold_area_km2":float(out[f"rail_noise_{k}_threshold_area_km2"].sum())} for k in INDICES},"method":{"spatial_basis":"Polygones officiels Statbel Census 2021, EPSG:31370","noise_source":"SPW-Wallonie bruit stratégique routier 2022, observation 2021; couche Lden uniquement","allocation":"Rasterisation de la couche Lden sur une grille de 10 m en EPSG:31370, puis part des pixels exposés dans chaque secteur Census 2021 × effectif du groupe. Répartition uniforme supposée dans le secteur.","thresholds":"Lden ≥55 dB. Les classes officielles sont rasterisées séparément; en cas de chevauchement, la classe Lden la plus élevée est retenue.","education":"Faible niveau = NONE + ISCED11_1 + ISCED11_2; inconnus et NAP exclus du total de référence.","aggregation":"Somme des estimations par secteur vers les quartiers statistiques 2021 puis la commune de Tournai; géométries dissoutes et exportées en EPSG:4326."},"caveats":"Estimations surfaciques, pas de géolocalisation individuelle. Les secteurs Census 2021 restent indépendants des référentiels environnementaux 2026. Un secteur sans polygone social officiel est absent de cette analyse spatiale."}
 (DATA/"rail_noise_social_exposure_tournai_qa_2021.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({"qa":qa,"summary":summary.round(2).to_dict(orient="records")},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
