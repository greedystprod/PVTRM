# pvtrm_general: основной код аддона: настройки, подготовка материалов, материальные панели.
import bpy
import bmesh
import re
import math
import os
from bpy.types import Panel, Operator


def normalize_name(name: str) -> str:
    # Если нет двойного подчёркивания — ничего не делаем
    if "__" not in name:
        return name

    # Разделяем на префикс и всё остальное после первого "__"
    prefix, remainder = name.split("__", 1)
    remainder = remainder.rstrip("_")

    # Если есть ещё "__" — второй блок это код/цвет, а дальше идут свойства
    if "__" in remainder:
        code_part, prop_part = remainder.split("__", 1)
        code_part = code_part.replace("_", "")  # на всякий случай убрать подчёркивания
    else:
        code_part = None
        prop_part = remainder

    # Разбираем свойства из prop_part
    tokens = prop_part.split("_")
    props = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "env" and i + 1 < len(tokens) and tokens[i+1].isdigit():
            props.append(f"env:{tokens[i+1]}")
            i += 2
        else:
            if tok:
                props.append(tok)
            i += 1

    # Собираем итоговое имя
    if code_part:
        # Префикс, двоеточие, код, затем параметры
        result = f"{prefix}: {code_part}"
    else:
        # Нет кода — просто префикс
        result = prefix

    if props:
        result += " [" + ",".join(props) + "]"

    return result


# ================== НАСТРОЙКИ АДДОНА (пути и имена текстур) ==================
# Edit -> Preferences -> Add-ons -> Prepare Vehicle To Radmir Manager -> раскрыть: там поля с путями.
# Значения по умолчанию совпадают с прежними, вписанными в код.

ADDON_ID = __package__ or __name__   # имя папки аддона; настройки привязаны к нему


DEFAULT_TEXTURES_DIR = "E:/Textures/zmodeler_textures/"


DEFAULT_TEMP_TEXTURES_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "TempTex")


DEFAULT_ENV_TEXTURE = "euros86speca.dds"


DEFAULT_ENV_TEXTURE_SPECIAL = "chrome_07.dds"


def _texture_format_update(self, context):
    """При смене формата меняем расширение и в полях env-текстур, чтобы в настройках было видно итоговое имя."""
    ext = "." + self.texture_format.lower()
    self.env_texture = os.path.splitext(self.env_texture)[0] + ext
    self.env_texture_special = os.path.splitext(self.env_texture_special)[0] + ext


class PMT_Preferences(bpy.types.AddonPreferences):
    bl_idname = ADDON_ID

    textures_dir: bpy.props.StringProperty(
        name="Common",
        description="Папка общих текстур (Load VEHICLE TEX, Load Solo Texture, Add texture ENV)",
        subtype='DIR_PATH',
        default=DEFAULT_TEXTURES_DIR,
    )
    temp_textures_dir: bpy.props.StringProperty(
        name="Individual",
        description="Папка индивидуальных текстур (Load TEMP TEX, Load Solo Texture)",
        subtype='DIR_PATH',
        default=DEFAULT_TEMP_TEXTURES_DIR,
    )
    texture_format: bpy.props.EnumProperty(
        name="Формат текстур",
        description="Какие файлы искать в папках Common и Individual (Load VEHICLE TEX, Load TEMP TEX, Load Solo Texture)",
        items=[
            ('DDS', "DDS", "Искать файлы .dds"),
            ('PNG', "PNG", "Искать файлы .png"),
            ('TGA', "TGA", "Искать файлы .tga"),
            ('BMP', "BMP", "Искать файлы .bmp"),
        ],
        default='DDS',
        update=_texture_format_update,
    )
    env_texture: bpy.props.StringProperty(
        name="Env по умолчанию",
        description="Имя файла в папке общих текстур для материалов с env. Расширение подставляется по выбранному формату текстур",
        default=DEFAULT_ENV_TEXTURE,
    )
    env_texture_special: bpy.props.StringProperty(
        name="Env для env:7",
        description="Имя файла в папке общих текстур для материалов с env:7. Расширение подставляется по выбранному формату текстур",
        default=DEFAULT_ENV_TEXTURE_SPECIAL,
    )

    auto_reload_textures: bpy.props.BoolProperty(
        name="Reload changed textures every second",
        description=("Раз в секунду проверяет файлы всех картинок сцены и перезагружает те, что изменились на диске "
                     "(например, после сохранения в Photoshop). Работает во всех .blend, пока включено"),
        default=False,
    )
    auto_update: bpy.props.BoolProperty(
        name="Update from GitHub automatically",
        description="При запуске Blender проверяет новую версию аддона на GitHub и ставит её. Работать она начинает со следующего запуска Blender",
        default=True,
    )

    def draw(self, context):
        layout = self.layout

        box = layout.box()
        box.label(text="Обновления аддона", icon='IMPORT')
        box.prop(self, "auto_update")
        from . import pvtrm_update
        pvtrm_update.draw_prefs(box)

        box = layout.box()
        box.label(text="Автообновление текстур", icon='FILE_REFRESH')
        box.prop(self, "auto_reload_textures")

        box = layout.box()
        box.label(text="Пути к текстурам", icon='FILE_FOLDER')
        box.prop(self, "textures_dir")
        box.prop(self, "temp_textures_dir")
        box.label(text="Формат текстур для поиска в этих папках:")
        box.row().prop(self, "texture_format", expand=True)


