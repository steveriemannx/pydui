// Bindings for the window classes.
//
// The chain is WindowBase -> Window -> WindowImplBase. WindowBase and Window are
// registered because pybind11 resolves a declared base by looking it up, so the chain
// has to be complete -- and because WindowBase::INativeWindow is where it stops, that
// interface being internal and of no use to Python.
//
// WindowImplBase is the class Python subclasses, and the only one with a trampoline.
//
// The API is split by where the methods actually live: window plumbing is on
// WindowBase, but the control-tree operations (find, attach_box) are on Window, which
// derives from it. Binding them together would not compile for WindowBase.

#include "pydui.h"
#include "py_window.h"

#include "gen/bind_events.h"

#include "window_api.h"
#include "gen/bind_hand_registered_methods.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <string>

namespace pydui
{

namespace py = pybind11;

void BindWindow(py::module_& m)
{
    {
        auto cls = NonOwningClass<ui::WindowBase>(m, "WindowBase", py::dynamic_attr());
        BindWindowBaseApi(cls);
        // Bound on WindowBase, inherited by Window and every Python subclass of
        // WindowImplBase.
        BindWindowEvents(cls);
        BindWindowBaseOwnMethods(cls);
    }

    {
        auto cls = NonOwningClass<ui::Window, ui::WindowBase>(m, "Window", py::dynamic_attr());
        BindWindowBaseApi(cls);
        BindWindowTreeApi(cls);
        BindWindowBaseOwnMethods(cls);
        BindWindowOwnMethods(cls);
    }

    {
        // The one class Python subclasses. PyWindowImplBase is the trampoline;
        // pybind11 recognises it by its deriving from the class rather than being a
        // base of it, so its position among the template arguments does not matter.
        auto cls = NonOwningClass<ui::WindowImplBase, ui::Window, PyWindowImplBase>(
            m, "WindowImplBase", py::dynamic_attr());

        cls.def(py::init([]() {
            // Never deleted from Python: Window::OnFinalMessage deletes the window
            // itself, from inside the message loop.
            return new PyWindowImplBase();
        }), "Create a window. Override on_init_window() to build its contents.");

        BindWindowBaseApi(cls);
        BindWindowTreeApi(cls);
        BindWindowBaseOwnMethods(cls);
        BindWindowOwnMethods(cls);
        BindWindowImplBaseOwnMethods(cls);

    }

    // Called from the Python-side __init__ wrapper, because pybind11's py::init
    // factory is not handed the Python object it is constructing.
    m.def("_bind_window", &BindWindowToRegistry, py::arg("self"),
          "Internal: register a window wrapper with the runtime.");
}

} // namespace pydui
