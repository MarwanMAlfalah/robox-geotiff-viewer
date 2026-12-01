const test=require('node:test');
const assert=require('node:assert/strict');
const {build,compare}=require('../web/terrain-mesh.js');

function patch(size,height=(x,y)=>x+y,valid=()=>true){
  const p={size,heights:[],mask:[],longitudes:[],latitudes:[]};
  for(let y=0;y<size;y++)for(let x=0;x<size;x++){
    p.heights.push(height(x,y));p.mask.push(valid(x,y)?1:0);
    p.longitudes.push(84+x*.0001);p.latitudes.push(56-y*.0001);
  }
  return p;
}
function close(a,b,tolerance=1e-7){assert.ok(Math.abs(a-b)<=tolerance,`${a} != ${b}`);}
function assertMaskAndCoverage(p,mesh){
  const size=p.size,xy=mesh.vertices,tri=mesh.triangles;
  let area=0;
  for(let i=0;i<tri.length;i+=3){
    const v=[tri[i],tri[i+1],tri[i+2]].map(index=>[xy[index*2],xy[index*2+1]]);
    const [a,b,c]=v;
    area+=Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
    // The implementation only emits a coarse triangle when every cell in
    // its bounding box is valid; a single invalid sample cannot be bridged.
    for(let y=Math.min(...v.map(q=>q[1]));y<Math.max(...v.map(q=>q[1]));y++){
      for(let x=Math.min(...v.map(q=>q[0]));x<Math.max(...v.map(q=>q[0]));x++){
        const k=y*size+x;
        for(const point of [k,k+1,k+size,k+size+1])assert.equal(p.mask[point],1);
      }
    }
  }
  let validCells=0;
  for(let y=0;y<size-1;y++)for(let x=0;x<size-1;x++){
    const k=y*size+x;if([k,k+1,k+size,k+size+1].every(i=>p.mask[i]))validCells++;
  }
  assert.equal(area,validCells);assert.equal(mesh.metrics.covered_cells,validCells);
  close(mesh.metrics.cell_coverage,validCells?1:0);
}

test('a valid zero-metre plane remains complete and simplifies to two real triangles',()=>{
  const p=patch(33,()=>0);
  const regular=build(p,{mode:'regular',regularStep:4});
  const adaptive=build(p,{mode:'adaptive',tolerance:1});
  assert.equal(adaptive.metrics.triangle_count,2);
  assert.equal(regular.metrics.triangle_count,128);
  for(const mesh of [regular,adaptive]){
    assert.equal(mesh.metrics.evaluated_samples,1089);
    assert.equal(mesh.metrics.excluded_nodata,0);
    assert.equal(mesh.metrics.excluded_uncovered,0);
    assert.equal(mesh.metrics.mae_m,0);assert.equal(mesh.metrics.p95_m,0);
    assertMaskAndCoverage(p,mesh);
  }
});

test('both modes preserve identical conservative coverage at holes and source edges',()=>{
  const p=patch(33,(x,y)=>Math.sin(x*.2)*10+y,
    (x,y)=>x>1&&y>2&&x<31&&!(x>=12&&x<=17&&y>=10&&y<=19));
  const a=build(p,{mode:'regular',regularStep:4});
  const b=build(p,{mode:'adaptive',tolerance:1});
  for(const mesh of [a,b]){assertMaskAndCoverage(p,mesh);assert.ok(mesh.metrics.excluded_nodata>0);}
  assert.equal(a.metrics.evaluated_samples,b.metrics.evaluated_samples);
  assert.equal(a.metrics.excluded_uncovered,b.metrics.excluded_uncovered);
  assert.equal(a.metrics.valid_cells,b.metrics.valid_cells);
});

