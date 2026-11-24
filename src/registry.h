// The two tables that tie Python objects to dui objects.
//
// Both store py::object, which is why this type is owned by *Python* rather than by
// a C++ static. A static std::unordered_map<int, py::object> would run its destructor
// during static destruction -- which CPython performs after Py_Finalize -- and every
// Py_DECREF at that point touches a dead interpreter. PYBIND11_MODULE hands ownership
// to the module attribute `_registry`, so the destructor runs while the interpreter is
// still alive. `g_registry` is nulled first, and every accessor tolerates null.
//
// GIL: every method here requires the GIL. Callers are either Python entry points or
// the trampoline hooks, which acquire it before calling in.

#ifndef PYDUI_REGISTRY_H_
#define PYDUI_REGISTRY_H_

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <cstdint>
#include <unordered_map>
#include <vector>

namespace pydui
{

namespace py = pybind11;

/** Holds the Python callables bound to dui events, and the Python wrappers of live
 * windows.
 *
 * Callables are keyed by an integer rather than captured directly in the C++ lambda
 * that dui stores. A lambda holding a py::object would run that object's destructor
 * wherever dui destroys the callback -- and controls die inside the message loop,
 * which runs with the GIL released. Capturing only an integer keeps every py::object
 * on the Python side of the boundary, where the GIL is always held.
 */
class Registry
{
public:
    Registry() = default;
    ~Registry();

    Registry(const Registry&) = delete;
    Registry& operator=(const Registry&) = delete;

    // ---- callbacks -------------------------------------------------------

    /** Register a Python callable. `owner` may be null; it is used only to drop the
     * entry once the owner dies, so that a bound method does not pin its receiver for
     * the process lifetime.
     *
     * The owner is an address rather than a typed pointer because it doubles as the
     * key into GuardTable: a Control and a WindowBase both live at the address their
     * guard entry is keyed by, and nothing here ever dereferences it.
     *
     * The returned id doubles as dui's EventCallbackID, which makes detach a single
     * DetachEventByID plus a map erase -- and guarantees we can never remove a
     * callback the XML layer registered, since those use id 0.
     */
    std::uint64_t AddCallback(py::object callable, const void* owner);

    bool RemoveCallback(std::uint64_t id);
    bool HasCallback(std::uint64_t id) const;
    py::object GetCallback(std::uint64_t id) const;

    // ---- windows ---------------------------------------------------------

    /** Keep a window's Python wrapper alive until the window dies.
     *
     * A strong reference, not a weak one: the trampoline dispatches every virtual
     * override back into this wrapper, so if Python dropped its own reference the
     * window would keep running with no way to reach the user's Python code.
     */
    void OpenWindow(ui::WindowImplBase* window, py::object self);

    /** The live wrapper for a window, or none if it was never registered or has died. */
    py::object GetWindow(ui::WindowImplBase* window) const;

    /** Drop the entry. Called from the trampoline's OnFinalMessage, before the
     * window deletes itself.
     */
    void CloseWindow(ui::WindowImplBase* window);

    // ---- embedded resources ----------------------------------------------

    /** Keep a resource buffer alive for the life of the process.
     *
     * MemoryResParam holds a span into caller-owned memory and dui makes no copy, so
     * dropping the Python bytes object would leave the resource manager reading freed
     * memory. Pinned here, in a type Python owns, rather than in a C++ static --
     * a static's destructor runs after Py_Finalize and would decref a dead
     * interpreter.
     */
    void PinResources(py::object buffer);

    // ---- timers ----------------------------------------------------------

    /** Remember which callback belongs to a dui timer id, so kill_timer can find it.
     *
     * dui hands out its own timer ids and the registry hands out its own callback ids;
     * they are unrelated numbers, and kill_timer is given the former while the
     * registry needs the latter.
     */
    void NoteTimer(std::uint64_t duiTimerId, std::uint64_t callbackId);
    std::uint64_t TakeTimer(std::uint64_t duiTimerId);

    /** A weak flag that does not expire, for timers with no owner.
     *
     * dui reads an expired flag as "cancelled" and drops the timer, and a
     * default-constructed weak_ptr is expired -- so handing it one would make an
     * ownerless timer vanish on the first poll. This is backed by a shared_ptr the
     * registry holds for the life of the process.
     */
    std::weak_ptr<ui::WeakFlag> KeepAliveFlag();

    // ---- maintenance -----------------------------------------------------

    /** Drop callbacks whose owner control is gone, and windows whose wrapper died. */
    void Sweep();

    /** Drop everything. Safe to call repeatedly; dui.shutdown() and an atexit hook
     * both do.
     */
    void Clear();

    std::size_t CallbackCount() const;
    std::size_t WindowCount() const;

private:
    std::uint64_t m_nextId = 1;
    std::unordered_map<std::uint64_t, py::object> m_callbacks;
    std::unordered_map<std::uint64_t, const void*> m_callbackOwners;
    std::unordered_map<ui::WindowImplBase*, py::object> m_windows;
    std::vector<py::object> m_pinned;
    std::unordered_map<std::uint64_t, std::uint64_t> m_timers;
    std::shared_ptr<ui::WeakFlag> m_keepAliveFlag;
};

/** The process-wide registry, or null once Python has released it. */
Registry* GetRegistry();

/** Install the registry. Called once from PYBIND11_MODULE. */
void SetRegistry(Registry* registry);

/** Build the dui event callback for a registered callable.
 *
 * Captures the id and nothing else -- see the note on Registry. Acquires the GIL
 * itself, which is correct on every path: from the message loop (GIL released), from
 * CreateWnd (GIL held), and from dui's worker threads.
 */
ui::EventCallback MakeEventBridge(std::uint64_t id);

} // namespace pydui

#endif // PYDUI_REGISTRY_H_
