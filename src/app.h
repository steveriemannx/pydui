// Application lifetime: startup, the message loop, and shutdown.
//
// The threading model is simpler than it looks. dui's UI thread is not a separate
// thread: a FrameworkThread built with kThreadUI registers whichever thread constructs
// it (src/Core/FrameworkThread.cpp), and RunMessageLoop() pumps on that same thread.
// So the UI thread is simply the one that called dui.run() -- which, in a Python
// program, is the main thread. That is also what AppKit requires, and it is why
// dui.startup() refuses to run anywhere else: GlobalManager::Startup records the
// calling thread as the UI thread, and getting that wrong silently breaks every
// UI-thread assertion in the library afterwards.

#ifndef PYDUI_APP_H_
#define PYDUI_APP_H_

#include <pybind11/pybind11.h>

#include <cstdint>
#include <string>

namespace pydui
{

namespace py = pybind11;

/** Initialise dui's global state. Must run on the UI thread, before any window. */
bool Startup(const std::string& resource_dir);

/** Initialise from resources embedded in the caller's buffer.
 *
 * The buffer is the format tools/embed_resources.cpp writes ("DUIR" header followed by
 * a path table and the file contents). dui reads through it for the life of the
 * process, so the bindings pin it rather than copy it.
 */
bool StartupMemory(py::object resources);

/** Pump the message loop until the last window closes or Quit() is called.
 *
 * Releases the GIL for the duration. The macOS loop is a hand-written
 * nextEventMatchingMask/sendEvent pump that never touches Python, so holding the GIL
 * across it would only block every other Python thread for the life of the app.
 * Callbacks re-acquire it on the way back in.
 */
void Run();

/** Stop the message loop. Safe to call from an event handler. */
void Quit();

/** Tear down dui's global state. Terminal: nothing works afterwards. */
void Shutdown();

/** Raise if the caller is not on the UI thread.
 *
 * Every entry point that touches dui state calls this. It matters because Run()
 * releases the GIL, which leaves other Python threads free to call into dui while the
 * loop is running -- and dui asserts the UI thread in dozens of places.
 */
void RequireUIThread();

bool IsUIThread();

/** Queue a callable to run on the UI thread.
 *
 * The way for a background Python thread to touch the UI: dui is single-threaded and
 * asserts as much, and run() releases the GIL, so a worker thread calling into a
 * control directly is a data race rather than an error. Returns the task id.
 */
std::uint64_t PostToUI(py::object callable);

/** Start a timer that calls `callable` on the UI thread.
 *
 * `repeat` is how many times it fires; -1 means indefinitely. `owner`, if given, is a
 * control or window whose lifetime the timer follows -- dui cancels it when that
 * object dies, so a periodic callback cannot outlive the thing it updates.
 *
 * Returns dui's timer id, for kill_timer().
 */
std::uint64_t SetTimer(py::object callable, unsigned interval_ms, int repeat,
                       py::object owner);

/** Stop a timer started by SetTimer(). Safe to call with an unknown id. */
bool KillTimer(std::uint64_t timer_id);

} // namespace pydui

#endif // PYDUI_APP_H_
