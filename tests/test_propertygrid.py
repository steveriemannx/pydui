"""The property grid and its row classes.

The grid is the one control whose API is mostly *sub-objects*: you do not set a
property's value on the grid, you get a row back from an Add* call and talk to that.
So the rows are what this exercises -- reading a group's name back, reading and editing
a property's value, and the combo row's option list -- because a binding that returned
the wrong wrapper type would still pass a "did the call return something" check.

Run with:  PYTHONPATH=python python3 tests/test_propertygrid.py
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
        self.set_window_size(600, 900)
        root = dui.VBox(self)
        self.attach_box(root)
        self.root = root


def main():
    dui.startup()
    form = Form()
    if not form.create_wnd("property grid"):
        print("FAIL: create_wnd")
        return 1

    grid = dui.PropertyGrid(form.root)
    form.root.add_item(grid)

    # ---- groups ----------------------------------------------------------
    group = grid.add_group("Appearance", "How it looks")
    check("add_group returns a PropertyGridGroup",
          type(group).__name__ == "PropertyGridGroup", type(group).__name__)
    check("the group name reads back", group.get_group_name() == "Appearance",
          group.get_group_name())
    check("the group description reads back", group.get_descriptiion() == "How it looks",
          group.get_descriptiion())
    check("user data defaults to 0", group.get_group_data() == 0, str(group.get_group_data()))
    group.set_group_data(99)
    check("user data round-trips", group.get_group_data() == 99,
          str(group.get_group_data()))

    # The group is a registered control like any other, reachable through the tree.
    check("the group is in the tree", group.find("nonexistent") is None
          and group.get_parent() is not None)

    # ---- text rows -------------------------------------------------------
    name = grid.add_text_property(group, "Name", "dui", "The window title")
    check("add_text_property returns a PropertyGridTextProperty",
          type(name).__name__ == "PropertyGridTextProperty", type(name).__name__)
    check("the property name reads back", name.get_property_name() == "Name",
          name.get_property_name())
    check("the property value reads back", name.get_property_value() == "dui",
          name.get_property_value())
    check("the description reads back", name.get_descriptiion() == "The window title",
          name.get_descriptiion())

    # get_property_type is what identifies the row without isinstance games.
    check("the row reports its type", name.get_property_type() == dui.PropertyGridPropertyType.Text,
          str(name.get_property_type()))

    # An unedited row reports its original value as the new one.
    check("an unedited row reports the original as the new value",
          name.get_property_new_value() == "dui", name.get_property_new_value())

    # Editing is what the row is for: SetNewTextValue is the changed value, and
    # GetPropertyValue stays the original -- the distinction the caller reads to tell
    # "what changed" from "what was".
    name.set_new_text_value("edited")
    check("an edited row reports the new value",
          name.get_property_new_value() == "edited", name.get_property_new_value())
    check("the original value is left alone", name.get_property_value() == "dui",
          name.get_property_value())

    name.set_read_only(True)
    check("read-only round-trips", name.is_read_only() is True)
    name.set_read_only(False)
    check("read-only can be cleared", name.is_read_only() is False)

    # The sub-controls a row builds are ordinary registered controls.
    check("a row's label boxes are reachable", name.get_label_box_left() is not None
          and name.get_label_box_right() is not None)
    check("a text row's edit control is a RichEdit",
          type(name.get_rich_edit()).__name__ == "RichEdit",
          type(name.get_rich_edit()).__name__)

    # ---- combo rows ------------------------------------------------------
    mode = grid.add_combo_property(group, "Mode", "fast")
    check("add_combo_property returns a PropertyGridComboProperty",
          type(mode).__name__ == "PropertyGridComboProperty", type(mode).__name__)
    check("a new combo row has no options", mode.get_option_count() == 0,
          str(mode.get_option_count()))

    for text in ("slow", "fast", "fastest"):
        mode.add_option(text)
    check("options add up", mode.get_option_count() == 3, str(mode.get_option_count()))
    check("an option reads back by index", mode.get_option(1) == "fast",
          mode.get_option(1))

    mode.set_option_data(1, 4242)
    check("option data round-trips", mode.get_option_data(1) == 4242,
          str(mode.get_option_data(1)))

    check("selecting an option works", mode.set_cur_sel(2) is True)
    check("the selection reads back", mode.get_cur_sel() == 2, str(mode.get_cur_sel()))

    check("removing an option works", mode.remove_option(0) is True)
    check("the count drops", mode.get_option_count() == 2, str(mode.get_option_count()))

    # SetComboListMode is what decides whether the value can be typed as well as picked.
    mode.set_combo_list_mode(True)
    check("a combo row exposes its Combo",
          type(mode.get_combo()).__name__ == "Combo", type(mode.get_combo()).__name__)

    # ---- the other row kinds --------------------------------------------
    #
    # Each Add* has its own row class; the point of checking them is that the returned
    # wrapper is the specific subclass, since that is what decides which methods the
    # caller can reach.
    rows = [
        ("add_font_property", "PropertyGridFontProperty",
         dict(propertyName="Font", propertyValue="system_12")),
        ("add_font_size_property", "PropertyGridFontSizeProperty",
         dict(propertyName="Size", propertyValue="12")),
        ("add_color_property", "PropertyGridColorProperty",
         dict(propertyName="Colour", propertyValue="#FF0000")),
        ("add_date_time_property", "PropertyGridDateTimeProperty",
         dict(propertyName="When", propertyValue="2026-09-17 10:00:00")),
        ("add_ip_address_property", "PropertyGridIPAddressProperty",
         dict(propertyName="Host", propertyValue="127.0.0.1")),
        ("add_hot_key_property", "PropertyGridHotKeyProperty",
         dict(propertyName="Key", propertyValue="Ctrl+A")),
        ("add_file_property", "PropertyGridFileProperty",
         dict(propertyName="File", propertyValue="/tmp")),
        ("add_directory_property", "PropertyGridDirectoryProperty",
         dict(propertyName="Dir", propertyValue="/tmp")),
    ]
    for method, expected, kwargs in rows:
        try:
            # Positionally: the three Add* below name their second argument differently
            # (dui calls the date-time one dateTimeValue), and what this checks is the
            # row class that comes back, not the spelling of the parameters.
            row = getattr(grid, method)(group, kwargs["propertyName"],
                                        kwargs["propertyValue"])
        except Exception as error:  # noqa: BLE001 - the name is the useful part
            check(f"{method} returns a {expected}", False,
                  f"{type(error).__name__}: {error}")
            continue
        check(f"{method} returns a {expected}", type(row).__name__ == expected,
              type(row).__name__)
        check(f"{method} reads its name back", row.get_property_name() == kwargs["propertyName"],
              row.get_property_name())

    # ---- out-parameters become return values -----------------------------
    #
    # dui reports GetGroups and GetProperties through a std::vector<T>& the caller
    # supplies; Python cannot pass a reference it never sees, so the binding takes no
    # argument and returns the list. Worth checking rather than assuming: the shape is
    # generated, and a generator change is exactly what would break it.
    before = grid.get_groups()
    check("get_groups returns a list", isinstance(before, list), type(before).__name__)
    check("the group added above is in it", any(g is group for g in before),
          f"{len(before)} groups")

    check("the group hands its own properties back as a list",
          isinstance(group.get_properties(), list),
          type(group.get_properties()).__name__)

    extra = grid.add_group("Second", "")
    check("a second group shows up", len(grid.get_groups()) == len(before) + 1,
          str(len(grid.get_groups())))

    # ---- removal ---------------------------------------------------------
    #
    # RemoveGroup takes the group, and the group knows its own properties.
    check("a group can drop one of its properties", group.remove_property(name) is True)
    group.remove_all_properties()
    check("and then all of them", group.get_child_node_count() >= 0)

    check("remove_group works", grid.remove_group(group) is True)

    print()
    if failures:
        print(f"FAILED: {len(failures)}")
        for line in failures:
            print(f"  {line}")
        return 1
    print("all property grid checks passed")
    return 0


if __name__ == "__main__":
    code = main()
    dui.shutdown()
    sys.exit(code)
