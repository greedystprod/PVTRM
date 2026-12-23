# pvtrm_check: проверка модели перед экспортом в игру (материалы, текстуры, флаги, env).
import os
import re
import bpy
from bpy.types import Panel, Operator

from .pvtrm_general import (
    get_textures_dir, get_temp_textures_dir, get_texture_extension,
    get_env_texture, get_env_texture_special,
    clean_material_key, used_mesh_materials, material_image_nodes,
    material_base_images, write_log,
    CARBON_COLOR_ENV, CARBON_COLOR_NOENV,
)
from .pvtrm_mesh import dedup_name

LOG_NAME = "PVTRM_CHECK"

# ---------------------------------------------------------------------------
# Правила имён материалов: "<имя> [флаг,флаг,env:N]", флаги ставятся кнопками
# "Список суффиксов для материала" (панель GTA Material Tools во вкладке Material).
# ---------------------------------------------------------------------------

# Наборы флагов, которые получаются от кнопок Glass / Alpha / Base / Primary / Secondary / Lights / Chrome / Alum / Mirror
PRESET_FLAGS = (
    {'spec', 'trans', 'env:4'},    # Glass
    {'spec', 'trans'},             # Alpha
    {'spec'},                      # Base
    {'prim', 'spec', 'env:4'},     # Primary with ENV
    {'prim', 'spec'},              # Primary no gloss
    {'sec', 'spec', 'env:4'},      # Secondary with ENV
    {'sec', 'spec'},               # Secondary no gloss
    {'spec', 'fl'}, {'spec', 'fr'}, {'spec', 'rl'}, {'spec', 'rr'},   # Lights
    {'spec', 'env:7'},             # Chrome
    {'spec', 'env:3'},             # Alum
    {'spec', 'env:3', 'sec'},      # Alum Sec
    {'spec', 'env:20'},            # Mirror (кнопка)
    {'spec', 'env:19'},            # Mirror (стандарт для зеркал)
)
# Слова в имени материала, по которым это резина (блик spec не нужен)
RUBBER_WORDS = ("tire", "tyre", "rubber", "rezin", "резин")

# Палетки без блика: spec у них не требуется никогда
NOSPEC_PALETTES = {"palette_2nospec", "palette_2zero", "palette_2_zero"}

KNOWN_SIMPLE_FLAGS = {'spec', 'trans', 'prim', 'sec', 'fl', 'fr', 'rl', 'rr'}
KNOWN_ENV_INDEXES = {3, 4, 7, 19, 20}
ENV_SPECIAL_INDEX = 7           # env:7 использует env_texture_special, остальные - env_texture

# Категории (для группировки в логе и на панели)
CAT_TEX = "Материалы без текстур"
CAT_FILES = "Файлы текстур"
CAT_FLAGS = "Материалы без флагов / индексов в [ ]"
CAT_PRESET = "Настроены не по кнопкам скрипта"
CAT_ENV = "Env (отражения)"
CAT_NAMEMATCH = "Имя материала не совпадает с текстурой"
CAT_MISC = "Имена и слоты"
CAT_CLEAN = "Лишнее: ноды, неиспользуемые материалы"
CAT_MESH = "Меши: UV, имена, слоты"
CATEGORIES = (CAT_NAMEMATCH, CAT_TEX, CAT_FILES, CAT_FLAGS, CAT_PRESET, CAT_ENV, CAT_MISC, CAT_CLEAN, CAT_MESH)

# Какой этап подготовки стоит за категорией (подсказка, что нажать)
CAT_STAGE = {
    CAT_NAMEMATCH: "Rename as texture / переименовать материал или текстуру",
    CAT_TEX: "Load VEHICLE TEX / Load TEMP TEX",
    CAT_FILES: "перепривязать или вернуть файл текстуры",
    CAT_FLAGS: "Список суффиксов (Glass / Base / Primary ...)",
    CAT_PRESET: "кнопки суффиксов, Glass / Alpha, Rename ALPHA",
    CAT_ENV: "Add texture ENV",
    CAT_MISC: "Fix active mat / Merge mat names",
    CAT_CLEAN: "Reset all matkaps / Delete mats-scene",
    CAT_MESH: "Fix 3ds max mesh names / UV maps / Merge mat slots",
}