def _get_pref(name, default):
    """Значение из настроек аддона; если настроек нет или поле пустое - значение по умолчанию."""
    try:
        value = getattr(bpy.context.preferences.addons[ADDON_ID].preferences, name)
    except (KeyError, AttributeError):
        return default
    return value if value else default


def _get_dir(name, default):
    # abspath понимает относительные пути Blender вида //папка
    return os.path.normpath(bpy.path.abspath(_get_pref(name, default)))


def get_textures_dir():
    return _get_dir("textures_dir", DEFAULT_TEXTURES_DIR)


def get_temp_textures_dir():
    return _get_dir("temp_textures_dir", DEFAULT_TEMP_TEXTURES_DIR)


def get_texture_extension():
    """Расширение текстур для поиска, например '.dds' (выбирается в настройках аддона)."""
    return "." + _get_pref("texture_format", 'DDS').lower()


def _with_texture_extension(filename):
    """Подставляет выбранный в настройках формат: euros86speca.dds -> euros86speca.png."""
    return os.path.splitext(filename)[0] + get_texture_extension()


def get_env_texture():
    return _with_texture_extension(_get_pref("env_texture", DEFAULT_ENV_TEXTURE))


def get_env_texture_special():
    return _with_texture_extension(_get_pref("env_texture_special", DEFAULT_ENV_TEXTURE_SPECIAL))


# ================== ОБЩИЕ ПОМОЩНИКИ ДЛЯ ТЕКСТУР, ЛОГОВ И ПРОВЕРОК ==================

def clean_material_key(name):
    """Имя материала -> ключ для поиска текстуры.
    'Palette_2 [spec,env:4]' -> 'palette_2', 'palette_2__spec' -> 'palette_2'."""
    cleaned = re.sub(r"\s*\[.*?\]", "", name)       # всё в квадратных скобках
    cleaned = re.split(r"_{2,}", cleaned)[0]          # всё после двух и более _
    cleaned = cleaned.lower().strip().replace(' ', '_')
    if cleaned.startswith('zm_'):                    # префикс Rename ALPHA к текстуре не относится
        cleaned = cleaned[3:]
    return cleaned


def active_material_or_warn(op, context):
    """Активный материал активного объекта. Если его нет, показывает понятное сообщение и возвращает None."""
    obj = context.active_object
    mat = obj.active_material if obj is not None else None
    if mat is None:
        op.report({'WARNING'}, "Нет активного материала: выберите объект и материал, к которому нужно применить действие")
    return mat


def selected_meshes_or_warn(op, context, what="обработки"):
    """Выделенные меши. Если их нет, показывает понятное сообщение и возвращает пустой список."""
    meshes = [o for o in context.selected_objects if o.type == 'MESH']
    if not meshes:
        op.report({'WARNING'}, "Нет выделенных мешей: выделите меш (объект) для %s" % what)
    return meshes


def used_mesh_materials(only_selected=False):
    """{материал: [объекты]} для материалов, которые реально стоят в слотах меш-объектов."""
    if only_selected:
        objects = [o for o in bpy.context.selected_objects]
    else:
        objects = list(bpy.data.objects)
    used = {}
    for obj in objects:
        if obj.type != 'MESH':
            continue
        for slot in obj.material_slots:
            if slot.material is not None:
                used.setdefault(slot.material, []).append(obj)
    return used


def material_image_nodes(mat):
    """Все узлы Image Texture с картинкой в материале."""
    if not mat.use_nodes or mat.node_tree is None:
        return []
    return [n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]


def _node_goes_only_to_metallic(node):
    links = [l for out in node.outputs for l in out.links]
    return bool(links) and all(l.to_socket.name == 'Metallic' for l in links)


def material_base_images(mat):
    """Картинки материала, кроме подключённых только к Metallic (это env-отражения)."""
    return [n.image for n in material_image_nodes(mat) if not _node_goes_only_to_metallic(n)]


def material_has_base_texture(mat):
    return bool(material_base_images(mat))


def write_log(text_name, lines):
    """Пишет строки в Text-блок Blender (виден в Text Editor), дублирует в консоль.
    Если Text Editor открыт - показывает в нём этот лог."""
    text = bpy.data.texts.get(text_name) or bpy.data.texts.new(text_name)
    text.clear()
    text.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'TEXT_EDITOR':
                    area.spaces.active.text = text
    except Exception:
        pass
    return text


def popup_text(header, items, text_name, limit=12):
    """Короткое сообщение для self.report: заголовок + первые limit строк + ссылка на лог."""
    msg = [header] + list(items[:limit])
    if len(items) > limit:
        msg.append("... ещё %d, полный список в Text Editor: %s" % (len(items) - limit, text_name))
    return "\n".join(msg)


