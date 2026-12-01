'use strict';
// The mesh dependency is optional: its failure must not remove the heightmap demo.
(async()=>{
  const local='/vendor/cesium/',remote='https://cesium.com/downloads/cesiumjs/releases/1.124/Build/Cesium/';
  let base=remote;
  try{const response=await fetch(local+'Cesium.js',{method:'HEAD'});if(response.ok)base=local}catch{}
  window.CESIUM_BASE_URL=base;
  const css=document.createElement('link');css.rel='stylesheet';css.href=base+'Widgets/widgets.css';document.head.append(css);
  function load(src){return new Promise((resolve,reject)=>{const script=document.createElement('script');script.src=src;script.onload=resolve;script.onerror=()=>reject(Error(`Could not load ${src}`));document.head.append(script)})}
  try{await load(base+'Cesium.js')}
  catch{document.getElementById('status').textContent='CESIUM UNAVAILABLE';document.getElementById('notice').textContent='Connect to the internet or install the local Cesium bundle (npm install && npm run vendor).';return;}
  try{await load('vendor-source/martini.js');await load('terrain-mesh.js')}
  catch(error){console.warn('Optional bounded mesh unavailable',error);document.getElementById('notice').textContent='Bounded mesh assets could not load. Heightmap fallback and imagery remain available; reload to retry.';}
  try{await load('app.js')}
  catch{document.getElementById('status').textContent='APPLICATION UNAVAILABLE';document.getElementById('notice').textContent='The viewer application could not load. Reload the page to retry.';}
})();
