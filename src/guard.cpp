#include "guard.h"

namespace pydui
{

namespace
{
// Sweep every N notes. Small enough that a freed-and-reused address is unlikely to
// be served from a stale entry, large enough that the sweep is not on the hot path.
constexpr std::size_t kSweepInterval = 256;
} // namespace

GuardTable& GuardTable::Instance()
{
    static GuardTable instance;
    return instance;
}

void GuardTable::Note(const void* object, std::weak_ptr<ui::WeakFlag> flag)
{
    if (object == nullptr) {
        return;
    }

    std::lock_guard<std::mutex> lock(m_mutex);
    m_flags[object] = std::move(flag);

    if (++m_notes_since_sweep >= kSweepInterval) {
        SweepLocked();
        m_notes_since_sweep = 0;
    }
}

bool GuardTable::Alive(const void* object) const
{
    std::lock_guard<std::mutex> lock(m_mutex);
    auto it = m_flags.find(object);
    if (it == m_flags.end()) {
        return false;
    }
    // Reading an expired weak_ptr is safe: only the control block is touched.
    return !it->second.expired();
}

void GuardTable::Sweep()
{
    std::lock_guard<std::mutex> lock(m_mutex);
    SweepLocked();
    m_notes_since_sweep = 0;
}

void GuardTable::SweepLocked()
{
    for (auto it = m_flags.begin(); it != m_flags.end();) {
        if (it->second.expired()) {
            it = m_flags.erase(it);
        } else {
            ++it;
        }
    }
}

std::size_t GuardTable::Size() const
{
    std::lock_guard<std::mutex> lock(m_mutex);
    return m_flags.size();
}

} // namespace pydui
