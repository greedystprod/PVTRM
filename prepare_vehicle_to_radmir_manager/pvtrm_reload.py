import os

import bpy
from .pvtrm_general import ADDON_ID

# Автообновление текстур: раз в секунду смотрит, не изменился ли файл картинки на диске, и перезагружает её.
# Включается галочкой в настройках аддона (Preferences), отдельной кнопки нигде нет.

INTERVAL = 1.0          # секунд между проверками
_mtimes = {}            # {имя картинки: время изменения файла}
_was_on = False


def _image_path(img):
    if img.source != 'FILE' or not img.filepath or img.packed_file is not None:
        return None
    try:
        return bpy.path.abspath(img.filepath, library=img.library)
    except Exception:
        return None


def _check_images():
    changed = False
    seen = set()
    for img in bpy.data.images:
        path = _image_path(img)
        if not path:
            continue
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue            # файла нет (временно занят программой, которая его пишет): пробуем в следующий раз
        key = img.name_full
        seen.add(key)
        old = _mtimes.get(key)
        _mtimes[key] = mtime
        if old is not None and mtime != old:
            try:
                img.reload()
                changed = True
            except Exception:
                _mtimes[key] = old      # не вышло (файл ещё пишется): повторим на следующей проверке
    for key in list(_mtimes):
        if key not in seen:
            del _mtimes[key]
    if changed:
        wm = bpy.context.window_manager
        for win in wm.windows:
            for area in win.screen.areas:
                area.tag_redraw()


def _enabled():
    try:
        return bool(bpy.context.preferences.addons[ADDON_ID].preferences.auto_reload_textures)
    except (KeyError, AttributeError):
        return False


def _tick():
    """Таймер идёт всегда (дёшево), но работает только пока в настройках стоит галочка."""
    global _was_on
    on = _enabled()
    try:
        if on and not _was_on:
            _mtimes.clear()             # отсчёт изменений начинается с момента включения
        if on:
            _check_images()
    except Exception as e:
        print("PVTRM auto reload:", e)
    _was_on = on
    return INTERVAL


def register():
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=INTERVAL, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    _mtimes.clear()
