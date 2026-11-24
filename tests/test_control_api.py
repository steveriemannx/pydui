"""The per-class APIs the generator binds.

Distinct from test_conformance.py, which checks that every class is *registered*.
This one checks that the methods doing the work are callable and that their results
read back -- a binding that exists but takes the wrong arguments still fails here.

Run with:  PYTHONPATH=python python3 tests/test_control_api.py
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
        # Tall enough that every control below gets a real rect. A VBox that runs out
        # of room leaves the later children at (0,0,0,0), and a list with no size has
        # no scrollbar to report on.
        self.set_window_size(600, 1500)
        root = dui.VBox(self)
        self.attach_box(root)
        self.root = root


def main():
    dui.startup()
    form = Form()
    if not form.create_wnd("control api"):
        print("FAIL: create_wnd")
        return 1
    root = form.root

    # ---- Slider, via the Progress base it inherits from ------------------
    slider = dui.Slider(root, width="200")
    slider.set_min_value(0)
    slider.set_max_value(100)
    slider.set_value(37)
    check("slider value round-trips", slider.get_value() == 37, str(slider.get_value()))
    check("slider bounds read back",
          (slider.get_min_value(), slider.get_max_value()) == (0, 100))
    slider.set_change_step(5)
    check("slider change step", slider.get_change_step() == 5)

    # ---- Progress --------------------------------------------------------
    progress = dui.Progress(root)
    progress.set_value(65)
    check("progress value", progress.get_value() == 65)
    progress.set_horizontal(True)
    check("progress horizontal", progress.is_horizontal() is True)

    # ---- Combo -----------------------------------------------------------
    combo = dui.Combo(root)
    for text in ("alpha", "beta", "gamma"):
        combo.add_text_item(text)
    check("combo count", combo.get_count() == 3, str(combo.get_count()))
    check("combo item text", combo.get_item_text(1) == "beta", combo.get_item_text(1))
    combo.set_cur_sel(2)
    check("combo selection", combo.get_cur_sel() == 2, str(combo.get_cur_sel()))

    # ---- TreeView and TreeNode ------------------------------------------
    tree = dui.TreeView(root)
    tree_node = tree.get_root_node()
    check("root node returned", tree_node is not None)
    check("root node is a TreeNode", type(tree_node).__name__ == "TreeNode")

    # Order matters, and dui enforces it: a node must already belong to a TreeView
    # before it can take children, so each node is attached first. AddChildNode
    # reports failure through its return value rather than raising, so every call
    # here is checked -- an unchecked one would silently leave the tree empty.
    for index in range(3):
        node = dui.TreeNode(root, text=f"node {index + 1}")
        check(f"attach node {index + 1}", tree_node.add_child_node(node) is True)
        check(f"attach leaf under node {index + 1}",
              node.add_child_node(dui.TreeNode(root, text="leaf")) is True)

    check("tree child count", tree_node.get_child_node_count() == 3,
          str(tree_node.get_child_node_count()))
    first = tree_node.get_child_node(0)
    check("tree child returned", first is not None)
    check("tree grandchild count", first.get_child_node_count() == 1,
          str(first.get_child_node_count()) if first else "no node")
    check("node text", first.get_text() == "node 1", first.get_text())
    check("adding to an unattached node is refused",
          dui.TreeNode(root, text="orphan").add_child_node(
              dui.TreeNode(root, text="x")) is False)

    first.set_expand(True)
    check("node expanded", first.is_expand() is True)
    check("node depth", first.get_depth() == 1, str(first.get_depth()))

    # ---- a list long enough to scroll ------------------------------------
    #
    # The C++ example fills its list with 30 items. Note that none of this can be
    # checked yet: a control has no scrollbar until the window has been laid out, so
    # the checks live in the driver below rather than here. Checking early reads as a
    # broken list when it is only an unlaid-out one.
    scrollable = dui.VListBox(root, class_="list", width="200", height="100")
    for index in range(30):
        scrollable.add_item(dui.ListBoxItem(root, height="20",
                                            text=f"item {index}"))
    scrollable.set_scroll_pos_y(0)
    # A control is created against a window but is not in its tree until it is added;
    # an unattached one never gets laid out and so has no scrollbar to report.
    root.add_item(scrollable)

    short = dui.VListBox(root, class_="list", width="200", height="100")
    short.add_item(dui.ListBoxItem(root, height="20", text="only one"))
    root.add_item(short)

    # ---- the value types, through a real setter --------------------------
    slider.set_thumb_size(dui.UiSize(16, 16), False)
    check("UiSize accepted by a setter",
          (slider.get_thumb_size().cx, slider.get_thumb_size().cy) == (16, 16))

    # ---- attribute and method agree --------------------------------------
    driven = dui.Progress(root)
    driven.set_value(20)
    check("set_value and the attribute agree", driven.get_value() == 20)

    # ---- checks that need the window laid out ----------------------------
    #
    # Show it, let the loop run, then look. Driving this from a thread and quitting
    # afterwards is the same shape the smoke test uses.
    form.post_quit_msg_when_closed(False)
    form.show_window()

    def checks():
        """Runs on the UI thread, posted from the driver below.

        Every one of these touches a control, and dui refuses that from any thread but
        the UI one -- so the sleeps happen on a background thread and the work is
        posted back here.
        """
        check("long list has a vertical scrollbar",
              scrollable.is_v_scroll_bar_valid() is True)
        check("list starts at the top", scrollable.get_scroll_offset().cy == 0,
              str(scrollable.get_scroll_offset()))
        scrollable.set_scroll_pos_y(60)
        check("list scrolls", scrollable.get_scroll_offset().cy == 60,
              str(scrollable.get_scroll_offset()))
        check("short list has no scrollbar",
              short.is_v_scroll_bar_valid() is False)

    # ---- timers -----------------------------------------------------------
    #
    # Three things about set_timer are worth pinning down, and none can be checked
    # synchronously: it fires repeatedly, it can be stopped, and it stops by itself
    # when the object it was created against is destroyed.
    ticks = {"repeating": 0, "once": 0, "owned": 0}
    owner = dui.Label(root, text="timer owner")
    root.add_item(owner)
    timer_state = {}

    def start_timers():
        timer_state["repeating_id"] = dui.set_timer(
            lambda: ticks.__setitem__("repeating", ticks["repeating"] + 1), 100)
        dui.set_timer(lambda: ticks.__setitem__("once", ticks["once"] + 1),
                      100, repeat=1)
        dui.set_timer(lambda: ticks.__setitem__("owned", ticks["owned"] + 1),
                      100, owner=owner)

    def stop_repeating():
        timer_state["at_stop"] = ticks["repeating"]
        dui.kill_timer(timer_state["repeating_id"])

    def check_timers():
        check("repeating timer fired", ticks["repeating"] > 1,
              f"{ticks['repeating']} times")
        check("repeating timer stopped", ticks["repeating"] == timer_state["at_stop"],
              f"{timer_state['at_stop']} -> {ticks['repeating']}")
        check("one-shot timer fired exactly once", ticks["once"] == 1,
              f"{ticks['once']} times")
        check("owned timer fired", ticks["owned"] > 1, f"{ticks['owned']} times")

        # Destroying the owner is what makes dui cancel the timer by itself: the weak
        # flag it holds expires. Without that, a periodic callback would keep running
        # against a control that no longer exists.
        destroyed_at = ticks["owned"]
        root.remove_item(owner)
        timer_state["destroyed_at"] = destroyed_at

    def check_owner_cancelled():
        check("timer died with its owner",
              ticks["owned"] == timer_state["destroyed_at"],
              f"{timer_state['destroyed_at']} -> {ticks['owned']}")

    def driver():
        time.sleep(0.8)
        dui.post_to_ui(checks)
        dui.post_to_ui(start_timers)
        time.sleep(0.6)
        dui.post_to_ui(stop_repeating)
        time.sleep(0.4)
        dui.post_to_ui(check_timers)
        time.sleep(0.6)
        dui.post_to_ui(check_owner_cancelled)
        time.sleep(0.2)
        dui.post_to_ui(dui.quit)

    threading.Thread(target=driver, daemon=True).start()
    dui.run()

    dui.shutdown()
    print()

    if failures:
        print(f"FAILED: {len(failures)}: {', '.join(failures)}")
        return 1
    print("all control API checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
