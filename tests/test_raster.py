import io, math, os, tempfile
from pathlib import Path
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_bounds
from rasterio.enums import ColorInterp
from PIL import Image
from fastapi.testclient import TestClient
from app import raster, main

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(main,'DATA',tmp_path/'data');main.DATA.mkdir()
    return TestClient(main.app)

def make(path,count=3,dtype='uint8',crs='EPSG:4326',dem=False,alpha=False):
    with rasterio.open(path,'w',driver='GTiff',width=128,height=128,count=count,dtype=dtype,crs=crs,transform=from_bounds(0,0,10,10,128,128)) as ds:
        for i in range(1,count+1):
            a=np.full((128,128),i*50,dtype=dtype);a[:,64:]=i*60
            if alpha and i==count: a[:]=255;a[:,:32]=0
            ds.write(a,i)
        if alpha: ds.colorinterp=(ColorInterp.red,ColorInterp.green,ColorInterp.blue,ColorInterp.alpha)
        if dem: ds.set_band_description(1,'Elevation');ds.update_tags(1,UNITTYPE='m')
    return path

def post(client,path):
    with path.open('rb') as f: r=client.post('/api/datasets',files={'file':(path.name,f,'image/tiff')})
    assert r.status_code==201,r.text
    return r.json()

@pytest.mark.parametrize('count,dtype',[(1,'uint8'),(2,'uint16'),(4,'uint16'),(4,'uint8'),(5,'uint16'),(8,'float32')])
def test_generalization(client,tmp_path,count,dtype):
    d=post(client,make(tmp_path/'unseen.tif',count,dtype));assert d['band_count']==count
    r=client.get(f"/api/datasets/{d['id']}/tiles/4/8/7.png");assert r.status_code==200,r.text
    im=np.array(Image.open(io.BytesIO(r.content)));assert im.shape==(256,256,4);assert np.any(im[:,:,3]>0);assert np.any(im[:,:,3]==0)
    assert 'X-Render-Ms' in r.headers

def test_alpha(client,tmp_path):
    d=post(client,make(tmp_path/'alpha.tif',4,alpha=True));assert d['alpha']==4;assert d['default_bands']==[1,2,3]
    r=client.get(f"/api/datasets/{d['id']}/tiles/4/8/7.png");a=np.array(Image.open(io.BytesIO(r.content)));assert (a[:,:,3]==0).any();assert (a[:,:,3]==255).any()

def test_terrain(client,tmp_path):
    d=post(client,make(tmp_path/'dem.tif',1,'float32',dem=True));assert d['suggested_kind']=='elevation'
    r=client.get(f"/api/datasets/{d['id']}/terrain/4/16/7.bin");assert r.status_code==200,r.text
    a=np.frombuffer(r.content,dtype='<f4').reshape(33,33);assert a.max()>49;assert a.min()==0
    r2=client.get(f"/api/datasets/{d['id']}/terrain/4/17/7.bin");b=np.frombuffer(r2.content,dtype='<f4').reshape(33,33);np.testing.assert_allclose(a[:,-1],b[:,0],atol=1e-3)

def test_projected(client,tmp_path):
    path=tmp_path/'utm.tif'
    with rasterio.open(path,'w',driver='GTiff',width=64,height=64,count=1,dtype='uint16',crs='EPSG:32637',transform=from_bounds(500000,6600000,501000,6601000,64,64)) as ds:ds.write(np.ones((64,64),dtype='uint16')*700,1)
    d=post(client,path);assert 38<d['bounds'][0]<40 and 59<d['bounds'][1]<61

def test_invalid_and_delete(client,tmp_path):
    path=make(tmp_path/'missing.tif',1,crs=None)
    with path.open('rb') as f:r=client.post('/api/datasets',files={'file':('missing.tif',f)})
    assert r.status_code==422;assert 'CRS' in r.text
    d=post(client,make(tmp_path/'ok.tif'));base=f"/api/datasets/{d['id']}"
    assert client.get(base+'/tiles/4/8/7.png?bands=99').status_code==400
    assert client.get(base+'/tiles/4/8/7.png').status_code==200
    assert client.get(base+'/tiles/4/8/7.png').status_code==200
    assert client.get('/api/metrics').json()['imagery']['hits']>=1
    assert client.delete(base).status_code==200;assert client.get(base).status_code==404