class PMT_PT_Panel(Panel):
    bl_label = "Prepare Materials"
    bl_idname = "PMT_PT_Panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Подготовка материалов для конвертирования модели в GTA SA"

    def draw(self, context):
        layout = self.layout

        # Создаем столбец для группы кнопок
        col1 = layout.column(align=True)
        col1.operator("pmt.transform_to_base_all")
        col1.operator("pmt.transform_to_base")
        col1.operator("pmt.solo_base_mat")
        col1.operator("material.reset_matcaps")
        col1.operator("material.reset_solo_matcap")

        # Создаем столбец для группы кнопок 
        col2 = layout.column(align=True)
        row = col2.row(align=True)
        row.operator("pmt.glass_black", text="Black", icon='MATSPHERE')
        row.operator("pmt.glass_winds", text="Toner", icon='MATSPHERE')
        row = col2.row(align=True)
        row.operator("pmt.glass_white", text="White", icon='MATSPHERE')
        row.operator("pmt.glass_silver", text="Silver", icon='MATSPHERE')
        row = col2.row(align=True)
        row.operator("pmt.glass_grey", text="Grey", icon='MATSPHERE')
        row.operator("pmt.glass_red", text="Red", icon='MATSPHERE')
        col2.operator("pmt.glass_lights_old", text="Lights glass photoref", icon='MATSPHERE')
        
        # Создаем столбец для группы кнопок
        col3 = layout.column(align=True)
        row = col3.row(align=True)
        row.operator("pmt.alphabadge", text="Badge", icon='CLIPUV_DEHLT')
        row.operator("pmt.alphaturn", text="Turn", icon='LIGHT_SUN')
        
        # Создаем столбец для группы кнопок
        col4 = layout.column(align=True)
        col4.operator("pmt.carbon_gloss", icon='SHADING_RENDERED')
        col4.operator("pmt.carbon_matte", icon='SHADING_SOLID')

        # Создаем столбец для группы кнопок
        col5 = layout.column(align=True)
        col5.operator("material.add_scene_materials", icon='ADD')
        col5.operator("mesh.remove_unused_mat", icon='TRASH')
        col5.operator("mesh.remove_unused_mats", icon='TRASH')
                
        # Создаем столбец для группы кнопок
        col6 = layout.column(align=True)
        col6.operator("object.pmt_merge_material_duplicates", icon='OVERLAY')
        col6.operator("object.pmt_merge_identical_material_slots", icon='OVERLAY')


class MATERIAL_OT_fix_active_mat(bpy.types.Operator):
    """Fix name of the active material"""
    bl_idname = "material.fix_active_mat"
    bl_label = "Fix active mat"
    bl_description = "Исправляет название активного материала после экспорта OBJ с Zmodeler"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        old = mat.name
        mat.name = normalize_name(old)
        self.report({'INFO'}, f"Renamed '{old}' → '{mat.name}'")
        return {'FINISHED'}


class MATERIAL_OT_fix_selected_mesh_mats(bpy.types.Operator):
    """Fix names of all materials on all selected mesh objects"""
    bl_idname = "material.fix_selected_mesh_mats"
    bl_label = "Fix active mesh mat"
    bl_description = "Исправляет названия материалов на выделенных мешах после экспорта OBJ с Zmodeler"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if not selected_meshes_or_warn(self, context, "исправления имён материалов"):
            return {'CANCELLED'}
        changed = 0
        # Проходим по всем выделенным объектам
        for obj in context.selected_objects:
            if obj.type != 'MESH':
                continue
            # Для каждого слота материала на меше
            for slot in obj.material_slots:
                mat = slot.material
                if mat:
                    old = mat.name
                    new = normalize_name(old)
                    if new != old:
                        mat.name = new
                        changed += 1
        self.report({'INFO'}, f"Renamed {changed} material(s) on selected meshes")
        return {'FINISHED'}


_MAT_NUM_SUFFIX = re.compile(r"\.\d{3,}$")   # суффикс Blender: .001, .002 ...


def base_material_name(name):
    """symbols_1.001 -> symbols_1 (отрезается только числовой суффикс вида .001)"""
    return _MAT_NUM_SUFFIX.sub("", name)


