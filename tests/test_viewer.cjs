const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const GeoTerrainMesh=require('../web/terrain-mesh.js');

class Element {
  constructor(){this.value='';this.checked=true;this.hidden=false;this.children=[];this.style={};this.firstChild={textContent:''};}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  setAttribute(){}
}
async function viewerFixture(){
  const elements=new Map(),requests=[],imagery=[],primitives=[],postRender=[];
  const element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id)};
  const meta={id:'dem',name:'111.tif',suggested_kind:'elevation',bounds:[84.92,56.52,84.94,56.53],
    default_bands:[1],bands:[{dtype:'float32',color:'gray',p2:40,p98:80,nodata:'-32767'}],
    width:128,height:128,band_count:1,overviews:[],file_bytes:100,inspect_ms:1};
  const style={minimum:40,maximum:80,range_label:'Sampled 2nd–98th percentiles',
    colors:[{position:0,color:'#284b8c'},{position:1,color:'#a64232'}]};
  class Provider{constructor(options){Object.assign(this,options);this.errorEvent={addEventListener(){}}}}
  class Ellipsoid{}
  const scene={scene:{primitives:{add(p){primitives.push(p);return p},remove(p){const i=primitives.indexOf(p);if(i>=0)primitives.splice(i,1)}},postRender:{addEventListener(fn){postRender.push(fn);return ()=>{const i=postRender.indexOf(fn);if(i>=0)postRender.splice(i,1)}}},requestRender(){},pickPositionSupported:true,pickPosition:()=>({longitude:85,latitude:56})},imageryLayers:{addImageryProvider(provider){const layer={provider,show:true};imagery.push(layer);return layer},
    remove(layer){const index=imagery.indexOf(layer);if(index>=0)imagery.splice(index,1)}},
    camera:{flyTo(){},flyToBoundingSphere(sphere,options){scene.flight={sphere,options};options.complete?.()}}};
  const context=vm.createContext({document:{getElementById:element,createElement:()=>new Element()},window:{GeoTerrainMesh},
    Cesium:{UrlTemplateImageryProvider:Provider,CustomHeightmapTerrainProvider:Provider,GeographicTilingScheme:class{},
      EllipsoidTerrainProvider:Ellipsoid,Rectangle:{fromDegrees:(...args)=>args},
      Cartesian3:{fromDegrees:(...args)=>args,distance:()=>600},
      BoundingSphere:class{static fromVertices(positions){return {positions}};constructor(center,radius){this.center=center;this.radius=radius}},
      HeadingPitchRange:class{constructor(heading,pitch,range){Object.assign(this,{heading,pitch,range})}},
      Geometry:class{constructor(o){Object.assign(this,o)}},GeometryAttribute:class{constructor(o){Object.assign(this,o)}},GeometryInstance:class{constructor(o){Object.assign(this,o)}},
      GeometryPipeline:{computeNormal:g=>g},ComponentDatatype:{DOUBLE:'double',UNSIGNED_BYTE:'byte'},PrimitiveType:{TRIANGLES:'triangles'},
      Primitive:class{constructor(o){Object.assign(this,o);this.ready=true}},PerInstanceColorAppearance:class{constructor(o){Object.assign(this,o)}},
      Cartographic:{fromCartesian:p=>p},Math:{toRadians:d=>d*Math.PI/180,toDegrees:d=>d}},
    TextDecoder,performance:{now:()=>0},requestAnimationFrame(){},setInterval(){},console,
    fetch:async url=>{requests.push(url);return {ok:true,json:async()=>url.includes('elevation-style')?style:{entries:[]}}},
    fixture:{meta,scene}});
  vm.runInContext(fs.readFileSync('web/app.js','utf8'),context);
  await Promise.resolve();await Promise.resolve();
  vm.runInContext('viewer=fixture.scene;library=[fixture.meta];select(fixture.meta);',context);
  return {context,element,requests,imagery,primitives,postRender,scene,Ellipsoid,run:code=>vm.runInContext(code,context)};
}

test('DEM colors share applied settings; toggling preserves terrain and legend identity',async()=>{
  const f=await viewerFixture();
  assert.equal(f.element('applyDataset').textContent,'111.tif');
  f.element('factor').value='0.5';
  await f.run('apply()');
  assert.ok(f.requests.some(url=>url.includes('elevation-style?band=1&factor=0.5')));
  assert.match(f.imagery[0].provider.url,/style=elevation&bands=1&factor=0.5/);
  assert.equal(f.element('legendName').textContent,'111.tif');
  assert.equal(f.element('legendLow').textContent,'40 m');
  assert.match(f.element('legendRange').textContent,/2nd–98th/);
  assert.equal(f.element('elevationLegend').hidden,false);
  assert.ok(f.scene.flight.options.offset.pitch<0&&f.scene.flight.options.offset.pitch>-Math.PI/2);
  const terrain=f.scene.terrainProvider;
  f.element('elevationColors').checked=false;f.element('elevationColors').onchange();
  assert.equal(f.imagery.length,0);assert.equal(f.element('elevationLegend').hidden,true);
  assert.equal(f.scene.terrainProvider,terrain);
  // Editing pending settings must not silently recolor an already applied DEM.
  f.element('factor').value='5';f.element('elevationColors').checked=true;f.element('elevationColors').onchange();
  assert.match(f.imagery[0].provider.url,/factor=0.5/);
});

