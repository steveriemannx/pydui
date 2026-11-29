// Bindings for the managers hanging off GlobalManager.
//
// GlobalManager is where dui keeps its process-wide state, and its accessors are the
// entry points into it -- the same shape ImageDecoderFactory turned out to have, one
// level up. Each of these is a small set of genuinely user-facing calls:
//
//   ColorManager  read and register named colours (the ones bkcolor="..." refers to)
//   LangManager   load a string table and look strings up in it
//   WindowManager enumerate the open windows
//   FontManager   ask whether a font id exists
//   DpiManager    ask about DPI awareness
//
// The ones left out are left out for cause: GetRenderFactory is the renderer, which
// Python does not drive; ImageManager's cache is already covered by decode_image;
// Icon, Cursor and MemoryResources have no call a Python caller would make -- the icon
// and cursor names are used as attribute strings, and resources are handled at startup.
//
// Names are free functions rather than manager objects: dui's managers are statics
// reached through a singleton, and handing Python a ColorManager would only add a step
// between the caller and the one thing they wanted to do.

#include "pydui.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>
#include <dui/Core/ColorManager.h>
#include <dui/Core/DpiAwareness.h>
#include <dui/Core/DpiManager.h>
#include <dui/Core/FontManager.h>
#include <dui/Core/IconManager.h>
#include <dui/Core/LangManager.h>
#include <dui/Core/WindowManager.h>

#include <string>
#include <vector>

namespace pydui
{

namespace py = pybind11;

namespace
{

/** GlobalManager, or a clear error rather than a crash before startup(). */
ui::GlobalManager& Manager()
{
    return ui::GlobalManager::Instance();
}

} // namespace

void BindManagers(py::module_& m)
{
    // ---- colours ---------------------------------------------------------
    //
    // The names are the ones the theme's global.xml defines and every colour attribute
    // already accepts as a string; these are for when the value itself is wanted, or for
    // registering a new name to use in attributes afterwards.
    m.def("color", [](const std::string& name) {
        return Manager().Color().GetColor(name);
    }, py::arg("name"),
       "Look up a named colour, e.g. 'bk_wnd_darkcolor'. Returns a UiColor; an unknown "
       "name gives an empty one.");

    m.def("add_color", [](const std::string& name, py::object value) {
        // Accepting a UiColor or the same strings an attribute takes -- '#FF6B35',
        // 'blue' -- so a colour read from the theme can be registered back under
        // another name without converting by hand.
        if (py::isinstance<ui::UiColor>(value)) {
            Manager().Color().AddColor(name, value.cast<ui::UiColor>());
            return;
        }
        Manager().Color().AddColor(name, value.cast<std::string>());
    }, py::arg("name"), py::arg("value"),
       "Register a colour name, so attributes can refer to it afterwards. The value is "
       "either a UiColor or a string such as '#FF6B35'.");

    m.def("parse_color", &ui::ColorManager::ConvertToUiColor, py::arg("text"),
          "Parse a colour the way an attribute would: '#AARRGGBB', or a built-in name "
          "such as 'blue'.");

    // ---- language --------------------------------------------------------
    // ReloadLanguage takes the directory and the file name as two arguments rather than
    // one path, because in the embedded-resources mode there is no path to join --
    // ResourceParam carries the same pair for the same reason. Note that startup()
    // already loads languagePath/languageFileName (both have defaults, "lang" and
    // "zh_CN.txt"), so this is for switching language afterwards, not for loading one
    // the first time.
    // The directory is left empty on purpose. ReloadLanguage treats an empty path as
    // "reuse the one already established", which startup() set from the resource root;
    // passing a relative "lang" instead would override it with something that only
    // resolves in the embedded-resource mode, where lookups go through a memory map
    // rather than the filesystem.
    m.def("load_language", [](const std::string& file_name) {
        return Manager().ReloadLanguage(ui::FilePath(), file_name);
    }, py::arg("file_name"),
       "Switch to another language table, e.g. 'en_US.txt'. startup() already loads "
       "'zh_CN.txt'. A failed load leaves the table empty, so check the result.");

    m.def("translate", [](const std::string& id) {
        return Manager().Lang().GetStringViaID(id);
    }, py::arg("id"),
       "The string registered under this id, or an empty string if there is none. Does "
       "not fall back to the id itself, so check the result.");

    // ---- windows ---------------------------------------------------------
    m.def("windows", []() {
        py::list result;
        for (const auto& window : Manager().Windows().GetAllWindowList()) {
            // get(), not the pointer itself: WindowPtr is dui's own ControlPtrT, which
            // pybind11 has no caster for -- casting it directly produces a broken list
            // rather than a type error. Borrowed either way; the framework owns windows.
            ui::Window* raw = window.get();
            result.append(raw == nullptr ? py::none()
                                         : py::cast(raw, py::return_value_policy::reference));
        }
        return result;
    }, "Every open window, as a list. The framework owns them.");

    // ---- fonts -----------------------------------------------------------
    m.def("has_font", [](const std::string& font_id) {
        return Manager().Font().HasFontId(font_id);
    }, py::arg("font_id"),
       "Whether a font id exists, e.g. 'system_12'. These are the names the theme and "
       "the font attribute use.");

    // ---- icons -----------------------------------------------------------
    m.def("add_icon", [](const std::string& image_string) {
        return Manager().Icon().AddIcon(image_string);
    }, py::arg("image_string"),
       "Register a themed image string (e.g. 'public/filesystem/folder.svg') as an "
       "icon and return its id, for TreeNode.set_bk_icon_id.");

    // ---- DPI -------------------------------------------------------------
    m.def("is_dpi_aware", []() { return Manager().Dpi().IsDpiAware(); },
          "Whether the process took over DPI handling.");

    m.def("dpi_awareness", []() { return Manager().Dpi().GetDpiAwareness(); },
          "Which DPI awareness mode is in effect.");
}

} // namespace pydui
