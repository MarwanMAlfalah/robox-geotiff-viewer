"""Import local files or an entire directory (including matching PAM sidecars)."""
import argparse, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.main import save_dataset
p=argparse.ArgumentParser();p.add_argument('path',type=Path);args=p.parse_args()
paths=sorted(x for x in args.path.rglob('*') if x.suffix.lower() in ('.tif','.tiff')) if args.path.is_dir() else [args.path]
errors=0
for f in paths:
    aux=Path(str(f)+'.aux.xml')
    try:
        with f.open('rb') as src:
            if aux.exists():
                with aux.open('rb') as side: d=save_dataset(src,f.name,side)
            else: d=save_dataset(src,f.name)
        print(f'OK {d["id"]} {d["name"]} ({d["classification"]}, {d["band_count"]} bands)')
    except Exception as e:errors+=1;print(f'ERROR {f}: {e}',file=sys.stderr)
print(f'Imported {len(paths)-errors}/{len(paths)} files.');sys.exit(bool(errors))
