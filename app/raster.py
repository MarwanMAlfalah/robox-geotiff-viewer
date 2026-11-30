"""Raster inspection and bounded-memory rendering; no filename-specific rules."""
import io, math, time
from functools import lru_cache
from pathlib import Path
import numpy as np
import rasterio
from rasterio.enums import Resampling, ColorInterp
from rasterio.warp import transform_bounds
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT
from PIL import Image
from rio_tiler.io import Reader
from rio_tiler.errors import TileOutsideBounds

TILE=256
HEIGHT_SIZE=33
WORLD=20037508.342789244
INSPECTION_VERSION=2


def rendering_policy(*, rgb, palette, data_bands, thermal, height_semantics,
                     height_unit, sample_has_data):
    if not sample_has_data:
        return {'strategy':'inspect', 'confidence':'low', 'sample_has_data':False,
                'reason':'No valid pixels in the reduced inspection sample; verify coverage and NoData before rendering.'}
    if palette:
        return {'strategy':'palette', 'confidence':'high', 'sample_has_data':True,
                'reason':'The GeoTIFF declares a color table.'}
    if rgb:
        return {'strategy':'rgb', 'confidence':'high', 'sample_has_data':True,
                'reason':'The GeoTIFF declares red, green and blue color roles.'}
    if len(data_bands)==1 and thermal:
        return {'strategy':'thermal', 'confidence':'medium', 'sample_has_data':True,
                'reason':'Temperature or radiance metadata suggests a thermal display; verify the physical units.'}
    if len(data_bands)==1 and (height_semantics or height_unit):
        return {'strategy':'elevation', 'confidence':'medium' if height_unit and not height_semantics else 'high',
                'sample_has_data':True, 'reason':'Height description or length units suggest elevation; verify vertical datum and scale.'}
    if len(data_bands)>1:
        return {'strategy':'single-band preview', 'confidence':'low', 'sample_has_data':True,
                'reason':'Spectral meanings are undeclared; use a neutral band until a composite is chosen.'}
    return {'strategy':'grayscale', 'confidence':'low', 'sample_has_data':True,
            'reason':'One band has no declared physical meaning; elevation cannot be inferred.'}

