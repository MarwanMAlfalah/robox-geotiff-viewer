'use strict';
const $=id=>document.getElementById(id);
let viewer,selected,library=[],layers=new Map(),terrainId=null,terrainState=null,renderGeneration=0,sceneEpoch=0,projectGeneration=0,pointGeneration=0;
let projects=[],pendingProject=null,activeProject=null,meshPrimitive=null,meshComparison=null,patchCache=null;
const root=window.CESIUM_BASE_URL||'https://cesium.com/downloads/cesiumjs/releases/1.124/Build/Cesium/';
function notice(s=''){ $('notice').textContent=s; }
async function requestError(response){let detail;try{detail=(await response.json()).detail}catch{};return `HTTP ${response.status}${detail?`: ${typeof detail==='string'?detail:JSON.stringify(detail)}`:''}`;}
async function api(url,options){const r=await fetch(url,options);if(!r.ok)throw Error(await requestError(r));return r.json();}
function sceneNotice(epoch,message){if(epoch===sceneEpoch)notice(message);}
function projectNotice(message){$('projectStatus').textContent=message;}
async function loadProjects(){
  $('projectsReload').disabled=true;
  try{const data=await api('/api/projects');projects=data.projects;renderProjects();projectNotice('Choose a prepared scene. Files remain on the server.');}
  catch(error){projectNotice(`Projects unavailable: ${error.message}. Reload projects to retry.`)}
  finally{$('projectsReload').disabled=false;}
}
function renderProjects(){
  $('projectButtons').replaceChildren();
  for(const project of projects){const button=document.createElement('button');button.className='project-button'+(activeProject===project.id?' active':'');button.textContent=project.title;const state=document.createElement('small');state.textContent=project.dataset_id?'Ready · open scene':'Needs preparation';button.append(state);button.onclick=()=>openProject(project);$('projectButtons').append(button);}
}
async function openProject(project){
  const token=++projectGeneration;renderGeneration++;activeProject=project.id;pendingProject=null;$('prepareProject').hidden=true;renderProjects();
  projectNotice(`Opening ${project.title}…`);
  try{
    library=await api('/api/datasets');if(token!==projectGeneration)return;
    const refreshed=await api('/api/projects');if(token!==projectGeneration)return;
    const current=refreshed.projects?.find(p=>p.id===project.id);if(current)Object.assign(project,current);
    const dataset=library.find(d=>d.id===project.dataset_id);
    if(!dataset){pendingProject=project;projectNotice(`${project.dataset_name} is not prepared. Import / prepare project fetches only this official file on the server, or reuses a verified existing import.`);$('prepareProject').hidden=false;return;}
    select(dataset);$('kind').value=project.kind==='terrain'?'terrain':'image';
    if(project.kind==='terrain'){$('terrainMode').value='adaptive';$('elevationColors').checked=true;}
    else{$('bands').value='1';$('stretch').value='percentile';}
    updateControls();await apply({projectToken:token});
    if(token===projectGeneration)projectNotice(`${project.title} · ${dataset.name}${project.fallback_reason?` · ${project.fallback_reason}`:''}`);
  }catch(error){if(token===projectGeneration)projectNotice(`${error.message}. Retry opening the project or use Organizer datasets.`)}
}
$('projectsReload').onclick=loadProjects;
$('prepareProject').onclick=async()=>{
  const project=pendingProject;if(!project||organizerBusy)return;
  const token=projectGeneration;organizerBusy=true;$('prepareProject').disabled=true;projectNotice(`Preparing ${project.dataset_name} on the server…`);
  try{
    const job=await api('/api/organizer/imports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({selection:project.selection})});
    const dataset=await followOrganizerImport(job,{selectResult:false,onProgress:message=>{if(token===projectGeneration)projectNotice(message)}});
    project.dataset_id=dataset.id;renderProjects();if(token===projectGeneration)await openProject(project);
  }catch(error){if(token===projectGeneration)projectNotice(`${error.message}. Retry Import / prepare; existing imports and active jobs are reused.`)}
  finally{organizerBusy=false;$('prepareProject').disabled=false;}
};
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
async function followOrganizerImport(job,{selectResult=true,onProgress=organizerNotice}={}){
  const selectionGeneration=renderGeneration;
  while(job.status==='queued'||job.status==='running'){
    const progress=job.total_bytes?` · ${bytes(job.downloaded_bytes)} / ${bytes(job.total_bytes)}`:'';
    onProgress(`${job.phase}${progress}. You can keep using the viewer.`);
    await new Promise(resolve=>setTimeout(resolve,1000));
    job=await api(`/api/organizer/imports/${job.id}`);
  }
  if(job.status==='error')throw Error(job.error);
  library=await api('/api/datasets');const dataset=library.find(d=>d.id===job.dataset.id)||job.dataset;if(selectResult&&selectionGeneration===renderGeneration)select(dataset);else refreshLibrary();
  organizerNotice(`${job.reused?'Reused existing dataset':'Imported'}: ${job.dataset.name}. ${job.dataset.suggested_kind==='elevation'?'Elevation (DEM)':'Imagery'} selected. Apply to globe.`);
  return dataset;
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
  const terrain=terrainState?.dataset||library.find(item=>item.id===terrainId);
  if(terrain&&!overlaps(d.bounds,terrain.bounds))clearTerrain();
}

function pair(container,items){const dl=document.createElement('dl');for(const [a,b] of items){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=a;dd.textContent=String(b);dl.append(dt,dd)}container.replaceChildren(dl)}
function refreshLibrary(){ $('library').replaceChildren(); for(const d of library){const b=document.createElement('button');b.className='dataset'+(selected?.id===d.id?' active':'');const title=document.createElement('b'),sub=document.createElement('small');title.textContent=d.name;sub.textContent=`${d.classification} · ${d.band_count} bands · ${d.complexity}`;b.append(title,sub);b.onclick=()=>{projectGeneration++;select(d)};$('library').append(b)} }
function select(d){renderGeneration++;selected=d;$('applyDataset').textContent=d.name;refreshLibrary();$('controls').hidden=false;$('kind').value=d.suggested_kind==='elevation'?'terrain':'image';$('bands').value=d.default_bands.join(',');$('factor').value=1;$('stretch').value=d.bands.every(b=>b.dtype==='uint8')?'native':'percentile';updateControls();pair($('metadata'),[['Dimensions',`${d.width} × ${d.height}`],['CRS',d.crs],['Display bands',d.display_reason||'Raster color roles / band order'],['Organizer group',d.organizer?.group||'Manual import'],['Classification',d.classification],['Complexity',d.complexity],['Bands',d.band_count],['Types',d.bands.map(b=>b.dtype).join(', ')],['Color roles',d.bands.map(b=>b.color).join(', ')],['Alpha',d.alpha??'None declared'],['Compression',d.compression],['Internal tiling',d.tiled?'Yes':'No'],['Overviews',d.overviews.join(', ')||'None'],['Size',`${(d.file_bytes/1048576).toFixed(2)} MiB`],['Analysis',`${d.inspect_ms} ms`],['Bounds',d.bounds.map(x=>x.toFixed(5)).join(', ')]]);const h=document.createElement('h3');h.textContent='Band samples';$('metadata').append(h);for(const b of d.bands){const p=document.createElement('p');p.textContent=`${b.index} · ${b.description||b.color} · ${b.dtype} · p2–p98: ${b.p2.toPrecision(4)} – ${b.p98.toPrecision(4)}${b.unit?' '+b.unit:''}${b.nodata!==null?' · NoData: '+b.nodata:''}`;$('metadata').append(p)}}
function updateControls(){
  const terrain=$('kind').value==='terrain';
  $('stretchLabel').hidden=terrain;$('factorLabel').hidden=!terrain;$('elevationColorsLabel').hidden=!terrain;
  $('meshControls').hidden=!terrain;$('toleranceLabel').hidden=!terrain||$('terrainMode').value==='heightmap';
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
  sceneEpoch++;pointGeneration++;clearElevationColors();
  if(meshPrimitive){viewer.scene.primitives.remove(meshPrimitive);meshPrimitive=null;}
  meshComparison=null;patchCache=null;$('benchmarkPanel').hidden=true;$('pointReadout').hidden=true;$('activeMethod').textContent='';
  viewer.terrainProvider=new Cesium.EllipsoidTerrainProvider();
  terrainId=null;terrainState=null;
}
function updateElevationColors(){
  if(!terrainState)return;
  clearElevationColors();
  if(terrainState.patch){updateMeshColors();if($('elevationColors').checked)showElevationLegend();return;}
  if(!$('elevationColors').checked)return;
  const {dataset:d,band,factor,style}=terrainState;
  const [w,s,e,n]=d.bounds;
  if(s>=85.0511||n<=-85.0511){$('elevationColors').checked=false;notice('Elevation colors use Web Mercator and cannot cover this polar-only DEM. Terrain remains active.');return}
  const provider=new Cesium.UrlTemplateImageryProvider({
    url:`/api/datasets/${d.id}/tiles/{z}/{x}/{y}.png?style=elevation&bands=${band}&factor=${factor}`,
    rectangle:Cesium.Rectangle.fromDegrees(w,Math.max(-85.0511,s),e,Math.min(85.0511,n)),
    maximumLevel:24,credit:'GeoStream 3D · elevation colors'
  });
  const epoch=sceneEpoch;provider.errorEvent.addEventListener(error=>{if(terrainState?.layer?.imageryProvider===provider||terrainState?.layer?.provider===provider)sceneNotice(epoch,`Elevation color tiles failed for ${d.name}: ${error?.message||'request error'}. Check server logs and reapply the DEM.`)});
  terrainState.layer=viewer.imageryLayers.addImageryProvider(provider);
  showElevationLegend();
}
function showElevationLegend(){
  if(!terrainState)return;
  const {dataset:d,band,style}=terrainState;
  if(!$('elevationColors').checked){$('elevationLegend').hidden=true;return;}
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
  const [w,s,e,n]=terrainState.patch?.bounds||d.bounds,height=(style.minimum+style.maximum)/2;
  const center=Cesium.Cartesian3.fromDegrees((w+e)/2,(s+n)/2,height);
  const horizontalRadius=Cesium.Cartesian3.distance(Cesium.Cartesian3.fromDegrees(w,s,height),Cesium.Cartesian3.fromDegrees(e,n,height))/2;
  const radius=Math.max(50,Math.hypot(horizontalRadius,(style.maximum-style.minimum)/2));
  const state=terrainState;state.cameraFlying=true;
  viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(center,radius),{
    complete:()=>{state.cameraFlying=false},cancel:()=>{state.cameraFlying=false},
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
function meshColor(value,style){
  if(!$('elevationColors').checked)return [135,174,142,255];
  const t=Math.max(0,Math.min(1,(value-style.minimum)/Math.max(style.maximum-style.minimum,1e-12)));
  const stops=style.colors;let i=1;while(i<stops.length-1&&t>stops[i].position)i++;
  const a=stops[i-1],b=stops[i],f=(t-a.position)/(b.position-a.position||1);
  const parse=color=>[1,3,5].map(x=>parseInt(color.slice(x,x+2),16));
  const ac=parse(a.color),bc=parse(b.color);return ac.map((v,j)=>Math.round(v+(bc[j]-v)*f)).concat(255);
}
function createMeshPrimitive(patch,mesh,style){
  const count=mesh.vertices.length/2,positions=new Float64Array(count*3),colors=new Uint8Array(count*4);
  for(let v=0;v<count;v++){
    const x=mesh.vertices[v*2],y=mesh.vertices[v*2+1],index=y*patch.size+x;
    const lon=patch.longitudes[index],lat=patch.latitudes[index],height=patch.heights[index];
    const p=Cesium.Cartesian3.fromDegrees(lon,lat,height);positions.set([p.x,p.y,p.z],v*3);colors.set(meshColor(height,style),v*4);
  }
  let geometry=new Cesium.Geometry({attributes:{position:new Cesium.GeometryAttribute({componentDatatype:Cesium.ComponentDatatype.DOUBLE,componentsPerAttribute:3,values:positions}),color:new Cesium.GeometryAttribute({componentDatatype:Cesium.ComponentDatatype.UNSIGNED_BYTE,componentsPerAttribute:4,normalize:true,values:colors})},indices:mesh.triangles,primitiveType:Cesium.PrimitiveType.TRIANGLES,boundingSphere:Cesium.BoundingSphere.fromVertices(positions)});
  geometry=Cesium.GeometryPipeline.computeNormal(geometry);
  const primitive=new Cesium.Primitive({geometryInstances:new Cesium.GeometryInstance({geometry}),appearance:new Cesium.PerInstanceColorAppearance({flat:false,translucent:false,closed:false,faceForward:true,renderState:{cull:{enabled:false},depthTest:{enabled:true}}}),asynchronous:false,allowPicking:true});
  primitive.geostreamBounds=geometry.boundingSphere;return primitive;
}
function updateMeshColors(){if(!terrainState?.patch||!terrainState.mesh)return;const old=meshPrimitive;meshPrimitive=viewer.scene.primitives.add(createMeshPrimitive(terrainState.patch,terrainState.mesh,terrainState.style));if(old)viewer.scene.primitives.remove(old);}
function showBenchmark(comparison,patch,payloadBytes,firstVisible){
  const rows=[['Triangles','triangle_count'],['Vertices','vertex_count'],['Valid cells','valid_cells'],['Valid coverage','valid_coverage'],['Samples evaluated','evaluated_samples'],['NoData excluded','excluded_nodata'],['Uncovered excluded','excluded_uncovered'],['MAE (m)','mae_m'],['p95 error (m)','p95_m'],['Max error (m)','max_error_m'],['Generation (ms)','generation_ms'],['Mesh buffers (bytes)','mesh_bytes']];
  const table=document.createElement('table');table.className='benchmark-table';
  const head=document.createElement('thead'),tr=document.createElement('tr');
  for(const text of ['Measure','Regular','Adaptive']){const th=document.createElement('th');th.textContent=text;tr.append(th)}head.append(tr);table.append(head);
  const body=document.createElement('tbody');
  for(const [name,key] of rows){const row=document.createElement('tr');for(const value of [name,comparison.regular.metrics[key],comparison.adaptive.metrics[key]]){const cell=document.createElement('td');cell.textContent=typeof value==='number'?(key==='valid_coverage'?`${(value*100).toFixed(2)}%`:Number.isInteger(value)?value.toLocaleString():value.toFixed(3)):value??'—';row.append(cell)}body.append(row)}table.append(body);$('benchmark').replaceChildren(table);
  const r=comparison.regular.metrics,a=comparison.adaptive.metrics,reduction=r.triangle_count?100*(1-a.triangle_count/r.triangle_count):0;
  const match=comparison.comparison;
  const budget=match?.similar_budget?` Similar-budget adaptive: ${match.matched_budget.triangle_count.toLocaleString()} triangles, observed p95 ${match.matched_budget.p95_m?.toFixed(3)} m versus Regular ${r.p95_m?.toFixed(3)} m (budget difference ${(match.matched_budget_difference*100).toFixed(1)}%).`:' No adaptive mesh within 15% of the regular triangle budget was found.';
  $('benchmarkSummary').textContent=`${patch.size} × ${patch.size} shared reference grid and mask. Adaptive has ${Math.abs(reduction).toFixed(1)}% ${reduction>=0?'fewer':'more'} triangles at the observed errors above.${budget} Patch HTTP body: ${payloadBytes.toLocaleString()} bytes; server read ${patch.read_ms?.toFixed(1)||'—'} ms. Mesh buffers are local XY/index arrays, not network bytes.`;
  $('firstVisible').textContent=firstVisible||'Waiting for the first rendered mesh frame…';$('benchmarkPanel').hidden=false;
}
function useMesh(mode,{resetCamera=false,started=performance.now()}={}){
  if(!terrainState?.patch||!meshComparison)return;
  const epoch=sceneEpoch,mesh=meshComparison[mode],{patch,style,dataset}=terrainState;
  if(!mesh?.triangles.length)throw Error('This patch has no valid terrain cells. Choose another source window or use the heightmap fallback.');
  terrainState.mode=mode;terrainState.mesh=mesh;
  updateMeshColors();if($('elevationColors').checked)showElevationLegend();else $('elevationLegend').hidden=true;
  $('terrainMode').value=mode;$('activeMethod').textContent=`${mode==='adaptive'?'Adaptive · MARTINI':'Regular'} · ${mesh.metrics.triangle_count.toLocaleString()} triangles${mode==='adaptive'?` · tolerance ${mesh.metrics.tolerance_m} m`:''}`;
  $('regularMesh').className='secondary'+(mode==='regular'?' active':'');$('adaptiveMesh').className='secondary'+(mode==='adaptive'?' active':'');
  showBenchmark(meshComparison,patch,terrainState.payloadBytes);
  const primitive=meshPrimitive;
  let removeListener;
  removeListener=viewer.scene.postRender.addEventListener(()=>{
    if(epoch!==sceneEpoch||meshPrimitive!==primitive){removeListener();return;}
    const camera=viewer.camera,frustum=camera.frustum?.computeCullingVolume?.(camera.positionWC,camera.directionWC,camera.upWC);
    const inView=!frustum||frustum.computeVisibility(primitive.geostreamBounds)!==Cesium.Intersect.OUTSIDE;
    if(meshPrimitive===primitive&&primitive.ready&&inView&&!terrainState?.cameraFlying){$('firstVisible').textContent=`First visible ${mode} mesh frame: ${(performance.now()-started).toFixed(1)} ms (${resetCamera?'request + generation + render':'method switch + render'}; cache state uncontrolled).`;$('status').textContent='READY · LOCAL ENGINE';removeListener();}
  });
  viewer.scene.requestRender();
  if(resetCamera)viewRelief();
  notice(`${dataset.name} · ${mode} bounded mesh. Click a point to read its source elevation. Both methods share one grid, mask and physical heights.`);
}
async function terrainHeightmap(base,d,band,factor,epoch,x,y,level){
  const nx=2**(level+1),ny=2**level,bounds=[-180+x*360/nx,90-(y+1)*180/ny,-180+(x+1)*360/nx,90-y*180/ny];
  if(!overlaps(d.bounds,bounds))return new Float32Array(33*33);
  const tile=`${level}/${x}/${y}`;
  try{
    const response=await fetch(`${base}/terrain/${tile}.bin?band=${band}&factor=${factor}`);
    if(!response.ok)throw Error(await requestError(response));
    const buffer=await response.arrayBuffer();if(buffer.byteLength!==33*33*4)throw Error(`Invalid heightmap body: ${buffer.byteLength} bytes; expected 4356`);
    const heights=new Float32Array(buffer);if(!heights.every(Number.isFinite))throw Error('Heightmap contains non-finite heights');return heights;
  }catch(error){const reason=`Terrain heightmaps failed · ${d.name} · tile ${tile} · ${error.message}. Reapply the DEM or choose Regular / Adaptive; inspect the matching server log.`;sceneNotice(epoch,reason);console.error(reason);throw Error(reason);}
}
async function apply(options={}){
  const generation=++renderGeneration,started=performance.now();
  try{
    if(!selected||!viewer)return;
    notice();const d=selected;
    const bands=$('bands').value.split(',').map(x=>Number(x.trim()));
    if(bands.some(b=>!Number.isInteger(b)||b<1||b>d.band_count))throw Error('Choose valid band numbers.');
    const base=`/api/datasets/${d.id}`;
    if($('kind').value==='terrain'){
      if(bands.length!==1)throw Error('Terrain requires exactly one elevation band.');
      const band=bands[0],factor=Number($('factor').value),mode=$('terrainMode').value||'heightmap';
      if(!(factor>0&&factor<=1000))throw Error('Invalid elevation unit conversion.');
      notice(`Preparing elevation display for ${d.name}…`);
      const style=await api(`${base}/elevation-style?band=${band}&factor=${factor}`);
      if(generation!==renderGeneration)return;
      let patch,payloadBytes=0,comparison;
      if(mode!=='heightmap'){
        const tolerance=Number($('tolerance').value);if(!Number.isFinite(tolerance)||tolerance<0||tolerance>1000)throw Error('Choose adaptive tolerance from 0 to 1000 metres.');
        if(!window.GeoTerrainMesh)throw Error('Terrain mesh module is unavailable. Reload or choose Heightmap fallback.');
        notice(`Reading the shared terrain patch for ${d.name}…`);
        const response=await fetch(`${base}/terrain-patch?band=${band}&factor=${factor}&size=129`);
        if(!response.ok)throw Error(await requestError(response));
        const raw=await response.arrayBuffer();payloadBytes=raw.byteLength;patch=JSON.parse(new TextDecoder().decode(raw));
        if(generation!==renderGeneration)return;
        comparison=window.GeoTerrainMesh.compare(patch,{regularStep:4,tolerance});
        if(!comparison[mode].triangles.length)throw Error('This patch has no valid terrain cells. The previous scene remains active; choose another DEM or Heightmap fallback.');
      }
      removeDisjoint(d);clearTerrain();const epoch=sceneEpoch;
      terrainId=d.id;terrainState={dataset:d,band,factor,style,layer:null,patch,mode,payloadBytes};
      if(patch){meshComparison=comparison;patchCache=patch;useMesh(mode,{resetCamera:true,started});}
      else{
        viewer.terrainProvider=new Cesium.CustomHeightmapTerrainProvider({width:33,height:33,tilingScheme:new Cesium.GeographicTilingScheme(),callback:(x,y,level)=>terrainHeightmap(base,d,band,factor,epoch,x,y,level)});
        updateElevationColors();viewRelief();$('activeMethod').textContent='Heightmap fallback · 33 × 33 per tile';
        notice(`${d.name} · elevation band ${band}, converted to metres. Colors and terrain use the same scale, offset and conversion.`);
      }
      $('pointReadout').hidden=false;$('pointValue').textContent='Click a point to read the source elevation; outside coverage shows No data.';
    }else{
      if(![1,3].includes(bands.length))throw Error('Choose one or three bands.');
      const [w,s,e,n]=d.bounds;if(s>=85.0511||n<=-85.0511)throw Error('Web Mercator imagery cannot display polar-only coverage.');
      removeDisjoint(d);const epoch=sceneEpoch;
      if(layers.has(d.id))viewer.imageryLayers.remove(layers.get(d.id).layer,true);
      const provider=new Cesium.UrlTemplateImageryProvider({url:`${base}/tiles/{z}/{x}/{y}.png?bands=${bands.join(',')}&stretch=${$('stretch').value}`,rectangle:Cesium.Rectangle.fromDegrees(w,Math.max(-85.0511,s),e,Math.min(85.0511,n)),maximumLevel:24,credit:d.organizer?'Polytech × Geoscan organizer raster':'GeoStream 3D · uploaded raster'});
      provider.errorEvent.addEventListener(error=>{if(layers.get(d.id)?.layer?.imageryProvider===provider||layers.get(d.id)?.provider===provider)sceneNotice(epoch,`Imagery tiles failed for ${d.name}: ${error?.message||'request error'}. Reapply and inspect the server log.`)});
      const layer=viewer.imageryLayers.addImageryProvider(provider);layers.set(d.id,{layer,provider,name:d.name,bounds:d.bounds});fly();notice(`${d.name} · imagery. Select three bands manually for a false-color composite.`);
    }
    const official=Boolean(d.organizer?.path)||projects.some(p=>p.dataset_id===d.id);
    $('sourceAttribution').textContent=official?'Source: Polytech × Geoscan organizer data':`Source: uploaded GeoTIFF · ${d.name}`;
    $('sourceAttribution').href=official?'https://github.com/Poly-Geoscan-Hack/geotiff-web-template':'#globe';
    updateControls();renderLayers();
  }catch(error){if(generation===renderGeneration){notice(error.message);throw error;}}
}
function changeMesh(mode){
  if(!terrainState?.patch||selected?.id!==terrainId){$('terrainMode').value=mode;notice('Apply the selected DEM to load its bounded comparison patch.');updateControls();return;}
  try{useMesh(mode);}catch(error){notice(error.message);}
}
async function inspectElevation(position){
  if(!terrainState)return;const epoch=sceneEpoch,token=++pointGeneration,state=terrainState;
  let cartesian;try{if(viewer.scene.pickPositionSupported)cartesian=viewer.scene.pickPosition(position);}catch{}
  if(!cartesian){const ray=viewer.camera.getPickRay(position);cartesian=ray&&viewer.scene.globe.pick(ray,viewer.scene);}
  if(!cartesian){$('pointValue').textContent='No data · point is outside the globe.';return;}
  const point=Cesium.Cartographic.fromCartesian(cartesian),longitude=Cesium.Math.toDegrees(point.longitude),latitude=Cesium.Math.toDegrees(point.latitude);
  $('pointValue').textContent='Reading source elevation…';
  try{const sample=await api(`/api/datasets/${state.dataset.id}/elevation?longitude=${longitude}&latitude=${latitude}&band=${state.band}&factor=${state.factor}`);if(epoch!==sceneEpoch||token!==pointGeneration)return;const value=sample.value_m??sample.value;$('pointValue').textContent=sample.valid?`${value.toLocaleString(undefined,{maximumFractionDigits:3})} m · ${latitude.toFixed(5)}°, ${longitude.toFixed(5)}° · nearest source pixel`:`No data · ${latitude.toFixed(5)}°, ${longitude.toFixed(5)}°`;
  }catch(error){if(epoch===sceneEpoch&&token===pointGeneration)$('pointValue').textContent=`Elevation unavailable: ${error.message}. Click again to retry.`;}
}
$('kind').onchange=()=>{renderGeneration++;updateControls()};
$('terrainMode').onchange=()=>{renderGeneration++;updateControls();if(['regular','adaptive'].includes($('terrainMode').value)&&terrainState?.patch)changeMesh($('terrainMode').value)};
$('regularMesh').onclick=()=>changeMesh('regular');$('adaptiveMesh').onclick=()=>changeMesh('adaptive');
$('tolerance').onchange=()=>{if(!terrainState?.patch||selected?.id!==terrainId||$('kind').value!=='terrain')return;const tolerance=Number($('tolerance').value);if(!Number.isFinite(tolerance)||tolerance<0||tolerance>1000){notice('Choose adaptive tolerance from 0 to 1000 metres.');return;}try{const patch=terrainState.patch;meshComparison=window.GeoTerrainMesh.compare(patch,{regularStep:4,tolerance});useMesh(terrainState.mode);}catch(error){notice(error.message);}};$('viewRelief').onclick=viewRelief;
$('elevationColors').onchange=()=>{if(terrainState&&terrainId===selected?.id&&$('kind').value==='terrain')updateElevationColors()};$('render').onclick=()=>apply().catch(()=>{});$('fly').onclick=fly;
$('remove').onclick=async()=>{if(!selected||!confirm('Delete the local dataset?'))return;try{const id=selected.id;await api(`/api/datasets/${id}`,{method:'DELETE'});if(layers.has(id)){viewer.imageryLayers.remove(layers.get(id).layer,true);layers.delete(id)}if(terrainId===id)clearTerrain();library=library.filter(x=>x.id!==id);selected=null;$('controls').hidden=true;$('metadata').textContent='Select a dataset.';refreshLibrary();renderLayers()}catch(e){notice(e.message)}};
$('upload').onsubmit=e=>{e.preventDefault();notice('Uploading and analyzing…');const form=new FormData();form.append('file',$('file').files[0]);if($('aux').files[0])form.append('aux',$('aux').files[0]);const button=e.target.querySelector('button');button.disabled=true;$('progress').hidden=false;const xhr=new XMLHttpRequest();xhr.open('POST','/api/datasets');xhr.upload.onprogress=p=>{if(p.lengthComputable){$('progress').max=p.total;$('progress').value=p.loaded}if(p.loaded===p.total){$('progress').removeAttribute('value');notice('Inspecting metadata and band samples…')}};xhr.onload=()=>{try{const data=JSON.parse(xhr.responseText);if(xhr.status!==201)throw Error(data.detail||'Import failed');library.push(data);select(data);notice('Dataset imported. Verify interpretation and apply to globe.');e.target.reset()}catch(err){notice(err.message)}finally{button.disabled=false;$('progress').hidden=true}};xhr.onerror=()=>{notice('Upload failed');button.disabled=false;$('progress').hidden=true};xhr.send(form)};
async function init(){try{if(!window.Cesium)throw Error('CesiumJS could not load; check internet access.');window.CESIUM_BASE_URL=root;viewer=new Cesium.Viewer('globe',{baseLayer:false,baseLayerPicker:false,geocoder:false,animation:false,timeline:false,sceneModePicker:true,navigationHelpButton:false,homeButton:true,fullscreenButton:false,terrainProvider:new Cesium.EllipsoidTerrainProvider()});viewer.scene.globe.baseColor=Cesium.Color.fromCssColorString('#26394b');try{const p=await Cesium.TileMapServiceImageryProvider.fromUrl(root+'Assets/Textures/NaturalEarthII');viewer.imageryLayers.addImageryProvider(p,0)}catch(e){console.warn('Optional basemap unavailable',e)}viewer.camera.setView({destination:Cesium.Cartesian3.fromDegrees(30,45,16000000)});$('status').textContent='READY · LOCAL ENGINE';viewer.camera.changed.addEventListener(()=>{const c=viewer.camera.positionCartographic;$('coords').textContent=`${Cesium.Math.toDegrees(c.latitude).toFixed(3)}°, ${Cesium.Math.toDegrees(c.longitude).toFixed(3)}° · ${(c.height/1000).toFixed(2)} km`});library=await api('/api/datasets');refreshLibrary();if(library.length)select(library[0]);await loadProjects();
viewer.scene.globe.enableLighting=false;
viewer.scene.light=new Cesium.DirectionalLight({direction:Cesium.Cartesian3.clone(viewer.camera.directionWC),intensity:1.3});
viewer.scene.preRender.addEventListener(()=>{Cesium.Cartesian3.clone(viewer.camera.directionWC,viewer.scene.light.direction)});
const pickHandler=new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);pickHandler.setInputAction(movement=>inspectElevation(movement.position),Cesium.ScreenSpaceEventType.LEFT_CLICK);}catch(e){$('status').textContent='INITIALIZATION ERROR';notice(e.message)}}
let frames=0,last=performance.now(),fps=0;function tick(t){frames++;if(t-last>1000){fps=Math.round(frames*1000/(t-last));frames=0;last=t}requestAnimationFrame(tick)}requestAnimationFrame(tick);
async function metrics(){try{const m=await api('/api/metrics');const reqs=performance.getEntriesByType('resource').filter(e=>e.name.includes('/tiles/')||e.name.includes('/terrain/'));const recent=reqs.slice(-30);const average=recent.length?`${(recent.reduce((s,e)=>s+e.duration,0)/recent.length).toFixed(1)} ms`:'—';pair($('metrics'),[['Frame-loop rate',`${fps} /s`],['Recent tile latency',average],['Imagery cache hits',m.imagery.hits],['Imagery cache misses',m.imagery.misses],['Terrain cache hits',m.terrain.hits],['Terrain cache misses',m.terrain.misses]])}catch{}}setInterval(metrics,2000);init();
