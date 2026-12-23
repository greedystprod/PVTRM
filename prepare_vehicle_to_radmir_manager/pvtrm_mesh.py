# pvtrm_mesh: блок Prepare meshes (имена мешей, острые рёбра, UV, origin).
import bpy
import bmesh
import re
import math
import os
from bpy.types import Panel, Operator
from .pvtrm_general import selected_meshes_or_warn


class PMT_PT_MeshPanel(Panel):
    bl_label = "Prepare Meshes"
    bl_idname = "PMT_PT_MeshPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Инструменты для подготовки мешей"

    def draw(self, context):
        layout = self.layout

        # Создаем столбец для группы кнопок
        col1 = layout.column(align=True)
        col1.operator("object.pmt_rename", icon='DUPLICATE')
        col1.operator("pmt.fix_duplicate_names", icon='GHOST_ENABLED')

        # Создаем столбец для группы кнопок
        col2 = layout.column(align=True)
        col2.operator("pmt.del_edgesplit", icon='MOD_EDGESPLIT')
        col2.operator("mesh.pmt_select_sharp_edges", icon='SNAP_VOLUME')
        col2.operator("object.mpt_fix_sharp_weld", icon='SNAP_VOLUME')
        col2.operator("object.mpt_fix_sharp", icon='SNAP_VOLUME')

        # Создаем столбец для группы кнопок
        col3 = layout.column(align=True)
        col3.operator("mesh.pmt_rename_clean_uvmaps", icon='UV')
        col3.operator("mesh.pmt_remove_uvmaps", icon='UV')
        
        # Создаем столбец для группы кнопок
        col4 = layout.column(align=True)
        col4.operator("object.set_origin_to_geometry", icon='OBJECT_ORIGIN')


class SetOriginToGeometryOperator(bpy.types.Operator):
    bl_idname = "object.set_origin_to_geometry"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Set origin to center"
    bl_description = "Отцентрировать обьект"
    
    def execute(self, context):
        bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
        return {'FINISHED'}


        
class PMT_OT_FixSharpWeld(bpy.types.Operator):
    bl_idname = "object.mpt_fix_sharp_weld"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Fix sharp with weld"
    bl_description = "Удалить ненужные шарпы со склейкой вершин на выбранном обьекте"

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            self.report({'WARNING'}, "Нет активного меша: выберите меш (объект), на котором нужно убрать шарпы")
            return {'CANCELLED'}

        # Создаем виртуальную копию меша
        mesh_copy = obj.data.copy()

        # Выполняем действия на основном меше
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.edges_select_sharp()
        bpy.ops.mesh.mark_sharp(clear=True)
        bpy.ops.mesh.remove_doubles()
        bpy.ops.object.mode_set(mode='OBJECT')

        # Добавляем модификатор DataTransfer
        mod = obj.modifiers.new(name="DataTransfer", type='DATA_TRANSFER')
        mod.object = bpy.data.objects.new(name="temp", object_data=mesh_copy)
        mod.use_loop_data = True
        mod.data_types_loops = {'CUSTOM_NORMAL'}
        mod.loop_mapping = 'TOPOLOGY'

        # Применяем модификатор
        bpy.ops.object.modifier_apply(modifier="DataTransfer")

        # Удаляем виртуальную копию меша
        bpy.data.meshes.remove(mesh_copy)

        return {'FINISHED'}


        
class PMT_OT_FixSharp(bpy.types.Operator):
    bl_idname = "object.mpt_fix_sharp"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Fix sharp no weld"
    bl_description = "Удалить ненужные шарпы без склейки вершин на выбранном обьекте"

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            self.report({'WARNING'}, "Нет активного меша: выберите меш (объект), на котором нужно убрать шарпы")
            return {'CANCELLED'}

        # Создаем виртуальную копию меша
        mesh_copy = obj.data.copy()

        # Выполняем действия на основном меше
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.edges_select_sharp()
        bpy.ops.mesh.mark_sharp(clear=True)
        bpy.ops.object.mode_set(mode='OBJECT')

        # Добавляем модификатор DataTransfer
        mod = obj.modifiers.new(name="DataTransfer", type='DATA_TRANSFER')
        mod.object = bpy.data.objects.new(name="temp", object_data=mesh_copy)
        mod.use_loop_data = True
        mod.data_types_loops = {'CUSTOM_NORMAL'}
        mod.loop_mapping = 'TOPOLOGY'

        # Применяем модификатор
        bpy.ops.object.modifier_apply(modifier="DataTransfer")

        # Удаляем виртуальную копию меша
        bpy.data.meshes.remove(mesh_copy)

        return {'FINISHED'}


class PMT_OT_RenameAndCleanUVMaps(bpy.types.Operator):
    bl_idname = "mesh.pmt_rename_clean_uvmaps"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Fix UV maps"
    bl_description = "Переименовывает 1й в очереди UV канал в номинальный и удаляет остальные ниже него"

    def execute(self, context):
        if not selected_meshes_or_warn(self, context, "исправления UV-карт"):
            return {'CANCELLED'}
        for obj in context.selected_objects:
            if obj.type == 'MESH':
                uv_layers = obj.data.uv_layers

                if len(uv_layers) > 0:
                    uv_layers[0].name = 'UVMap'
                    for i in range(len(uv_layers) - 1, 0, -1):
                        uv_layers.remove(uv_layers[i])

        return {'FINISHED'}