def merge_material_slots(obj, by_base_name):
    """
    Объединяет слоты материалов меша obj. Возвращает (удалено_слотов, заменено_материалов).
    by_base_name=True  - слоты считаются одинаковыми, если у материалов совпадает имя без
                         суффикса .001 (symbols_1, symbols_1.001, symbols_1.002). Материал-цель:
                         материал с чистым именем (symbols_1), если он есть в файле,
                         иначе материал из первого слота группы.
    by_base_name=False - объединяются только слоты с одним и тем же материалом.
    Полигоны удалённых слотов переносятся в первый слот группы (его позиция в списке сохраняется).
    """
    me = obj.data
    slots = list(obj.material_slots)

    groups = {}
    for i, slot in enumerate(slots):
        mat = slot.material
        if mat is None:
            continue
        key = base_material_name(mat.name) if by_base_name else mat.name
        groups.setdefault(key, []).append(i)

    remap = {}
    to_remove = []
    replaced = 0
    for key, idxs in groups.items():
        first = idxs[0]
        target = slots[first].material
        if by_base_name:
            base_mat = bpy.data.materials.get(key)
            if base_mat is not None:
                target = base_mat
        if me.materials[first] != target:
            me.materials[first] = target
            replaced += 1
        for i in idxs[1:]:
            remap[i] = first
            to_remove.append(i)

    if not remap and not replaced:
        return 0, 0

    if remap:
        # Сначала переносим полигоны из удаляемых слотов в первый слот группы
        count = len(me.polygons)
        indices = [0] * count
        me.polygons.foreach_get("material_index", indices)
        indices = [remap.get(v, v) for v in indices]
        me.polygons.foreach_set("material_index", indices)
        me.update()

        # Потом удаляем лишние слоты с конца, чтобы индексы не сдвигались
        for i in sorted(to_remove, reverse=True):
            me.materials.pop(index=i)

    return len(to_remove), replaced


def fix_material_names(obj):
    """
    Заменяет дубликаты материалов с суффиксом .001/.002 на эталонный материал с чистым именем.
    Слоты при этом не удаляются и не склеиваются (это делает Merge mat slots).
    Если материала с чистым именем в файле нет, сам дубликат переименовывается в чистое имя.
    Возвращает (заменено_в_слотах, переименовано).
    """
    me = obj.data
    replaced = renamed = 0
    for i, slot in enumerate(list(obj.material_slots)):
        mat = slot.material
        if mat is None:
            continue
        base = base_material_name(mat.name)
        if base == mat.name:
            continue
        base_mat = bpy.data.materials.get(base)
        if base_mat is not None and base_mat is not mat:
            me.materials[i] = base_mat
            replaced += 1
        else:
            mat.name = base
            if mat.name == base:
                renamed += 1
    return replaced, renamed


def _merge_slots_for_selection(operator, context, by_base_name):
    objs = [o for o in context.selected_objects if o.type == 'MESH']
    if not objs and context.active_object is not None and context.active_object.type == 'MESH':
        objs = [context.active_object]
    if not objs:
        operator.report({'WARNING'}, "Нет выделенных мешей")
        return {'CANCELLED'}

    removed_total = 0
    replaced_total = 0
    touched = 0
    skipped = []
    seen_meshes = set()

    for obj in objs:
        if obj.mode != 'OBJECT':
            skipped.append("%s (не в Object Mode)" % obj.name)
            continue
        if any(slot.link != 'DATA' for slot in obj.material_slots):
            skipped.append("%s (слоты привязаны к объекту)" % obj.name)
            continue
        if id(obj.data) in seen_meshes:      # общий меш у нескольких объектов
            continue
        seen_meshes.add(id(obj.data))

        removed, replaced = merge_material_slots(obj, by_base_name)
        if removed or replaced:
            touched += 1
        removed_total += removed
        replaced_total += replaced

    msg = "Удалено слотов: %d, заменено материалов: %d (мешей изменено: %d)" % (removed_total, replaced_total, touched)
    if skipped:
        msg += "\nПропущены:\n" + "\n".join(skipped)
        operator.report({'WARNING'}, msg)
    else:
        operator.report({'INFO'}, msg)
    return {'FINISHED'}


def _fix_names_for_selection(operator, context):
    objs = selected_meshes_or_warn(operator, context, "исправления имён материалов")
    if not objs:
        return {'CANCELLED'}
    replaced_total = renamed_total = touched = 0
    skipped = []
    seen_meshes = set()
    for obj in objs:
        if obj.mode != 'OBJECT':
            skipped.append("%s (не в Object Mode)" % obj.name)
            continue
        if any(slot.link != 'DATA' for slot in obj.material_slots):
            skipped.append("%s (слоты привязаны к объекту)" % obj.name)
            continue
        if id(obj.data) in seen_meshes:
            continue
        seen_meshes.add(id(obj.data))
        replaced, renamed = fix_material_names(obj)
        if replaced or renamed:
            touched += 1
        replaced_total += replaced
        renamed_total += renamed
    msg = "Заменено на эталонные: %d, переименовано: %d (мешей изменено: %d)" % (replaced_total, renamed_total, touched)
    if skipped:
        operator.report({'WARNING'}, msg + "\nПропущены:\n" + "\n".join(skipped))
    else:
        operator.report({'INFO'}, msg)
    return {'FINISHED'}


class PMT_OT_MergeMaterialDuplicates(Operator):
    bl_idname = "object.pmt_merge_material_duplicates"
    bl_label = "Merge mat names"
    bl_description = ("Исправляет названия материалов на выделенных мешах: symbols_1.001 и symbols_1.002 превращаются в symbols_1. Слоты не склеиваются, для этого есть Merge mat slots. Сравниваются только имена, цвет и текстуры нет")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return _fix_names_for_selection(self, context)


