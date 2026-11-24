"""dui's controls showcase, built from Python.

Mirrors the layout of dui's own C++ example (examples/controls_code/ControlForm.cpp)
so the two can be put side by side: the same controls, the same theme classes, the same
attribute values. Where the C++ writes ui::Create<T>(window, {{"attr", "value"}}), this
writes dui.T(..., attr="value") -- the attribute vocabulary is identical, which is the
whole point of code mode mapping onto Python keyword arguments.

    PYTHONPATH=python python3 examples/controls.py
"""

import dui

import webbrowser
from pathlib import Path

WINDOW_WIDTH = 1000
WINDOW_HEIGHT = 760


class ControlsForm(dui.WindowImplBase):
    def on_init_window(self):
        # Centring happens inside CreateWnd, before this runs, so it uses whatever size
        # the window had then -- and the window would end up off-centre once resized.
        # Centring again after the resize puts it where it belongs.
        self.set_window_size(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.center_window()
        self._status = "no event yet"

        root = dui.VBox(self, bkcolor="bk_wnd_darkcolor")
        root.add_item(self._caption_bar())

        body = dui.VBox(self, padding="10,10,10,10")
        body.add_item(self._status_line())
        body.add_item(self._top_row())
        body.add_item(dui.Control(self, class_="splitline_hor_level1"))
        body.add_item(self._middle_row())
        body.add_item(dui.Control(self, class_="splitline_hor_level1",
                                  margin="0,8,0,4"))
        body.add_item(self._editors())

        root.add_item(body)
        self.attach_box(root)

    # ---- window chrome ---------------------------------------------------

    def _caption_bar(self):
        bar = dui.HBox(self, name="window_caption_bar", width="stretch",
                       height="36", bkcolor="bk_wnd_lightcolor")

        bar.add_item(dui.Control(self, width="18", height="18", valign="center",
                                 margin="8", bkimage="public/caption/logo.svg"))
        bar.add_item(dui.Label(self, name="window_caption_title", text="Controls",
                               valign="center", margin="8", mouse_enabled="false"))
        bar.add_item(dui.Control(self, width="stretch", mouse_enabled="false"))

        # These names are what WindowImplBase looks for; it wires the behaviour up
        # itself, once the control tree exists.
        self._settings = dui.Button(self, class_="btn_wnd_settings_11", height="32",
                                    width="40", name="settings", margin="0,2,0,2",
                                    tooltip_text="Settings")
        self._settings.attach_click(self.on_settings)
        bar.add_item(self._settings)

        bar.add_item(dui.Button(self, class_="btn_wnd_min_11", height="32", width="40",
                                name="minbtn", margin="0,2,0,2",
                                tooltip_text="Minimize"))

        bar.add_item(dui.Button(self, class_="btn_wnd_close_11", height="stretch",
                                width="40", name="closebtn", margin="0,0,8,2",
                                tooltip_text="Close"))
        return bar

    def _status_line(self):
        """Not in the C++ version: it names whichever event just fired, which is the
        quickest way to see that a binding is actually reaching Python."""
        self._status_label = dui.Label(self, name="status", text=self._status,
                                       height="24", text_align="vcenter")
        return self._status_label

    # ---- rows ------------------------------------------------------------

    def _top_row(self):
        row = dui.HBox(self, height="170", padding="0,0,0,10")

        # Column 1: the three global button styles, then two dialog launchers.
        column = dui.VBox(self, width="120")
        for text, cls in (("blue", "btn_global_blue_80x30"),
                          ("white", "btn_global_white_80x30"),
                          ("red", "btn_global_red_80x30")):
            button = dui.Button(self, class_=cls, text=text,
                                tooltip_text="ui::Buttons")
            button.attach_click(self._report(f"button '{text}'"))
            column.add_item(button)

        for name, text, top in (("test_btn", "Control Test", "0"),
                                ("animation_btn", "Animation Test", "2")):
            column.add_item(dui.Button(self, class_="btn_global_color_gray",
                                       text=text, name=name, width="80",
                                       height="30", border_round="3,3",
                                       margin=f"0,{top},0,0"))
        row.add_item(column)

        # Column 2: check boxes, then the dialog buttons.
        column = dui.VBox(self, width="120")
        column.add_item(dui.CheckBox(self, class_="checkbox_1", font="system_14",
                                     text="CheckBox 1", margin="0,3,0,3",
                                     selected="true", tooltip_text="ui::Checkbox"))
        column.add_item(dui.CheckBox(self, class_="checkbox_1", text="CheckBox 2",
                                     margin="0,3,0,3"))
        column.add_item(dui.CheckBox(self, class_="checkbox_2", text="CheckBox 3",
                                     margin="0,3,0,3"))
        column.add_item(dui.Button(self, class_="btn_global_color_gray",
                                   name="domodal2", text="Modal Dialog", width="110",
                                   height="30", border_round="3,3",
                                   margin="0,12,0,0"))
        column.add_item(dui.Button(self, class_="btn_global_color_gray",
                                   name="show_color_picker",
                                   text="Color Picker (Modal Dialog)", width="110",
                                   height="30", border_round="3,3",
                                   margin="0,3,0,0"))
        row.add_item(column)

        # Column 3: the radio group, then the two toggle styles.
        column = dui.VBox(self, width="160", margin="20,0,0,0")
        for index in range(1, 4):
            option = dui.Option(self, class_="option_1", group="option_group",
                                text=f"Radio {index}", margin="0,3,0,3",
                                selected="true" if index == 1 else "false",
                                tooltip_text="ui::Option")
            option.attach_click(self._report(f"radio {index}"))
            column.add_item(option)
        column.add_item(self._toggle("Tray Icon", "checkbox_tray_icon",
                                     "checkbox_toggle_1"))
        column.add_item(self._toggle("Switch Example", None, "checkbox_toggle_2"))
        row.add_item(column)

        # Columns 4 and 5: the list and the tree, side by side. In the C++ they are
        # separate children of this HBox, which is what makes them read as one column
        # each; stacking them in a single VBox gives the wrong shape.
        row.add_item(self._list_box())
        row.add_item(self._tree_view())
        return row

    def _toggle(self, text, name, style):
        line = dui.HBox(self, height="36")
        line.add_item(dui.Label(self, text=text, height="36", valign="center"))
        toggle = dui.CheckBox(self, class_=style, selected="false",
                              margin="4,3,0,3", **({"name": name} if name else {}))
        toggle.attach_click(self._report(f"{text.lower()} toggled"))
        line.add_item(toggle)
        return line

    def _list_box(self):
        # No explicit size: it is a column of the top-row HBox and takes the row's
        # height, exactly as in the C++ version.
        box = dui.VListBox(self, class_="list", name="list", padding="5,3,5,3",
                           tooltip_text="ui::VListBox")
        # 30 items, so the list is genuinely longer than its box and the scrollbar has
        # something to do -- the C++ version fills it the same way, dynamically.
        for index in range(30):
            item = dui.ListBoxItem(self, class_="listitem")
            item.set_text(f"ui::VListBox::ListBoxItem {index}")
            item.set_fixed_height(dui.UiFixedInt(20), True, True)
            box.add_item(item)
        # Adding items leaves the list scrolled to the last one; the C++ version opens
        # at the top, so put it back.
        box.set_scroll_pos_y(0)
        box.attach_event("select", self._report("list selection changed"))
        return box

    def _tree_view(self):
        tree = dui.TreeView(self, class_="list", name="tree", padding="5,3,5,3",
                            margin="8,0,0,0", indent="20", tooltip_text="ui::TreeView")

        def node(text):
            return dui.TreeNode(self, class_="listitem", height="20", text=text)

        # Attached depth-first: dui refuses to add a child to a node that is not
        # already in a tree, so each parent goes in before its children do.
        root_node = tree.get_root_node()
        root_node.add_child_node(node("ui::TreeView Parent Node 0"))

        parent1 = node("ui::TreeView Parent Node 1")
        root_node.add_child_node(parent1)
        parent1.add_child_node(node("ui::TreeView::TreeNode 1-1"))
        parent1.add_child_node(node("ui::TreeView::TreeNode 1-2"))

        # The C++ version nests two levels under 1-3; the depth is the point of it.
        node13 = node("ui::TreeView::TreeNode 1-3")
        parent1.add_child_node(node13)
        node13.add_child_node(node("ui::TreeView::TreeNode 1-3-1"))
        node132 = node("ui::TreeView::TreeNode 1-3-2")
        node13.add_child_node(node132)
        node132.add_child_node(node("ui::TreeView::TreeNode 1-3-2-1"))

        parent2 = node("ui::TreeView Parent Node 2")
        root_node.add_child_node(parent2)
        for child in range(1, 4):
            parent2.add_child_node(node(f"ui::TreeView::TreeNode 2-{child}"))

        for each in (parent1, parent2):
            each.set_expand(True)

        # Then insert three more into one of them, from Python, after the fact --
        # the C++ version does this in OnInitWindow. AddChildNodeAt takes an index,
        # which is the only way to get a node in at the top.
        target = root_node.find_child_node_by_text("ui::TreeView Parent Node 2", True)
        if target is not None:
            at_top = dui.TreeNode(self, class_="tree_node")
            at_top.set_text("Dynamic Node 0(top)")
            target.add_child_node_at(at_top, 0)

            at_end = dui.TreeNode(self, class_="tree_node")
            at_end.set_text("Dynamic Node 1(end)")
            target.add_child_node(at_end)

            in_middle = dui.TreeNode(self, class_="tree_node")
            in_middle.set_text("Dynamic Node 2(at index 2)")
            target.add_child_node_at(in_middle, 2)
            target.set_expand(True)

        tree.attach_event("select", self._report("tree selection changed"))
        return tree

    def _middle_row(self):
        row = dui.HBox(self, height="220")

        # Column 1: combo, filter combo, single-line edit, check combo.
        column = dui.VBox(self, width="300", margin="0,0,10,0")
        combo = dui.Combo(self, class_="combo", name="combo",
                          combo_type="drop_list", dropbox_size="0,150", height="30",
                          margin="0,12,0,0", tooltip_text="ui::Combo",
                          shadow_type="system_small_round")
        for index in range(1, 4):
            combo.add_text_item(f"Combo item {index}")
        combo.attach_event("select", self._report("combo selection changed"))
        column.add_item(combo)

        filter_combo = dui.FilterCombo(self, class_="filter_combo",
                                       name="filter_combo", dropbox_size="0,150",
                                       height="30", margin="0,12,0,0",
                                       tooltip_text="ui::FilterCombo",
                                       shadow_type="system_small_round")
        for index in range(1, 3):
            filter_combo.add_text_item(f"Filter item {index}")
        column.add_item(filter_combo)

        column.add_item(dui.RichEdit(
            self, class_="simple prompt simple_border_bottom", height="30",
            margin="0,3", font="system_14", text_align="vcenter",
            text_padding="8,4,8,4", default_context_menu="true",
            prompt_text="ui::RichEdit: single line text"))

        check_combo = dui.CheckCombo(self, class_="check_combo", name="check_combo",
                                     height="30", margin="0,3",
                                     tooltip_text="ui::CheckCombo",
                                     shadow_type="system_small_round")
        for index in range(1, 3):
            check_combo.add_text_item(f"Check item {index}")
        column.add_item(check_combo)

        column.add_item(dui.Button(self, class_="btn_global_color_gray",
                                   text="Fullscreen RichEdit",
                                   name="rich_edit_fullscreen_btn", width="160",
                                   height="30", border_round="3,3",
                                   margin="0,2,0,0"))
        row.add_item(column)

        # Column 2: an animated loading icon beside a progress bar, then the same
        # beside a slider.
        column = dui.VBox(self, width="200")
        loading = dui.HBox(self, margin="0,10", height="32")
        loading.add_item(dui.Control(
            self, width="20", height="20", valign="center",
            bkimage="file='public/animation/loading3.json'"))
        self._progress = dui.Progress(self, class_="progress_horizontal_blue",
                                      name="progress", value="0", margin="10",
                                      tooltip_text="ui::Progress")
        loading.add_item(self._progress)
        column.add_item(loading)

        volume = dui.HBox(self, margin="0,0,0,10", height="32")
        volume.add_item(dui.Control(
            self, width="24", height="24", valign="center",
            bkimage="file='set_speaker.svg' width='20' height='20' "
                    "valign='center' halign='center'"))
        volume.add_item(dui.Slider(self, class_="slider_horizontal_green",
                                   value="70", margin="10",
                                   tooltip_text="ui::Slider"))
        column.add_item(volume)
        row.add_item(column)

        # Column 3: the circular progress, with the indicator arrow and a gradient.
        circle_column = dui.VBox(self, width="90", margin="10,0")
        self._circle = dui.CircleProgress(
            self, name="circleprogress", circular="true", height="80", width="80",
            circle_width="12", bgcolor="gray", fgcolor="green",
            gradient_color="red", clockwise="true", min="0", max="100",
            value="75", margin="10", text_padding="10,32,10,10",
            normal_text_color="darkcolor",
            indicator="file='public/progress/indicator.svg' width='12' height='12'",
            tooltip_text="ui::CircleProgress")
        circle_column.add_item(self._circle)
        row.add_item(circle_column)

        # Column 4: date and time fields, IP address, spin edit.
        #
        # edit_format picks how the value is edited: "date_calendar" drops down a month
        # calendar when clicked, the "_up_down" ones put a spinner on the right. The
        # C++ example leaves three of these blank; init_local_time() fills them with
        # the current time so the field is never an empty box.
        column = dui.VBox(self, margin="4,8,0,0")
        column.add_item(self._labelled("Date", dui.DateTime(
            self, width="100%", height="24", edit_format="date_calendar",
            text="2022-02-01")))
        column.add_item(self._labelled("", dui.DateTime(
            self, width="120", height="24", edit_format="date_up_down")))

        time_with_date = dui.DateTime(self, width="100%", height="24",
                                      edit_format="date_time_up_down")
        time_with_date.init_local_time()
        column.add_item(self._labelled("Time", time_with_date))

        minute_only = dui.DateTime(self, width="72", height="24",
                                   edit_format="minute_up_down")
        minute_only.init_local_time()
        column.add_item(self._labelled("", minute_only))
        column.add_item(self._labelled("IP Address", dui.IPAddress(
            self, class_="ip_address", ip="192.168.0.1", height="28")))
        column.add_item(self._labelled("", dui.DateTime(
            self, width="120", height="24", edit_format="time_up_down",
            text="12:30:00")))
        column.add_item(self._labelled("RichEdit Spin", dui.RichEdit(
            self, class_="simple simple_border rich_edit_spin", min_number="-64",
            max_number="64", limit_text="3", text="0", height="28")))
        row.add_item(column)

        # Column 5: hot keys, rich text, hyperlinks, lines.
        column = dui.VBox(self, margin="10,0,0,0")
        for name, text in (("set_hot_key", "Set Window HotKey"),
                           ("set_system_hot_key", "Set System HotKey")):
            line = dui.HBox(self, child_margin="10", height="32")
            line.add_item(dui.HotKey(self, class_="hot_key", name=name,
                                     default_text="None", width="120"))
            line.add_item(dui.Button(self, class_="btn_global_color_gray",
                                     name=f"btn_{name}", text=text, width="120",
                                     height="28", border_round="3,3",
                                     text_align="vcenter"))
            column.add_item(line)

        rich = dui.RichText(self, class_="rich_text", name="rich_text_demo",
                            width="300", height="60", row_spacing_mul="1.2")
        # dui's RichText markup, not HTML: <font color=...> rather than <color=...>,
        # and single quotes inside attribute values.
        rich.set_text("<b>RichText</b>: <i>italic</i>, <u>underline</u>, "
                      "<s>strike</s>, <font color='#FF0000'>red</font>, "
                      "<a href='www.example.com'>a link</a>")
        column.add_item(rich)

        links = dui.HBox(self, child_margin="10", height="26")
        for name, text, url in (("hyper_link1", "Baidu Homepage",
                                 "https://www.baidu.com"),
                                ("hyper_link2", "Text Button",
                                 "https://www.example.com")):
            link = dui.HyperLink(self, class_="hyper_link", name=name, text=text,
                                 url=url, tooltip_text="This is a HyperLink control")
            # kEventLinkClick, which only HyperLink declares -- the C++ example binds
            # AttachLinkClick for the same reason.
            link.attach_link_click(self._open_link(url))
            links.add_item(link)
        column.add_item(links)

        column.add_item(self._lines())
        row.add_item(column)
        return row

    def _labelled(self, text, control):
        line = dui.HBox(self, child_margin="4", height="30")
        line.add_item(dui.Label(self, text=text, height="24", width="70",
                                text_align="vcenter"))
        line.add_item(control)
        return line

    def _lines(self):
        """dui's five dash styles, horizontal and then vertical."""
        block = dui.VBox(self, margin="0,8,0,0")

        row = dui.HBox(self, child_margin="10", height="26")
        row.add_item(dui.Label(self, text="Line:", valign="center"))
        for color, dash in (("blue", "solid"), ("red", "dash"), ("green", "dot"),
                            ("black", "dash_dot"), ("orange", "dash_dot_dot")):
            row.add_item(dui.Line(self, vertical="false", line_color=color,
                                  dash_style=dash, line_width="2",
                                  width="60", height="26"))
        block.add_item(row)

        vertical = dui.HBox(self, margin="0,4,0,4", height="40", child_margin="10")
        for color, dash in (("blue", "solid"), ("red", "dash"), ("green", "dot"),
                            ("black", "dash_dot"), ("orange", "dash_dot_dot")):
            vertical.add_item(dui.Line(self, vertical="true", line_color=color,
                                       dash_style=dash, line_width="1",
                                       width="2", height="40"))
        block.add_item(vertical)
        return block

    def _editors(self):
        row = dui.HBox(self, height="240")
        for name, extra in (("edit", {"hscrollbar": "true",
                                      "enable_drop_file": "true",
                                      "drop_file_types": ".txt;.md"}),
                            ("edit2", {"hscrollbar": "true",
                                       "scrollbar_float": "true",
                                       "vscrollbar_class": "vscrollbar2",
                                       "hscrollbar_class": "hscrollbar2",
                                       "enable_drop_file": "false"})):
            edit = dui.RichEdit(
                self, class_="prompt", name=name, bkcolor="white",
                width="stretch", height="stretch", hide_selection="false",
                multiline="true", auto_vscroll="true", vscrollbar="true",
                want_return_msg="true", rich="false", enable_drag_drop="true",
                **extra)
            edit.set_text(self._layout_text())
            row.add_item(edit)
        return row

    # ---- the animated progress, as the C++ timer does --------------------

    def _start_progress_animation(self):
        """Advance the two progress controls once a second.

        dui's C++ example does this from a timer, and now so does this: the window is
        passed as the timer's owner, so dui cancels it when the window dies and there
        is no flag to remember to clear.

        This used to be a chain of post_to_ui calls, before the timer API was bound --
        worth noting because the shape it replaces is what a missing timer forces on
        you.
        """
        self._value = 0
        dui.set_timer(self._advance_progress, 1000, owner=self)

    def _advance_progress(self):
        self._value = (self._value + 1) % 101
        self._progress.set_value(self._value)
        self._circle.set_value(self._value)
        # The percentage in the middle of the ring is just the control's text.
        self._circle.set_text(f"{self._value}%")

    def _layout_text(self):
        """What the two editors display.

        The C++ example loads its window's layout XML there. A code-mode window has no
        layout XML -- the tree is built by the Python above -- so this shows the
        theme's global.xml instead: real markup, always present, and the file that
        defines every class name this window uses.
        """
        try:
            for global_xml in sorted((dui.default_resource_dir() / "themes").glob("*/global.xml")):
                return global_xml.read_text(encoding="utf-8")
        except OSError:
            pass
        return "theme global.xml not found"

    def _open_link(self, url):
        def handler(args):
            self._status_label.set_text(f"opening {url}")
            webbrowser.open(url)
            return True
        return handler

    def on_settings(self, args):
        """Drop down a menu, built in code rather than from an XML template.

        This is dui's pure-code menu path (ShowMenu with an empty template), which is
        the one the code-mode examples use. The C++ controls example reaches for an XML
        template instead because it has a resource tree to put one in.
        """
        # GetPos() is window-relative; a popup window is placed in screen coordinates.
        # The C++ example calls ClientToScreen for the same reason. Without it the menu
        # opens somewhere unrelated -- or entirely off-screen.
        rect = self._settings.get_pos()
        point = dui.UiPoint(rect[0], rect[3])
        self.client_to_screen(point)

        menu = dui.Menu(self, self._settings)
        # Shown before the items are added, as the C++ example does. Adding an item
        # re-lays the menu out and gives it its size; items added beforehand are in the
        # tree but were never measured, and the menu comes up as a 1x1 window.
        menu.show_menu("", point.x, point.y)

        for text in ("Normal item", "Disabled item", None, "Item with submenu"):
            if text is None:
                # A separator is an ordinary control, not an item.
                separator = dui.Control(self, class_="menu_split_line",
                                        width="160", height="1")
                menu.add_menu_control(separator)
                continue
            item = dui.MenuItem(menu, class_="menu_element", text=text)
            item.set_fixed_width(dui.UiFixedInt(180), True, True)
            item.attach_click(self._report(f"menu: {text}"))
            menu.add_menu_item(item)

            if text == "Item with submenu":
                # Everything added after the submenu opens belongs to it.
                for sub in ("Dynamically created", "Second sub item"):
                    sub_item = dui.MenuItem(menu, class_="menu_element", text=sub)
                    sub_item.set_fixed_width(dui.UiFixedInt(200), True, True)
                    sub_item.attach_click(self._report(f"submenu: {sub}"))
                    item.add_sub_menu_item(sub_item)

    # ---- event reporting -------------------------------------------------

    def _report(self, what):
        def handler(args):
            self._status = what
            self._status_label.set_text(what)
            return True
        return handler


def main():
    dui.startup()

    form = ControlsForm()
    if not form.create_wnd("Controls"):
        raise SystemExit("failed to create the window")

    form.post_quit_msg_when_closed(True)
    form.show_window()
    form._start_progress_animation()

    dui.run()
    dui.shutdown()
    print("closed cleanly")


if __name__ == "__main__":
    main()
