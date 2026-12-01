import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform

from app import patches, raster


def write_dem(tmp_path, values, *, crs='EPSG:32612', transform_=None, nodata=-9999,
              scale=1, offset=0):
    path = tmp_path / 'dem.tif'
    with rasterio.open(path, 'w', driver='GTiff', width=values.shape[1], height=values.shape[0],
                       count=1, dtype='float32', nodata=nodata, crs=crs,
                       transform=transform_ or from_origin(400000, 3660000, 2, 2)) as ds:
        ds.write(values.astype('float32'), 1)
        ds.scales = (scale,)
        ds.offsets = (offset,)
        ds.set_band_unit(1, 'metre')
    return path


def test_patch_preserves_source_positions_masks_zero_and_physical_conversion(tmp_path):
    values = np.zeros((33, 33), dtype='float32')
    values[10:18, 12:20] = -9999
    values[20:, :] = 10
    path = write_dem(tmp_path, values, scale=2, offset=-5)
    metadata = raster.inspect(path)
    patch = patches.read_patch(path, 1, 3, 33, metadata=metadata)
    mask = np.array(patch['mask']).reshape(33, 33)
    heights = np.array(patch['heights']).reshape(33, 33)
    assert mask[0, 0] == 1
    assert heights[0, 0] == -15  # Valid raw zero was converted, never treated as NoData.
    assert heights[25, 0] == 45
    assert not mask[12:16, 14:18].any()
    assert not heights[mask == 0].any()
    lng, lat = transform('EPSG:32612', 'EPSG:4326', [400001], [3659999])
    assert patch['longitudes'][0] == pytest.approx(lng[0])
    assert patch['latitudes'][0] == pytest.approx(lat[0])
    assert patch['source_window'] == [0, 0, 33, 33]
    assert patch['source']['pixel_size'] == [2, 2]
    assert patch['source']['pixel_size_unit'] == 'metre'
    assert patch['source']['vertical_datum'] is None
    assert patch['style'] == raster.elevation_style(metadata, 1, 3)
    assert patch['valid_count'] == int(mask.sum())
    json.dumps(patch, allow_nan=False)


def test_source_click_is_nearest_original_pixel_with_no_data_outside(tmp_path):
    values = np.zeros((33, 33), dtype='float32')
    values[8, 9] = -9999
    values[10, 11] = 12
    path = write_dem(tmp_path, values, crs='EPSG:4326',
                     transform_=from_origin(80, 50, .001, .001), scale=-2, offset=5)
    valid_zero = patches.sample_elevation(path, 80.0005, 49.9995, 1, 3)
    assert valid_zero['valid']
    assert valid_zero['raw'] == 0
    assert valid_zero['value_m'] == 15
    assert valid_zero['source_row'] == 0 and valid_zero['source_col'] == 0
    measured = patches.sample_elevation(path, 80.0115, 49.9895, 1, 3)
    assert measured['raw'] == 12
    assert measured['value_m'] == -57
    nodata = patches.sample_elevation(path, 80.0095, 49.9915, 1, 3)
    assert not nodata['valid'] and nodata['value_m'] is None and nodata['raw'] is None
    outside = patches.sample_elevation(path, 80.04, 49.99)
    assert not outside['valid'] and outside['value_m'] is None
    json.dumps(outside, allow_nan=False)


def test_patch_rejects_invalid_requests_and_all_nodata(tmp_path):
    path = write_dem(tmp_path, np.full((33, 33), -9999, dtype='float32'))
    with pytest.raises(ValueError, match='no valid'):
        patches.read_patch(path)
    for band in (0, 2):
        with pytest.raises(ValueError, match='valid elevation band'):
            patches.read_patch(path, band)
    for factor in (0, -1, float('nan'), float('inf'), 1001):
        with pytest.raises(ValueError, match='conversion'):
            patches.read_patch(path, factor=factor)
    with pytest.raises(ValueError, match='grid size'):
        patches.read_patch(path, size=128)
    with pytest.raises(ValueError, match='outside'):
        patches.read_patch(path, source_window=(0, 0, 100, 100))
    with pytest.raises(ValueError, match='integer'):
        patches.read_patch(path, source_window=(0, .5, 10, 10))
    with pytest.raises(ValueError, match='longitude'):
        patches.sample_elevation(path, float('nan'), 1)


def test_explicit_window_uses_bounded_source_grid_and_detects_hole(tmp_path):
    values = np.arange(257 * 257, dtype='float32').reshape(257, 257)
    values[90:120, 90:120] = -9999
    path = write_dem(tmp_path, values)
    patch = patches.read_patch(path, size=65, source_window=(64, 64, 129, 129))
    assert patch['source_window'] == [64, 64, 129, 129]
    assert patch['valid_count'] < 65 * 65
    assert patch['valid_count'] > 0
    assert len(patch['heights']) == len(patch['mask']) == 65 * 65
    with rasterio.open(path) as ds:
        x, y = ds.transform * (64 + .5 * 129 / 65, 64 + .5 * 129 / 65)
    lng, lat = transform('EPSG:32612', 'EPSG:4326', [x], [y])
    assert patch['longitudes'][0] == pytest.approx(lng[0])
    assert patch['latitudes'][0] == pytest.approx(lat[0])


def test_projected_source_click_and_nonfinite_data(tmp_path):
    values = np.ones((33, 33), dtype='float32')
    values[2, 2] = np.inf
    path = write_dem(tmp_path, values, scale=2, offset=3)
    lng, lat = transform('EPSG:32612', 'EPSG:4326', [400001, 400005], [3659999, 3659995])
    point = patches.sample_elevation(path, lng[0], lat[0], 1, 2)
    assert point['valid'] and point['value_m'] == 10
    assert not patches.sample_elevation(path, lng[1], lat[1])['valid']
    patch = patches.read_patch(path, size=33)
    assert patch['mask'][2 * 33 + 2] == 0
    json.dumps(patch, allow_nan=False)