test('measured barycentric error is independent of requested tolerance and full-grid regular is exact',()=>{
  const p=patch(17,(x,y)=>x*x+y*y);
  const exact=build(p,{mode:'regular',regularStep:1});
  const coarse=build(p,{mode:'adaptive',tolerance:1000});
  assert.equal(exact.metrics.triangle_count,512);close(exact.metrics.max_error_m,0);
  assert.equal(coarse.metrics.triangle_count,2);
  // Corner interpolation over x^2+y^2 is 16x+16y on both root triangles.
  const errors=[];
  for(let y=0;y<17;y++)for(let x=0;x<17;x++)errors.push(16*x+16*y-x*x-y*y);
  errors.sort((a,b)=>a-b);
  close(coarse.metrics.mae_m,errors.reduce((a,b)=>a+b,0)/289);
  close(coarse.metrics.p95_m,errors[Math.ceil(289*.95)-1]);
  close(coarse.metrics.max_error_m,128);
  assert.notEqual(coarse.metrics.max_error_m,coarse.metrics.tolerance_m);
});

test('isolated valid samples, all-NoData and nonfinite heights have explicit exclusions',()=>{
  const isolated=patch(9,()=>0,(x,y)=>x===4&&y===4);
  const a=build(isolated,{mode:'adaptive'});
  assert.equal(a.metrics.triangle_count,0);assert.equal(a.metrics.reference_valid_samples,1);
  assert.equal(a.metrics.excluded_uncovered,1);assert.equal(a.metrics.evaluated_samples,0);
  assert.equal(a.metrics.mae_m,null);assert.equal(a.metrics.p95_m,null);
  const empty=patch(9,()=>0,()=>false),b=build(empty,{mode:'regular'});
  assert.equal(b.metrics.excluded_nodata,81);assert.equal(b.metrics.triangle_count,0);
  const malformed=patch(9);malformed.heights[40]=NaN;
  const c=build(malformed,{mode:'adaptive'});assert.equal(c.metrics.excluded_nodata,1);
});

test('mask-driven RTIN subdivision remains conforming: no vertex terminates inside another edge',()=>{
  const p=patch(33,(x,y)=>Math.sin(x*.3)*Math.cos(y*.2)*20,(x,y)=>!(x>=13&&x<=17&&y>=14&&y<=18));
  const mesh=build(p,{mode:'adaptive',tolerance:.8}),xy=mesh.vertices,tri=mesh.triangles;
  for(let i=0;i<tri.length;i+=3)for(let edge=0;edge<3;edge++){
    const a=tri[i+edge]*2,b=tri[i+(edge+1)%3]*2;
    const ax=xy[a],ay=xy[a+1],bx=xy[b],by=xy[b+1];
    for(let v=0;v<xy.length;v+=2){
      const x=xy[v],y=xy[v+1];
      const cross=(x-ax)*(by-ay)-(y-ay)*(bx-ax),dot=(x-ax)*(bx-ax)+(y-ay)*(by-ay),len=(bx-ax)**2+(by-ay)**2;
      assert.ok(cross!==0||dot<=0||dot>=len,'T-junction detected');
    }
  }
});

test('same reference patch supports a measured accuracy comparison at a similar budget',()=>{
  const p=patch(33,(x,y)=>Math.sin(x/4)*Math.cos(y/4)*20);
  const result=compare(p,{tolerance:1,regularStep:4});
  assert.equal(result.regular.metrics.reference_valid_samples,result.adaptive.metrics.reference_valid_samples);
  assert.equal(result.regular.metrics.evaluated_samples,result.adaptive.metrics.evaluated_samples);
  assert.ok(result.comparison.matched_budget);
  assert.equal(result.comparison.similar_budget,result.comparison.matched_budget_difference<=.15);
  if(result.comparison.similar_budget)close(result.comparison.matched_p95_difference_m,result.comparison.matched_budget.p95_m-result.regular.metrics.p95_m);
  assert.ok(result.adaptive.metrics.generation_ms>=0);
  assert.equal(result.adaptive.metrics.mesh_bytes,result.adaptive.vertices.byteLength+result.adaptive.triangles.byteLength);
});

test('bounded sizes and options reject invalid input without allocating an unbounded grid',()=>{
  assert.throws(()=>build({size:1025}),/Patch size/);
  assert.throws(()=>build(patch(10)),/Patch size/);
  assert.throws(()=>build(patch(9),{tolerance:NaN}),/Tolerance/);
  assert.throws(()=>build(patch(9),{mode:'random'}),/Choose regular/);
  assert.throws(()=>build(patch(9),{regularStep:3}),/spacing/);
});