class PMT_OT_MergeIdenticalMaterialSlots(Operator):
    bl_idname = "object.pmt_merge_identical_material_slots"
    bl_label = "Merge mat slots"
    bl_description = ("Если на меше один и тот же материал занимает несколько слотов, склеивает их в один. Сначала нажми Merge mat names")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return _merge_slots_for_selection(self, context, by_base_name=False)


class MESH_OT_remove_unused_mat(Operator):
    """Remove unused materials"""
    bl_idname = "mesh.remove_unused_mat"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Delete mats-mesh"
    bl_description = "Удалить неиспользуемые материалы с выбранного меша"
    
    @classmethod
    def poll(cls, context):
        return context.area.type == 'VIEW_3D'
    
    def execute(self, context):
        removed_materials = []
        objects = bpy.context.view_layer.objects
        if not selected_meshes_or_warn(self, context, "удаления неиспользуемых материалов"):
            return {'CANCELLED'}
        
        for obj in objects.selected:
            if obj.type == 'MESH':
                # Запоминаем исходные материалы
                original_materials = {slot.material.name for slot in obj.material_slots if slot.material}
                objects.active = obj
                bpy.ops.object.material_slot_remove_unused()
                # Сравниваем с материалами после удаления
                current_materials = {slot.material.name for slot in obj.material_slots if slot.material}
                # Добавляем имена удаленных материалов в список
                removed = original_materials - current_materials
                removed_materials.extend(removed)
        
        # Логируем удаленные материалы
        if removed_materials:
            message = "Removed materials:\n" + "\n".join(sorted(removed_materials))
            self.report({'INFO'}, message)
        else:
            self.report({'INFO'}, "No materials were removed.")
                
        return {'FINISHED'}


        
class MESH_OT_remove_unused_mats(Operator):
    bl_idname = "mesh.remove_unused_mats"
    bl_label = "Delete mats-scene"
    bl_description = "Удалить неиспользуемые материалы со всей сцены"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        used_materials = set()
        for obj in bpy.data.objects:
            if obj.type == 'MESH':
                for slot in obj.material_slots:
                    if slot.material:
                        used_materials.add(slot.material)
        
        unused_materials = set(bpy.data.materials) - used_materials
        removed_material_names = [mat.name for mat in unused_materials]  # Сохраняем имена для логирования
        
        for mat in unused_materials:
            bpy.data.materials.remove(mat)

        # Логируем удаленные материалы
        if removed_material_names:
            message = "Удалены неиспользуемые материалы:\n" + "\n".join(removed_material_names)
            self.report({'INFO'}, message)
        else:
            self.report({'INFO'}, "Неиспользуемые материалы не были удалены")

        return {'FINISHED'}


        
class MATERIAL_OT_add_scene_materials(bpy.types.Operator):
    bl_idname = "material.add_scene_materials"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Add all mats to obj"
    bl_description = "Добавить все материалы со сцены на выбранный меш"

    def execute(self, context):
        # Get all materials in the scene
        scene_materials = bpy.data.materials

        # Apply each material to each selected object
        if not selected_meshes_or_warn(self, context, "добавления материалов"):
            return {'CANCELLED'}
        for obj in bpy.context.selected_objects:
            if obj.type == 'MESH':
                for material in scene_materials:
                    # Add material to object's material slots
                    obj.data.materials.append(material)

        return {'FINISHED'}


# Типы нод, которые всегда остаются в материале
_KEEP_NODE_TYPES = {'BSDF_PRINCIPLED', 'OUTPUT_MATERIAL'}


def clean_material_nodes(mat, keep_textures):
    """
    Удаляет из материала лишние ноды. Всегда остаются Principled BSDF и Material Output.
    keep_textures=False - удаляется всё остальное, включая все текстуры.
    keep_textures=True  - остаются только Image Texture, подключённые НАПРЯМУЮ к входу
                          Base Color у Principled BSDF.
                          Удаляются: всё остальное, в том числе промежуточные ноды
                          (Normal Map, Color Ramp, Mapping...), неподключённые ноды и
                          текстуры на других входах (например, env на Metallic).
    Возвращает число удалённых нод.
    """
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return 0
    nt = mat.node_tree

    keep_names = {n.name for n in nt.nodes if n.type in _KEEP_NODE_TYPES}
    if keep_textures:
        for link in nt.links:
            if (link.from_node.type == 'TEX_IMAGE'
                    and link.to_node.type == 'BSDF_PRINCIPLED'
                    and link.to_socket.name == 'Base Color'):
                keep_names.add(link.from_node.name)

    to_remove = [n for n in nt.nodes if n.name not in keep_names]
    for n in to_remove:
        nt.nodes.remove(n)
    return len(to_remove)


def _reset_matcap(mat):
    """Сброс параметров вьюпорта одного материала. Альфа цвета (прозрачность) сохраняется."""
    alpha = mat.diffuse_color[3]
    mat.diffuse_color = (1.0, 1.0, 1.0, alpha)
    mat.shadow_method = 'OPAQUE'
    # Установка параметров metallic и roughness для маткапа
    mat.metallic = 0.0
    mat.roughness = 0.4
    # Лишние ноды (остаются Principled, Output и текстуры на Base Color)
    clean_material_nodes(mat, keep_textures=True)


