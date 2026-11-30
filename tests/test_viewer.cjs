const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');

class Element {
  constructor(){this.value='';this.checked=true;this.hidden=false;this.children=[];this.style={};this.firstChild={textContent:''};}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  setAttribute(){}
}
async function viewerFixture(){
  const elements=new Map(),requests=[],imagery=[];
  const element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id)};
  const meta={id:'dem',name:'111.tif',suggested_kind:'elevation',bounds:[84.92,56.52,84.94,56.53],
    default_bands:[1],bands:[{dtype:'float32',color:'gray',p2:40,p98:80,nodata:'-32767'}],
    width:128,height:128,band_count:1,overviews:[],file_bytes:100,inspect_ms:1};
  const style={minimum:40,maximum:80,range_label:'Sampled 2nd–98th percentiles',
    colors:[{position:0,color:'#284b8c'},{position:1,color:'#a64232'}]};
  class Provider{constructor(options){Object.assign(this,options);this.errorEvent={addEventListener(){}}}}
  class Ellipsoid{}
  const scene={imageryLayers:{addImageryProvider(provider){const layer={provider,show:true};imagery.push(layer);return layer},
    remove(layer){const index=imagery.indexOf(layer);if(index>=0)imagery.splice(index,1)}},
    camera:{flyTo(){},flyToBoundingSphere(sphere,options){scene.flight={sphere,options}}}};
  const context=vm.createContext({document:{getElementById:element,createElement:()=>new Element()},window:{},
    Cesium:{UrlTemplateImageryProvider:Provider,CustomHeightmapTerrainProvider:Provider,GeographicTilingScheme:class{},
      EllipsoidTerrainProvider:Ellipsoid,Rectangle:{fromDegrees:(...args)=>args},
      Cartesian3:{fromDegrees:(...args)=>args,distance:()=>600},
      BoundingSphere:class{constructor(center,radius){this.center=center;this.radius=radius}},
      HeadingPitchRange:class{constructor(heading,pitch,range){Object.assign(this,{heading,pitch,range})}},
      Math:{toRadians:d=>d*Math.PI/180}},
    performance:{now:()=>0},requestAnimationFrame(){},setInterval(){},console,
    fetch:async url=>{requests.push(url);return {ok:true,json:async()=>url.includes('elevation-style')?style:{entries:[]}}},
    fixture:{meta,scene}});
  vm.runInContext(fs.readFileSync('web/app.js','utf8'),context);
  await Promise.resolve();await Promise.resolve();
  vm.runInContext('viewer=fixture.scene;library=[fixture.meta];select(fixture.meta);',context);
  return {context,element,requests,imagery,scene,Ellipsoid,run:code=>vm.runInContext(code,context)};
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
