"""Conformance across every generated control class.

The bindings for ~95 classes are produced by a generator, so the failure mode worth
guarding against is a class that is registered under the wrong name, derives from the
wrong base, or is missing from the module entirely -- all of which stay invisible until
someone happens to use that one control.

The check is a single property, applied to every class: the Python type name, the dui
class string from GetType(), and the factory name are all the same string. dui keeps
those in agreement by construction, so any disagreement is a binding bug.

Run with:  PYTHONPATH=python python3 tests/test_conformance.py
"""

import keyword
import sys

import dui

failures = []


def fail(what, detail=""):
    failures.append(f"{what}{(': ' + detail) if detail else ''}")


class Form(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(200, 200)
        # Everything is parented here so the window's teardown destroys it all; a
        # control created and never attached would simply leak.
        self._root = dui.VBox(self)

        self._instances = {}
        for name in dui.registered_types():
            cls = getattr(dui, name)
            try:
                instance = cls(self._root)
            except Exception as error:  # noqa: BLE001 - report the class, not the trace
                fail(f"{name}: construct", f"{type(error).__name__}: {error}")
                continue
            self._instances[name] = instance

        self.attach_box(self._root)


def main():
    dui.startup()

    form = Form()
    if not form.create_wnd("conformance"):
        fail("create_wnd")
        return 1

    expected = set(dui.registered_types())
    built = set(form._instances)

    print(f"registered: {len(expected)}   constructed: {len(built)}")

    for name in sorted(expected - built):
        fail(f"{name}: not constructed")
    for name in sorted(built - expected):
        fail(f"{name}: constructed but not registered")

    for name in sorted(built & expected):
        instance = form._instances[name]

        # The name dui reports for the object must be the name Python sees.
        reported = instance.type
        if reported != name:
            fail(f"{name}: GetType() reports {reported!r}")

        if type(instance).__name__ != name:
            fail(f"{name}: Python type is {type(instance).__name__!r}")

        # And it must be reachable through the registry, which is what
        # create_by_name uses.
        if dui._TYPE_REGISTRY.get(name) is not type(instance):
            fail(f"{name}: registry points at the wrong class")

        # Every control carries the base API.
        for method in ("set_attribute", "set_class", "find", "invalidate",
                       "attach_click", "send_event"):
            if not hasattr(instance, method):
                fail(f"{name}: missing {method}")

    # create_by_name should reach the same classes the registry does.
    for name in sorted(expected):
        try:
            made = dui.create_by_name(name, form._root)
        except Exception as error:  # noqa: BLE001
            fail(f"create_by_name({name})", f"{type(error).__name__}: {error}")
            continue
        if made.type != name:
            fail(f"create_by_name({name}) returns {made.type!r}")

    # The classes dui marks as forbidden must refuse rather than abort.
    tree = dui.create_by_name("TreeView", form._root)
    for method in ("add_item", "remove_item", "remove_all_items"):
        try:
            getattr(tree, method)(form._root)
        except RuntimeError:
            pass
        except Exception as error:  # noqa: BLE001
            fail(f"TreeView.{method}", f"raised {type(error).__name__}, expected RuntimeError")
        else:
            fail(f"TreeView.{method}", "did not raise")

    # And a control that supports it must work.
    box = dui.VBox(form._root)
    label = dui.Label(form._root)
    if not box.add_item(label):
        fail("VBox.add_item returned False")

    # ---- enum members must be spellable ----------------------------------
    #
    # A pybind11 enum whose member is a Python keyword is registered under a name no
    # caller can write: `EventType.None` is a SyntaxError, not an AttributeError, so
    # even the traceback is unhelpful -- only getattr could have reached it. Six enums
    # had one when this check was added, so it is not a hypothetical.
    #
    # Enums are not controls, so they are not in registered_types(); they are found the
    # way the facade finds everything, by what the native module exposes.
    enum_count = 0
    for name in dir(dui):
        if name.startswith("_"):
            continue
        members = getattr(getattr(dui, name), "__members__", None)
        if not members:
            continue
        enum_count += 1
        for member in members:
            if not member.isidentifier() or keyword.iskeyword(member):
                fail(f"{name}.{member}", "not spellable in Python")

    print()
    if failures:
        print(f"FAILED: {len(failures)}")
        for line in failures[:40]:
            print(f"  {line}")
        if len(failures) > 40:
            print(f"  ... and {len(failures) - 40} more")
        return 1
    print(f"all {len(built)} classes conform")
    return 0


if __name__ == "__main__":
    code = main()
    dui.shutdown()
    sys.exit(code)
