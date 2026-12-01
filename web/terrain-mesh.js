/* Bounded, mask-aware patch meshes. MARTINI is vendored under its ISC license. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory(require('./vendor-source/martini.js'));
  else root.GeoTerrainMesh=factory(root.Martini);
})(typeof globalThis!=='undefined'?globalThis:this,function(Martini){
  'use strict';
  const now=()=>typeof performance!=='undefined'?performance.now():Date.now();
  const generators=new Map();
  function prepare(patch){
    const size=patch.size,n=size-1,count=size*size;
    if(!Number.isInteger(size)||size<3||size>257||(n&(n-1)))throw Error('Patch size must be 2^n + 1, from 3 through 257.');
    const suppliedMask=patch.mask||patch.valid;
    if(!patch.heights||patch.heights.length!==count||!suppliedMask||suppliedMask.length!==count)throw Error('Patch heights and validity mask must match its grid size.');
    const mask=new Uint8Array(count),heights=new Float64Array(count);
    let referenceValid=0;
    for(let i=0;i<count;i++){
      mask[i]=suppliedMask[i]&&Number.isFinite(patch.heights[i])?1:0;
      if(mask[i]){heights[i]=patch.heights[i];referenceValid++;}
    }
    // Cell coverage, independent of height: valid zero metres is never NoData.
    // A cell is displayed only when all four reference samples are valid.
    const invalidPrefix=new Uint32Array(size*size);
    let validCells=0;
    for(let y=0;y<n;y++){
      let row=0;
      for(let x=0;x<n;x++){
        const i=y*size+x;
        const valid=mask[i]&&mask[i+1]&&mask[i+size]&&mask[i+size+1];
        validCells+=valid?1:0;row+=valid?0:1;
        invalidPrefix[(y+1)*size+x+1]=invalidPrefix[y*size+x+1]+row;
      }
    }
    function invalidCells(ax,ay,bx,by,cx,cy){
      const x0=Math.min(ax,bx,cx),x1=Math.max(ax,bx,cx);
      const y0=Math.min(ay,by,cy),y1=Math.max(ay,by,cy);
      return invalidPrefix[y1*size+x1]-invalidPrefix[y0*size+x1]-invalidPrefix[y1*size+x0]+invalidPrefix[y0*size+x0];
    }
    if(!generators.has(size))generators.set(size,new Martini(size));
    return {size,n,count,mask,heights,referenceValid,validCells,invalidCells,generator:generators.get(size)};
  }
  function extract(reference,mode,tolerance,regularStep){
    const {size,n,heights,generator,invalidCells}=reference;
    const tile=generator.createTile(heights);
    if(mode==='regular')tile.errors.fill(0);
    // Force a conforming RTIN refinement along the mask. Conservatively
    // refining a triangle's whole bounding box may add triangles near holes,
    // but never removes valid cells or bridges an invalid cell. Shared RTIN
    // midpoint errors enforce compatible splits on both sides of every edge.
    for(let i=generator.numTriangles-1;i>=0;i--){
      const k=i*4,ax=generator.coords[k],ay=generator.coords[k+1],bx=generator.coords[k+2],by=generator.coords[k+3];
      const mx=(ax+bx)>>1,my=(ay+by)>>1,cx=mx+my-ay,cy=my+ax-mx;
      if(invalidCells(ax,ay,bx,by,cx,cy)||(mode==='regular'&&Math.max(Math.abs(ax-bx),Math.abs(ay-by),Math.abs(ax-cx),Math.abs(ay-cy))>regularStep))tile.errors[my*size+mx]=Infinity;
      if(i<generator.numParentTriangles){
        const left=((ay+cy)>>1)*size+((ax+cx)>>1),right=((by+cy)>>1)*size+((bx+cx)>>1);
        tile.errors[my*size+mx]=Math.max(tile.errors[my*size+mx],tile.errors[left],tile.errors[right]);
      }
    }
    const generated=tile.getMesh(mode==='regular'?0:tolerance),used=new Map(),xy=[],indices=[];
    let coveredCells=0;
    for(let i=0;i<generated.triangles.length;i+=3){
      const old=[generated.triangles[i],generated.triangles[i+1],generated.triangles[i+2]];
      const [a,b,c]=old.map(index=>[generated.vertices[index*2],generated.vertices[index*2+1]]);
      if(invalidCells(...a,...b,...c))continue;
      coveredCells+=Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
      for(const index of old){
        if(!used.has(index)){used.set(index,xy.length/2);xy.push(generated.vertices[index*2],generated.vertices[index*2+1]);}
        indices.push(used.get(index));
      }
    }
    return {vertices:new Uint16Array(xy),triangles:new Uint32Array(indices),coveredCells};
  }
  function measure(reference,mesh){
    const {size,count,mask,heights}=reference,interpolated=new Float64Array(count);interpolated.fill(NaN);
    const xy=mesh.vertices,indices=mesh.triangles;
    for(let i=0;i<indices.length;i+=3){
      const a=indices[i]*2,b=indices[i+1]*2,c=indices[i+2]*2;
      const ax=xy[a],ay=xy[a+1],bx=xy[b],by=xy[b+1],cx=xy[c],cy=xy[c+1];
      const ah=heights[ay*size+ax],bh=heights[by*size+bx],ch=heights[cy*size+cx];
      const determinant=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy);
      for(let y=Math.min(ay,by,cy);y<=Math.max(ay,by,cy);y++){
        for(let x=Math.min(ax,bx,cx);x<=Math.max(ax,bx,cx);x++){
          const wa=((by-cy)*(x-cx)+(cx-bx)*(y-cy))/determinant;
          const wb=((cy-ay)*(x-cx)+(ax-cx)*(y-cy))/determinant,wc=1-wa-wb;
          if(wa>=-1e-10&&wb>=-1e-10&&wc>=-1e-10)interpolated[y*size+x]=wa*ah+wb*bh+wc*ch;
        }
      }
    }
    const errors=[];let sum=0,excludedUncovered=0;
    for(let i=0;i<count;i++)if(mask[i]){
      if(!Number.isFinite(interpolated[i])){excludedUncovered++;continue;}
      const error=Math.abs(interpolated[i]-heights[i]);sum+=error;errors.push(error);
    }
    errors.sort((a,b)=>a-b);
    return {reference_valid_samples:reference.referenceValid,evaluated_samples:errors.length,
      excluded_nodata:count-reference.referenceValid,excluded_uncovered:excludedUncovered,
      mae_m:errors.length?sum/errors.length:null,
      p95_m:errors.length?errors[Math.max(0,Math.ceil(errors.length*.95)-1)]:null,
      max_error_m:errors.length?errors[errors.length-1]:null};
  }
  function buildPrepared(reference,options={}){
    const mode=options.mode||'adaptive',tolerance=options.tolerance??1,regularStep=options.regularStep??Math.min(4,reference.n);
    if(!['regular','adaptive'].includes(mode))throw Error('Choose regular or adaptive mesh.');
    if(!Number.isFinite(tolerance)||tolerance<0||tolerance>10000)throw Error('Tolerance must be a finite value from 0 to 10000 metres.');
    if(!Number.isInteger(regularStep)||regularStep<1||regularStep>reference.n||(regularStep&(regularStep-1)))throw Error('Regular spacing must be a power of two within the patch grid.');
    const started=now(),mesh=extract(reference,mode,tolerance,regularStep),generationMs=now()-started;
    const metricsStarted=now(),errors=measure(reference,mesh);
    return {vertices:mesh.vertices,triangles:mesh.triangles,metrics:{method:mode,
      tolerance_m:mode==='adaptive'?tolerance:null,regular_step:mode==='regular'?regularStep:null,
      triangle_count:mesh.triangles.length/3,vertex_count:mesh.vertices.length/2,
      valid_cells:reference.validCells,total_cells:reference.n*reference.n,
      covered_cells:mesh.coveredCells,valid_coverage:reference.validCells/(reference.n*reference.n),
      cell_coverage:reference.validCells?mesh.coveredCells/reference.validCells:0,
      ...errors,generation_ms:generationMs,error_measurement_ms:now()-metricsStarted,
      // Local CPU mesh arrays, not an HTTP transfer or compressed GPU payload.
      mesh_bytes:mesh.vertices.byteLength+mesh.triangles.byteLength,
      render_buffer_bytes:(mesh.vertices.length/2)*(3*8+4)+mesh.triangles.byteLength}};
  }
  function build(patch,options={}){return buildPrepared(prepare(patch),options);}
  function compare(patch,options={}){
    const reference=prepare(patch),regular=buildPrepared(reference,{...options,mode:'regular'}),adaptive=buildPrepared(reference,{...options,mode:'adaptive'});
    const target=regular.metrics.triangle_count;
    // Supplement the chosen tolerance with a bounded search for a similar
    // triangle budget. Its observed errors, not the tolerance, are compared.
    let minimum=Infinity,maximum=-Infinity;
    for(let i=0;i<reference.count;i++)if(reference.mask[i]){minimum=Math.min(minimum,reference.heights[i]);maximum=Math.max(maximum,reference.heights[i]);}
    let matched=adaptive,low=0,high=Math.min(10000,Math.max(0,maximum-minimum));
    function distance(mesh){return Math.abs(mesh.metrics.triangle_count-target);}
    for(let attempt=0;attempt<12&&target;attempt++){
      const tolerance=(low+high)/2,candidate=buildPrepared(reference,{...options,mode:'adaptive',tolerance});
      if(distance(candidate)<distance(matched))matched=candidate;
      if(candidate.metrics.triangle_count>target)low=tolerance;else high=tolerance;
    }
    const difference=target?Math.abs(matched.metrics.triangle_count-target)/target:null;
    return {regular,adaptive,comparison:{
      triangle_reduction:target?1-adaptive.metrics.triangle_count/target:null,
      matched_budget:matched.metrics,matched_budget_difference:difference,
      similar_budget:difference!==null&&difference<=.15,
      // Report accuracy difference only where the mesh budgets differ <=15%.
      matched_p95_difference_m:difference!==null&&difference<=.15&&matched.metrics.p95_m!==null&&regular.metrics.p95_m!==null?matched.metrics.p95_m-regular.metrics.p95_m:null,
      reference_grid:`${reference.size} × ${reference.size}`,coverage_rule:'Cells with four valid corners; identical coverage in both modes',
      error_method:'Barycentric interpolation at every covered valid reference-grid sample; absolute error in metres',
      payload_note:'Both meshes share one patch HTTP payload. Mesh bytes describe local XY/index arrays, not network transfer.'}};
  }
  return {build,compare};
});
