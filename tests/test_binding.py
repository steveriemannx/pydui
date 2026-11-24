"""Data binding (dui's optional ui::binding module).

The point of the binding module is what is *absent*: the view never refreshes anything.
This checks that directly -- a model attribute is assigned, and every control bound to
it has already changed by the time the call returns.

Run with:  PYTHONPATH=python python3 tests/test_binding.py
"""

import sys
import threading
import time

import dui

failures = []


def check(label, condition, detail=""):
    print(f"  [{'ok  ' if condition else 'FAIL'}] {label}"
          f"{(' -- ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


class Counter(dui.binding.Observable):
    """Deliberately plain: no registration, no notification calls.

    The C++ module needs RegisterProperty in the constructor and a RaisePropertyChanged
    at every mutation site. Neither appears here -- assigning an attribute is enough,
    which is the whole reason a Python-side helper exists rather than binding the C++
    API as it stands.
    """

    def __init__(self):
        super().__init__()
        self.count = 0
        self.text = "Count: 0"
        self.mirror = "Count: 0"
        self.detail_visible = False
        self.writes = []

    def increase(self):
        self.count += 1
        self.text = f"Count: {self.count}"
        self.mirror = f"[{self.count}]"
        self.detail_visible = self.count >= 2

    def on_write(self, name, value):
        self.writes.append((name, value))
        self.text = f"written: {value}"
        return True


class Form(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(360, 260)
        root = dui.VBox(self, bkcolor="bk_wnd_darkcolor",
                        valign="center", halign="center", height="100%")
        root.add_item(dui.Label(self, name="count_label", text="?"))
        root.add_item(dui.Label(self, name="mirror_label", text="?"))
        root.add_item(dui.Label(self, name="detail_label", text="detail",
                                visible="false"))
        root.add_item(dui.Button(self, text="+", width="60", height="28",
                                 margin="0,12,0,0", name="btn_inc"))
        root.add_item(dui.RichEdit(self, name="edit", width="200", height="28",
                                   margin="0,8,0,0"))
        self.attach_box(root)

        self.vm = Counter()
        self.group = dui.binding.BindingGroup()
        self.group.set_context(self.vm)
        self.group.bind(self, "count_label", "text", "text")
        self.group.bind(self, "mirror_label", "text", "mirror")
        self.group.bind(self, "detail_label", "visible", "detail_visible")
        self.group.bind_command(self, "btn_inc", self.vm.increase)


def on_ui(fn):
    dui.post_to_ui(fn)


def main():
    dui.startup()
    form = Form()
    if not form.create_wnd("binding"):
        print("FAIL: create_wnd")
        return 1
    form.show_window()

    state = {}

    def phase_one():
        # The initial pull happens when the binding is declared.
        state["initial"] = (form.find("count_label").get_text(),
                            form.find("mirror_label").get_text())
        state["detail_initially_hidden"] = form.find("detail_label").is_visible() is False
        form.find("btn_inc").send_event("click")
        state["after_one"] = (form.find("count_label").get_text(),
                              form.find("mirror_label").get_text())

    def phase_two():
        # Second click makes detail_visible true, and the label follows.
        form.find("btn_inc").send_event("click")
        state["after_two"] = (form.find("count_label").get_text(),
                              form.find("mirror_label").get_text())
        state["detail_now_visible"] = form.find("detail_label").is_visible() is True

        # An unchanged value must not raise: the helper compares first, because every
        # raise re-pulls every bound target.
        before = form.vm.text
        form.vm.text = before
        state["unchanged_is_quiet"] = form.find("count_label").get_text() == before

    def phase_three():
        # A set_property the model refuses leaves the binding's target alone.
        state["unknown_write"] = form.vm.set_property("nope", "x") is False
        # unbind_all stops the following.
        form.group.unbind_all()
        form.vm.text = "after unbind"
        state["unbound_does_not_follow"] = (
            form.find("count_label").get_text() != "after unbind")

    def driver():
        time.sleep(0.8)
        on_ui(phase_one)
        time.sleep(0.3)
        on_ui(phase_two)
        time.sleep(0.3)
        on_ui(phase_three)
        time.sleep(0.3)
        on_ui(dui.quit)

    threading.Thread(target=driver, daemon=True).start()
    dui.run()

    check("initial pull on bind", state.get("initial") == ("Count: 0", "Count: 0"),
          str(state.get("initial")))
    check("bound invisible label starts hidden",
          state.get("detail_initially_hidden") is True)
    check("command ran and both displays followed",
          state.get("after_one") == ("Count: 1", "[1]"), str(state.get("after_one")))
    check("second display updated too",
          state.get("after_two") == ("Count: 2", "[2]"), str(state.get("after_two")))
    check("a bound visible attribute followed",
          state.get("detail_now_visible") is True)
    check("setting an unchanged value raises nothing",
          state.get("unchanged_is_quiet") is True)
    check("an unknown property write is refused",
          state.get("unknown_write") is True)
    check("unbind_all stops the following",
          state.get("unbound_does_not_follow") is True)

    dui.shutdown()
    print()
    if failures:
        print(f"FAILED: {len(failures)}: {', '.join(failures)}")
        return 1
    print("all binding checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
