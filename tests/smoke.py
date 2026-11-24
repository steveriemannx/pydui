"""Non-interactive smoke test for the phase-1 bindings.

Opens a real window, fires events at it from both sides of the GIL boundary, closes
it, and checks that the Python wrappers correctly report the objects as gone
afterwards. Run with:

    PYTHONPATH=python python3 tests/smoke.py
"""

import sys
import threading
import time

import dui

failures = []


def check(label, condition, detail=""):
    status = "ok  " if condition else "FAIL"
    print(f"  [{status}] {label}{(' -- ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


def check_raises_dead(label, thunk):
    """The thunk must fail with DeadObjectError, not merely fail."""
    try:
        thunk()
    except dui.DeadObjectError:
        check(label, True)
        return
    except Exception as error:  # noqa: BLE001 - report whatever came out instead
        check(label, False, f"raised {type(error).__name__}: {error}")
        return
    check(label, False, "no exception")


class Form(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(400, 300)
        self.clicks = 0
        self.bad_clicks = 0

        root = dui.VBox(self, bkcolor="bk_wnd_darkcolor")

        self._label = dui.Label(self, name="label", text="before")
        root.add_item(self._label)

        button = dui.Button(self, name="btn", text="press")
        button.attach_click(self.on_click)
        root.add_item(button)

        # A handler that raises. It must not take the process down or wedge the event
        # loop -- dui's dispatcher is a plain loop over std::function with no try
        # around it, so the bridge has to swallow it.
        bad = dui.Button(self, name="bad", text="explode")
        bad.attach_click(self.on_bad_click)
        root.add_item(bad)

        # Two of the 33 generated binders, neither of them the hand-checked click.
        # These exist only because the generator emitted them, so exercising them is
        # what proves that path works rather than merely compiles.
        self._states = 0
        self._sizes = 0
        self._state_id = button.attach_state_changed(self.on_state_changed)
        button.attach_size_changed(self.on_size_changed)

        self.attach_box(root)

    def on_state_changed(self, args):
        self._states += 1
        return True

    def on_size_changed(self, args):
        self._sizes += 1
        return True

    def on_click(self, args):
        self.clicks += 1
        self._label.set_text(f"clicked {self.clicks}")
        return True

    def on_bad_click(self, args):
        self.bad_clicks += 1
        raise ValueError("this handler is supposed to fail")


def main():
    print("startup")
    check("dui.startup()", dui.startup() is True)
    check("is_in_ui_thread()", dui.is_in_ui_thread() is True)

    form = Form()
    check("create_wnd()", form.create_wnd("smoke") is True)
    # Deliberately not True: PostCloseWindow posts the quit message *before* the
    # window's destruction message is processed, so closing the loop's last window
    # with this set takes the loop down before FinalMessage runs and the window is
    # released. The window is closed first, below, and the loop stopped afterwards.
    form.post_quit_msg_when_closed(False)

    label = form.find("label")
    button = form.find("btn")
    bad_button = form.find("bad")

    check("find() returns a Label", type(label).__name__ == "Label", repr(label))
    check("type matches .type", type(label).__name__ == label.type)
    check("text before", label.text == "before", label.text)
    check("isinstance chain", isinstance(label, dui.Control))

    # ---- attributes and kwargs ------------------------------------------
    label.set_attribute("tooltip_text", "hi")
    styled = dui.Button(form, class_="btn_global_blue_80x30", text="x")
    check("class_ kwarg accepted", styled.type == "Button")
    check("kwargs became attributes", styled.text == "x", styled.text)

    # ---- the event bridge, GIL held -------------------------------------
    button.send_event("click")
    check("handler ran", form.clicks == 1, f"clicks={form.clicks}")
    check("handler mutated the label", label.text == "clicked 1", label.text)

    # An exception inside a handler is reported, not propagated into dui's dispatcher.
    bad_button.send_event("click")
    check("raising handler did not abort", form.bad_clicks == 1)
    button.send_event("click")
    check("loop still works after a raise", form.clicks == 2, f"clicks={form.clicks}")

    # ---- the generated event binders ------------------------------------
    button.send_event("state_changed")
    check("attach_state_changed ran", form._states == 1, f"states={form._states}")
    button.send_event("size_changed")
    check("attach_size_changed ran", form._sizes == 1, f"sizes={form._sizes}")

    # Detaching by the id an attach_* returned, without knowing which event it was for.
    check("detach()", button.detach(form._state_id) is True)
    button.send_event("state_changed")
    check("detached handler stopped firing", form._states == 1, f"states={form._states}")
    button.send_event("size_changed")
    check("other handlers unaffected", form._sizes == 2, f"sizes={form._sizes}")

    # dui routes these around SendEvent; silently doing nothing would be worse.
    try:
        button.send_event("mouse_enter")
    except ValueError:
        check("send_event explains mouse_enter", True)
    else:
        check("send_event explains mouse_enter", False, "no error raised")

    check("detach() of an unknown id", button.detach(999999) is False)

    print(f"  (window open; tracked objects: {dui._native._guard_size()})")

    def driver():
        time.sleep(1.0)
        # The path a real click takes: dui dispatches from the message loop, where
        # dui.run() released the GIL, so the bridge has to re-acquire it. Cannot be
        # reached from Python, where the GIL is always held.
        dui._native._fire_event_without_gil(button, "click")
        dui._native._fire_event_without_gil(bad_button, "click")
        time.sleep(1.0)
        dui.post_to_ui(lambda: form.close())
        time.sleep(1.0)
        dui.post_to_ui(dui.quit)

    threading.Thread(target=driver, daemon=True).start()

    print("run")
    dui.run()
    check("run() returned", True)

    check("handler ran with the GIL released", form.clicks == 3, f"clicks={form.clicks}")
    check("raising handler survived the GIL-released path",
          form.bad_clicks == 2, f"bad_clicks={form.bad_clicks}")

    # The window deleted itself inside the message loop while both wrappers were still
    # held here -- the case the liveness guard exists for.
    check_raises_dead("dead label raises DeadObjectError",
                      lambda: label.set_attribute("name", "x"))
    check_raises_dead("dead window raises DeadObjectError",
                      lambda: form.find("label"))

    print("shutdown")
    dui.shutdown()

    print()
    if failures:
        print(f"FAILED: {len(failures)} check(s): {', '.join(failures)}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
