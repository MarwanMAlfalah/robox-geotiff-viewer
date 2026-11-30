"""Official Yandex catalog and shared CLI/API import service (single-host storage)."""
import errno
import os
import hashlib
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import PurePosixPath
from urllib.error import HTTPError, URLError

from scripts import yandex_data as yandex

_catalog = None
_catalog_time = 0
_catalog_lock = threading.Lock()
_jobs_lock = threading.Lock()
_jobs = {}
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='organizer-import')


def validate_path(path):
    if (not isinstance(path, str) or not path.startswith(('/elevation/', '/image/'))
            or str(PurePosixPath(path)) != path or any(p in ('.', '..') for p in path.split('/'))
            or any(c in path for c in ('\\', '%', '?', '#', '\x00')) or not yandex.TIF.search(path)):
        raise ValueError('Choose an exact /elevation/ or /image/ TIFF path from the organizer catalog.')
    return path


def catalog_id(path):
    return hashlib.sha256(path.encode()).hexdigest()


def public_entry(entry, sidecar=None):
    path = validate_path(entry['path'])
    return dict(id=catalog_id(path), path=path, name=entry['name'], size=entry['size'],
                group=path.split('/')[1], suggested_kind='elevation' if path.startswith('/elevation/') else 'image',
                has_sidecar=bool(sidecar))


def catalog():
    global _catalog, _catalog_time
    with _catalog_lock:
        if _catalog is None or time.monotonic() - _catalog_time > 300:
            entries = {e['path']: e for e in yandex.items()}
            result = []
            for path, entry in sorted(entries.items()):
                if entry['type'] == 'file' and yandex.TIF.search(path):
                    try:
                        result.append(public_entry(entry, entries.get(path + '.aux.xml')))
                    except ValueError:
                        continue
            _catalog = result
            _catalog_time = time.monotonic()
        return _catalog


def resolve_selection(selection):
    if selection.startswith('/'):
        return validate_path(selection)
    if not re.fullmatch(r'[a-f0-9]{64}', selection):
        raise ValueError('Choose a catalog ID or an exact official TIFF path; URLs are not accepted.')
    for entry in catalog():
        if entry['id'] == selection:
            return entry['path']
    raise ValueError('Unknown organizer catalog ID. Reload the catalog and select a file.')


def error_message(error):
    # Never return provider exceptions verbatim: they can contain signed URLs.
    if isinstance(error, HTTPError):
        return f'Yandex returned HTTP {error.code}. Retry to resolve a fresh download link.'
    if isinstance(error, (URLError, TimeoutError, ConnectionError)):
        return 'Cannot reach Yandex. Check server network access and retry the import or catalog reload.'
    if isinstance(error, OSError) and error.errno == 28:
        return 'Runtime storage is full. Free space in the Codespace or change GEOSTREAM_DATA, then retry.'
    if isinstance(error, ValueError):
        return str(error)
    return 'Import failed while reading the organizer raster. Check the server storage and raster metadata, then retry.'


def existing_dataset(entry):
    from .main import DATA, datasets
    origin_id = catalog_id(entry['path'])
    for meta in datasets():
        origin = meta.get('organizer', {})
        if origin.get('id') == origin_id:
            return meta
        # Adopt runtime imports made before provenance was introduced, only after
        # verifying the actual source against the provider's checksum.
        if not origin and meta['name'] == entry['name'] and meta['file_bytes'] == entry['size'] and entry.get('md5'):
            source = DATA / meta['id'] / 'source.tif'
            with source.open('rb') as stream:
                digest = hashlib.md5()
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            if digest.hexdigest() == entry['md5']:
                return meta
    return None


