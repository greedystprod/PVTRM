import os

import bpy
from bpy.types import Operator, Panel

from . import pvtrm_mtlfix

# Окно в боковой панели 3D-вида (N), вкладка Tool: перенос параметров материалов из MTL донора (экспорт из Blender)
# в MTL после ZModeler. Работа - чистый текст (pvtrm_mtlfix.py), в сцену ничего не импортируется.

LOG_NAME = "PVTRM_MTL_FIX"


def _donor_path(scene):
    """Донор: выбранный в поле, иначе последний экспорт этой сцены через Better OBJ (если он записан)."""
    chosen = scene.pvtrm_donor_obj
    if chosen:
        return bpy.path.abspath(chosen), False
    rec = scene.get("bobj_last_export")
    if rec and not str(rec).lower().endswith("_updated.obj"):
        return bpy.path.abspath(str(rec)), True
    return "", False


def _donor_valid(path):
    """Донор существует и у него находится MTL."""
    if not path or not os.path.isfile(path):
        return False
    if path.lower().endswith(".mtl"):
        return True
    return pvtrm_mtlfix.find_mtl_for_obj(path) is not None


def _blend_matches(zm_obj):
    """Имя сохранённого .blend (без расширения) совпадает с именем OBJ после ZModeler."""
    blend = bpy.data.filepath
    if not blend or not zm_obj:
        return False
    return (os.path.splitext(os.path.basename(blend))[0].lower()
            == os.path.splitext(os.path.basename(zm_obj))[0].lower())


def _write_blend_donor(scene, mtl_path):
    """Пишет MTL из материалов текущей сцены тем же кодом, каким Better OBJ пишет MTL при экспорте."""
    try:
        from better_obj_io import export_obj
    except ImportError:
        raise ValueError("Не найден аддон Better OBJ: без него нельзя взять материалы из .blend. Укажите донорский OBJ")
    mtl_dict = {}
    for ob in scene.objects:
        if ob.type != 'MESH':
            continue
        for slot in ob.material_slots:
            mat = slot.material
            if mat and (mat.name, None) not in mtl_dict:
                mtl_dict[(mat.name, None)] = (export_obj.name_compat(mat.name), mat)
    if not mtl_dict:
        raise ValueError("В сцене нет материалов на мешах, брать нечего. Укажите донорский OBJ")
    export_obj.write_mtl(scene, mtl_path, 'AUTO', set(), mtl_dict)


def _popup(context, text, icon='INFO'):
    try:
        def draw(self, ctx):
            for line in text.split("\n"):
                self.layout.label(text=line)
        context.window_manager.popup_menu(draw, title="MTL после ZModeler", icon=icon)
    except Exception:
        pass


def _write_log(lines):
    try:
        text = bpy.data.texts.get(LOG_NAME) or bpy.data.texts.new(LOG_NAME)
        text.clear()
        text.write("\n".join(lines) + "\n")
    except Exception:
        pass


