"""Python bindings for the dui C++ UI library.

dui builds cross-platform Skia-rendered windows from XML layouts, generated code, or
plain code. These bindings expose the pure-code mode: build the control tree from
Python, and bind events to Python callables.

    import dui

    class MainForm(dui.WindowImplBase):
        def on_init_window(self):
            root = dui.VBox(self, bkcolor="bk_wnd_darkcolor")
            self._label = dui.Label(root, name="hello", text="Hello, dui!")
            button = dui.Button(root, name="go", text="Click Me")
            root.add_item(self._label)
            root.add_item(button)
            button.attach_click(self.on_click)
            self.attach_box(root)

        def on_click(self, args):
            self._label.set_text("Hello from Python!")
            return True

    dui.startup()
    form = MainForm()
    form.create_wnd("Hello")
    form.post_quit_msg_when_closed(True)
    form.show_window()
    dui.run()
    dui.shutdown()

Everything must happen on one thread -- the process's main thread. dui's UI thread is
not a separate thread, and macOS only tolerates AppKit calls from the main one, so
startup, window creation and the message loop all belong there. run() releases the GIL
while it pumps, which is what lets other Python threads keep working.
"""

import atexit as _atexit
import os as _os
from pathlib import Path as _Path

from . import _native
from . import _binding_helpers as _binding_helpers
from ._native import (
    Box,
    Button,
    Control,
    DeadObjectError,
    EventArgs,
    HBox,
    Label,
    VBox,
    Window,
    WindowBase,
    WindowImplBase,
    add_color,
    add_icon,
    browse_folder,
    browse_folders,
    clipboard_get_text,
    color,
    decode_image,
    clipboard_set_text,
    dpi_awareness,
    has_font,
    is_dpi_aware,
    is_in_ui_thread,
    kill_timer,
    open_file,
    open_files,
    open_url,
    load_language,
    parse_color,
    post_to_ui,
    quit,
    run,
    save_file,
    set_timer,
    show_message_box,
    translate,
    windows,
    shutdown,
    startup_memory,
)

# Classes the native module defines that are neither built by the factory nor part of
# the facade. Defined here because the registry below consults it.
_EXTRA_CLASSES = (
    "UiRect", "UiSize", "UiPoint", "UiMargin", "UiPadding", "UiFixedInt",
    "UiPointF", "UiSize64", "UiColor",
    "UiRectF", "UiEstInt", "UiEstSize", "UiFixedSize", "UiFont",
    "HorAlignType", "VerAlignType", "CursorType", "ControlStateType", "UiFixedIntType",
    "UiEstIntType", "ListCtrlType", "ListCtrlSubItemSortFlag", "ComboType",
    "DateTimeEditFormat", "RenderBackendType", "VirtualDirectoryType", "ModifierKey",
    "EstimateImageType", "StateImageType", "AnimationImagePos", "ColorAdjustMode",
    "TabBoxFadeSwitchType", "ListCtrlHeaderItemSortMode",
    "Layout", "VLayout", "HLayout", "VFlowLayout", "HFlowLayout",
    "VTileLayout", "HTileLayout", "GridLayout",
    "LayoutType", "ShadowType", "EventType", "AnimationType", "DpiAwarenessMode",
    "EasingFunctionType", "FilePath", "IBitmap",
    "TrayIcon", "TrayIconMessageType", "FileDialogFileType",
    # Menu is a window, not a control; MenuItem is a control but not a factory entry.
    "Menu", "MenuItem",
    # The property grid's rows. They derive from TreeNode, so the issubclass sweep
    # would pick them up, but the grid creates them (AddGroup / AddTextProperty, ...)
    # and there is deliberately no Python constructor -- a free-standing one would
    # belong to no grid. Reachable through those calls, not through create_by_name.
    "PropertyGridGroup", "PropertyGridProperty", "PropertyGridTextProperty",
    "PropertyGridComboProperty", "PropertyGridFontProperty",
    "PropertyGridFontSizeProperty", "PropertyGridColorProperty",
    "PropertyGridDateTimeProperty", "PropertyGridIPAddressProperty",
    "PropertyGridHotKeyProperty", "PropertyGridFileProperty",
    "PropertyGridDirectoryProperty",
    "PropertyGridPropertyType",
    # The list control's data structs and the sub-objects it hands back. The structs are
    # values; the sub-objects are controls the control made, reachable through its
    # methods rather than through create_by_name.
    "ListCtrlColumn", "ListCtrlItemData", "ListCtrlSubItemData", "ListCtrlCompareParam",
    "ListCtrlSubItemData2", "ListCtrlHeader", "ListCtrlHeaderItem", "ListCtrlItem",
    "ListCtrlSubItem", "ListCtrlIconViewItem", "ListCtrlListViewItem",
    "ListCtrlReportView", "ListCtrlIconView", "ListCtrlListView",
)