@contextmanager
def import_lock(path):
    """Local filesystem locking for Codespaces/POSIX and Windows development."""
    with path.open('a+b') as lock:
        if os.name != 'nt':
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield
        else:
            import msvcrt
            if lock.seek(0, os.SEEK_END) == 0:
                lock.write(b'0')
                lock.flush()
            while True:
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(.1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def import_selected(selection, report=lambda **fields: None):
    from .main import DATA, MAX_BYTES, datasets, raster, save_dataset, write_metadata, write_sidecar
    path = resolve_selection(selection)
    lock_dir = DATA / '.organizer-locks'
    lock_dir.mkdir(exist_ok=True)
    report(phase='Waiting for exclusive import access')
    # Covers API workers and independent CLI invocations on this host.
    with import_lock(lock_dir / catalog_id(path)):
        for meta in datasets():
            if meta.get('organizer', {}).get('id') == catalog_id(path):
                if 'display_reason' not in meta:
                    meta.update(raster.inspect(DATA / meta['id'] / 'source.tif'))
                    if meta['rendering_policy']['sample_has_data']:
                        meta['suggested_kind']=meta['organizer']['suggested_kind']
                    write_metadata(DATA / meta['id'], meta)
                return dict(dataset=meta, reused=True)
        report(phase='Resolving catalog entry')
        entry = yandex.raster_entry(path)
        sidecar = yandex.find_sidecar(path)
        public = public_entry(entry, sidecar)
        meta = existing_dataset(entry)
        reused = meta is not None
        if entry['size'] > MAX_BYTES and not reused:
            raise ValueError('File exceeds GEOSTREAM_MAX_BYTES. Increase the server limit or choose a smaller dataset.')
        if sidecar and sidecar['size'] > 4 * 1024 * 1024:
            raise ValueError('Auxiliary XML exceeds 4 MiB. Choose another dataset.')
        if not reused:
            with ExitStack() as stack:
                report(phase='Downloading selected TIFF', downloaded_bytes=0, total_bytes=entry['size'])
                source = stack.enter_context(yandex.file_response(path))
                aux = stack.enter_context(yandex.file_response(sidecar['path'])) if sidecar else None
                def progress(downloaded):
                    report(downloaded_bytes=downloaded)
                def inspect():
                    report(phase='Inspecting raster metadata and band samples')
                meta = save_dataset(yandex.SizedStream(source, entry['size'], progress), entry['name'],
                                    yandex.SizedStream(aux, sidecar['size']) if aux else None,
                                    before_inspect=inspect, organizer=public)
        else:
            if sidecar:
                report(phase='Fetching matching auxiliary XML')
                with yandex.file_response(sidecar['path']) as aux:
                    write_sidecar(DATA / meta['id'], yandex.SizedStream(aux, sidecar['size']))
            meta.update(raster.inspect(DATA / meta['id'] / 'source.tif'))
            meta.update(organizer=public)
            if meta['rendering_policy']['sample_has_data']:
                meta['suggested_kind']=public['suggested_kind']
            write_metadata(DATA / meta['id'], meta)
        return dict(dataset=meta, reused=reused)


def start_import(selection):
    path = resolve_selection(selection)
    id = catalog_id(path)
    with _jobs_lock:
        previous = _jobs.get(id)
        if previous and previous['status'] in ('queued', 'running'):
            return dict(previous)
        if sum(j['status'] in ('queued', 'running') for j in _jobs.values()) >= 4:
            raise ValueError('Import queue is full. Wait for an import to finish and retry.')
        job = dict(id=id, path=path, status='queued', phase='Waiting for import worker', downloaded_bytes=0)
        _jobs[id] = job
        _pool.submit(_run_import, id, path)
        return dict(job)


def _run_import(id, path):
    def report(**fields):
        with _jobs_lock:
            _jobs[id].update(fields)
    report(status='running')
    try:
        result = import_selected(path, report)
        report(status='complete', phase='Ready', **result)
    except Exception as error:
        report(status='error', phase='Import failed', error=error_message(error))


def import_status(id):
    with _jobs_lock:
        job = _jobs.get(id)
        return dict(job) if job else None
