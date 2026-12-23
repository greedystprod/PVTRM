# pvtrm_axes: оси для дверей и багажника (вкладки Custom Door Axes и Custom Boot Axes).
# Файл лежит рядом с prepare_matgta_v1_4.py, подключается в __init__.py аддона.
import bpy
import math
import os
import re
import functools
import traceback
from bpy.types import Panel, Operator


def _safe(func):
    """Любая неожиданная проблема в операторе превращается в предупреждение с текстом, а не в ошибку Python."""
    @functools.wraps(func)
    def wrapper(self, context):
        try:
            return func(self, context)
        except Exception as exc:
            traceback.print_exc()          # подробности остаются в системной консоли Blender
            self.report({'WARNING'}, "Не удалось выполнить: %s: %s" % (type(exc).__name__, exc))
            return {'CANCELLED'}
    return wrapper



# ================== ОСИ ДВЕРЕЙ И БАГАЖНИКА ПО ТОЧКАМ (3D-курсор) ==================
# Двери: ставишь 3D-курсор на верхнюю петлю (Up Hinge), на нижнюю (Low Hinge), жмёшь Create Axis.
# Между точками появится пустышка (Plain Axes) с осью Z вдоль линии петли. Имя подбирается по координатам:
# X > 0 - правая (r), X < 0 - левая (l); Y > 0 - перед (f), Y < 0 - зад (r). Пример: door_rf_plain_axes.
# Багажник: то же самое, но ось X вдоль линии петли (игра крутит багажник вокруг локальной X).

UPGRADE_DUMMY_PREFIX = "ug_"      # пустышки с таким началом имени внутри двери/багажника следуют за дамми

AXIS_SIDE_ITEMS = [
    ('AUTO', "Auto", "По координате X (плюс — правая, минус — левая)"),
    ('RIGHT', "Right (r)", "Всегда правая"),
    ('LEFT', "Left (l)", "Всегда левая"),
]
AXIS_POS_ITEMS = [
    ('AUTO', "Auto", "По координате Y (плюс — передняя, минус — задняя)"),
    ('FRONT', "Front (f)", "Всегда передняя"),
    ('REAR', "Rear (r)", "Всегда задняя"),
]


def axis_door_name(mid_x, mid_y, side_mode, pos_mode, prefix, suffix):
    """Формирует имя оси вроде door_rf_plain_axes. Справа: X >= 0, спереди: Y >= 0."""
    side = {'RIGHT': 'r', 'LEFT': 'l'}.get(side_mode) or ('r' if mid_x >= 0 else 'l')
    pos = {'FRONT': 'f', 'REAR': 'r'}.get(pos_mode) or ('f' if mid_y >= 0 else 'r')
    return "%s%s%s%s" % (prefix, side, pos, suffix)


def _pt_names(kind):
    """Имена свойств сцены с точками петли: для дверей или для багажника."""
    if kind == 'BOOT':
        return "axm_boot_p1", "axm_boot_p2", "axm_boot_has_p1", "axm_boot_has_p2"
    return "axm_axis_p1", "axm_axis_p2", "axm_axis_has_p1", "axm_axis_has_p2"


def _kind_names(scene, kind):
    """Prefix и Suffix имени оси для дверей или багажника."""
    if kind == 'BOOT':
        return scene.axm_boot_prefix, scene.axm_boot_suffix
    return scene.axm_axis_prefix, scene.axm_axis_suffix


def _axis_points(scene, kind='DOOR'):
    """Возвращает координаты p1 и p2 в виде вектора (Vector) либо None, если задана только одна точка."""
    from mathutils import Vector
    n1, n2, h1, h2 = _pt_names(kind)
    if not (getattr(scene, h1) and getattr(scene, h2)):
        return None
    return Vector(getattr(scene, n1)), Vector(getattr(scene, n2))


def _axis_name_for_scene(scene, p1, p2):
    mid = (p1 + p2) / 2
    pos_mode = scene.axm_axis_pos
    if pos_mode == 'AUTO':
        # У суицидных дверей петля стоит у задней кромки, поэтому f/r задаётся галочкой, а не по Y
        if scene.axm_axis_suicide_2d:
            pos_mode = 'FRONT'
        elif scene.axm_axis_suicide_4d:
            pos_mode = 'REAR'
    return axis_door_name(mid.x, mid.y, scene.axm_axis_side, pos_mode,
                          scene.axm_axis_prefix, scene.axm_axis_suffix)


def _suicide_2d_update(self, context):
    if self.axm_axis_suicide_2d:
        self.axm_axis_suicide_4d = False


def _suicide_4d_update(self, context):
    if self.axm_axis_suicide_4d:
        self.axm_axis_suicide_2d = False


# Размер создаваемых Plain Axes (empty_display_size)
AXIS_EMPTY_SIZE = 0.5


def _axis_upright(d):
    """Выравнивает направление оси так, чтобы она смотрела строго вверх (Z > 0). Для горизонтальных элементов ориентируется по Y (вперёд) и X (вправо)."""
    d = d.normalized()
    eps = 1e-6
    if d.z < -eps or (abs(d.z) <= eps and (d.y < -eps or (abs(d.y) <= eps and d.x < -eps))):
        d = -d
    return d


def _place_axis_empty(context, name, matrix, size):
    """
    Создаёт пустышку Plain Axes с заданным именем и матрицей трансформации. Если объект уже существует — двигает его на новое место.
    """
    obj = bpy.data.objects.get(name)
    if obj is not None and obj.type != 'EMPTY':
        return None, False
    updated = obj is not None
    if obj is None:
        obj = bpy.data.objects.new(name, None)
        obj.empty_display_type = 'PLAIN_AXES'
        obj.empty_display_size = size
        context.collection.objects.link(obj)
    obj.matrix_world = matrix
    return obj, updated


