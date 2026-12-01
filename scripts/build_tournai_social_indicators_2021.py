"""Build an isolated Census 2021 social layer for Tournai.

Never reads or modifies the 2026 environmental sector reference.
"""
from __future__ import annotations
import io, json, urllib.request, zipfile
from pathlib import Path
import pandas as pd
import geopandas as gpd

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"site"/"data"
COMMUNE="57081"
SOURCES={
 "age":"https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S01.zip",
 "education":"https://statbel.fgov.be/sites/default/files/files/opendata/TF_CENSUS_2021/TF_CENSUS_2021_S11.zip",
}
GEOMETRY_URL="https://statbel.fgov.be/sites/default/files/files/opendata/Statistische%20sectoren/sh_statbel_statistical_sectors_31370_20210101.geojson.zip"

def download(url):
 req=urllib.request.Request(url,headers={"User-Agent":"STA2RE-territorial-indicators/1.0"})
 with urllib.request.urlopen(req,timeout=120) as r: return r.read()

def table(url):
 z=zipfile.ZipFile(io.BytesIO(download(url)))
 name=next(n for n in z.namelist() if n.lower().endswith((".txt",".csv")))
 return pd.read_csv(io.BytesIO(z.read(name)),sep="|",dtype=str,encoding="utf-8-sig")

def numeric(s): return pd.to_numeric(s,errors="coerce").fillna(0)

def main():
 DATA.mkdir(parents=True,exist_ok=True)
 age=table(SOURCES["age"]); edu=table(SOURCES["education"])
 for frame in (age,edu):
  frame["CD_SECTOR"]=frame["CD_SECTOR"].astype(str).str.strip()
  frame["MS_POP"]=numeric(frame["MS_POP"])
  frame.drop(frame[frame["CD_REFNIS_LVL_4"].astype(str).str.zfill(5)!=COMMUNE].index,inplace=True)
 age["CD_AGE"]=age["CD_AGE"].astype(str).str.strip()
 edu["CD_EDU"]=edu["CD_EDU"].astype(str).str.strip()
 a=age.pivot_table(index="CD_SECTOR",columns="CD_AGE",values="MS_POP",aggfunc="sum",fill_value=0)
 e=edu.pivot_table(index="CD_SECTOR",columns="CD_EDU",values="MS_POP",aggfunc="sum",fill_value=0)
 codes=sorted(set(age.CD_SECTOR)|set(edu.CD_SECTOR))
 df=pd.DataFrame(index=codes)
 for c in a.columns: df["age_"+str(c).replace("-","_").replace("+","plus")]=a[c].reindex(codes,fill_value=0).astype(int)
 df["population_under_10"]=sum((a[c].reindex(codes,fill_value=0) for c in ["0-4","5-9"]),start=pd.Series(0,index=codes)).astype(int)
 older=[c for c in a.columns if c in ["65-69","70-74","75-79","80-84","85-89","90-94","95-99","100+"]]
 df["population_65_plus"]=a[older].reindex(codes,fill_value=0).sum(axis=1).astype(int)
 df["population_age_total"]=a.reindex(codes,fill_value=0).sum(axis=1).astype(int)
 groups={
  "education_low":["NONE","ISCED11_1","ISCED11_2"],
  "education_medium":["ISCED11_3","ISCED11_4"],
  "education_high":["ISCED11_5","ISCED11_6","ISCED11_7","ISCED11_8"],
  "education_not_applicable":["NAP"],
  "education_unknown":["UNK"],
 }
 for name,cats in groups.items():
  df[name]=e.reindex(index=codes,columns=cats,fill_value=0).sum(axis=1).astype(int)
 known=df[["education_low","education_medium","education_high"]].sum(axis=1)
 for name in ["low","medium","high"]:
  df["education_"+name+"_pct_known"]= (100*df["education_"+name]/known.where(known>0)).round(2)
 df.index.name="sector_code_2021"
 df=df.reset_index()
 # Official 2021 Statbel boundaries; discover sector and municipality fields from attributes.
 raw=download(GEOMETRY_URL); z=zipfile.ZipFile(io.BytesIO(raw))
 member=next(n for n in z.namelist() if n.lower().endswith(".geojson"))
 geo=gpd.read_file(io.BytesIO(z.read(member)))
 census_codes=set(df.sector_code_2021)
 sector_col=None
 for col in geo.columns:
  vals=set(geo[col].dropna().astype(str).str.strip())
  if len(vals & census_codes)>=150:
   sector_col=col; break
 if not sector_col: raise RuntimeError("Impossible d'identifier le champ code secteur dans la géométrie Statbel 2021: "+str(list(geo.columns)))
 geo[sector_col]=geo[sector_col].astype(str).str.strip()
 # Prefer an explicit commune code field; never infer commune from the sector code.
 muni_col=None
 for col in geo.columns:
  if col==sector_col: continue
  vals=set(geo[col].dropna().astype(str).str.strip().str.zfill(5))
  if COMMUNE in vals: muni_col=col; break
 if muni_col:
  geo=geo[geo[muni_col].astype(str).str.strip().str.zfill(5)==COMMUNE].copy()
 else:
  geo=geo[geo[sector_col].isin(census_codes)].copy()
 merged=geo.merge(df,left_on=sector_col,right_on="sector_code_2021",how="inner",validate="one_to_one")
 missing_codes=sorted(census_codes-set(merged["sector_code_2021"].astype(str)))
 if merged.empty: raise RuntimeError("Aucun polygone de secteur Census 2021 n'a été retrouvé dans la géométrie.")
 # Some statistical sectors can be absent from the geometry delivery. Keep all 172
 # records in the CSV; publish only verified polygons in the map and report the gap.

 merged=merged.to_crs(4326)
 merged["sector_name_2021"]=merged.get("TX_SECTOR_DESCR_FR",merged.get("TX_DESCR_FR",merged["sector_code_2021"])).astype(str)
 merged["commune_code"]="57081"; merged["commune_name"]="Tournai"; merged["reference_year"]=2021
 out=DATA/"tournai_social_indicators_2021.geojson"
 merged.to_file(out,driver="GeoJSON")
 df.to_csv(DATA/"tournai_social_indicators_2021.csv",index=False)
 qa={
  "commune_code":COMMUNE,"reference_year":2021,"sector_count_census":len(census_codes),"sector_count_with_geometry":len(merged),"sector_codes_without_geometry":missing_codes,
  "age_source_rows":int(len(age)),"education_source_rows":int(len(edu)),
  "under_10_total":int(df.population_under_10.sum()),
  "age_65_plus_total":int(df.population_65_plus.sum()),
  "education_low_total":int(df.education_low.sum()),
  "education_medium_total":int(df.education_medium.sum()),
  "education_high_total":int(df.education_high.sum()),
  "education_unknown_total":int(df.education_unknown.sum()),
  "education_not_applicable_total":int(df.education_not_applicable.sum()),
  "geometry_sector_field":sector_col,"geometry_commune_field":muni_col,
  "note":"Couche sociale Census 2021 autonome. Aucun jointure avec les secteurs environnementaux 2026. Le CSV conserve tous les secteurs recensés; la carte ne contient que les secteurs disposant d’un polygone officiel."
 }
 (DATA/"tournai_social_indicators_2021_qa.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps(qa,ensure_ascii=False,indent=2))

if __name__=="__main__": main()
