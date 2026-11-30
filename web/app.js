'use strict';
const $=id=>document.getElementById(id);
let viewer,selected,library=[],layers=new Map(),terrainId=null,terrainState=null,renderGeneration=0;
const root=window.CESIUM_BASE_URL||'https://cesium.com/downloads/cesiumjs/releases/1.124/Build/Cesium/';
function notice(s=''){ $('notice').textContent=s; }
async function api(url,options){ const r=await fetch(url,options); if(!r.ok){let e;try{e=await r.json()}catch{};throw Error(e?.detail||`HTTP ${r.status}`)}return r.json(); }
let organizerEntries=[],organizerBusy=false;
const bytes=n=>`${(n/1048576).toFixed(1)} MiB`;
function organizerNotice(message){$('organizerStatus').textContent=message;}
function showOrganizerEntry(){
  const entry=organizerEntries.find(e=>e.id===$('organizerSelect').value);
  $('organizerDetails').textContent=entry?`${entry.path} · ${bytes(entry.size)}${entry.has_sidecar?' + auxiliary XML':''}`:'';
}
$('organizerSelect').onchange=showOrganizerEntry;
async function loadOrganizerCatalog(){
  $('organizerReload').disabled=true;
  organizerNotice('Loading organizer catalog from Yandex…');
  try{
    const data=await api('/api/organizer/catalog');organizerEntries=data.entries;
    const previous=$('organizerSelect').value;$('organizerSelect').replaceChildren();
    for(const group of ['elevation','image']){
      const options=document.createElement('optgroup');options.label=group;
      for(const entry of organizerEntries.filter(e=>e.group===group)){
        const option=document.createElement('option');option.value=entry.id;
        option.textContent=`${entry.path.slice(group.length+2)} · ${bytes(entry.size)}${entry.has_sidecar?' + aux.xml':''}`;
        options.append(option);
      }
      $('organizerSelect').append(options);
    }
    if(organizerEntries.some(e=>e.id===previous))$('organizerSelect').value=previous;
    showOrganizerEntry();
    $('organizerImport').disabled=organizerBusy||!organizerEntries.length;
    if(!organizerBusy)organizerNotice(`${organizerEntries.length} official rasters. Only the selected file is imported to server storage.`);
  }catch(e){organizerNotice(`Catalog unavailable: ${e.message} Use Reload catalog to retry.`)}
  finally{$('organizerReload').disabled=false;}
}
async function followOrganizerImport(job){
  while(job.status==='queued'||job.status==='running'){
    const progress=job.total_bytes?` · ${bytes(job.downloaded_bytes)} / ${bytes(job.total_bytes)}`:'';
    organizerNotice(`${job.phase}${progress}. You can keep using the viewer.`);
    await new Promise(resolve=>setTimeout(resolve,1000));
    job=await api(`/api/organizer/imports/${job.id}`);
  }
  if(job.status==='error')throw Error(job.error);
  library=await api('/api/datasets');select(library.find(d=>d.id===job.dataset.id)||job.dataset);
  organizerNotice(`${job.reused?'Reused existing dataset':'Imported'}: ${job.dataset.name}. ${job.dataset.suggested_kind==='elevation'?'Elevation (DEM)':'Imagery'} selected. Apply to globe.`);
}
$('organizerReload').onclick=loadOrganizerCatalog;
$('organizerImport').onclick=async()=>{
  if(organizerBusy)return;
  organizerBusy=true;$('organizerImport').disabled=true;
  organizerNotice('Starting server import…');
  try{
    const job=await api('/api/organizer/imports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({selection:$('organizerSelect').value})});
    await followOrganizerImport(job);
  }catch(e){organizerNotice(`${e.message} Select Import / reuse to retry; an active import will be reused.`)}
  finally{organizerBusy=false;$('organizerImport').disabled=!organizerEntries.length;}
};
loadOrganizerCatalog();
function overlaps(a,b){return a[0]<b[2]&&b[0]<a[2]&&a[1]<b[3]&&b[1]<a[3];}
function removeDisjoint(d){
  for(const [id,entry] of layers){if(!overlaps(d.bounds,entry.bounds)){viewer.imageryLayers.remove(entry.layer,true);layers.delete(id)}}
  const terrain=library.find(item=>item.id===terrainId);
  if(terrain&&!overlaps(d.bounds,terrain.bounds))clearTerrain();
}

function pair(container,items){const dl=document.createElement('dl');for(const [a,b] of items){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=a;dd.textContent=String(b);dl.append(dt,dd)}container.replaceChildren(dl)}
function refreshLibrary(){ $('library').replaceChildren(); for(const d of library){const b=document.createElement('button');b.className='dataset'+(selected?.id===d.id?' active':'');const title=document.createElement('b'),sub=document.createElement('small');title.textContent=d.name;sub.textContent=`${d.classification} · ${d.band_count} bands · ${d.complexity}`;b.append(title,sub);b.onclick=()=>select(d);$('library').append(b)} }
function select(d){renderGeneration++;selected=d;$('applyDataset').textContent=d.name;refreshLibrary();$('controls').hidden=false;$('kind').value=d.suggested_kind==='elevation'?'terrain':'image';$('bands').value=d.default_bands.join(',');$('factor').value=1;$('stretch').value=d.bands.every(b=>b.dtype==='uint8')?'native':'percentile';updateControls();pair($('metadata'),[['Dimensions',`${d.width} × ${d.height}`],['CRS',d.crs],['Display bands',d.display_reason||'Raster color roles / band order'],['Organizer group',d.organizer?.group||'Manual import'],['Classification',d.classification],['Complexity',d.complexity],['Bands',d.band_count],['Types',d.bands.map(b=>b.dtype).join(', ')],['Color roles',d.bands.map(b=>b.color).join(', ')],['Alpha',d.alpha??'None declared'],['Compression',d.compression],['Internal tiling',d.tiled?'Yes':'No'],['Overviews',d.overviews.join(', ')||'None'],['Size',`${(d.file_bytes/1048576).toFixed(2)} MiB`],['Analysis',`${d.inspect_ms} ms`],['Bounds',d.bounds.map(x=>x.toFixed(5)).join(', ')]]);const h=document.createElement('h3');h.textContent='Band samples';$('metadata').append(h);for(const b of d.bands){const p=document.createElement('p');p.textContent=`${b.index} · ${b.description||b.color} · ${b.dtype} · p2–p98: ${b.p2.toPrecision(4)} – ${b.p98.toPrecision(4)}${b.unit?' '+b.unit:''}${b.nodata!==null?' · NoData: '+b.nodata:''}`;$('metadata').append(p)}}
function updateControls(){
  const terrain=$('kind').value==='terrain';
  $('stretchLabel').hidden=terrain;$('factorLabel').hidden=!terrain;$('elevationColorsLabel').hidden=!terrain;
  $('viewRelief').hidden=!terrain;$('viewRelief').disabled=!terrain||terrainId!==selected?.id;
  $('bandLabel').firstChild.textContent=terrain?'Elevation band':'Bands (one or three)';
  if(terrain)$('bands').value=$('bands').value.split(',')[0]||'1';
}
function fly(){if(!selected||!viewer)return;const [w,s,e,n]=selected.bounds;viewer.camera.flyTo({destination:Cesium.Rectangle.fromDegrees(w,Math.max(-89.99,s),e,Math.min(89.99,n)),duration:1.2});}
function clearElevationColors(){
  if(terrainState?.layer){viewer.imageryLayers.remove(terrainState.layer,true);terrainState.layer=null}
  $('elevationLegend').hidden=true;
}
function clearTerrain(){
  clearElevationColors();
  viewer.terrainProvider=new Cesium.EllipsoidTerrainProvider();
  terrainId=null;terrainState=null;
}
function updateElevationColors(){
  if(!terrainState)return;
  clearElevationColors();
  if(!$('elevationColors').checked)return;
  const {dataset:d,band,factor,style}=terrainState;
  const [w,s,e,n]=d.bounds;
  if(s>=85.0511||n<=-85.0511){$('elevationColors').checked=false;notice('Elevation colors use Web Mercator and cannot cover this polar-only DEM. Terrain remains active.');return}
  const provider=new Cesium.UrlTemplateImageryProvider({
    url:`/api/datasets/${d.id}/tiles/{z}/{x}/{y}.png?style=elevation&bands=${band}&factor=${factor}`,
    rectangle:Cesium.Rectangle.fromDegrees(w,Math.max(-85.0511,s),e,Math.min(85.0511,n)),
    maximumLevel:24,credit:'GeoStream 3D · elevation colors'
  });
  provider.errorEvent.addEventListener(()=>notice('Elevation color tiles failed. Check the server connection and reapply the DEM.'));
  terrainState.layer=viewer.imageryLayers.addImageryProvider(provider);
  $('legendName').textContent=d.name;
  $('legendBand').textContent=`Applied band ${band} · metres`;
  $('legendRange').textContent=style.range_label;
  $('legendRamp').style.background=`linear-gradient(to right,${style.colors.map(c=>`${c.color} ${c.position*100}%`).join(',')})`;
  const metre=value=>`${value.toLocaleString(undefined,{maximumSignificantDigits:6})} m`;
  $('legendLow').textContent=metre(style.minimum);$('legendHigh').textContent=metre(style.maximum);
  $('elevationLegend').hidden=false;
}
function viewRelief(){
  if(!terrainState||selected?.id!==terrainId){notice('Apply the selected DEM before viewing its relief.');return}
  const {dataset:d,style}=terrainState;
  const [w,s,e,n]=d.bounds,height=(style.minimum+style.maximum)/2;
  const center=Cesium.Cartesian3.fromDegrees((w+e)/2,(s+n)/2,height);
  const horizontalRadius=Cesium.Cartesian3.distance(Cesium.Cartesian3.fromDegrees(w,s,height),Cesium.Cartesian3.fromDegrees(e,n,height))/2;
  const radius=Math.max(50,Math.hypot(horizontalRadius,(style.maximum-style.minimum)/2));
  viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(center,radius),{
    offset:new Cesium.HeadingPitchRange(Cesium.Math.toRadians(25),Cesium.Math.toRadians(-35),radius*2.8),duration:1.2
  });
}
function renderLayers(){
  const box=$('layers');box.replaceChildren();
  for(const [id,entry] of layers){
    const el=document.createElement('div');el.className='layer';
    const check=document.createElement('input');check.type='checkbox';check.checked=entry.layer.show;
    check.setAttribute('aria-label',`Show ${entry.name}`);check.onchange=()=>{entry.layer.show=check.checked};
    const name=document.createElement('span');name.textContent=entry.name;
    const close=document.createElement('button');close.textContent='×';close.title='Remove layer';
    close.onclick=()=>{viewer.imageryLayers.remove(entry.layer,true);layers.delete(id);renderLayers()};
    el.append(check,name,close);box.append(el);
  }
  if(terrainId){
    const el=document.createElement('div');el.className='layer';const name=document.createElement('span');
    name.textContent='Terrain: '+(terrainState?.dataset.name||'DEM');
    const close=document.createElement('button');close.textContent='×';close.title='Remove terrain and elevation colors';
    close.onclick=()=>{clearTerrain();updateControls();renderLayers()};el.append(name,close);box.append(el);
  }
}
async function apply(){
  const generation=++renderGeneration;
  try{
    if(!selected||!viewer)return;
    notice();const d=selected;
    const bands=$('bands').value.split(',').map(x=>Number(x.trim()));
    if(bands.some(b=>!Number.isInteger(b)||b<1||b>d.band_count))throw Error('Choose valid band numbers.');
    const base=`/api/datasets/${d.id}`;
    if($('kind').value==='terrain'){
      if(bands.length!==1)throw Error('Terrain requires exactly one elevation band.');
      const band=bands[0],factor=Number($('factor').value);
      if(!(factor>0&&factor<=1000))throw Error('Invalid elevation unit conversion.');
      notice(`Preparing elevation display for ${d.name}…`);
      const style=await api(`${base}/elevation-style?band=${band}&factor=${factor}`);
      if(generation!==renderGeneration)return;
      removeDisjoint(d);clearTerrain();
      viewer.terrainProvider=new Cesium.CustomHeightmapTerrainProvider({
        width:33,height:33,tilingScheme:new Cesium.GeographicTilingScheme(),
        callback:async(x,y,level)=>{
          const nx=2**(level+1),ny=2**level;
          const bounds=[-180+x*360/nx,90-(y+1)*180/ny,-180+(x+1)*360/nx,90-y*180/ny];
          if(!overlaps(d.bounds,bounds))return new Float32Array(33*33);
          const response=await fetch(`${base}/terrain/${level}/${x}/${y}.bin?band=${band}&factor=${factor}`);
          if(!response.ok){notice('Terrain heightmaps failed. Check the server connection and reapply the DEM.');throw Error('Terrain request failed')}
          return new Float32Array(await response.arrayBuffer());
        }
      });
      terrainId=d.id;terrainState={dataset:d,band,factor,style,layer:null};
      updateElevationColors();viewRelief();
      notice(`${d.name} · elevation band ${band}, converted to metres. Colors and terrain use the same scale, offset and conversion.`);
    }else{
      if(![1,3].includes(bands.length))throw Error('Choose one or three bands.');
      const [w,s,e,n]=d.bounds;
      if(s>=85.0511||n<=-85.0511)throw Error('Web Mercator imagery cannot display polar-only coverage.');
      removeDisjoint(d);
      if(layers.has(d.id))viewer.imageryLayers.remove(layers.get(d.id).layer,true);
      const provider=new Cesium.UrlTemplateImageryProvider({
        url:`${base}/tiles/{z}/{x}/{y}.png?bands=${bands.join(',')}&stretch=${$('stretch').value}`,
        rectangle:Cesium.Rectangle.fromDegrees(w,Math.max(-85.0511,s),e,Math.min(85.0511,n)),
        maximumLevel:24,credit:d.organizer?'GeoStream 3D · organizer raster':'GeoStream 3D · uploaded raster'
      });
      provider.errorEvent.addEventListener(()=>notice('One or more imagery tiles failed. Check the server log.'));
      const layer=viewer.imageryLayers.addImageryProvider(provider);layers.set(d.id,{layer,name:d.name,bounds:d.bounds});
      fly();
    }
    updateControls();renderLayers();
  }catch(e){if(generation===renderGeneration)notice(e.message)}
}
$('kind').onchange=()=>{renderGeneration++;updateControls()};$('viewRelief').onclick=viewRelief;
$('elevationColors').onchange=()=>{if(terrainState&&terrainId===selected?.id&&$('kind').value==='terrain')updateElevationColors()};$('render').onclick=apply;$('fly').onclick=fly;
$('remove').onclick=async()=>{if(!selected||!confirm('Delete the local dataset?'))return;try{const id=selected.id;await api(`/api/datasets/${id}`,{method:'DELETE'});if(layers.has(id)){viewer.imageryLayers.remove(layers.get(id).layer,true);layers.delete(id)}if(terrainId===id)clearTerrain();library=library.filter(x=>x.id!==id);selected=null;$('controls').hidden=true;$('metadata').textContent='Select a dataset.';refreshLibrary();renderLayers()}catch(e){notice(e.message)}};
$('upload').onsubmit=e=>{e.preventDefault();notice('Uploading and analyzing…');const form=new FormData();form.append('file',$('file').files[0]);if($('aux').files[0])form.append('aux',$('aux').files[0]);const button=e.target.querySelector('button');button.disabled=true;$('progress').hidden=false;const xhr=new XMLHttpRequest();xhr.open('POST','/api/datasets');xhr.upload.onprogress=p=>{if(p.lengthComputable){$('progress').max=p.total;$('progress').value=p.loaded}if(p.loaded===p.total){$('progress').removeAttribute('value');notice('Inspecting metadata and band samples…')}};xhr.onload=()=>{try{const data=JSON.parse(xhr.responseText);if(xhr.status!==201)throw Error(data.detail||'Import failed');library.push(data);select(data);notice('Dataset imported. Verify interpretation and apply to globe.');e.target.reset()}catch(err){notice(err.message)}finally{button.disabled=false;$('progress').hidden=true}};xhr.onerror=()=>{notice('Upload failed');button.disabled=false;$('progress').hidden=true};xhr.send(form)};
async function init(){try{if(!window.Cesium)throw Error('CesiumJS could not load; check internet access.');window.CESIUM_BASE_URL=root;viewer=new Cesium.Viewer('globe',{baseLayer:false,baseLayerPicker:false,geocoder:false,animation:false,timeline:false,sceneModePicker:true,navigationHelpButton:false,homeButton:true,fullscreenButton:false,terrainProvider:new Cesium.EllipsoidTerrainProvider()});viewer.scene.globe.baseColor=Cesium.Color.fromCssColorString('#26394b');try{const p=await Cesium.TileMapServiceImageryProvider.fromUrl(root+'Assets/Textures/NaturalEarthII');viewer.imageryLayers.addImageryProvider(p,0)}catch(e){console.warn('Optional basemap unavailable',e)}viewer.camera.setView({destination:Cesium.Cartesian3.fromDegrees(30,45,16000000)});$('status').textContent='READY · LOCAL ENGINE';viewer.camera.changed.addEventListener(()=>{const c=viewer.camera.positionCartographic;$('coords').textContent=`${Cesium.Math.toDegrees(c.latitude).toFixed(3)}°, ${Cesium.Math.toDegrees(c.longitude).toFixed(3)}° · ${(c.height/1000).toFixed(2)} km`});library=await api('/api/datasets');refreshLibrary();if(library.length)select(library[0]);}catch(e){$('status').textContent='INITIALIZATION ERROR';notice(e.message)}}
let frames=0,last=performance.now(),fps=0;function tick(t){frames++;if(t-last>1000){fps=Math.round(frames*1000/(t-last));frames=0;last=t}requestAnimationFrame(tick)}requestAnimationFrame(tick);
async function metrics(){try{const m=await api('/api/metrics');const reqs=performance.getEntriesByType('resource').filter(e=>e.name.includes('/tiles/')||e.name.includes('/terrain/'));const recent=reqs.slice(-30);const average=recent.length?`${(recent.reduce((s,e)=>s+e.duration,0)/recent.length).toFixed(1)} ms`:'—';pair($('metrics'),[['Frame-loop rate',`${fps} /s`],['Recent tile latency',average],['Imagery cache hits',m.imagery.hits],['Imagery cache misses',m.imagery.misses],['Terrain cache hits',m.terrain.hits],['Terrain cache misses',m.terrain.misses]])}catch{}}setInterval(metrics,2000);init();