# Стандартные имена деталей GTA SA - запасной список. Рабочий берётся из настроек Better OBJ (gta_mesh_names).
# Имя меша должно быть одним из них или начинаться с него + "_" (door_lf_ok, wheel_lf, bump_front_ok_alpha ...).
GTA_MESH_NAMES = (
    "chassis", "interior", "dashboard", "central_console", "st_column", "st_wheel",
    "seats_f", "seatbelt_f", "seats_m", "seats_r", "seatbelt_r", "rollcage", "doorsill",
    "trunkbay", "enginebay", "engineblock", "exhaustpipe", "undercarriage", "lights",
    "exhpipe", "exhaust", "suspension", "misc",
    "bonnet_ok", "bonnet_dam", "boot_ok", "boot_dam", "bump_front_ok", "bump_front_dam", "bump_rear_ok", "bump_rear_dam",
    "door_lf_ok", "door_lf_dam", "door_lr_ok", "door_lr_dam", "door_rf_ok", "door_rf_dam", "door_rr_ok", "door_rr_dam",
    "windscreen_ok", "windscreen_dam", "wheel", "chassis_vlo",
)


def gta_mesh_names():
    """Список имён GTA: берётся из настроек Better OBJ (порядок иерархии), если аддон включён, иначе GTA_MESH_NAMES."""
    try:
        prefs = bpy.context.preferences.addons["better_obj_io"].preferences
        names = tuple(i.name.strip().lower() for i in prefs.hierarchy_order if i.name.strip())
        if names:
            return names
    except Exception:
        pass
    return GTA_MESH_NAMES


def gta_mesh_base(obj_name):
    """Ключ из списка имён GTA, под который подходит имя меша, или None."""
    n = obj_name.lower()
    if "." in n and n.rsplit(".", 1)[-1].isdigit():
        n = n.rsplit(".", 1)[0]
    for base in sorted(gta_mesh_names(), key=len, reverse=True):
        if n == base or n.startswith(base + "_") or n.startswith(base + "-"):
            return base
    return None


def is_alpha_material(mat):
    """Материал с прозрачностью: флаг trans, не OPAQUE или затронутая Alpha."""
    if "trans" in mat.name.lower():
        return True
    if getattr(mat, "blend_method", 'OPAQUE') != 'OPAQUE':
        return True
    if mat.use_nodes and mat.node_tree is not None:
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        sock = bsdf.inputs.get('Alpha') if bsdf is not None else None
        if sock is not None and not sock.is_linked and sock.default_value < 0.9995:
            return True
    return False


ERROR, WARN, INFO = 'ERROR', 'WARNING', 'INFO'
LEVEL_LABEL = {ERROR: "ОШИБКА", WARN: "ВНИМАНИЕ", INFO: "инфо"}

_BRACKET_RE = re.compile(r"\[([^\]]*)\]")

# Результат последней проверки (для панели): список (уровень, категория, материал, текст)
_LAST = {"issues": [], "materials": 0, "objects": 0, "done": False}


# True, если в проверяемых материалах есть palette со spec: тогда palette без spec - это задумано, не ругаемся
_PALETTE_HAS_SPEC = False


def _is_palette_key(key_name):
    return key_name.startswith("palette")


def _base_color_255(mat):
    """Base Color из Principled в шкале 0-255 (как в ZModeler) или None, если Principled нет."""
    if not mat.use_nodes or mat.node_tree is None:
        return None
    bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None:
        return None
    color = bsdf.inputs['Base Color'].default_value
    return tuple(int(round(c * 255)) for c in color[:3])


def parse_flags(name):
    """'Door [spec,env:4]' -> ('Door', ['spec', 'env:4'], True). Флаги в нижнем регистре."""
    m = None
    for m in _BRACKET_RE.finditer(name):
        pass
    if m is None:
        return name.strip(), [], False
    base = (name[:m.start()] + name[m.end():]).strip()
    tokens = [t.strip().lower() for t in m.group(1).split(",") if t.strip()]
    return base, tokens, True


def _env_index(token):
    m = re.fullmatch(r"env:(\d+)", token)
    return int(m.group(1)) if m else None


def _image_path_exists(image):
    if image.packed_file is not None or image.source != 'FILE':
        return True
    path = bpy.path.abspath(image.filepath) if image.filepath else ""
    return bool(path) and os.path.isfile(path)


