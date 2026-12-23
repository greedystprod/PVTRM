import os

import bpy
from bpy.types import Operator, Panel

from . import pvtrm_fbxcore

# Окно в боковой панели 3D-вида (N), вкладка Tool: достать вшитые текстуры из FBX в папку.
# Работа - чистый разбор файла (pvtrm_fbxcore.py), в сцену ничего не импортируется.

LOG_NAME = "FBX_TEXTURES_LOG"


def _popup(context, text, icon='INFO'):
    try:
        def draw(self, ctx):
            for line in text.split("\n"):
                self.layout.label(text=line)
        context.window_manager.popup_menu(draw, title="FBX Textures", icon=icon)
    except Exception:
        pass


def _write_log(lines):
    try:
        text = bpy.data.texts.get(LOG_NAME) or bpy.data.texts.new(LOG_NAME)
        text.clear()
        text.write("\n".join(lines) + "\n")
    except Exception:
        pass


class PMT_OT_ExtractFbxTextures(Operator):
    bl_idname = "pmt.extract_fbx_textures"
    bl_label = "Extract textures"
    bl_description = ("Достать вшитые в FBX текстуры в папку. Если папка не указана, создаётся <имя FBX>_textures рядом с файлом. "
                      "Сам FBX не меняется")

    def execute(self, context):
        scene = context.scene
        fbx = bpy.path.abspath(scene.pvtrm_fbx_file) if scene.pvtrm_fbx_file else ""
        if not fbx or not os.path.isfile(fbx):
            self.report({'WARNING'}, "Укажите FBX файл")
            return {'CANCELLED'}
        if scene.pvtrm_fbx_out:
            out_dir = bpy.path.abspath(scene.pvtrm_fbx_out)
        else:
            out_dir = os.path.join(os.path.dirname(fbx), os.path.splitext(os.path.basename(fbx))[0] + "_textures")

        try:
            rep = pvtrm_fbxcore.extract(fbx, out_dir)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            _popup(context, str(e), 'ERROR')
            return {'CANCELLED'}
        except OSError as e:
            self.report({'ERROR'}, "Ошибка чтения/записи файла: %s" % e)
            _popup(context, "Ошибка чтения/записи файла:\n%s" % e, 'ERROR')
            return {'CANCELLED'}

        _write_log(pvtrm_fbxcore.build_log(fbx, rep))
        n_ok, n_skip = len(rep["extracted"]), len(rep["skipped"])
        if n_ok:
            msg = "Извлечено текстур: %d\nПапка: %s" % (n_ok, rep["out_dir"])
        else:
            msg = "В этом FBX нет вшитых текстур"
        if n_skip:
            msg += "\nТолько путь без файла: %d\nПодробности: Text %s" % (n_skip, LOG_NAME)
        self.report({'INFO' if n_ok else 'WARNING'}, msg.replace("\n", ". "))
        _popup(context, msg, 'INFO' if n_ok else 'ERROR')
        return {'FINISHED'}


class PMT_PT_FbxTexturesPanel(Panel):
    bl_label = "FBX Textures"
    bl_idname = "PMT_PT_FbxTexturesPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tool"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        col = layout.column(align=True)
        col.label(text="FBX файл:")
        col.prop(scene, "pvtrm_fbx_file", text="")
        col.label(text="Папка для текстур (можно пусто):")
        col.prop(scene, "pvtrm_fbx_out", text="")
        layout.operator(PMT_OT_ExtractFbxTextures.bl_idname, icon='IMAGE_DATA')


classes = (PMT_OT_ExtractFbxTextures, PMT_PT_FbxTexturesPanel)


def register():
    bpy.types.Scene.pvtrm_fbx_file = bpy.props.StringProperty(
        name="FBX", subtype='FILE_PATH', default="",
        description="FBX файл с вшитыми текстурами")
    bpy.types.Scene.pvtrm_fbx_out = bpy.props.StringProperty(
        name="Папка", subtype='DIR_PATH', default="",
        description="Куда сохранить текстуры. Пусто: папка <имя FBX>_textures рядом с FBX")
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in ("pvtrm_fbx_file", "pvtrm_fbx_out"):
        try:
            delattr(bpy.types.Scene, prop)
        except AttributeError:
            pass