class PMT_OT_RemoveUVMaps(bpy.types.Operator):
    bl_idname = "mesh.pmt_remove_uvmaps"
    bl_label = "Remove UV Maps"
    bl_description = "Удаляет все UV Maps с выделенных активных объектов"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        selected_objects = selected_meshes_or_warn(self, context, "удаления UV-карт")
        if not selected_objects:
            return {'CANCELLED'}
        for obj in selected_objects:
            uv_textures = obj.data.uv_layers
            while uv_textures:
                uv_textures.remove(uv_textures.active)

        self.report({'INFO'}, "UV-карты удалены с выбранных объектов")
        return {'FINISHED'}


class PMT_OT_SelectSharpEdges(bpy.types.Operator):
    bl_idname = "mesh.pmt_select_sharp_edges"
    bl_label = "Select sharp edges"
    bl_description = "Выделяет все шарпы на выделенных полигонах/гранях/вершинах в режиме редактирования"

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            self.report({'WARNING'}, "Нет активного меша: выберите меш (объект)")
            return {'CANCELLED'}
        if context.mode != 'EDIT_MESH':
            self.report({'WARNING'}, "Перейдите в режим редактирования (Edit Mode, клавиша Tab) и выделите нужные грани")
            return {'CANCELLED'}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)

        # Сбрасываем текущее выделение
        for e in bm.edges:
            e.select = False

        # Выделяем sharp грани
        for edge in bm.edges:
            if edge.smooth is False:
                edge.select = True

        # Обновляем меш
        bmesh.update_edit_mesh(me)
        return {'FINISHED'}


    
class PMT_OT_DelEdgeSplit(Operator):
    bl_label = "Delete edge split"
    bl_idname = "pmt.del_edgesplit"
    bl_options = {'REGISTER', 'UNDO'}
    bl_description = "Удалить модификатор Edge Split с выбранного обьекта"

    def execute(self, context):
        if not selected_meshes_or_warn(self, context, "удаления Edge Split"):
            return {'CANCELLED'}
        selected_objects = bpy.context.selected_objects
        for obj in selected_objects:
            if obj.type == 'MESH':
                modifier = obj.modifiers.get("EdgeSplit")
                if modifier:
                    obj.modifiers.remove(modifier)
        return {'FINISHED'}


    
class PMT_OT_Rename(Operator):
    bl_idname = "object.pmt_rename"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Copy name to data"
    bl_description = "Копирует визуальное название меша в фактическое / копирует название с меша в дату"

    def execute(self, context):
        if not selected_meshes_or_warn(self, context, "копирования названия в data"):
            return {'CANCELLED'}
        # Copy the name to all selected objects' datablocks
        for obj in context.selected_objects:
            if obj.type == 'MESH' and obj.name != obj.data.name:
                obj.data.name = obj.name

        return {'FINISHED'}


       
# ================== ИСПРАВЛЕНИЕ ИМЁН ПОСЛЕ ИМПОРТА ИЗ 3DS MAX ==================

_BLENDER_NUM_SUFFIX = re.compile(r"(\.\d+)$")


def dedup_name(name: str) -> str:
    """
    chassis_chassis            -> chassis
    forks_front_forks_front    -> forks_front
    wheel_rear_wheel_rear.001  -> wheel_rear.001   (суффикс Blender сохраняется)
    door_lf_ok                 -> door_lf_ok       (не дубль, не меняется)
    Имя считается дублем, если его токены (разделитель "_") состоят из двух
    одинаковых половин. Регистр при сравнении не учитывается.
    """
    m = _BLENDER_NUM_SUFFIX.search(name)
    suffix = m.group(1) if m else ""
    base = name[:-len(suffix)] if suffix else name
    tokens = base.split("_")
    n = len(tokens)
    if n >= 2 and n % 2 == 0:
        half = n // 2
        if [t.lower() for t in tokens[:half]] == [t.lower() for t in tokens[half:]]:
            return "_".join(tokens[:half]) + suffix
    return name


class PMT_OT_FixDuplicateNames(bpy.types.Operator):
    bl_idname = "pmt.fix_duplicate_names"
    bl_label = "Fix 3ds max mesh names"
    bl_description = ("Исправляет задвоенные имена после импорта из 3ds Max (chassis_chassis в chassis). Работает по выделенным, а если ничего не выделено, то по всей коллекции")
    bl_options = {'REGISTER', 'UNDO'}

    fix_data: bpy.props.BoolProperty(
        name="Также имена мешей (data)",
        description="Исправлять и имена данных меша, не только объекта",
        default=True,
    )

    def execute(self, context):
        objs = list(context.selected_objects)
        if not objs:
            lc = context.view_layer.active_layer_collection
            objs = list(lc.collection.objects) if lc else []
        if not objs:
            self.report({'WARNING'}, "Нет выделенных объектов и активной коллекции")
            return {'CANCELLED'}

        renamed = 0
        collisions = []
        for obj in objs:
            new = dedup_name(obj.name)
            if new != obj.name:
                wanted = new
                obj.name = new
                renamed += 1
                if obj.name != wanted:          # такое имя уже занято, Blender добавил .001
                    collisions.append("%s -> %s" % (wanted, obj.name))

            if self.fix_data and obj.data is not None and hasattr(obj.data, "name"):
                new_data = dedup_name(obj.data.name)
                if new_data != obj.data.name:
                    obj.data.name = new_data

        msg = "Исправлено имён объектов: %d" % renamed
        if collisions:
            msg += "\nИмя уже занято, добавлен суффикс:\n" + "\n".join(collisions)
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


classes = (
    PMT_OT_FixDuplicateNames,
    PMT_PT_MeshPanel,
    PMT_OT_Rename,
    PMT_OT_RenameAndCleanUVMaps,
    PMT_OT_RemoveUVMaps,
    PMT_OT_DelEdgeSplit,
    PMT_OT_SelectSharpEdges,
    PMT_OT_FixSharpWeld,
    PMT_OT_FixSharp,
    SetOriginToGeometryOperator,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