def _folder_has(folder, key):
    """Есть ли в папке текстура выбранного формата для ключа (по правилам Load TEX)."""
    if not os.path.isdir(folder):
        return None
    ext = get_texture_extension()
    names = {os.path.splitext(f)[0].lower() for f in os.listdir(folder) if f.lower().endswith(ext)}
    return key in names


def _env_nodes(mat):
    """Узлы-картинки, подключённые к Metallic (env-отражение)."""
    result = []
    for node in material_image_nodes(mat):
        links = [l for out in node.outputs for l in out.links]
        if any(l.to_socket.name == 'Metallic' for l in links):
            result.append(node)
    return result


def check_material(mat, add):
    """Проверка одного материала. add(уровень, категория, текст)."""
    name = mat.name
    base, flags, has_block = parse_flags(name)
    flag_set = set(flags)
    ext = get_texture_extension()

    # ---------- имя ----------
    if "__" in name:
        add(ERROR, CAT_MISC, "испорченное ZM-имя (двойное подчёркивание) - кнопки Fix active mat / Fix active mesh mat")
    if re.search(r"\.\d{3}$", name):
        add(WARN, CAT_MISC, "суффикс Blender .001 - дубликат материала (Merge mat names)")

    # ---------- флаги / индексы ----------
    key_name = clean_material_key(name)
    # резина (tire и т.п. в имени): без индексов, без блока [ ] и без требований к споку
    is_rubber = any(w in key_name or w in name.lower() for w in RUBBER_WORDS)
    is_palette = _is_palette_key(key_name)
    # palette без spec при наличии palette со spec - так и задумано, не ругаемся
    # palette_2nospec / palette_2zero без spec - норма всегда
    palette_ok = is_palette and 'spec' not in flag_set and (_PALETTE_HAS_SPEC or key_name in NOSPEC_PALETTES)
    if is_rubber:
        if any(tok.startswith("env") for tok in flags):
            add(WARN, CAT_PRESET, "у резины не нужны индексы env (%s)" % ",".join(flags))
        has_block_ok = True
    else:
        has_block_ok = has_block
    if not has_block_ok:
        if not palette_ok:
            add(WARN, CAT_FLAGS, "нет блока [ ] с флагами (spec / env:N / trans / prim / sec ...)")
    elif not flags and not is_rubber and not palette_ok:
        add(WARN, CAT_FLAGS, "блок [ ] пустой")

    env_flags = []
    for tok in flags:
        if tok.startswith("env"):
            idx = _env_index(tok)
            if idx is None:
                add(ERROR, CAT_FLAGS, "env без индекса: '%s' (нужно env:4, env:7 ...)" % tok)
            else:
                env_flags.append(idx)
                if idx not in KNOWN_ENV_INDEXES:
                    add(WARN, CAT_PRESET, "нестандартный индекс env:%d (кнопки ставят %s)"
                        % (idx, ", ".join(str(i) for i in sorted(KNOWN_ENV_INDEXES))))
        elif tok not in KNOWN_SIMPLE_FLAGS:
            add(WARN, CAT_PRESET, "неизвестный флаг '%s' (кнопки ставят: %s)"
                % (tok, ", ".join(sorted(KNOWN_SIMPLE_FLAGS))))

    if has_block and flags:
        if 'prim' in flag_set and 'sec' in flag_set:
            add(WARN, CAT_PRESET, "prim и sec одновременно")
        # резина и palette (при наличии palette со spec) про spec не проверяются
        if 'spec' not in flag_set and not is_rubber and not is_palette:
            add(WARN, CAT_PRESET, "нет флага spec (блика): все кнопки его ставят. "
                                  "Если блик не нужен специально - игнорируй")
        elif 'spec' not in flag_set and is_palette and not palette_ok:
            add(INFO, CAT_PRESET, "палитра без spec (без блика) - если так задумано, всё ок")
        known_only = all(t in KNOWN_SIMPLE_FLAGS or _env_index(t) in KNOWN_ENV_INDEXES for t in flags)
        # отсутствие spec уже разобрано выше - набор сравниваем с кнопками так, будто spec есть
        if known_only and not is_rubber and (flag_set | {'spec'}) not in PRESET_FLAGS:
            add(WARN, CAT_PRESET, "набор флагов [%s] не совпадает ни с одной кнопкой суффиксов" % ",".join(flags))

    # ---------- карбон / карпет: цвет должен быть от специальных кнопок ----------
    # Carbon gloss/carpet = серый 153 (с env и для карпета), Carbon matte = серый 204 (без env).
    # Материалы с 'color' в имени (carpet_3_color) - это цветные материалы салона, их красят цветами интерьера.
    # floorcargo_1 (пол багажника) красится так же, как карпет: серый 153 (Carbon gloss/carpet)
    is_floorcargo = "floorcargo_1" in key_name
    if ("carbon" in key_name or "carpet" in key_name or is_floorcargo) and "color" not in key_name:
        is_carpet = "carpet" in key_name or is_floorcargo
        needs_gloss = bool(env_flags) or is_carpet
        expected = CARBON_COLOR_ENV if needs_gloss else CARBON_COLOR_NOENV
        button = "Carbon gloss/carpet" if needs_gloss else "Carbon matte"
        actual = _base_color_255(mat)
        if actual is not None and any(abs(c - expected) > 1 for c in actual):
            add(WARN, CAT_PRESET, "%s: цвет не как у кнопки %s (ожидается %d,%d,%d, сейчас %d,%d,%d)"
                % ("floorcargo_1 (как карпет)" if is_floorcargo else "карпет" if is_carpet else ("карбон с env" if env_flags else "карбон без блика"),
                   button, expected, expected, expected, actual[0], actual[1], actual[2]))

    # ---------- прозрачность ----------
    has_trans = 'trans' in flag_set
    blend = getattr(mat, "blend_method", 'OPAQUE')
    if has_trans and blend == 'OPAQUE':
        add(WARN, CAT_PRESET, "флаг trans, но материал непрозрачный (кнопки Glass / Alpha / Badge / Turn)")
    if not has_trans and blend != 'OPAQUE':
        add(WARN, CAT_PRESET, "прозрачный материал без флага trans")
    # значение Alpha в Principled: при trans оно должно быть затронуто (не 1.0), без trans - наоборот 1.0
    alpha = None
    if mat.use_nodes and mat.node_tree is not None:
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        sock = bsdf.inputs.get('Alpha') if bsdf is not None else None
        if sock is not None and not sock.is_linked:
            alpha = sock.default_value
    if alpha is not None:
        if has_trans and alpha >= 0.9995:
            add(ERROR, CAT_PRESET, "флаг trans, но Alpha = %.3f (не затронута) - кнопки Glass / Alpha badge / Alpha turn" % alpha)
        elif not has_trans and alpha < 0.9995:
            add(WARN, CAT_PRESET, "Alpha = %.3f, а флага trans в имени нет" % alpha)
    if has_trans and not name.startswith("zm_"):
        add(WARN, CAT_PRESET, "trans без префикса zm_ (кнопка Rename ALPHA)")
    if name.startswith("zm_") and not has_trans:
        add(WARN, CAT_PRESET, "префикс zm_ без флага trans")

    # ---------- текстуры ----------
    base_images = material_base_images(mat)
    key = clean_material_key(name)
    if not base_images:
        in_temp = _folder_has(get_temp_textures_dir(), key)
        in_veh = _folder_has(get_textures_dir(), key)
        expected = key + ext
        if in_temp or in_veh:
            where = "Temp" if in_temp else "Vehicle"
            add(WARN, CAT_TEX, "нет текстуры, но подходящий файл есть в %s - нажми Load %s TEX" % (where, where.upper()))
        else:
            add(WARN, CAT_TEX, "нет текстуры, и файла нет ни в Temp, ни в Vehicle (ожидается %s). "
                               "Если материал цветовой - это нормально" % expected)
    for image in base_images:
        if not _image_path_exists(image):
            add(ERROR, CAT_FILES, "файл текстуры не найден на диске: %s" % (image.filepath or image.name))
        elif image.source == 'FILE' and image.filepath:
            file_ext = os.path.splitext(image.filepath)[1].lower()
            if file_ext and file_ext != ext:
                add(INFO, CAT_FILES, "формат текстуры %s, а в настройках выбран %s" % (file_ext, ext))

    # ---------- имя материала vs подгруженная текстура ----------
    if base_images:
        stems = [re.sub(r"\.\d{3}$", "", os.path.splitext(re.sub(r"\.\d{3}$", "", im.name))[0]).lower()
                 for im in base_images]
        # так же, как ищет Load TEX: строго точное совпадение (часть имени до двойного _ == имя текстуры)
        if key not in stems:
            add(WARN, CAT_NAMEMATCH, "имя '%s' не совпадает с текстурой '%s' - Load TEX её по имени не подберёт, "
                                     "а после переименования материала связь потеряется (Rename as texture)"
                % (key, ", ".join(sorted(set(stems)))))

    # ---------- лишние ноды (должны остаться Principled, Output, Image Texture) ----------
    if mat.use_nodes and mat.node_tree is not None:
        extra = sorted({n.type for n in mat.node_tree.nodes
                        if n.type not in ('BSDF_PRINCIPLED', 'OUTPUT_MATERIAL', 'TEX_IMAGE')})
        if extra:
            add(WARN, CAT_CLEAN, "лишние ноды: %s (кнопка Reset all matkaps их удаляет)" % ", ".join(extra))
    else:
        add(WARN, CAT_CLEAN, "материал без нод (use_nodes выключен)")

    # ---------- env ----------
    env_nodes = _env_nodes(mat)
    env_names = {os.path.splitext(n.image.name)[0].lower() for n in env_nodes}
    if env_flags or any(t.startswith("env") for t in flags):
        for idx in set(env_flags):
            expected_file = get_env_texture_special() if idx == ENV_SPECIAL_INDEX else get_env_texture()
            stem = os.path.splitext(expected_file)[0].lower()
            if not env_nodes:
                add(ERROR, CAT_ENV, "env:%d прописан, но текстуры отражений нет (ожидается %s) - кнопка Add texture ENV"
                    % (idx, expected_file))
            elif stem not in env_names:
                add(WARN, CAT_ENV, "env:%d прописан, но подключена другая текстура отражений (%s вместо %s)"
                    % (idx, ", ".join(sorted(env_names)), stem))
            if not os.path.isfile(os.path.join(get_textures_dir(), expected_file)):
                add(ERROR, CAT_ENV, "файла %s нет в папке Vehicle - Add texture ENV его не подключит" % expected_file)
        for node in env_nodes:
            if not _image_path_exists(node.image):
                add(ERROR, CAT_ENV, "файл env-текстуры не найден на диске: %s" % (node.image.filepath or node.image.name))
    elif env_nodes:
        add(WARN, CAT_ENV, "подключена текстура отражений (%s), но в имени нет env:N" % ", ".join(sorted(env_names)))