test('applying disjoint imagery removes DEM colors, legend and terrain together',async()=>{
  const f=await viewerFixture();await f.run('apply()');
  f.run("fixture.meta={...fixture.meta,id:'image',name:'Sequoia.tif',suggested_kind:'image',bounds:[-112,33,-111,34]};library.push(fixture.meta);select(fixture.meta);");
  assert.equal(f.element('applyDataset').textContent,'Sequoia.tif');
  await f.run('apply()');
  assert.ok(f.scene.terrainProvider instanceof f.Ellipsoid);
  assert.equal(f.element('elevationLegend').hidden,true);
  assert.equal(f.imagery.length,1);
  assert.ok(!f.imagery[0].provider.url.includes('style=elevation'));
});


test('heightmap failures include HTTP reason and coordinates; old scene failures cannot replace new status',async()=>{
  const f=await viewerFixture();await f.run('apply()');
  f.context.fetch=async()=>({ok:false,status:500,json:async()=>({detail:{message:'fixture GDAL read failed',reason:'OSError'}})});
  await assert.rejects(f.run("terrainHeightmap('/api/datasets/dem',fixture.meta,1,1,sceneEpoch,385833,48755,18)"),/HTTP 500.*fixture GDAL/);
  assert.match(f.element('notice').textContent,/tile 18\/385833\/48755/);
  f.run("sceneEpoch++;notice('New scene ready')");
  await assert.rejects(f.run("terrainHeightmap('/api/datasets/dem',fixture.meta,1,1,sceneEpoch-1,385833,48755,18)"));
  assert.equal(f.element('notice').textContent,'New scene ready');
  f.context.fetch=async()=>{throw Error('fixture disconnected')};
  await assert.rejects(f.run("terrainHeightmap('/api/datasets/dem',fixture.meta,1,1,sceneEpoch,385833,48755,18)"),/fixture disconnected/);
  f.context.fetch=async()=>({ok:true,arrayBuffer:async()=>new ArrayBuffer(4)});
  await assert.rejects(f.run("terrainHeightmap('/api/datasets/dem',fixture.meta,1,1,sceneEpoch,385833,48755,18)"),/expected 4356/);
});

test('bounded meshes share reference grid, legend, camera and optional colors; valid zero source pick',async()=>{
  const f=await viewerFixture(),size=33,count=size*size;
  const patch={size,heights:Array.from({length:count},(_,i)=>40+Math.sin(i%size/4)*10),mask:Array(count).fill(1),
    longitudes:Array.from({length:count},(_,i)=>84.92+(i%size)/size*.02),latitudes:Array.from({length:count},(_,i)=>56.53-Math.floor(i/size)/size*.01),bounds:[84.92,56.52,84.94,56.53],read_ms:3};
  f.context.fetch=async url=>url.includes('terrain-patch')?{ok:true,arrayBuffer:async()=>new TextEncoder().encode(JSON.stringify(patch)).buffer}:
    {ok:true,json:async()=>url.includes('/elevation?')?{valid:true,value_m:0,unit:'m'}:{minimum:40,maximum:80,range_label:'Sampled 2nd–98th percentiles',colors:[{position:0,color:'#284b8c'},{position:1,color:'#a64232'}]}};
  f.element('terrainMode').value='adaptive';f.element('tolerance').value='1';await f.run('apply()');
  assert.equal(f.primitives.length,1);assert.equal(f.element('benchmarkPanel').hidden,false);
  assert.match(f.element('activeMethod').textContent,/Adaptive/);assert.equal(f.element('elevationLegend').hidden,false);
  const flight=f.scene.flight;f.run("changeMesh('regular')");assert.equal(f.scene.flight,flight);assert.equal(f.primitives.length,1);
  for(const fn of [...f.postRender])fn();assert.match(f.element('firstVisible').textContent,/method switch/);
  assert.match(f.element('activeMethod').textContent,/Regular/);
  assert.equal(f.run('terrainState.patch.size'),size);
  f.element('elevationColors').checked=false;f.element('elevationColors').onchange();
  assert.equal(f.element('elevationLegend').hidden,true);assert.equal(f.primitives.length,1);
  await f.run('inspectElevation({x:1,y:1})');assert.match(f.element('pointValue').textContent,/^0 m/);
  f.context.fetch=async()=>({ok:true,json:async()=>({valid:false,value_m:null})});
  await f.run('inspectElevation({x:1,y:1})');assert.match(f.element('pointValue').textContent,/^No data/);
});

test('missing project exposes prepare action and stale project completion cannot select a newer scene',async()=>{
  const f=await viewerFixture();
  f.context.fetch=async url=>({ok:true,json:async()=>url==='/api/projects'?{projects:[]}:[]});
  f.context.project={id:'terrain',title:'Terrain Explorer',kind:'terrain',dataset_name:'111.tif',dataset_id:null,selection:'/elevation/111.tif'};
  await f.run('openProject(project)');assert.equal(f.element('prepareProject').hidden,false);
  assert.match(f.element('projectStatus').textContent,/not prepared/);
  let release;
  f.context.fetch=async()=>new Promise(resolve=>{release=()=>resolve({ok:true,json:async()=>[]})});
  const pending=f.run('openProject(project)');
  f.run("projectGeneration++;renderGeneration++;projectNotice('Newer project ready')");
  release();await pending;
  assert.equal(f.element('projectStatus').textContent,'Newer project ready');
});
