'use strict';
// Prefer a self-hosted Cesium build, then fall back to the pinned public CDN.
(async()=>{
 const local='/vendor/cesium/',remote='https://cesium.com/downloads/cesiumjs/releases/1.124/Build/Cesium/';
 let base=remote;try{const r=await fetch(local+'Cesium.js',{method:'HEAD'});if(r.ok)base=local}catch{}
 window.CESIUM_BASE_URL=base;
 const css=document.createElement('link');css.rel='stylesheet';css.href=base+'Widgets/widgets.css';document.head.append(css);
 const script=document.createElement('script');script.src=base+'Cesium.js';script.onload=()=>{const martini=document.createElement('script');martini.src='vendor-source/martini.js';martini.onload=()=>{const mesh=document.createElement('script');mesh.src='terrain-mesh.js';mesh.onload=()=>{const app=document.createElement('script');app.src='app.js';document.head.append(app)};mesh.onerror=()=>{document.getElementById('notice').textContent='Terrain mesh module failed to load. Reload the page.'};document.head.append(mesh)};martini.onerror=()=>{document.getElementById('notice').textContent='Adaptive mesh library failed to load. Reload the page.'};document.head.append(martini)};script.onerror=()=>{document.getElementById('status').textContent='CESIUM UNAVAILABLE';document.getElementById('notice').textContent='Connect to the internet or install the local Cesium bundle (npm install && npm run vendor).'};document.head.append(script);
})();