def inspect(path: Path):
    start=time.perf_counter()
    with rasterio.open(path) as ds:
        if ds.driver != 'GTiff': raise ValueError('Only GeoTIFF datasets are supported.')
        if not ds.crs: raise ValueError('Missing CRS: assign the correct coordinate system before importing.')
        if ds.transform.is_identity: raise ValueError('Missing georeferencing: assign a valid geotransform before importing.')
        if ds.count > 64: raise ValueError('This prototype supports up to 64 bands.')
        bounds=transform_bounds(ds.crs,'EPSG:4326',*ds.bounds,densify_pts=21)
        if not all(map(math.isfinite,bounds)): raise ValueError('Invalid geographic bounds.')
        colors=[c.name for c in ds.colorinterp]
        alpha=next((i+1 for i,c in enumerate(colors) if c=='alpha'),None)
        data=[i for i in range(1,ds.count+1) if i!=alpha]
        if not data: raise ValueError('Dataset contains only an alpha channel.')
        rgb=[colors.index(c)+1 for c in ('red','green','blue')] if all(c in colors for c in ('red','green','blue')) else None
        tags=ds.tags(); descriptions=[d or '' for d in ds.descriptions]
        semantic=' '.join(descriptions+[str(tags.get(k,'')) for k in ('DESCRIPTION','TIFFTAG_IMAGEDESCRIPTION','AREA_OR_POINT')]).lower()
        units=[(ds.units[i-1] or '').lower() for i in data]
        thermal=any(s in semantic for s in ('thermal','temperature','radiance')) or any(u in ('kelvin','celsius','fahrenheit') for u in units)
        height_semantics=any(s in semantic for s in ('elevation','height above','digital elevation','digital surface','terrain','dtm','dsm'))
        height_unit=len(data)==1 and units[0] in ('metre','meter','metres','meters','m','foot','feet','ft')
        suggested='elevation' if len(data)==1 and (height_semantics or height_unit) and not thermal else 'image'
        bands=[]
        sample_has_data=False
        sample_shape=(min(256,ds.height),min(256,ds.width))
        samples=ds.read(out_shape=(ds.count,*sample_shape),masked=False,resampling=Resampling.nearest)
        coverage=(samples[alpha-1]>0 if alpha else
                  ds.dataset_mask(out_shape=sample_shape,resampling=Resampling.nearest)>0)
        for i in range(1,ds.count+1):
            sample=samples[i-1]
            valid=np.isfinite(sample)
            if i!=alpha: valid &= coverage
            nd=ds.nodatavals[i-1]
            if nd is not None: valid &= sample!=nd
            a=sample[valid].astype('float64')
            if i in data and a.size: sample_has_data=True
            p2,p98=map(float,np.percentile(a,[2,98])) if a.size else (0.,1.)
            if p2==p98: p98=p2+1
            bands.append({'index':i,'dtype':ds.dtypes[i-1],'color':colors[i-1],'description':descriptions[i-1],'p2':p2,'p98':p98,'sample_min':float(a.min()) if a.size else None,'sample_max':float(a.max()) if a.size else None,'unit':ds.units[i-1] or None,'nodata':str(ds.nodatavals[i-1]) if ds.nodatavals[i-1] is not None else None,'scale':float(ds.scales[i-1]),'offset':float(ds.offsets[i-1])})
        palette=None
        if colors[0]=='palette':
            try: palette=ds.colormap(1)
            except ValueError: pass
        # Undeclared multispectral bands are not necessarily visible RGB.
        # Show a neutral single-band preview until the user chooses a composite.
        default=rgb or [data[0]]
        display_reason='Declared red, green and blue color roles' if rgb else f'Grayscale band {data[0]}; no RGB color roles declared. Choose three bands for a false-color composite.'
        classification='multiband' if len(data)>3 or (len(data)==3 and rgb is None) else 'RGB' if rgb else 'grayscale' if len(data)==1 else 'two-band'
        if palette: classification='palette'
        elif len(data)==1 and thermal: classification='thermal'
        policy=rendering_policy(rgb=rgb,palette=bool(palette),data_bands=data,
                                thermal=thermal,height_semantics=height_semantics,
                                height_unit=height_unit,sample_has_data=sample_has_data)
        if not sample_has_data: suggested='image'
        complexity='advanced' if ds.count>4 or any(x not in ('uint8','int8') for x in ds.dtypes) else 'standard' if ds.count>1 else 'basic'
        return dict(inspection_version=INSPECTION_VERSION,width=ds.width,height=ds.height,band_count=ds.count,bands=bands,crs=str(ds.crs),bounds=list(bounds),alpha=alpha,default_bands=default,display_reason=display_reason,classification=classification,complexity=complexity,suggested_kind=suggested,rendering_policy=policy,compression=ds.compression.value if ds.compression else 'none',overviews=ds.overviews(1),tiled=bool(ds.profile.get("tiled")),palette=bool(palette),file_bytes=path.stat().st_size,inspect_ms=round((time.perf_counter()-start)*1000,2))

def _warp_read(ds, bounds, crs, width, height, indexes, method):
    # GDAL performs reprojection, resampling and windowed reads. Add alpha for coverage outside the source.
    existing=next((i+1 for i,c in enumerate(ds.colorinterp) if c==ColorInterp.alpha),None)
    opts=dict(crs=crs,transform=from_bounds(*bounds,width,height),width=width,height=height,resampling=method,warp_mem_limit=64)
    with WarpedVRT(ds,add_alpha=existing is None,**opts) as vrt:
        arr=vrt.read(indexes,masked=True,out_dtype='float32')
        coverage=vrt.read(existing or ds.count+1)>0
        mask=np.ma.getmaskarray(arr)
        valid=coverage & ~np.any(mask,axis=0) & np.all(np.isfinite(arr.data),axis=0)
        if existing:
            valid &= vrt.read(existing)>0
        return arr.data,valid

