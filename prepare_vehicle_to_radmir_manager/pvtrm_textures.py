# pvtrm_textures: блок Prepare textures (загрузка, переименование и очистка текстур).
import bpy
import bmesh
import re
import math
import os
from bpy.types import Panel, Operator
from .pvtrm_general import (
    get_textures_dir, get_temp_textures_dir, get_texture_extension, get_env_texture, get_env_texture_special,
    clean_material_key, active_material_or_warn, used_mesh_materials, material_has_base_texture, material_base_images, write_log, popup_text,
)


class PMT_OT_LoadTextureForActiveMat(bpy.types.Operator):
    bl_idname = "pmt.load_texture_for_active"
    bl_label = "Load Solo Texture"
    bl_description = "Загружает текстуру для активного материала: сначала TempTex, потом Vehicle"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}

        if not mat.use_nodes:
            self.report(
                {'WARNING'},
                "Нет активного материала или материал не использует Nodes"
            )
            return {'CANCELLED'}

        # ---------------------------------------------------------
        # Очищаем имя материала
        # ---------------------------------------------------------

        # Убираем всё в квадратных скобках
        # palette_2 [spec] -> palette_2
        # palette_2 [normal] -> palette_2
        clean_name = re.sub(r"\s*\[.*?\]", "", mat.name)

        # Убираем всё после двух или более _
        # palette_2__spec -> palette_2
        # palette_2___normal -> palette_2
        clean_name = re.split(r"_{2,}", clean_name)[0]

        # Приводим к нижнему регистру
        clean_name = clean_name.lower().strip().replace(' ', '_')
        if clean_name.startswith('zm_'):  # префикс Rename ALPHA к текстуре не относится
            clean_name = clean_name[3:]

        texture_path = None
        texture_folder = None

        # ---------------------------------------------------------
        # Функция поиска текстуры
        # ---------------------------------------------------------

        def find_texture(folder_path):

            if not os.path.exists(folder_path):
                return None

            # Поддерживаемые форматы
            extensions = (get_texture_extension(),)

            # Собираем доступные текстуры
            available_textures = {}

            for file in os.listdir(folder_path):

                if file.lower().endswith(extensions):

                    texture_name = os.path.splitext(file)[0].lower()

                    available_textures[texture_name] = file

            # -----------------------------------------------------
            # 1. Точное совпадение
            # -----------------------------------------------------

            if clean_name in available_textures:

                return os.path.join(
                    folder_path,
                    available_textures[clean_name]
                )

            return None

        # ---------------------------------------------------------
        # 1. Сначала ищем в TempTex
        # ---------------------------------------------------------

        temp_path = get_temp_textures_dir()

        texture_path = find_texture(temp_path)

        if texture_path:
            texture_folder = "TEMP"

        # ---------------------------------------------------------
        # 2. Если не нашли — ищем в Vehicle
        # ---------------------------------------------------------

        if not texture_path:

            vehicle_path = get_textures_dir()

            texture_path = find_texture(vehicle_path)

            if texture_path:
                texture_folder = "VEHICLE"

        # ---------------------------------------------------------
        # Если текстура нигде не найдена
        # ---------------------------------------------------------

        if not texture_path:

            if not os.path.isdir(temp_path) and not os.path.isdir(get_textures_dir()):
                self.report(
                    {'ERROR'},
                    "Папки текстур не найдены. Укажите пути в настройках аддона "
                    "(Edit > Preferences > Add-ons > Prepare Vehicle To Radmir Manager)"
                )
                return {'CANCELLED'}

            self.report(
                {'WARNING'},
                f"Текстура для '{clean_name}' не найдена ни в TempTex, ни в Vehicle"
            )

            return {'CANCELLED'}

        # ---------------------------------------------------------
        # Загружаем текстуру
        # ---------------------------------------------------------

        try:

            texture = bpy.data.images.load(
                texture_path,
                check_existing=True
            )

            texture.name = os.path.basename(texture_path)

        except Exception as e:

            self.report(
                {'ERROR'},
                f"Не удалось загрузить текстуру: {e}"
            )

            return {'CANCELLED'}

        # ---------------------------------------------------------
        # Находим Principled BSDF
        # ---------------------------------------------------------

        bsdf = next(
            (
                node for node in mat.node_tree.nodes
                if node.type == 'BSDF_PRINCIPLED'
            ),
            None
        )

        if not bsdf:

            self.report(
                {'WARNING'},
                "Не найден Principled BSDF"
            )

            return {'CANCELLED'}

        # ---------------------------------------------------------
        # Удаляем старые TEX_IMAGE
        # ---------------------------------------------------------

        for node in list(mat.node_tree.nodes):

            if (
                node.type == 'TEX_IMAGE'
                and node.outputs['Color'].is_linked
            ):

                mat.node_tree.nodes.remove(node)

        # ---------------------------------------------------------
        # Создаём новый Image Texture
        # ---------------------------------------------------------

        tex_node = mat.node_tree.nodes.new(
            'ShaderNodeTexImage'
        )

        tex_node.image = texture

        tex_node.location = (
            bsdf.location.x - 300,
            bsdf.location.y
        )

        # ---------------------------------------------------------
        # Подключаем к Base Color
        # ---------------------------------------------------------

        mat.node_tree.links.new(
            bsdf.inputs['Base Color'],
            tex_node.outputs['Color']
        )

        # ---------------------------------------------------------
        # Отчёт
        # ---------------------------------------------------------

        self.report(
            {'INFO'},
            f"Загружена текстура из {texture_folder}: {texture.name}"
        )

        return {'FINISHED'}