def _select_only(context, objects):
    for o in list(context.selected_objects):
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    if objects:
        context.view_layer.objects.active = objects[-1]


class AXM_OT_AxisSetPoint(Operator):
    bl_label = "Set Hinge Point"
    bl_idname = "axm.axis_set_point"
    bl_description = "Запомнить текущее положение 3D-курсора как верхнюю точку дверной петли"
    bl_options = {'REGISTER', 'UNDO'}

    index: bpy.props.IntProperty(name="Номер точки", default=1, min=1, max=2, options={'HIDDEN'})
    kind: bpy.props.StringProperty(default='DOOR', options={'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        if properties.kind == 'BOOT':
            if properties.index == 1:
                return "Запомнить текущее положение 3D-курсора как верхнюю точку петли багажника"
            return "Запомнить текущее положение 3D-курсора как нижнюю точку петли багажника"
        if properties.index == 1:
            return "Запомнить текущее положение 3D-курсора как верхнюю точку дверной петли"
        return "Запомнить текущее положение 3D-курсора как нижнюю точку дверной петли"

    @_safe
    def execute(self, context):
        scene = context.scene
        loc = tuple(scene.cursor.location)
        n1, n2, h1, h2 = _pt_names(self.kind)
        if self.index == 1:
            setattr(scene, n1, loc)
            setattr(scene, h1, True)
        else:
            setattr(scene, n2, loc)
            setattr(scene, h2, True)
        self.report({'INFO'}, "Точка %d: %.4f, %.4f, %.4f" % ((self.index,) + loc))
        return {'FINISHED'}


class AXM_OT_AxisReset(Operator):
    bl_label = "Reset Points"
    bl_idname = "axm.axis_reset"
    bl_description = "Сбросить и забыть ранее сохранённые точки петли"
    bl_options = {'REGISTER', 'UNDO'}

    kind: bpy.props.StringProperty(default='DOOR', options={'HIDDEN'})

    @_safe
    def execute(self, context):
        _n1, _n2, h1, h2 = _pt_names(self.kind)
        setattr(context.scene, h1, False)
        setattr(context.scene, h2, False)
        return {'FINISHED'}


class AXM_OT_AxisCreate(Operator):
    bl_label = "Create Axis"
    bl_idname = "axm.axis_create"
    bl_description = ("Создать ось двери между точками. Если ось уже есть, она переставится на новые координаты")
    bl_options = {'REGISTER', 'UNDO'}

    @_safe
    def execute(self, context):
        from mathutils import Vector, Matrix

        scene = context.scene
        pts = _axis_points(scene)
        if pts is None:
            self.report({'WARNING'}, "Сначала зафиксируй обе точки")
            return {'CANCELLED'}
        p1, p2 = pts

        direction = p2 - p1
        distance = direction.length
        if distance < 1e-6:
            self.report({'WARNING'}, "Точки совпадают, ось построить нельзя")
            return {'CANCELLED'}

        mid = (p1 + p2) / 2
        name = _axis_name_for_scene(scene, p1, p2)

        # Поворот, который переводит мировую ось Z в направление между точками
        rot = Vector((0.0, 0.0, 1.0)).rotation_difference(_axis_upright(direction))
        rot_m = rot.to_matrix()
        if scene.axm_axis_suicide_2d or scene.axm_axis_suicide_4d:
            # Suicide doors: поворот на 180° вокруг локальной X -> Z вниз, Y назад, X на месте
            rot_m = rot_m @ Matrix.Rotation(math.pi, 3, 'X')
        mat = Matrix.Translation(mid) @ rot_m.to_4x4()

        obj, updated = _place_axis_empty(context, name, mat, AXIS_EMPTY_SIZE)
        if obj is None:
            self.report({'WARNING'}, "Имя '%s' уже занято объектом, который не является пустышкой" % name)
            return {'CANCELLED'}

        _select_only(context, [obj])

        self.report({'INFO'}, "Ось '%s' %s" % (name, "обновлена" if updated else "создана"))
        return {'FINISHED'}


class AXM_OT_AxisApplyToSelected(Operator):
    bl_label = "Copy to Selected"
    bl_idname = "axm.axis_apply_to_selected"
    bl_description = ("Привязать центр и ориентацию выбранных объектов к активной оси, геометрия остаётся на месте. Ось выделять последней")
    bl_options = {'REGISTER', 'UNDO'}

    copy_location: bpy.props.BoolProperty(name="Копировать позицию (origin)", default=True)
    copy_rotation: bpy.props.BoolProperty(name="Копировать направление осей", default=True)

    @_safe
    def execute(self, context):
        from mathutils import Matrix

        axis = context.active_object
        if axis is None or axis.type != 'EMPTY':
            self.report({'WARNING'}, "Активным должна быть ось (пустышка): выдели меш, а ось выделяй последней")
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            self.report({'WARNING'}, "Переключись в Object Mode")
            return {'CANCELLED'}

        targets = [o for o in context.selected_objects if o is not axis and o.type in {'MESH', 'EMPTY'}]
        if not targets:
            self.report({'WARNING'}, "Выдели меш или пустышку, а ось выдели последней (она должна быть активной)")
            return {'CANCELLED'}

        # Проверяем всё заранее, чтобы не получить наполовину применённый результат
        problems = []
        for o in targets:
            if o.type == 'MESH':
                if o.data.users > 1:
                    problems.append("%s (общий меш у нескольких объектов)" % o.name)
                elif o.matrix_world.to_3x3().determinant() < 0:
                    problems.append("%s (отрицательный масштаб, примени его: Ctrl+A)" % o.name)
        if problems:
            self.report({'WARNING'}, "Не могу применить ось:\n" + "\n".join(problems))
            return {'CANCELLED'}

        A = axis.matrix_world
        axis_loc = A.translation.copy()
        axis_rot = A.to_quaternion().to_matrix().to_4x4()

        for o in targets:
            w_old = o.matrix_world.copy()
            loc = axis_loc if self.copy_location else w_old.translation.copy()
            rot = axis_rot if self.copy_rotation else w_old.to_quaternion().to_matrix().to_4x4()
            w_new = Matrix.Translation(loc) @ rot

            children = list(o.children)
            saved = [(c, c.matrix_world.copy()) for c in children]

            if o.type == 'MESH':
                # Геометрию подправляем так, чтобы в мире она осталась на месте (масштаб запекается в меш)
                o.data.transform(w_new.inverted() @ w_old, shape_keys=True)
                o.data.update()
            o.matrix_world = w_new

            for c, world in saved:               # потомки остаются на своих местах
                c.matrix_world = world

        self.report({'INFO'}, "Ось применена к объектам: %d" % len(targets))
        return {'FINISHED'}


def _door_base_key(name, prefix, suffix):
    """door_rf, door_rf_dummy, door_rf_ok.001, door_rf_plain_axes -> 'door_rf'; иначе None."""
    pat = r"^%s([a-z0-9]+?)(?:%s|_dummy|_ok)?(?:\.\d+)?$" % (re.escape(prefix), re.escape(suffix))
    m = re.match(pat, name, re.IGNORECASE)
    return (prefix + m.group(1)) if m else None


def _door_find(key, suffix):
    """Возвращает (ось, шарнир) для ключа двери: оси - пустышка key+suffix, шарнир - пустышка key."""
    axis = hinge = None
    for o in bpy.data.objects:
        if o.type != 'EMPTY':
            continue
        base = re.sub(r"\.\d+$", "", o.name)
        if base.lower() == (key + suffix).lower() and axis is None:
            axis = o
        elif base.lower() == key.lower() and hinge is None:
            hinge = o
    return axis, hinge


def _mesh_kids(o):
    return [c for c in o.children if c.type == 'MESH']


def _is_door_dummy(o, kind='DOOR'):
    """Дамми двери: пустышка, имя которой оканчивается на _dummy и содержит door. Для багажника: boot или bonnet."""
    if o.type != 'EMPTY':
        return False
    n = re.sub(r"\.\d+$", "", o.name).lower()
    if not n.endswith("_dummy"):
        return False
    if kind == 'BOOT':
        return 'boot' in n or 'bonnet' in n
    return 'door' in n


def _hinge_parent_ok(d):
    """У дамми есть шарнир: родитель существует и это не корень машины.
    У шарнира внутри лежит только один дамми, а у корня (chassis_dummy и т.п.) их много."""
    p = d.parent
    if p is None:
        return False
    n = sum(1 for c in p.children if c.type == 'EMPTY' and re.sub(r"\.\d+$", "", c.name).lower().endswith("_dummy"))
    return n <= 1


def _is_hinge(o, kind='DOOR'):
    """Шарнир: любой объект (меш, пустышка, что угодно), внутри которого лежит дамми двери."""
    return any(_is_door_dummy(c, kind) and _hinge_parent_ok(c) for c in o.children)


def _door_hinge_of(o, kind='DOOR'):
    """Для любой части двери (шарнир, дамми, меш или поворотник внутри дамми) возвращает шарнир, иначе None."""
    if _is_hinge(o, kind) and not _is_door_dummy(o, kind):
        return o
    p = o
    while p is not None:
        if _is_door_dummy(p, kind):
            return p.parent if _hinge_parent_ok(p) else None
        p = p.parent
    return None


def _strip_n(name):
    return re.sub(r"\.\d+$", "", name)


def _door_keys(hinge, kind='DOOR'):
    """Возможные ключи двери: имя шарнира и имя дамми без _dummy (в нижнем регистре)."""
    keys = [_strip_n(hinge.name).lower()]
    for d in hinge.children:
        if _is_door_dummy(d, kind):
            n = _strip_n(d.name).lower()
            keys.append(n[:-6] if n.endswith("_dummy") else n)
    return keys


def _descendants(obj):
    out, stack = [], list(obj.children)
    while stack:
        o = stack.pop()
        out.append(o)
        stack.extend(o.children)
    return out


def _depth(o):
    d = 0
    while o.parent is not None:
        o = o.parent
        d += 1
    return d


def _reset_local(o):
    """Обнулить локальный поворот и масштаб объекта. Положение относительно родителя сохраняется:
    оно считается вместе с parent inverse (родительская инверсия иначе просто сбросилась бы,
    и объект уехал бы туда, куда указывает его сырое значение Location)."""
    from mathutils import Matrix
    loc = (o.matrix_parent_inverse @ o.matrix_basis).translation.copy()
    o.matrix_parent_inverse = Matrix()
    o.location = loc
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    o.scale = (1.0, 1.0, 1.0)


def _flip_mesh_normals(mesh):
    """Перевернуть нормали меша (после запекания зеркального масштаба в геометрию)."""
    try:
        mesh.flip_normals()
    except AttributeError:
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()


class AXM_OT_DoorAxisSync(Operator):
    bl_label = "Door Group"
    bl_idname = "axm.door_axis_sync"
    bl_description = "Синхронизация положения двери и оси: перенос оси на дверь либо двери на ось (шарнир, дамми и меши)"
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.EnumProperty(
        name="Направление",
        items=(('AXIS_TO_DOOR', "Copy to Group", ""),
               ('DOOR_TO_AXIS', "Copy to Axis", "")),
        default='AXIS_TO_DOOR')
    kind: bpy.props.StringProperty(default='DOOR', options={'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        if properties.kind == 'BOOT':
            if properties.direction == 'AXIS_TO_DOOR':
                return ("Привязать багажник к оси: шарнир встанет на ось, меши остаются на месте. Ничего выделять не надо, дамми ищется по слову boot. Можно выделить только багажник или ось")
            return ("Поставить ось на шарнир багажника. Если оси нет, она создастся")
        if properties.direction == 'AXIS_TO_DOOR':
            return ("Привязать дверь к оси: шарнир встанет на ось, меши остаются на месте. Ничего выделять не надо, ось ищется по имени (door_lf_plain_axes). Можно выделить только нужную дверь или ось")
        return ("Поставить ось на шарнир двери. Если оси нет, она создастся. Можно выделить нужные двери, иначе обработаются все")

    @_safe
    def execute(self, context):
        from mathutils import Matrix, Vector

        if context.mode != 'OBJECT':
            self.report({'WARNING'}, "Переключись в Object Mode")
            return {'CANCELLED'}

        scene = context.scene
        kind = self.kind
        prefix, suffix = _kind_names(scene, kind)
        to_door = self.direction == 'AXIS_TO_DOOR'

        # Двери определяются по структуре, а не по именам: шарнир -> дамми -> меши.
        # Выделенные пустышки, не входящие в двери, считаются осями.
        sources = list(context.selected_objects)
        hinges, axes_sel = [], []
        what = {"BOOT": "boot_dummy"}.get(kind, "door_xx_dummy")
        # Дамми без шарнира: среди выделенных объектов, их родителей, а если ничего не выделено, то по всей сцене
        orphans = []
        for o in (sources or scene.objects):
            p = o
            while p is not None:
                if _is_door_dummy(p, kind) and not _hinge_parent_ok(p) and p not in orphans:
                    orphans.append(p)
                p = p.parent
        if orphans and sources:
            # Дамми без шарнира в выделенном (или в его родителях) - операция невозможна
            self.report({'WARNING'}, "Нет шарнира у дамми: %s\n"
                        "Нужна цепочка: ШАРНИР (пустышка или меш на петле) > дамми с _dummy в конце > "
                        "меши (и дамми поворотников, если они есть).\nСначала создай шарнир и помести в него дамми. Операция отменена"
                        % ", ".join(o.name for o in orphans))
            return {'CANCELLED'}
        # Ничего не выделено: дамми без шарнира (например, bonnet_dummy от оригинальной машины) просто пропускаем
        if sources:
            for o in sources:
                if _is_door_dummy(o, kind) and not _hinge_parent_ok(o):
                    continue                    # дамми без шарнира: это не ось, сообщим ниже
                h = _door_hinge_of(o, kind)
                if h is None and kind == 'DOOR' and not (o.type == 'EMPTY' and not o.children):
                    k = _door_base_key(o.name, prefix, suffix)        # запасной вариант по имени
                    if k:
                        h = _door_find(k, suffix)[1]
                if h is not None:
                    if h not in hinges:
                        hinges.append(h)
                elif o.type == 'EMPTY':
                    axes_sel.append(o)
        else:
            hinges = [o for o in scene.objects if _is_hinge(o, kind)]

        # Выделена только ось: ищем её дверь по имени (door_lf_plain_axes -> дамми door_lf_dummy -> шарнир)
        if not hinges and axes_sel:
            all_h = [o for o in scene.objects if _is_hinge(o, kind)]
            for a in axes_sel:
                key = _strip_n(a.name).lower()
                if key.endswith(suffix.lower()):
                    key = key[:len(key) - len(suffix)]
                for h in all_h:
                    if key in _door_keys(h, kind) and h not in hinges:
                        hinges.append(h)

        in_doors = set()
        for h in hinges:
            in_doors.add(h.name)
            in_doors.update(d.name for d in _descendants(h))
        axes_sel = [a for a in axes_sel if a.name not in in_doors]

        if not hinges:
            if not any(_is_door_dummy(o, kind) for o in scene.objects):
                self.report({'WARNING'}, "В сцене нет дамми (%s)\n"
                            "Нужна цепочка: ШАРНИР (пустышка или меш на петле) > дамми с _dummy в конце > "
                            "меши (и дамми поворотников, если они есть).\nСначала создай шарнир, затем помести в него дамми" % what)
            else:
                self.report({'WARNING'}, "Не нашёл ни одной двери среди выделенного. Выдели шарнир, дамми или меш двери (%s)"
                            % what)
            return {'CANCELLED'}

        # Сопоставляем двери с осями: сначала выделенные оси (ближайшая к шарниру), потом по имени
        axis_of = {}
        pairs = sorted(((a.matrix_world.translation - h.matrix_world.translation).length, h.name, a.name)
                       for h in hinges for a in axes_sel)
        used_h, used_a = set(), set()
        for _d, hn, an in pairs:
            if hn in used_h or an in used_a:
                continue
            used_h.add(hn)
            used_a.add(an)
            axis_of[hn] = bpy.data.objects[an]
        # Остальные оси ищем по имени: <ключ двери> + Suffix, ключ берётся из шарнира или из его дамми
        by_name = {}
        for o in scene.objects:
            if o.type == 'EMPTY' and not o.children and o.name not in in_doors:
                by_name.setdefault(_strip_n(o.name).lower(), o)
        for h in hinges:
            if h.name in axis_of:
                continue
            for key in _door_keys(h, kind):
                cand = by_name.get(key + suffix.lower())
                if cand is not None and cand not in axis_of.values():
                    axis_of[h.name] = cand
                    break

        done, notes = [], []

        # Проверяем всё заранее
        plan = []
        for hinge in hinges:
            axis = axis_of.get(hinge.name)
            if to_door:
                if axis is None:
                    notes.append("%s: не нашёл ось (имя вида <дверь>%s). Выдели ось вручную" % (hinge.name, suffix))
                    continue
                problems = []
                for o in [hinge] + _descendants(hinge):
                    if o.type == 'MESH' and o.data.users > 1:
                        problems.append("%s (общий меш у нескольких объектов)" % o.name)
                if problems:
                    notes.append("%s: %s" % (hinge.name, "; ".join(problems)))
                    continue
            plan.append((hinge, axis))

        for hinge, axis in plan:
            if not to_door:
                H = hinge.matrix_world
                m = Matrix.Translation(H.translation) @ H.to_quaternion().to_matrix().to_4x4()
                if axis is not None:
                    axis.matrix_world = m
                else:
                    new_name = re.sub(r"\.\d+$", "", hinge.name) + suffix
                    obj, _upd = _place_axis_empty(context, new_name, m, AXIS_EMPTY_SIZE)
                    if obj is None:
                        notes.append("%s: имя %s занято не пустышкой" % (hinge.name, new_name))
                        continue
                done.append(hinge.name)
                continue

            desc = _descendants(hinge)
            desc.sort(key=_depth)
            w_old = {o.name: o.matrix_world.copy() for o in desc}

            # Объекты между шарниром и мешами (дамми двери и т.п.) остаются на месте внутри шарнира
            keep_local = set()
            for o in desc:
                if o.type == 'MESH':
                    p = o.parent
                    while p is not None and p is not hinge:
                        keep_local.add(p.name)
                        p = p.parent

            h_old = hinge.matrix_world.copy()
            for o in desc:
                if o.parent is hinge and _is_door_dummy(o, kind):
                    keep_local.add(o.name)
            # Дамми апгрейдов (ug_spoiler, ug_bonnet и т.п.) внутри двери/багажника ведут себя как дамми двери:
            # остаются на месте внутри шарнира и вместе с ним переносятся и поворачиваются на ось
            for o in desc:
                if o.type == 'EMPTY' and _strip_n(o.name).lower().startswith(UPGRADE_DUMMY_PREFIX):
                    keep_local.add(o.name)

            A = axis.matrix_world
            hinge.matrix_world = Matrix.LocRotScale(A.translation.copy(), A.to_quaternion(), Vector((1.0, 1.0, 1.0)))
            context.view_layer.update()

            if hinge.type == 'MESH':          # шарнир сам может быть мешем двери
                hinge.data.transform(hinge.matrix_world.inverted_safe() @ h_old, shape_keys=True)
                hinge.data.update()

            # Всё внутри шарнира выпрямляется: локальный поворот и масштаб = нулевые (как у эталона),
            # меши остаются на прежнем месте в мире (геометрия пересчитывается), зеркальный масштаб запекается в геометрию
            for o in desc:
                if o.type == 'MESH':
                    _reset_local(o)
                    o.location = (0.0, 0.0, 0.0)
                    context.view_layer.update()
                    T = o.matrix_world.inverted_safe() @ w_old[o.name]
                    o.data.transform(T, shape_keys=True)
                    if T.determinant() < 0:
                        _flip_mesh_normals(o.data)
                    o.data.update()
                elif o.name in keep_local:
                    _reset_local(o)             # дамми двери, ug_*: поворот и масштаб обнуляются, положение внутри шарнира сохраняется
                    context.view_layer.update()
                else:
                    o.matrix_world = w_old[o.name]
                    context.view_layer.update()
            done.append(hinge.name)

        context.view_layer.update()
        if notes:
            self.report({'WARNING'}, "Пропущено:\n" + "\n".join(notes))
        if not done:
            return {'CANCELLED'}
        self.report({'INFO'}, "%s: %s" % ("Ось -> дверь" if to_door else "Дверь -> ось", ", ".join(done)))
        return {'FINISHED'}


class AXM_OT_AxisMirror(Operator):
    bl_label = "Mirror Axis"
    bl_idname = "axm.axis_mirror"
    bl_description = "Создать зеркальную копию выбранной оси на противоположной стороне машины (например, door_rf в door_lf)"
    bl_options = {'REGISTER', 'UNDO'}

    kind: bpy.props.StringProperty(default='DOOR', options={'HIDDEN'})

    @_safe
    def execute(self, context):
        from mathutils import Vector, Matrix

        scene = context.scene
        sources = [o for o in context.selected_objects if o.type == 'EMPTY']
        if not sources and context.active_object is not None and context.active_object.type == 'EMPTY':
            sources = [context.active_object]
        if not sources:
            self.report({'WARNING'}, "Выдели ось (пустышку), которую нужно отзеркалить")
            return {'CANCELLED'}

        prefix, suffix = scene.axm_axis_prefix, scene.axm_axis_suffix
        pattern = re.compile(r"^%s(?P<side>[lr])(?P<pos>[fr])%s(?:\.\d+)?$" % (re.escape(prefix), re.escape(suffix)))

        result, skipped = [], []
        for src in sources:
            m = src.matrix_world
            pos = m.translation.copy()
            if abs(pos.x) < 1e-6:
                skipped.append("%s (лежит на плоскости X=0)" % src.name)
                continue

            pos_m = Vector((-pos.x, pos.y, pos.z))
            # Зеркало по X всей ориентации (S R S), поэтому Suicide-ось остаётся Suicide-осью
            S = Matrix.Diagonal((-1.0, 1.0, 1.0))
            r = m.to_3x3().normalized()
            mat = Matrix.Translation(pos_m) @ (S @ r @ S).to_4x4()

            hit = pattern.match(src.name)
            if hit:
                new_name = "%s%s%s%s" % (prefix, 'l' if hit.group('side') == 'r' else 'r', hit.group('pos'), suffix)
            else:
                new_name = axis_door_name(pos_m.x, pos_m.y, 'AUTO', 'AUTO', prefix, suffix)
            if new_name == src.name:
                skipped.append("%s (зеркальное имя совпадает с исходным)" % src.name)
                continue

            obj, updated = _place_axis_empty(context, new_name, mat, src.empty_display_size)
            if obj is None:
                skipped.append("%s (имя '%s' занято другим объектом)" % (src.name, new_name))
                continue
            result.append((obj, updated))

        if not result:
            self.report({'WARNING'}, "Ничего не отзеркалено:\n" + "\n".join(skipped))
            return {'CANCELLED'}

        _select_only(context, [o for o, _ in result])
        msg = "\n".join("%s: %s" % (o.name, "обновлена" if upd else "создана") for o, upd in result)
        if skipped:
            msg += "\nПропущены:\n" + "\n".join(skipped)
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


class AXM_OT_DffZmAxes(Operator):
    bl_label = "Transform Axes"
    bl_idname = "axm.dff_zm_axes"
    bl_description = "Скорректировать вращение выбранных мешей, чтобы они одинаково отображались в Blender и в ZModeler"
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.EnumProperty(
        name="Направление",
        items=(('TO_ZM', "ZM", "ZM покажет меш как сейчас в Blender"),
               ('TO_BLENDER', "Blender", "Меш встанет в Blender как его показывает ZM")),
        default='TO_ZM')

    @classmethod
    def description(cls, context, properties):
        if properties.direction == 'TO_ZM':
            return "Подогнать повороты выбранных мешей, чтобы в ZModeler они выглядели так же, как в Blender. Дамми и пустышки не трогаются"
        return "Обратное действие: меши встанут так, как их показывал ZModeler. Дамми и пустышки не трогаются"

    @_safe
    def execute(self, context):
        from math import radians
        from mathutils import Matrix

        # ZM читает повороты кадров как P @ M @ P^-1, где P = Rx(-90). Дамми не трогаем,
        # у меша подбираем такой локальный поворот L', чтобы мировая ориентация вышла нужной.
        P = Matrix.Rotation(radians(-90.0), 3, 'X')
        Pi = Matrix.Rotation(radians(90.0), 3, 'X')
        to_zm = self.direction == 'TO_ZM'
        target = 'ZM' if to_zm else 'BLENDER'

        # Менять можно только меши. Дамми и пустышки (в том числе дамми, нарисованные мешем, имя на _dummy) запрещены
        protected = [o for o in context.selected_objects
                     if o.type != 'MESH' or _strip_n(o.name).lower().endswith("_dummy")]
        meshes = [o for o in context.selected_objects if o not in protected]
        if not meshes:
            if protected:
                self.report({'WARNING'}, "Дамми и пустышки менять нельзя: выделено только они (%d). "
                            "Выдели меш (или несколько мешей)" % len(protected))
            else:
                self.report({'WARNING'}, "Выдели меш (или несколько мешей). Дамми и другие объекты не меняются")
            return {'CANCELLED'}

        changed = skipped = 0
        for o in meshes:
            if o.get("axm_axes_state") == target:     # уже в нужном виде, повторно не трогаем
                skipped += 1
                continue
            pinv = o.matrix_parent_inverse.copy()
            local = pinv @ o.matrix_basis
            loc, rot, scl = local.decompose()
            L = rot.to_matrix()

            if o.parent is not None:
                Rp = o.parent.matrix_world.to_3x3().normalized()
            else:
                Rp = Matrix.Identity(3)
            Rpi = Rp.inverted_safe()

            if to_zm:
                # ZM покажет Rp' (P Rp L' Pi) = Rp L  ->  L' = Rp^-1 Pi Rp L P
                newL = Rpi @ Pi @ Rp @ L @ P
            else:
                # Blender покажет Rp L' = P Rp L Pi  ->  L' = Rp^-1 P Rp L Pi
                newL = Rpi @ P @ Rp @ L @ Pi

            # Дамми и пустышки внутри меша не должны повернуться вместе с ним: запоминаем их положение в мире
            frozen = [(c, c.matrix_world.copy()) for c in o.children
                      if c.type != 'MESH' or _strip_n(c.name).lower().endswith("_dummy")]

            new_local = Matrix.LocRotScale(loc, newL.to_quaternion(), scl)
            o.matrix_basis = pinv.inverted_safe() @ new_local
            if frozen:
                context.view_layer.update()
                for c, world in frozen:
                    c.matrix_world = world
            o["axm_axes_state"] = target
            changed += 1

        context.view_layer.update()
        if changed == 0:
            self.report({'WARNING'}, "Выделенные меши уже в этом виде (пропущено: %d)" % skipped)
            return {'CANCELLED'}
        msg = "Меши: пересчитано %d, пропущено %d" % (changed, skipped)
        if protected:
            self.report({'WARNING'}, msg + "\nДамми и пустышки не менялись (%d)" % len(protected))
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


def _boot_axis_matrix(position, direction, reverse):
    """Матрица оси багажника: локальная X вдоль direction (обычно вверх), Y и Z как у стандартного шарнира."""
    from mathutils import Vector, Matrix
    # Базовая ориентация: X = мировая Z, Y = -X мира, Z = -Y мира
    base = Matrix(((0.0, -1.0, 0.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0)))
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(direction).to_matrix() @ base
    if reverse:
        rot = rot @ Matrix.Rotation(math.pi, 3, 'Y')      # X вниз: игра откроет багажник в другую сторону
    return Matrix.Translation(position) @ rot.to_4x4()


class AXM_OT_BootAxisCreate(Operator):
    bl_label = "Create Axis"
    bl_idname = "axm.boot_axis_create"
    bl_description = "Создать ось багажника с осью X вдоль петли. Если ось уже есть, она переставится на новые координаты"
    bl_options = {'REGISTER', 'UNDO'}

    @_safe
    def execute(self, context):
        from mathutils import Vector

        scene = context.scene
        if scene.axm_boot_angles == 'CUSTOM':
            pts = _axis_points(scene, 'BOOT')
            if pts is None:
                self.report({'WARNING'}, "Сначала зафиксируй обе точки")
                return {'CANCELLED'}
            p1, p2 = pts
            if (p2 - p1).length < 1e-6:
                self.report({'WARNING'}, "Точки совпадают, ось построить нельзя")
                return {'CANCELLED'}
            position = (p1 + p2) / 2
            direction = _axis_upright(p2 - p1)
        else:
            if not scene.axm_boot_has_p1:
                self.report({'WARNING'}, "Сначала зафиксируй точку петли")
                return {'CANCELLED'}
            position = Vector(scene.axm_boot_p1)
            direction = Vector((0.0, 0.0, 1.0))           # ровно вертикально

        mat = _boot_axis_matrix(position, direction, False)
        name = scene.axm_boot_prefix + scene.axm_boot_suffix
        obj, updated = _place_axis_empty(context, name, mat, AXIS_EMPTY_SIZE)
        if obj is None:
            self.report({'WARNING'}, "Имя '%s' уже занято объектом, который не является пустышкой" % name)
            return {'CANCELLED'}
        _select_only(context, [obj])
        self.report({'INFO'}, "Ось '%s' %s" % (name, "обновлена" if updated else "создана"))
        return {'FINISHED'}


def _draw_axes_tools(layout):
    """Блок Transform Axes To, общий для обеих вкладок."""
    box = layout.box()
    box.label(text="Transform Axes To", icon='MESH_DATA')
    row = box.row(align=True)
    row.scale_y = 1.3
    op = row.operator("axm.dff_zm_axes", text="ZM")
    op.direction = 'TO_ZM'
    op = row.operator("axm.dff_zm_axes", text="Blender")
    op.direction = 'TO_BLENDER'


class AXM_PT_DoorAxisPanel(Panel):
    bl_label = "Custom Door Axes"
    bl_idname = "AXM_PT_DoorAxisPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Hinge axis for doors"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        row = layout.row(align=True)
        op = row.operator("axm.axis_set_point", text="Up Hinge", icon='CURSOR')
        op.index = 1
        op = row.operator("axm.axis_set_point", text="Low Hinge", icon='CURSOR')
        op.index = 2

        box = layout.box()
        info = box.column(align=True)
        for label, has, vec in (("Up Hinge", scene.axm_axis_has_p1, scene.axm_axis_p1),
                                ("Low Hinge", scene.axm_axis_has_p2, scene.axm_axis_p2)):
            if has:
                info.label(text="%s: %.3f  %.3f  %.3f" % (label, vec[0], vec[1], vec[2]))
            else:
                info.label(text="%s: not set" % label)

        pts = _axis_points(scene)
        if pts is not None:
            name = _axis_name_for_scene(scene, pts[0], pts[1])
            info.label(text="Name: " + name, icon='EMPTY_AXIS')

        row = layout.row(align=True)
        row.prop(scene, "axm_axis_suicide_2d", toggle=True)
        row.prop(scene, "axm_axis_suicide_4d", toggle=True)
        col = layout.column(align=True)
        col.scale_y = 1.3
        col.operator("axm.axis_create", text="Create Axis", icon='EMPTY_AXIS')
        col = layout.column(align=True)
        col.operator("axm.axis_mirror", text="Mirror Axis", icon='MOD_MIRROR')
        op = col.operator("axm.axis_reset", text="Reset Hinges", icon='TRASH')
        op.kind = 'DOOR'

        box = layout.box()
        box.label(text="Door Group", icon='ORIENTATION_GIMBAL')
        row = box.row(align=True)
        row.scale_y = 1.3
        op = row.operator("axm.door_axis_sync", text="Copy to Group")
        op.direction = 'AXIS_TO_DOOR'
        op.kind = 'DOOR'
        row.operator("axm.axis_apply_to_selected", text="Copy to Selected")

        _draw_axes_tools(layout)


class AXM_PT_BootAxisPanel(Panel):
    bl_label = "Custom Boot Axes"
    bl_idname = "AXM_PT_BootAxisPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Hinge axis for boot and bonnet"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        custom = scene.axm_boot_angles == 'CUSTOM'

        row = layout.row(align=True)
        row.scale_y = 1.2
        row.prop(scene, "axm_boot_angles", expand=True)

        row = layout.row(align=True)
        if custom:
            op = row.operator("axm.axis_set_point", text="Up Hinge", icon='CURSOR')
            op.index = 1
            op.kind = 'BOOT'
            op = row.operator("axm.axis_set_point", text="Low Hinge", icon='CURSOR')
            op.index = 2
            op.kind = 'BOOT'
        else:
            op = row.operator("axm.axis_set_point", text="Hinge Point", icon='CURSOR')
            op.index = 1
            op.kind = 'BOOT'

        box = layout.box()
        info = box.column(align=True)
        rows = [("Up Hinge", scene.axm_boot_has_p1, scene.axm_boot_p1),
                ("Low Hinge", scene.axm_boot_has_p2, scene.axm_boot_p2)] if custom else \
               [("Hinge Point", scene.axm_boot_has_p1, scene.axm_boot_p1)]
        for label, has, vec in rows:
            if has:
                info.label(text="%s: %.3f  %.3f  %.3f" % (label, vec[0], vec[1], vec[2]))
            else:
                info.label(text="%s: not set" % label)
        info.label(text="Name: " + scene.axm_boot_prefix + scene.axm_boot_suffix, icon='EMPTY_AXIS')
        info.label(text="Axis: " + ("custom angle" if custom else "vertical, exactly 90°"))

        col = layout.column(align=True)
        col.scale_y = 1.3
        col.operator("axm.boot_axis_create", text="Create Axis", icon='EMPTY_AXIS')
        col = layout.column(align=True)
        op = col.operator("axm.axis_reset", text="Reset Hinges", icon='TRASH')
        op.kind = 'BOOT'

        box = layout.box()
        box.label(text="Boot Group", icon='ORIENTATION_GIMBAL')
        row = box.row(align=True)
        row.scale_y = 1.3
        op = row.operator("axm.door_axis_sync", text="Copy to Group")
        op.direction = 'AXIS_TO_DOOR'
        op.kind = 'BOOT'
        row.operator("axm.axis_apply_to_selected", text="Copy to Selected")

        _draw_axes_tools(layout)


classes = (
    AXM_PT_DoorAxisPanel,
    AXM_PT_BootAxisPanel,
    AXM_OT_AxisSetPoint,
    AXM_OT_AxisReset,
    AXM_OT_AxisCreate,
    AXM_OT_BootAxisCreate,
    AXM_OT_AxisMirror,
    AXM_OT_AxisApplyToSelected,
    AXM_OT_DoorAxisSync,
    AXM_OT_DffZmAxes,
)

_SCENE_PROPS = (
    "axm_axis_p1", "axm_axis_p2", "axm_axis_has_p1", "axm_axis_has_p2",
    "axm_axis_suicide_2d", "axm_axis_suicide_4d", "axm_axis_prefix", "axm_axis_suffix",
    "axm_axis_side", "axm_axis_pos",
    "axm_boot_p1", "axm_boot_p2", "axm_boot_has_p1", "axm_boot_has_p2",
    "axm_boot_angles", "axm_boot_prefix", "axm_boot_suffix",
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    S = bpy.types.Scene
    # Двери
    S.axm_axis_p1 = bpy.props.FloatVectorProperty(name="Up Hinge", size=3, subtype='XYZ', default=(0.0, 0.0, 0.0))
    S.axm_axis_p2 = bpy.props.FloatVectorProperty(name="Low Hinge", size=3, subtype='XYZ', default=(0.0, 0.0, 0.0))
    S.axm_axis_has_p1 = bpy.props.BoolProperty(default=False)
    S.axm_axis_has_p2 = bpy.props.BoolProperty(default=False)
    S.axm_axis_suicide_2d = bpy.props.BoolProperty(
        name="Suicide 2D", default=False, update=_suicide_2d_update,
        description="Суицидные двери 2-дверной машины: ось Z вниз, Y назад, имя передней двери (f)")
    S.axm_axis_suicide_4d = bpy.props.BoolProperty(
        name="Suicide 4D", default=False, update=_suicide_4d_update,
        description="Суицидные двери 4-дверной машины: ось Z вниз, Y назад, имя задней двери (r)")
    S.axm_axis_prefix = bpy.props.StringProperty(name="Prefix", default="door_", description="Начало имени оси")
    S.axm_axis_suffix = bpy.props.StringProperty(name="Suffix", default="_plain_axes", description="Конец имени оси")
    S.axm_axis_side = bpy.props.EnumProperty(name="Side", items=AXIS_SIDE_ITEMS, default='AUTO')
    S.axm_axis_pos = bpy.props.EnumProperty(name="Pos", items=AXIS_POS_ITEMS, default='AUTO')
    # Багажник
    S.axm_boot_p1 = bpy.props.FloatVectorProperty(name="Up Hinge", size=3, subtype='XYZ', default=(0.0, 0.0, 0.0))
    S.axm_boot_p2 = bpy.props.FloatVectorProperty(name="Low Hinge", size=3, subtype='XYZ', default=(0.0, 0.0, 0.0))
    S.axm_boot_has_p1 = bpy.props.BoolProperty(default=False)
    S.axm_boot_has_p2 = bpy.props.BoolProperty(default=False)
    S.axm_boot_angles = bpy.props.EnumProperty(
        name="Angles",
        items=(('REGULAR', "Regular", "Ось строго вертикальная (90°), нужна одна точка"),
               ('CUSTOM', "Custom", "Ось идёт по линии между верхней и нижней точками петли, можно задать любой наклон")),
        default='CUSTOM')
    S.axm_boot_prefix = bpy.props.StringProperty(name="Prefix", default="boot", description="Начало имени оси")
    S.axm_boot_suffix = bpy.props.StringProperty(name="Suffix", default="_plain_axes", description="Конец имени оси")


def unregister():
    for name in _SCENE_PROPS:
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
