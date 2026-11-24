"""XML mode: a layout loaded from dui's theme resources.

The bindings were built for code mode, and XML mode rides along on the same machinery
-- a window returns two strings and WindowBuilder does the rest. This pins that down,
because "it should work" is not the same as "it was tried".

Run with:  PYTHONPATH=python python3 tests/test_xml_mode.py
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


class XmlForm(dui.WindowImplBase):
    def get_skin_folder(self):
        return "hello"

    def get_skin_file(self):
        return "hello.xml"

    def on_init_window(self):
        button = self.find("hello_btn")
        if button is not None:
            button.attach_click(self.on_click)

    def on_click(self, args):
        label = self.find("hello_label")
        if label is not None:
            label.set_text("clicked")
        return True


def main():
    dui.startup()
    form = XmlForm()
    if not form.create_wnd("xml"):
        print("FAIL: create_wnd")
        return 1
    form.show_window()

    state = {}

    def probe():
        label = form.find("hello_label")
        button = form.find("hello_btn")
        state["label"] = label
        state["button"] = button
        if label is not None:
            state["text"] = label.get_text()
        if button is not None:
            button.send_event("click")
            state["after"] = label.get_text() if label else None
        dui.post_to_ui(dui.quit)

    threading.Thread(target=lambda: (time.sleep(0.8), dui.post_to_ui(probe)),
                     daemon=True).start()
    dui.run()

    check("the XML was parsed into a control tree", state.get("label") is not None)
    check("a control the XML named is findable", state.get("button") is not None)
    check("its text came from the XML", state.get("text") == "Hello, dui!",
          str(state.get("text")))
    check("a Python handler on an XML control works",
          state.get("after") == "clicked", str(state.get("after")))

    dui.shutdown()
    print()
    if failures:
        print(f"FAILED: {len(failures)}: {', '.join(failures)}")
        return 1
    print("all XML mode checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
