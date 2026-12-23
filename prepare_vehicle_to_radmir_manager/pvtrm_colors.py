# pvtrm_colors: готовые цвета салона для активного материала (отдельная панель).
import bpy
from bpy.types import Panel, Operator
from .pvtrm_general import active_material_or_warn

# ================== БИБЛИОТЕКА ЦВЕТОВ САЛОНА ==================
# Цвета записываются в Base Color КАК ЕСТЬ (hex/255), без перевода из sRGB.
# Экспортёр пишет Kd в MTL прямо из Base Color, поэтому ZModeler получает ровно этот цвет.
# (Поле Hex в Blender пересчитывает sRGB в линейные значения, и в ZM выходит заметно темнее.)
# Чтобы добавить цвет, допиши строку в нужную группу: (hex-код, название на кнопке, короткое описание для подсказки).
# Группы идут в порядке показа, внутри группы цвета идут от светлого к тёмному / от яркого к приглушённому.
INTERIOR_GROUPS = [
    ("Red", "от яркого к тёмному", [
        ("C41200", "Coral Red", "яркий красный (BMW Dakota)"),
        ("990000", "Racing Red", "гоночный красный"),
        ("96191E", "Deep Red", "насыщенный красный"),
        ("66000A", "Wine Red", "очень тёмный винно-красный"),
        ("582434", "Burgundy", "бордовый"),
    ]),
    ("Beige", "от светлого к тёмному", [
        ("FFE4C4", "Cream", "светлый кремовый, тёплый"),
        ("D8C3A5", "Canberra Beige", "светло-бежевый"),
        ("D1AF88", "Sand", "песочный, светлый карамельный"),
        ("C19A6B", "Camel", "верблюжий, светло-коричневый"),
        ("AA937D", "Latte", "приглушённый тёплый бежево-серый"),
        ("8F816E", "Smoke White", "серо-бежевый"),
    ]),
    ("Brown", "от светлых к тёмным", [
        ("784628", "Saddle Brown", "тёплый коричневый"),
        ("7E583F", "Milk Chocolate", "средний мягкий коричневый, молочный шоколад"),
        ("6F5F50", "Mushroom", "серо-коричневый"),
        ("533F36", "Cocoa", "тёмный серо-коричневый с красноватым оттенком"),
        ("58362A", "Chestnut", "каштановый, красновато-коричневый"),
        ("4A2E1B", "Dark Brown", "тёмно-коричневый"),
        ("451C12", "Chocolate", "тёмный шоколадный с красным оттенком"),
        ("3B2820", "Mokka", "почти чёрный, шоколадный"),
    ]),
    ("Other", "жёлтый, оранжевые, рыжие", [
        ("F2C500", "Racing Yellow", "жёлтый, как у Porsche и AMG"),
        ("FF9F59", "Peach Orange", "светлый персиково-оранжевый"),
        ("D56A27", "BMW Orange", "оранжевый"),
        ("BD4E22", "Terracotta", "терракотовый, красноватый тёмно-оранжевый"),
        ("A55D2A", "Cognac", "коньячный, рыжий"),
        ("8C4320", "Tartufo", "рыже-коричневый"),
    ]),
    ("Negro/White", "", [
        ("999999", "Light Grey", "светло-серый, как в старых BMW E-серии"),
        ("666666", "Toyota Grey", "нейтральный серый"),
        # серые значения те же, что проверяет Check (CARBON_COLOR_ENV = 153, CARBON_COLOR_NOENV = 204)
        ("999999", "Carbon gloss/carpet", "карбон, карпет, floorcargo_1: с env, цвет материала 153"),
        ("CCCCCC", "Carbon matte", "карбон без env, цвет материала 204"),
    ]),
]
# Иконки заголовков групп (по названию группы); у остальных стандартная 'COLOR'
GROUP_ICONS = {
    "Red": 'COLORSET_01_VEC',
    "Beige": 'COLORSET_09_VEC',
    "Brown": 'COLORSET_14_VEC',
    "Other": 'COLORSET_06_VEC',
    "Negro/White": 'COLORSET_10_VEC',
}
INTERIOR_COLORS = [color for _title, _hint, colors in INTERIOR_GROUPS for color in colors]
_COLOR_INFO = {h: (name, desc) for h, name, desc in INTERIOR_COLORS}
_NAME_INFO = {name: (name, desc) for _h, name, desc in INTERIOR_COLORS}   # у разных цветов может совпасть hex (Light Grey и Carbon gloss)


