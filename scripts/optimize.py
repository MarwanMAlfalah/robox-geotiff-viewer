"""Optional one-time conversion of a slow untiled TIFF to a tiled COG (lossless DEFLATE)."""
import argparse
from pathlib import Path
from rasterio.shutil import copy
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('destination',type=Path);a=p.parse_args()
if a.destination.exists() or a.source.resolve()==a.destination.resolve():p.error('Choose a new destination; originals are preserved.')
copy(a.source,a.destination,driver='COG',compress='DEFLATE',blocksize=512,overview_resampling='NEAREST',BIGTIFF='IF_SAFER')
print(a.destination)
