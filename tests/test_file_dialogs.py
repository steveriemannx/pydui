"""The file dialog API's shape.

What this can check: that the five entry points exist, that they are callable, and that
they reject a bad parent window with a clear error rather than opening a dialog or
crashing.

What it cannot check: choosing or cancelling a file. Dismissing a native dialog needs
Accessibility permission, which the test process does not have -- driving it from the
shell works (that was done by hand: the dialog opened, an Escape sent from the terminal
cancelled it, and open_file returned None about two seconds later), but from inside
Python the key press is denied and the dialog simply stays open. Making that automatic
would mean granting this process Accessibility, which is not something a test should
arrange for itself.

Run with:  PYTHONPATH=python python3 tests/test_file_dialogs.py
"""

import sys

import dui

failures = []


def check(label, condition, detail=""):
    print(f"  [{'ok  ' if condition else 'FAIL'}] {label}"
          f"{(' -- ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


class Form(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(300, 160)
        self.center_window()
        self.attach_box(dui.VBox(self, bkcolor="bk_wnd_darkcolor"))


def main():
    dui.startup()
    form = Form()
    if not form.create_wnd("dialogs"):
        print("FAIL: create_wnd")
        return 1

    wanted = ("open_file", "save_file", "open_files", "browse_folder", "browse_folders")
    for name in wanted:
        check(f"dui.{name} exists", callable(getattr(dui, name, None)))

    # A wrong parent must be refused before a dialog is put on screen -- otherwise the
    # error arrives as a stuck modal, which is a much worse thing to debug.
    for name in ("open_file", "browse_folder"):
        function = getattr(dui, name)
        try:
            function(object())
        except TypeError as error:
            check(f"{name} rejects a bad parent", "Window" in str(error), str(error)[:60])
        except Exception as error:  # noqa: BLE001
            check(f"{name} rejects a bad parent", False,
                  f"{type(error).__name__}: {error}")
        else:
            check(f"{name} rejects a bad parent", False, "no error raised")

    dui.shutdown()
    print()
    if failures:
        print(f"FAILED: {len(failures)}: {', '.join(failures)}")
        return 1
    print("all file dialog checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
