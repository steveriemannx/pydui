// dui Python bindings -- native extension module.

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include "app.h"
#include "guard.h"
#include "registry.h"

#include "gen/base_asserts.h"
#include "gen/register_all.inc"

namespace py = pybind11;

namespace pydui
{

void BindCore(py::module_& m);
void BindTypes(py::module_& m);
void BindBinding(py::module_& m);
void BindImage(py::module_& m);
void BindLayout(py::module_& m);
void BindListCtrl(py::module_& m);
void BindManagers(py::module_& m);
void BindMenu(py::module_& m);
void BindPropertyGrid(py::module_& m);
void BindUtils(py::module_& m);
void BindWindow(py::module_& m);

} // namespace pydui

PYBIND11_MODULE(_native, m)
{
    m.doc() = "dui UI library -- native bindings";

    // The callback and window tables are owned by *Python*, not by a C++ static.
    // A static holding py::object would be destroyed during static destruction --
    // which CPython runs after Py_Finalize -- and every Py_DECREF then touches a dead
    // interpreter. Hanging it off a module attribute means the destructor runs while
    // the interpreter is still alive. Registry's destructor nulls the global first,
    // so anything that runs afterwards sees a null registry and no-ops.
    py::class_<pydui::Registry>(m, "_Registry")
        .def("clear", &pydui::Registry::Clear)
        .def("sweep", &pydui::Registry::Sweep)
        .def_property_readonly("callback_count", &pydui::Registry::CallbackCount)
        .def_property_readonly("window_count", &pydui::Registry::WindowCount);

    pydui::SetRegistry(new pydui::Registry());
    m.attr("_registry") = py::cast(
        pydui::GetRegistry(), py::return_value_policy::take_ownership);

    py::register_exception<pydui::DeadObjectError>(m, "DeadObjectError", PyExc_RuntimeError)
        .doc() = "Raised when a Python wrapper is used after its dui object was destroyed.";

    // Order matters: pybind11 resolves a declared base by looking it up in the
    // registry, so bases must be registered before their derived classes.
    // Window -> Control/Box -> the generated leaves, whose order the generator
    // topologically sorts so no class precedes its base.
    pydui::BindWindow(m);
    pydui::BindTypes(m);
    pydui::BindCore(m);
    pydui::RegisterGeneratedControls(m);
    pydui::BindBinding(m);
    pydui::BindImage(m);
    pydui::BindLayout(m);
    pydui::BindMenu(m);
    pydui::BindManagers(m);
    // After RegisterGeneratedControls: these derive from TreeNode, PropertyGridProperty
    // and ScrollBox, so those registrations have to exist first.
    pydui::BindPropertyGrid(m);
    pydui::BindListCtrl(m);
    pydui::BindUtils(m);

    // ---- application lifetime --------------------------------------------
    m.def("startup", [](const std::string& resource_dir) -> bool {
        return pydui::Startup(resource_dir);
    }, py::arg("resource_dir"),
       "Initialise dui global resources. Call once, from the main thread, before any "
       "window. resource_dir must be absolute.");

    m.def("startup_memory", &pydui::StartupMemory, py::arg("resources"),
          "Initialise dui from embedded resources (the format tools/embed_resources.cpp\n"
          "writes). The buffer is pinned for the process lifetime.");

    m.def("run", &pydui::Run,
          "Run the message loop until the last window closes or quit() is called. "
          "Releases the GIL while it runs.");

    m.def("set_timer", &pydui::SetTimer, py::arg("callable"), py::arg("interval_ms"),
          py::arg("repeat") = -1, py::arg("owner") = py::none(),
          "Call callable() every interval_ms, on the UI thread. repeat=-1 means "
          "forever; owner, if given, is a control or window the timer dies with. "
          "Returns a timer id for kill_timer().");

    m.def("kill_timer", &pydui::KillTimer, py::arg("timer_id"),
          "Stop a timer started by set_timer().");

    m.def("quit", &pydui::Quit, "Stop the message loop.");

    m.def("post_to_ui", &pydui::PostToUI, py::arg("callable"),
          "Queue callable() to run on the UI thread. This is how a background Python "
          "thread should reach the UI -- dui is single-threaded.");

    m.def("shutdown", &pydui::Shutdown,
          "Tear down dui global state. Terminal -- nothing works afterwards.");

    m.def("is_in_ui_thread", &pydui::IsUIThread,
          "Whether the calling thread is the one dui considers the UI thread.");

    // ---- introspection, for tests ----------------------------------------
    m.def("_guard_size", []() { return pydui::GuardTable::Instance().Size(); },
          "Internal: number of objects being tracked for liveness.");
    m.def("_sweep", []() { pydui::GuardTable::Instance().Sweep(); },
          "Internal: drop liveness records for objects that are gone.");

    // Internal test hook, and the only way to reach the riskiest path in these
    // bindings. Code running from Python always holds the GIL, so a handler fired
    // from Python cannot exercise what a real input event does: dui dispatching from
    // the message loop, where dui.run() has released the GIL. This posts a task that
    // fires an event with no gil_scoped_acquire, which reproduces exactly that.
    m.def("_fire_event_without_gil", [](py::object control, const std::string& name) {
        auto* target = control.cast<ui::Control*>();
        const ui::EventType type = ui::EventUtils::StringToEventType(name);
        if (type == ui::kEventNone) {
            throw py::value_error("unknown dui event name: " + name);
        }
        ui::GlobalManager::Instance().Thread().PostTask(ui::kThreadUI, [target, type]() {
            target->SendEvent(type, 0, 0); // no GIL: the point of the hook
        });
    }, py::arg("control"), py::arg("event_name"),
       "Internal: fire an event from the UI thread with the GIL released.");
}
