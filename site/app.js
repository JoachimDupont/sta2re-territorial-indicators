const map=L.map('map').setView([50.45,3.9],8);
const osm=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>',maxZoom:19}).addTo(map);
L.control.layers({'OpenStreetMap':osm},null,{collapsed:true}).addTo(map);
const configs={
  icu:{title:'Îlots de chaleur urbains',description:'Population 2026 exposée selon la cartographie ICU AWAC disponible (mise à jour le 14/11/2024).',files:{communes:'icu_exposure_communes_2026.geojson',quartiers:'icu_exposure_quartiers_2026.geojson',sectors:'icu_exposure_sectors_2026.geojson'},defaultIndicator:'icu_population_pct',total:'icu_population_est',pct:'icu_population_pct',area:'icu_area_total_m2',highestLabel:'Exposée à un ICU très intense',areaLabel:'Surface ICU',method:'ICU : raster AWAC ICU_PRESENCE, couche 12, EPSG:31370, mise à jour le 14/11/2024. Classes : pas d’ICU, ICU très intense et ICU intense. La population exposée est estimée au prorata de la surface ICU dans chaque secteur.'},
  fire:{title:'Probabilité d’incendie',description:'Population et surfaces situées dans les zones boisées cartographiées selon quatre niveaux de probabilité d’incendie — résultats disponibles pour Tournai uniquement.',files:{communes:'fire_exposure_tournai_communes_2026.geojson',quartiers:'fire_exposure_tournai_quartiers_2026.geojson',sectors:'fire_exposure_tournai_sectors_2026.geojson'},defaultIndicator:'fire_population_pct',total:'fire_population_est',pct:'fire_population_pct',area:'fire_area_total_m2',highestLabel:'Population dans la classe la plus élevée',areaLabel:'Surface en zone d’aléa',method:'Incendie : couche de probabilité des incendies des zones boisées en Wallonie, produite en 2024 par le LEMA (ULiège) pour l’AWAC, catalogue mis à jour le 24/04/2025. Les quatre classes de la légende officielle sont conservées. L’exposition de population est une estimation surfacique, pas une probabilité individuelle de sinistre.'},
  flood:{title:'Aléa d’inondation',description:'Population et surfaces exposées à l’aléa d’inondation par débordement de cours d’eau et par ruissellement.',files:{communes:'flood_exposure_tournai_communes_2026.geojson',quartiers:'flood_exposure_tournai_quartiers_2026.geojson',sectors:'flood_exposure_tournai_sectors_2026.geojson'},defaultIndicator:'flood_population_pct',total:'flood_population_est',pct:'flood_population_pct',area:'flood_area_total_m2',highestLabel:'Population en aléa élevé',areaLabel:'Surface en zone d’aléa',method:'Inondation : raster officiel SPW « Aléa d’inondation par débordement et ruissellement », résolution 2 m, mise à jour le 18/02/2021. Les niveaux très faible, faible, moyen et élevé sont distingués. Les classes combinées débordement + ruissellement sont comptées une seule fois dans le total.'},
  roadnoise:{title:'Bruit des axes routiers principaux',description:'Exposition aux niveaux sonores des grands axes routiers — résultats disponibles pour Tournai uniquement.',files:{communes:'road_noise_tournai_communes_2026.geojson',quartiers:'road_noise_tournai_quartiers_2026.geojson',sectors:'road_noise_tournai_sectors_2026.geojson'},defaultIndicator:'road_noise_lden_population_pct',total:'road_noise_lden_population_est',pct:'road_noise_lden_population_pct',area:'road_noise_lden_area_total_m2',highestField:'road_noise_lden_population_ge_55_est',highestLabel:'Population estimée à ≥55 dB Lden',areaLabel:'Surface concernée par le bruit',method:'Bruit routier : cartographie stratégique 2022 du SPW, axes supportant plus de 3 millions de véhicules/an. Données de référence observées en 2021, mise à jour du catalogue le 19/05/2025. Lden et Lnight sont analysés séparément; les seuils de synthèse sont ≥55 dB Lden et ≥50 dB Lnight.'},
  railnoise:{title:'Bruit des axes ferroviaires principaux',description:'Exposition aux niveaux sonores cartographiés le long des grands axes ferroviaires wallons — résultats disponibles pour Tournai uniquement.',files:{communes:'rail_noise_tournai_communes_2026.geojson',quartiers:'rail_noise_tournai_quartiers_2026.geojson',sectors:'rail_noise_tournai_sectors_2026.geojson'},defaultIndicator:'rail_noise_lden_population_pct',total:'rail_noise_lden_population_est',pct:'rail_noise_lden_population_pct',area:'rail_noise_lden_area_total_m2',highestField:'rail_noise_lden_population_ge_55_est',highestLabel:'Population estimée à ≥55 dB Lden',areaLabel:'Surface concernée par le bruit',method:'Bruit ferroviaire : cartographie stratégique 2022 du SPW, axes supportant plus de 30 000 passages de trains/an. Données de référence observées en 2021, mise à jour du catalogue le 19/05/2025. Lden et Lnight sont analysés séparément; les seuils de synthèse sont ≥55 dB Lden et ≥50 dB Lnight.'}
};
let layer=null,allFeatures=[],currentHazard='icu',kpiCache={};
const fmt=n=>Number.isFinite(Number(n))?new Intl.NumberFormat('fr-BE',{maximumFractionDigits:1}).format(Number(n)):'—';
const num=n=>new Intl.NumberFormat('fr-BE',{maximumFractionDigits:0}).format(Number(n)||0);
const palette=['#d9eee9','#a7d8ca','#65b7a2','#e6a45b','#c85c45'];
function color(v){if(v==null||!Number.isFinite(Number(v)))return '#cbd5d9';let n=Number(v);return palette[n<=10?0:n<=25?1:n<=50?2:n<=75?3:4]}
function propsName(p){return p.sector_name||p.tx_sector_descr_fr||p.quartier_name||(p.statistical_quarter_code?'Quartier '+p.statistical_quarter_code:null)||p.municipality_name||p.tx_munty_descr_fr||p.unit_id||'Unité territoriale'}
function fireClasses(p){return [1,2,3,4].map(i=>({i,label:p['fire_class_'+i+'_label']||('Classe '+i)}))}
function highestFireClass(p){const cs=fireClasses(p);return cs.find(c=>/très élevé|very high/i.test(c.label))||cs.find(c=>/(?:^|[\\s:])élevé|high/i.test(c.label))||cs[3]}
function setupIndicators(){
  const cfg=configs[currentHazard],p=allFeatures[0]?.properties||{},select=document.querySelector('#indicator');
  let options=[];
  if(currentHazard==='icu') options=[['icu_population_pct','Population estimée exposée (%)'],['icu_surface_pct','Surface ICU (%)'],['icu_population_very_intense_pct','Population exposée à un ICU très intense (%)']];
  if(currentHazard==='fire'){
    options=[['fire_population_pct','Population estimée exposée (%)'],['fire_area_pct','Surface en zone d’aléa (%)']];
    fireClasses(p).forEach(c=>options.push(['fire_population_class_'+c.i+'_pct','Population — '+c.label+' (%)']));
  }
  if(currentHazard==='flood'){
    options=[['flood_population_pct','Population estimée exposée (%)'],['flood_area_pct','Surface en zone d’aléa (%)'],['flood_population_high_pct','Population — aléa élevé (%)'],['flood_population_medium_pct','Population — aléa moyen (%)'],['flood_population_low_pct','Population — aléa faible (%)'],['flood_population_very_low_pct','Population — aléa très faible (%)']];
  }
  if(currentHazard==='roadnoise'||currentHazard==='railnoise'){
    const prefix=currentHazard==='roadnoise'?'road_noise':'rail_noise';
    options=[[prefix+'_lden_population_pct','Population exposée — Lden (%)'],[prefix+'_lden_area_pct','Surface concernée — Lden (%)'],[prefix+'_lden_population_ge_55_pct','Population exposée à ≥55 dB Lden (%)'],[prefix+'_lnight_population_pct','Population exposée — Lnight (%)'],[prefix+'_lnight_area_pct','Surface concernée — Lnight (%)'],[prefix+'_lnight_population_ge_50_pct','Population exposée à ≥50 dB Lnight (%)']];
  }
  select.innerHTML=options.map(o=>'<option value="'+o[0]+'">'+o[1]+'</option>').join('');
  select.value=cfg.defaultIndicator;
}
function detailRows(f){
  const p=f.properties||{},rows=[['Population totale',num(p.population_total)]];
  if(currentHazard==='icu'){
    rows.push(['Population estimée exposée',num(p.icu_population_est)],['Exposée à un ICU très intense',num(p.icu_population_very_intense_est)],['Part exposée à un ICU très intense',fmt(p.icu_population_very_intense_pct)+' %'],['Surface ICU',fmt(Number(p.icu_area_total_m2||0)/1e6)+' km²'],['Surface ICU très intense',fmt(Number(p.icu_area_very_intense_m2||0)/1e6)+' km²'],['Surface ICU intense',fmt(Number(p.icu_area_intense_m2||0)/1e6)+' km²'],['Couverture raster',fmt(p.raster_coverage_pct)+' %'],['Mise à jour cartographie',p.source_icu_updated||'14/11/2024']);
  } else if(currentHazard==='fire'){
    rows.push(['Population estimée dans les zones cartographiées',num(p.fire_population_est)],['Part de population estimée',fmt(p.fire_population_pct)+' %'],['Surface exposée',fmt(Number(p.fire_area_total_m2||0)/1e6)+' km²']);
    fireClasses(p).forEach(c=>rows.push([c.label+' — population',num(p['fire_population_class_'+c.i+'_est'])],[c.label+' — surface',fmt(Number(p['fire_area_class_'+c.i+'_m2']||0)/1e6)+' km²']));
    rows.push(['Source','LEMA / AWAC · 2024']);
  } else if(currentHazard==='flood'){
    rows.push(['Population estimée exposée',num(p.flood_population_est)],['Part de population estimée',fmt(p.flood_population_pct)+' %'],['Surface exposée',fmt(Number(p.flood_area_total_m2||0)/1e6)+' km²']);
    [['very_low','Très faible'],['low','Faible'],['medium','Moyen'],['high','Élevé']].forEach(([k,label])=>rows.push(['Aléa '+label+' — population',num(p['flood_population_'+k+'_est'])],['Aléa '+label+' — surface',fmt(Number(p['flood_area_'+k+'_m2']||0)/1e6)+' km²']));
    const typeArea=Number(p.flood_overflow_area_high_m2||0)+Number(p.flood_runoff_area_high_m2||0)+Number(p.flood_combined_area_high_m2||0);if(typeArea>0)rows.push(['Débordement — aléa élevé',fmt(Number(p.flood_overflow_area_high_m2||0)/1e6)+' km²'],['Ruissellement — aléa élevé',fmt(Number(p.flood_runoff_area_high_m2||0)/1e6)+' km²'],['Débordement + ruissellement — aléa élevé',fmt(Number(p.flood_combined_area_high_m2||0)/1e6)+' km²']);rows.push(['Couverture raster',fmt(p.flood_raster_coverage_pct)+' %'],['Mise à jour cartographie','18/02/2021']);
  } else {
    const prefix=currentHazard==='roadnoise'?'road_noise':'rail_noise';
    rows.push(['Population estimée — Lden',num(p[prefix+'_lden_population_est'])],['Part de population — Lden',fmt(p[prefix+'_lden_population_pct'])+' %'],['Surface concernée — Lden',fmt(Number(p[prefix+'_lden_area_total_m2']||0)/1e6)+' km²'],['Population à ≥55 dB Lden',num(p[prefix+'_lden_population_ge_55_est'])],['Surface à ≥55 dB Lden',fmt(Number(p[prefix+'_lden_area_ge_55_m2']||0)/1e6)+' km²'],['Population estimée — Lnight',num(p[prefix+'_lnight_population_est'])],['Part de population — Lnight',fmt(p[prefix+'_lnight_population_pct'])+' %'],['Surface concernée — Lnight',fmt(Number(p[prefix+'_lnight_area_total_m2']||0)/1e6)+' km²'],['Population à ≥50 dB Lnight',num(p[prefix+'_lnight_population_ge_50_est'])],['Surface à ≥50 dB Lnight',fmt(Number(p[prefix+'_lnight_area_ge_50_m2']||0)/1e6)+' km²']);
    for(const index of ['lden','lnight']){for(let i=1;i<=6;i++){const label=p[prefix+'_'+index+'_class_'+i+'_label'];if(label)rows.push([label+' — population',num(p[prefix+'_'+index+'_population_class_'+i+'_est'])],[label+' — surface',fmt(Number(p[prefix+'_'+index+'_area_class_'+i+'_m2']||0)/1e6)+' km²']);}}
    rows.push(['Période de référence','2021'],['Mise à jour du catalogue','19/05/2025']);
  }
  return rows;
}
const detailSocialSources={
 icu:{file:'icu_social_exposure_tournai_summary_2021.csv',title:'Exposition aux îlots de chaleur',groups:[
  ['Enfants de moins de 10 ans','children_under_10_population_2021','children_under_10_exposed_est','children_under_10_exposed_pct'],
  ['Personnes de 65 ans et plus','older_65_plus_population_2021','older_65_plus_exposed_est','older_65_plus_exposed_pct'],
  ['Personnes à faible niveau d’instruction','low_education_population_2021','low_education_exposed_est','low_education_exposed_pct']]},
 flood:{file:'flood_social_exposure_tournai_summary_2021.csv',title:'Exposition à l’aléa d’inondation',groups:[
  ['Enfants de moins de 10 ans','children_under_10_population_2021','children_under_10_medium_high_exposed_est','children_under_10_medium_high_exposed_pct'],
  ['Personnes de 65 ans et plus','older_65_plus_population_2021','older_65_plus_medium_high_exposed_est','older_65_plus_medium_high_exposed_pct'],
  ['Personnes à faible niveau d’instruction','low_education_population_2021','low_education_medium_high_exposed_est','low_education_medium_high_exposed_pct']],note:'Exposition retenue ici : aléas moyen et élevé.'},
 roadnoise:{file:'road_noise_social_exposure_tournai_summary_2021.csv',title:'Exposition au bruit routier',groups:[
  ['Enfants de moins de 10 ans','children_under_10_population_2021','children_under_10_threshold_exposed_est','children_under_10_threshold_exposed_pct'],
  ['Personnes de 65 ans et plus','older_65_plus_population_2021','older_65_plus_threshold_exposed_est','older_65_plus_threshold_exposed_pct'],
  ['Personnes à faible niveau d’instruction','low_education_population_2021','low_education_threshold_exposed_est','low_education_threshold_exposed_pct']],note:'Exposition au seuil de synthèse sonore (≥55 dB Lden).'},
 railnoise:{file:'rail_noise_social_exposure_tournai_summary_2021.csv',title:'Exposition au bruit ferroviaire',groups:[
  ['Enfants de moins de 10 ans','children_under_10_population_2021','children_under_10_threshold_exposed_est','children_under_10_threshold_exposed_pct'],
  ['Personnes de 65 ans et plus','older_65_plus_population_2021','older_65_plus_threshold_exposed_est','older_65_plus_threshold_exposed_pct'],
  ['Personnes à faible niveau d’instruction','low_education_population_2021','low_education_threshold_exposed_est','low_education_threshold_exposed_pct']],note:'Exposition au seuil de synthèse sonore (≥55 dB Lden).'}
};
let detailSocialRowsPromise={};
function detailSocialCard(){
 return '<section class="detail-social-profile" id="detail-social-profile"><h3>Profil social · Census 2021</h3><p class="detail-social-loading">Chargement des estimations sociales…</p></section>';
}
async function renderDetailSocialProfile(p,name){
 const target=document.getElementById('detail-social-profile');if(!target)return;
 if(p.unit_type!=='commune'||String(p.municipality_code||p.unit_id)!=='57081'){
  target.innerHTML='<h3>Profil social</h3><p>Les croisements sociaux sont actuellement disponibles pour Tournai uniquement. Ils seront étendus aux autres territoires progressivement.</p>';return;
 }
 const source=detailSocialSources[currentHazard];
 if(!source){target.innerHTML='<h3>Profil social</h3><p>Aucun croisement social n’est encore disponible pour cet indicateur.</p>';return;}
 try{
  if(!detailSocialRowsPromise[currentHazard]){
   detailSocialRowsPromise[currentHazard]=fetch('data/'+source.file).then(r=>{if(!r.ok)throw Error('Fichier social indisponible');return r.text();}).then(csvObjects);
  }
  const rows=await detailSocialRowsPromise[currentHazard];
  if(document.querySelector('#details h2')?.textContent!==name)return;
  const row=rows.find(r=>r.unit_type==='commune'&&String(r.unit_id)==='57081');
  if(!row)throw Error('Résultats sociaux communaux indisponibles');
  target.innerHTML='<h3>Profil social · Census 2021</h3><p>'+source.title+' — estimations pour Tournai.</p>'+source.groups.map(g=>{
   const population=Number(row[g[1]]),exposed=Number(row[g[2]]),pct=Number(row[g[3]]);
   return '<div class="detail-social-group"><strong>'+socialNum(exposed)+'</strong><div><b>'+g[0]+'</b><span>'+socialFmt(pct)+' % du groupe exposé · '+socialNum(population)+' personnes dans le groupe</span></div></div>';
  }).join('')+'<p class="detail-social-note">'+(source.note?source.note+' ':'')+'Estimations calculées à partir des données sociales Census 2021 et des secteurs statistiques. Il ne s’agit pas de décomptes individuels. Ces résultats ne sont pas directement comparables aux populations de référence 2026 affichées plus haut.</p>';
 }catch(error){if(document.querySelector('#details h2')?.textContent===name)target.innerHTML='<h3>Profil social</h3><p>'+error.message+'</p>';}
}
function show(f){
  const p=f.properties||{},name=propsName(p),indicator=document.querySelector('#indicator').value,v=p[indicator];
  document.querySelector('#details').innerHTML='<h2>'+name+'</h2><div class="detail-value">'+fmt(v)+' %</div><p>Indicateur sélectionné</p>'+detailRows(f).map(x=>'<div class="detail-row"><span>'+x[0]+'</span><span>'+x[1]+'</span></div>').join('')+detailSocialCard();
  renderDetailSocialProfile(p,name);
}
function style(f){let p=f.properties||{},v=p[document.querySelector('#indicator').value];return{color:'#fff',weight:1,fillColor:color(v),fillOpacity:.68}}
function draw(){
  if(layer)map.removeLayer(layer);
  let q=document.querySelector('#search').value.toLocaleLowerCase('fr');
  let features=allFeatures.filter(f=>!q||propsName(f.properties||{}).toLocaleLowerCase('fr').includes(q));
  layer=L.geoJSON({type:'FeatureCollection',features},{style,onEachFeature:(f,l)=>l.on('click',()=>show(f))}).addTo(map);
  if(features.length&&document.querySelector('#scale').value==='communes')map.fitBounds(layer.getBounds(),{padding:[15,15]});
}
async function updateKpis(){
  const cfg=configs[currentHazard];
  if(!kpiCache[currentHazard]){
    const r=await fetch('data/'+cfg.files.communes);
    if(!r.ok)throw Error('Données communales non publiées ('+r.status+')');
    kpiCache[currentHazard]=await r.json();
  }
  const features=kpiCache[currentHazard].features||[],p=features.map(f=>f.properties||{});
  document.querySelector('#commune-count').textContent=String(features.length);
  const total=p.reduce((s,x)=>s+Number(x.population_total||0),0);
  const exposed=p.reduce((s,x)=>s+Number(x[cfg.total]||0),0);
  const area=p.reduce((s,x)=>s+Number(x[cfg.area]||0),0);
  let highest=0;
  if(currentHazard==='icu') highest=p.reduce((s,x)=>s+Number(x.icu_population_very_intense_est||0),0);
  else if(currentHazard==='flood') highest=p.reduce((s,x)=>s+Number(x.flood_population_high_est||0),0);
  else if(currentHazard==='fire') highest=p.reduce((s,x)=>s+Number(x['fire_population_class_'+highestFireClass(x).i+'_est']||0),0);
  else highest=p.reduce((s,x)=>s+Number(x[cfg.highestField]||0),0);
  document.querySelector('#exposed').textContent=num(exposed);
  document.querySelector('#exposed-pct').textContent=fmt(total?exposed/total*100:0)+' %';
  document.querySelector('#very-intense').textContent=num(highest);
  document.querySelector('#icu-area').textContent=fmt(area/1e6)+' km²';
  document.querySelector('#exposed-label').textContent='Population estimée exposée';
  document.querySelector('#highest-label').textContent=cfg.highestLabel;
  document.querySelector('#area-label').textContent=cfg.areaLabel;
}
async function load(){
  const scale=document.querySelector('#scale').value,cfg=configs[currentHazard];
  document.querySelector('#data-status').textContent='Chargement…';
  document.querySelector('#page-title').textContent=cfg.title;
  document.querySelector('#page-description').textContent=cfg.description;
  document.querySelector('#method-description').textContent='Population : Statbel, situation au 01/01/2026. '+cfg.method+' Les estimations de population reposent sur une répartition uniforme au sein des secteurs statistiques.';
  try{
    const r=await fetch('data/'+cfg.files[scale]);
    if(!r.ok)throw Error('Données absentes ('+r.status+')');
    const gj=await r.json();allFeatures=gj.features||[];
    setupIndicators();draw();
    document.querySelector('#data-status').textContent=allFeatures.length+' unités · données chargées';
    await updateKpis();
  }catch(e){
    document.querySelector('#data-status').textContent='Données en attente de publication';
    document.querySelector('#details').innerHTML='<h2>Données non encore publiées</h2><p>'+e.message+'. Le traitement des données officielles doit se terminer avant la publication des indicateurs.</p>';
  }
}
document.querySelector('#hazard').addEventListener('change',e=>{currentHazard=e.target.value;kpiCache[currentHazard]=null;load()});
document.querySelector('#scale').addEventListener('change',load);
document.querySelector('#indicator').addEventListener('change',draw);
document.querySelector('#search').addEventListener('input',draw);
load();

