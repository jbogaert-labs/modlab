"""Beheer van zipmanifest.user.xml in de game-root.

De FH6 ZipLoader (wevtapi.dll) laadt ALLEEN zips uit mediapc die in dit bestand staan.
Per zip: path (kleine letters), priority, dirstart = offset centrale directory,
dirsize = grootte centrale directory + 22 (EOCD), direntries = aantal bestanden.
"""
import re
import struct
import sys


def entry(zip_path, rel_game_path, priority=80):
    d = open(zip_path, 'rb').read()
    e = d.rfind(b'PK\x05\x06')
    if e < 0:
        raise ValueError(f'{zip_path}: geen zip')
    n, size, off = struct.unpack_from('<HII', d, e + 10)
    p = ('game:\\' + rel_game_path.replace('/', '\\')).lower()
    return p, (f'  <Zip version="1" path="{p}" priority="{priority}" dirstart="{off}" '
               f'dirsize="{size + 22}" direntries="{n}" />')


EMPTY = '<?xml version="1.0" encoding="utf-8"?>\r\n<ZipFiles version="1">\r\n</ZipFiles>\r\n'
_ZIP = re.compile(r'<Zip\b[^>]*?/>|<Zip\b[^>]*>\s*</Zip>', re.I)
_PATH = re.compile(r"""\bpath\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_COMMENT = re.compile(r'<!--.*?(?:-->|\Z)', re.S)


def _path_of(element):
    m = _PATH.search(element)
    return (m.group(1) if m.group(1) is not None else m.group(2)).lower() if m else None


def hide_comments(text):
    """XML-commentaar vervangen door een merkje: een <Zip> daarin telt niet mee, de game leest die ook niet.
    -> (tekst, functie die het commentaar letterlijk terugzet)"""
    kept = []

    def hide(m):
        kept.append(m.group(0))
        return f'\0{len(kept) - 1}\0'
    return _COMMENT.sub(hide, text), lambda t: re.sub(r'\0(\d+)\0', lambda m: kept[int(m.group(1))], t)


def opened(text):
    """Leeg bestand -> een leeg manifest; <ZipFiles ... /> -> <ZipFiles ...> + </ZipFiles>. Verder ongewijzigd."""
    if not text.strip():
        return EMPTY
    if '</ZipFiles>' not in text:
        nl = '\r\n' if '\r\n' in text else '\n'
        text = re.sub(r'<ZipFiles\b([^>]*?)\s*/>', lambda m: f'<ZipFiles{m.group(1)}>{nl}</ZipFiles>', text, count=1)
    return text


def edit(text, add=(), remove=()):
    """Eén plek voor elke wijziging van het manifest. add = [(pad, regel)], remove = [pad].

    Een bestaande regel met hetzelfde pad (hoofdletters tellen niet) wordt op zijn plaats vervangen, dubbele regels
    voor dat pad verdwijnen, nieuwe komen vlak voor </ZipFiles>. Al het andere, ook commentaar en de regeleinden, blijft
    letterlijk staan. -> (tekst, toegevoegd, bijgewerkt). ValueError als er geen <ZipFiles> in staat."""
    text, show_comments = hide_comments(text)
    text = opened(text)
    cr = '\r' if '\r\n' in text else ''
    new = {p.lower(): l.rstrip('\r\n') for p, l in add}
    drop = {p.lower() for p in remove} - set(new)
    added = changed = 0
    out, seen = [], set()
    for line in text.split('\n'):
        found = _ZIP.findall(line)
        hits = [e for e in found if _path_of(e) in new or _path_of(e) in drop]
        if not hits:
            out.append(line)
            continue
        alone = len(found) == 1 and line.strip() == found[0]
        for e in hits:
            p = _path_of(e)
            repl = ''
            if p in new and p not in seen:
                seen.add(p)
                repl = new[p].strip()
                changed += repl != e
                if alone and repl != e:
                    line = new[p] + cr
                    continue
                if repl == e:
                    continue
            line = '' if alone else line.replace(e, repl, 1)
        if line.strip():
            out.append(line)
    todo = [new[p] + cr for p in new if p not in seen]
    if todo:
        end = max((i for i, l in enumerate(out) if '</ZipFiles>' in l), default=None)
        if end is None:
            raise ValueError('zipmanifest.user.xml heeft geen </ZipFiles>: herstel het bestand eerst')
        before = out[end].split('</ZipFiles>')[0]
        if before.strip():      # alles op één regel: </ZipFiles> naar een eigen regel
            out[end:end + 1] = [before + cr, out[end][len(before):]]
            end += 1
        out[end:end] = todo
        added = len(todo)
    return show_comments('\n'.join(out)), added, changed


def edit_bytes(raw, add=(), remove=()):
    """edit() op de ruwe bytes van het bestand (None = nog geen manifest): behoudt een BOM en bytes die geen UTF-8 zijn."""
    raw = raw or b''
    bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
    new, added, changed = edit(raw.decode('utf-8-sig', 'surrogateescape'), add, remove)
    return bom + new.encode('utf-8', 'surrogateescape'), added, changed


def merge(manifest_text, entries):
    """Vervang/voeg toe. entries = [(path, line)]."""
    return edit(manifest_text, entries)[0]


def apply_bytes(raw, entries):
    """Zelfde als merge, maar op de ruwe bytes van het bestand. -> (nieuwe bytes, toegevoegd, bijgewerkt)."""
    return edit_bytes(raw, entries)


def remove(manifest_text, paths):
    return edit(manifest_text, (), paths)[0]


if __name__ == '__main__':
    # gebruik: zipmanifest.py <manifest> <uit> add|remove <lokale_zip=mediapc/audio/enginesynth/naam.zip> ...
    man, out, mode = sys.argv[1:4]
    t = open(man, encoding='utf-8-sig', newline='').read()
    if mode == 'add':
        ents = []
        for a in sys.argv[4:]:
            local, rel = a.rsplit('=', 1)
            ents.append(entry(local, rel))
        t = merge(t, ents)
    else:
        t = remove(t, [('game:\\' + a.replace('/', '\\')).lower() for a in sys.argv[4:]])
    open(out, 'w', encoding='utf-8', newline='').write(t)
    print(f'{mode}: {len(sys.argv) - 4} zips -> {out}')
