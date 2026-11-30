import json, os, re, shutil, time, uuid
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import raster, organizers

ROOT=Path(__file__).resolve().parent.parent
DATA=Path(os.getenv('GEOSTREAM_DATA',str(ROOT/'data'))).resolve(); DATA.mkdir(parents=True,exist_ok=True)
MAX_BYTES=int(os.getenv('GEOSTREAM_MAX_BYTES',str(8*1024**3)))
app=FastAPI(title='GeoStream 3D',version='0.1.0')

def get(id):
    if not re.fullmatch(r'[a-f0-9]{32}',id): raise HTTPException(404,'Dataset not found')
    p=DATA/id
    try:
        source=p/'source.tif'
        meta=json.loads((p/'metadata.json').read_text(encoding='utf8'))
        if meta.get('inspection_version')!=raster.INSPECTION_VERSION:
            refreshed=raster.inspect(source)
            refreshed.update(id=id,name=meta['name'])
            if 'organizer' in meta:
                refreshed['organizer']=meta['organizer']
                if refreshed['rendering_policy']['sample_has_data']:
                    refreshed['suggested_kind']=meta['organizer']['suggested_kind']
            write_metadata(p,refreshed)
            meta=refreshed
        return source,meta
    except FileNotFoundError: raise HTTPException(404,'Dataset not found')

def write_metadata(folder, meta):
    temporary=folder/'metadata.json.tmp'
    temporary.write_text(json.dumps(meta,allow_nan=False),encoding='utf8')
    temporary.replace(folder/'metadata.json')


def write_sidecar(folder, sidecar):
    temporary=folder/'source.tif.aux.xml.tmp'
    try:
        total=0
        with temporary.open('wb') as f:
            while chunk:=sidecar.read(64*1024):
                total+=len(chunk)
                if total>4*1024*1024: raise ValueError('Auxiliary XML exceeds 4 MiB.')
                f.write(chunk)
        temporary.replace(folder/'source.tif.aux.xml')
    finally:
        temporary.unlink(missing_ok=True)


def save_dataset(source, name, sidecar=None, *, before_inspect=lambda: None, organizer=None):
    id=uuid.uuid4().hex; folder=DATA/id; folder.mkdir(); p=folder/'source.tif'
    try:
        total=0
        with p.open('wb') as f:
            while chunk:=source.read(1024*1024):
                total+=len(chunk)
                if total>MAX_BYTES: raise ValueError('File exceeds configured size limit.')
                f.write(chunk)
        if sidecar: write_sidecar(folder, sidecar)
        before_inspect()
        meta=raster.inspect(p); meta.update(id=id,name=Path(name).name)
        if organizer:
            meta.update(organizer=organizer)
            if meta['rendering_policy']['sample_has_data']:
                meta['suggested_kind']=organizer['suggested_kind']
        write_metadata(folder,meta)
        return meta
    except Exception:
        shutil.rmtree(folder,ignore_errors=True); raise

@app.get('/api/health')
def health(): return {'status':'ok'}

class OrganizerSelection(BaseModel):
    selection: str = Field(min_length=1, max_length=2048)


@app.get('/api/organizer/catalog')
def organizer_catalog():
    try: return {'entries':organizers.catalog()}
    except Exception as error: raise HTTPException(502,organizers.error_message(error))


@app.post('/api/organizer/imports',status_code=202)
def organizer_import(body:OrganizerSelection):
    try: return organizers.start_import(body.selection)
    except ValueError as error: raise HTTPException(400,str(error))
    except Exception as error: raise HTTPException(502,organizers.error_message(error))


@app.get('/api/organizer/imports/{id}')
def organizer_status(id:str):
    job=organizers.import_status(id)
    if not job: raise HTTPException(404,'Import job not found. Reload the library and retry after a server restart.')
    return job


@app.get('/api/datasets')
def datasets():
    return [get(p.parent.name)[1] for p in sorted(DATA.glob('*/metadata.json'))]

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
def imagery(id:str,z:int,x:int,y:int,bands:str='',stretch:str='percentile',engine:str='rasterio'):
    p,m=get(id)
    if not 0<=z<=24 or not 0<=x<2**z or not 0<=y<2**z: raise HTTPException(400,'Invalid XYZ coordinates')
    try: indices=tuple(map(int,bands.split(','))) if bands else tuple(m['default_bands'])
    except ValueError: raise HTTPException(400,'Invalid bands')
    if len(indices)==4 and m.get('alpha') in indices:
        indices=tuple(i for i in indices if i!=m['alpha'])
    if len(indices) not in (1,3) or any(i<1 or i>m['band_count'] for i in indices) or stretch not in ('native','percentile'): raise HTTPException(400,'Choose one or three valid bands and a supported stretch.')
    if engine not in ('rasterio','rio-tiler'): raise HTTPException(400,'Choose rasterio or rio-tiler imagery engine.')
    limits=tuple((m['bands'][i-1]['p2'],m['bands'][i-1]['p98']) for i in indices)
    return timed(raster.tile,(str(p),z,x,y,indices,stretch,limits,m['palette'] and indices==(1,),engine),'image/png')

@app.get('/api/datasets/{id}/terrain/{z}/{x}/{y}.bin')
def terrain(id:str,z:int,x:int,y:int,band:int=1,factor:float=Query(1,gt=0,le=1000)):
    p,m=get(id)
    if not 0<=z<=30 or not 0<=x<2**(z+1) or not 0<=y<2**z or not 1<=band<=m['band_count']: raise HTTPException(400,'Invalid terrain tile or band')
    return timed(raster.terrain,(str(p),z,x,y,band,factor),'application/octet-stream')

@app.get('/api/metrics')
def metrics():
    return {name:fn.cache_info()._asdict() for name,fn in [('imagery',raster.tile),('terrain',raster.terrain)]}

app.mount('/',StaticFiles(directory=ROOT/'web',html=True),name='web')