class PMT_PT_TexPanel(Panel):
    bl_label = "Prepare Textures"
    bl_idname = "PMT_PT_TexPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Инструменты для подготовки текстур"
    
    def draw(self, context):
        layout = self.layout
    
        # Создаем столбец для группы кнопок
        col1 = layout.column(align=True)
        col1.operator("object.add_solo_empty_texture", icon='ADD')
        col1.operator("pmt.add_texture_to_metallic", icon='ADD')
        
         # Создаем столбец для группы кнопок
        col2 = layout.column(align=True)
        col2.operator("pmt.load_vehicle_textures", icon='IMPORT')
        col2.operator("pmt.load_temp_textures", icon='IMPORT')
        col2.operator("pmt.load_texture_for_active", icon='IMPORT')
        
        # Создаем столбец для группы кнопок
        col3 = layout.column(align=True)
        col3.operator("pmt.tex_name", icon='GREASEPENCIL')
        col3.operator("object.add_alphaprefix", icon='GREASEPENCIL')
        
        # Создаем столбец для группы кнопок
        col4 = layout.column(align=True)
        col4.operator("pmt.delete_tex", icon='TRASH')
        col4.operator("pmt.del_unused_tex", icon='TRASH')
        col4.operator("pmt.clean_scene_assets", icon='TRASH')


class AddAlphaPrefixOperator(bpy.types.Operator):
    bl_idname = "object.add_alphaprefix"
    bl_label = "Rename ALPHA"
    bl_description = "Все материалы с прозрачностью занести в конец списка материалов"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        for mat in bpy.data.materials:
            if 'trans' in mat.name.lower() and not mat.name.startswith('zm_'):
                mat.name = 'zm_' + mat.name
        return {'FINISHED'}