def check_scene(only_selected=False):
    """Возвращает (список проблем, число материалов, число объектов)."""
    global _PALETTE_HAS_SPEC
    issues = []
    used = used_mesh_materials(only_selected)
    _PALETTE_HAS_SPEC = any(
        _is_palette_key(clean_material_key(m.name)) and 'spec' in parse_flags(m.name)[1]
        for m in used
    )

    def make_add(label):
        def add(level, category, text):
            issues.append((level, category, label, text))
        return add

    for mat in sorted(used, key=lambda m: m.name.lower()):
        check_material(mat, make_add(mat.name))

    # неиспользуемые материалы (только при проверке всей сцены)
    if not only_selected:
        for m in sorted(bpy.data.materials, key=lambda x: x.name.lower()):
            if m not in used:
                make_add(m.name)(INFO, CAT_CLEAN, "материал не стоит ни на одном меше (Delete mats-scene)")

    # прозрачные материалы должны стоять в конце списка материалов (Blender сортирует по имени,
    # поэтому их прячут за префикс zm_ - кнопка Rename ALPHA)
    ordered = [m for m in bpy.data.materials if m in used]
    seen_plain_after = False
    for m in reversed(ordered):
        if is_alpha_material(m):
            if seen_plain_after:
                make_add(m.name)(WARN, CAT_PRESET,
                                 "прозрачный материал стоит в списке раньше обычных (нужен префикс zm_ - кнопка Rename ALPHA)")
        else:
            seen_plain_after = True

    # меши: слоты, UV, имена
    objects = [o for o in (bpy.context.selected_objects if only_selected else bpy.data.objects) if o.type == 'MESH']
    for obj in objects:
        add = make_add(obj.name)
        slots = [s.material for s in obj.material_slots]
        if not slots:
            add(WARN, CAT_MESH, "у меша нет материалов")
        else:
            if any(m is None for m in slots):
                add(ERROR, CAT_MESH, "есть пустой слот материала")
            real = [m for m in slots if m is not None]
            if len(real) != len(set(real)):
                add(WARN, CAT_MESH, "одинаковый материал в нескольких слотах (Merge mat slots)")
            if any(material_base_images(m) for m in real):
                uv_count = len(obj.data.uv_layers)
                if uv_count == 0:
                    add(ERROR, CAT_MESH, "материал с текстурой, а UV-карты нет")
                elif uv_count > 1:
                    add(WARN, CAT_MESH, "UV-карт %d, для игры нужна одна (кнопка UV maps)" % uv_count)
        if gta_mesh_base(obj.name) is None and dedup_name(obj.name) == obj.name:
            add(WARN, CAT_MESH, "имя не из стандарта GTA SA (chassis, interior, door_lf_ok, wheel ...). "
                                "Если деталь нестандартная - игнорируй")
        elif obj.name != obj.name.lower():
            add(INFO, CAT_MESH, "в имени есть заглавные буквы, в GTA имена деталей строчные")
        if dedup_name(obj.name) != obj.name:
            add(WARN, CAT_MESH, "задвоенное имя -> %s (Fix 3ds max mesh names)" % dedup_name(obj.name))
        if obj.data.name != obj.name:
            add(INFO, CAT_MESH, "имя меша данных '%s' не совпадает с именем объекта" % obj.data.name)

    return issues, len(used), len(objects)


