import json, os, re, shutil, time, uuid
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from . import raster

ROOT=Path(__file__).resolve().parent.parent
DATA=Path(os.getenv('GEOSTREAM_DATA',str(ROOT/'data'))).resolve(); DATA.mkdir(parents=True,exist_ok=True)
MAX_BYTES=int(os.getenv('GEOSTREAM_MAX_BYTES',str(8*1024**3)))
app=FastAPI(title='GeoStream 3D',version='0.1.0')

def get(id):
    if not re.fullmatch(r'[a-f0-9]{32}',id): raise HTTPException(404,'Dataset not found')
    p=DATA/id
    try: return p/'source.tif',json.loads((p/'metadata.json').read_text(encoding='utf8'))
    except FileNotFoundError: raise HTTPException(404,'Dataset not found')

def save_dataset(source, name, sidecar=None):
    id=uuid.uuid4().hex; folder=DATA/id; folder.mkdir(); p=folder/'source.tif'
    try:
        total=0
        with p.open('wb') as f:
            while chunk:=source.read(1024*1024):
                total+=len(chunk)
                if total>MAX_BYTES: raise ValueError('File exceeds configured size limit.')
                f.write(chunk)
        if sidecar:
            blob=sidecar.read(4*1024*1024+1)
            if len(blob)>4*1024*1024: raise ValueError('Auxiliary XML exceeds 4 MiB.')
            (folder/'source.tif.aux.xml').write_bytes(blob)
        meta=raster.inspect(p); meta.update(id=id,name=Path(name).name)
        (folder/'metadata.json').write_text(json.dumps(meta,allow_nan=False),encoding='utf8'); return meta
    except Exception:
        shutil.rmtree(folder,ignore_errors=True); raise

@app.get('/api/health')
def health(): return {'status':'ok'}

@app.get('/api/datasets')
def datasets():
    return [json.loads(p.read_text(encoding='utf8')) for p in sorted(DATA.glob('*/metadata.json'))]

@app.post('/api/datasets',status_code=201)
def upload(file:UploadFile=File(...),aux:UploadFile|None=File(None)):
    if Path(file.filename or '').suffix.lower() not in ('.tiff','.tif'): raise HTTPException(400,'Select a .tif or .tiff file.')
    try: return save_dataset(file.file,file.filename,aux.file if aux else None)
    except Exception as e: raise HTTPException(422,str(e))

@app.get('/api/datasets/{id}')
def metadata(id:str): return get(id)[1]

@app.delete('/api/datasets/{id}')
def delete(id:str):
    p,_=get(id); shutil.rmtree(p.parent); raster.tile.cache_clear(); raster.terrain.cache_clear(); return {'deleted':id}

def timed(fn,args,media):
    start=time.perf_counter(); data=fn(*args); elapsed=(time.perf_counter()-start)*1000
    return Response(data,media_type=media,headers={'Server-Timing':f'render;dur={elapsed:.3f}','X-Render-Ms':f'{elapsed:.3f}','Cache-Control':'private, max-age=3600'})

@app.get('/api/datasets/{id}/tiles/{z}/{x}/{y}.png')
def imagery(id:str,z:int,x:int,y:int,bands:str='',stretch:str='percentile'):
    p,m=get(id)
    if not 0<=z<=24 or not 0<=x<2**z or not 0<=y<2**z: raise HTTPException(400,'Invalid XYZ coordinates')
    try: indices=tuple(map(int,bands.split(','))) if bands else tuple(m['default_bands'])
    except ValueError: raise HTTPException(400,'Invalid bands')
    if len(indices) not in (1,3) or any(i<1 or i>m['band_count'] for i in indices) or stretch not in ('native','percentile'): raise HTTPException(400,'Choose one or three valid bands and a supported stretch.')
    limits=tuple((m['bands'][i-1]['p2'],m['bands'][i-1]['p98']) for i in indices)
    return timed(raster.tile,(str(p),z,x,y,indices,stretch,limits,m['palette'] and indices==(1,)),'image/png')

@app.get('/api/datasets/{id}/terrain/{z}/{x}/{y}.bin')
def terrain(id:str,z:int,x:int,y:int,band:int=1,factor:float=Query(1,gt=0,le=1000)):
    p,m=get(id)
    if not 0<=z<=30 or not 0<=x<2**(z+1) or not 0<=y<2**z or not 1<=band<=m['band_count']: raise HTTPException(400,'Invalid terrain tile or band')
    return timed(raster.terrain,(str(p),z,x,y,band,factor),'application/octet-stream')

@app.get('/api/metrics')
def metrics():
    return {name:fn.cache_info()._asdict() for name,fn in [('imagery',raster.tile),('terrain',raster.terrain)]}

app.mount('/',StaticFiles(directory=ROOT/'web',html=True),name='web')
