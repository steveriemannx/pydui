// Bindings for the popup menu.
//
// Menu and MenuItem are not in dui's control factory, so the generator never sees
// them -- they are windows rather than controls (Menu derives from WindowImplBase) and
// items that are constructed against a menu rather than against a window's tree. The
// C++ example builds its settings menu out of exactly these two, so binding them here
// is what makes the equivalent possible from Python.

#include "pydui.h"

#include "window_api.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <string>

namespace pydui
{

namespace py = pybind11;

void BindMenu(py::module_& m)
{
    // ---- MenuItem --------------------------------------------------------
    //
    // A list-box item by descent, so it inherits the control API -- including the text
    // one, since the LabelTemplate chain reaches it.
    {
        auto cls = NonOwningClass<ui::MenuItem, ui::ListBoxItem>(
            m, "MenuItem", py::dynamic_attr());

        cls.def(py::init(&MakeControl<ui::MenuItem>), py::arg("parent"),
                "Create a menu item. The parent is the Menu it will be added to.");
        BindPlaceholderApi(cls);
        BindControlApi(cls);
        BindLabelOwnerApi(cls);

        cls.def("add_sub_menu_item", [](py::object self, py::object item) -> bool {
            ui::MenuItem* owner = Live<ui::MenuItem>(self);
            ui::MenuItem* child = item.cast<ui::MenuItem*>();
            RequireAlive(child);
            // The parent menu takes over the sub-item's ownership.
            return owner->AddSubMenuItem(child);
        }, py::arg("item"),
           "Nest another item under this one. The menu takes ownership of it.");

        cls.def("add_sub_menu_item_at", [](py::object self, py::object item,
                                           int index) -> bool {
            ui::MenuItem* owner = Live<ui::MenuItem>(self);
            ui::MenuItem* child = item.cast<ui::MenuItem*>();
            RequireAlive(child);
            return owner->AddSubMenuItemAt(child, static_cast<size_t>(index));
        }, py::arg("item"), py::arg("index"));
    }

    // ---- Menu ------------------------------------------------------------
    {
        auto cls = NonOwningClass<ui::Menu, ui::WindowImplBase>(
            m, "Menu", py::dynamic_attr());

        cls.def(py::init([](py::object parent, py::object related) {
            // The parent window is required: without it the application's own window
            // stops receiving events while the menu is up.
            auto* window = ResolveWindow(parent);
            ui::Control* relatedControl = nullptr;
            if (!related.is_none()) {
                relatedControl = related.cast<ui::Control*>();
                RequireAlive(relatedControl);
            }
            auto* menu = new ui::Menu(window, relatedControl);
            // Recorded while it is certainly alive, like every other object the
            // bindings hand out. Without this the very next method call on it would
            // find no entry and report it destroyed.
            NoteIfTracked(menu);
            return menu;
        }), py::arg("parent"), py::arg("related") = py::none(),
           "Create a popup menu. `related` is the control it drops down from, whose "
           "state is shown as pushed while the menu is open.");

        BindWindowBaseApi(cls);

        cls.def("show_menu", [](py::object self, const std::string& xml,
                                int x, int y) {
            Live<ui::Menu>(self)->ShowMenu(xml, ui::UiPoint(x, y));
        }, py::arg("xml"), py::arg("x"), py::arg("y"),
           "Show the menu, laid out from an XML template beneath the resource root.");

        cls.def("set_skin_folder", [](py::object self, const std::string& folder) {
            Live<ui::Menu>(self)->SetSkinFolder(folder);
        }, py::arg("folder"),
           "Where the menu's resources are looked up. Defaults to 'menu'.");

        cls.def("add_menu_item", [](py::object self, py::object item) -> bool {
            ui::Menu* menu = Live<ui::Menu>(self);
            ui::MenuItem* entry = item.cast<ui::MenuItem*>();
            RequireAlive(entry);
            return menu->AddMenuItem(entry);
        }, py::arg("item"), "Append a top-level item. The menu owns it.");

        cls.def("add_menu_control", [](py::object self, py::object control) -> bool {
            ui::Menu* menu = Live<ui::Menu>(self);
            ui::Control* entry = control.cast<ui::Control*>();
            RequireAlive(entry);
            // For things that are not items -- a separator, most often.
            return menu->AddMenuControl(entry);
        }, py::arg("control"));

        cls.def("find_menu_item", [](py::object self, const std::string& name) -> py::object {
            return Borrow(Live<ui::Menu>(self)->FindControl(name));
        }, py::arg("name"),
           "Find an item by name, as declared in the menu's XML template.");

        cls.def("close_menu", [](py::object self) {
            Live<ui::Menu>(self)->CloseMenu();
        });
    }
}

} // namespace pydui
