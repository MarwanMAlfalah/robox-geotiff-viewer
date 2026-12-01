import hashlib, json, logging, os, re, shutil, time, uuid
from functools import lru_cache
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import raster, organizers, patches

ROOT=Path(__file__).resolve().parent.parent
DATA=Path(os.getenv('GEOSTREAM_DATA',str(ROOT/'data'))).resolve(); DATA.mkdir(parents=True,exist_ok=True)
MAX_BYTES=int(os.getenv('GEOSTREAM_MAX_BYTES',str(8*1024**3)))
app=FastAPI(title='GeoStream 3D',version='0.2.0')
logger=logging.getLogger('geostream')

def get(id):
    if not re.fullmatch(r'[a-f0-9]{32}',id): raise HTTPException(404,'Dataset not found')
    p=DATA/id
    try: return p/'source.tif',json.loads((p/'metadata.json').read_text(encoding='utf8'))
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
            meta.update(organizer=organizer,suggested_kind=organizer['suggested_kind'])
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
def imagery(id:str,z:int,x:int,y:int,bands:str='',stretch:str='percentile',style:str='image',factor:float=Query(1,gt=0,le=1000)):
    p,m=get(id)
    if not 0<=z<=24 or not 0<=x<2**z or not 0<=y<2**z: raise HTTPException(400,'Invalid XYZ coordinates')
    try: indices=tuple(map(int,bands.split(','))) if bands else tuple(m['default_bands'])
    except ValueError: raise HTTPException(400,'Invalid bands')
    if len(indices)==4 and m.get('alpha') in indices:
        indices=tuple(i for i in indices if i!=m['alpha'])
    if len(indices) not in (1,3) or any(i<1 or i>m['band_count'] for i in indices) or stretch not in ('native','percentile'): raise HTTPException(400,'Choose one or three valid bands and a supported stretch.')
    if style not in ('image','elevation'): raise HTTPException(400,'Choose image or elevation tile style.')
    elevation=None
    if style=='elevation':
        if len(indices)!=1: raise HTTPException(400,'Elevation colors require one elevation band.')
        settings=get_elevation_style(m,indices[0],factor)
        elevation=(settings['minimum'],settings['maximum'],factor)
    limits=tuple((m['bands'][i-1]['p2'],m['bands'][i-1]['p98']) for i in indices)
    return timed(raster.tile,(str(p),z,x,y,indices,stretch,limits,m['palette'] and indices==(1,),elevation),'image/png')

def get_elevation_style(metadata,band,factor):
    try: return raster.elevation_style(metadata,band,factor)
    except ValueError as error: raise HTTPException(422,str(error))

@app.get('/api/datasets/{id}/elevation-style')
def elevation_style(id:str,band:int=1,factor:float=Query(1,gt=0,le=1000)):
    return get_elevation_style(get(id)[1],band,factor)

@app.get('/api/datasets/{id}/terrain/{z}/{x}/{y}.bin')
def terrain(id:str,z:int,x:int,y:int,band:int=1,factor:float=Query(1,gt=0,le=1000)):
    p,m=get(id)
    if not 0<=z<=30 or not 0<=x<2**(z+1) or not 0<=y<2**z or not 1<=band<=m['band_count']: raise HTTPException(400,'Invalid terrain tile or band')
    try:
        return timed(raster.terrain,(str(p),z,x,y,band,factor),'application/octet-stream')
    except Exception as error:
        logger.exception('Terrain heightmap failed dataset=%s tile=%s/%s/%s band=%s factor=%s',id,z,x,y,band,factor)
        raise HTTPException(500,dict(message='Terrain heightmap could not be read. Retry or choose the bounded mesh view; check the server log for this tile.',
                                     dataset=id,tile=dict(z=z,x=x,y=y),reason=type(error).__name__)) from error


