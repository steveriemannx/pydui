// The window API, as two templates so that anything deriving from a window can have
// it. bind_window.cpp uses them for WindowBase/Window/WindowImplBase; bind_menu.cpp
// uses them for Menu, which is a WindowImplBase too but is registered separately
// because it is not in dui's control factory.

#ifndef PYDUI_WINDOW_API_H_
#define PYDUI_WINDOW_API_H_

#include "pydui.h"
#include "py_window.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <string>

namespace pydui
{

namespace py = pybind11;


/** The window plumbing, present on every window type. */
template <class T, class... Bases>
void BindWindowBaseApi(py::class_<T, Bases...>& cls)
{
    cls.def("create_wnd", [](py::object self, const std::string& title, bool center) -> bool {
        // Register first -- before Live() and before CreateWnd. This is the earliest
        // moment the window is genuinely in use, and CreateWnd is about to dispatch
        // into Python through the trampoline, which needs the wrapper held by the
        // registry. Doing it here rather than in __init__ also means the Python layer
        // never has to patch pybind11's constructor.
        BindWindowToRegistry(self);

        // CreateWnd is synchronous but not blocking: native window, renderer, control
        // tree and OnInitWindow all run before it returns, and it asserts the UI
        // thread. So it stays on the GIL -- the Python body of on_init_window runs
        // inside this call.
        auto* window = Live<T>(self);
        return window->CreateWnd(nullptr, ui::WindowCreateParam(title, center));
    }, py::arg("title"), py::arg("center") = true,
       "Create the native window. Runs on_init_window before returning.");

    cls.def("show_window", [](py::object self) -> bool {
        return Live<T>(self)->ShowWindow(ui::kSW_SHOW_NORMAL);
    });

    cls.def("close", [](py::object self, int return_value) {
        Live<T>(self)->CloseWnd(return_value);
    }, py::arg("return_value") = 0,
       "Ask the window to close. It is not destroyed here -- that happens later, on "
       "the message loop.");

    cls.def("set_window_size", [](py::object self, int width, int height) {
        Live<T>(self)->SetWindowSize(width, height);
    }, py::arg("width"), py::arg("height"));

    cls.def("maximize_window", [](py::object self) -> bool {
        return Live<T>(self)->ShowWindow(ui::kSW_SHOW_MAXIMIZED);
    }, "Maximize (on macOS: zoom) the window.");

    cls.def("restore_window", [](py::object self) -> bool {
        return Live<T>(self)->ShowWindow(ui::kSW_RESTORE);
    }, "Restore the window from maximized or minimized state.");

    cls.def("minimize_window", [](py::object self) -> bool {
        return Live<T>(self)->ShowWindow(ui::kSW_MINIMIZE);
    }, "Minimize the window.");

    cls.def("set_native_fullscreen", [](py::object self, bool enabled) {
        Live<T>(self)->SetNativeFullscreenEnabled(enabled);
    }, py::arg("enabled"),
       "Opt in to the platform-native fullscreen transition (macOS Spaces "
       "fullscreen with an auto-hiding title bar).");

    cls.def("set_text", [](py::object self, const std::string& text) {
        Live<T>(self)->SetText(text);
    }, py::arg("text"), "Set the window title.");

    cls.def("update_window", [](py::object self) {
        Live<T>(self)->UpdateWindow();
    });
}

/** The control-tree operations, which only exist from Window down. */
template <class T, class... Bases>
void BindWindowTreeApi(py::class_<T, Bases...>& cls)
{
    cls.def("post_quit_msg_when_closed", [](py::object self, bool enabled) {
        Live<T>(self)->PostQuitMsgWhenClosed(enabled);
    }, py::arg("enabled"),
       "Whether closing this window ends the message loop. Set this on the last "
       "window, or dui.run() never returns.");

    cls.def("invalidate_all", [](py::object self) {
        Live<T>(self)->InvalidateAll();
    });

    cls.def("find", [](py::object self, const std::string& name) -> py::object {
        return Borrow(Live<T>(self)->FindControl(name));
    }, py::arg("name"), "Find a control anywhere in the window by name, or None.");

    cls.def("attach_box", [](py::object self, py::object root) -> bool {
        auto* window = Live<T>(self);
        ui::Box* box = root.cast<ui::Box*>();
        if (!GuardTable::Instance().Alive(static_cast<const void*>(box))) {
            throw DeadObjectError();
        }
        // The window takes over the root box from here and destroys it on teardown.
        return window->AttachBox(box);
    }, py::arg("root"),
       "Make a Box the window's root. The window takes ownership of it.");
}

} // namespace pydui

#endif // PYDUI_WINDOW_API_H_
