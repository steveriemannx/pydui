// The layout API for a container, as a template so it can be added to a Box that has
// already been registered elsewhere.
//
// It cannot live in bind_layout.cpp next to the layout classes themselves: pybind11
// refuses a second registration of an existing name, and Box is registered by the
// generated control bindings before this runs.

#ifndef PYDUI_BIND_BOX_LAYOUT_H_
#define PYDUI_BIND_BOX_LAYOUT_H_

#include "pydui.h"
#include "bind_layout_freed.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

namespace pydui
{

namespace py = pybind11;

/** The container side of the layout API.
 *
 * Bound as a template so it can be added to the Box registration wherever that
 * happens, rather than registering Box a second time here -- pybind11 refuses a
 * duplicate name, and the generated control bindings register Box before this runs.
 *
 * The ownership rules are dui's; see the file header for the handover.
 */
template <class T, class... Options>
void BindBoxLayoutApi(py::class_<T, Options...>& cls)
{
    // ---- the Box side ----------------------------------------------------

    cls.def("get_layout", [](py::object self) -> py::object {
        ui::Layout* layout = Live<ui::Box>(self)->GetLayout();
        if (layout == nullptr) {
            return py::none();
        }
        return py::cast(layout, py::return_value_policy::reference);
    }, "The layout this container is using. The container owns it.");

    cls.def("reset_layout", [](py::object self, py::object layout) -> py::object {
        ui::Box* container = Live<ui::Box>(self);
        // The container takes over the new layout and hands back the old one. The
        // returned layout is now the caller's to release with free_layout.
        ui::Layout* previous = container->ResetLayout(layout.cast<ui::Layout*>());
        if (previous == nullptr) {
            return py::none();
        }
        return py::cast(previous, py::return_value_policy::reference);
    }, py::arg("layout"),
       "Install a layout. Returns the previous one, which the container no longer "
       "owns -- release it with free_layout, or let it leak.");

    cls.def("free_layout", [](py::object self, py::object layout) {
        Live<ui::Box>(self)->FreeLayout(layout.cast<ui::Layout*>());
        // Recorded so a wrapper still pointing at it raises rather than reaching into
        // freed memory. This is the one release Python can perform itself; a layout
        // freed because its container was destroyed cannot be seen.
        layout_guard::MarkFreed(layout.cast<ui::Layout*>());
    }, py::arg("layout"), "Release a layout obtained from reset_layout().");
}

} // namespace pydui

#endif // PYDUI_BIND_BOX_LAYOUT_H_
