# GeoStream 3D

Independent GeoTIFF visualization prototype for **Polytech × Geoscan**. A single Python service and a lightweight CesiumJS frontend. No Cesium ion token, external processing server, database or framework build required. The official input files are not included.

For browser-based development and a temporary demo, see [GitHub Codespaces](docs/codespaces.md).

## Quick start (Python 3.10–3.12 recommended)

```bash
python -m venv .venv
```

Activate on Windows PowerShell: `.venv\Scripts\Activate.ps1` (or CMD: `.venv\Scripts\activate.bat`). On Linux/macOS: `source .venv/bin/activate`.

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. API docs: http://127.0.0.1:8000/docs. The default CesiumJS bundle is served from its pinned CDN; internet is required to load it. To use it offline after installing dependencies, run `npm install && npm run vendor` (Node 20+), then refresh. The backend runs locally and never uploads TIFF files to Cesium ion. Keep server bound to localhost: this prototype has no authentication or multi-user isolation.

### Demo

1. Import a `.tif` / `.tiff`, optionally its matching `.aux.xml` (GDAL PAM).
2. Inspect metadata, CRS, dimensions, band roles, bit depth, sample range, compression and overviews.
3. Confirm imagery or elevation. For imagery select one band or an RGB triplet (e.g. `5,4,2`) and apply a stretch. For elevation select the correct band and unit-to-metre multiplier. Click **Apply to globe**.
4. Import another image of the same area, retain terrain, and drape the imagery over the terrain. Toggle layers with the layer panel.
5. Pan/zoom and inspect live latency/cache statistics. Import a previously unseen file to demonstrate generalization.

To generate *synthetic* demo files with overlapping extents:

```bash
python scripts/make_demo.py
python scripts/import_data.py demo-data
```

Refresh the UI. Apply `synthetic_dem.tif` as elevation and `synthetic_multispectral.tif` as imagery. Import official files in bulk with `python scripts/import_data.py /path/to/tiff` (including nested folders and matching PAM sidecars). Never commit private or large source imagery. The `data/` folder holds uploaded sources and metadata.

## Architecture

```mermaid
flowchart TD
    A[Upload or local directory] --> B[Raster inspection and validation]
    B --> C[Source + metadata registry]
    C --> D[Windowed reprojection and stretch]
    C --> E[Geographic elevation sampling]
    D --> F[256x256 transparent XYZ PNG + LRU cache]
    E --> G[33x33 Float32 heightmap + LRU cache]
    F --> H[CesiumJS imagery layers]
    G --> I[CesiumJS terrain provider]
    H --> J[Interactive 3D globe]
    I --> J
```

- `app/raster.py` — GeoTIFF inspection, selectable Rasterio or rio-tiler imagery tiles, Rasterio/GDAL terrain sampling, band mapping and bounded in-process LRU caches. Rasterio is the default until the alternative receives full visual validation. See [adaptive engine verification](docs/adaptive-engine-verification.md).
- `app/main.py` — FastAPI, chunked file persistence, metadata registry, validation, tile endpoints and statistics.
- `web/` — CesiumJS globe, dataset inspector, band selection, multiple imagery layers, one active DEM, upload progress and metrics.
- `scripts/` — generation, import, COG conversion and reproducible measurement. See the [Yandex Disk workflow](docs/yandex-data.md) for importing selected official inputs without fetching the full collection.

### Why this design

Large source images should not be converted to a full RGBA array in the browser. The server reprojects only a requested output tile into EPSG:3857 (imagery) or EPSG:4326 (terrain). GDAL can take advantage of internal tiles and overviews when present; untiled/compressed sources without overviews may still require expensive I/O. Per-band percentile estimates are sampled once; PNG pixels are mapped to display values without overwriting original files. Terrain uses geographic heightmaps (not quantized-mesh), applies scale/offset and a user-selected conversion to metres, with shared edge coordinates. The registry is data-driven: paths and names do not determine processing.

Classification is a transparent heuristic rather than a claim of exact semantic understanding: grayscale, RGB, palette, two-band and multispectral; basic (one 8-bit band), standard (multiple 8-bit bands), advanced (>4 bands or non-8-bit values). Alpha uses declared color metadata; missing/ambiguous elevation semantics must be confirmed by the user. NoData and outside coverage are transparent for imagery. Alpha is treated as a binary validity mask, not fractional opacity. Unknown spectral roles cannot be inferred from bit depth alone. Source values are preserved; 16-bit and float data are normalized for **visualization**, not precision scientific analysis. Missing CRS or transform is rejected rather than inventing a location.

For slow sources, optionally generate a lossless COG with overviews (requires additional time/disk; original preserved):

```bash
python scripts/optimize.py input.tif optimized.tif
```

Then import the optimized file. Overview resampling is nearest-neighbor to preserve categories; use a different appropriate method in a future workflow for continuous data.

## Validation & performance

```bash
python scripts/benchmark.py demo-data/synthetic_multispectral.tif --zoom 14 --repeat 10
python scripts/benchmark.py /path/to/official_file.tif --zoom 14 --repeat 10
```

The benchmark measures in-process tile generation vs cache hit on the same tile (not browser render time; OS cache may already be warm). `benchmark-example.json` records an actual synthetic run. UI displays recent request durations, browser frame-loop rate (not GPU FPS), server cache hits and misses. For the hackathon, run all organizer datasets and measure actual import time, first visible render, panning, cache hit ratio and memory on the presentation computer. Do not claim these synthetic measurements prove real dataset compatibility or end-to-end speed.

### Limitations / next steps

- The organizer panel milestone was browser-tested on two official inputs; see [organizer verification](docs/organizer-verification.md). The rio-tiler change has automated tests but has not yet been rechecked in a browser against the full official collection.
- Local prototype: up to 64 bands and 8 GiB per TIFF by default (configurable `GEOSTREAM_MAX_BYTES`); disk and GDAL capabilities still limit supported formats. No remote URL import, no job queue, no authentication, no raster editing, no arbitrary non-TIFF data formats.
- Unsupported/missing georeferencing, unsupported compressions or corrupted files fail with an error. PAM sidecar may provide additional metadata, but not all proprietary metadata is understood. No world-file/GCP-only georeferencing or vertical datum transformation. DEM must be confirmed; heights outside coverage/NoData are zero, which may create boundary artifacts. One active terrain, multiple imagery layers. EPSG:3857 imagery excludes polar-only coverage.
- No WebODM or Cesium ion code is bundled. Design references: [WebODM tile API](https://docs.webodm.org/api/task/), [Cesium ion imagery](https://cesium.com/learn/3d-tiling/ion-tile-imagery/), [Cesium ion terrain](https://cesium.com/learn/3d-tiling/ion-tile-terrain/), [CesiumJS imagery API](https://cesium.com/learn/cesiumjs/ref-doc/UrlTemplateImageryProvider.html), [heightmap terrain API](https://cesium.com/learn/cesiumjs/ref-doc/CustomHeightmapTerrainProvider.html). Cesium ion is a commercial platform, not an open-source dependency. Respect upstream licenses if incorporating external code.

## Hackathon handoff

Create a **private** repository using the [official template](https://github.com/Poly-Geoscan-Hack/geotiff-web-template), copy these project files into it (keep official materials), add team members and evaluator as collaborators. Test installation on a clean machine, commit the final solution, then create an Issue in the official repository with team name and final commit URL by **1 December, 23:59** per the organizer presentation. Never submit synthetic data as official test results.
