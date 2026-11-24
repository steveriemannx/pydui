"""The list control's data model, header, and sort comparator.

ListCtrl is the largest single API in dui and the one with the most sub-objects, so
there is more to go wrong here than anywhere else: the row structs have to survive a
round trip through storage, the column id has to stay distinct from the column index,
and the comparator -- the one callback dui calls from inside std::sort -- has to contain
a Python exception rather than let it unwind through a sort.

That last one is why the comparator gets its own section at the end, including a
deliberately raising comparator: the failure mode it guards against is undefined
behaviour, which no other test here would notice.

Run with:  PYTHONPATH=python python3 tests/test_listctrl.py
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
        self.set_window_size(800, 600)
        root = dui.VBox(self)
        self.attach_box(root)
        self.root = root


def main():
    dui.startup()
    form = Form()
    if not form.create_wnd("listctrl"):
        print("FAIL: create_wnd")
        return 1

    # Sized, or the view has no room to lay rows out and the display-item queries
    # answer with an empty list for reasons that have nothing to do with the bindings.
    list_ctrl = dui.ListCtrl(form.root, width="760", height="500")
    form.root.add_item(list_ctrl)

    # For the dead-argument check at the end: a control whose API takes another control,
    # so the generated RequireAlive is what is being exercised rather than a hand-written
    # guard. It stays alive here; only the argument it is given dies.
    tree = dui.TreeView(form.root, width="760", height="100")
    form.root.add_item(tree)
    live_root_node = tree.get_root_node()

    # ---- columns ---------------------------------------------------------
    column = dui.ListCtrlColumn("Name", 160)
    check("a column struct keeps its fields",
          (column.text, column.width) == ("Name", 160),
          f"{column.text!r} {column.width}")
    check("the defaults dui documents survive construction",
          (column.sortable, column.resizeable, column.show_checkbox) == (True, True, False),
          f"{column.sortable} {column.resizeable} {column.show_checkbox}")

    header_item = list_ctrl.insert_column(-1, column)
    check("insert_column returns a ListCtrlHeaderItem",
          type(header_item).__name__ == "ListCtrlHeaderItem",
          type(header_item).__name__)
    check("the column count went up", list_ctrl.get_column_count() == 1,
          str(list_ctrl.get_column_count()))

    for title, width in (("Size", 120), ("Modified", 180)):
        list_ctrl.insert_column(-1, dui.ListCtrlColumn(title, width))
    check("three columns", list_ctrl.get_column_count() == 3,
          str(list_ctrl.get_column_count()))

    # The index and the id are different things, and dui uses both spellings throughout.
    # This is the mistake that fails silently -- an out-of-range index just returns
    # InvalidIndex rather than raising -- so it is worth pinning.
    column_id = header_item.get_column_id()
    by_index = list_ctrl.get_column(0)
    by_id = list_ctrl.get_column_by_id(column_id)
    check("get_column and get_column_by_id agree on the same column",
          by_index is not None and by_id is not None
          and by_index.get_column_id() == by_id.get_column_id(),
          f"{by_index} vs {by_id}")
    # An id nothing holds comes back as None rather than as some other column -- which
    # is what makes the id meaningful rather than merely non-zero.
    check("an unknown column id finds nothing",
          list_ctrl.get_column_by_id(1 << 30) is None,
          str(list_ctrl.get_column_by_id(1 << 30)))

    header = list_ctrl.get_header_ctrl()
    check("the header bar is reachable",
          type(header).__name__ == "ListCtrlHeader", type(header).__name__)
    check("the header agrees on the column count", header.get_column_count() == 3,
          str(header.get_column_count()))

    # ---- rows ------------------------------------------------------------
    rows = [("alpha", "10", "today"), ("beta", "200", "yesterday"),
            ("gamma", "30", "tomorrow")]
    check("set_data_item_count works", list_ctrl.set_data_item_count(len(rows)) is True)

    for index, (name, size, modified) in enumerate(rows):
        for col, text in enumerate((name, size, modified)):
            list_ctrl.set_sub_item_text(index, col, text)

    check("a cell reads back", list_ctrl.get_sub_item_text(1, 0) == "beta",
          list_ctrl.get_sub_item_text(1, 0))
    check("another column reads back", list_ctrl.get_sub_item_text(2, 2) == "tomorrow",
          list_ctrl.get_sub_item_text(2, 2))

    # A whole cell, not just its text.
    cell = dui.ListCtrlSubItemData("delta")
    cell.user_data_n = 4242
    cell.user_data_s = "tag"
    cell.sort_group = 3
    check("a cell struct keeps its fields",
          (cell.text, cell.user_data_n, cell.user_data_s, cell.sort_group)
          == ("delta", 4242, "tag", 3),
          f"{cell.text!r} {cell.user_data_n} {cell.user_data_s} {cell.sort_group}")

    # AddDataItem takes a cell, not a row -- dui reads the first column's text to make
    # the row -- and returns the index it landed at.
    added = list_ctrl.add_data_item(dui.ListCtrlSubItemData("epsilon"))
    check("adding a row returns its index",
          isinstance(added, int) and added >= 0, str(added))
    check("the row count went up", list_ctrl.get_data_item_count() == 4,
          str(list_ctrl.get_data_item_count()))
    # Every column, not just the one AddDataItem filled. dui keeps storage per column
    # and SortDataItems refuses -- returns False, without raising -- when the columns
    # disagree on how many rows there are, so a half-filled row would be reported below
    # as a sort that does not work.
    list_ctrl.set_sub_item_text(added, 1, "40")
    list_ctrl.set_sub_item_text(added, 2, "later")

    row_index = 0
    check("set_sub_item_data works",
          list_ctrl.set_sub_item_data(row_index, 0, cell) is True)
    got = dui.ListCtrlSubItemData()
    check("get_sub_item_data reports success",
          list_ctrl.get_sub_item_data(row_index, 0, got) is True)
    check("a whole cell round-trips", got.text == "delta", got.text)
    check("its numeric user data round-trips", got.user_data_n == 4242,
          str(got.user_data_n))
    check("its string user data round-trips", got.user_data_s == "tag", got.user_data_s)
    check("its sort group round-trips", got.sort_group == 3, str(got.sort_group))

    # Row attributes are a struct of their own. The getter reports through an
    # out-parameter rather than returning, so the caller passes the struct it wants
    # filled -- the shape pybind11 can do in place, because a registered class is a
    # reference to the Python object's own instance and not a copy.
    item_data = dui.ListCtrlItemData()
    item_data.user_data = 77
    item_data.item_height = 24
    check("a row struct keeps its fields",
          (item_data.user_data, item_data.item_height) == (77, 24),
          f"{item_data.user_data} {item_data.item_height}")
    check("set_data_item_data works",
          list_ctrl.set_data_item_data(row_index, item_data) is True)

    out = dui.ListCtrlItemData()
    check("get_data_item_data reports success",
          list_ctrl.get_data_item_data(row_index, out) is True)
    check("row attributes round-trip", out.user_data == 77, str(out.user_data))
    check("and its height", out.item_height == 24, str(out.item_height))

    # ---- selection and check state, through the out-parameter path -------
    #
    # These are the vector out-parameters the generator turns into return values.
    list_ctrl.set_selected_data_items([0, 2], True)
    selected = list_ctrl.get_selected_data_items()
    check("selected indices come back as a list", isinstance(selected, list),
          type(selected).__name__)
    check("the selection round-trips", sorted(selected) == [0, 2], str(selected))

    list_ctrl.set_checked_data_items([1], True)
    checked = list_ctrl.get_checked_data_items()
    check("checked indices come back as a list", isinstance(checked, list),
          type(checked).__name__)
    check("the check state round-trips", sorted(checked) == [1], str(checked))

    displayed = list_ctrl.get_display_data_items()
    check("displayed indices come back as a list", isinstance(displayed, list),
          type(displayed).__name__)

    # ---- the views -------------------------------------------------------
    #
    # dui builds only the view the current type calls for, so a report list answers for
    # its report view and None for the other two. That is worth pinning both ways: the
    # None is the control's answer, not a binding that failed to resolve the pointer.
    report_view = list_ctrl.get_report_view()
    check("a report list has a report view",
          type(report_view).__name__ == "ListCtrlReportView", type(report_view).__name__)
    check("and no icon or list view while in report mode",
          list_ctrl.get_icon_view() is None and list_ctrl.get_list_view() is None,
          f"{list_ctrl.get_icon_view()} {list_ctrl.get_list_view()}")

    list_ctrl.set_list_ctrl_type(dui.ListCtrlType.Icon)
    icon_view = list_ctrl.get_icon_view()
    check("switching to icon mode builds the icon view",
          type(icon_view).__name__ == "ListCtrlIconView", type(icon_view).__name__)
    list_ctrl.set_list_ctrl_type(dui.ListCtrlType.Report)
    check("and switching back leaves the report view in place",
          list_ctrl.get_report_view() is not None)

    # A method whose parameters are std::vector<size_t>* -- pointers to containers, not
    # to dui objects. It is the case that broke: the generated liveness check used to
    # fire on any pointer, so this refused every call with a DeadObjectError naming an
    # object that had never been destroyed.
    shown = report_view.get_max_data_items_to_show(0, 200, [0], [0])
    check("a method taking container pointers is callable",
          isinstance(shown, int), f"{type(shown).__name__} {shown}")
    check("and with empty lists", report_view.get_max_data_items_to_show(0, 200, [], [])
          == shown, str(report_view.get_max_data_items_to_show(0, 200, [], [])))

    # ---- sorting, including the comparator -------------------------------
    #
    # dui's own comparison first: with no comparator installed, SortDataItems uses the
    # built-in one, so this has to work on its own.
    check("sorting with dui's own comparison works",
          list_ctrl.sort_data_items(0, True) is True)

    seen = []

    def descending(a, b, param):
        """Sort by the raw text, backwards, and record what the comparator was told."""
        seen.append((a.text, b.text, param.column_index))
        return a.text > b.text

    list_ctrl.set_sort_compare_function(descending)
    check("a sort with a Python comparator works",
          list_ctrl.sort_data_items(0, True, dui.ListCtrlSubItemSortFlag.Default) is True)
    check("the comparator was actually called", len(seen) > 0, f"{len(seen)} calls")
    if seen:
        check("it was passed row structs", isinstance(seen[0][0], str), repr(seen[0][0]))
        check("it was told which column", seen[0][2] == 0, str(seen[0][2]))

    # By id, which is the spelling that survives a column being moved.
    check("sorting by column id works",
          list_ctrl.sort_data_items_by_id(column_id, True) is True)

    # Ascending again, so the order is observable rather than merely not crashing.
    list_ctrl.set_sort_compare_function(None)
    list_ctrl.sort_data_items(0, True)
    ascending = [list_ctrl.get_sub_item_text(i, 0)
                 for i in range(list_ctrl.get_data_item_count())]
    # Actually ascending, not merely non-empty: the order before this was descending by
    # the same key, so a fallback that did nothing would still return a full list.
    check("clearing the comparator falls back to dui's ascending order",
          ascending == sorted(ascending) and len(ascending) > 1, str(ascending))

    # The firewall. A comparator that raises is the case that would unwind through
    # std::sort, which is undefined behaviour -- so the requirement is that the sort
    # completes and the exception is reported rather than escaping. The test passes if
    # this call returns at all.
    def raising(a, b, param):
        raise ValueError("comparator failure under test")

    list_ctrl.set_sort_compare_function(raising)
    try:
        list_ctrl.sort_data_items(0, True)
        check("a raising comparator does not escape the sort", True)
    except Exception as error:  # noqa: BLE001
        check("a raising comparator does not escape the sort", False,
              f"{type(error).__name__}: {error}")

    # A single raise, not one per comparison: the report is emitted once and the rest
    # are dropped, which is what keeps a bad comparator from printing on every compare.
    check("the list is still usable afterwards",
          list_ctrl.get_data_item_count() > 0, str(list_ctrl.get_data_item_count()))

    # The callable lives in the registry, not inside the std::function dui stores --
    # which is the difference between a py::object destroyed while the GIL is held and
    # one destroyed inside the message loop without it. Checking the count is how that
    # stays true: a comparator captured directly would not appear here at all, and one
    # that leaked on replacement would only ever grow.
    # Cleared first, or the baseline is taken with the raising comparator above still
    # installed and the count below measures a replacement rather than an install.
    list_ctrl.set_sort_compare_function(None)
    registry = dui._native._registry
    before = registry.callback_count
    list_ctrl.set_sort_compare_function(lambda a, b, param: a.text < b.text)
    check("installing a comparator registers it", registry.callback_count == before + 1,
          f"{before} -> {registry.callback_count}")
    list_ctrl.set_sort_compare_function(lambda a, b, param: a.text > b.text)
    check("replacing one does not accumulate",
          registry.callback_count == before + 1, str(registry.callback_count))

    list_ctrl.set_sort_compare_function(None)
    check("clearing it releases the callable", registry.callback_count == before,
          f"{registry.callback_count} vs {before}")

    # ---- teardown with a comparator installed ----------------------------
    #
    # The path this exists for: dui destroys the list -- and so the std::function holding
    # the comparator -- while the window is being torn down, which happens inside the
    # message loop, where run() has released the GIL. A comparator that captured the
    # Python callable directly would decref it there, with no interpreter lock held.
    #
    # There is no assertion to make; the test is that this returns at all, and that the
    # process does not corrupt itself afterwards. Which is why it runs last.
    held = []

    class Closer(dui.WindowImplBase):
        def on_init_window(self):
            self.set_window_size(400, 300)
            root = dui.VBox(self)
            self.attach_box(root)
            inner = dui.ListCtrl(root, width="380", height="240")
            root.add_item(inner)
            inner.insert_column(-1, dui.ListCtrlColumn("A", 100))
            inner.set_data_item_count(2)
            inner.set_sub_item_text(0, 0, "b")
            inner.set_sub_item_text(1, 0, "a")
            inner.set_sort_compare_function(lambda a, b, param: a.text < b.text)
            inner.sort_data_items(0, True)
            # Kept past the window's death on purpose -- see below. It has to be in the
            # window's tree: dui destroys what it owns, and a control created and never
            # attached is simply leaked, which would leave it looking alive.
            tv = dui.TreeView(root, width="380", height="60")
            root.add_item(tv)
            node = dui.TreeNode(self, text="doomed")
            tv.get_root_node().add_child_node(node)
            held.append(node)

    closer = Closer()
    if closer.create_wnd("teardown"):
        closer.show_window()

        def drive():
            # Closed from a background thread, so the teardown happens while the loop is
            # pumping and the GIL is released -- which is the whole point.
            time.sleep(0.4)
            dui.post_to_ui(closer.close)
            # Then keep pumping. Closing posts a quit message, but the message that
            # actually deletes the window is processed afterwards -- so ending the loop
            # on the close would return before anything was destroyed, and there would be
            # no dead control to test with. This is smoke.py's sequencing.
            time.sleep(0.6)
            dui.post_to_ui(dui.quit)

        threading.Thread(target=drive, daemon=True).start()
        dui.run()
        check("a list with a comparator survives its window being torn down", True)

        # The other half of the RequireAlive rule. Narrowing it to dui objects -- so a
        # std::vector<size_t>* is no longer refused -- must not have stopped it refusing
        # a control that really is gone. The node above died with its window inside the
        # message loop; live_root_node is still alive to be handed it.
        try:
            live_root_node.add_child_node(held[0])
        except dui.DeadObjectError:
            check("a destroyed control is still refused as an argument", True)
        except Exception as error:  # noqa: BLE001
            check("a destroyed control is still refused as an argument", False,
                  f"{type(error).__name__}: {error}")
        else:
            check("a destroyed control is still refused as an argument", False,
                  "no error raised")
    else:
        check("a list with a comparator survives its window being torn down", False,
              "create_wnd failed")

    print()
    if failures:
        print(f"FAILED: {len(failures)}")
        for line in failures:
            print(f"  {line}")
        return 1
    print("all list control checks passed")
    return 0


if __name__ == "__main__":
    code = main()
    dui.shutdown()
    sys.exit(code)