class PMT_OT_FixMtlFromDonor(Operator):
    bl_idname = "pmt.fix_mtl_from_donor"
    bl_label = "Create fixed OBJ + MTL"
    bl_description = ("Перенести параметры материалов (цвет, блик, прозрачность, текстуры, env) из MTL донора в MTL после ZModeler. Рядом с OBJ создаются <имя>_fixed.obj и <имя>_fixed.mtl, сам OBJ не меняется")

    def execute(self, context):
        scene = context.scene
        zm_obj = bpy.path.abspath(scene.pvtrm_zm_obj) if scene.pvtrm_zm_obj else ""
        if not zm_obj:
            self.report({'WARNING'}, "Укажите OBJ, который вернул ZModeler")
            return {'CANCELLED'}

        # Источник материалов: донор из поля (если найден) > сцена .blend с тем же именем, что у OBJ >
        # последний экспорт Better OBJ (если найден) > материалы текущей сцены
        tmp_donor = None
        donor, _auto = _donor_path(scene)
        use_scene = False
        if scene.pvtrm_donor_obj:
            if not _donor_valid(donor):
                use_scene = True
                source = "донор не найден, материалы из сцены (%s)" % (os.path.basename(bpy.data.filepath) or "не сохранена")
        elif _blend_matches(zm_obj):
            use_scene = True
        elif not _donor_valid(donor):
            use_scene = True
            source = "материалы из текущей сцены (%s)" % (os.path.basename(bpy.data.filepath) or "не сохранена")
        if use_scene:
            tmp_donor = os.path.join(os.path.dirname(zm_obj),
                                     os.path.splitext(os.path.basename(zm_obj))[0] + "__blend_donor.mtl")
            try:
                _write_blend_donor(scene, tmp_donor)
            except ValueError as e:
                self.report({'ERROR'}, str(e))
                _popup(context, str(e), 'ERROR')
                return {'CANCELLED'}
            except OSError as e:
                self.report({'ERROR'}, "Ошибка записи файла: %s" % e)
                _popup(context, "Ошибка записи файла:\n%s" % e, 'ERROR')
                return {'CANCELLED'}
            donor = tmp_donor
            if scene.pvtrm_donor_obj == "" and _blend_matches(zm_obj):
                source = "материалы из сцены (%s)" % os.path.basename(bpy.data.filepath)
        else:
            source = "донор: %s" % os.path.basename(donor)

        wm = context.window_manager
        wm.progress_begin(0, 100)

        def progress(frac):
            wm.progress_update(int(frac * 100))

        try:
            rep = pvtrm_mtlfix.fix(donor, zm_obj, progress)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            _popup(context, str(e), 'ERROR')
            return {'CANCELLED'}
        except OSError as e:
            self.report({'ERROR'}, "Ошибка записи файла: %s" % e)
            _popup(context, "Ошибка записи файла:\n%s" % e, 'ERROR')
            return {'CANCELLED'}
        finally:
            wm.progress_end()
            if tmp_donor:
                try:
                    os.remove(tmp_donor)
                except OSError:
                    pass

        _write_log(pvtrm_mtlfix.build_log(rep))
        msg = "Создан: %s и %s\nИсточник: %s\nПеренесено материалов: %d, без пары в доноре: %d" % (
            os.path.basename(rep["out_obj"]), os.path.basename(rep["out_mtl"]), source,
            len(rep["matched"]), len(rep["missing"]))
        if rep["missing"]:
            msg += "\nПодробности: Text %s" % LOG_NAME
        self.report({'INFO' if not rep["missing"] else 'WARNING'}, msg.replace("\n", ". "))
        _popup(context, msg, 'INFO' if not rep["missing"] else 'ERROR')
        return {'FINISHED'}


class PMT_PT_ZMObjPanel(Panel):
    bl_label = "MTL After ZModeler"
    bl_idname = "PMT_PT_ZMObjPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tool"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        col = layout.column(align=True)
        col.label(text="Донор (OBJ/MTL из Blender):")
        col.prop(scene, "pvtrm_donor_obj", text="")
        zm_path = bpy.path.abspath(scene.pvtrm_zm_obj) if scene.pvtrm_zm_obj else ""
        donor, auto = _donor_path(scene)
        if scene.pvtrm_donor_obj and _donor_valid(donor):
            pass
        elif not scene.pvtrm_donor_obj and not _blend_matches(zm_path) and _donor_valid(donor):
            col.label(text="Последний экспорт: " + os.path.basename(donor), icon='INFO')
        else:
            col.label(text="Материалы возьмутся из текущей сцены", icon='INFO')
        col.label(text="OBJ после ZModeler:")
        col.prop(scene, "pvtrm_zm_obj", text="")
        layout.operator(PMT_OT_FixMtlFromDonor.bl_idname, icon='FILE_REFRESH')


classes = (PMT_OT_FixMtlFromDonor, PMT_PT_ZMObjPanel)


def register():
    bpy.types.Scene.pvtrm_donor_obj = bpy.props.StringProperty(
        name="Донор", subtype='FILE_PATH', default="",
        description="OBJ или MTL, экспортированный из Blender до ZModeler, откуда берутся параметры материалов. Пусто: если имя сохранённого .blend совпадает с OBJ после ZModeler, материалы берутся из сцены, иначе последний экспорт сцены через Better OBJ")
    bpy.types.Scene.pvtrm_zm_obj = bpy.props.StringProperty(
        name="OBJ после ZModeler", subtype='FILE_PATH', default="",
        description="OBJ, который вернул ZModeler (склеенные вершины). Рядом создаётся копия <имя>_fixed.obj и <имя>_fixed.mtl")
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in ("pvtrm_donor_obj", "pvtrm_zm_obj"):
        try:
            delattr(bpy.types.Scene, prop)
        except AttributeError:
            pass