class ResetViewportDisplayOperator(bpy.types.Operator):
    bl_idname = "material.reset_matcaps"
    bl_label = "Reset all matkaps"
    bl_description = "Сбрасывает в маткапах цвет, metallic, roughness. Лишние ноды удаляются: остаются Principled BSDF, Material Output и текстуры на Base Color"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        for mat in bpy.data.materials:
            _reset_matcap(mat)

        self.report({'INFO'}, "Настройки отображения вьюпорта сброшены для всех материалов")
        return {'FINISHED'}


class PMT_OT_ResetSoloMatcap(bpy.types.Operator):
    bl_idname = "material.reset_solo_matcap"
    bl_label = "Reset solo matcap"
    bl_description = "Сбрасывает в маткапе цвет, metallic, roughness. Лишние ноды удаляются: остаются Principled BSDF, Material Output и текстуры на Base Color"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        _reset_matcap(mat)
        self.report({'INFO'}, "Настройки отображения вьюпорта сброшены для '%s'" % mat.name)
        return {'FINISHED'}


class PMT_OT_TransformToBaseAll(Operator):
    bl_label = "Transform all to base"
    bl_idname = "pmt.transform_to_base_all"
    bl_description = "Сброс материалов выделенных мешей до базовых под GTA SA и удаление ВСЕХ текстур. Остаются только Principled BSDF и Material Output"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if not selected_meshes_or_warn(self, context, "сброса материалов до базовых"):
            return {'CANCELLED'}
        for obj in bpy.context.selected_objects:
            if obj.type == 'MESH':
                for mat_slot in obj.material_slots:
                    mat = mat_slot.material
                    if mat is not None:
                        mat.use_nodes = True
                        principled = mat.node_tree.nodes.get("Principled BSDF")
                        if principled is not None:
                            principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                            principled.inputs['Metallic'].default_value = 0.2
                            principled.inputs['Roughness'].default_value = 0.9
                            principled.inputs['Specular IOR Level'].default_value = 0.2
                            principled.inputs['Alpha'].default_value = 1.0

                        mat.blend_method = 'OPAQUE'

                        # Удаляем ВСЕ лишние ноды, в том числе текстуры и карты нормалей
                        clean_material_nodes(mat, keep_textures=False)

                        mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)
                        mat.shadow_method = 'OPAQUE'
                        mat.metallic = 0.0
                        mat.roughness = 0.4

        return {'FINISHED'}


class PMT_OT_TransformToBase(Operator):
    bl_label = "Transform mats to base"
    bl_idname = "pmt.transform_to_base"
    bl_description = "Сброс материалов выделенных мешей до базовых под GTA SA. Остаются Principled BSDF, Material Output и текстуры на Base Color"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if not selected_meshes_or_warn(self, context, "сброса материалов до базовых"):
            return {'CANCELLED'}
        for obj in bpy.context.selected_objects:
            if obj.type == 'MESH':
                for mat_slot in obj.material_slots:
                    mat = mat_slot.material
                    if mat is not None:
                        mat.use_nodes = True
                        principled = mat.node_tree.nodes.get("Principled BSDF")
                        if principled is not None:
                            principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                            principled.inputs['Metallic'].default_value = 0.2
                            principled.inputs['Roughness'].default_value = 0.9
                            principled.inputs['Specular IOR Level'].default_value = 0.2
                            principled.inputs['Alpha'].default_value = 1.0

                        mat.blend_method = 'OPAQUE'

                        # Лишние ноды (остаются Principled, Output и текстуры на Base Color)
                        clean_material_nodes(mat, keep_textures=True)

                        mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)
                        mat.shadow_method = 'OPAQUE'
                        mat.metallic = 0.0
                        mat.roughness = 0.4

        return {'FINISHED'}


class PMT_OT_SoloBaseMat(Operator):
    bl_label = "Transform solo to base"
    bl_idname = "pmt.solo_base_mat"
    bl_description = "Сброс активного материала до базового под GTA SA. Остаются Principled BSDF, Material Output и текстуры на Base Color, остальные ноды удаляются"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 1.0

            mat.blend_method = 'OPAQUE'

            # Лишние ноды (остаются Principled, Output и текстуры на Base Color)
            clean_material_nodes(mat, keep_textures=True)

            mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


class PMT_OT_GlassWinds(Operator):
    bl_label = "Glass toner"
    bl_idname = "pmt.glass_winds"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Белое стекло для тонировки, прозрачность 174"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.683

            mat.blend_method = 'BLEND'
            
            mat.diffuse_color = (0, 0, 0, 0.8)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


        
class PMT_OT_GlassWhite(Operator):
    bl_label = "Glass white"
    bl_idname = "pmt.glass_white"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Белое стекло для фар, прозрачность 153"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.6

            mat.blend_method = 'BLEND'

            mat.diffuse_color = (1.0, 1.0, 1.0, 0.6)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


       
