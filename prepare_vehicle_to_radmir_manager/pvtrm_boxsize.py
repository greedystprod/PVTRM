# pvtrm_boxsize: габаритный бокс автомобиля (Create Car Size Box).
import bpy
from bpy.types import Panel, Operator

BOX_NAME = "CarSizeBox"
BOX_SCALE_FACTOR = 1.1          # Scale to 110%
_FLAG = "pmmg_scaled110"        # отметка на объекте: сейчас он в масштабе 110%


def _get_box(scene):
    return scene.objects.get(BOX_NAME)


def _apply_scale_state(obj, enabled):
    """Приводит бокс к масштабу 110% (enabled) или обратно к 100%, не накапливая ошибку."""
    was = bool(obj.get(_FLAG, False))
    if enabled and not was:
        obj.scale = tuple(v * BOX_SCALE_FACTOR for v in obj.scale)
    elif not enabled and was:
        obj.scale = tuple(v / BOX_SCALE_FACTOR for v in obj.scale)
    obj[_FLAG] = bool(enabled)


def _scaled_update(self, context):
    obj = _get_box(context.scene)
    if obj is not None:
        _apply_scale_state(obj, self.car_box_scaled)


class PMT_PT_CreateCarSizeBoxPanel(Panel):
    bl_label = "Create Car Size Box"
    bl_idname = "PMT_PT_CreateCarSizeBoxPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        exists = _get_box(scene) is not None

        box = layout.box()
        col = box.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(scene, "car_box_length")
        col.prop(scene, "car_box_width")
        col.prop(scene, "car_box_height")

        k = BOX_SCALE_FACTOR if scene.car_box_scaled else 1.0
        info = box.row()
        info.alignment = 'CENTER'
        info.label(text="%d x %d x %d mm" % (scene.car_box_width * k, scene.car_box_length * k,
                                              scene.car_box_height * k), icon='CUBE')

        row = layout.row()
        row.scale_y = 1.4
        row.operator("mesh.pmt_create_car_size_box",
                     text="Update Box" if exists else "Create Box",
                     icon='FILE_REFRESH' if exists else 'MESH_CUBE')

        row = layout.row()
        row.scale_y = 1.2
        row.prop(scene, "car_box_scaled", toggle=True,
                 icon='FULLSCREEN_ENTER' if scene.car_box_scaled else 'FULLSCREEN_EXIT')


class PMT_OT_CreateCarSizeBox(Operator):
    bl_idname = "mesh.pmt_create_car_size_box"
    bl_options = {'REGISTER', 'UNDO'}
    bl_label = "Create Car Size Box"
    bl_description = "Создать бокс размера автомобиля, а если он уже есть, обновить его размеры"

    def execute(self, context):
        scene = context.scene
        length_m = scene.car_box_length / 1000.0
        width_m = scene.car_box_width / 1000.0
        height_m = scene.car_box_height / 1000.0

        obj = _get_box(scene)
        if obj is None:
            bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))
            obj = context.active_object
            obj.name = BOX_NAME

        obj.scale = (width_m / 2, length_m / 2, height_m / 2)
        obj[_FLAG] = False
        _apply_scale_state(obj, scene.car_box_scaled)
        return {'FINISHED'}


classes = (
    PMT_OT_CreateCarSizeBox,
    PMT_PT_CreateCarSizeBoxPanel,
)

_PROPS = ("car_box_length", "car_box_width", "car_box_height", "car_box_scaled")


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    S = bpy.types.Scene
    S.car_box_length = bpy.props.FloatProperty(
        name="Length (Длина)", default=2000.0, min=1.0, precision=0,
        description="Длина габаритного бокса автомобиля в миллиметрах")
    S.car_box_width = bpy.props.FloatProperty(
        name="Width (Ширина)", default=1000.0, min=1.0, precision=0,
        description="Ширина габаритного бокса автомобиля в миллиметрах")
    S.car_box_height = bpy.props.FloatProperty(
        name="Height (Высота)", default=600.0, min=1.0, precision=0,
        description="Высота габаритного бокса автомобиля в миллиметрах")
    S.car_box_scaled = bpy.props.BoolProperty(
        name="Scale to 110%", default=False, update=_scaled_update,
        description="Включено: бокс в масштабе 110%. Выключено: обратно в масштабе 100%")


def unregister():
    for name in _PROPS:
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
