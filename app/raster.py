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
ELEVATION_COLORS=((0., '#284b8c'), (.25, '#26a6a3'), (.5, '#a6d96a'),
                  (.75, '#f7c65b'), (1., '#a64232'))

def elevation_metres(values, scale, offset, factor):
    """The same physical-value conversion for terrain, colors and legend limits."""
    return (np.asarray(values, dtype='float64') * scale + offset) * factor

def elevation_style(metadata, band, factor):
    if not 1 <= band <= metadata['band_count'] or band == metadata.get('alpha'):
        raise ValueError('Choose a valid elevation data band.')
    info=metadata['bands'][band-1]
    if info['sample_min'] is None:
        raise ValueError('The selected band has no valid elevation samples. Choose another DEM or band.')
    constant=info['sample_min']==info['sample_max']
    raw=[info['sample_min']]*2 if constant else [info['p2'],info['p98']]
    limits=elevation_metres(raw,info['scale'],info['offset'],factor)
    if not np.all(np.isfinite(limits)):
        raise ValueError('The elevation scale, offset and conversion must produce finite metre values.')
    low,high=sorted(map(float,limits))
    return dict(band=band,factor=factor,scale=info['scale'],offset=info['offset'],
                minimum=low,maximum=high,unit='m',
                range_label='Constant sampled elevation' if low==high else 'Sampled 2nd–98th percentiles; values outside the range are clamped',
                colors=[dict(position=p,color=c) for p,c in ELEVATION_COLORS])

def elevation_rgb(values, low, high):
    normalized=np.nan_to_num(np.clip((values-low)/max(high-low,1e-12),0,1))
    stops=np.array([p for p,_ in ELEVATION_COLORS])
    colors=np.array([[int(c[i:i+2],16) for i in (1,3,5)] for _,c in ELEVATION_COLORS])
    return np.stack([np.interp(normalized,stops,colors[:,i]) for i in range(3)],axis=-1).round().astype('uint8')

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
        for i in range(1,ds.count+1):
            a=ds.read(i,out_shape=(min(256,ds.height),min(256,ds.width)),masked=True,resampling=Resampling.nearest).astype('float64').compressed()
            a=a[np.isfinite(a)]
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
        complexity='advanced' if ds.count>4 or any(x not in ('uint8','int8') for x in ds.dtypes) else 'standard' if ds.count>1 else 'basic'
        return dict(width=ds.width,height=ds.height,band_count=ds.count,bands=bands,crs=str(ds.crs),bounds=list(bounds),alpha=alpha,default_bands=default,display_reason=display_reason,classification=classification,complexity=complexity,suggested_kind=suggested,compression=ds.compression.value if ds.compression else 'none',overviews=ds.overviews(1),tiled=bool(ds.profile.get("tiled")),palette=bool(palette),file_bytes=path.stat().st_size,inspect_ms=round((time.perf_counter()-start)*1000,2))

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
def tile(path,z,x,y,indices,stretch,limits,palette,elevation=None):
    with Reader(path) as source:
        try:
            # Bound the VRT itself, not just its read buffer. A coarse tile
            # over a tiny projected raster can otherwise create a virtual
            # native-resolution window requiring terabytes of scratch space.
            bounds=source.tms.xy_bounds(x,y,z)
            image=source.tile(x,y,z,indexes=indices,tilesize=TILE,
                              vrt_options=dict(transform=from_bounds(*bounds,TILE,TILE),
                                               width=TILE,height=TILE,warp_mem_limit=64),
                              resampling_method='nearest' if palette else 'bilinear',
                              reproject_method='nearest' if palette else 'bilinear')
        except TileOutsideBounds:
            image=None
        if image is None:
            rgba=np.zeros((TILE,TILE,4),dtype='uint8')
        else:
            if elevation is not None:
                low,high,factor=elevation
                i=indices[0]-1
                values=elevation_metres(image.data[0],source.dataset.scales[i],source.dataset.offsets[i],factor)
                rgb=elevation_rgb(values,low,high)
                valid=(image.mask>0) & np.isfinite(values) & ~np.ma.getmaskarray(image.array)[0]
                rgba=np.dstack((rgb,valid.astype('uint8')*255))
            elif palette:
                image=image.apply_colormap(source.dataset.colormap(indices[0]))
            elif stretch!='native' or any(source.dataset.dtypes[i-1]!='uint8' for i in indices):
                image=image.post_process(in_range=limits)
            if elevation is None:
                rgb=image.data_as_image()
                if rgb.shape[-1]==1: rgb=np.repeat(rgb,3,axis=2)
                rgba=np.dstack((rgb.astype('uint8'),image.mask.astype('uint8')))
        out=io.BytesIO()
        Image.fromarray(rgba,'RGBA').save(out,format='PNG',compress_level=3)
        return out.getvalue()

def terrain_grid(path,z,x,y,band,factor):
    # GeographicTilingScheme: 2 tiles wide and 1 high at level zero.
    nx,ny=2**(z+1),2**z
    w,s,e,n=-180+x*360/nx,90-(y+1)*180/ny,-180+(x+1)*360/nx,90-y*180/ny
    step_x=(e-w)/(HEIGHT_SIZE-1); step_y=(n-s)/(HEIGHT_SIZE-1)
    # Pixel centers coincide with grid vertices; neighboring tiles share edge samples.
    bounds=(w-step_x/2,s-step_y/2,e+step_x/2,n+step_y/2)
    with rasterio.open(path) as ds:
        a,valid=_warp_read(ds,bounds,'EPSG:4326',HEIGHT_SIZE,HEIGHT_SIZE,[band],Resampling.bilinear)
        a=elevation_metres(a[0],ds.scales[band-1],ds.offsets[band-1],factor)
        valid=valid & np.isfinite(a)
        return np.where(valid,a,0).astype('<f4'),valid


@lru_cache(maxsize=128)
def terrain(path,z,x,y,band,factor):
    # Legacy Cesium heightmaps have no mask channel. Keep this explicit fallback
    # while the bounded comparison uses validity separately and omits holes.
    heights,valid=terrain_grid(path,z,x,y,band,factor)
    return heights.tobytes()