class PMT_OT_GlassSilver(Operator):
    bl_label = "Glass silver"
    bl_idname = "pmt.glass_silver"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Серебристое стекло для фар, прозрачность 153"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (0.4, 0.4, 0.4, 0.4)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.6

            mat.blend_method = 'BLEND'

            mat.diffuse_color = (0.4, 0.4, 0.4, 0.6)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


        
class PMT_OT_GlassGrey(Operator):
    bl_label = "Glass grey"
    bl_idname = "pmt.glass_grey"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Серое стекло для фар, прозрачность 153"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (0.2, 0.2, 0.2, 0.2)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.6

            mat.blend_method = 'BLEND'

            mat.diffuse_color = (0.2, 0.2, 0.2, 0.6)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


    
class PMT_OT_GlassRed(Operator):
    bl_label = "Glass red"
    bl_idname = "pmt.glass_red"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Бордовое стекло для фонарей, прозрачность 153"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (0.2, 0, 0, 0)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.6

            mat.blend_method = 'BLEND'

            mat.diffuse_color = (0.2, 0, 0, 0.6)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


    
class PMT_OT_GlassLightsOld(Operator):
    bl_label = "Lights glass photoref"
    bl_idname = "pmt.glass_lights_old"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Стекло для фар с фото реф текстурой, прозрачность 204"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.8      # 204 / 255

            mat.blend_method = 'BLEND'

            mat.diffuse_color = (1.0, 1.0, 1.0, 0.8)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


class PMT_OT_GlassBlack(Operator):
    bl_label = "Glass black"
    bl_idname = "pmt.glass_black"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Чёрное стекло, прозрачность 153"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (0, 0, 0, 0)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.6

            mat.blend_method = 'BLEND'

            mat.diffuse_color = (0, 0, 0, 0.6)
            mat.shadow_method = 'OPAQUE'
            mat.metallic = 0.0
            mat.roughness = 0.4

        return {'FINISHED'}


    
class PMT_OT_AlphaBadge(Operator):
    bl_label = "Alpha badge"
    bl_idname = "pmt.alphabadge"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Применить настройки материала для шильдиков с прозрачностью 254"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.997

            mat.blend_method = 'BLEND'

        return {'FINISHED'}


    
class PMT_OT_AlphaTurn(Operator):
    bl_label = "Alpha turn"
    bl_idname = "pmt.alphaturn"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Применить настройки материала для невидимых поворотников с прозрачностью 3"

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        if mat is not None:
            mat.use_nodes = True
            principled = mat.node_tree.nodes.get("Principled BSDF")
            if principled is not None:
                principled.inputs['Base Color'].default_value = (1, 1, 1, 1)
                principled.inputs['Metallic'].default_value = 0.2
                principled.inputs['Roughness'].default_value = 0.9
                principled.inputs['Specular IOR Level'].default_value = 0.2
                principled.inputs['Alpha'].default_value = 0.015

            mat.blend_method = 'BLEND'

        return {'FINISHED'}


# Значения цвета карбона/карпета в шкале 0-255 (как в GTA / ZModeler). Кнопки карбона есть и в Prepare materials, и в панели Custom colors (pvtrm_colors)
CARBON_COLOR_NOENV = 204   # без env (матовый)


CARBON_COLOR_ENV = 153     # с env (глянцевый / карпет)



def _apply_gray_color(mat, value_255):
    """Серый цвет value_255 (0-255) в Base Color и во вьюпорт-цвет материала."""
    v = value_255 / 255.0
    mat.use_nodes = True
    principled = mat.node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs['Base Color'].default_value = (v, v, v, 1)
    mat.diffuse_color = (v, v, v, 1)


class PMT_OT_CarbonGloss(Operator):
    bl_label = "Carbon gloss/carpet"
    bl_idname = "pmt.carbon_gloss"
    bl_description = "Цвет carbon/carpet/floorcargo с цветом материала 153"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        _apply_gray_color(mat, CARBON_COLOR_ENV)
        return {'FINISHED'}


class PMT_OT_CarbonMatte(Operator):
    bl_label = "Carbon matte"
    bl_idname = "pmt.carbon_matte"
    bl_description = "Цвет carbon без env с цветом материала 204"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        _apply_gray_color(mat, CARBON_COLOR_NOENV)
        return {'FINISHED'}


