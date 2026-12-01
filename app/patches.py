"""One bounded, georeferenced reference grid shared by both showcase meshes.

The grid is regular in source pixel coordinates. Geographic positions are
explicit per vertex, so a projected or rotated source is never treated as a
regular longitude/latitude grid. A mask is separate from metre heights: zero
is an ordinary valid elevation.
"""
import math
import time

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window
from rasterio.warp import transform

from . import raster

MAX_WINDOW = 2048


def _validate(ds, band, factor):
    if not isinstance(band, int) or not 1 <= band <= ds.count:
        raise ValueError('Choose a valid elevation band.')
    if ds.colorinterp[band - 1].name == 'alpha':
        raise ValueError('An alpha band is not an elevation band.')
    if not ds.crs or ds.transform.is_identity:
        raise ValueError('The DEM needs a valid CRS and geotransform.')
    if not math.isfinite(factor) or factor <= 0 or factor > 1000:
        raise ValueError('Elevation conversion must be finite, positive and at most 1000.')
    if not all(map(math.isfinite, (ds.scales[band - 1], ds.offsets[band - 1]))):
        raise ValueError('The elevation scale and offset must be finite.')


def _description(ds, band):
    crs = ds.crs
    vertical = None
    # A horizontal EPSG code or metre band unit does not establish a height datum.
    try:
        wkt = crs.to_wkt()
        if 'VERT_CS[' in wkt or 'VERTCRS[' in wkt:
            vertical = wkt
    except (ValueError, AttributeError):
        pass
    tags = ds.tags()
    return dict(crs=str(crs), width=ds.width, height=ds.height,
                pixel_size=list(map(float, ds.res)),
                pixel_size_unit='degrees' if crs.is_geographic else (crs.linear_units or 'unknown'),
                unit=ds.units[band - 1] or None,
                vertical_datum=vertical,
                vertical_datum_note='Declared vertical CRS' if vertical else 'Unknown; no vertical CRS declared in the source.',
                nodata=str(ds.nodatavals[band - 1]) if ds.nodatavals[band - 1] is not None else None,
                scale=float(ds.scales[band - 1]), offset=float(ds.offsets[band - 1]),
                overviews=ds.overviews(band), tiled=bool(ds.profile.get('tiled')),
                block_shape=list(ds.block_shapes[band - 1]),
                area_or_point=tags.get('AREA_OR_POINT', 'unspecified'),
                transform=list(ds.transform)[:6])


def describe_source(path, band=1):
    with rasterio.open(path) as ds:
        _validate(ds, band, 1)
        return _description(ds, band)


def _default_window(ds, band):
    if max(ds.width, ds.height) <= 4096:
        return Window(0, 0, ds.width, ds.height)
    # Use available overviews for a small reconnaissance read, never a full DEM
    # allocation. Select one deterministic bounded patch by coverage then relief.
    sample_size = 257
    probe = ds.read(band, out_shape=(sample_size, sample_size), masked=True,
                    resampling=Resampling.nearest, out_dtype='float64')
    valid = ~np.ma.getmaskarray(probe) & np.isfinite(probe.data)
    width, height = min(MAX_WINDOW, ds.width), min(MAX_WINDOW, ds.height)
    candidates = []
    for fy in (.25, .5, .75):
        for fx in (.25, .5, .75):
            col = min(max(0, round(ds.width * fx - width / 2)), ds.width - width)
            row = min(max(0, round(ds.height * fy - height / 2)), ds.height - height)
            left = int(col / ds.width * sample_size)
            right = max(left + 1, math.ceil((col + width) / ds.width * sample_size))
            top = int(row / ds.height * sample_size)
            bottom = max(top + 1, math.ceil((row + height) / ds.height * sample_size))
            values = probe.data[top:bottom, left:right]
            mask = valid[top:bottom, left:right]
            fraction = float(mask.mean())
            relief = float(np.ptp(np.percentile(values[mask], [5, 95]))) if mask.any() else 0
            # Prefer high coverage. Among >=95% valid candidates choose relief.
            candidates.append(((fraction >= .95, relief if fraction >= .95 else fraction,
                                fraction, -abs(fx - .5) - abs(fy - .5)),
                               Window(col, row, width, height)))
    return max(candidates, key=lambda item: item[0])[1]


def _window(ds, band, source_window):
    if source_window is None:
        return _default_window(ds, band)
    if len(source_window) != 4 or any(not math.isfinite(v) or int(v) != v for v in source_window):
        raise ValueError('Patch window must contain four integer source pixel coordinates.')
    col, row, width, height = map(int, source_window)
    if min(col, row) < 0 or min(width, height) < 2 or col + width > ds.width or row + height > ds.height:
        raise ValueError('Patch window lies outside the source raster or has fewer than two pixels.')
    if max(width, height) > 4096:
        raise ValueError('Choose a source patch no larger than 4096 pixels per side.')
    return Window(col, row, width, height)


