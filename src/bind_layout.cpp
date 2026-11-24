// Bindings for the layout objects.
//
// A Layout is the thing a Box uses to arrange its children. In XML mode it is created
// for you from the container's attributes; in code mode the attributes still work, but
// these bindings are what let a container be given a different layout object outright.
//
// Ownership is dui's and it is mixed, which is the whole difficulty here:
//
//   * Box::Box(Window*, Layout*) takes over the layout it is given;
//   * Box::GetLayout() lends it back;
//   * Box::ResetLayout(Layout*) takes the new one and *hands back* the old one, which
//     the caller then has to release with Box::FreeLayout.
//
// So a layout is owned by whoever installed it last, and neither side can be given an
// owning holder. The wrappers are non-owning, and free_layout is bound so the handover
// can actually be completed from Python.
//
// The second difficulty is that ui::Layout does not derive from SupportWeakCallback,
// so unlike the controls it has no liveness token and the GuardTable cannot tell a
// freed layout from a live one. What can be caught is the one path Python can trigger
// deliberately -- free_layout -- so that is tracked explicitly below. A layout freed
// by its box being destroyed is not detectable, and the docstrings say so.

#include "pydui.h"
#include "bind_layout_freed.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>


namespace pydui
{

namespace py = pybind11;

namespace
{

ui::Layout& LiveLayout(py::handle self)
{
    ui::Layout* layout = self.cast<ui::Layout*>();
    if (layout_guard::IsFreed(layout)) {
        throw DeadObjectError();
    }
    return *layout;
}

/** The API shared by every layout, including the concrete ones. */
template <class T, class... Options>
void BindLayoutApi(py::class_<T, Options...>& cls)
{
    cls.def_property_readonly("layout_type",
        [](py::object self) { return LiveLayout(self).GetLayoutType(); },
        "Which arrangement this is.");

    // The same attribute vocabulary the XML container uses, so a layout can be
    // configured the way a control is: child_margin, child_halign, ...
    //
    // Layout::SetAttribute takes a DpiManager, which is not something Python holds --
    // it is taken from the window the layout is installed in. A layout with no owner
    // has no window and therefore no DPI to scale against, so the call fails rather
    // than guessing.
    cls.def("set_attribute", [](py::object self, const std::string& name,
                                const std::string& value) -> bool {
        ui::Layout& layout = LiveLayout(self);
        ui::Box* owner = layout.GetOwner();
        ui::Window* window = owner != nullptr ? owner->GetWindow() : nullptr;
        if (window == nullptr) {
            throw std::runtime_error(
                "dui: set_attribute needs the layout to be installed in a container "
                "first -- the DPI it scales against comes from the window");
        }
        return layout.SetAttribute(name, value, window->Dpi());
    }, py::arg("name"), py::arg("value"));

    cls.def("is_v_layout", [](py::object self) { return LiveLayout(self).IsVLayout(); });
    cls.def("is_h_layout", [](py::object self) { return LiveLayout(self).IsHLayout(); });
    cls.def("is_tile_layout", [](py::object self) { return LiveLayout(self).IsTileLayout(); });

    cls.def("get_owner", [](py::object self) -> py::object {
        return Borrow(LiveLayout(self).GetOwner());
    }, "The Box this layout is installed in, or None.");

    cls.def("set_child_margin", [](py::object self, int margin) {
        LiveLayout(self).SetChildMargin(margin);
    }, py::arg("margin"));
    cls.def("set_child_margin_x", [](py::object self, int margin) {
        LiveLayout(self).SetChildMarginX(margin);
    }, py::arg("margin"));
    cls.def("set_child_margin_y", [](py::object self, int margin) {
        LiveLayout(self).SetChildMarginY(margin);
    }, py::arg("margin"));
    cls.def("get_child_margin_x",
        [](py::object self) { return LiveLayout(self).GetChildMarginX(); });
    cls.def("get_child_margin_y",
        [](py::object self) { return LiveLayout(self).GetChildMarginY(); });

    cls.def("set_child_halign", [](py::object self, ui::HorAlignType align) {
        LiveLayout(self).SetChildHAlignType(align);
    }, py::arg("align"));
    cls.def("set_child_valign", [](py::object self, ui::VerAlignType align) {
        LiveLayout(self).SetChildVAlignType(align);
    }, py::arg("align"));
}

/** Bind one concrete layout as a subclass of the base. */
template <class T>
void BindLayoutType(py::module_& m, const char* name, const char* doc)
{
    auto cls = py::class_<T, ui::Layout, std::unique_ptr<T, py::nodelete>>(m, name, doc);
    cls.def(py::init<>());
    BindLayoutApi(cls);
}

} // namespace

void BindLayout(py::module_& m)
{
    {
        auto cls = py::class_<ui::Layout, std::unique_ptr<ui::Layout, py::nodelete>>(
            m, "Layout", "The base layout. Prefer a concrete one.");
        cls.def(py::init<>());
        BindLayoutApi(cls);
    }

    BindLayoutType<ui::VLayout>(m, "VLayout", "Stacks children vertically.");
    BindLayoutType<ui::HLayout>(m, "HLayout", "Places children side by side.");
    BindLayoutType<ui::VFlowLayout>(m, "VFlowLayout",
                                    "Wraps children onto new rows as they fill.");
    BindLayoutType<ui::HFlowLayout>(m, "HFlowLayout",
                                    "Wraps children onto new columns as they fill.");
    BindLayoutType<ui::VTileLayout>(m, "VTileLayout", "Lays children out in a grid.");
    BindLayoutType<ui::HTileLayout>(m, "HTileLayout", "Lays children out in a grid.");
    BindLayoutType<ui::GridLayout>(m, "GridLayout",
                                   "Arranges children on an explicit row/column grid.");
}

} // namespace pydui
