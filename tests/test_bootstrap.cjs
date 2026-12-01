const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
async function boot(fail){
  const loaded=[],elements={notice:{},status:{}};
  const context=vm.createContext({window:{},console:{warn(){}},fetch:async()=>({ok:true}),document:{getElementById:id=>elements[id],createElement:tag=>({tag}),head:{append(element){if(element.tag!=='script')return;loaded.push(element.src);queueMicrotask(()=>element.src===fail?element.onerror():element.onload())}}}});
  await vm.runInContext(fs.readFileSync('web/bootstrap.js','utf8'),context);
  return {loaded,elements};
}
test('bootstrap orders Cesium, MARTINI, mesh and application',async()=>{const b=await boot();assert.deepEqual(b.loaded,['/vendor/cesium/Cesium.js','vendor-source/martini.js','terrain-mesh.js','app.js']);});
test('a failed adaptive dependency still boots the existing imagery and heightmap application',async()=>{const b=await boot('vendor-source/martini.js');assert.equal(b.loaded.at(-1),'app.js');assert.match(b.elements.notice.textContent,/Heightmap fallback/);});
