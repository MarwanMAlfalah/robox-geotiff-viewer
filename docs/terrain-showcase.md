# Terrain showcase release

Base: `origin/main` at `958d8d92ac0838a33df633616892fb9114f58071` (recorded before changes). No `AGENTS.md` existed in the checkout or its workspace ancestors. Work is isolated on `feature/terrain-showcase`.

## Reproduce from a fresh Codespace

1. Check out this PR branch. Run `bash scripts/codespace-demo.sh --official`. The existing script installs Python requirements and imports/reuses official **111.tif** server-side. Keep port **8000 Private** in Ports and open its forwarded address. Never commit `data/`, source TIFFs, patch JSON or downloaded URLs.
2. Open **Terrain Explorer** in Projects. It selects the checksum-verified runtime **111.tif** fallback and applies an Adaptive mesh. If missing, **Import / prepare project** uses the existing selected-file organizer import service. An existing organizer registration is reused without a download. Legacy files require an official size/MD5 match before the project lists them as ready.
3. Inspect the tilted patch and metre legend. Use **Regular** / **Adaptive** to compare the same reference grid, mask and extent without resetting the camera. Change **Adaptive tolerance (metres)** and inspect the measured MAE/p95, sample exclusions, triangle counts and local mesh buffer sizes. Requested tolerance is not observed error.
4. Click the visible terrain. The server transforms the clicked coordinates to the source CRS and reads the nearest original pixel, using the terrain's band/scale/offset/conversion. Outside coverage or masked source pixels show **No data**. A valid zero remains **0 m**.
5. Uncheck **Elevation colors** to show neutral lit mesh colors; the legend hides. Recheck to restore the same palette/range. **View relief** restores an oblique footprint view. **Heightmap fallback**, then **Apply to globe**, retains the existing tiled 33 × 33 terrain viewer and PNG overlay pipeline.
6. Open **Multispectral Explorer**. If needed, choose **Import / prepare project** to import only Sequoia on the server. Its neutral grayscale band 1 reflects actual band metadata (no declared RGB roles). Enter three band numbers manually, e.g. `4,3,1`, and apply for an explicitly chosen false-color composite. It has a disjoint footprint, so DEM geometry, legend and source picking are cleared. Return to Terrain Explorer to restore the DEM.
7. Organizer datasets, manual TIFF + auxiliary XML upload and the library are collapsible below the main controls. Import/reuse, jobs, signed URL resolution, and sidecar matching retain the existing server logic.

**Network checks:** `/api/projects`, `/api/datasets/<id>/terrain-patch?band=1&factor=1&size=129`, `/api/datasets/<id>/elevation?longitude=…&latitude=…&band=1&factor=1`, `/terrain/<z>/<x>/<y>.bin`, and `/tiles/<z>/<x>/<y>.png?style=elevation&bands=1&factor=1`. All raster downloads remain server-side.

## Scope and geometry

Both mesh modes consume one bounded 129 × 129 grid read with Rasterio/GDAL. Sources up to 4096 pixels per dimension use their complete footprint; larger sources use a deterministic reconnaissance-selected window up to 2048 × 2048 source pixels. Reads can use source overviews. Source pixel-centre positions are explicitly transformed per vertex, preserving projected and rotated georeferencing. Physical conversion is `(raw × scale + offset) × factor` in all paths.

The new bounded patch has a separate validity mask. A rendered reference cell requires all four valid corners. MARTINI's error hierarchy is forced to refine around invalid cells, then invalid triangles are omitted. Both modes cover the same valid-cell union, preserving zero heights and avoiding triangles crossing resolved holes or the patch boundary. The preliminary mask is sampled at up to 1025 × 1025, so holes smaller than that sampling resolution may be unresolved. The API states that limitation.

Regular uses uniform RTIN spacing 4 in the valid interior (a 33-node spacing over a 129-node reference), refined near masked boundaries to preserve coverage. Adaptive uses vendored MARTINI 0.2.0. Both render actual indexed, georeferenced Cesium triangle primitives with computed normals and the same colors. This is one patch, not a global quantized-mesh provider; adjacent patch stitching is not claimed. The old heightmap fallback still substitutes zero for masked heights because Cesium's custom heightmap callback has no mask channel; its artificial edge cliffs remain a documented fallback limitation.

## Measurements

See [the official 111.tif results](showcase-benchmark.md) for the fresh-import API checks, equal-budget accuracy comparison and exact environment.