// Radar des publics sociaux exposés à quatre phénomènes (commune, Census 2021).
const radarSources=[
 {label:'Îlots de chaleur',file:'icu_social_exposure_tournai_summary_2021.csv',fields:{children_under_10:'children_under_10_exposed_pct',older_65_plus:'older_65_plus_exposed_pct',low_education:'low_education_exposed_pct'}},
 {label:'Bruit routier',file:'road_noise_social_exposure_tournai_summary_2021.csv',fields:{children_under_10:'children_under_10_threshold_exposed_pct',older_65_plus:'older_65_plus_threshold_exposed_pct',low_education:'low_education_threshold_exposed_pct'}},
 {label:'Bruit ferroviaire',file:'rail_noise_social_exposure_tournai_summary_2021.csv',fields:{children_under_10:'children_under_10_threshold_exposed_pct',older_65_plus:'older_65_plus_threshold_exposed_pct',low_education:'low_education_threshold_exposed_pct'}},
 {label:'Inondation',file:'flood_social_exposure_tournai_summary_2021.csv',fields:{children_under_10:'children_under_10_medium_high_exposed_pct',older_65_plus:'older_65_plus_medium_high_exposed_pct',low_education:'low_education_medium_high_exposed_pct'}}
];
const radarGroups=[
 {key:'children_under_10',label:'Enfants de moins de 10 ans',color:'#23897e',background:'rgba(35,137,126,.13)'},
 {key:'older_65_plus',label:'Personnes de 65 ans et plus',color:'#d18b36',background:'rgba(209,139,54,.12)'},
 {key:'low_education',label:'Faible niveau d’instruction',color:'#6878bd',background:'rgba(104,120,189,.12)'}
];
let radarChart=null,radarRows=null;
async function loadRadarRows(){
 if(radarRows)return radarRows;
 const collections=await Promise.all(radarSources.map(async source=>{
  const response=await fetch('data/'+source.file);
  if(!response.ok)throw Error('Impossible de charger '+source.label+' ('+response.status+').');
  return csvObjects(await response.text());
 }));
 const communeRows=collections.map(rows=>rows.find(row=>row.unit_type==='commune'&&String(row.unit_id)==='57081'));
 if(communeRows.some(row=>!row))throw Error('Les résultats communaux de Tournai ne sont pas disponibles pour tous les phénomènes.');
 const values=Object.fromEntries(radarGroups.map(group=>[group.key,radarSources.map((source,i)=>Number(communeRows[i][source.fields[group.key]]))]));
 if(Object.values(values).some(arr=>arr.some(value=>!Number.isFinite(value))))throw Error('Certaines valeurs du radar sont absentes ou non numériques.');
 radarRows=[{code:'57081',name:'Tournai',values}];
 return radarRows;
}
function drawRadar(row){
 const canvas=document.getElementById('exposure-radar');
 if(!canvas||typeof Chart==='undefined')throw Error('Le composant graphique radar ne peut pas être chargé.');
 if(radarChart)radarChart.destroy();
 radarChart=new Chart(canvas,{
  type:'radar',
  data:{labels:radarSources.map(source=>source.label),datasets:radarGroups.map(group=>({label:group.label,data:row.values[group.key],fill:true,backgroundColor:group.background,borderColor:group.color,pointBackgroundColor:group.color,pointBorderColor:'#fff',borderWidth:2,pointRadius:3}))},
  options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:true,position:'bottom',labels:{usePointStyle:true,boxWidth:8,font:{size:11}}},tooltip:{callbacks:{label:context=>context.dataset.label+': '+Number(context.raw).toLocaleString('fr-BE',{maximumFractionDigits:1})+' %'}}},scales:{r:{min:0,max:100,ticks:{stepSize:20,backdropColor:'transparent',callback:value=>value+' %',font:{size:10}},pointLabels:{font:{size:12,weight:'600'},color:'#284654'},grid:{color:'#dce6e9'},angleLines:{color:'#dce6e9'}}}}
 });
 document.getElementById('radar-summary').textContent='À Tournai, le radar compare la part estimée exposée de chacun des trois publics pour les quatre phénomènes. Les valeurs sont des estimations surfaciques calculées à partir des secteurs sociaux Census 2021.';
 document.getElementById('radar-values').innerHTML=radarGroups.map(group=>'<div class="radar-value"><strong>'+group.label+'</strong><span>'+radarSources.map((source,i)=>source.label+': '+fmt(row.values[group.key][i])+' %').join(' · ')+'</span></div>').join('');
}
async function openRadar(){
 document.getElementById('social-panel').hidden=true;
 document.getElementById('social-view-btn').classList.remove('active');
 document.getElementById('social-view-btn').setAttribute('aria-pressed','false');
 document.getElementById('map-workspace').hidden=true;
 document.getElementById('radar-panel').hidden=false;
 document.getElementById('map-view-btn').classList.remove('active');
 document.getElementById('map-view-btn').setAttribute('aria-pressed','false');
 document.getElementById('radar-view-btn').classList.add('active');
 document.getElementById('radar-view-btn').setAttribute('aria-pressed','true');
 try{drawRadar((await loadRadarRows())[0]);}
 catch(error){document.getElementById('radar-summary').textContent=error.message;}
}
function closeRadar(){
 document.getElementById('social-panel').hidden=true;
 document.getElementById('social-view-btn').classList.remove('active');
 document.getElementById('social-view-btn').setAttribute('aria-pressed','false');
 document.getElementById('radar-panel').hidden=true;
 document.getElementById('map-workspace').hidden=false;
 document.getElementById('radar-view-btn').classList.remove('active');
 document.getElementById('radar-view-btn').setAttribute('aria-pressed','false');
 document.getElementById('map-view-btn').classList.add('active');
 document.getElementById('map-view-btn').setAttribute('aria-pressed','true');
 setTimeout(()=>map.invalidateSize(),50);
}
document.getElementById('radar-view-btn').addEventListener('click',openRadar);
document.getElementById('map-view-btn').addEventListener('click',closeRadar);