class MATERIAL_OT_append_name(bpy.types.Operator):
    """Применить суфикс для названия материала"""
    bl_idname = "material.append_name"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Material suffix rename"
    bl_description = "Заменить суффикс в названии активного материала"
    append_text: bpy.props.StringProperty(name="Text to Append")
    hint: bpy.props.StringProperty(name="Hint", options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        return properties.hint or cls.bl_description

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        base_name = re.sub(r'\s\[[\w,:]+\]', '', mat.name)  # Удаление текущей дополнительной информации
        mat.name = f"{base_name} {self.append_text}"  # Объединение базового имени и новой дополнительной информации
        return {'FINISHED'}


def _suffix_button(layout, label, suffix, hint, active_name):
    """Кнопка суффикса: подсвечена, если у активного материала уже стоит именно этот суффикс."""
    pressed = bool(active_name) and active_name.endswith(" " + suffix)
    op = layout.operator("material.append_name", text=label, depress=pressed)
    op.append_text = suffix
    op.hint = "Суффикс: %s" % suffix


class MaterialPanel(bpy.types.Panel):
    """Creates a Panel in the Object properties window"""
    bl_label = "GTA Material Tools "
    bl_idname = "OBJECT_PT_material_tools"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "material"

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        mat = obj.active_material if obj else None
        name = mat.name if mat else ""

        # --- Текстуры ---
        box = layout.box()
        box.label(text="Быстрое меню", icon='TEXTURE')
        col = box.column(align=True)
        col.operator("object.add_solo_empty_texture", text="Add solo texture", icon='ADD')
        col.operator("pmt.tex_name", text="Rename as texture", icon='GREASEPENCIL')
        col.operator("pmt.load_texture_for_active", text="Load solo texture", icon='IMPORT')

        # --- Исправление ZM ---
        box = layout.box()
        box.label(text="Исправление ZM материалов", icon='TOOL_SETTINGS')
        box.label(text="Исправляет названия материалов после экспорта OBJ с Zmodeler")
        row = box.row(align=True)
        row.operator("material.fix_active_mat", text="Active mat")
        row.operator("material.fix_selected_mesh_mats", text="All mesh mats")

        # --- Суффиксы ---
        box = layout.box()
        box.label(text="Суффиксы материала", icon='SORTALPHA')
        if mat:
            box.label(text=name, icon='MATERIAL')
        else:
            box.label(text="Нет активного материала", icon='ERROR')

        col = box.column(align=True)
        _suffix_button(col, "Base", "[spec]",
                       "Базовый материал с бликом, без отражения", name)
        col = box.column(align=True)
        col.label(text="Стекло и прозрачность")
        row = col.row(align=True)
        _suffix_button(row, "Glass", "[env:4,spec,trans]",
                       "Стекло с отражением и прозрачностью", name)
        _suffix_button(row, "Alpha", "[spec,trans]",
                       "Прозрачный материал без отражения (решётки, сетки, шильдики)", name)

        col = box.column(align=True)
        col.label(text="Цвет кузова")
        row = col.row(align=True)
        _suffix_button(row, "Primary ENV", "[prim,env:4,spec]",
                       "Основной цвет кузова с отражением", name)
        _suffix_button(row, "Primary", "[prim,spec]",
                       "Основной цвет кузова без отражения", name)
        row = col.row(align=True)
        _suffix_button(row, "Secondary ENV", "[sec,env:4,spec]",
                       "Второй цвет кузова с отражением", name)
        _suffix_button(row, "Secondary", "[sec,spec]",
                       "Второй цвет кузова без отражения", name)

        col = box.column(align=True)
        col.label(text="Фары и фонари")
        row = col.row(align=True)
        _suffix_button(row, "FL", "[spec,FL]", "Передняя левая фара", name)
        _suffix_button(row, "FR", "[spec,FR]", "Передняя правая фара", name)
        row = col.row(align=True)
        _suffix_button(row, "RL", "[spec,RL]", "Задний левый фонарь", name)
        _suffix_button(row, "RR", "[spec,RR]", "Задний правый фонарь", name)

        col = box.column(align=True)
        col.label(text="Металл и зеркала")
        row = col.row(align=True)
        _suffix_button(row, "Chrome", "[env:7,spec]", "Хром (отдельная env-текстура chrome)", name)
        _suffix_button(row, "Mirror", "[env:19,spec]", "Зеркала заднего вида", name)
        row = col.row(align=True)
        _suffix_button(row, "Alum", "[env:3,spec]", "Алюминий / матовый металл", name)
        _suffix_button(row, "Rim sec", "[sec,env:3,spec]", "Диски (алюминий), красятся вторым цветом кузова", name)


classes = (
    PMT_OT_MergeIdenticalMaterialSlots,
    PMT_OT_ResetSoloMatcap,
    PMT_OT_CarbonGloss,
    PMT_OT_CarbonMatte,
    PMT_Preferences,
    PMT_PT_Panel,
    MESH_OT_remove_unused_mat,
    MESH_OT_remove_unused_mats,
    PMT_OT_MergeMaterialDuplicates,
    PMT_OT_TransformToBase,
    PMT_OT_TransformToBaseAll,
    PMT_OT_SoloBaseMat,
    PMT_OT_GlassWinds,
    PMT_OT_GlassBlack,
    PMT_OT_GlassWhite,
    PMT_OT_GlassGrey,
    PMT_OT_GlassSilver,
    PMT_OT_GlassRed,
    PMT_OT_GlassLightsOld,
    PMT_OT_AlphaBadge,
    PMT_OT_AlphaTurn,
    ResetViewportDisplayOperator,
    MATERIAL_OT_append_name,
    MATERIAL_OT_add_scene_materials,
    MaterialPanel,
    MATERIAL_OT_fix_selected_mesh_mats,
    MATERIAL_OT_fix_active_mat,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
