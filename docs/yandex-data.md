# Organizer data without downloading the full collection

The GitHub repository holds the app and scripts. Yandex Disk holds the official
source rasters. Each team member can develop with generated data. For integration
and the demo, run the importer once on the machine serving GeoStream 3D.

The browser now exposes this workflow in **Organizer datasets**. See the
[private Codespaces demo sequence](codespaces.md) for the two official demo
files, interpretation defaults, status/retry behavior and endpoint checks.
The CLI and FastAPI panel use the same importer and catalog provenance, so
repeating an import reuses the existing dataset.

## Inspect or import specific files

From the repository root:

```bash
python scripts/yandex_data.py list
python scripts/yandex_data.py probe "/image/4_chanels_8_bit/3bands.tif"
```

`list` reads only catalog metadata. `probe` asks for at most 16 KiB of one file,
requires a matching HTTP 206 Content-Range and checks the TIFF signature. It
does not save a file. A successful probe establishes byte-range support for
that file and request. Rendering performance still depends on TIFF layout,
available overviews and CRS.

Install the app using [the setup guide](../GEOSTREAM.md). Choose where the
app keeps its dataset registry. Run the importer and GeoStream with the same
`GEOSTREAM_DATA` value, or omit the variable in both commands to use `data/`.

```bash
python scripts/yandex_data.py import "/elevation/111.tif"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000, select the imported dataset, confirm **Elevation**
and its height units, and apply the layer. To try imagery, copy an exact
`/image/...` path from `list` and run the same `import` command. Matching
`.tif.aux.xml` files in the official catalog are imported automatically.
The `P376_2207_MagadanNatalka_DEM-1-8.tif` sample is useful for an import
check. Its elevation band was entirely NoData in the downloaded official
copy, so use another DEM to demonstrate relief.

`import` streams the whole **selected** TIFF once into the runtime's storage and
validates its size before registering it. The browser receives rendered tiles.
Run this step on the demo computer or shared development host if developers
should not have local copies. Use a privately accessible host or local tunnels
for a shared instance, since GeoStream's upload and delete routes have no
authentication. Keep runtime data out of Git, including when configuring a
custom `GEOSTREAM_DATA` directory.

If a file needs to stay entirely remote, GDAL's `/vsicurl/` can read windows
through HTTP range requests. The Yandex share page is not a raster URL.
Resolve a fresh direct URL on the server and keep it out of commits and logs.
A production remote-read adapter would also need to handle link renewal,
sidecars and slow reads from source TIFFs without overviews. The current
viewer uses the staged-source workflow above.

## Three parallel work tracks

| Branch | Work | Integration point |
| --- | --- | --- |
| `feature/data-ingest` | Official-file classification, CRS, NoData and sidecars | Dataset metadata and selected fixture paths |
| `feature/cesium-viewer` | Layer controls, imagery and elevation in CesiumJS | Existing dataset and tile APIs |
| `feature/performance` | Camera scenario, first visible tile, data transfer and cache metrics | Same datasets and camera path for each run |

Start each track from the shared application baseline. Open pull requests into
the team's `main` branch. Generate small local fixtures using
`python scripts/make_demo.py` and import them with
`python scripts/import_data.py demo-data`. Save official-data measurements as
small reports, while keeping the TIFFs in Yandex Disk or the runtime data volume.