def _conservative_mask(ds, band, window, size):
    # A denser, bounded mask read catches holes between output vertices. The
    # mesh then excludes every triangle covering an invalid reference cell.
    dense_size = min(1025, max(size, (size - 1) * 4 + 1))
    mask = ds.read_masks(band, window=window, out_shape=(dense_size, dense_size),
                         resampling=Resampling.nearest) > 0
    alpha = next((i + 1 for i, color in enumerate(ds.colorinterp) if color.name == 'alpha'), None)
    if alpha is not None:
        mask &= ds.read(alpha, window=window, out_shape=(dense_size, dense_size),
                        resampling=Resampling.nearest) > 0
    result = np.ones((size, size), dtype=bool)
    for row in range(size):
        top = math.floor(row * dense_size / size)
        bottom = min(dense_size, math.ceil((row + 1) * dense_size / size))
        for col in range(size):
            left = math.floor(col * dense_size / size)
            right = min(dense_size, math.ceil((col + 1) * dense_size / size))
            result[row, col] = bool(mask[top:bottom, left:right].all())
    return result


def read_patch(path, band=1, factor=1., size=129, source_window=None, metadata=None):
    """Read one overview-aware window and return finite JSON-ready arrays.

    Pixel centres of the resampled source window are mesh vertices. Both meshes
    consume the exact same heights, positions and mask from this response.
    """
    start = time.perf_counter()
    if size not in (33, 65, 129, 257):
        raise ValueError('Reference grid size must be 33, 65, 129 or 257.')
    with rasterio.open(path) as ds:
        _validate(ds, band, factor)
        window = _window(ds, band, source_window)
        values = ds.read(band, window=window, out_shape=(size, size), masked=True,
                         resampling=Resampling.bilinear, out_dtype='float64')
        heights = raster.elevation_metres(values.data, ds.scales[band - 1],
                                          ds.offsets[band - 1], factor)
        valid = (~np.ma.getmaskarray(values) & np.isfinite(heights)
                 & _conservative_mask(ds, band, window, size))
        if not valid.any():
            raise ValueError('This DEM patch contains no valid elevation samples. Choose another DEM or patch.')
        col = window.col_off + (np.arange(size) + .5) * window.width / size
        row = window.row_off + (np.arange(size) + .5) * window.height / size
        cols, rows = np.meshgrid(col, row)
        xs = ds.transform.a * cols + ds.transform.b * rows + ds.transform.c
        ys = ds.transform.d * cols + ds.transform.e * rows + ds.transform.f
        lng, lat = transform(ds.crs, 'EPSG:4326', xs.ravel().tolist(), ys.ravel().tolist())
        if not np.isfinite(lng).all() or not np.isfinite(lat).all():
            raise ValueError('The patch does not transform to finite geographic coordinates.')
        source = _description(ds, band)
        if metadata is None:
            samples = heights[valid]
            low, high = map(float, np.percentile(samples, [2, 98]))
            style = dict(band=band, factor=factor, scale=source['scale'], offset=source['offset'],
                         minimum=low, maximum=high, unit='m',
                         range_label='Constant sampled elevation' if low == high else
                         'Patch sampled 2nd–98th percentiles; values outside the range are clamped',
                         colors=[dict(position=p, color=c) for p, c in raster.ELEVATION_COLORS])
        else:
            style = raster.elevation_style(metadata, band, factor)
        return dict(size=size, band=band, factor=factor,
                    heights=np.where(valid, heights, 0).ravel().tolist(),
                    mask=valid.astype('uint8').ravel().tolist(),
                    longitudes=lng, latitudes=lat,
                    bounds=[min(lng), min(lat), max(lng), max(lat)],
                    grid_crs='source pixel grid; geographic positions supplied per vertex',
                    source_window=list(map(int, (window.col_off, window.row_off, window.width, window.height))),
                    valid_count=int(valid.sum()), sample_count=size * size,
                    mask_note='Conservative mask sampled at up to 1025 × 1025; sub-sample holes may be unresolved.',
                    style=style, source=source,
                    read_ms=round((time.perf_counter() - start) * 1000, 3))


def sample_elevation(path, longitude, latitude, band=1, factor=1.):
    """Nearest original source-pixel sample, independent of displayed meshes."""
    if not (math.isfinite(longitude) and math.isfinite(latitude)
            and -180 <= longitude <= 180 and -90 <= latitude <= 90):
        raise ValueError('Choose finite longitude/latitude coordinates on the globe.')
    result = dict(valid=False, value_m=None, raw=None, longitude=longitude,
                  latitude=latitude, band=band, factor=factor, unit='m')
    with rasterio.open(path) as ds:
        _validate(ds, band, factor)
        xs, ys = transform('EPSG:4326', ds.crs, [longitude], [latitude])
        if not math.isfinite(xs[0]) or not math.isfinite(ys[0]):
            return result
        row, col = ds.index(xs[0], ys[0])
        if not (0 <= row < ds.height and 0 <= col < ds.width):
            return result
        raw = ds.read(band, window=Window(col, row, 1, 1), masked=True, out_dtype='float64')
        if np.ma.getmaskarray(raw)[0, 0] or not np.isfinite(raw.data[0, 0]):
            return result
        alpha = next((i + 1 for i, color in enumerate(ds.colorinterp) if color.name == 'alpha'), None)
        if alpha is not None and ds.read(alpha, window=Window(col, row, 1, 1))[0, 0] <= 0:
            return result
        value = float(raster.elevation_metres(raw.data[0, 0], ds.scales[band - 1],
                                              ds.offsets[band - 1], factor))
        if not math.isfinite(value):
            return result
        return dict(result, valid=True, value_m=value, raw=float(raw.data[0, 0]),
                    source_row=int(row), source_col=int(col), sampling='Nearest source pixel')
