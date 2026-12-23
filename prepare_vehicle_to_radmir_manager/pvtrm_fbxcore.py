"""Чистая логика без bpy: достаёт вшитые текстуры (Video -> Content) из FBX, бинарного и ASCII."""
import base64
import os
import re
import struct

BIN_MAGIC = b"Kaydara FBX Binary  \x00"
_ARRAY_SIZE = {b"f": 4, b"d": 8, b"l": 8, b"i": 4, b"b": 1}
_SCALAR_SIZE = {b"Y": 2, b"C": 1, b"I": 4, b"F": 4, b"D": 8, b"L": 8}
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _decode(raw):
    for enc in ("utf-8", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin1")


def _parse_node(data, pos, wide):
    if wide:
        end, nprops, plen, nlen = struct.unpack_from("<QQQB", data, pos)
        hdr = 25
    else:
        end, nprops, plen, nlen = struct.unpack_from("<IIIB", data, pos)
        hdr = 13
    if end == 0:
        return None, pos + hdr
    name = data[pos + hdr:pos + hdr + nlen].decode("latin1")
    p = pos + hdr + nlen
    props_end = p + plen
    props = []
    for _ in range(nprops):
        t = data[p:p + 1]
        p += 1
        if t in _SCALAR_SIZE:
            size = _SCALAR_SIZE[t]
            props.append(struct.unpack_from("<q", data[p:p + size].ljust(8, b"\0"))[0] if t == b"L" else None)
            p += size
        elif t in _ARRAY_SIZE:
            length, enc, clen = struct.unpack_from("<III", data, p)
            p += 12 + (clen if enc == 1 else length * _ARRAY_SIZE[t])
            props.append(None)
        elif t in (b"S", b"R"):
            (length,) = struct.unpack_from("<I", data, p)
            p += 4
            blob = data[p:p + length]
            p += length
            props.append(_decode(blob) if t == b"S" else bytes(blob))
        else:
            raise ValueError("Неизвестный тип свойства FBX: %r" % t)
    p = props_end
    children = []
    while p < end:
        child, p = _parse_node(data, p, wide)
        if child is None:
            break
        children.append(child)
    return (name, props, children), end


def _parse_binary(data):
    (version,) = struct.unpack_from("<I", data, 23)
    wide = version >= 7500
    pos = 27
    nodes = []
    while pos + (25 if wide else 13) <= len(data):
        node, pos = _parse_node(data, pos, wide)
        if node is None:
            break
        nodes.append(node)
    return nodes


def _find(children, name):
    for node in children:
        if node[0] == name:
            return node
    return None


def _first_str(node):
    if node:
        for prop in node[1]:
            if isinstance(prop, str):
                return prop
    return ""


def _videos_binary(data):
    out = []
    objects = _find(_parse_binary(data), "Objects")
    if not objects:
        return out
    for node in objects[2]:
        if node[0] != "Video":
            continue
        name = ""
        for prop in node[1]:
            if isinstance(prop, str):
                name = prop.split("\x00\x01")[0]
                break
        content = b""
        content_node = _find(node[2], "Content")
        if content_node:
            for prop in content_node[1]:
                if isinstance(prop, (bytes, bytearray)):
                    content = bytes(prop)
        path = _first_str(_find(node[2], "Filename")) or _first_str(_find(node[2], "RelativeFilename"))
        rel = _first_str(_find(node[2], "RelativeFilename"))
        out.append({"name": name, "path": path, "relative": rel, "content": content})
    return out


def _videos_ascii(text):
    out = []
    for m in re.finditer(r'Video:\s*\d+,\s*"([^"]*)",\s*"Clip"\s*\{', text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            c = text[i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            i += 1
        block = text[m.end():i]
        fn = re.search(r'\bFilename:\s*"([^"]*)"', block)
        rel = re.search(r'RelativeFilename:\s*"([^"]*)"', block)
        ct = re.search(r'Content:\s*(?:,\s*)?"([^"]*)"', block)
        content = b""
        if ct and ct.group(1).strip():
            try:
                content = base64.b64decode(re.sub(r"\s+", "", ct.group(1)))
            except ValueError:
                content = b""
        out.append({"name": m.group(1).split("::")[-1], "path": fn.group(1) if fn else "",
                    "relative": rel.group(1) if rel else "", "content": content})
    return out


def read_videos(fbx_path):
    with open(fbx_path, "rb") as f:
        data = f.read()
    if data.startswith(BIN_MAGIC):
        try:
            return _videos_binary(data)
        except (struct.error, IndexError, ValueError) as e:
            raise ValueError("FBX повреждён или обрезан: %s" % e)
    head = data[:200].decode("latin1")
    if "FBX" in head:
        return _videos_ascii(data.decode("utf-8", "replace"))
    raise ValueError("Это не FBX файл")


def _sniff_ext(blob):
    if blob.startswith(b"\x89PNG"):
        return ".png"
    if blob.startswith(b"\xff\xd8"):
        return ".jpg"
    if blob.startswith(b"DDS "):
        return ".dds"
    if blob.startswith(b"BM"):
        return ".bmp"
    if blob.startswith(b"GIF8"):
        return ".gif"
    if blob[:4] in (b"II*\x00", b"MM\x00*"):
        return ".tif"
    return ".bin"


def _clean_name(video):
    raw = video["path"] or video["relative"]
    base = os.path.basename(raw.replace("\\", "/")) if raw else ""
    base = _BAD_CHARS.sub("_", base).strip(" .")
    if not base:
        base = _BAD_CHARS.sub("_", video["name"] or "texture").strip(" .") or "texture"
    if not os.path.splitext(base)[1]:
        base += _sniff_ext(video["content"])
    return base


def extract(fbx_path, out_dir):
    """Возвращает {'extracted': [(имя, байт)], 'skipped': [(имя, путь)], 'out_dir': ...}."""
    videos = read_videos(fbx_path)
    extracted, skipped, used = [], [], {}
    for video in videos:
        if not video["content"]:
            skipped.append((video["name"], video["path"] or video["relative"]))
            continue
        os.makedirs(out_dir, exist_ok=True)
        name = _clean_name(video)
        stem, ext = os.path.splitext(name)
        key = name.lower()
        if key in used:
            used[key] += 1
            name = "%s_%d%s" % (stem, used[key], ext)
        else:
            used[key] = 0
        with open(os.path.join(out_dir, name), "wb") as f:
            f.write(video["content"])
        extracted.append((name, len(video["content"])))
    return {"extracted": extracted, "skipped": skipped, "out_dir": out_dir, "total": len(videos)}


def build_log(fbx_path, rep):
    lines = ["FBX: " + fbx_path, "Папка: " + rep["out_dir"],
             "Всего Video-узлов: %d" % rep["total"], "", "Извлечено: %d" % len(rep["extracted"])]
    lines += ["  %s (%d КБ)" % (n, max(1, s // 1024)) for n, s in rep["extracted"]]
    lines += ["", "Не вшито (в FBX только путь): %d" % len(rep["skipped"])]
    lines += ["  %s -> %s" % (n, p) for n, p in rep["skipped"]]
    return lines