def stage_checklist(issues):
    """Строки '[OK] категория' / '[ПРОПУЩЕНО] категория: N - что нажать' для каждого этапа."""
    out = []
    for cat in CATEGORIES:
        items = [i for i in issues if i[1] == cat]
        errs = sum(1 for i in items if i[0] == ERROR)
        if not items:
            out.append("  [OK] %s" % cat)
        else:
            out.append("  [%s] %s: %d  -> %s" % ("ОШИБКИ" if errs else "ПРОВЕРИТЬ", cat, len(items), CAT_STAGE[cat]))
    return out


def build_log(issues, n_mats, n_objs, only_selected):
    counts = {lvl: sum(1 for i in issues if i[0] == lvl) for lvl in (ERROR, WARN, INFO)}
    lines = [
        "=== ПРОВЕРКА МОДЕЛИ ===",
        "Область: %s" % ("только выделенные объекты" if only_selected else "вся сцена"),
        "Проверено материалов: %d, мешей: %d" % (n_mats, n_objs),
        "Ошибок: %d, предупреждений: %d, инфо: %d" % (counts[ERROR], counts[WARN], counts[INFO]),
        "Формат текстур: %s" % get_texture_extension(),
        "",
    ]
    lines.append("ЭТАПЫ ПОДГОТОВКИ:")
    lines += stage_checklist(issues)
    lines.append("")
    if not issues:
        lines.append("Проблем не найдено.")
        return lines
    for cat in CATEGORIES:
        items = [i for i in issues if i[1] == cat]
        lines.append("--- %s: %d ---" % (cat, len(items)))
        if not items:
            lines.append("  всё в порядке")
        for level, _cat, label, text in sorted(items, key=lambda i: (i[2].lower(), i[0])):
            lines.append("  [%s] %s: %s" % (LEVEL_LABEL[level], label, text))
        lines.append("")
    return lines