class PMT_OT_TexName(Operator):
    bl_label = "Rename as texture"
    bl_idname = "pmt.tex_name"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Переименовать материал на базе названия текстуры"

    def execute(self, context):
        obj = context.active_object
        mat = obj.active_material if obj else None
        if mat is None or not mat.use_nodes:
            self.report({'WARNING'}, "Нет активного материала или материал не использует Nodes")
            return {'CANCELLED'}

        # Берём только узлы, в которых реально загружена картинка (пустой узел после Add texture solo пропускаем).
        # Сначала текстуры для Base Color, env-отражения (на Metallic) - только если других нет.
        images = material_base_images(mat)
        if not images:
            images = [n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
        if not images:
            self.report({'WARNING'}, "В материале нет загруженной текстуры (узел Image Texture пустой). "
                                     "Сначала загрузите текстуру (Load ... TEX)")
            return {'CANCELLED'}

        mat.name = os.path.splitext(images[0].name)[0]
        return {'FINISHED'}


class AddSoloEmptyTextureOperator(bpy.types.Operator):
    bl_idname = "object.add_solo_empty_texture"
    bl_label = "Add texture solo"
    bl_description = "Добавить пустую текстурную карту к активному материалу и связать её с базовым цветом"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        # Получаем активный материал из активного объекта
        obj = context.active_object
        if obj and obj.active_material:
            mat = obj.active_material
            if mat.use_nodes:
                # Находим узел Principled BSDF
                bsdf = next((node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
                
                # Находим существующий узел Image Texture, связанный с Base Color
                tex_image = next((node for node in mat.node_tree.nodes if node.type == 'TEX_IMAGE' and node.outputs.get("Color").links), None)
                
                # Удаляем старый узел Image Texture, если он существует
                if tex_image:
                    mat.node_tree.nodes.remove(tex_image)
                
                # Создаем новый узел Image Texture
                tex_image = mat.node_tree.nodes.new('ShaderNodeTexImage')
                tex_image.image = None
                tex_image.location = (bsdf.location.x - 300, bsdf.location.y)
                mat.node_tree.links.new(bsdf.inputs['Base Color'], tex_image.outputs['Color'])

            self.report({'INFO'}, "Текстура успешно добавлена в активный материал")
        else:
            self.report({'WARNING'}, "Нет активного материала для изменения")
        
        return {'FINISHED'}


        
class PMT_OT_AddTexture(Operator):
    bl_label = "Add texture ENV"
    bl_idname = "pmt.add_texture_to_metallic"
    bl_description = "Присоединить текстуру отражений к таковым материалам"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        base_texture_path = get_textures_dir()
        default_texture_file = get_env_texture()
        special_texture_file = get_env_texture_special()

        for mat in bpy.data.materials:
            mat_name_lower = mat.name.lower()
            if 'env' in mat_name_lower:
                if 'env:7' in mat_name_lower:
                    texture_file = special_texture_file
                else:
                    texture_file = default_texture_file

                texture_name = texture_file  # Используем имя файла в качестве имени текстуры
                texture = bpy.data.images.get(texture_name)

                if not texture:  # Если текстура не найдена, загружаем её
                    try:
                        texture_path = os.path.join(base_texture_path, texture_file)
                        texture = bpy.data.images.load(texture_path)
                        texture.name = texture_name  # Устанавливаем имя файла в качестве имени текстуры
                    except RuntimeError as e:
                        self.report({'WARNING'}, f"Не удалось загрузить текстуру: {e}")
                        continue

                if mat.use_nodes:
                    bsdf = next((node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
                    if bsdf:
                        # Проверяем, есть ли уже присоединенная текстура к материалу
                        existing_textures = [node for node in mat.node_tree.nodes if node.type == 'TEX_IMAGE' and node.image]
                        if not any(existing_texture.image == texture for existing_texture in existing_textures):
                            # Создание узла Image Texture
                            tex_image = mat.node_tree.nodes.new('ShaderNodeTexImage')
                            tex_image.image = texture
                            tex_image.location = (bsdf.location.x - 300, bsdf.location.y - 280)
                            # Связываем Image Texture с Metallic
                            mat.node_tree.links.new(bsdf.inputs['Metallic'], tex_image.outputs['Color'])

        return {'FINISHED'}


# ================== ЗАГРУЗКА ТЕКСТУР ИЗ ПАПОК VEHICLE И TEMP ==================

LOG_NAME = "PVTRM_LOG"


def _list_textures(folder):
    """{имя без расширения (нижний регистр): имя файла} для файлов выбранного формата."""
    if not os.path.isdir(folder):
        return {}
    ext = get_texture_extension()
    return {
        os.path.splitext(f)[0].lower(): f
        for f in os.listdir(folder)
        if f.lower().endswith(ext)
    }


def _match_texture(available, key):
    """Строго точное совпадение: имя материала до двойного подчёркивания == имя файла."""
    return available.get(key)


def _link_texture(mat, texture):
    """Подключает картинку к Base Color материала (если такой картинки в нём ещё нет)."""
    if not (mat.use_nodes and texture):
        return
    bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not bsdf:
        return
    if any(n.type == 'TEX_IMAGE' and n.image == texture for n in mat.node_tree.nodes):
        return
    tex_image = mat.node_tree.nodes.new('ShaderNodeTexImage')
    tex_image.image = texture
    tex_image.location = (bsdf.location.x - 300, bsdf.location.y)
    mat.node_tree.links.new(bsdf.inputs['Base Color'], tex_image.outputs['Color'])


def _apply_folder_textures(folder):
    """Загружает из папки текстуры по именам всех материалов.
    Возвращает (найдено [(mat, файл)], не найдено [mat], не читается [(mat, файл)])."""
    available = _list_textures(folder)
    found, not_found, broken = [], [], []

    for mat in bpy.data.materials:
        texture_file = _match_texture(available, clean_material_key(mat.name))
        if not texture_file:
            not_found.append(mat)
            continue

        if texture_file in bpy.data.images:
            texture = bpy.data.images[texture_file]
        else:
            try:
                texture = bpy.data.images.load(os.path.join(folder, texture_file))
                texture.name = texture_file
            except RuntimeError:
                broken.append((mat, texture_file))
                continue

        _link_texture(mat, texture)
        found.append((mat, texture_file))

    return found, not_found, broken


def _run_texture_load(op, title, folder, other_title, other_folder, folder_missing_hint):
    """Общая часть Load VEHICLE TEX / Load TEMP TEX.

    Для материалов, которым эта папка не дала текстуру, смотрим во вторую папку (без загрузки):
      - лежит там -> просто подсказка (это не ошибка),
      - нет нигде  -> настоящая нехватка, она и попадает в отчёт как проблема."""
    if not os.path.isdir(folder):
        op.report({'ERROR'}, folder_missing_hint % folder)
        return {'CANCELLED'}

    ext = get_texture_extension()
    found, not_found, broken = _apply_folder_textures(folder)
    other_available = _list_textures(other_folder)
    used = used_mesh_materials()

    # Материалы, у которых после этой загрузки всё ещё нет текстуры (на уже оттекстуренные не ругаемся)
    pending = [m for m in not_found if not material_has_base_texture(m)]
    pending_used = [m for m in pending if m in used]
    skipped_unused = len(pending) - len(pending_used)

    in_other, nowhere = [], []
    for mat in pending_used:
        key = clean_material_key(mat.name)
        other_file = _match_texture(other_available, key)
        if other_file:
            in_other.append((mat, other_file))
        else:
            nowhere.append((mat, key + ext))

    lines = [
        "=== %s ===" % title,
        "Папка: %s" % folder,
        "Формат: %s" % ext,
        "Подключено текстур: %d" % len(found),
    ]
    if broken:
        lines.append("")
        lines.append("Файл найден, но не читается (%d):" % len(broken))
        lines += ["  %s  ->  %s" % (m.name, f) for m, f in broken]
    if in_other:
        lines.append("")
        lines.append("Нет здесь, но есть в папке %s (%d) - загрузи её кнопкой:" % (other_title, len(in_other)))
        lines += ["  %s  ->  %s" % (m.name, f) for m, f in in_other]
    if nowhere:
        lines.append("")
        lines.append("НЕТ НИ В VEHICLE, НИ В TEMP (%d) - материал  ->  ожидаемый файл:" % len(nowhere))
        lines += ["  %s  ->  %s" % (m.name, f) for m, f in nowhere]
    if skipped_unused:
        lines.append("")
        lines.append("Не показано материалов без объектов (не используются в сцене): %d" % skipped_unused)
    write_log(LOG_NAME, lines)

    if nowhere:
        items = ["%s  ->  %s" % (m.name, f) for m, f in nowhere]
        op.report({'WARNING'}, popup_text(
            "%s: нет текстур ни в Vehicle, ни в Temp (%d):" % (title, len(nowhere)), items, LOG_NAME))
    elif broken:
        items = ["%s  ->  %s" % (m.name, f) for m, f in broken]
        op.report({'WARNING'}, popup_text("%s: файлы не читаются (%d):" % (title, len(broken)), items, LOG_NAME))
    elif in_other:
        op.report({'INFO'}, "%s: подключено %d. Ещё %d материалов ждут текстуры из %s (список в Text: %s)"
                  % (title, len(found), len(in_other), other_title, LOG_NAME))
    else:
        op.report({'INFO'}, "%s: подключено %d, все материалы с текстурами" % (title, len(found)))
    return {'FINISHED'}


class PMT_OT_LoadVehicleTextures(Operator):
    bl_label = "Load VEHICLE TEX"
    bl_idname = "pmt.load_vehicle_textures"
    bl_description = ("Загрузка общих текстур. В отчёте только те материалы, текстуры которых нет "
                      "ни в Vehicle, ни в Temp. Полный список пишется в Text: PVTRM_LOG")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return _run_texture_load(
            self, "Load VEHICLE TEX", get_textures_dir(), "Temp", get_temp_textures_dir(),
            "Папка общих текстур не найдена: %s\n"
            "Укажите путь в настройках аддона (Edit > Preferences > Add-ons > Prepare Vehicle To Radmir Manager)")


class PMT_OT_LoadTempTextures(Operator):
    bl_label = "Load TEMP TEX"
    bl_idname = "pmt.load_temp_textures"
    bl_description = ("Загрузка временных текстур. В отчёте только те материалы, текстуры которых нет "
                      "ни в Temp, ни в Vehicle. Полный список пишется в Text: PVTRM_LOG")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return _run_texture_load(
            self, "Load TEMP TEX", get_temp_textures_dir(), "Vehicle", get_textures_dir(),
            "Папка временных текстур не найдена: %s\n"
            "Укажите путь в настройках аддона (Edit > Preferences > Add-ons > Prepare Vehicle To Radmir Manager)")


class PMT_OT_DeleteTex(Operator):
    bl_label = "Delete textures"
    bl_idname = "pmt.delete_tex"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Удалить все текстуры и карты нормалей из активного материала"

    def execute(self, context):
        active_material = active_material_or_warn(self, context)
        if active_material is None:
            return {'CANCELLED'}
        removed_textures_names = []

        if active_material and active_material.use_nodes:
            nodes_to_remove = [node for node in active_material.node_tree.nodes if node.type in ('TEX_IMAGE', 'NORMAL_MAP')]
            for node in nodes_to_remove:
                if hasattr(node, 'image') and node.image:
                    removed_textures_names.append(node.image.name)
                active_material.node_tree.nodes.remove(node)

            if removed_textures_names:
                self.report({'INFO'}, f"Удалены текстуры и карты нормалей из материала:\n" + "\n".join(removed_textures_names))
            else:
                self.report({'INFO'}, "Нет текстур или карт нормалей для удаления")
        else:
            self.report({'WARNING'}, "Нет активного материала или материал не использует узлы")

        return {'FINISHED'}


class PMT_OT_DelUnusedTex(Operator):
    bl_label = "Delete unused tex."
    bl_idname = "pmt.del_unused_tex"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Удалить неиспользуемые текстуры со сцены"

    def execute(self, context):
        def remove_unused_textures_images():
            used_textures = set()
            removed_textures_names = []

            # Собираем список всех использованных текстур
            for obj in bpy.data.objects:
                if obj.type == 'MESH':
                    for slot in obj.material_slots:
                        if slot.material and slot.material.use_nodes:
                            for node in slot.material.node_tree.nodes:
                                if node.type == 'TEX_IMAGE' and node.image:
                                    used_textures.add(node.image)

            # Удаляем неиспользуемые текстуры
            unused_textures = set(bpy.data.images) - used_textures
            for texture in unused_textures:
                removed_textures_names.append(texture.name)
                bpy.data.images.remove(texture)

            return removed_textures_names

        removed_textures_names = remove_unused_textures_images()
        if removed_textures_names:
            self.report({'INFO'}, "Удалены неиспользуемые текстуры:\n" + "\n".join(removed_textures_names))
        else:
            self.report({'INFO'}, "Неиспользуемые текстуры не найдены")

        return {'FINISHED'}


        
class PMT_OT_CleanSceneAssets(Operator):
    bl_label = "Delete scene assets"
    bl_idname = "pmt.clean_scene_assets"
    bl_description = "Полная чистка сцены от неиспользуемых мешей, текстур, материалов и истории"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        # Фиксируем списки до очистки для отчета
        initial_images = set(img.name for img in bpy.data.images)
        initial_meshes = set(mesh.name for mesh in bpy.data.meshes)
        initial_materials = set(mat.name for mat in bpy.data.materials)

        # Циклическая очистка неиспользуемых блоков (orphan data)
        iterations = 0
        while iterations < 10:
            purged = bpy.data.orphans_purge()
            if purged == 0:
                break
            iterations += 1

        # Вычисляем удаленные элементы
        removed_images = initial_images - set(img.name for img in bpy.data.images)
        removed_meshes = initial_meshes - set(mesh.name for mesh in bpy.data.meshes)
        removed_materials = initial_materials - set(mat.name for mat in bpy.data.materials)

        # Формируем отчет
        report_lines = []
        if removed_meshes:
            report_lines.append(f"Меши ({len(removed_meshes)}):\n" + "\n".join(f"  - {name}" for name in removed_meshes))
        if removed_images:
            report_lines.append(f"Текстуры ({len(removed_images)}):\n" + "\n".join(f"  - {name}" for name in removed_images))
        if removed_materials:
            report_lines.append(f"Материалы ({len(removed_materials)}):\n" + "\n".join(f"  - {name}" for name in removed_materials))

        if report_lines:
            full_report = "Глубокая чистка завершена:\n\n" + "\n\n".join(report_lines)
            self.report({'INFO'}, full_report)
        else:
            self.report({'INFO'}, "Неиспользуемые данные не найдены. Сцена чиста.")

        return {'FINISHED'}


classes = (
    PMT_OT_TexName,
    PMT_PT_TexPanel,
    AddSoloEmptyTextureOperator,
    PMT_OT_DeleteTex,
    PMT_OT_AddTexture,
    PMT_OT_DelUnusedTex,
    AddAlphaPrefixOperator,
    PMT_OT_LoadVehicleTextures,
    PMT_OT_LoadTempTextures,
    PMT_OT_LoadTextureForActiveMat,
    PMT_OT_CleanSceneAssets,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
