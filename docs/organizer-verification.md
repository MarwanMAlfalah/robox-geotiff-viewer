# Organizer demo verification — 2026-11-30

Verified on the milestone branch against the live organizer Yandex share, using
FastAPI bound to `127.0.0.1:8000` and Chrome with CesiumJS 1.124. The source
files were fetched by the application server into ignored runtime `data/`;
the browser received catalog JSON, job status, tiles and heightmaps.

## Catalog and server-side import

The live catalog returned 10 TIFF entries, with elevation/image grouping, sizes
and auxiliary XML flags. Both demo files were selected and imported through the
browser's Organizer datasets panel. Download progress, inspection and completion
were visible, and each completed import selected its dataset in the library.
Neither of these two catalog entries has a matching `.aux.xml`; sidecar retrieval
and metadata preservation were exercised with offline fixtures.

The staged source checksums match the live catalog values exactly:

| Official path | Bytes | MD5 |
| --- | ---: | --- |
| `/elevation/111.tif` | 25,829,759 | `f6f283fa5538947ebdf9d7c4cef794ff` |
| `/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif` | 41,102,598 | `615e25c782dca53bdcc380e49273d537` |

## Terrain check

`111.tif`: 2834 × 2293, one Float32 band, EPSG:4326, unit `metre`, NoData
`-32767`, bounds `[84.9268485, 56.5208085, 84.9348375, 56.5243814]`.
The library defaulted to Elevation (DEM), band 1, conversion factor 1.
Cesium used the custom heightmap provider, confirmed to differ from the
ellipsoid provider, with no uploaded imagery layer active.

Browser network diagnostics recorded HTTP 200 `application/octet-stream`
responses under `/terrain/`, including tile `18/385839/48754.bin`.
A separate request for `18/385833/48755.bin` returned 4,356 bytes, 1,089 nonzero
Float32 samples, with heights from 42.9263 to 46.6027 metres. This verifies real
height samples rather than an imagery-only DEM preview.

## Imagery check

Sequoia: 2328 × 2206, four UInt16 bands, EPSG:32612, NoData `0`, bounds
`[-111.9894346, 33.0737431, -111.9877655, 33.0750760]`. Band 1 is marked
`gray`; bands 2–4 are `undefined`, and descriptions/tags do not name wavelengths
or RGB channels. The default therefore uses band 1 and a 2–98 percentile stretch.
Declared RGB rasters still use their actual RGB band roles.

Chrome visibly rendered the agricultural imagery. Network diagnostics recorded
HTTP 200 `image/png` responses under `/tiles/`, including
`19/99048/211053.png?bands=1&stretch=percentile`. A center tile at
`20/198097/422107.png` decoded as 256 × 256 RGBA, with all 65,536 pixels visible
and nonconstant grayscale values. No browser console warnings/errors were
reported in the final rendering session.

## Duplicate imports and independent views

Reimporting each demo file in the browser showed **Reused existing dataset**
and preserved its ID; the library retained exactly two official datasets.
The CLI also reused the browser-imported `111.tif` with the same dataset ID.

Applying Sequoia removed the disjoint DEM provider and restored ellipsoid terrain
(one uploaded imagery layer, no active DEM). Applying `111.tif` removed that
imagery and restored the actual terrain provider (zero uploaded imagery layers).
The extents do not overlap, so these demos are shown independently.

## Offline checks

`python -m pytest -q`: **15 passed**. Coverage includes metadata-only listing,
ID/path validation, selected-file-only downloads, sidecars, truncated response
cleanup, active-job deduplication, persistent dataset reuse, checksum-based
adoption of older imports, migration of older display defaults, provider error
sanitization/retry, file limits, manual uploads, declared RGB preservation,
nonzero heightmaps and PNG rendering.

`node --check web/app.js`, `bash -n scripts/codespace-demo.sh`, and
`git diff --check` passed. Runtime raster files and Cesium vendor assets are
ignored by Git. Dependency deprecation warnings do not fail the tests.

## Remaining Codespaces check

The implementation was verified locally with live Yandex data, not deployed into
the existing Codespace. After checking out this branch there, follow
[the runbook](codespaces.md), keep forwarded port 8000 **Private**, and repeat the
two browser renders. Codespaces storage quotas, forwarded-port authentication
and performance on its machine were not measured here. No port visibility or
existing Codespace configuration was changed. Background status assumes the
default single Uvicorn process and is not durable across server restarts;
completed datasets and deduplication persist in runtime storage.
