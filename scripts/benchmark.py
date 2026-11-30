"""Run a repeatable local tile benchmark on a real GeoTIFF; no invented metrics."""
import argparse, json, math, statistics, time, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import raster
p=argparse.ArgumentParser();p.add_argument('file',type=Path);p.add_argument('--zoom',type=int,default=14);p.add_argument('--repeat',type=int,default=10);args=p.parse_args()
if not 0<=args.zoom<=24 or args.repeat<1:p.error('invalid zoom/repeat')
path=args.file.resolve();m=raster.inspect(path);w,s,e,n=m['bounds'];lon=(w+e)/2 if w<=e else ((w+e+360)/2+180)%360-180;lat=max(-85,min(85,(s+n)/2));num=2**args.zoom;x=min(num-1,max(0,int((lon+180)/360*num)));y=min(num-1,max(0,int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*num)))
bands=tuple(m['default_bands']);limits=tuple((m['bands'][i-1]['p2'],m['bands'][i-1]['p98']) for i in bands);params=(str(path),args.zoom,x,y,bands,'percentile',limits,m['palette'] and bands==(1,));cold=[];warm=[]
for _ in range(args.repeat):
    raster.tile.cache_clear();t=time.perf_counter();payload=raster.tile(*params);cold.append((time.perf_counter()-t)*1000);t=time.perf_counter();raster.tile(*params);warm.append((time.perf_counter()-t)*1000)
print(json.dumps(dict(file=path.name,synthetic='synthetic_' in path.name,source_bytes=m['file_bytes'],inspect_ms=m['inspect_ms'],tile_xyz=[args.zoom,x,y],tile_bytes=len(payload),repeats=args.repeat,uncached_median_ms=round(statistics.median(cold),4),in_process_cache_median_ms=round(statistics.median(warm),4),note='In-process benchmark, excludes network and browser; OS file cache may be warm.'),indent=2))
