bl_info = {
    "name": "Prepare Vehicle To Radmir Manager",
    "author": "Stanislav B.",
    "version": (1, 6, 3),
    "blender": (4, 0),
    "location": "View3D > Sidebar > PVTRM 1.6",
    "description": "Помощник по подготовке мешей, материалов под конверт в GTA SA",
    "warning": "Перед применением скрипта, внимательно ознакомьтесь с тем, какие функции выполняет та или инная кнопка при нажатии. Чтобы ознакомится с данной информацией, наведите курсор на интересующую кнопку и вы увидите всплывающее окно с информацией",
    "doc_url": "t.me/greedystv",
    "tracker_url": "t.me/greedystv",
    "category": "Material",
}

import bpy

from . import pvtrm_general
from . import pvtrm_textures
from . import pvtrm_mesh
from . import pvtrm_boxsize
from . import pvtrm_axes
from . import pvtrm_check
from . import pvtrm_colors
from . import pvtrm_reload
from . import pvtrm_zmobj
from . import pvtrm_fbxtex
from . import pvtrm_update

_MODULES = (pvtrm_general, pvtrm_textures, pvtrm_mesh, pvtrm_boxsize, pvtrm_axes, pvtrm_check, pvtrm_colors, pvtrm_reload, pvtrm_zmobj, pvtrm_fbxtex, pvtrm_update)

def register():
    for module in _MODULES:
        module.register()

def unregister():
    for module in reversed(_MODULES):
        module.unregister()

if __name__ == "__main__":
    register()
