"""Physical-value and mask contracts for the shared terrain/color pipeline."""
import io

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from rasterio.transform import from_bounds

from app import main, raster


@pytest.fixture
def elevation(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'DATA', tmp_path/'data')
    main.DATA.mkdir()
    path=tmp_path/'scaled-dem.tif'
    with rasterio.open(path,'w',driver='GTiff',width=128,height=128,count=2,
                       dtype='float32',crs='EPSG:4326',
                       transform=from_bounds(0,0,10,10,128,128),nodata=-9999) as ds:
        ds.write(np.full((128,128),900,dtype='float32'),1)
        values=np.full((128,128),100,dtype='float32')
        values[:,64:]=200;values[:,:32]=-9999
        ds.write(values,2)
        ds.scales=(1,2);ds.offsets=(0,10)
    with path.open('rb') as stream:
        meta=main.save_dataset(stream,path.name)
    raster.tile.cache_clear();raster.terrain.cache_clear()
    with TestClient(main.app) as client:
        yield client,meta


def rgba(response):
    assert response.status_code==200,response.text
    return np.array(Image.open(io.BytesIO(response.content)))


def test_selected_band_conversion_and_exact_legend_colors(elevation):
    client,meta=elevation;base=f"/api/datasets/{meta['id']}"
    style=client.get(base+'/elevation-style?band=2&factor=0.5').json()
    # (raw * 2 + 10) * 0.5: the selected band's colors are 105..205 m.
    assert (style['minimum'],style['maximum'])==(105,205)
    assert style['unit']=='m' and '2nd–98th' in style['range_label']
    image=rgba(client.get(base+'/tiles/4/8/7.png?style=elevation&bands=2&factor=0.5'))
    assert (image[230,15,3]==0)  # Source NoData, inside the raster footprint.
    assert tuple(image[230,50,:3])==(40,75,140)  # Low legend color.
    assert tuple(image[230,90,:3])==(166,66,50)  # High legend color.
    assert image[230,50,3]==255
    # Same scale/offset/factor used by the actual terrain provider endpoint.
    heights=np.frombuffer(client.get(base+'/terrain/4/16/7.bin?band=2&factor=0.5').content,dtype='<f4')
    assert np.isclose(heights,105).any() and np.isclose(heights,205).any()
    assert np.isclose(heights,0).any()
    # Conversion is part of the tile cache key; it must not reuse the wrong colors.
    rgba(client.get(base+'/tiles/4/8/7.png?style=elevation&bands=2&factor=1'))
    unscaled=client.get(base+'/elevation-style?band=2&factor=1').json()
    assert (unscaled['minimum'],unscaled['maximum'])==(210,410)
    rgba(client.get(base+'/tiles/4/8/7.png?bands=2'))  # Ordinary imagery remains available.
    outside=rgba(client.get(base+'/tiles/4/0/0.png?style=elevation&bands=2'))
    assert not outside[:,:,3].any()


def test_negative_scale_legend_and_colors(elevation):
    client,meta=elevation
    source=main.DATA/meta['id']/'source.tif'
    with rasterio.open(source,'r+') as ds: ds.scales=(1,-2)
    meta['bands'][1]['scale']=-2;main.write_metadata(source.parent,meta)
    base=f"/api/datasets/{meta['id']}"
    style=client.get(base+'/elevation-style?band=2&factor=0.5').json()
    assert (style['minimum'],style['maximum'])==(-195,-95)
    image=rgba(client.get(base+'/tiles/4/8/7.png?style=elevation&bands=2&factor=0.5'))
    assert tuple(image[230,50,:3])==(166,66,50)
    assert tuple(image[230,90,:3])==(40,75,140)


def test_invalid_colors_and_constant_range(elevation):
    client,meta=elevation;base=f"/api/datasets/{meta['id']}"
    for query in ['bands=1,2,1','bands=99','bands=0']:
        assert client.get(base+'/tiles/4/8/7.png?style=elevation&'+query).status_code==400
    assert client.get(base+'/tiles/4/8/7.png?style=unknown').status_code==400
    for factor in ['0','-1','nan','inf']:
        assert client.get(base+'/elevation-style?factor='+factor).status_code==422
    assert client.get(base+'/elevation-style?band=3').status_code==422
    constant=client.get(base+'/elevation-style?band=1').json()
    assert constant['minimum']==constant['maximum']==900
    assert constant['range_label']=='Constant sampled elevation'
    meta['bands'][0]['sample_min']=None;main.write_metadata(main.DATA/meta['id'],meta)
    assert client.get(base+'/elevation-style?band=1').status_code==422


def test_coarse_projected_tiles_bound_the_virtual_grid(tmp_path,monkeypatch):
    """The Codespaces failure was a 70 TB virtual read, despite a 256px output."""
    monkeypatch.setattr(main,'DATA',tmp_path/'data');main.DATA.mkdir()
    path=tmp_path/'small-utm.tif'
    with rasterio.open(path,'w',driver='GTiff',width=128,height=128,count=4,
                       dtype='uint16',crs='EPSG:32612',nodata=0,
                       transform=from_bounds(407600,3660000,407720,3660120,128,128)) as ds:
        for band in range(1,5): ds.write(np.full((128,128),band*100,dtype='uint16'),band)
    with path.open('rb') as stream: meta=main.save_dataset(stream,path.name)
    original_tile=raster.Reader.tile
    grids=[]
    def checked_tile(self,*args,**kwargs):
        grid=kwargs.get('vrt_options',{})
        # Fail before an unsafe read, including when GDAL versions differ.
        assert grid['width']==grid['height']==256
        assert grid['warp_mem_limit']==64
        grids.append(grid)
        return original_tile(self,*args,**kwargs)
    monkeypatch.setattr(raster.Reader,'tile',checked_tile)
    w,s,e,n=meta['bounds'];lon=(w+e)/2;lat=(s+n)/2
    raster.tile.cache_clear()
    with TestClient(main.app) as client:
        for zoom in (0,2,5,6,18):
            x=int((lon+180)/360*2**zoom)
            y=int((1-np.arcsinh(np.tan(np.radians(lat)))/np.pi)/2*2**zoom)
            for query in ('bands=1&stretch=percentile','style=elevation&bands=2'):
                image=rgba(client.get(f"/api/datasets/{meta['id']}/tiles/{zoom}/{x}/{y}.png?{query}"))
                assert image.shape==(256,256,4)
                if zoom==18: assert image[:,:,3].any()
    assert len(grids)==10
