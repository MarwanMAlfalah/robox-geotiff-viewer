# rio-tiler integration

Imagery requests use `rio_tiler.io.Reader.tile` for Web Mercator tile reads,
reprojection, source masks and overview selection. The existing endpoint,
256 × 256 PNG output, band selection and 256-entry LRU cache remain. For
non-8-bit imagery, `ImageData.post_process` applies the inspected per-band
2–98 percentile display range. Declared palettes use rio-tiler's colormap.
Outside-coverage tiles remain transparent. Terrain retains the Rasterio
`WarpedVRT` path and Cesium geographic heightmap format.

Classification uses band roles, descriptions and units. A lone band with
height semantics or length units is suggested as elevation; temperature
semantics or temperature units classify a lone band as thermal imagery.
These are display hints, and users must still confirm ambiguous inputs.
No filename determines classification. Existing registry entries keep their
stored metadata until reimported or refreshed.

## Verification

On Windows with Python 3.11 and rio-tiler 7.9.6, `python -m pytest -q`
passed **33 tests** after this change. The tests cover unseen synthetic
band counts and data types, projected CRS, NoData, palette, alpha,
transparent outside tiles, terrain edges, and the organizer import workflow.
The organizer milestone's earlier browser checks are recorded in
[organizer-verification.md](organizer-verification.md). A browser check of
this rio-tiler branch and complete official-dataset coverage remain open.

One preliminary in-process comparison on official `111.tif` at zoom 12
measured 248.18 ms median before and 318.47 ms after, three uncached calls
each. Its tile coverage was not confirmed, and OS cache state was uncontrolled;
these values cannot establish a representative speed difference. TIFFs
without overviews can be slower; use the same occupied camera tiles and
source layout for any release benchmark.

## Dependencies and licenses

- [rio-tiler](https://github.com/cogeotiff/rio-tiler) — BSD-3-Clause;
  dynamically reads map tiles and applies display ranges and colormaps.
- [Rasterio](https://github.com/rasterio/rasterio) — BSD-3-Clause;
  GeoTIFF metadata and terrain warping. It relies on GDAL.
- [CesiumJS](https://github.com/CesiumGS/cesium) — Apache-2.0;
  client-side globe, imagery layers and heightmap terrain.
- [TiTiler](https://github.com/developmentseed/titiler) — MIT;
  architectural reference, not installed.
- [WebODM](https://github.com/WebODM/WebODM) — AGPL-3.0;
  workflow reference, not bundled.

See each dependency's published license and transitive dependency notices
when packaging a distributable build. No source code was copied from the
reference projects.