@lru_cache(maxsize=256)
def tile(path,z,x,y,indices,stretch,limits,palette,engine='rasterio'):
    if engine=='rasterio':
        return _rasterio_tile(path,z,x,y,indices,stretch,limits,palette)
    if engine=='rio-tiler':
        return _rio_tile(path,z,x,y,indices,stretch,limits,palette)
    raise ValueError('Unknown imagery engine.')


def _rasterio_tile(path,z,x,y,indices,stretch,limits,palette):
    step=2*WORLD/(2**z)
    bounds=(-WORLD+x*step,WORLD-(y+1)*step,-WORLD+(x+1)*step,WORLD-y*step)
    with rasterio.open(path) as ds:
        data,valid=_warp_read(ds,bounds,'EPSG:3857',TILE,TILE,list(indices),
                              Resampling.nearest if palette else Resampling.bilinear)
        if palette:
            cmap=ds.colormap(indices[0]); rgb=np.zeros((TILE,TILE,3),dtype='uint8')
            for value,color in cmap.items(): rgb[data[0]==value]=color[:3]
        else:
            layers=[]
            for k,i in enumerate(indices):
                lo,hi=(0,255) if stretch=='native' and ds.dtypes[i-1]=='uint8' else limits[k]
                layers.append((np.nan_to_num(np.clip((data[k]-lo)/max(hi-lo,1e-12),0,1))*255).astype('uint8'))
            if len(layers)==1: layers*=3
            rgb=np.stack(layers,axis=-1)
        rgba=np.dstack((rgb,valid.astype('uint8')*255))
        out=io.BytesIO(); Image.fromarray(rgba,'RGBA').save(out,format='PNG',compress_level=3)
        return out.getvalue()


def _rio_tile(path,z,x,y,indices,stretch,limits,palette):
    with Reader(path) as source:
        try:
            image=source.tile(x,y,z,indexes=indices,tilesize=TILE,
                              resampling_method='nearest' if palette else 'bilinear',
                              reproject_method='nearest' if palette else 'bilinear')
        except TileOutsideBounds:
            image=None
        if image is None:
            rgba=np.zeros((TILE,TILE,4),dtype='uint8')
        else:
            if palette:
                image=image.apply_colormap(source.dataset.colormap(indices[0]))
            elif stretch!='native' or any(source.dataset.dtypes[i-1]!='uint8' for i in indices):
                image=image.post_process(in_range=limits)
            rgb=image.data_as_image()
            if rgb.shape[-1]==1: rgb=np.repeat(rgb,3,axis=2)
            rgba=np.dstack((rgb.astype('uint8'),image.mask.astype('uint8')))
        out=io.BytesIO()
        Image.fromarray(rgba,'RGBA').save(out,format='PNG',compress_level=3)
        return out.getvalue()

@lru_cache(maxsize=128)
def terrain(path,z,x,y,band,factor):
    # GeographicTilingScheme: 2 tiles wide and 1 high at level zero.
    nx,ny=2**(z+1),2**z
    w,s,e,n=-180+x*360/nx,90-(y+1)*180/ny,-180+(x+1)*360/nx,90-y*180/ny
    step_x=(e-w)/(HEIGHT_SIZE-1); step_y=(n-s)/(HEIGHT_SIZE-1)
    # Pixel centers coincide with grid vertices; neighboring tiles share edge samples.
    bounds=(w-step_x/2,s-step_y/2,e+step_x/2,n+step_y/2)
    with rasterio.open(path) as ds:
        a,valid=_warp_read(ds,bounds,'EPSG:4326',HEIGHT_SIZE,HEIGHT_SIZE,[band],Resampling.bilinear)
        a=(a[0]*ds.scales[band-1]+ds.offsets[band-1])*factor
        a=np.where(valid & np.isfinite(a),a,0).astype('<f4')
        return a.tobytes()
