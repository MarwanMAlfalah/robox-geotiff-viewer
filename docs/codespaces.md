# Private GitHub Codespaces demo

For the Projects presets and same-patch Regular / Adaptive release, follow
[the terrain showcase runbook](terrain-showcase.md). The original tiled
heightmap demo below remains available as **Heightmap fallback**.

Create a Codespace from the demo branch (or check it out in an existing
Codespace). From the repository root:

```bash
bash scripts/codespace-demo.sh
```

This installs Python dependencies on first use and starts FastAPI on
`127.0.0.1:8000`. In **Ports**, keep 8000 **Private**, then **Open in Browser**.
For a locally served Cesium build, run `npm install && npm run vendor` once
and reload the page; otherwise the existing pinned Cesium CDN is used.

## Reproducible official-data sequence

1. Open **Organizer datasets**. The server lists the official Yandex catalog
   without fetching TIFFs: elevation/image groups, relative file names, sizes,
   and matching auxiliary XML indicators. **Reload catalog** retries a failed
   request; successful catalog metadata is cached for five minutes.
2. Select **elevation → 111.tif** (24.6 MiB). Click **Import / reuse selected**.
   Wait for the downloading and inspection status to finish. The server resolves
   a fresh download URL and streams only that TIFF (plus its `.aux.xml`, if any)
   into the Codespace. No TIFF download is sent to your browser.
3. The library automatically selects `111.tif` with **Elevation (DEM)**, band 1,
   conversion factor 1. Confirm **111.tif** beside **Apply to globe**, leave
   **Elevation colors** checked, and apply. The DEM opens at an oblique angle;
   **View relief** restores that view after navigating. The color overlay is
   draped on the actual terrain. Its legend shows the applied band and metre
   range, explicitly labelled **Sampled 2nd–98th percentiles**. Both tiles and
   legend use `(raw × scale + offset) × conversion factor`; values outside the
   range are clamped and NoData is transparent. Uncheck **Elevation colors** to
   hide only the overlay/legend while keeping the terrain. It is Float32 elevation in
   metres, with NoData `-32767`, near 84.93°E, 56.52°N. Tilt the camera with
   Ctrl + left-drag / middle-drag to inspect relief. In browser DevTools
   **Network**, filter `/terrain/`: `.bin` responses should be HTTP 200
   (33 × 33 Float32 heights, 4,356 bytes each). This uses Cesium's actual terrain
   provider, not a colored imagery overlay.
4. Select **image → multu_chanels/Sequoia_Sample_GEOTIFF_01.tif** (39.2 MiB)
   and import it. **Imagery**, band 1, and **2–98 percentile** are selected.
   The actual file has four UInt16 bands, NoData 0, CRS EPSG:32612 and no
   declared RGB roles. The default is a neutral grayscale preview; choose
   three band numbers manually for an explicitly chosen false-color composite.
   Click **Apply to globe**. Filter Network by `/tiles/` and confirm HTTP 200
   PNG responses. DEM overlay requests use this same endpoint with
   `style=elevation&bands=1&factor=1`; the legend settings come from
   `/api/datasets/<id>/elevation-style?band=1&factor=1`. Sequoia is near 111.99°W, 33.07°N. Its extent does not overlap
   `111.tif`: the viewer clears disjoint layers and restores ellipsoid terrain
   for this imagery view. Applying `111.tif` again clears the disjoint imagery.
   Layers with overlapping bounds can remain together.
5. Click **Import / reuse selected** again. The status must say **Reused existing
   dataset**, with the same library entry and dataset ID. Reusing a registered
   organizer dataset needs no new raster download. Existing imports from older
   versions are adopted only after checking the source's size and Yandex MD5.
6. Manual **GeoTIFF** and optional **auxiliary XML** upload remains available.
   The interpretation, band selection and stretch can always be overridden.

`bash scripts/codespace-demo.sh --official` optionally imports/reuses `111.tif`
before starting the server. Use `111.tif` for terrain: the previously inspected
MagadanNatalka sample contained only NoData.

## Runtime storage and retries

The source TIFFs remain in ignored `data/` (or the same `GEOSTREAM_DATA`
directory for both CLI and server). No band values, NoData, CRS or geotransform
are rewritten during import. Only rendered PNG tiles and Float32 heightmaps
reach the browser. Do not place custom runtime storage in a tracked directory.
The default import limit is 8 GiB (`GEOSTREAM_MAX_BYTES`); auxiliary XML is
limited to 4 MiB. Failed partial imports are removed.

Imports run in the background (two workers, up to four queued/running jobs).
Repeated requests for an active file reuse its job. A filesystem lock prevents
concurrent API/CLI imports of the same official path from creating duplicates.
Job status is held in memory: use the default single Uvicorn process. After a
server restart or page reload, import the selection again to reuse its completed
dataset or follow its active job. Interrupted downloads restart on retry; they do
not resume partial files. Errors suggest checking network, storage or file limits;
retry resolves a fresh provider URL. Signed URLs stay server-side.

Each teammate can create a separate Codespace. A private forwarded port on a
personal repository opens only for its creator; share your screen for a joint
presentation. Keep the port private because upload/import/delete routes lack
authentication. Stop the Codespace after the demo.

## Offline development checks

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
node --check web/app.js
```

The tests fixture the provider catalog/download responses while exercising the
real import API, sidecar handling, duplicate detection, Rasterio, PNG tile and
terrain endpoints. They do not substitute synthetic files for a live official
demo. For a separate synthetic development library:

```bash
.venv/bin/python scripts/make_demo.py
.venv/bin/python scripts/import_data.py demo-data
bash scripts/codespace-demo.sh
```

## Verified elevation-color demo

See [Codespaces verification](elevation-verification.md) for the official file
checksums, tilted DEM screenshot, matching legend range, terrain/overlay HTTP
results, and the coarse Sequoia tile regression check.
