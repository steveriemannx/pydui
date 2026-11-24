"""Data binding: a view that never refreshes anything.

dui's optional ui::binding module connects a control's attributes to an object's
properties. What is worth noticing here is what is missing -- no control pointers are
stored, and no line of code refreshes the labels. Assigning a model attribute is the
whole update.

    PYTHONPATH=python python3 examples/binding.py
"""

import dui


class Counter(dui.binding.Observable):
    """The model. Compare with the C++ version, which needs a RegisterProperty call in
    the constructor and a RaisePropertyChanged at every mutation site."""

    def __init__(self):
        super().__init__()
        self.count = 0
        self.text = "Count: 0"
        self.mirror = "Count: 0"
        self.detail = "the count has reached two"
        self.detail_visible = False

    def increase(self):
        self.count += 1
        # One assignment per property. Both labels bound to the count follow; the
        # detail label appears on its own at two.
        self.text = f"Count: {self.count}"
        self.mirror = f"[{self.count}]"
        self.detail_visible = self.count >= 2

    def reset(self):
        self.count = 0
        self.text = "Count: 0"
        self.mirror = "Count: 0"
        self.detail_visible = False


class MainForm(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(420, 300)
        self.center_window()

        root = dui.VBox(self, bkcolor="bk_wnd_darkcolor",
                        valign="center", halign="center", height="100%")

        # Two displays of the same property, deliberately: adding a third is one more
        # Bind line, not another place that has to remember to refresh.
        root.add_item(dui.Label(self, name="count_label", text="?",
                                text_align="hcenter", height="30"))
        root.add_item(dui.Label(self, name="mirror_label", text="?",
                                text_align="hcenter", height="30"))
        root.add_item(dui.Label(self, name="detail_label", text="?",
                                text_align="hcenter", height="24",
                                visible="false"))

        buttons = dui.HBox(self, halign="center", margin="0,16,0,0")
        buttons.add_item(dui.Button(self, name="btn_inc", text="Increase",
                                    class_="btn_global_blue_80x30", width="100",
                                    height="30", margin="0,0,8,0"))
        buttons.add_item(dui.Button(self, name="btn_reset", text="Reset",
                                    class_="btn_global_color_gray", width="100",
                                    height="30"))
        root.add_item(buttons)

        self.attach_box(root)

        # The bindings, declared in one place. After this there is no refresh code in
        # this file at all.
        self.vm = Counter()
        self.group = dui.binding.BindingGroup()
        self.group.set_context(self.vm)
        self.group.bind(self, "count_label", "text", "text")
        self.group.bind(self, "mirror_label", "text", "mirror")
        self.group.bind(self, "detail_label", "text", "detail")
        self.group.bind(self, "detail_label", "visible", "detail_visible")
        self.group.bind_command(self, "btn_inc", self.vm.increase)
        self.group.bind_command(self, "btn_reset", self.vm.reset)


if __name__ == "__main__":
    dui.run_window(MainForm, title="Data binding")
    print("closed cleanly")