/* Independent Census 2021 social layer. No joins to 2026 environmental sectors. */
let socialMap=null,socialLayer=null,socialFeatures=[];
const socialLabels={
 population_under_10_pct:"Moins de 10 ans",
 population_65_plus_pct:"65 ans et plus",
 education_low_pct_known:"Instruction faible",
 education_medium_pct_known:"Instruction moyenne",
 education_high_pct_known:"Instruction élevée"
};
function socialFmt(v){return Number.isFinite(Number(v))?new Intl.NumberFormat('fr-BE',{maximumFractionDigits:1}).format(Number(v)):'—'}
function socialNum(v){return new Intl.NumberFormat('fr-BE',{maximumFractionDigits:0}).format(Number(v)||0)}
function socialValue(p,key){
 if(key==='population_under_10_pct')return p.population_age_total?100*p.population_under_10/p.population_age_total:null;
 if(key==='population_65_plus_pct')return p.population_age_total?100*p.population_65_plus/p.population_age_total:null;
 const short=key.replace('_pct_known','');
 return p[key]===null||p[key]===undefined?null:Number(p[key]);
}
function socialColor(v){
 if(v===null||!Number.isFinite(Number(v)))return '#cbd5d9';
 return ['#e7f2ee','#b7ddd0','#79bca7','#e6b36d','#c96c53'][Number(v)<10?0:Number(v)<20?1:Number(v)<30?2:Number(v)<40?3:4];
}
function socialSectorName(p){return p.sector_name_2021||p.TX_SECTOR_DESCR_FR||p.TX_DESCR_FR||p.sector_code_2021||'Secteur'}
function drawSocial(){
 const key=document.getElementById('social-indicator').value;
 if(socialLayer)socialMap.removeLayer(socialLayer);
 socialLayer=L.geoJSON({type:'FeatureCollection',features:socialFeatures},{
  style:f=>({color:'#fff',weight:1,fillColor:socialColor(socialValue(f.properties||{},key)),fillOpacity:.78}),
  onEachFeature:(f,l)=>l.on('click',()=>showSocialSector(f))
 }).addTo(socialMap);
 const bounds=socialLayer.getBounds();if(bounds.isValid())socialMap.fitBounds(bounds,{padding:[15,15]});
}
function showSocialSector(feature){
 const p=feature.properties||{},key=document.getElementById('social-indicator').value;
 const ageTotal=Number(p.population_age_total)||0,under=Number(p.population_under_10)||0,older=Number(p.population_65_plus)||0;
 const educationKnown=['education_low','education_medium','education_high'].reduce((s,k)=>s+(Number(p[k])||0),0);
 const rows=[
 ['Code secteur 2021',p.sector_code_2021||'—'],
 ['Population recensée (âge)',socialNum(ageTotal)],
 ['Moins de 10 ans',socialNum(under)+' ('+(ageTotal?socialFmt(100*under/ageTotal):'—')+' %)'],
 ['65 ans et plus',socialNum(older)+' ('+(ageTotal?socialFmt(100*older/ageTotal):'—')+' %)'],
 ['Instruction faible',socialNum(p.education_low)+' ('+socialFmt(p.education_low_pct_known)+' % des niveaux connus)'],
 ['Instruction moyenne',socialNum(p.education_medium)+' ('+socialFmt(p.education_medium_pct_known)+' % des niveaux connus)'],
 ['Instruction élevée',socialNum(p.education_high)+' ('+socialFmt(p.education_high_pct_known)+' % des niveaux connus)'],
 ['Instruction inconnue',socialNum(p.education_unknown)],
 ['Non applicable (NAP)',socialNum(p.education_not_applicable)]
 ];
 document.getElementById('social-details').innerHTML='<h3>'+socialSectorName(p)+'</h3><div class="social-selected">'+socialFmt(socialValue(p,key))+' %</div><p>'+socialLabels[key]+'</p>'+rows.map(r=>'<div class="detail-row"><span>'+r[0]+'</span><span>'+r[1]+'</span></div>').join('');
}
async function openSocial(){
 document.getElementById('map-workspace').hidden=true;
 document.getElementById('radar-panel').hidden=true;
 document.getElementById('social-panel').hidden=false;
 document.getElementById('map-view-btn').classList.remove('active');
 document.getElementById('radar-view-btn').classList.remove('active');
 document.getElementById('social-view-btn').classList.add('active');
 for(const id of ['map-view-btn','radar-view-btn','social-view-btn'])document.getElementById(id).setAttribute('aria-pressed',id==='social-view-btn'?'true':'false');
 try{
  const response=await fetch('data/tournai_social_indicators_2021.geojson');
  if(!response.ok)throw Error('La couche sociale 2021 n’est pas encore publiée ('+response.status+').');
  const data=await response.json();socialFeatures=data.features||[];
  if(!socialFeatures.length)throw Error('La couche sociale 2021 ne contient aucun secteur.');
  const props=socialFeatures.map(f=>f.properties||{});
  document.getElementById('social-sector-count').textContent=socialNum(socialFeatures.length);
  document.getElementById('social-under10-total').textContent=socialNum(props.reduce((s,p)=>s+(Number(p.population_under_10)||0),0));
  document.getElementById('social-65-total').textContent=socialNum(props.reduce((s,p)=>s+(Number(p.population_65_plus)||0),0));
  document.getElementById('social-age-total').textContent=socialNum(props.reduce((s,p)=>s+(Number(p.population_age_total)||0),0));
  if(!socialMap){
   socialMap=L.map('social-map').setView([50.6,3.4],11);
   L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap contributors',maxZoom:19}).addTo(socialMap);
  }
  drawSocial();showSocialSector(socialFeatures[0]);
  document.getElementById('social-details').insertAdjacentHTML('afterbegin','<p class="social-status">'+socialFeatures.length+' secteurs · Census 2021</p>');
 }catch(error){
  document.getElementById('social-sector-count').textContent='—';
  document.getElementById('social-details').innerHTML='<h3>Données sociales en préparation</h3><p>'+error.message+'</p>';
 }
 setTimeout(()=>socialMap&&socialMap.invalidateSize(),100);
}
function closeSocial(){
 document.getElementById('social-panel').hidden=true;
 document.getElementById('social-view-btn').classList.remove('active');
 document.getElementById('social-view-btn').setAttribute('aria-pressed','false');
 document.getElementById('map-workspace').hidden=false;
 document.getElementById('map-view-btn').classList.add('active');
 document.getElementById('map-view-btn').setAttribute('aria-pressed','true');
 setTimeout(()=>map.invalidateSize(),100);
}
document.getElementById('social-view-btn').addEventListener('click',openSocial);
document.getElementById('social-indicator').addEventListener('change',()=>{drawSocial();if(socialFeatures.length)showSocialSector(socialFeatures[0])});

