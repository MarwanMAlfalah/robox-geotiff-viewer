"""Generate reproducible fictional datasets. No official data required."""
from pathlib import Path
import numpy as np
import rasterio
from rasterio.transform import from_bounds
from rasterio.enums import ColorInterp, Resampling

out=Path('demo-data');out.mkdir(exist_ok=True)
n=1024;y,x=np.mgrid[-1:1:complex(0,n),-1:1:complex(0,n)]
height=(40+340*np.exp(-4*((x-.25)**2+(y+.18)**2))+80*np.sin(5*x)*np.cos(4*y)).astype('float32')
base=dict(driver='GTiff',width=n,height=n,crs='EPSG:4326',transform=from_bounds(30.24,59.92,30.32,59.98,n,n),tiled=True,compress='deflate')
with rasterio.open(out/'synthetic_dem.tif','w',count=1,dtype='float32',**base) as ds:
    ds.write(height,1);ds.set_band_description(1,'Synthetic elevation (metres)');ds.build_overviews([2,4,8],Resampling.average)
with rasterio.open(out/'synthetic_multispectral.tif','w',count=5,dtype='uint16',**base) as ds:
    for i in range(1,6):ds.write((1000+15000*(np.sin(x*i+y)+1)/2+height*10).astype('uint16'),i);ds.set_band_description(i,['Red','Green','Blue','NIR','Red edge'][i-1])
    ds.colorinterp=(ColorInterp.red,ColorInterp.green,ColorInterp.blue,ColorInterp.undefined,ColorInterp.undefined);ds.build_overviews([2,4,8],Resampling.average)
print('Synthetic files created in',out)