def hex_to_rgb255(hex_code):
    """'8C4320' или '#8C4320' -> (r, g, b) в диапазоне 0..1 (просто hex/255). None, если код неверный."""
    h = hex_code.strip().lstrip("#")
    if len(h) != 6:
        return None
    try:
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None


class PMI_OT_InteriorColor(Operator):
    bl_label = "Interior color"
    bl_idname = "pmt.interior_color"
    bl_description = "Красит активный материал в этот цвет. Меняется только цвет"
    bl_options = {'REGISTER', 'UNDO'}

    color_hex: bpy.props.StringProperty(name="Hex", default="", options={'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        key = properties.color_hex.upper().lstrip("#")
        info = _COLOR_INFO.get(key)
        if info is None:
            return "Красит активный материал в свой цвет #%s. Меняется только цвет" % key
        return "%s - %s. Красит активный материал, меняется только цвет" % (info[0], info[1])

    def execute(self, context):
        if not self.color_hex:
            self.report({'WARNING'}, "Сначала выберите цвет кнопкой или впишите свой")
            return {'CANCELLED'}
        rgb = hex_to_rgb255(self.color_hex)
        if rgb is None:
            self.report({'ERROR'}, "Неверный код цвета: '%s'" % self.color_hex)
            return {'CANCELLED'}

        mat = active_material_or_warn(self, context)
        if mat is None:
            return {'CANCELLED'}
        mat.use_nodes = True
        principled = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if principled is None:
            self.report({'ERROR'}, "В материале '%s' нет ноды Principled BSDF" % mat.name)
            return {'CANCELLED'}

        # Работает и когда к Base Color подключена текстура: экспортёр берёт Kd из этого значения
        principled.inputs['Base Color'].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        mat.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)

        key = self.color_hex.upper().lstrip("#")
        label = _COLOR_INFO[key][0] if key in _COLOR_INFO else key
        self.report({'INFO'}, "Цвет %s применён к '%s'" % (label, mat.name))
        return {'FINISHED'}


_SYNCING = False   # защита: пока ползунки заполняются из выбранной кнопки, их update не должен перебивать выбор


def _select_color(scene, hex_code, name, sync_custom=True):
    """Запоминает выбранный цвет и обновляет превью. Материал при этом не трогается.
    sync_custom: подставить цвет в ползунки RGB и поле Hex, чтобы его можно было подкрутить."""
    global _SYNCING
    hex_code = hex_code.upper().lstrip("#")
    rgb = hex_to_rgb255(hex_code)
    if rgb is None:
        return
    scene.pmi_selected_hex = hex_code
    scene.pmi_selected_name = name
    scene.pmi_preview = rgb
    if sync_custom and hasattr(scene, "pmi_custom_rgb"):
        _SYNCING = True
        try:
            scene.pmi_custom_rgb = tuple(int(round(c * 255)) for c in rgb)
            scene.pmi_custom_hex = hex_code
        finally:
            _SYNCING = False


COLOR_STEPS = (0, 51, 102, 153, 204, 255)


class PMI_OT_Step(Operator):
    bl_label = "Step color channel"
    bl_idname = "pmt.interior_step"
    bl_description = "Сдвинуть канал на шаг: 0, 51, 102, 153, 204, 255"
    bl_options = {'INTERNAL'}

    index: bpy.props.IntProperty(default=0, options={'SKIP_SAVE'})
    direction: bpy.props.IntProperty(default=1, options={'SKIP_SAVE'})

    def execute(self, context):
        scene = context.scene
        if not hasattr(scene, "pmi_custom_rgb"):
            return {'CANCELLED'}
        value = scene.pmi_custom_rgb[self.index]
        if self.direction > 0:
            new = next((v for v in COLOR_STEPS if v > value), COLOR_STEPS[-1])
        else:
            new = next((v for v in reversed(COLOR_STEPS) if v < value), COLOR_STEPS[0])
        scene.pmi_custom_rgb[self.index] = new
        return {'FINISHED'}


class PMI_OT_PickColor(Operator):
    bl_label = "Pick interior color"
    bl_idname = "pmt.interior_pick"
    bl_description = ""
    bl_options = {'INTERNAL'}

    color_hex: bpy.props.StringProperty(name="Hex", default="", options={'HIDDEN'})
    color_name: bpy.props.StringProperty(name="Name", default="", options={'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        key = properties.color_hex.upper().lstrip("#")
        info = _NAME_INFO.get(properties.color_name) or _COLOR_INFO.get(key)
        if info is None:
            return ""
        return "%s - %s" % (info[0], info[1])

    def execute(self, context):
        _select_color(context.scene, self.color_hex, self.color_name)
        return {'FINISHED'}


class PMI_PT_InteriorColorsPanel(Panel):
    bl_label = "Custom Colors"
    bl_idname = "PMI_PT_InteriorColorsPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'PVTRM 1.6'
    bl_description = "Готовые цвета салона для активного материала"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        mat = context.active_object.active_material if context.active_object else None
        layout.label(text="Активный материал: %s" % (mat.name if mat else "нет"), icon='MATERIAL')

        # кнопки цветов только выбирают цвет (он показывается в превью); группы с заголовками, по два в ряд
        selected = getattr(scene, "pmi_selected_hex", "")
        selected_name = getattr(scene, "pmi_selected_name", "")
        for title, hint, colors in INTERIOR_GROUPS:
            # группа в рамке: заголовок с иконкой и подсказкой в той же строке, кнопки внутри (как блоки в панели осей)
            group = layout.box()
            group.label(text=("%s  (%s)" % (title, hint)) if hint else title, icon=GROUP_ICONS.get(title, 'COLOR'))
            col = group.column(align=True)
            for i in range(0, len(colors), 2):
                row = col.row(align=True)
                for hex_code, name, _desc in colors[i:i + 2]:
                    op = row.operator("pmt.interior_pick", text=name,
                                      depress=(hex_code == selected and name == selected_name))
                    op.color_hex = hex_code
                    op.color_name = name

        # превью выбранного цвета
        box = layout.box()
        if selected:
            rgb = hex_to_rgb255(selected)
            r, g, b = (int(round(c * 255)) for c in rgb)
            box.label(text="%s  #%s  (%d, %d, %d)" % (scene.pmi_selected_name, selected, r, g, b))
        else:
            box.label(text="Выбери цвет кнопкой выше или впиши свой")
        if hasattr(scene, "pmi_preview"):
            swatch = box.row()
            swatch.scale_y = PREVIEW_HEIGHT
            swatch.prop(scene, "pmi_preview", text="")

        # свой цвет: пока вписываешь значения, превью выше меняется само
        if hasattr(scene, "pmi_custom_mode"):
            self._draw_custom(layout, scene)

        # применить выбранный цвет (кнопки или свой) к активному материалу
        apply_row = layout.row()
        apply_row.scale_y = 1.4
        op = apply_row.operator("pmt.interior_color", text="Apply to material", icon='CHECKMARK')
        op.color_hex = selected

    def _draw_custom(self, layout, scene):
        # кнопка-переключатель: нажата (синяя) - ввод своего цвета открыт
        is_open = getattr(scene, "pmi_custom_open", True)
        if hasattr(scene, "pmi_custom_open"):
            layout.prop(scene, "pmi_custom_open", text="Свой цвет", toggle=True)
        else:
            layout.label(text="Свой цвет")
        if not is_open:
            return
        box = layout.box()
        box.row().prop(scene, "pmi_custom_mode", expand=True)
        if scene.pmi_custom_mode == 'RGB':
            # как в ZModeler: три ползунка 0-255 друг под другом, число справа
            col = box.column(align=True)
            for i, label in enumerate(("Красный", "Зелёный", "Синий")):
                row = col.row(align=True)
                op = row.operator("pmt.interior_step", text="", icon='TRIA_LEFT')
                op.index, op.direction = i, -1
                row.prop(scene, "pmi_custom_rgb", index=i, text=label, slider=True)
                op = row.operator("pmt.interior_step", text="", icon='TRIA_RIGHT')
                op.index, op.direction = i, 1
        else:
            box.prop(scene, "pmi_custom_hex", text="Hex")


# Высота цветного превью (1.0 = высота обычной кнопки)
PREVIEW_HEIGHT = 3.0


def _custom_changed(self, context):
    """Вписал свой цвет: он сразу показывается в превью."""
    if _SYNCING:
        return
    if self.pmi_custom_mode == 'RGB':
        hex_code = "%02X%02X%02X" % tuple(self.pmi_custom_rgb)
    else:
        hex_code = self.pmi_custom_hex
    if hex_to_rgb255(hex_code) is not None:
        _select_color(self, hex_code, "Свой цвет", sync_custom=False)


def _custom_mode_update(self, context):
    """При смене режима переносим цвет из одного представления в другое, чтобы значение не терялось."""
    global _SYNCING
    _SYNCING = True
    try:
        _convert_custom(self)
    finally:
        _SYNCING = False


def _convert_custom(self):
    if self.pmi_custom_mode == 'HEX':
        self.pmi_custom_hex = "%02X%02X%02X" % tuple(self.pmi_custom_rgb)
    else:
        rgb = hex_to_rgb255(self.pmi_custom_hex)
        if rgb is not None:
            self.pmi_custom_rgb = tuple(int(round(c * 255)) for c in rgb)


classes = (PMI_OT_InteriorColor, PMI_OT_Step, PMI_OT_PickColor, PMI_PT_InteriorColorsPanel)

_SCENE_PROPS = ("pmi_custom_open", "pmi_custom_mode", "pmi_custom_rgb", "pmi_custom_hex",
                "pmi_selected_hex", "pmi_selected_name", "pmi_preview")


def _safe_set(name, prop_factory):
    """Регистрирует свойство сцены; при ошибке пишет её в консоль, но не ломает регистрацию панели."""
    try:
        setattr(bpy.types.Scene, name, prop_factory())
    except Exception as exc:
        print("pvtrm_colors: не удалось создать свойство %s: %r" % (name, exc))


def register():
    # сначала классы, чтобы панель появилась в любом случае
    for cls in classes:
        bpy.utils.register_class(cls)

    _safe_set("pmi_selected_hex", lambda: bpy.props.StringProperty(default=""))
    _safe_set("pmi_selected_name", lambda: bpy.props.StringProperty(default=""))
    _safe_set("pmi_preview", lambda: bpy.props.FloatVectorProperty(
        name="Превью", description="Выбранный цвет как есть, без блика и освещения",
        subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, default=(0.5, 0.5, 0.5)))
    _safe_set("pmi_custom_open", lambda: bpy.props.BoolProperty(
        name="Свой цвет", description="Показать или скрыть ввод своего цвета", default=False))
    _safe_set("pmi_custom_mode", lambda: bpy.props.EnumProperty(
        name="Формат",
        description="Как задавать свой цвет",
        items=[
            ('RGB', "RGB 0-255", "Три значения 0-255, как в ZModeler"),
            ('HEX', "HEX", "Код из 6 символов, например 8C4320"),
        ],
        default='RGB',
        update=_custom_mode_update,
    ))
    _safe_set("pmi_custom_rgb", lambda: bpy.props.IntVectorProperty(
        name="RGB",
        description="Красный, зелёный, синий от 0 до 255 (как ползунки в ZModeler)",
        size=3, min=0, max=255,
        default=(140, 67, 32),
        update=_custom_changed,
    ))
    _safe_set("pmi_custom_hex", lambda: bpy.props.StringProperty(
        name="Hex",
        description="Свой цвет салона: 6 символов hex, например 8C4320",
        default="8C4320",
        maxlen=7,
        update=_custom_changed,
    ))


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in _SCENE_PROPS:
        try:
            delattr(bpy.types.Scene, prop)
        except AttributeError:
            pass
