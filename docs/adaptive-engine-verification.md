# Adaptive engine verification — 2026-11-30

## Scope and reproducible commands

This branch starts from `feature/organizer-datasets-panel` after PR #2 was
merged into that branch. PR #1 currently reports `MERGEABLE` and `CLEAN`
against `feature/yandex-data-workflow`. Its earlier unmergeable status could
not be reproduced; the status change is not evidence of the earlier cause.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
node --check web/app.js
python scripts/compare_engines.py /path/to/occupied.tif --zoom 18 --repeat 3
```

The comparison script chooses a valid pixel from a reduced dataset mask,
then runs both engines on the same XYZ tile, bands and stretch. It reports
inspection time, cold and warm in-process latency, sampled peak process RSS,
visible pixel count, alpha equality and mean RGB difference where both
engines are visible. Its RSS samples are 5 ms apart; GDAL allocations can
peak between samples. Cold means application tile cache cleared, while OS
disk caches may still be warm. Browser time to first visible raster is `null`
until an instrumented Cesium session supplies it.

## Official catalog and local coverage

The live Yandex catalog listed these ten entries. File sizes are catalog
metadata, not downloaded-byte counts. `111.tif`, `P376...tif` and the locally
staged CIR source were available as complete TIFFs during this run.

| Catalog entry | Catalog bytes | Inspected classification | Rendering check / error |
| --- | ---: | --- | --- |
| `/elevation/111.tif` | 25,829,759 | 1 Float32, EPSG:4326, elevation hint | Occupied imagery tile compared; browser pending |
| `/elevation/Luchanovo_p3_DEM_elev.tif` | 376,821,243 | Unverified | Download incomplete; no rendering claim |
| `/elevation/P376_2207_MagadanNatalka_DEM-1-8.tif` | 5,428,209 | 1 Float32, local Transverse Mercator, empty sample | Full source has zero valid pixels; both imagery tiles transparent |
| `/elevation/mong_50cm_DEM-1-0.tif` | 209,633,449 | Unverified | Download unavailable; no rendering claim |
| `/image/2_chanels_16_bit/Thermal_Gray.tif` | 130,808,630 | Unverified | Download unavailable; no rendering claim |
| `/image/4_chanels_16_bit/15 квартал 10 выдел ОРТО CIR.tif` | 35,294,158 | 4 UInt16, RGB + alpha, EPSG:4326 | Occupied imagery tile compared; catalog checksum and browser pending |
| `/image/4_chanels_8_bit/3bands.tif` | 583,716,358 | Unverified | Download unavailable; no rendering claim |
| `/image/4_chanels_8_bit/P122_1805_Banjaluka_ortho-2-14.tif` | 457,595,276 | Unverified | Download unavailable; no rendering claim |
| `/image/multu_chanels/Micasence_REDEDGE.tif` | 233,072,394 | Unverified | Download unavailable; no rendering claim |
| `/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif` | 41,102,598 | Unverified on this branch | Earlier organizer milestone browser check; not repeated here |

The selected-file importer completed for `P376...tif`. A larger transfer did
not complete, and a later Yandex catalog request returned HTTP 429. Partial
files are not counted as imports. Resume with the Organizer datasets panel or
`python scripts/yandex_data.py import "<exact catalog path>"` when the
provider allows downloads. Keep the resulting TIFFs outside Git.

## Measured tile results

Same machine, Python 3.11, rio-tiler 7.9.6, three calls per engine. These are
sequential, in-process measurements rather than browser render times.

| Source and XYZ | Inspection | Rasterio cold / warm | rio-tiler cold / warm | Visible pixels (Rasterio / rio-tiler) | Alpha comparison | RGB difference on common valid pixels |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| `111.tif`, `18/192919/80944` | 200.82 ms | 35.235 / 0.004 ms | 78.668 / 0.0064 ms | 35,429 / 35,429 | Equal | 0.000 |
| Staged CIR, `17/104523/43251` | 31.86 ms | 179.595 / 0.0053 ms | 75.263 / 0.0062 ms | 16,296 / 16,322 | 66 pixels differ | 12.105 |

The CIR source is 15,000 × 15,000, four UInt16 bands with declared RGB and
alpha, EPSG:4326, and overviews `[2,4,8,16,32,64]`. The 66 alpha differences
are at rendering boundaries, but the color difference also persists inside
the common visible area. It requires visual review before rio-tiler should
replace the default Rasterio path. Rasterio remains the default; the UI and
API expose rio-tiler as a manual alternative. The single-band `111.tif`
is Float32, EPSG:4326, unit `metre`, NoData `-32767`, and has no overviews.

The complete `P376...tif` is 16,547 × 82, Float32, in a local Transverse
Mercator CRS, with NoData `-32767`. A full masked read found **0 valid pixels
out of 1,356,854**. Both engines returned 0 visible pixels on the tile
`18/238694/73678`. The metadata policy recommends inspection with low
confidence, and the UI asks for confirmation before applying the empty
source. This is a confirmed empty source, not a renderer failure.

The previous inspection read each band's reduced sample independently. On
the staged CIR source it admitted 12 invalid alpha-zero sample pixels, each
with RGB value 65,535, into roughly 400 visible samples. This raised its
98th percentile to 65,535. The new shared sample explicitly excludes
alpha-zero pixels from band statistics. Existing metadata is refreshed once
on access using `inspection_version=2`, so old registry entries receive the
corrected display limits without replacing their sources or IDs.

For the measured runs, sampled peak process RSS was 88,059,904 bytes
(Rasterio) and 90,292,224 bytes (rio-tiler) on `111.tif`; 111,685,632 and
93,380,608 bytes respectively on the CIR source. The two engines ran
sequentially in one process, so these RSS values cannot be attributed
entirely to either engine. Each cold/warm pair recorded one cache miss
followed by one hit.

## Tests and remaining verification

`python -m pytest -q`: **41 passed** on this branch. Tests include 8-bit,
16-bit, Float32, RGB, RGBA, palette, projected CRS, NoData, all-NoData
samples, manual band selection, terrain edges, organizer reuse and metadata
migration. A reduced sample with no valid pixels is marked ambiguous;
it does not prove that every source pixel is NoData. Users can override the
rendering policy and select bands, stretch, interpretation and imagery engine.

The local server answered `/api/health`, and `node --check web/app.js`
passed. Actual Cesium verification of this branch was attempted, but the
browser control service timed out before opening a local tab. Earlier
browser checks on the parent organizer milestone are recorded in
[organizer-verification.md](organizer-verification.md); they do not verify
this branch's UI or rio-tiler output. Before release, open the app with its
vendored Cesium bundle, render each available official raster, inspect
alpha and imagery placement, confirm DEM relief, and capture time from
Apply to globe to the first visible raster. Record failures per dataset.

## Upstream decisions and licenses

- [Rasterio WarpedVRT](https://rasterio.readthedocs.io/en/stable/topics/virtual-warping.html)
  remains the known imagery baseline and terrain sampler; Rasterio is BSD-3-Clause.
- [rio-tiler Reader](https://cogeotiff.github.io/rio-tiler/latest/readers/)
  supplies the alternative windowed XYZ reader, masks, reprojection and
  overview use; rio-tiler is BSD-3-Clause.
- [rio-tiler ImageData](https://cogeotiff.github.io/rio-tiler/latest/models/)
  supplies percentile display rescaling and palette application.
- [TiTiler](https://github.com/developmentseed/titiler) is an MIT-licensed
  dynamic tile API reference. No TiTiler service was added.
- [WebODM](https://github.com/WebODM/WebODM) is an AGPL-3.0 workflow
  reference. No WebODM code was copied or bundled.
- [CesiumJS](https://cesium.com/learn/cesiumjs/ref-doc/CustomHeightmapTerrainProvider.html)
  retains the existing browser heightmap provider; CesiumJS is Apache-2.0.
- [psutil](https://github.com/giampaolo/psutil) is a BSD-3-Clause development
  dependency used only to sample benchmark process memory.

The application still has one local FastAPI service and no new database,
microservice, paid dependency or frontend framework.
