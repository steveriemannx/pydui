// Shared plumbing for the bindings: the class options every dui type needs, and the
// constructor factory that turns Python keyword arguments into dui attributes.

#ifndef PYDUI_PYDUI_H_
#define PYDUI_PYDUI_H_

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include "api_binders.h"
#include "guard.h"
#include "registry.h"

#include <string>
#include <utility>

namespace pydui
{

namespace py = pybind11;

/** A pybind11 class whose C++ instances dui owns.
 *
 * The holder is the whole point. dui destroys its objects itself -- a Box deletes its
 * children, a Window deletes its root box and then itself -- so a Python-side delete
 * would be a double free. py::nodelete makes the wrapper a pure handle: it can always
 * outlive its object, which is exactly why every method goes through Live<T>().
 *
 * Spelled as an alias so the ownership decision is made in one place rather than
 * repeated across ~95 registrations.
 */
template <class T, class... Bases>
using NonOwningClass = py::class_<T, Bases..., std::unique_ptr<T, py::nodelete>>;

/** Convert one Python value to a dui attribute string.
 *
 * XML spells booleans "true"/"false", so Python bools have to be translated rather
 * than stringified -- str(True) is "True", which dui would not recognise.
 */
inline std::string AttributeValue(py::handle value)
{
    if (py::isinstance<py::bool_>(value)) {
        return value.cast<bool>() ? "true" : "false";
    }
    if (py::isinstance<py::str>(value)) {
        return value.cast<std::string>();
    }
    return py::str(value).cast<std::string>();
}

/** Resolve the Window a new control should be constructed against.
 *
 * Accepting a Box as well as a Window is a convenience: every control needs its
 * Window at construction, and a Box can supply its own.
 */
inline ui::Window* ResolveWindow(py::object parent)
{
    // ui::Window rather than ui::WindowImplBase: a Python window subclasses
    // WindowImplBase, which derives from Window, so this accepts both.
    if (py::isinstance<ui::Window>(parent)) {
        return parent.cast<ui::Window*>();
    }
    if (py::isinstance<ui::Box>(parent)) {
        return parent.cast<ui::Box*>()->GetWindow();
    }
    throw py::type_error("parent must be a dui Window or Box");
}

/** Apply keyword arguments as dui attributes.
 *
 * The same vocabulary the XML loader uses, so anything settable in a layout file is
 * settable here. `class_` maps to `class`, which is a Python keyword.
 */
inline void ApplyKeywordAttributes(ui::Control* control, const py::kwargs& kwargs)
{
    for (auto item : kwargs) {
        std::string name = py::cast<std::string>(item.first);
        if (name == "class_") {
            name = "class";
        }
        control->SetAttribute(name, AttributeValue(item.second));
    }
}

/** Construct a control the way pure-code mode does: new control, then attributes.
 *
 * The control is recorded in the liveness table while it is certainly alive, so that
 * a wrapper held past the control's destruction can be told apart from a live one.
 */
template <class T>
T* MakeControl(py::object parent, py::kwargs kwargs)
{
    ui::Window* window = ResolveWindow(std::move(parent));
    T* control = new T(window);
    ApplyKeywordAttributes(control, kwargs);
    NoteIfTracked(control);
    return control;
}

} // namespace pydui

#endif // PYDUI_PYDUI_H_
