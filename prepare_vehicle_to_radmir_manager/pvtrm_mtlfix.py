"""
Перенос параметров материалов из MTL донора (экспорт из Blender) в MTL после ZModeler.
Чистый текст, без Blender: ничего не импортируется в сцену, OBJ не пересобирается.

Что делает fix(donor, zm_obj):
  1. Находит MTL донора (по mtllib в OBJ или <имя>.mtl рядом; можно указать сам .mtl) и MTL файла после ZModeler.
  2. Для каждого материала из ZM ищет такой же материал в доноре по ключу имени и берёт из донора все его строки
     (Kd, Ns, Ks, Ke, d, illum, map_*, refl ...). Имя материала остаётся таким, как его записал ZModeler,
     поэтому usemtl в OBJ по-прежнему совпадают. Материалы без пары остаются как были.
  3. Пишет <имя>_fixed.mtl и копию <имя>_fixed.obj (единственное отличие от оригинала - строка mtllib).

Если по имени пары нет (имена испорчены ZM / DFF), материал ищется по текстуре и набору флагов (prim/sec, env:N, spec, trans, FL...) - порядок флагов не важен.

Ключ имени: всё кроме букв и цифр считается подчёркиванием, регистр не важен, суффикс .001 отбрасывается:
'Matte: 99000000 [env:4,spec,trans]', 'Matte:_99000000_[env:4,spec,trans]' и 'Matte__99000000__env_4_spec_trans_' - один ключ.
"""

import os
import re

_KEY_RE = re.compile(r"[^0-9A-Za-z]")
_SUFFIX_RE = re.compile(r"\.\d{3,}$")
FIXED_SUFFIX = "_fixed"


def match_key(name):
    name = _SUFFIX_RE.sub("", (name or "").strip())
    return _KEY_RE.sub("_", name).lower()


def normalize_name(name):
    """Matte__99000000__env_4_spec_trans_ -> Matte: 99000000 [env:4,spec,trans]; leftflash__spec_trans_ -> leftflash [spec,trans]."""
    if "__" not in name:
        return name
    prefix, remainder = name.split("__", 1)
    remainder = remainder.rstrip("_")
    if "__" in remainder:
        code_part, prop_part = remainder.split("__", 1)
        code_part = code_part.replace("_", "")
    else:
        code_part, prop_part = None, remainder
    tokens = prop_part.split("_")
    props, i = [], 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "env" and i + 1 < len(tokens) and tokens[i + 1].isdigit():
            props.append("env:%s" % tokens[i + 1])
            i += 2
        else:
            if tok:
                props.append(tok)
            i += 1
    result = "%s: %s" % (prefix, code_part) if code_part else prefix
    if props:
        result += " [" + ",".join(props) + "]"
    return result


def _head_mtllib(obj_path, limit=2000):
    """Имя из первой строки mtllib в начале OBJ или None."""
    with open(obj_path, "rb") as f:
        for i, raw in enumerate(f):
            if i > limit:
                break
            line = raw.decode("latin-1").strip()
            if line.lower().startswith("mtllib") and (len(line) == 6 or line[6] in " \t"):
                return line[6:].strip().strip('"')
    return None


def find_mtl_for_obj(obj_path):
    """MTL, на который ссылается OBJ (mtllib), иначе <имя>.mtl рядом. None, если не найден."""
    folder = os.path.dirname(obj_path)
    name = _head_mtllib(obj_path)
    if name:
        for cand in (os.path.join(folder, name), os.path.join(folder, re.split(r"[\\/]+", name)[-1])):
            if os.path.isfile(cand):
                return cand
    cand = os.path.splitext(obj_path)[0] + ".mtl"
    return cand if os.path.isfile(cand) else None


def _read_latin1(path):
    with open(path, "rb") as f:
        return f.read().decode("latin-1")      # latin-1 сохраняет байты как есть (в том числе кириллицу в именах)


def parse_blocks(text):
    """(строки до первого newmtl, [{'name', 'lines'}]); lines содержат исходные переводы строк."""
    header, blocks, cur = [], [], None
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s.lower().startswith("newmtl") and (len(s) == 6 or s[6] in " \t"):
            cur = {"name": s[6:].strip(), "lines": [line]}
            blocks.append(cur)
        elif cur is None:
            header.append(line)
        else:
            cur["lines"].append(line)
    return header, blocks


# ---- Сопоставление по текстуре и набору флагов (когда имена испорчены ZM / DFF и точного совпадения нет) ----
_BRACKET_RE = re.compile(r"\[([^\]]*)\]")
_FLAG_TOKENS = {"prim", "sec", "spec", "trans", "fl", "fr", "rl", "rr"}