Error is measured by barycentric interpolation of each generated triangle at covered, valid reference-grid sample positions. Reports include MAE, nearest-rank p95, max absolute error, evaluated sample count, NoData exclusions and uncovered valid-sample exclusions. The reference is the resampled source grid, not withheld original-resolution ground truth. A supplementary bounded tolerance search compares adaptive accuracy against Regular only if triangle budgets differ by at most 15%.

`mesh_bytes` measures local XY/index arrays. `render_buffer_bytes` additionally estimates geocentric position/color/index arrays. Neither is an HTTP transfer. The browser reports the actual shared patch response body byte length, separately from server read time and local mesh generation time. Browser first mesh frame timing uses a post-render callback once the submitted primitive is ready, its bounds intersect the camera frustum and its camera flight finishes, from either apply or method switch. Method switches preserve the camera; cache state is labelled uncontrolled. No cold-cache or first-visible benchmark should be claimed without a fresh browser run and recorded conditions.

To benchmark the exact patch used by the UI, save its response **outside Git** and run:

```bash
curl -fsS 'http://127.0.0.1:8000/api/datasets/<id>/terrain-patch?band=1&factor=1&size=129' > /tmp/terrain-patch.json
node scripts/mesh-benchmark.cjs /tmp/terrain-patch.json 1
```

The script reports the reference payload checksum/bytes, environment, first in-process build and median of five subsequent builds. It does not measure browser visibility or network throughput.

## Terrain failures and scene state

The original generic notice could not be reproduced live during this release because browser access was unavailable and `gh codespace list` returned HTTP 403 requiring the `codespace` scope. The known previous coarse Sequoia VRT allocation issue was already fixed on main; it is not claimed to explain a new terrain heightmap failure.

A fixture deliberately raises `OSError` on terrain tile **4/16/7**: HTTP 500 includes dataset, tile coordinates, exception class and recovery guidance; the server logger records matching coordinates and full exception. Client regression tests exercise HTTP 500, malformed bodies and stale scene responses. Heightmap failures now report the dataset, z/x/y, HTTP status/reason or network error and suggest reapplying or the bounded mesh. Scene epochs prevent superseded providers from overwriting a new scene's status. Picking responses also have scene and click guards.

## Data decisions and live verification

**111.tif** is the default verified fallback. Previously verified official bytes: 25,829,759 bytes, MD5 `f6f283fa5538947ebdf9d7c4cef794ff`, EPSG:4326, Float32, metre units, scale 1, offset 0, NoData -32767. Sequoia: 41,102,598 bytes, MD5 `615e25c782dca53bdcc380e49273d537`, EPSG:32612, four UInt16 bands, NoData 0. Their extents do not overlap. Vertical datum is not inferred from metre units or horizontal CRS: the source description reports unknown unless a vertical CRS is actually declared.

Luchanovo remains catalog-accessible and is **not** the prepared default without an actual valid relief patch verification. This release does not copy source TIFFs into Git. No building source with verified local coverage and documented heights was established; the optional buildings scene is omitted.

New browser/Codespaces visual verification and a fresh tilted screenshot are pending because the computer-use tool returned “Local browser access is unavailable for this chat” and CLI Codespaces scope is unavailable. The existing [tilted DEM screenshot](../images/111-relief-codespaces.jpg) and [previous verification](elevation-verification.md) show the previous heightmap release; they are not evidence of the new mesh UI. Do not present them as new screenshots. Port visibility was not changed by this release.

## Checks

The implementation passed **46 Python tests** and **14 JavaScript tests** in CI (including bootstrap fallback checks); the draft PR links the final commit checks. Local Python verification was impeded by filesystem read timeouts; the official-data workflow above ran successfully on the hosted runner.

```bash
.venv/bin/python -m pytest -q
node --test tests/*.cjs
node --check web/app.js
node --check web/bootstrap.js
bash -n scripts/codespace-demo.sh
```

CI runs the complete Python suite and all JavaScript tests. See the draft PR for final test results, implementation SHA, measured runtime benchmark results and remaining live checks.

## References

- [Organizer challenge](https://github.com/Poly-Geoscan-Hack/geotiff-web-template)
- [MARTINI](https://github.com/mapbox/martini), ISC; vendored license and release hash in [third-party notices](../THIRD_PARTY_NOTICES.md).
- [CTOD](https://github.com/sogelink-research/ctod), MIT; consulted for encoding/edge consistency, no CTOD implementation code copied.

The optional official-data workflow reruns when its verification scripts change on this feature branch, and supports manual dispatch. It imports only the two selected official files into ignored runner runtime storage, validates checksums/API responses, then uploads metrics only as a CI artifact. Provider failures remain explicit failed live checks; fixture CI is separate.
