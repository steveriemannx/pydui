#include "py_window.h"

#include "guard.h"
#include "py_errors.h"
#include "registry.h"

#include <exception>
#include <utility>

namespace pydui
{

namespace
{

/** Dispatch one virtual into Python if the user overrode it.
 *
 * Returns whether Python had an override -- not whether it succeeded. Callers chain to
 * the C++ base unconditionally, so a raising Python override must still count as
 * "handled"; otherwise the base would run twice for one call.
 *
 * The GIL is taken here rather than assumed, because these virtuals are reached both
 * with it held (CreateWnd -> OnInitWindow, called straight from Python) and with it
 * released (the message loop, which dui.run() enters without the GIL).
 */
bool InvokeOverride(const ui::WindowImplBase* self, const char* name, py::object* result)
{
    py::gil_scoped_acquire gil;

    py::function override = pybind11::get_override(self, name);
    if (!override) {
        return false;
    }

    try {
        py::object value = override();
        if (result != nullptr) {
            *result = std::move(value);
        }
    } catch (py::error_already_set& error) {
        // An exception escaping here would unwind through dui's creation path, which
        // is not written for it.
        ReportPythonException(error);
    } catch (const std::exception& error) {
        WarnAboutCppException(error.what());
    } catch (...) {
        WarnAboutCppException("unhandled C++ exception in a dui window override");
    }
    return true;
}

void InvokeVoidOverride(const ui::WindowImplBase* self, const char* name)
{
    InvokeOverride(self, name, nullptr);
}

} // namespace

PyWindowImplBase::~PyWindowImplBase() = default;

std::string PyWindowImplBase::GetSkinFolder()
{
    py::object value;
    if (InvokeOverride(static_cast<const ui::WindowImplBase*>(this), "get_skin_folder", &value)) {
        try {
            return value.cast<std::string>();
        } catch (const py::cast_error&) {
            WarnAboutCppException("get_skin_folder must return str");
        }
    }
    return ui::WindowImplBase::GetSkinFolder();
}

std::string PyWindowImplBase::GetSkinFile()
{
    py::object value;
    if (InvokeOverride(static_cast<const ui::WindowImplBase*>(this), "get_skin_file", &value)) {
        try {
            return value.cast<std::string>();
        } catch (const py::cast_error&) {
            WarnAboutCppException("get_skin_file must return str");
        }
    }
    return ui::WindowImplBase::GetSkinFile();
}

// Python first, C++ base unconditionally after.
//
// The order is not cosmetic: WindowImplBase::OnInitWindow() binds the caption buttons
// (closebtn/minbtn/maxbtn/...), which only exist once the control tree has been built,
// and a pure-code window builds that tree in the Python body. Running the base first
// would leave the window with no working caption buttons. This mirrors
// examples/hello_code/MainForm.cpp, which does its own work and calls
// BaseClass::OnInitWindow() last.
void PyWindowImplBase::OnInitWindow()
{
    InvokeVoidOverride(static_cast<const ui::WindowImplBase*>(this), "on_init_window");
    ui::WindowImplBase::OnInitWindow();
}

void PyWindowImplBase::OnInitLayout()
{
    InvokeVoidOverride(static_cast<const ui::WindowImplBase*>(this), "on_init_layout");
    ui::WindowImplBase::OnInitLayout();
}

void PyWindowImplBase::OnPreCloseWindow()
{
    // Nothing to invalidate here: the control wrappers go dead on their own, because
    // their liveness token expires the moment dui destroys them
    // (see guard.h). That happens a moment after this returns, inside
    // Window::FinalMessage -> ClearWindow.
    InvokeVoidOverride(static_cast<const ui::WindowImplBase*>(this), "on_pre_close_window");
    ui::WindowImplBase::OnPreCloseWindow();
}

void PyWindowImplBase::OnCloseWindow()
{
    InvokeVoidOverride(static_cast<const ui::WindowImplBase*>(this), "on_close_window");
    ui::WindowImplBase::OnCloseWindow();
}

ui::Control* PyWindowImplBase::CreateControl(const std::string& strClass)
{
    py::object value;
    if (InvokeOverride(static_cast<const ui::WindowImplBase*>(this), "create_control", &value)
        && !value.is_none()) {
        try {
            return value.cast<ui::Control*>();
        } catch (const py::cast_error&) {
            WarnAboutCppException("create_control must return a dui Control or None");
        }
    }
    return ui::WindowImplBase::CreateControl(strClass);
}

// Not dispatched into Python -- see the header for why.
//
// The sequence matters: release our hold on the wrapper while the interpreter is
// healthy, then let the base run its own teardown. ui::WindowImplBase::OnFinalMessage
// distinguishes modal windows (caller-owned, no self-delete) from ordinary ones, which
// delete themselves. By the time this runs, ClearWindow() has already destroyed the
// entire control tree, so nothing here may touch a control.
void PyWindowImplBase::OnFinalMessage()
{
    {
        py::gil_scoped_acquire gil;
        if (Registry* registry = GetRegistry()) {
            registry->CloseWindow(static_cast<ui::WindowImplBase*>(this));
            registry->Sweep();
        }
    }
    ui::WindowImplBase::OnFinalMessage();
}

void BindWindowToRegistry(const py::object& self)
{
    // Idempotent, and tolerant of the plain Window/WindowBase types that never reach
    // Python as instances but do share these code paths.
    if (!py::isinstance<ui::WindowImplBase>(self)) {
        return;
    }

    ui::WindowImplBase* window = self.cast<ui::WindowImplBase*>();

    // Keeps the wrapper alive for as long as the window: the trampoline dispatches
    // every virtual override back into it, so letting Python drop its own reference
    // would leave the window running with no way to reach the user's code.
    Registry* registry = GetRegistry();
    if (registry != nullptr) {
        registry->OpenWindow(window, self);
    }

    // And make it possible to tell afterwards that it died. The window deletes itself
    // inside the message loop (Window::OnFinalMessage), so a Python reference held
    // past that point is a dangling one.
    NoteIfTracked(window);
}

} // namespace pydui