class PMC_OT_CheckModel(Operator):
    bl_idname = "pmt.check_model"
    bl_label = "Check model"
    bl_description = ("Проверка модели перед экспортом: материалы без текстур и флагов, env без текстуры, пропавшие файлы, пустые слоты. Результат в Text: PVTRM_CHECK")
    bl_options = {'REGISTER'}

    POPUP_LINES = 22   # сколько строк влезает в окно; остальное в Text: PVTRM_CHECK

    def _run(self, context):
        only_selected = False   # проверяется вся сцена
        issues, n_mats, n_objs = check_scene(only_selected)
        write_log(LOG_NAME, build_log(issues, n_mats, n_objs, only_selected))
        _LAST.update(issues=issues, materials=n_mats, objects=n_objs, done=True)
        for area in context.window.screen.areas if context.window else []:
            area.tag_redraw()
        return issues, n_mats

    def invoke(self, context, event):
        issues, n_mats = self._run(context)
        if not issues:
            self.report({'INFO'}, "Проверка пройдена: проблем не найдено (%d материалов)" % n_mats)
            return {'FINISHED'}
        # окно со списком проблем (как окно ошибок), ширина побольше под длинные тексты
        return context.window_manager.invoke_popup(self, width=1000)

    def draw(self, context):
        layout = self.layout
        issues = _LAST["issues"]
        counts = {lvl: sum(1 for i in issues if i[0] == lvl) for lvl in (ERROR, WARN, INFO)}
        layout.label(text="Проверка: ошибок %d, предупреждений %d, инфо %d (материалов %d)"
                     % (counts[ERROR], counts[WARN], counts[INFO], _LAST["materials"]), icon='ERROR')
        col = layout.column(align=True)
        for cat in CATEGORIES:
            items = [i for i in issues if i[1] == cat]
            errs = sum(1 for i in items if i[0] == ERROR)
            if not items:
                col.label(text="%s" % cat, icon='CHECKMARK')
            else:
                col.label(text="%s: %d  ->  %s" % (cat, len(items), CAT_STAGE[cat]),
                          icon='CANCEL' if errs else 'ERROR')
        layout.separator()
        order = {ERROR: 0, WARN: 1, INFO: 2}
        shown = sorted(issues, key=lambda i: (order[i[0]], CATEGORIES.index(i[1]), i[2].lower()))
        icons = {ERROR: 'CANCEL', WARN: 'ERROR', INFO: 'INFO'}
        col = layout.column(align=True)
        for level, cat, label, text in shown[:self.POPUP_LINES]:
            line = "%s: %s" % (label, text)
            col.label(text=line if len(line) <= 150 else line[:147] + "...", icon=icons[level])
        if len(shown) > self.POPUP_LINES:
            layout.separator()
            layout.label(text="... ещё %d - полный список в Text Editor: %s (кнопка Open log)"
                         % (len(shown) - self.POPUP_LINES, LOG_NAME), icon='TEXT')

    def execute(self, context):
        # вызов без окна (из скрипта / Redo): только проверка и короткое сообщение
        issues, n_mats = self._run(context)
        errors = sum(1 for i in issues if i[0] == ERROR)
        warns = sum(1 for i in issues if i[0] == WARN)
        if errors:
            self.report({'ERROR'}, "Проверка: ошибок %d, предупреждений %d. Список в Text: %s" % (errors, warns, LOG_NAME))
        elif warns:
            self.report({'WARNING'}, "Проверка: предупреждений %d. Список в Text: %s" % (warns, LOG_NAME))
        else:
            self.report({'INFO'}, "Проверка пройдена: проблем не найдено (%d материалов)" % n_mats)
        return {'FINISHED'}


