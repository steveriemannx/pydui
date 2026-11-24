// The Python-subclassable window.
//
// A Python class deriving from dui.WindowImplBase overrides the same virtuals a C++
// window would. pybind11 finds the override through get_override(), which locates the
// Python instance from the C++ pointer, so the trampoline does not need to store the
// wrapper -- the Registry does that, for a different reason (keeping it alive).
//
// Two overrides are deliberately unlike the rest:
//
//   OnInitWindow   Python runs first and the C++ base runs *unconditionally after*.
//                  WindowImplBase::OnInitWindow binds the caption buttons
//                  (src/Utils/WinImplBase.cpp), which only exist once the control tree
//                  has been built -- so the Python body has to have run by then. The
//                  PYBIND11_OVERRIDE macro cannot express this: its no-override
//                  fallback chains to the base, giving "Python or C++" rather than
//                  "Python then C++".
//
//   OnFinalMessage  Not overridable at all. ui::Window::OnFinalMessage is `delete
//                  this` (src/Core/Window.cpp), and the window's whole control tree is
//                  already gone by the time it runs, because FinalMessage() calls
//                  ClearWindow() first. Dispatching this one into Python would let a
//                  user subclass skip or duplicate the delete, and would hand them a
//                  window whose children are already destroyed. It only releases our
//                  hold on the wrapper.

#ifndef PYDUI_PY_WINDOW_H_
#define PYDUI_PY_WINDOW_H_

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <string>

namespace pydui
{

namespace py = pybind11;

class PyWindowImplBase : public ui::WindowImplBase
{
public:
    PyWindowImplBase() = default;
    ~PyWindowImplBase() override;

    // --- overridable from Python; the C++ base always runs ------------------
    std::string GetSkinFolder() override;
    std::string GetSkinFile() override;
    void OnInitWindow() override;
    void OnInitLayout() override;
    void OnPreCloseWindow() override;
    void OnCloseWindow() override;
    ui::Control* CreateControl(const std::string& strClass) override;

    // --- not overridable; see the header comment ---------------------------
    void OnFinalMessage() override;
};

/** Wire a freshly constructed Python window into the Registry.
 *
 * Called from the Python-side __init__ wrapper in python/dui/_window.py: pybind11's
 * py::init factory is not handed the Python object, so the binding cannot do this at
 * construction time.
 */
void BindWindowToRegistry(const py::object& self);

} // namespace pydui

#endif // PYDUI_PY_WINDOW_H_
