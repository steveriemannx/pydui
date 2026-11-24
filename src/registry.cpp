#include "registry.h"

#include "guard.h"
#include "py_errors.h"

#include <exception>
#include <utility>

namespace pydui
{

namespace
{

// Owned by Python (see the header). Null once the interpreter has released it, so
// every accessor has to tolerate null rather than assume.
Registry* g_registry = nullptr;

} // namespace

Registry* GetRegistry()
{
    return g_registry;
}

void SetRegistry(Registry* registry)
{
    g_registry = registry;
}

Registry::~Registry()
{
    // Sever the global first: anything that runs during member destruction must see a
    // null registry and no-op, rather than reach back into a half-destroyed object.
    if (g_registry == this) {
        g_registry = nullptr;
    }
}

std::uint64_t Registry::AddCallback(py::object callable, const void* owner)
{
    const std::uint64_t id = m_nextId++;
    m_callbacks.emplace(id, std::move(callable));
    if (owner != nullptr) {
        m_callbackOwners.emplace(id, owner);
    }
    return id;
}

bool Registry::RemoveCallback(std::uint64_t id)
{
    m_callbackOwners.erase(id);
    return m_callbacks.erase(id) > 0;
}

bool Registry::HasCallback(std::uint64_t id) const
{
    return m_callbacks.find(id) != m_callbacks.end();
}

py::object Registry::GetCallback(std::uint64_t id) const
{
    auto it = m_callbacks.find(id);
    if (it == m_callbacks.end()) {
        return py::none();
    }
    return it->second;
}

void Registry::OpenWindow(ui::WindowImplBase* window, py::object self)
{
    if (window == nullptr) {
        return;
    }
    m_windows[window] = std::move(self);
}

py::object Registry::GetWindow(ui::WindowImplBase* window) const
{
    auto it = m_windows.find(window);
    if (it == m_windows.end()) {
        return py::none();
    }
    return it->second;
}

void Registry::CloseWindow(ui::WindowImplBase* window)
{
    m_windows.erase(window);
}

void Registry::PinResources(py::object buffer)
{
    m_pinned.push_back(std::move(buffer));
}

void Registry::NoteTimer(std::uint64_t duiTimerId, std::uint64_t callbackId)
{
    m_timers[duiTimerId] = callbackId;
}

std::uint64_t Registry::TakeTimer(std::uint64_t duiTimerId)
{
    auto it = m_timers.find(duiTimerId);
    if (it == m_timers.end()) {
        return 0;
    }
    const std::uint64_t callbackId = it->second;
    m_timers.erase(it);
    return callbackId;
}

std::weak_ptr<ui::WeakFlag> Registry::KeepAliveFlag()
{
    if (!m_keepAliveFlag) {
        m_keepAliveFlag = std::make_shared<ui::WeakFlag>();
    }
    return m_keepAliveFlag;
}

void Registry::Sweep()
{
    // Callbacks whose owner control has been destroyed would otherwise pin the
    // callable -- and, for a bound method, its receiver -- for the lifetime of the
    // process. Owners are dui controls, so the liveness token answers this directly.
    for (auto it = m_callbackOwners.begin(); it != m_callbackOwners.end();) {
        if (!GuardTable::Instance().Alive(it->second)) {
            m_callbacks.erase(it->first);
            it = m_callbackOwners.erase(it);
        } else {
            ++it;
        }
    }
}

void Registry::Clear()
{
    m_callbackOwners.clear();
    m_callbacks.clear();
    m_windows.clear();
    // Deliberately not cleared: the resource manager may still be reading through
    // these buffers while dui tears down, and the process is ending anyway.

}

std::size_t Registry::CallbackCount() const
{
    return m_callbacks.size();
}

std::size_t Registry::WindowCount() const
{
    return m_windows.size();
}

ui::EventCallback MakeEventBridge(std::uint64_t id)
{
    return [id](const ui::EventArgs& args) -> bool {
        // Reentrant-safe: pybind11 checks the thread state, so this is a no-op when
        // the caller already holds the GIL (the CreateWnd path) and a real acquire
        // when dui is driving the loop with the GIL released.
        py::gil_scoped_acquire gil;

        Registry* registry = GetRegistry();
        if (registry == nullptr || !registry->HasCallback(id)) {
            return false;
        }

        try {
            py::object callable = registry->GetCallback(id);
            py::object result = callable(py::cast(args));
            // None means "not handled", matching dui's own convention for a callback
            // that declines the event.
            if (result.is_none()) {
                return false;
            }
            return result.cast<bool>();
        } catch (py::error_already_set& error) {
            // The handler raised, or the return value could not be converted.
            ReportPythonException(error);
            return false;
        } catch (const std::exception& error) {
            WarnAboutCppException(error.what());
            return false;
        } catch (...) {
            WarnAboutCppException("unhandled C++ exception in a dui event callback");
            return false;
        }
    };
}

} // namespace pydui