def _name_flags(name):
    """Набор флагов из имени материала БЕЗ учёта порядка: {'prim','env:4','spec',...}.
    Понимает 'x [prim,env:4,spec]', 'x_[spec,trans]', 'x__prim_env_4_spec_' и 'zm_'-префикс."""
    name = _SUFFIX_RE.sub("", (name or "").strip())
    m = _BRACKET_RE.search(name)
    if m:
        toks = [t.strip().lower() for t in m.group(1).split(",") if t.strip()]
    elif "__" in name:
        norm = normalize_name(name)
        m = _BRACKET_RE.search(norm)
        toks = [t.strip().lower() for t in m.group(1).split(",") if t.strip()] if m else []
    else:
        toks = []
    return frozenset(toks)


def _name_base(name):
    """Имя без флагов, без zm_ и .001, в виде ключа."""
    name = _SUFFIX_RE.sub("", (name or "").strip())
    if _BRACKET_RE.search(name):
        name = _BRACKET_RE.sub("", name)
    elif "__" in name:
        name = name.split("__", 1)[0]
    name = _KEY_RE.sub("_", name).lower().strip("_")
    return name[3:] if name.startswith("zm_") else name


def _block_info(block):
    """(ключ текстуры или цвета, имя-основа, флаги) для блока MTL."""
    tex = None
    kd = None
    for line in block["lines"][1:]:
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        k = parts[0].lower()
        if k == "map_kd" and tex is None:
            path = parts[1].strip().replace("\\", "/")
            tex = os.path.splitext(path.split("/")[-1])[0].lower()
        elif k == "kd" and kd is None:
            try:
                kd = tuple(round(float(x), 1) for x in parts[1].split()[:3])
            except ValueError:
                pass
    key = tex if tex else ("kd:%s" % (kd,) if kd is not None else "")
    return key, _name_base(block["name"]), _name_flags(block["name"])


def _fuzzy_pick(info, candidates, used):
    """Лучший материал донора для (tex, base, flags): сначала с тем же набором флагов, потом самый близкий по флагам.
    Возвращает (ключ донора, точно_ли_по_флагам) или (None, False)."""
    tex, base, flags = info
    pool = [c for c in candidates if c[1][0] == tex and tex]
    if not pool:
        return None, False

    def score(c):
        cflags = c[1][2]
        return (len(flags & cflags) * 2 - len(flags ^ cflags),   # близость набора флагов
                c[1][1] == base,                                  # то же имя-основа
                c[0] not in used)                                 # ещё не занят
    best = max(pool, key=score)
    return best[0], best[1][2] == flags


def transfer(donor_text, zm_text):
    """Возвращает (новый текст MTL, отчёт). Отчёт: matched, fuzzy (пары не по имени), missing (нет в доноре), unused (есть в доноре, нет в ZM).
    Сначала ищется материал с тем же именем; если не нашёлся - по текстуре и набору флагов (порядок флагов не важен)."""
    nl = "\r\n" if "\r\n" in zm_text[:4096] else "\n"
    _dh, donor_blocks = parse_blocks(donor_text)
    zm_header, zm_blocks = parse_blocks(zm_text)

    donor_map = {}
    for b in donor_blocks:
        donor_map.setdefault(match_key(b["name"]), b)
    donor_info = [(k, _block_info(b)) for k, b in donor_map.items()]

    # проход 1: точные совпадения по имени (занимают материалы донора первыми)
    pairs = {}
    used = set()
    for i, b in enumerate(zm_blocks):
        key = match_key(b["name"])
        if key in donor_map:
            pairs[i] = (key, False)
            used.add(key)
    # проход 2: остальные - по текстуре и флагам
    for i, b in enumerate(zm_blocks):
        if i in pairs:
            continue
        info = _block_info(b)
        if not info[0] or b["name"].lower().startswith("default_material"):
            continue
        key, exact = _fuzzy_pick(info, donor_info, used)
        if key is not None:
            pairs[i] = (key, not exact)
            used.add(key)

    out = list(zm_header)
    matched, fuzzy, missing = [], [], []
    renames, taken = {}, set()
    for i, b in enumerate(zm_blocks):
        if i not in pairs:
            lines = list(b["lines"])
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += nl
            out += lines
            missing.append(b["name"])
            continue
        key, is_fuzzy = pairs[i]
        donor = donor_map[key]
        body = [l.rstrip("\r\n") for l in donor["lines"][1:]]
        while body and not body[-1].strip():
            body.pop()
        new_name = normalize_name(_SUFFIX_RE.sub("", donor["name"].strip()))
        if new_name in taken or not new_name:
            new_name = b["name"]
        taken.add(new_name)
        if new_name != b["name"]:
            renames[b["name"]] = new_name
        out.append("newmtl " + new_name + nl)      # красивое имя; usemtl в OBJ переписываются в rewrite_obj
        out += [l + nl for l in body]
        out.append(nl)
        matched.append(b["name"])
        if is_fuzzy:
            fuzzy.append("%s  ->  %s" % (b["name"], donor["name"]))
    unused = [d["name"] for k, d in donor_map.items() if k not in used]
    return "".join(out), {"matched": matched, "fuzzy": fuzzy, "missing": missing, "unused": unused, "renames": renames}


