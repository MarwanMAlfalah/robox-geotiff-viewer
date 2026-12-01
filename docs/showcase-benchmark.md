# Official 111.tif benchmark — 1 December 2026

[Successful official-data run](https://github.com/MarwanMAlfalah/robox-geotiff-viewer/actions/runs/46689526873), implementation `cf29f4ebedfad36463596cda9a53cf98afda92ad`. Both official files were freshly imported server-side on an Ubuntu GitHub Actions runner and matched against the official sizes/MD5s before testing. No TIFF or reference heights are committed. [Raw metrics](benchmarks/111-metrics.json) contain metadata and measurements only.

## Same reference and environment

- Node v24.22.3, Linux x64, Intel(R) Xeon(R) 6975P-C; Python 3.12, Rasterio/GDAL from requirements-dev. In-process FastAPI TestClient for HTTP checks; no exposed port.
- One **129 × 129** grid, source window `[0, 0, 2834, 2293]`, same source mask, transform, palette, scale 1/offset 0/metre factor 1 for both meshes. Geographic bounds approximately 84.926879–84.934807°E, 56.520822–56.524368°N.
- **14,027 / 16,384 valid cells (85.614%)**, each method covers 100% of those cells. **14,280 samples evaluated**, 2,357 NoData samples excluded, 4 isolated valid samples uncovered and excluded in both methods.
- Errors are barycentric height interpolation in the common source-grid coordinates, measured against the resampled reference grid, not original-resolution or independent surveyed ground truth. Geographic positions are transformed per vertex for rendering.

## Observed results

| Measure | Regular, spacing 4 | Adaptive, tolerance 1 m | Adaptive, equal triangle budget |
| --- | ---: | ---: | ---: |
| Triangles | 2,936 | 5,684 | 2,936 |
| Vertices | 1,721 | 3,095 | 1,721 |
| MAE, m | 1.089371 | 0.109107 | 0.587078 |
| p95 absolute error, m | 8.093966 | 0.487909 | 3.378098 |
| Max absolute error, m | 35.770272 | 1.406471 | 14.752765 |
| Local XY/index bytes | 42,116 | 80,588 | 42,116 |
| First in-process generation, ms | 30.783 | 57.981 | 3.821 |
| Median of 5 subsequent generations, ms | 2.385 | 3.252 | Not measured |

At tolerance 1 m, Adaptive uses **93.6% more triangles**, with lower error. It is not a mesh-size or generation-speed improvement over this coarser Regular baseline. Its observed maximum error is **1.406471 m**, demonstrating why the requested 1 m parameter must not be presented as observed maximum error.

At **exactly the same 2,936-triangle budget**, the adaptive search (requested tolerance approximately 11.350368 m) reduces observed p95 from **8.093966 m to 3.378098 m** (58.3% lower), with equal mask coverage and sample exclusions. This is the supported accuracy-at-equal-budget comparison.

## Data/API timings and payload

The two consecutive actual patch response bodies each contained **902,788 bytes**, shared by both client mesh modes. Server read times were **158.701 ms** and **152.698 ms**; complete in-process response times were **214.734 ms** and **206.739 ms**. The OS/GDAL cache was not cleared, so these are first/subsequent reads in this process with **uncontrolled filesystem cache**, not claimed cold/warm storage benchmarks. CPU mesh preparation, error rasterization and budget search are separate work and are not included in generation_ms.

Verified HTTP **200** responses:

- 111 heightmap `18/385833/48755.bin`: 4,356 bytes, 1,089 varying Float32 samples.
- 111 elevation overlay `18/192916/80944.png`: 36,358 bytes, visible varying 256 × 256 RGBA.
- Sequoia imagery: zoom 0, 2, 5, 6 and 18 all passed. Detailed tile `18/49524/105526.png`: 44,006 bytes, visible varying RGBA.
- Source pick returned **42.07984161376953 m** at approximately 84.92731298°E, 56.52436755°N, source row 8 / column 164. Outside source coverage returned No data.

Original source metadata: 111 pixel size 2.81899892026292e-6 × 1.5581712722842038e-6 degrees, tiled 256 × 256, no overviews, metre band units, NoData -32767, unknown vertical datum. Sequoia pixel size approximately 0.06633679 × 0.06633650 m in EPSG:32612, strips of 1 × 2328, no overviews, UInt16 bands with NoData 0 and no RGB role declaration. Their footprints are disjoint.

## Browser and Codespaces boundary

A new browser run, fixed camera-path timing, first visible terrain measurement and fresh tilted mesh screenshot remain **unverified** because browser access is unavailable in this chat and CLI lacks Codespaces scope. The UI now records a post-render frame only after the mesh is ready, camera flight finishes and its bounds intersect the camera frustum; this instrumentation is not a measured result here. The existing [heightmap screenshot](../images/111-relief-codespaces.jpg) is from the prior release, not the new comparison UI.

The official API and geometry measurements above do not substitute for GPU/browser validation. Follow [the runbook](terrain-showcase.md) for that remaining check. Buildings were omitted; Luchanovo was not promoted without an actual verified relief patch.