@lru_cache(maxsize=64)
def source_md5(path,size,mtime_ns):
    digest=hashlib.md5()
    with open(path,'rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()

@app.get('/api/projects')
def projects():
    """Prepared scenes resolve local datasets without querying/downloading Yandex."""
    available=datasets()
    def find(selection):
        exact=next((d for d in available if d.get('organizer',{}).get('path')==selection and (DATA/d['id']/'source.tif').is_file()),None)
        if exact: return exact
        # Legacy runtime imports are eligible only after checking official bytes.
        official={'/elevation/111.tif':(25829759,'f6f283fa5538947ebdf9d7c4cef794ff'),
                  '/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif':(41102598,'615e25c782dca53bdcc380e49273d537')}
        size,digest=official[selection]
        for dataset in available:
            if dataset.get('organizer') or dataset.get('name')!=selection.rsplit('/',1)[-1] or dataset.get('file_bytes')!=size: continue
            source=DATA/dataset['id']/'source.tif'
            try:
                stat=source.stat()
                if stat.st_size==size and source_md5(str(source),stat.st_size,stat.st_mtime_ns)==digest:return dataset
            except OSError:
                continue
        return None
    definitions=[dict(id='terrain',title='Terrain Explorer',kind='terrain',selection='/elevation/111.tif',
                      dataset_name='111.tif',description='Real elevation, source height picking, and a measured Regular / Adaptive mesh comparison.',
                      fallback_reason='111.tif is the visually verified terrain fallback. Luchanovo remains available in Organizer datasets; it is not selected without a verified valid relief patch.'),
                 dict(id='multispectral',title='Multispectral Explorer',kind='image',
                      selection='/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif',dataset_name='Sequoia_Sample_GEOTIFF_01.tif',
                      description='Independent Sequoia imagery: grayscale band 1, or manually selected false color. Its footprint does not overlap 111.tif.')]
    for project in definitions:
        dataset=find(project['selection'])
        project.update(dataset_id=dataset['id'] if dataset else None,
                       attribution='Polytech × Geoscan organizer data',
                       attribution_url='https://github.com/Poly-Geoscan-Hack/geotiff-web-template')
    return dict(projects=definitions)

@app.get('/api/datasets/{id}/terrain-patch')
def terrain_patch(id:str,band:int=1,factor:float=Query(1,gt=0,le=1000),size:int=129):
    p,m=get(id)
    if size not in (33,65,129,257): raise HTTPException(400,'Choose patch grid size 33, 65, 129 or 257.')
    style=get_elevation_style(m,band,factor)
    try:
        result=patches.read_patch(p,band,factor,size,metadata=m)
        return dict(result,style=style,dataset_id=id,dataset_name=m['name'])
    except ValueError as error: raise HTTPException(422,str(error)) from error
    except Exception as error:
        logger.exception('Terrain patch failed dataset=%s band=%s size=%s',id,band,size)
        raise HTTPException(500,'Cannot read the bounded DEM patch. Check source storage and the server log; the heightmap viewer remains available.') from error

@app.get('/api/datasets/{id}/elevation')
def source_elevation(id:str,longitude:float=Query(...,ge=-180,le=180),latitude:float=Query(...,ge=-90,le=90),band:int=1,factor:float=Query(1,gt=0,le=1000)):
    p,m=get(id)
    get_elevation_style(m,band,factor)
    try: return patches.sample_elevation(p,longitude,latitude,band,factor)
    except ValueError as error: raise HTTPException(422,str(error)) from error
    except Exception as error:
        logger.exception('Source elevation query failed dataset=%s band=%s',id,band)
        raise HTTPException(500,'Cannot sample this source elevation. Check the dataset and retry.') from error

@app.get('/api/metrics')
def metrics():
    return {name:fn.cache_info()._asdict() for name,fn in [('imagery',raster.tile),('terrain',raster.terrain)]}

app.mount('/',StaticFiles(directory=ROOT/'web',html=True),name='web')