def rewrite_obj(src, dst, mtl_name, progress=None, renames=None):
    """Копия OBJ, где строка mtllib указывает на mtl_name. Остальное побайтно как есть."""
    size = os.path.getsize(src) or 1
    done = 0
    last_step = -1
    replaced = False
    has_lib = _head_mtllib(src) is not None
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        if not has_lib:
            fo.write(("mtllib " + mtl_name + "\n").encode("utf-8"))
            replaced = True
        for raw in fi:
            done += len(raw)
            if not replaced and raw[:6].lower() == b"mtllib" and (len(raw) == 6 or raw[6:7] in b" \t\r\n"):
                eol = b"\r\n" if raw.endswith(b"\r\n") else b"\n"
                raw = b"mtllib " + mtl_name.encode("utf-8") + eol
                replaced = True
            if renames and raw[:6] == b"usemtl" and raw[6:7] in (b" ", b"\t"):
                body = raw[6:].strip().decode("latin-1")
                new = renames.get(body)
                if new is not None:
                    eol = b"\r\n" if raw.endswith(b"\r\n") else b"\n"
                    raw = b"usemtl " + new.encode("latin-1", "replace") + eol
            fo.write(raw)
            if progress is not None:
                step = int(done * 20 / size)
                if step != last_step:
                    last_step = step
                    progress(done / size)


def fix(donor_path, zm_obj, progress=None):
    """Главная функция. donor_path: OBJ из Blender или сам его .mtl; zm_obj: OBJ после ZModeler.
    Возвращает словарь: out_obj, out_mtl, donor_mtl, zm_mtl, matched, missing, unused. Ошибки - ValueError."""
    if not os.path.isfile(zm_obj):
        raise ValueError("Не найден OBJ после ZModeler: %s" % zm_obj)
    if donor_path.lower().endswith(".mtl"):
        donor_mtl = donor_path if os.path.isfile(donor_path) else None
    else:
        donor_mtl = find_mtl_for_obj(donor_path) if os.path.isfile(donor_path) else None
    if donor_mtl is None:
        raise ValueError("Не найден MTL донора (укажите OBJ из Blender или его .mtl): %s" % donor_path)
    zm_mtl = find_mtl_for_obj(zm_obj)
    if zm_mtl is None:
        raise ValueError("Не найден MTL файла после ZModeler: %s" % zm_obj)

    folder = os.path.dirname(zm_obj)
    stem = os.path.splitext(os.path.basename(zm_obj))[0]
    if stem.endswith(FIXED_SUFFIX):
        raise ValueError("Выбран уже обработанный файл (%s): укажите OBJ после ZModeler" % os.path.basename(zm_obj))
    out_obj = os.path.join(folder, stem + FIXED_SUFFIX + ".obj")
    out_mtl = os.path.join(folder, stem + FIXED_SUFFIX + ".mtl")

    new_text, report = transfer(_read_latin1(donor_mtl), _read_latin1(zm_mtl))
    if not report["matched"]:
        raise ValueError("Ни один материал не совпал по имени с донором: это точно тот же файл?")
    with open(out_mtl, "wb") as f:
        f.write(new_text.encode("latin-1"))
    rewrite_obj(zm_obj, out_obj, os.path.basename(out_mtl), progress, report.get("renames"))
    report.update(out_obj=out_obj, out_mtl=out_mtl, donor_mtl=donor_mtl, zm_mtl=zm_mtl)
    return report


def build_log(rep):
    lines = ["Донор MTL:  %s" % rep["donor_mtl"], "ZM MTL:     %s" % rep["zm_mtl"],
             "Создано:    %s" % rep["out_obj"], "            %s" % rep["out_mtl"], "",
             "ПЕРЕНЕСЕНО (%d)" % len(rep["matched"])]
    lines += ["  " + n for n in rep["matched"]]
    if rep.get("fuzzy"):
        lines += ["", "НАЙДЕНЫ ПО ТЕКСТУРЕ, НО НАБОР ФЛАГОВ ОТЛИЧАЕТСЯ (%d) - проверь" % len(rep["fuzzy"])] + ["  " + n for n in rep["fuzzy"]]
    if rep["missing"]:
        lines += ["", "НЕТ В ДОНОРЕ, ОСТАЛИСЬ КАК ПОСЛЕ ZM (%d)" % len(rep["missing"])] + ["  " + n for n in rep["missing"]]
    if rep["unused"]:
        lines += ["", "ЕСТЬ В ДОНОРЕ, НЕТ В ФАЙЛЕ ПОСЛЕ ZM (%d)" % len(rep["unused"])] + ["  " + n for n in rep["unused"]]
    return lines
