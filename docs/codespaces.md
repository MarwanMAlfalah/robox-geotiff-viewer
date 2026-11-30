# Temporary GeoStream3D demo in GitHub Codespaces

Open this branch on GitHub. Use **Code → Codespaces → Create codespace** and
choose the 2-core machine. In the Codespace terminal, run:

```bash
bash scripts/codespace-demo.sh --official
```

The script installs the Python dependencies if needed, imports the official
`111.tif` into the Codespace on its first use, and starts GeoStream3D on port
8000. In **Ports**, make sure 8000 is forwarded as **Private** and select
**Open in Browser**. Choose `111.tif` and apply it as an elevation layer. The
source TIFF remains in the Codespace's ignored `data/` directory, unless
`GEOSTREAM_DATA` points elsewhere. The browser receives rendered tiles.

To start with an empty catalog or keep using whatever was already imported,
run `bash scripts/codespace-demo.sh` without arguments. For a reproducible
synthetic alternative:

```bash
bash scripts/codespace-demo.sh --setup
.venv/bin/python scripts/make_demo.py
.venv/bin/python scripts/import_data.py demo-data
bash scripts/codespace-demo.sh
```

Each teammate can create a separate Codespace from their branch. On a
personal repository, a private forwarded port opens only for the creator.
For a joint presentation, share the creator's screen. Keep the port private
because the prototype's import and delete endpoints lack authentication.
Stop the Codespace when finished to stop compute consumption. Stored
Codespaces still count against storage until deleted.
