// The record of layouts Python has released.
//
// ui::Layout does not derive from SupportWeakCallback, so unlike the controls it has no
// liveness token and the GuardTable cannot tell a freed layout from a live one. This
// tracks the one release Python can perform itself -- free_layout -- so a wrapper still
// pointing at it raises instead of reaching into freed memory.

#ifndef PYDUI_BIND_LAYOUT_FREED_H_
#define PYDUI_BIND_LAYOUT_FREED_H_

#include <dui/dui.h>

#include <mutex>
#include <unordered_set>

namespace pydui
{

namespace layout_guard
{

inline std::unordered_set<const void*>& Freed()
{
    static std::unordered_set<const void*> freed;
    return freed;
}

inline std::mutex& Mutex()
{
    static std::mutex mutex;
    return mutex;
}

/** Mark a layout as freed, so a wrapper still holding it fails loudly. */
inline void MarkFreed(ui::Layout* layout)
{
    if (layout == nullptr) {
        return;
    }
    std::lock_guard<std::mutex> lock(Mutex());
    Freed().insert(static_cast<const void*>(layout));
}

/** Whether this layout has been released through free_layout. */
inline bool IsFreed(ui::Layout* layout)
{
    std::lock_guard<std::mutex> lock(Mutex());
    return Freed().count(static_cast<const void*>(layout)) != 0;
}

} // namespace layout_guard

} // namespace pydui

#endif // PYDUI_BIND_LAYOUT_FREED_H_
