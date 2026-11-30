"""Measure both imagery engines on the same occupied XYZ tile and parameters."""
import argparse
import io
import json
import math
import statistics
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import transform

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import raster


def occupied_tile(path, zoom):
    with rasterio.open(path) as source:
        mask = source.dataset_mask(out_shape=(128, 128), resampling=Resampling.nearest)
        valid = np.argwhere(mask > 0)
        if not len(valid):
            return None
        row, col = valid[len(valid) // 2]
        px = (col + 0.5) * source.width / 128
        py = (row + 0.5) * source.height / 128
        east, north = source.transform * (px, py)
        lon, lat = transform(source.crs, 'EPSG:4326', [east], [north])
    scale = 2 ** zoom
    x = max(0, min(scale - 1, int((lon[0] + 180) / 360 * scale)))
    latitude = max(-85.051128, min(85.051128, lat[0]))
    y = max(0, min(scale - 1, int((1 - math.asinh(math.tan(math.radians(latitude))) / math.pi) * scale / 2)))
    return (zoom, x, y)


def measure(parameters, engine, repeat):
    process = psutil.Process()
    cold, warm, peaks = [], [], []
    payload = None
    for _ in range(repeat):
        raster.tile.cache_clear()
        samples = []
        stop = threading.Event()
        def watch():
            while not stop.wait(0.005):
                samples.append(process.memory_info().rss)
        worker = threading.Thread(target=watch, daemon=True)
        samples.append(process.memory_info().rss)
        worker.start()
        start = time.perf_counter()
        try:
            payload = raster.tile(*parameters, engine)
        finally:
            stop.set(); worker.join()
        cold.append((time.perf_counter() - start) * 1000)
        peaks.append(max(samples + [process.memory_info().rss]))
        start = time.perf_counter()
        raster.tile(*parameters, engine)
        warm.append((time.perf_counter() - start) * 1000)
    image = np.asarray(Image.open(io.BytesIO(payload)).convert('RGBA'))
    return dict(cold_median_ms=round(statistics.median(cold), 3),
                warm_median_ms=round(statistics.median(warm), 4),
                sampled_peak_process_rss_bytes=max(peaks),
                png_bytes=len(payload), visible_pixels=int(np.count_nonzero(image[:, :, 3])),
                cache_hits=raster.tile.cache_info().hits, image=image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--zoom', type=int, default=18)
    parser.add_argument('--repeat', type=int, default=5)
    args = parser.parse_args()
    if not 0 <= args.zoom <= 24 or args.repeat < 1:
        parser.error('zoom must be 0–24 and repeat must be positive')
    path = args.file.resolve()
    metadata = raster.inspect(path)
    xyz = occupied_tile(path, args.zoom)
    report = dict(file=str(path), source_bytes=metadata['file_bytes'],
                  inspect_ms=metadata['inspect_ms'], tile_xyz=xyz,
                  parameters=dict(bands=metadata['default_bands'], stretch='percentile'),
                  time_to_first_visible_raster_ms=None)
    if xyz is None:
        report['note'] = 'No valid pixels in the 128×128 selection sample; tile benchmark skipped.'
    else:
        bands = tuple(metadata['default_bands'])
        limits = tuple((metadata['bands'][i-1]['p2'], metadata['bands'][i-1]['p98']) for i in bands)
        parameters = (str(path), *xyz, bands, 'percentile', limits,
                      metadata['palette'] and bands == (1,))
        results = {name: measure(parameters, name, args.repeat)
                   for name in ('rasterio', 'rio-tiler')}
        left, right = (results[name].pop('image') for name in ('rasterio', 'rio-tiler'))
        common = (left[:, :, 3] > 0) & (right[:, :, 3] > 0)
        report['engines'] = results
        report['correctness'] = dict(
            alpha_equal=bool(np.array_equal(left[:, :, 3], right[:, :, 3])),
            common_visible_pixels=int(np.count_nonzero(common)),
            common_rgb_mean_absolute_difference=(
                round(float(np.abs(left[:, :, :3].astype('int16') - right[:, :, :3].astype('int16'))[common].mean()), 3)
                if common.any() else None))
        report['note'] = 'In-process sequential measurement. RSS is sampled at 5 ms and includes shared process state; OS caches may be warm. First visible browser time requires browser instrumentation.'
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
