"""Offline project library. No imports of the API client or credential helpers."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys
import tempfile
from urllib.parse import unquote
import zipfile

# Avoid a second module instance when called as a script.
if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.modules['library'] = sys.modules[__name__]

KEY = r'[a-f0-9]{64}-[a-f0-9]{16}'
SHA = r'[a-f0-9]{64}'
SLUG = r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}'
IMAGE = r'\.(?:jpe?g|png|bmp|webp|gif|tiff?|svg)'
MODES = ('reference', 'reading', 'archive')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def relative(name):
    if not isinstance(name, str):
        raise ValueError('Expected a relative path')
    parts = name.replace('\\', '/').split('/')
    if any(not p or p in ('.', '..') or p.endswith((' ', '.')) or
           re.search(r'[\x00-\x1f:<>|?*"]', p) or PureWindowsPath(p).is_reserved() for p in parts):
        raise ValueError('Unsafe relative path')
    return '/'.join(parts)


def _no_link(p):
    try:
        info = p.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
        raise ValueError('Symlink or junction in project path')


def safe(base, name):
    """Walk lexical components under a trusted root, including Windows reparse points."""
    p = Path(base)
    _no_link(p)
    for part in relative(name).split('/'):
        p /= part
        _no_link(p)
    return p


def file_for(lib, entry, rel):
    directory = (safe(lib.parent, entry['in_place']) if entry.get('in_place')
                 else safe(lib, entry['dir']))
    return safe(directory, rel)


def checked(lib, entry, rel):
    expected = entry['files'].get(rel)
    if not expected or not re.fullmatch(SHA, expected):
        raise ValueError('Unregistered or invalid file')
    p = file_for(lib, entry, rel)
    if not p.is_file() or digest(p) != expected:
        raise ValueError('Missing or changed material: ' + rel)
    return p


def read_json(path):
    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError('Duplicate JSON key')
        return obj
    return json.loads(path.read_text('utf-8-sig'), object_pairs_hook=unique)


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_db(lib):
    path = safe(lib, 'library.json')
    if not path.exists():
        return dict(schema=1, works={}, entries={}, collections={}, evidence=[])
    db = read_json(path)
    if (db.get('schema') != 1 or not isinstance(db.get('evidence'), list)
            or not all(isinstance(db.get(k), dict) for k in ('works', 'entries', 'collections'))):
        raise ValueError('Unknown project catalog schema')
    for wid, work in db['works'].items():
        if not re.fullmatch(SLUG, wid) or not isinstance(work['entries'], list):
            raise ValueError('Invalid work')
        for eid in work['entries']:
            if db['entries'][eid]['work'] != wid:
                raise ValueError('Inconsistent work/entry relationship')
    for eid, e in db['entries'].items():
        if eid not in db['works'][e['work']]['entries'] or not re.fullmatch('e-[a-f0-9]{24}', eid):
            raise ValueError('Invalid entry')
        if not relative(e['dir']).startswith('works/'):
            raise ValueError('Invalid material directory')
    return db


@contextlib.contextmanager
def writer(lib):
    _no_link(lib)
    lib.mkdir(parents=True, exist_ok=True)
    with safe(lib, '.library.lock').open('a+b') as f:
        f.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Project busy. Retry after the other writer finishes.') from exc
        yield  # Closing the handle also releases the lock on failure.


def note_links(lib):
    links = {}
    notes = safe(lib, 'notes')
    if notes.is_dir():
        for parent, dirs, names in os.walk(notes):
            for d in dirs:
                _no_link(Path(parent) / d)
            for name in names:
                path = Path(parent) / name
                if path.suffix.lower() not in ('.md', '.json', '.txt', '.csv', '.jsonl'):
                    continue
                _no_link(path)
                if not path.is_file():
                    continue
                for key in set(re.findall(r'(?<![a-zA-Z0-9_-])(' + KEY + r')(?![a-zA-Z0-9_-])',
                                          path.read_text('utf-8-sig', errors='replace'))):
                    links.setdefault(key, []).append(path.relative_to(lib).as_posix())
    return {k: sorted(v) for k, v in links.items()}


def clean(text):
    return re.sub(r'([\\\[\]()<>*_\x60])', r'\\\1', ' '.join(str(text).split()))


def generated(lib, folder, lines):
    body = ('\n'.join(lines).rstrip() + '\n').encode()
    content = ('<!-- mineru-generated ' + sha(body) + ' -->\n').encode() + body
    for name in ('README.md', 'CATALOG.md'):
        path = safe(lib, folder + name)
        if path.exists():
            old = path.read_bytes().replace(b'\r\n', b'\n')
            if old == content:
                return folder + name
            header, _, rest = old.partition(b'\n')
            if header != ('<!-- mineru-generated ' + sha(rest) + ' -->').encode():
                continue
        atomic(path, content)
        return folder + name
    return None  # Both names are user-owned.


def pages(lib, db, dirty):
    from urllib.parse import quote
    homepage = ['# Project literature', '']
    active = {}
    replaced = {ev.get('supersedes') for ev in db['evidence']}
    for ev in db['evidence']:
        active.setdefault(ev.get('entry'), []).append(ev)
    for wid, work in sorted(db['works'].items()):
        title = clean(work['title'])
        folder = 'works/' + wid + '/'
        if wid in dirty:
            lines = ['# ' + title, '', 'Aliases: ' + ', '.join(map(clean, work['aliases']))]
            for field in ('citation_key', 'doi'):
                if work.get(field):
                    lines.extend(['', field + ' · ' + clean(work[field])])
            for eid in work['entries']:
                e = db['entries'][eid]
                lines.extend(['', f"## {clean(e['role'])} · {clean(e['version'])} · r{e['revision']}", '',
                              f"{eid} · {e['format']} · {e['mode']}"])
                for field in ('markdown', 'blocks', 'original'):
                    if e.get(field):
                        dest = file_for(lib, e, e[field])
                        rel = os.path.relpath(dest, lib / folder).replace(os.sep, '/')
                        lines.append(f"- [{field}]({quote(rel)})")
                for note in e.get('notes', []):
                    lines.append(f'- [Note · {clean(Path(note).name)}](../../{quote(relative(note))})')
                for ev in active.get(eid, []):
                    lines.append('- ' + clean(ev['question']) + ' · ' + clean(ev['id']))
                    if ev['id'] not in replaced:
                        for issue in ev.get('pending', []):
                            lines.append('  - Open · ' + clean(issue))
            work['page'] = generated(lib, folder, lines)
        page = work.get('page')
        label = f'[{title}]({quote(relative(page))})' if page else title
        homepage.append(f"- {label} · {wid} · {len(work['entries'])}")
    for name, members in db['collections'].items():
        homepage.append('- ' + clean(name) + ' · ' + ', '.join(map(clean, members)))
    return generated(lib, '', homepage)


def mutate(project, callback):
    lib = project.resolve() / 'literature'
    with writer(lib):
        db = load_db(lib)
        before = {k: canonical(w) for k, w in db['works'].items()}
        previous = {k: canonical(v) for k, v in db['entries'].items()}
        old_events = {ev['id']: canonical(ev) for ev in db['evidence']}
        result = callback(lib, db)
        dirty = {k for k, w in db['works'].items() if before.get(k) != canonical(w)}
        dirty.update(e['work'] for k, e in db['entries'].items() if previous.get(k) != canonical(e))
        for ev in db['evidence']:
            if old_events.get(ev['id']) != canonical(ev) and ev.get('entry') in db['entries']:
                dirty.add(db['entries'][ev['entry']]['work'])
        if getattr(callback, 'refresh', False):
            dirty.update(db['works'])
        # Payload directories are immutable. Publish a single authoritative catalog.
        for wid in dirty:
            db['works'][wid].setdefault('page', 'works/' + wid + '/README.md')
        location = safe(lib, 'library.json')
        def save_changes():
            data = canonical(db) + b'\n'
            if not location.exists() or location.read_bytes() != data:
                atomic(location, data)
        save_changes()
        try:
            page = pages(lib, db, dirty)
            save_changes()
            if isinstance(result, dict):
                result['catalog'] = page or 'library.json'
        except (ValueError, OSError, KeyError, TypeError) as exc:
            if isinstance(result, dict):
                result['navigation_warning'] = f'{exc}. Run refresh.'
        return result

def legacy(project):
    path = safe(project, 'literature/index.json')
    if not path.exists():
        return {}
    data = read_json(path)
    if data.get('schema') != 1 or not isinstance(data.get('documents'), dict):
        raise ValueError('Unknown project index schema')
    return data['documents']


def discover(project, cache, key, record):
    if not re.fullmatch(KEY, key) or key != record.get('cache_id'):
        raise ValueError('Index key mismatch')
    local = record.get('local_directory')
    if local is not None:
        folder = safe(project, local)
        if folder.is_dir() and safe(folder, 'manifest.json').is_file():
            return folder, relative(local)
    return safe(cache, 'documents/' + key), None


def normalize(files):
    paths, seen = {}, set()
    for raw, h in files.items():
        name = relative(raw)
        if name.casefold() in seen or not re.fullmatch(SHA, h):
            raise ValueError('Ambiguous path or incorrect checksum')
        seen.add(name.casefold())
        paths[name] = h
    if not paths:
        raise ValueError('Empty manifest')
    return paths


def manifest(folder, key):
    m = read_json(safe(folder, 'manifest.json'))
    if (m.get('schema') != 1 or m.get('cache_id') != key or not re.fullmatch(KEY, key) or
            m.get('sha256') != key[:64] or not isinstance(m.get('parameters'), dict) or
            sha(json.dumps(m['parameters'], sort_keys=True).encode())[:16] != key[65:]):
        raise ValueError('Cache identity mismatch')
    if m.get('state') != 'done':
        raise ValueError('Local cache incomplete: ' + str(m.get('state')))
    files = normalize(m['files'])
    if 'source.pdf' in files and files['source.pdf'] != m['sha256']:
        raise ValueError('Source hash mismatch')
    return m, files


def read_verified(folder, name, files):
    data = safe(folder, name).read_bytes()
    if sha(data) != files[name]:
        raise ValueError('Checksum mismatch: ' + name)
    return data


def image_refs(markdown, blocks, images):
    """Use actual relative paths. Reject unsafe or missing references, never fetch URLs."""
    text = unquote((markdown + '\n' + json.dumps(blocks, ensure_ascii=False)).replace('\\/', '/'))
    inline = re.findall(r'!\[[^\]\n]*\]\(\s*<?([^)\n>]+)', markdown)
    inline += re.findall(r'<img\b[^>]*?\bsrc\s*=\s*["\x27]([^"\x27]+)', markdown, re.I)
    stack = [blocks]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            inline.extend(v for k, v in node.items() if k in ('img_path', 'image_path') and isinstance(v, str) and v)
            stack.extend(node.values())
    used = set()
    for link in inline:
        raw = unquote(re.split(r'\s+["\x27]', link.strip())[0].split('#')[0])
        if not raw or re.match(r'(?:https?:|data:)', raw, re.I):
            continue
        name = relative(raw.removeprefix('./'))
        if name not in images:
            raise ValueError('Missing image: ' + name)
        used.add(name)
    # Include references in nested table structures, HTML fragments and link definitions.
    used.update(p for p in images if p in text or p.rsplit('/', 1)[-1] in text)
    return used


def pdf_payload(project, cache, key, record, mode, audit=False):
    folder, local = discover(project, cache, key, record)
    m, files = manifest(folder, key)
    if audit:
        for name, value in files.items():
            if digest(safe(folder, name)) != value:
                raise ValueError('Checksum mismatch: ' + name)
    md = [relative(p) for p in m['markdown']]
    if len(md) != 1 or md[0] not in files or not md[0].endswith('full.md'):
        raise ValueError('Expected one registered full.md')
    prefix = md[0][:-len('full.md')]
    lists = [p for p in files if p.startswith(prefix) and p.endswith('_content_list.json')]
    if len(lists) != 1:
        raise ValueError('Expected one recognized content list')
    raw = read_verified(folder, md[0], files).decode('utf-8-sig')
    blocks = json.loads(read_verified(folder, lists[0], files))
    if not raw.strip() or not isinstance(blocks, list) or not all(isinstance(b, dict) for b in blocks):
        raise ValueError('Unsupported or empty reading data')
    imgs = {p[len(prefix):] for p in files if p.startswith(prefix) and re.search(IMAGE + '$', p, re.I)}
    used = image_refs(raw, blocks, imgs)
    in_place = local and mode == 'reading'
    payload = {}
    meta = dict(format='pdf', sha256=m['sha256'], cache_id=key, parameters=m['parameters'],
                markdown=None, blocks=None, original=None, file_count=len(files),
                parsed_pages_verified=False, block_count=len(blocks))
    if mode != 'reference':
        meta.update(markdown='full.md', blocks=lists[0][len(prefix):] if in_place else 'content_list.json')
        selected = {'full.md': md[0], meta['blocks']: lists[0]}
        if in_place:
            meta['in_place'] = relative(local + ('/' + prefix.rstrip('/') if prefix else ''))
        if mode == 'archive':
            used = imgs
            for p in files:
                if p.startswith(prefix) and p.endswith('.json') and p != lists[0]:
                    selected['structure/' + p[len(prefix):]] = p
        selected.update({p: prefix + p for p in sorted(used)})
        payload.update({rel: (safe(folder, p), files[p]) for rel, p in selected.items()})
    if mode == 'archive':
        meta['original'] = 'original.pdf'
        payload['original.pdf'] = original(folder, m, files)
    meta['parse_hash'] = sha(canonical({p: h for p, h in files.items() if p.startswith(prefix)
                                        and not p.endswith('.pdf') and not p.endswith('.zip')}))
    return meta, payload


def original(folder, m, files):
    for p, h in files.items():
        if h == m['sha256']:
            return safe(folder, p), h
    # Do not follow arbitrary absolute paths from imported manifests.
    member = (m.get('original') or {}).get('zip_member')
    if member and 'result.zip' in files:
        archive = safe(folder, 'result.zip')
        if digest(archive) == files['result.zip']:
            with zipfile.ZipFile(archive) as z:
                if z.getinfo(member).file_size <= 200 * 1024**2:
                    data = z.read(member)
                    if sha(data) == m['sha256']:
                        return data, m['sha256']
    raise ValueError('Verified original unavailable. Use reading mode or recover the original first.')


def work_slug(value):
    if not re.fullmatch(SLUG, value) or PureWindowsPath(value).is_reserved():
        raise ValueError('Use an ASCII slug for work, role and version')
    return value.lower()


def identity(db, meta, work, role, version, mode):
    # An explicit assignment wins. Otherwise reuse the exact parsed source.
    same = [e for e in db['entries'].values() if
            (e.get('cache_id') == meta.get('cache_id') if meta.get('cache_id') else
             e['sha256'] == meta['sha256'] and e['format'] == meta['format'])]
    if not work and same:
        if len({(e['work'], e['role'], e['version']) for e in same}) != 1:
            raise ValueError('Multiple assignments. Specify work, role and version.')
        work = same[0]['work']
        role, version = role or same[0]['role'], version or same[0]['version']
    wid = work_slug(work or ('w-' + meta['sha256'][:16]))
    role, version = work_slug(role or 'main'), work_slug(version or 'default')
    seed = [wid, role, version, meta['sha256'], meta.get('cache_id'), meta['parse_hash'],
            meta.get('page_map'), meta.get('code'), mode]
    eid = 'e-' + sha(canonical(seed))[:24]
    return eid, wid, role, version


def publish(lib, entry, payload):
    dest = safe(lib, entry['dir'])
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.build-', dir=dest.parent) as tmp:
            stage = Path(tmp) / 'material'
            stage.mkdir()
            for name, (src, value) in payload.items():
                if entry.get('in_place'):
                    if digest(src) != value:
                        raise ValueError('In-place checksum mismatch')
                    continue
                path = safe(stage, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(src, bytes):
                    path.write_bytes(src)
                else:
                    shutil.copyfile(src, path)
                if digest(path) != value:
                    raise ValueError('Source changed during copy: ' + name)
            (stage / 'source.json').write_bytes(canonical(entry) + b'\n')
            stage.rename(dest)
    else:
        saved = read_json(safe(dest, 'source.json'))
        if any(saved.get(k) != v for k, v in entry.items() if k != 'notes'):
            raise ValueError('Material collision. Existing directory was preserved.')
        for rel in entry['files']:
            checked(lib, entry, rel)


def put(lib, db, meta, payload, title, mode, work=None, role=None, version=None, notes=None):
    eid, wid, role, version = identity(db, meta, work, role, version, mode)
    if eid in db['entries']:
        current = db['entries'][eid]
        if meta.get('in_place') != current.get('in_place') or current['files'] != {k: v[1] for k, v in payload.items()}:
            raise ValueError('Conflicting project and cache locations. Existing entry retained.')
        for rel in current['files']:
            checked(lib, current, rel)
        if notes is not None:
            current['notes'] = notes
        return dict(action='reuse', entry=eid, work=wid)
    obj = db['works'].setdefault(wid, dict(title=title or wid, aliases=[], entries=[]))
    prior = [e['revision'] for e in db['entries'].values()
             if (e['work'], e['role'], e['version']) == (wid, role, version)]
    revision = max(prior, default=0) + 1
    directory = f'works/{wid}/{role}/{version}/r{revision}-{eid[2:10]}'
    entry = dict(meta, work=wid, role=role, version=version, revision=revision, mode=mode,
                 dir=directory, files={k: h for k, (_, h) in payload.items()}, notes=notes or [])
    publish(lib, entry, payload)
    db['entries'][eid] = entry
    obj['entries'].append(eid)
    return dict(action='link' if entry.get('in_place') else 'add', work=wid, entry=eid)


def register_pdf(project, cache, key, title):
    rec = legacy(project).get(key, {'cache_id': key})
    meta, payload = pdf_payload(project, cache, key, rec, 'reading')
    return mutate(project, lambda lib, db: put(lib, db, meta, payload, title or rec.get('title'), 'reading'))

def scan(args):
    docs = legacy(args.project)
    if args.only:
        docs = {k: docs.get(k, {'cache_id': k}) for k in dict.fromkeys(args.only)}
    if len(docs) != 1 and any(x is not None for x in
                              (args.work, args.title, args.role, args.version, args.pdf_start, args.print_start)):
        raise ValueError('Select one material with --only to assign a work, role, version or page mapping')
    lib = args.project / 'literature'
    links = note_links(lib)
    preview = args.command == 'plan'

    def run(lib, db):
        result = {'items': [], 'gaps': [], 'indexed': len(docs), 'dry_run': preview,
                  'unindexed_note_ids': sorted(set(links) - set(legacy(args.project)))}
        for key, rec in docs.items():
            try:
                meta, payload = pdf_payload(args.project, args.cache_root, key, rec, args.mode, audit=True)
                if args.pdf_start is not None or args.print_start is not None:
                    if not args.pdf_start or not args.print_start or min(args.pdf_start, args.print_start) < 1:
                        raise ValueError('Both page starts must be positive')
                    meta['page_map'] = {'pdf_start': args.pdf_start, 'print_start': args.print_start}
                title = args.title or rec.get('title') or key[:16]
                if preview:
                    eid, wid, _, _ = identity(db, meta, args.work, args.role, args.version, args.mode)
                    exists = eid in db['entries']
                    if exists:
                        for rel in db['entries'][eid]['files']:
                            checked(lib, db['entries'][eid], rel)
                    item = dict(action='reuse' if exists else ('link' if meta.get('in_place') else 'copy'),
                                entry=eid, work=wid)
                else:
                    item = put(lib, db, meta, payload, title, args.mode, args.work, args.role,
                               args.version, links.get(key, []))
                item.update(cache_id=key, title=title, files=len(payload), notes=links.get(key, []),
                            location='project' if meta.get('in_place') else 'cache')
                result['items'].append(item)
            except (KeyError, ValueError, OSError, TypeError, AttributeError, zipfile.BadZipFile) as exc:
                result['gaps'].append(dict(cache_id=key, problem=str(exc)))
        return result
    return run(lib, load_db(lib)) if preview else mutate(args.project, run)


def add(args):
    import formats
    path = Path(args.source).resolve(strict=True)
    if path.suffix.lower() == '.pdf':
        raise ValueError('Use reader.py for PDF, or import --only CACHE_ID for existing results')
    if not path.is_file():
        raise ValueError('Choose a regular file')
    h = digest(path)
    out = formats.extract(path)
    if digest(path) != h:
        raise ValueError('Material changed during extraction')
    md, blocks = out['markdown'].encode(), canonical(out['blocks'])
    fmt = out['format']
    meta = dict(format=fmt, sha256=h, cache_id=None, parse_hash=sha(canonical([sha(md), sha(blocks)])),
                original=None, markdown=None, blocks=None, metadata=out.get('metadata', {}),
                block_count=len(out['blocks']))
    if args.commit or args.code_path or args.repository:
        if not args.commit or not re.fullmatch('[0-9a-fA-F]{7,64}', args.commit) or not args.code_path:
            raise ValueError('Provide --commit HEX and --code-path relative/file')
        meta['code'] = {'commit': args.commit, 'path': relative(args.code_path), 'sha256': h,
                        'repository': args.repository, 'commit_verified': False}
    payload = {}
    if args.mode != 'reference':
        suffix = path.suffix.lower()
        if fmt in formats.CODE or fmt in ('html', 'htm', 'svg'):
            suffix = '.bin'
            meta['original_format'] = fmt
        meta.update(original='original' + suffix, markdown='full.md', blocks='content_list.json')
        payload = {meta['original']: (path, h), 'full.md': (md, sha(md)), 'content_list.json': (blocks, sha(blocks))}
    return mutate(args.project, lambda lib, db: put(lib, db, meta, payload, args.title or path.stem,
                                                   args.mode, args.work, args.role, args.version))


def lookup(args):
    lib = args.project / 'literature'
    db = load_db(lib)
    records = legacy(args.project)
    term = args.query.casefold()
    out = []
    known = set()
    for wid, w in db['works'].items():
        exact = term in (wid, w['title'].casefold(), w.get('doi', '').casefold(),
                         w.get('citation_key', '').casefold(), *(a.casefold() for a in w['aliases']))
        for eid in w['entries']:
            e = db['entries'][eid]
            key = e.get('cache_id')
            known.add(key)
            if not (exact or term in (eid, key) or term in w['title'].casefold()):
                continue
            item = {k: e.get(k) for k in ('role','version','revision','cache_id','mode','notes','page_map','code')}
            item.update(work=wid, title=w['title'], entry=eid, exact=exact or term in (eid, key),
                        doi=w.get('doi'), citation_key=w.get('citation_key'))
            if e.get('markdown'):
                try:
                    item['markdown'] = str(checked(lib, e, e['markdown']))
                except (ValueError, OSError) as exc:
                    item['gap'] = str(exc)
            out.append(item)
    hits = [k for k, v in records.items() if k not in known and (term == k or term in (v.get('title') or '').casefold())]
    hits += [r['cache_id'] for r in out if not r.get('markdown') and r['cache_id']]
    if re.fullmatch(KEY, term) and not out and term not in hits:
        hits.append(term)
    if hits:
        links = note_links(lib)
        for k in dict.fromkeys(hits):
            rec = records.get(k, {'cache_id': k})
            row = dict(cache_id=k, title=rec.get('title'), notes=links.get(k, []), exact=k == term)
            try:
                folder, local = discover(args.project, args.cache_root, k, rec)
                m, files = manifest(folder, k)
                md = relative(m['markdown'][0])
                read_verified(folder, md, files)
                row.update(markdown=str(safe(folder, md)), location='project' if local else 'cache')
            except (ValueError, KeyError, OSError, IndexError) as exc:
                row['gap'] = str(exc)
            out.append(row)
    return {'matches': sorted(out, key=lambda r: not r['exact'])}


def describe(args):
    def update(lib, db):
        w = db['works'][args.work]
        if not any((args.title, args.citation_key, args.doi)):
            raise ValueError('Provide a title, citation key or DOI')
        if args.doi and not re.fullmatch(r'10\.[0-9]{4,9}/[^\s?#\\]+', args.doi):
            raise ValueError('Use a bare DOI')
        if args.citation_key and not re.fullmatch(r'[\w:./+-]+', args.citation_key):
            raise ValueError('Invalid citation key')
        for key in ('title', 'citation_key', 'doi'):
            value = getattr(args, key)
            if value:
                if not value.strip():
                    raise ValueError('Blank metadata')
                w[key] = value.strip()
        return {'work': args.work, 'title': w['title'], 'doi': w.get('doi'), 'citation_key': w.get('citation_key')}
    return mutate(args.project, update)


def refresh(args):
    def update(lib, db):
        links = note_links(lib)
        for e in db['entries'].values():
            e['notes'] = links.get(e.get('cache_id'), [])
        return dict(works=len(db['works']), note_links=sum(len(v) for v in links.values()))
    update.refresh = True
    return mutate(args.project, update)


def parser(argv=None):
    options = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    options.add_argument('--project', type=Path, default=Path.cwd())
    options.add_argument('--cache-root', type=Path)
    p = argparse.ArgumentParser(description=__doc__, parents=[options], allow_abbrev=False)
    sub = p.add_subparsers(dest='command', required=True)
    for name, desc in [('plan', 'Audit registered PDFs offline without writing'),
                       ('import', 'Import verified caches into a project'),
                       ('add', 'Add a native local material')]:
        a = sub.add_parser(name, help=desc)
        a.set_defaults(handler=add if name == 'add' else scan)
        a.add_argument('--mode', choices=MODES, default='reading')
        for opt in ('work', 'title', 'role', 'version'):
            a.add_argument('--' + opt)
        if name == 'add':
            a.add_argument('source')
            a.add_argument('--commit')
            a.add_argument('--repository')
            a.add_argument('--code-path')
        else:
            a.add_argument('--only', action='append', metavar='CACHE_ID')
            a.add_argument('--pdf-start', type=int)
            a.add_argument('--print-start', type=int)
    a = sub.add_parser('lookup', help='Resolve a title, alias or cache ID locally')
    a.add_argument('query')
    a.set_defaults(handler=lookup)
    a = sub.add_parser('describe', help='Revise a title, DOI or bibliography key without changing identity')
    a.add_argument('work')
    a.add_argument('--title')
    a.add_argument('--doi')
    a.add_argument('--citation-key')
    a.set_defaults(handler=describe)
    sub.add_parser('refresh', help='Refresh note backlinks and generated navigation').set_defaults(handler=refresh)
    # Only the target operation needs its command module. Help lists every command.
    groups = {'discovery': ('read', 'search', 'reindex'),
              'evidence': ('alias', 'collection', 'record', 'history'),
              'portability': ('export', 'verify', 'zotero')}
    args = options.parse_known_args(argv)[1] if argv is not None else []
    requested = args[0] if args else None
    all_commands = requested not in sub.choices and not any(requested in names for names in groups.values())
    for module, names in groups.items():
        if all_commands or requested in names:
            __import__(module).add_commands(sub)
    return p


def cache_root(explicit):
    if explicit:
        return explicit.resolve()
    cfg = Path(__file__).resolve().parents[1] / 'config.json'
    name = os.environ.get('MINERU_CACHE_ROOT') or (read_json(cfg).get('cache_root') if cfg.exists() else None)
    return Path(name or Path.home() / 'Documents/Codex/MinerU-Library').expanduser().resolve()


def main():
    args = parser(sys.argv[1:]).parse_args()
    args.project = args.project.resolve()
    try:
        if not args.project.is_dir():
            raise ValueError('Project directory does not exist')
        if args.command in ('plan', 'import', 'lookup'):
            args.cache_root = cache_root(args.cache_root)
        result = args.handler(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if isinstance(result, dict) and (result.get('gaps') or result.get('ok') is False):
            return 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RuntimeError,
            ImportError, zipfile.BadZipFile) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