class PMC_OT_OpenLog(Operator):
    bl_idname = "pmt.check_open_log"
    bl_label = "Open log"
    bl_description = "Показать лог проверки в Text Editor (если окно Text Editor открыто, лог откроется в нём)"

    @classmethod
    def poll(cls, context):
        return bpy.data.texts.get(LOG_NAME) is not None

    def execute(self, context):
        text = bpy.data.texts.get(LOG_NAME)
        shown = False
        for win in context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'TEXT_EDITOR':
                    area.spaces.active.text = text
                    area.tag_redraw()
                    shown = True
        if not shown:
            self.report({'INFO'}, "Лог лежит в Text: %s. Открой окно Text Editor (Shift+F11) и выбери его" % LOG_NAME)
        return {'FINISHED'}


class PMC_PT_CheckPanel(Panel):
    bl_label = "Check Before Export"
    bl_idname = "PMC_PT_CheckPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Проверка модели перед экспортом в игру"

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.operator("pmt.check_model", icon='CHECKMARK')
        col.operator("pmt.check_open_log", icon='TEXT')
        # Итоги показывает всплывающее окно после Check model и Text PVTRM_CHECK, дублировать их в панели не нужно


classes = (PMC_OT_CheckModel, PMC_OT_OpenLog, PMC_PT_CheckPanel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in ("pmc_only_selected", "pmc_ignore_spec"):    # старые свойства, если остались от прошлой версии
        try:
            delattr(bpy.types.Scene, prop)
        except AttributeError:
            pass