def test_nodata(client,tmp_path):
    path=tmp_path/'nodata.tif'
    with rasterio.open(path,'w',driver='GTiff',width=128,height=128,count=1,dtype='uint16',crs='EPSG:4326',transform=from_bounds(0,0,10,10,128,128),nodata=65535) as ds:
        a=np.full((128,128),100,dtype='uint16');a[:,:64]=65535;ds.write(a,1)
    d=post(client,path);assert d['bands'][0]['sample_max']==100
    a=np.array(Image.open(io.BytesIO(client.get(f"/api/datasets/{d['id']}/tiles/4/8/7.png").content)))
    assert a[230,10,3]==0 and a[230,85,3]==255

def test_palette(client,tmp_path):
    path=tmp_path/'class.tif'
    with rasterio.open(path,'w',driver='GTiff',width=64,height=64,count=1,dtype='uint8',crs='EPSG:4326',transform=from_bounds(0,0,10,10,64,64)) as ds:
        ds.write(np.ones((64,64),dtype='uint8'),1);ds.write_colormap(1,{1:(10,40,200,255)})
    d=post(client,path);assert d['classification']=='palette'
    im=np.array(Image.open(io.BytesIO(client.get(f"/api/datasets/{d['id']}/tiles/4/8/7.png").content)));assert (im[230,60]==[10,40,200,255]).all()

def test_outside_and_band_selection(client,tmp_path):
    d=post(client,make(tmp_path/'arbitrary-name.tif',5,'uint16'));base=f"/api/datasets/{d['id']}"
    im=np.array(Image.open(io.BytesIO(client.get(base+'/tiles/4/0/0.png').content)));assert not im[:,:,3].any()
    assert client.get(base+'/tiles/4/8/7.png?bands=5,4,2').status_code==200
    assert client.get(base+'/tiles/4/8/7.png?bands=5').status_code==200

def test_sidecar(client,tmp_path):
    p=make(tmp_path/'sidecar.tif',1,'uint16')
    with p.open('rb') as f:r=client.post('/api/datasets',files={'file':('sidecar.tif',f),'aux':('sidecar.tif.aux.xml',b'<PAMDataset><Metadata><MDI key="DESCRIPTION">Elevation</MDI></Metadata></PAMDataset>','application/xml')})
    assert r.status_code==201,r.text
    assert (main.DATA/r.json()['id']/'source.tif.aux.xml').exists()

def test_four_channels_with_declared_alpha(client,tmp_path):
    d=post(client,make(tmp_path/'rgba.tif',4,alpha=True));base=f"/api/datasets/{d['id']}/tiles/4/8/7.png"
    a=client.get(base+'?bands=1,2,3,4');b=client.get(base+'?bands=1,2,3')
    assert a.status_code==200 and a.content==b.content

def test_four_spectral_channels_not_alpha(client,tmp_path):
    d=post(client,make(tmp_path/'spectral.tif',4,'uint16'));assert d['alpha'] is None
    base=f"/api/datasets/{d['id']}/tiles/4/8/7.png"
    assert client.get(base+'?bands=1,2,3,4').status_code==400


def test_single_float_band_with_height_units_is_suggested_as_elevation(tmp_path):
    path=make(tmp_path/'unseen.tif',1,'float32')
    with rasterio.open(path,'r+') as ds: ds.set_band_unit(1,'metre')
    metadata=raster.inspect(path)
    assert metadata['suggested_kind']=='elevation'


def test_temperature_metadata_classifies_thermal_without_filename_rule(tmp_path):
    path=make(tmp_path/'unseen.tif',1,'uint16')
    with rasterio.open(path,'r+') as ds:
        ds.set_band_description(1,'Surface temperature')
        ds.set_band_unit(1,'kelvin')
    metadata=raster.inspect(path)
    assert metadata['classification']=='thermal'
    assert metadata['suggested_kind']=='image'
