#include "app.h"

#include "guard.h"
#include "py_errors.h"
#include "registry.h"

#include <dui/dui.h>

#include <pybind11/pybind11.h>

#include <cstdint>
#include <span>
#include <stdexcept>
#include <thread>

#if defined(__APPLE__)
#include <pthread.h>
#endif

namespace pydui
{

namespace
{

/** The window-less host for the message loop.
 *
 * OnInit/OnCleanup are empty on purpose. In a C++ app they are where the app builds
 * its main window and where it calls Shutdown; here Python owns both of those, in
 * whatever order fits the program.
 */
class PyApp final : public ui::FrameworkThread
{
public:
    PyApp() : ui::FrameworkThread("pydui-ui", ui::kThreadUI) {}

    void RunLoop() { RunMessageLoop(false); }

protected:
    void OnInit() override {}
    void OnCleanup() override {}
};

PyApp* g_app = nullptr;
std::thread::id g_uiThread;
bool g_uiThreadKnown = false;
bool g_wasShutDown = false;

bool OnMainThread()
{
#if defined(__APPLE__)
    // AppKit only tolerates window and application calls from the process's main
    // thread, and dui's macOS backend reacts to an off-main-thread call with
    // dispatch_sync(dispatch_get_main_queue(), ...) -- which deadlocks rather than
    // failing, because the main thread is the one waiting on us.
    return pthread_main_np() != 0;
#else
    return true;
#endif
}

/** Create the message-loop host, if it does not exist yet.
 *
 * Done at startup rather than at run(), because a FrameworkThread built with
 * kThreadUI registers itself with ThreadManager in its *constructor*. Until that has
 * happened, ThreadManager::PostTask(kThreadUI, ...) finds no thread and fails -- so
 * post_to_ui could not queue anything until the loop was already running, which is
 * the one moment it is least useful.
 */
void EnsureMessageLoopHost()
{
    if (g_app == nullptr) {
        g_app = new PyApp();
    }
}

void ReportOpenWindowsAtShutdown()
{
    Registry* registry = GetRegistry();
    if (registry == nullptr || registry->WindowCount() == 0) {
        return;
    }
    // WindowManager only drops its list; it does not destroy the windows. Left open,
    // they simply leak at process exit, which is harmless -- but the user probably
    // meant to close them, and staying quiet would make that look intentional.
    PyErr_WarnEx(PyExc_ResourceWarning,
                 "dui.shutdown() called while windows are still open; they were not destroyed",
                 1);
}

} // namespace

bool Startup(const std::string& resource_dir)
{
    if (g_wasShutDown) {
        throw std::runtime_error("dui.startup() after dui.shutdown(); global state is gone");
    }

    const std::thread::id current = std::this_thread::get_id();
    if (g_uiThreadKnown && current != g_uiThread) {
        throw std::runtime_error(
            "dui.startup() must be called on the thread that will call dui.run()");
    }
    if (!OnMainThread()) {
        throw std::runtime_error(
            "dui.startup() must be called from the main thread");
    }

    // Record it before Startup, because GlobalManager will record this same thread as
    // the UI thread and every later check compares against it.
    g_uiThread = current;
    g_uiThreadKnown = true;

    EnsureMessageLoopHost();

    return ui::GlobalManager::Instance().Startup(
        ui::LocalFilesResParam(ui::FilePath(resource_dir)));
}

bool StartupMemory(py::object resources)
{
    if (g_wasShutDown) {
        throw std::runtime_error("dui.startup_memory() after dui.shutdown()");
    }
    const std::thread::id current = std::this_thread::get_id();
    if (g_uiThreadKnown && current != g_uiThread) {
        throw std::runtime_error(
            "dui.startup_memory() must be called on the thread that will call dui.run()");
    }
    if (!OnMainThread()) {
        throw std::runtime_error("dui.startup_memory() must be called from the main thread");
    }

    char* data = nullptr;
    Py_ssize_t size = 0;
    if (PyBytes_AsStringAndSize(resources.ptr(), &data, &size) != 0) {
        throw py::type_error("dui.startup_memory() expects a bytes object");
    }
    if (size == 0) {
        throw py::value_error("dui.startup_memory() given an empty buffer");
    }

    // dui keeps the span and never copies, so the buffer has to outlive the process.
    Registry* registry = GetRegistry();
    if (registry == nullptr) {
        throw std::runtime_error("dui is not initialised");
    }
    registry->PinResources(std::move(resources));

    g_uiThread = current;
    g_uiThreadKnown = true;

    EnsureMessageLoopHost();

    const auto* bytes = reinterpret_cast<const std::uint8_t*>(data);
    return ui::GlobalManager::Instance().Startup(
        ui::MemoryResParam(std::span<const std::uint8_t>(bytes, static_cast<std::size_t>(size))));
}

void Run()
{
    RequireUIThread();
    EnsureMessageLoopHost();

    {
        // See the header: the pump never touches Python, so holding the GIL here would
        // freeze every other Python thread for as long as the app is open.
        py::gil_scoped_release release;
        g_app->RunLoop();
    }

    // RunMessageLoop() unregisters the thread identifier on the way out, so tearing
    // the host down here is safe.
    delete g_app;
    g_app = nullptr;

    if (Registry* registry = GetRegistry()) {
        // Anything the loop left behind: task callbacks, and wrappers for windows
        // whose owner outlived them.
        registry->Clear();
    }
}

std::uint64_t SetTimer(py::object callable, unsigned interval_ms, int repeat,
                       py::object owner)
{
    RequireUIThread();
    Registry* registry = GetRegistry();
    if (registry == nullptr) {
        throw std::runtime_error("dui is not initialised");
    }

    // The timer's weak flag is its cancellation token: dui drops the timer as soon as
    // it expires. With an owner, that happens when the owner dies. Without one, it has
    // to be a flag that never expires -- a default-constructed weak_ptr is already
    // expired, and dui would discard the timer on its first poll.
    std::weak_ptr<ui::WeakFlag> flag = registry->KeepAliveFlag();
    const void* ownerKey = nullptr;
    if (!owner.is_none()) {
        if (py::isinstance<ui::Control>(owner)) {
            ui::Control* control = owner.cast<ui::Control*>();
            RequireAlive(control);
            // The flag comes from the virtual base, the key from the object itself --
            // the same split GuardTable uses, and for the same reason.
            flag = static_cast<ui::SupportWeakCallback*>(control)->GetWeakFlag();
            ownerKey = static_cast<const void*>(control);
        } else if (py::isinstance<ui::WindowImplBase>(owner)) {
            ui::WindowImplBase* window = owner.cast<ui::WindowImplBase*>();
            RequireAlive(window);
            flag = static_cast<ui::SupportWeakCallback*>(window)->GetWeakFlag();
            ownerKey = static_cast<const void*>(window);
        } else {
            throw py::type_error("timer owner must be a dui control or window");
        }
    }

    const std::uint64_t callbackId = registry->AddCallback(std::move(callable), ownerKey);

    const std::size_t timerId = ui::GlobalManager::Instance().Timer().AddTimer(
        flag,
        [callbackId]() {
            // Timers fire on the UI thread (TimerManager::Poll says so), but that
            // thread is inside dui.run(), where the GIL is released.
            py::gil_scoped_acquire gil;
            Registry* live = GetRegistry();
            if (live == nullptr) {
                return;
            }
            try {
                py::object fn = live->GetCallback(callbackId);
                if (!fn.is_none()) {
                    fn();
                }
            } catch (py::error_already_set& error) {
                ReportPythonException(error);
            } catch (const std::exception& error) {
                WarnAboutCppException(error.what());
            } catch (...) {
                WarnAboutCppException("unhandled C++ exception in a timer callback");
            }
        },
        interval_ms, repeat);

    if (timerId == 0) {
        registry->RemoveCallback(callbackId);
        throw std::runtime_error("dui: could not create the timer");
    }

    registry->NoteTimer(timerId, callbackId);
    return timerId;
}

bool KillTimer(std::uint64_t timer_id)
{
    RequireUIThread();
    Registry* registry = GetRegistry();
    if (registry == nullptr) {
        return false;
    }

    ui::GlobalManager::Instance().Timer().RemoveTimer(static_cast<std::size_t>(timer_id));
    const std::uint64_t callbackId = registry->TakeTimer(timer_id);
    return callbackId != 0 && registry->RemoveCallback(callbackId);
}

void Quit()
{
    ui::WindowBase::PostQuitMsg(0);
}

void Shutdown()
{
    RequireUIThread();
    ReportOpenWindowsAtShutdown();

    if (Registry* registry = GetRegistry()) {
        registry->Clear();
    }
    GuardTable::Instance().Sweep();

    ui::GlobalManager::Instance().Shutdown();
    // GlobalManager zeroes its UI-thread id and tears down the timers and image
    // caches, so there is no state left to re-enter.
    g_wasShutDown = true;
}

void RequireUIThread()
{
    if (!g_uiThreadKnown) {
        return; // Nothing to compare against yet; startup() will establish it.
    }
    if (std::this_thread::get_id() != g_uiThread) {
        throw std::runtime_error(
            "dui: this call must be made on the UI thread (the one that called dui.run())");
    }
}

bool IsUIThread()
{
    return g_uiThreadKnown && std::this_thread::get_id() == g_uiThread;
}

std::uint64_t PostToUI(py::object callable)
{
    Registry* registry = GetRegistry();
    if (registry == nullptr) {
        throw std::runtime_error("dui is not initialised");
    }

    const std::uint64_t id = registry->AddCallback(std::move(callable), nullptr);

    // The task captures only the id. Holding the py::object in the closure would mean
    // releasing it wherever dui discards the task, which may be a thread without the
    // GIL -- the same reason the event bridge works this way.
    const std::size_t taskId = ui::GlobalManager::Instance().Thread().PostTask(
        ui::kThreadUI,
        [id]() {
            py::gil_scoped_acquire gil;
            Registry* live = GetRegistry();
            if (live == nullptr) {
                return;
            }
            try {
                py::object fn = live->GetCallback(id);
                if (!fn.is_none()) {
                    fn();
                }
            } catch (py::error_already_set& error) {
                ReportPythonException(error);
            } catch (const std::exception& error) {
                WarnAboutCppException(error.what());
            } catch (...) {
                WarnAboutCppException("unhandled C++ exception in a posted task");
            }
            // One-shot: drop the callable now that it has run.
            if (Registry* stillLive = GetRegistry()) {
                stillLive->RemoveCallback(id);
            }
        });

    if (taskId == 0) {
        registry->RemoveCallback(id);
        throw std::runtime_error("dui: failed to post the task to the UI thread");
    }

    return id;
}

} // namespace pydui
