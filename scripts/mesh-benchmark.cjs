#!/usr/bin/env node
// Receives the SAME reference patch JSON used by the browser; emits metrics only.
const fs=require('node:fs');
const os=require('node:os');
const crypto=require('node:crypto');
const {compare}=require('../web/terrain-mesh.js');
const input=process.argv[2],tolerance=Number(process.argv[3]??1);
if(!input){console.error('Usage: node scripts/mesh-benchmark.cjs /ignored/path/patch.json [tolerance-metres]');process.exit(2)}
const raw=fs.readFileSync(input),patch=JSON.parse(raw);
const first=compare(patch,{tolerance,regularStep:4});
const warm=[];
for(let i=0;i<5;i++)warm.push(compare(patch,{tolerance,regularStep:4}));
const median=xs=>xs.sort((a,b)=>a-b)[Math.floor(xs.length/2)];
console.log(JSON.stringify({environment:{node:process.version,platform:os.platform(),arch:os.arch(),cpu:os.cpus()[0]?.model},
 patch:{sha256:crypto.createHash('sha256').update(raw).digest('hex'),size:patch.size,source_window:patch.source_window,bounds:patch.bounds,source:patch.source,payload_bytes:raw.length,server_read_ms:patch.read_ms},
 conditions:'First build in this Node process plus median of five subsequent builds. Filesystem/GDAL cache state uncontrolled; no GPU, browser frame or network transfer timing measured.',
 first:{regular:first.regular.metrics,adaptive:first.adaptive.metrics},
 warm_median_generation_ms:{regular:median(warm.map(x=>x.regular.metrics.generation_ms)),adaptive:median(warm.map(x=>x.adaptive.metrics.generation_ms))},
 comparison:first.comparison},null,2));
