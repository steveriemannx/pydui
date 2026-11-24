# pydui — Python bindings for dui

[dui](https://github.com/rhett-lee/dui) is a cross-platform C++ UI library rendered
with Skia. dui has three ways to describe a UI — XML, XML compiled to C++ at build
time, and plain C++. These bindings expose the third: build the control tree from
Python, and attach Python callables as event handlers.

```python
import dui

class MainForm(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(800, 600)
        root = dui.VBox(self, bkcolor="bk_wnd_darkcolor")
        self._label = dui.Label(self, name="hello_label", text="Hello, dui!")
        button = dui.Button(self, name="hello_btn", text="Click Me")
        root.add_item(self._label)
        root.add_item(button)
        button.attach_click(self.on_click)
        self.attach_box(root)

    def on_click(self, args):
        self._label.set_text("Hello from Python!")
        return True

dui.run_window(MainForm, title="Hello")
```

`run_window` is the whole application in one call -- it mirrors dui's own
`ui::RunWindow`, which exists for the same reason. It also takes a plain function
instead of a class, for windows with no state:

```python
def build(window):
    root = dui.VBox(window)
    label = dui.Label(window, text="Hello, dui!")
    button = dui.Button(window, text="Click Me")
    button.attach_click(lambda args: (label.set_text("clicked"), True)[1])
    root.add_item(label); root.add_item(button)
    window.attach_box(root)

dui.run_window(build, title="Hello")
```

Spell the sequence out only when something has to happen between the steps:
`dui.startup()` → `form.create_wnd(...)` → `form.post_quit_msg_when_closed(True)` →
`form.show_window()` → `dui.run()` → `dui.shutdown()`.

## Build

dui is consumed as an installed CMake package, not as a source subtree: `dui::app`'s
link list names targets that only exist inside dui's own build tree, while the
installed `duiConfig.cmake` reconstructs the whole closure — Skia, the vendored image
libraries, and the platform frameworks.

```sh
cmake --install <dui>/build --prefix .dui-prefix
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
ctest --test-dir build --output-on-failure
```

Then either put `python/` on `PYTHONPATH`:

```sh
PYTHONPATH=python python3 examples/hello.py
```

or build a wheel, which packages the extension together with dui's theme resources:

```sh
pip wheel . -w dist          # needs scikit-build-core and the .dui-prefix above
pip install dist/pydui-*.whl
python3 -c "import dui; dui.startup()"
```

## How it is put together

| Concern | Where | Why it works the way it does |
|---|---|---|
| Liveness | `src/guard.h` | dui owns every window and control, so a Python wrapper can outlive its object. Every method resolves its receiver through `Live<T>()`, which checks a `weak_ptr` on dui's own `WeakFlag` — reading only the control block, so it stays valid after the object is freed. |
| Events | `src/registry.cpp` | Handlers are stored Python-side and referenced by an integer, never captured in the C++ lambda: a captured `py::object` would be destroyed inside the message loop, where the GIL is released. |
| GIL | `src/app.cpp` | The message loop runs on the calling thread with the GIL released, so other Python threads keep working. Callbacks re-acquire it on re-entry. |
| Window subclassing | `src/py_window.{h,cpp}` | A trampoline dispatches dui's virtuals into Python. `on_init_window` runs Python first and then always chains to `WindowImplBase`, which needs the control tree to exist before it can bind the caption buttons. |
| 115 control classes | `tools/gen_bindings.py` | Generated from dui's own control factory and headers, because a hand-written list of 115 is 115 chances to miss one. |
| 21 more classes the factory does not build | `tools/gen_bindings.py` + `src/bind_propertygrid.cpp`, `src/bind_listctrl.cpp` | A property grid's rows, a list's header and pooled items: dui makes these itself and hands one back from an `Add*`/`Get*` call. Their registration is hand-written, but their *methods* are still generated — the generator's `EXTRA_REGISTERED_CLASSES` is what tells it these classes exist, and that is also what makes `PropertyGrid::AddTextProperty` convertible at all, since a method returning a pointer to an unknown class is a method that gets skipped. |
| Out-parameters | `tools/gen_bindings.py` | dui reports through out-parameters — `void GetSelectedDataItems(std::vector<size_t>&)` — and a Python caller cannot pass a reference it never gets to see. A trailing non-const vector becomes the return value, and so does a trailing run of native references (`void GetSel(int32_t& start, int32_t& end)` → a tuple), which pybind11 otherwise fills in and discards. Class-typed ones (`UiRect&`) are left as they are: for those pybind11 passes a reference to the Python object's own instance, so the caller really can read the result back. |
| 33 + 36 events | `tools/gen_bindings.py` | The `attach_*` binders, bound once on `Control` and once on `WindowBase` and inherited from there. |
| ~590 control methods | `tools/gen_bindings.py` | The per-class APIs -- `Slider.set_value`, `TreeView`'s node handling, `Combo`'s items -- derived from each header's own declarations. A method a registered ancestor already declares is left to that ancestor, so it is bound once. |
| Layouts | `src/bind_layout.cpp` | The eight layout classes, plus the container's `get_layout`/`reset_layout`/`free_layout`. Ownership is dui's and mixed, so the file header spells out the handover. |
| Utilities | `src/bind_utils.cpp` | `FilePath`, the clipboard, `open_url`/`show_message_box`, and the tray icon. |
| Value types and enums | `src/bind_types.cpp` | `UiRect`, `UiSize`, `UiMargin`, `UiPadding`, `UiPoint`, `UiFixedInt` and the alignment/state/cursor enums, which a few hundred signatures take as arguments. |
| EventType, 136 values | `tools/gen_bindings.py` | Generated from `dui_defs.h`, since hand-writing the list is not a thing anyone should do. |
| Image decoding | `src/bind_image.cpp` | `decode_image(path=...)` or `decode_image(data=bytes)` → `IBitmap`, whose `pixels()` gives width×height×4 bytes. The `ImageDecoder_*` classes are not bound: dui registers one per format and picks by file header, so the entry point they serve is what matters. The channel order is the platform's, verified as RGBA on macOS against PIL. |
| File dialogs | `src/bind_utils.cpp` | `open_file`/`save_file`/`open_files`/`browse_folder`/`browse_folders`. The C++ side reports through out-parameters; each becomes a function returning the path or None. |
| XML mode | verified by `tests/test_xml_mode.py` | A window overrides `get_skin_folder`/`get_skin_file` and WindowBuilder parses the layout. The bindings were built for code mode; this checks that XML mode rides along, which it does. |
| Data binding | `src/bind_binding.cpp` + `python/dui/_binding_helpers.py` | dui's optional `ui::binding` module. `RegisterProperty` is not bound -- it needs a C++ string reference, and exists only because C++ has no reflection; `dui.binding.Observable` derives properties from ordinary attributes instead. |
| Timers | `src/app.cpp` | `set_timer(callable, ms, repeat, owner)`. The owner matters: dui cancels a timer whose weak flag expires, and a default-constructed weak flag is *already* expired -- so an ownerless timer needs one that never expires, which the registry holds. |
| Type stubs | `tools/gen_stubs.py` | `python/dui/__init__.pyi`, read out of the built module's own signatures, so `Ctrl-Space` knows about all 115 controls *and* the 81 value types, enums and sub-objects their arguments are written in terms of. Enums get members declared as values rather than `def`s, because pybind11 registers them on the class in a way that reads as methods. |
| The sort comparator | `src/bind_listctrl.cpp`, `src/api_binders.h` | `ListCtrlDataCompareFunc` is a `std::function` dui calls from inside `std::sort`, and a Python exception unwinding out of one is undefined behaviour — so the wrapper catches, reports once, and answers `False`. It is one of the three methods the generator hands to `EXTRA_BINDER_CALLS` rather than emitting itself. |

### What the generator checks rather than assumes

- **Declared is not implemented.** dui declares `WindowBase::AttachWindowDisplay*
  ChangedMsg` and never defines either one; binding them produces a module that fails
  to *load*. The generator confirms each out-of-line event binder has a symbol in
  `libdui.a` first, and reports the ones that do not.
- **Inaccessible means inaccessible.** `TreeView` declares `AddItem` private under a
  comment saying that is deliberate, and implements it as `ASSERT(0)`. Leaving it
  unbound is not enough — Python inherits, so the base class's version would still be
  reachable and would abort a debug build. Those names are shadowed with an error.
- **Platform variants are not interchangeable.** `RichEdit.h` includes one of three
  implementations depending on `DUI_BUILD_FOR_*`. The generator resolves the include
  graph from `dui/dui.h` and parses only what the target platform compiles; without
  that, `ui::RichEdit` acquired methods belonging to the Windows build.
- **A pointer return must be handed out through `Borrow`.** Returning it raw leaves
  the object out of the liveness table, and an unrecorded object reads as dead the
  first time anything touches it.
- **The base must be the nearest one.** A base that is merely *an* ancestor compiles
  and silently flattens the Python hierarchy, so the generated `base_asserts.h`
  verifies the choice at compile time.
- **A declaration can end at the end of a line.** dui writes some inline bodies with the
  brace on the next line, and the parser used to require a `;`, `{` or `=` straight
  after the parameter list — so every method written that way was invisible. It is not a
  hypothetical: `PropertyGridProperty::GetPropertyType`, the whole of `GridBoxT`, and
  `ListCtrl*ViewItem::GetLabelText` were all missing from the bindings because of it.

## Notes on dui behaviour worth knowing

- **Closing the last window with `post_quit_msg_when_closed(True)` ends the message
  loop before the window is destroyed.** `PostCloseWindow` posts the quit message, and
  the message that actually deletes the window is processed afterwards — so when
  `run()` returns, the window object is still alive and its Python wrapper still works.
  Leaking it at process exit is harmless, but a wrapper held past that point is only
  safe because of the liveness guard, not because the object is gone.
- **`TreeView.add_item` and friends raise.** dui declares them private with a comment
  saying that is deliberate, and implements them as `ASSERT(0)`. The bindings shadow
  them with an error rather than leaving Python's inheritance to reach the base
  class's version.
- **All strings are UTF-8 `std::string`** on every platform, so Python `str` maps
  across directly.
- **`send_event("mouse_enter")` raises.** dui's `Control::SendEventMsg` deliberately
  routes mouse enter and leave around the callback list, because the hover handler
  fires them itself. Sending one would run to completion and deliver nothing.
- **`startup_memory(bytes)` reads through the buffer** rather than copying it, so the
  bindings pin it for the life of the process.
- **Screen capture does not work on macOS.** `ScreenCapture_MacOS.mm`'s body is
  `return false;` behind a comment: `CGDisplayCreateImage` was removed in macOS 15
  and dui has not moved to ScreenCaptureKit. A binding for it would have been a
  capability that only ever fails, so there is none.
- **A timer's owner is its cancellation token.** `set_timer(..., owner=control)`
  makes dui stop the timer when that control dies, which is the difference between a
  periodic callback that survives its control and one that does not.
- **A list's rows are pooled.** `ListCtrlItem`, `ListCtrlSubItem` and the two view-item
  classes are recycled: dui keeps a pool of row controls and refills them on every
  refresh, so a Python reference is only good until then. The liveness guard cannot help
  — the object is still alive, it is just a different row now. `get_display_data_items()`
  returns indices, which do not go stale, and is the way to walk what is on screen.
- **A sort comparator runs inside `std::sort`, and may run without the GIL.** The
  wrapper re-acquires it, and a comparator that raises is reported as unraisable rather
  than allowed to unwind — once, not once per comparison. The list is left merely
  unsorted.
- **`sort_data_items` returns False rather than raising** when dui declines: an unknown
  column, or columns that do not all hold the same number of rows. That second one is
  easy to hit — `add_data_item` fills only the first column, so a row added that way
  needs its other cells set before a sort will take.
- **A column header's `set_visible` is dui's, not ours.** `ListCtrlHeaderItem`
  re-declares `SetVisible` as protected, saying external calls desynchronise the header;
  the binding does not offer one, and a column is hidden with `set_column_width(0)`.
- **An enum member cannot be named `None`.** `EventType.None` is a SyntaxError, not an
  AttributeError — a keyword cannot follow a dot, so a member registered under one is
  unreachable except through `getattr`. dui's "none" values are registered as
  `NoEvent`, `NoAnimation`, `NoModifier`, `NoType`, `NoFade` and `NoSort`, and
  `tests/test_conformance.py` fails if another one appears.

## Layout

```
tools/dui_parse.py       parsers for dui's control factory, macros and headers
tools/gen_bindings.py    emits src/gen/ -- run it, do not edit that directory
tools/gen_stubs.py       emits python/dui/__init__.pyi from the built module
src/                     hand-written bindings, liveness, event bridge, app lifetime
src/gen/                 generated control registrations (checked in, reviewed in diffs)
python/dui/              the public package, plus the generated .pyi
tests/                   conformance across all 115 classes, events, lifetime, memory,
                         plus one per feature area: controls, managers, the property
                         grid, the list control, images, file dialogs, XML mode
examples/hello.py        a complete window
```

`ctest` includes a `--check` run of the generator: the bindings are generated from a
different repository and checked in, so a dui that has moved on would otherwise leave
them describing classes that no longer exist.
