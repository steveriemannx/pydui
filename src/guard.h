// Liveness tracking for Python wrappers around dui objects.
//
// dui owns every window and control it creates: a Box destroys its children
// (src/Core/Box.cpp, DoAddItemAt) and a Window deletes its root box in ClearWindow()
// before deleting itself (src/Core/Window.cpp). The Python side therefore never owns
// anything -- the holder is py::nodelete -- which means a Python wrapper can outlive
// the C++ object it points at. Every attribute and method access has to be checked.
//
// The check is built on dui's own liveness token rather than on a destructor hook.
// SupportWeakCallback holds a shared_ptr<WeakFlag> and hands out weak_ptrs
// (include/dui/Core/Callback.h); when the object dies the strong count drops and the
// weak_ptr expires. Reading an expired weak_ptr touches only the control block, never
// the object -- so it stays valid even after the object's storage is gone. That is
// precisely what makes this safe where a "has this been deleted?" pointer check would
// not be.

#ifndef PYDUI_GUARD_H_
#define PYDUI_GUARD_H_

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include "app.h"

#include <cstddef>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <unordered_map>

namespace pydui
{

namespace py = pybind11;

/** Raised when a Python wrapper is used after its C++ object has been destroyed.
 *
 * Deliberately not py::reference_cast_error: that signals a bad cast, and this is a
 * lifetime problem, which reads very differently to someone debugging.
 */
class DeadObjectError : public std::runtime_error
{
public:
    DeadObjectError() : std::runtime_error("dui object has been destroyed") {}
};

/** Maps a dui object's address to a weak handle on its lifetime.
 *
 * The address is used only as a hash key -- it is compared, never dereferenced, so an
 * entry for a freed object is harmless. Entries whose token has expired simply report
 * not-alive.
 */
class GuardTable
{
public:
    static GuardTable& Instance();

    /** Record an object's liveness token.
     *
     * `object` is the control-lineage pointer, used as the key. It is *not* the
     * SupportWeakCallback pointer: PlaceHolder inherits that one virtually, so the
     * virtual base subobject sits at a different address than the object, and a key
     * taken from it would never match a lookup done with a Control*. Along the
     * Control/Box/leaf chain the inheritance is ordinary, so every pointer in it has
     * the same address.
     *
     * `flag` must already be extracted -- converting to the virtual base reads the
     * object's memory, which is only legal while it is alive. See NoteIfTracked.
     */
    void Note(const void* object, std::weak_ptr<ui::WeakFlag> flag);

    /** Whether the object recorded at this address is still alive.
     *
     * Safe to call with the address of a destroyed object.
     */
    bool Alive(const void* object) const;

    /** Drop entries whose object is gone. Called when a window tears down, and
     * amortised inside Note() to keep the table proportional to live objects rather
     * than to objects ever created.
     */
    void Sweep();

    std::size_t Size() const;

private:
    GuardTable() = default;

    void SweepLocked();

    mutable std::mutex m_mutex;
    std::unordered_map<const void*, std::weak_ptr<ui::WeakFlag>> m_flags;
    std::size_t m_notes_since_sweep = 0;
};

/** Resolve a Python wrapper to its C++ object, refusing if that object is gone.
 *
 * Every bound method on a dui type starts here. This is the only thing standing
 * between a stale Python reference and a use-after-free, so it must not be skipped --
 * including on hand-written bindings.
 *
 * The lookup key is the pointer itself. Any type along the Control/Box/leaf chain
 * yields the same address, so a control noted as a VBox is still found when a method
 * declared on Control looks it up.
 */
template <class T>
T* Live(py::handle self)
{
    // Checked here because this is the one place every bound method goes through, and
    // because the alternative is what a violation actually produces: AppKit raises an
    // NSException when a window is created off the main thread, which surfaces in
    // Python as "Caught an unknown exception" with nothing to act on.
    RequireUIThread();

    T* object = self.cast<T*>();
    if (!GuardTable::Instance().Alive(static_cast<const void*>(object))) {
        throw DeadObjectError();
    }
    return object;
}

/** Check a control pointer that arrived from Python.
 *
 * The counterpart to Live on the way in, for arguments rather than receivers. A
 * pointer the caller never received from a dui call was never recorded and reads as
 * dead; one that was recorded but has since died reads as dead too. Both are better
 * than passing it along.
 */
template <class T>
void RequireAlive(T* object)
{
    if (object != nullptr
        && !GuardTable::Instance().Alive(static_cast<const void*>(object))) {
        throw DeadObjectError();
    }
}

/** Install the liveness token for a freshly constructed object, if it has one.
 *
 * Must be called while the object is provably alive: the upcast to the virtual
 * SupportWeakCallback base reads the object's memory, and GetWeakFlag() mints the
 * token that later tells us it has died.
 *
 * Types outside that hierarchy are skipped; they are the value-like ones (EventArgs,
 * FilePath) that get copied rather than referenced, so they cannot go stale.
 */
template <class T>
void NoteIfTracked(T* object)
{
    if constexpr (std::is_base_of_v<ui::SupportWeakCallback, T>) {
        auto* tracked = static_cast<ui::SupportWeakCallback*>(object);
        GuardTable::Instance().Note(static_cast<const void*>(object), tracked->GetWeakFlag());
    }
}

} // namespace pydui

#endif // PYDUI_GUARD_H_
