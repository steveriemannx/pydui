"""The managers hanging off GlobalManager, and the language table they drive.

The colour and language checks are the substantive ones: a lookup that always returned
the same value, or a table that never loaded, would both look like a working API from
the outside.

Run with:  PYTHONPATH=python python3 tests/test_managers.py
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


class Form(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(300, 160)
        self.center_window()
        self.attach_box(dui.VBox(self, bkcolor="bk_wnd_darkcolor"))


def main():
    dui.startup()

    # ---- colours ---------------------------------------------------------
    #
    # Two names that the theme gives different values, so a lookup that only ever
    # returned one thing would be caught.
    dark = dui.color("bk_wnd_darkcolor")
    split = dui.color("splitline_level1")
    check("a theme colour is readable", not dark.is_empty(), repr(dark))
    check("different names give different colours", dark.argb != split.argb,
          f"{dark} vs {split}")
    check("an unregistered name is empty", dui.color("no_such_colour").is_empty())

    accent = dui.parse_color("#FF6B35")
    check("a colour string parses", accent.argb == 0xFFFF6B35, hex(accent.argb))
    dui.add_color("pydui_accent", accent)
    check("a registered colour reads back", dui.color("pydui_accent").argb == accent.argb)
    dui.add_color("pydui_from_string", "#11223344")
    check("registering from a string works",
          dui.color("pydui_from_string").argb == 0x11223344)

    # ---- language --------------------------------------------------------
    #
    # startup() already loads zh_CN.txt, which is the thing worth pinning: a caller
    # should not have to load one.
    check("startup loaded a language table",
          dui.translate("STRID_EXIT_FULLSCREEN") != "",
          repr(dui.translate("STRID_EXIT_FULLSCREEN")))
    chinese = dui.translate("STRID_EXIT_FULLSCREEN")

    if dui.load_language("en_US.txt"):
        check("switching language changes the text",
              dui.translate("STRID_EXIT_FULLSCREEN") != chinese,
              repr(dui.translate("STRID_EXIT_FULLSCREEN")))
        dui.load_language("zh_CN.txt")
        check("switching back restores it",
              dui.translate("STRID_EXIT_FULLSCREEN") == chinese)
    else:
        check("en_US.txt is available to switch to", False)

    check("an unknown id is empty, not the id",
          dui.translate("NO_SUCH_ID_AT_ALL") == "")

    # ---- the rest --------------------------------------------------------
    check("a known font id exists", dui.has_font("system_12") is True)
    check("an unknown font id does not", dui.has_font("no_such_font") is False)
    check("DPI awareness was reported", isinstance(dui.is_dpi_aware(), bool))
    check("a DPI awareness mode came back",
          dui.dpi_awareness().name in dui.DpiAwarenessMode.__members__,
          str(dui.dpi_awareness()))

    # ---- window enumeration ----------------------------------------------
    #
    # Needs a window to be worth anything, and the wrapper identity is the point: it
    # is the same Python object, not a second one for the same C++ window.
    form = Form()
    if not form.create_wnd("managers"):
        print("FAIL: create_wnd")
        return 1
    form.show_window()

    state = {}

    def probe():
        open_windows = dui.windows()
        state["count"] = len(open_windows)
        state["identity"] = any(w is form for w in open_windows)
        dui.post_to_ui(dui.quit)

    threading.Thread(target=lambda: (time.sleep(0.8), dui.post_to_ui(probe)),
                     daemon=True).start()
    dui.run()

    check("windows() lists the open window", (state.get("count") or 0) >= 1,
          str(state.get("count")))
    check("it is the same wrapper, not a new one", state.get("identity") is True)

    dui.shutdown()
    print()
    if failures:
        print(f"FAILED: {len(failures)}: {', '.join(failures)}")
        return 1
    print("all manager checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