/* Social cross-analysis across environmental themes, on independent Census 2021 geography. */
let crossMap=null,crossLayer=null,crossRows=[],crossSummary=[],crossAggregatedFeatures=[];
const crossCache={icu:null,roadnoise:null,railnoise:null,flood:null};
const crossGroups={children_under_10:{label:"Enfants de moins de 10 ans",pop:"children_under_10_population_2021"},older_65_plus:{label:"Personnes de 65 ans et plus",pop:"older_65_plus_population_2021"},low_education:{label:"Faible niveau d’instruction",pop:"low_education_population_2021"}};
function csvObjects(text){const lines=text.trim().split(/\r?\n/),headers=lines.shift().split(",");return lines.map(line=>{const cells=line.split(",");return Object.fromEntries(headers.map((h,i)=>[h,cells[i]??""]));});}
function crossTheme(){return document.getElementById('cross-theme').value;}
function crossIndex(){return 'lden';}
function crossFields(){const g=document.getElementById('cross-group').value,level=document.getElementById('cross-intensity').value,theme=crossTheme();let exposed;if(theme==='icu')exposed=g+'_'+(level==='exposed'?'exposed_est':level+'_exposed_est');else if(theme==='flood')exposed=g+(level==='medium_high'?'_medium_high_exposed_est':'_exposed_est');else exposed=g+'_'+(level==='threshold'?'threshold_exposed_est':'exposed_est');return {g,pop:crossGroups[g].pop,exposed};}
function crossValue(p){const f=crossFields(),pop=Number(p[f.pop])||0,ex=Number(p[f.exposed])||0;return {pop,ex,pct:pop?100*ex/pop:0};}
function crossColor(v){return ['#e7f2ee','#b7ddd0','#79bca7','#e6b36d','#c96c53'][v<20?0:v<40?1:v<60?2:v<80?3:4];}
function crossScaleType(){return document.getElementById('cross-scale').value;}
function crossRowsForScale(){const scale=crossScaleType();if(scale==='secteur_statistique')return crossRows.map(r=>({...r,unit_name:r.sector_code_2021,unit_id:r.sector_code_2021}));return crossSummary.filter(r=>r.unit_type===scale);}
function crossGeometryFeatures(){const scale=crossScaleType();if(scale!=='secteur_statistique')return crossAggregatedFeatures.filter(feature=>feature.properties?.unit_type===scale);const byCode=new Map(crossRows.map(r=>[r.sector_code_2021,r]));return socialFeatures.map(feature=>{const p=feature.properties||{},r=byCode.get(p.sector_code_2021);return r?{...feature,properties:{...p,...r}}:null;}).filter(Boolean);}
function showCrossUnit(p){
 const v=crossValue(p),f=crossFields(),scale=crossScaleType(),theme=crossTheme(),index=crossIndex();
 const label=scale==='secteur_statistique'?'Secteur':scale==='quartier_statistique'?'Quartier statistique':'Commune';
 document.getElementById('cross-detail-title').textContent=p.unit_name||p.sector_name_2021||p.sector_code_2021||'Territoire';
 document.getElementById('cross-detail-text').textContent=crossGroups[f.g].label+' · '+label+' · Census 2021';
 let details='<div class="social-selected">'+socialFmt(v.pct)+' %</div><div class="detail-row"><span>Population du groupe</span><strong>'+socialNum(v.pop)+'</strong></div><div class="detail-row"><span>Exposée estimée</span><strong>'+socialNum(v.ex)+'</strong></div>';
 if(theme==='icu')details+='<div class="detail-row"><span>ICU très intense</span><strong>'+socialNum(p[f.g+'_very_intense_exposed_est'])+'</strong></div><div class="detail-row"><span>ICU intense</span><strong>'+socialNum(p[f.g+'_intense_exposed_est'])+'</strong></div><div class="detail-row"><span>Part de pixels ICU</span><strong>'+socialFmt(p.icu_share_pct)+' %</strong></div>';
 else if(theme==='flood'){details+='<div class="detail-row"><span>Aléa cartographié</span><strong>SPW ALEA_INOND 2020</strong></div><div class="detail-row"><span>Part du secteur en aléa</span><strong>'+socialFmt(p.flood_exposed_pct)+' %</strong></div><div class="detail-row"><span>Part en aléa moyen ou élevé</span><strong>'+socialFmt(p.flood_medium_high_pct)+' %</strong></div><div class="detail-row"><span>Surface exposée</span><strong>'+socialFmt(p.flood_exposed_area_km2)+' km²</strong></div>';} else {const prefix=(theme==='railnoise'?'rail_noise_':'road_noise_')+index+'_';details+='<div class="detail-row"><span>Indice sonore</span><strong>'+(index==='lden'?'Lden':'Lnight')+'</strong></div><div class="detail-row"><span>Seuil de référence</span><strong>≥ '+(index==='lden'?'55':'50')+' dB</strong></div><div class="detail-row"><span>Part du secteur au-dessus du seuil</span><strong>'+socialFmt(p[prefix+'threshold_pct'])+' %</strong></div><div class="detail-row"><span>Surface exposée</span><strong>'+socialFmt(p[prefix+'area_exposed_km2'])+' km²</strong></div>';}
 document.getElementById('cross-sector-detail').innerHTML=details;
}
function drawCrossSummary(){
 const f=crossFields(),scale=crossScaleType(),rows=crossRowsForScale().map(r=>{const pop=Number(r[f.pop])||0,ex=Number(r[f.exposed])||0;return {...r,name:r.unit_name||r.sector_code_2021,pop,ex,pct:pop?100*ex/pop:0};}).sort((a,b)=>b.ex-a.ex);
 document.querySelector('#cross-summary-table tbody').innerHTML=rows.map(r=>'<tr><td>'+r.name+'</td><td>'+socialNum(r.pop)+'</td><td>'+socialNum(r.ex)+'</td><td>'+socialFmt(r.pct)+' %</td></tr>').join('');
 document.querySelector('#cross-summary h3').textContent=scale==='secteur_statistique'?'Résultats par secteur':scale==='quartier_statistique'?'Résultats par quartier':'Résultat communal';
}
function drawCross(){
 const features=crossGeometryFeatures(),f=crossFields(),theme=crossTheme();
 if(crossLayer)crossMap.removeLayer(crossLayer);
 crossLayer=L.geoJSON({type:'FeatureCollection',features},{style:feature=>({color:'#fff',weight:1,fillColor:crossColor(crossValue(feature.properties||{}).pct),fillOpacity:.8}),onEachFeature:(feature,l)=>l.on('click',()=>showCrossUnit(feature.properties||{}))}).addTo(crossMap);
 const bounds=crossLayer.getBounds();if(bounds.isValid())crossMap.fitBounds(bounds,{padding:[14,14]});
 const rows=crossRowsForScale(),totalPop=rows.reduce((s,r)=>s+(Number(r[f.pop])||0),0),totalEx=rows.reduce((s,r)=>s+(Number(r[f.exposed])||0),0);
 document.getElementById('cross-pop').textContent=socialNum(totalPop);document.getElementById('cross-exposed').textContent=socialNum(totalEx);document.getElementById('cross-pct').textContent=socialFmt(totalPop?100*totalEx/totalPop:0)+' %';document.getElementById('cross-sectors').textContent=socialNum(rows.length);
 document.querySelector('#cross-sectors').previousElementSibling.textContent=crossScaleType()==='secteur_statistique'?'Secteurs avec données':crossScaleType()==='quartier_statistique'?'Quartiers avec données':'Unités avec données';
 document.getElementById('icu-social-map').setAttribute('aria-label','Carte du croisement vulnérabilité sociale et '+(theme==='icu'?'ICU':theme==='railnoise'?'bruit ferroviaire':theme==='flood'?'aléa d’inondation':'bruit routier')+' à l’échelle '+crossScaleType());
 drawCrossSummary();if(features.length)showCrossUnit(features[0].properties||{});
}
async function loadCrossDataset(){
 const theme=crossTheme();
 if(!crossCache[theme]){
  const base=theme==='icu'?'icu_social_exposure_tournai':theme==='railnoise'?'rail_noise_social_exposure_tournai':theme==='flood'?'flood_social_exposure_tournai':'road_noise_social_exposure_tournai';
  const suffix=theme==='icu'?'2021':'2021';
  const [a,b,c]=await Promise.all([fetch('data/'+base+'_sectors_'+suffix+'.csv'),fetch('data/'+base+'_summary_'+suffix+'.csv'),fetch('data/'+base+'_aggregated_'+suffix+'.geojson')]);
  if(!a.ok||!b.ok||!c.ok)throw Error('Fichiers du croisement '+(theme==='icu'?'ICU':theme==='railnoise'?'bruit ferroviaire':theme==='flood'?'aléa d’inondation':'bruit routier')+' × social indisponibles.');
  crossCache[theme]={rows:csvObjects(await a.text()),summary:csvObjects(await b.text()),features:(await c.json()).features||[]};
 }
 crossRows=crossCache[theme].rows;crossSummary=crossCache[theme].summary;crossAggregatedFeatures=crossCache[theme].features;
}
async function openCross(){
 document.getElementById('map-workspace').hidden=true;document.getElementById('radar-panel').hidden=true;document.getElementById('social-panel').hidden=true;document.getElementById('icu-social-panel').hidden=false;
 for(const id of ['map-view-btn','radar-view-btn','social-view-btn','icu-social-view-btn']){const active=id==='icu-social-view-btn';document.getElementById(id).classList.toggle('active',active);document.getElementById(id).setAttribute('aria-pressed',String(active));}
 try{
  if(!socialFeatures.length){const g=await fetch('data/tournai_social_indicators_2021.geojson');if(!g.ok)throw Error('Géométries sociales 2021 indisponibles');socialFeatures=(await g.json()).features||[];}
  await loadCrossDataset();
  if(!crossMap){crossMap=L.map('icu-social-map').setView([50.6,3.4],11);L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap contributors',maxZoom:19}).addTo(crossMap);}
  drawCross();
 }catch(e){document.getElementById('cross-detail-text').textContent=e.message;}
 setTimeout(()=>crossMap&&crossMap.invalidateSize(),100);
}
async function refreshCross(){try{await loadCrossDataset();drawCross();}catch(e){document.getElementById('cross-detail-text').textContent=e.message;}}
function closeCross(){document.getElementById('icu-social-panel').hidden=true;document.getElementById('icu-social-view-btn').classList.remove('active');document.getElementById('icu-social-view-btn').setAttribute('aria-pressed','false');setTimeout(()=>map.invalidateSize(),100);}
document.getElementById('icu-social-view-btn').addEventListener('click',openCross);
document.getElementById('cross-theme').addEventListener('change',()=>{const theme=crossTheme(),noise=theme==='roadnoise'||theme==='railnoise',rail=theme==='railnoise',flood=theme==='flood';document.getElementById('cross-noise-index').disabled=true;const intensity=document.getElementById('cross-intensity');intensity.innerHTML=flood?'<option value="exposed">Tous les niveaux d’aléa</option><option value="medium_high">Aléa moyen ou élevé</option>':noise?'<option value="exposed">Toutes les classes Lden</option><option value="threshold">Au-dessus du seuil (55 dB Lden)</option>':'<option value="exposed">Tous les ICU (intense + très intense)</option><option value="very_intense">ICU très intense</option><option value="intense">ICU intense</option>';document.getElementById('cross-intensity-caption').textContent=flood?'Niveau d’aléa':noise?'Niveau sonore':'Intensité';document.getElementById('cross-heading').textContent=flood?'Vulnérabilité sociale × aléa d’inondation':noise?'Vulnérabilité sociale × bruit '+(rail?'ferroviaire':'routier'):'Vulnérabilité sociale × îlots de chaleur';document.getElementById('cross-intro').textContent=flood?'Estimation de l’exposition des groupes sociaux aux niveaux d’aléa d’inondation cartographiés par le SPW (raster officiel 2 m).':'Estimation de l’exposition des groupes sociaux au bruit '+(rail?'ferroviaire':'des grands axes routiers')+', selon l’indice Lden (jour-soir-nuit), seuil de 55 dB.';refreshCross();});
document.getElementById('cross-noise-index').addEventListener('change',()=>crossRows.length&&drawCross());
document.getElementById('cross-group').addEventListener('change',()=>crossRows.length&&drawCross());
document.getElementById('cross-intensity').addEventListener('change',()=>crossRows.length&&drawCross());
document.getElementById('cross-scale').addEventListener('change',()=>crossRows.length&&drawCross());
document.getElementById('map-view-btn').addEventListener('click',closeCross);
document.getElementById('radar-view-btn').addEventListener('click',closeCross);
document.getElementById('social-view-btn').addEventListener('click',closeCross);