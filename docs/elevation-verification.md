# Elevation colors: Codespaces verification

Verified on 30 November 2026 using commit `9c42a04da5bcd0147451ca08623811ea6ff261f1` in an isolated `/workspaces/robox-relief-demo` worktree. The existing Codespace branch and runtime TIFF files were preserved. FastAPI used `GEOSTREAM_DATA=/workspaces/robox-geotiff-viewer/data`, bound to `127.0.0.1:8000`; the Codespaces Ports panel showed **Private**.

## Official source files

These pre-existing server-side files were matched to the organizer catalog by byte length and MD5. Raster inspection metadata was refreshed with the checked-out application; TIFF bytes were not modified.

| File | Bytes | MD5 |
| --- | ---: | --- |
| `/elevation/111.tif` | 25,829,759 | `f6f283fa5538947ebdf9d7c4cef794ff` |
| `/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif` | 41,102,598 | `615e25c782dca53bdcc380e49273d537` |

The live catalog loaded all 10 official rasters. Yandex returned HTTP 429 during an attempted CLI re-adoption, so this verification reused the already imported, checksum-verified sources. A fresh live download/import was not repeated for this elevation-color milestone. The existing fixture tests cover catalog imports, matching sidecars, duplicate reuse, and errors. Older runtime entries still display “Manual import” until successfully adopted through the organizer import workflow.

## Browser checks

- Applied Sequoia as imagery: band 1 grayscale, based on `gray, undefined, undefined, undefined` band roles. Agricultural features were visible. No DEM legend or terrain remained after switching from the disjoint DEM.
- Applied `111.tif` as Elevation (DEM), band 1, conversion factor 1. Its footprint near 84.93°E, 56.52°N showed real relief with a draped color overlay.
- **View relief** restored an oblique camera angle. **111.tif** appeared beside **Apply to globe**.
- **Elevation colors** off removed the color overlay and legend while retaining the active terrain. Switching it on restored both.
- The legend displayed **41.653 m–83.2054 m**, applied band 1, and **Sampled 2nd–98th percentiles; values outside the range are clamped**.
- Switched Sequoia → DEM → Sequoia → DEM successfully. Their extents do not overlap, and the viewer displayed them independently.

![Official 111.tif, tilted terrain with matching elevation legend](../images/111-relief-codespaces.jpg)

The existing terrain mesh uses 33 × 33 heights per tile and zero heights outside the raster. The screenshot therefore includes abrupt edges at the DEM footprint; no height exaggeration or smoothing was added.

## HTTP checks inside Codespaces

Requests were made to the running FastAPI server on localhost, independently of browser caching. All returned HTTP **200**:

| Dataset | Request suffix | Result |
| --- | --- | --- |
| 111 | `/terrain/18/385833/48755.bin?band=1&factor=1` | 4,356 bytes, 1,089 Float32 values, sample range 42.9262886–46.6026573 m |
| 111 | `/tiles/18/192916/80944.png?style=elevation&bands=1&factor=1` | 256 × 256 RGBA, visible, varying colors |
| 111 | `/elevation-style?band=1&factor=1` | min 41.65304542541504, max 83.20537902832031, scale 1, offset 0, factor 1 |
| Sequoia | `/tiles/18/49524/105526.png?bands=1&stretch=percentile` | 256 × 256 RGBA, visible, varying values |
| Sequoia | `/tiles/0/0/0.png`, `/tiles/2/0/1.png`, `/tiles/5/6/12.png`, `/tiles/6/12/25.png` with `bands=1&stretch=percentile` | Successful coarse tiles |

Each suffix is under `/api/datasets/<runtime dataset ID>`. IDs in this Codespace were `947c069986a344768cceed8b5b94f9eb` (111) and `23ed800cd9e248388bb8f3caf3a6fe5c` (Sequoia); fresh imports receive new IDs.

The style range matches the sampled raw band percentiles after `(raw × scale + offset) × metre conversion`, the same conversion used by the terrain provider. Tests verify palette interpolation against that range and transparent NoData.

Live verification exposed a coarse-view rio-tiler/GDAL issue for tiny projected rasters without overviews: a native-resolution intermediate VRT could request terabytes of scratch space. Tile reads now explicitly bound the VRT to the requested 256 × 256 tile grid with a 64 MiB warp-memory setting. The previously failing official Sequoia zoom levels above passed after the fix.

## Automated checks

- Codespaces: `.venv/bin/python -m pytest -q` — **37 passed**, 2 existing warnings, 7.78 s.
- [GitHub Actions](https://github.com/MarwanMAlfalah/robox-geotiff-viewer/actions/runs/46512155776): Python regression suite and syntax checks passed on the verified commit.
- Viewer lifecycle tests exercise the real `web/app.js` with a small DOM/Cesium harness: optional overlay, applied settings, legend precision, oblique camera, and disjoint imagery cleanup. These run with Node in CI; Node was unavailable in the Codespace.

Follow [the demo runbook](codespaces.md#reproducible-official-data-sequence) to reproduce the browser sequence.