# Every control class dui's factory can build, discovered by inspection rather than
# from a generated list: each class already carries its dui name as .type, so a list
# would add nothing and would be one more thing able to drift.
#
# MenuItem is excluded on purpose. It derives from Control, so the issubclass test
# below would sweep it in, but it is not something the factory builds and its GetType()
# reports "ListBoxItem" -- the base's name -- so it would break the rule this registry
# exists to uphold: type(x).__name__ == x.type.
_TYPE_REGISTRY = {
    name: obj
    for name, obj in vars(_native).items()
    if isinstance(obj, type)
    and issubclass(obj, Control)
    and name not in _EXTRA_CLASSES
    and not name.startswith("_")
}

# Expose them as dui.<Name>, spelled the way dui and the XML class attribute spell
# them. There are ~95, too many to list in the import above and pointless to maintain
# by hand.
globals().update(_TYPE_REGISTRY)

globals().update({name: getattr(_native, name) for name in _EXTRA_CLASSES})

_FACADE = [
    "DeadObjectError",
    "EventArgs",
    "Window",
    "WindowBase",
    "WindowImplBase",
    "add_color",
    "add_icon",
    "browse_folder",
    "browse_folders",
    "clipboard_get_text",
    "color",
    "decode_image",
    "clipboard_set_text",
    "create_by_name",
    "default_resource_dir",
    "dpi_awareness",
    "has_font",
    "is_dpi_aware",
    "is_in_ui_thread",
    "kill_timer",
    "post_to_ui",
    "open_file",
    "open_files",
    "load_language",
    "open_url",
    "parse_color",
    "quit",
    "registered_types",
    "run",
    "shutdown",
    "run_window",
    "save_file",
    "show_message_box",
    "set_timer",
    "startup",
    "startup_memory",
    "translate",
    "windows",
]

binding = _native.binding

__all__ = sorted([*_FACADE, *_TYPE_REGISTRY, *_EXTRA_CLASSES, "binding"])

_native_startup = _native.startup

# Release the native callback and window tables while the interpreter is still
# healthy. dui.shutdown() does this too; the hook covers the program that exits
# without calling it. Native objects left behind are leaked rather than freed, which
# is safe at exit -- the danger is the other way round, freeing a Python object after
# the interpreter has gone.
_atexit.register(_native._registry.clear)


def default_resource_dir():
    """Where dui's theme resources live.

    Checked in order: the DUIPY_RESOURCES environment variable, then the copy shipped
    inside this package. dui's own lookup is not consulted -- it resolves against the
    Python interpreter's directory, which is never where a package keeps its data.
    """
    override = _os.environ.get("DUIPY_RESOURCES")
    if override:
        return _Path(override).resolve()

    packaged = _Path(__file__).resolve().parent / "resources"
    if packaged.is_dir():
        return packaged

    raise RuntimeError(
        "dui resources not found. Set DUIPY_RESOURCES to the directory containing "
        "global.xml and the theme folders (dui's share/dui/resources)."
    )


def startup(resource_dir=None):
    """Initialise dui. Call once, on the main thread, before creating windows."""
    return _native_startup(str(_Path(resource_dir).resolve() if resource_dir
                               else default_resource_dir()))


def run_window(target, title="dui", resource_dir=None):
    """Open a window and run until it closes -- the whole application in one call.

    Mirrors dui's own ui::RunWindow / ui::RunMemory, which exist because spelling the
    sequence out is boilerplate: initialise, create the window, arrange for closing it
    to end the loop, show it, pump, tear down.

    `target` is either a WindowImplBase subclass, or a plain callable taking the window
    -- the Qt-like form for windows that need no subclass of their own:

        class MainForm(dui.WindowImplBase):
            def on_init_window(self):
                ...
        dui.run_window(MainForm, title="Hello")

        def build(window):
            root = dui.VBox(window)
            ...
            window.attach_box(root)
        dui.run_window(build, title="Hello")

    Returns when the window closes, having shut dui down. shutdown() is terminal, so
    this runs one application -- call it once, from the main thread.
    """
    if isinstance(target, type):
        factory = target
    else:
        # A function rather than a class: wrap it so it runs at the point a subclass's
        # on_init_window would, which is the only moment the control tree can be built.
        class _BuiltWindow(WindowImplBase):
            def on_init_window(self):
                target(self)

        factory = _BuiltWindow

    startup(resource_dir)

    form = factory()
    if not form.create_wnd(title):
        raise RuntimeError(f"dui: could not create the window {title!r}")

    # Both of these are what ui::RunWindow does, and both matter: without the first the
    # loop never ends, and without the second the first frame can come up blank.
    form.post_quit_msg_when_closed(True)
    form.show_window()
    form.invalidate_all()
    form.update_window()

    run()
    shutdown()


def create_by_name(type_name, parent, **attributes):
    """Create a control by its dui class name, e.g. "Button".

    The name is the same string XML uses for the class attribute and the same one
    Control.type reports.
    """
    cls = _TYPE_REGISTRY.get(type_name)
    if cls is None:
        raise KeyError(f"unknown dui control type: {type_name!r}")
    return cls(parent, **attributes)


def registered_types():
    """Every dui control type reachable through create_by_name()."""
    return sorted(_TYPE_REGISTRY)


