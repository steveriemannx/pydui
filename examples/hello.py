"""A dui window built entirely from Python.

Shows the two ways to write an application. Both produce the same window; the
difference is only how it is started.

    PYTHONPATH=python python3 examples/hello.py
"""

import sys

import dui


# ---------------------------------------------------------------------------
# 1. A window class, started with one call.
#
# This is the form to reach for as soon as the window has state or more than one
# handler: the methods are ordinary Python, and self is the window.
# ---------------------------------------------------------------------------


class MainForm(dui.WindowImplBase):
    def on_init_window(self):
        self.set_window_size(800, 600)
        # On macOS WindowImplBase draws the caption bar itself -- traffic lights at the
        # left -- and puts a title centered on the bar in it, from the window text. This
        # is what turns the title on; without it the framework adds no title at all.
        self.set_show_caption_title(True)

        root = dui.VBox(self, bkcolor="bk_wnd_darkcolor", visible="true")

        # The caption bar. WindowImplBase finds closebtn/minbtn/maxbtn/restorebtn by
        # name and wires their behaviour automatically -- but only if the controls
        # already exist when it runs, which is why this body has to run before the C++
        # base does.
        caption = dui.HBox(self, name="window_caption_bar", width="stretch",
                           height="36", bkcolor="bk_wnd_lightcolor")
        if sys.platform != "darwin":
            # The other backends take the title from a control named
            # "window_caption_title", so one has to exist for them to fill in. The
            # 40px gutter on the left mirrors the close button on the right, which is
            # what centers the stretched title's text on the bar rather than nudging it
            # 20px left. macOS gets the same centering from the framework's own title.
            caption.add_item(dui.Control(self, width="40", mouse_enabled="false"))
            caption.add_item(dui.Label(self, name="window_caption_title", text="Hello",
                                       width="stretch", height="stretch",
                                       text_align="hcenter,vcenter", mouse_enabled="false"))
        caption.add_item(dui.Button(self, name="closebtn", class_="btn_wnd_close_11",
                                    width="40", height="stretch", margin="0,0,0,2",
                                    tooltip_text="Close"))
        root.add_item(caption)

        # The content area.
        content = dui.Box(self, name="content")
        center = dui.VBox(self, valign="center", halign="center", height="100")

        self._label = dui.Label(self, name="hello_label", text="Hello, dui!",
                                height="40", width="100%",
                                text_align="hcenter,vcenter", margin="0,0,0,16")
        center.add_item(self._label)

        button = dui.Button(self, name="hello_btn",
                            class_="btn_global_blue_80x30", text="Click Me",
                            halign="center", width="90", height="32")
        button.attach_click(self.on_click)
        center.add_item(button)

        content.add_item(center)
        root.add_item(content)

        self.attach_box(root)

    def on_click(self, args):
        # Reached from inside the message loop, which dui.run() entered with the GIL
        # released; pybind11 re-acquires it around this call.
        self._label.set_text("Hello from Python!")
        return True


# ---------------------------------------------------------------------------
# 2. No class at all, when the window has no state to keep.
#
# run_window accepts a plain function as well as a class, which is dui's own
# ui::RunWindow shape. The function is called with the window, at the point a
# subclass's on_init_window would run.
# ---------------------------------------------------------------------------


def build_hello(window):
    root = dui.VBox(window, bkcolor="bk_wnd_darkcolor")
    label = dui.Label(window, name="hello_label", text="Hello, dui!",
                      valign="center", halign="center")
    button = dui.Button(window, text="Click Me", width="90", height="32",
                        halign="center")

    def on_click(args):
        label.set_text("Hello from Python!")
        return True

    button.attach_click(on_click)
    root.add_item(label)
    root.add_item(button)
    window.attach_box(root)


if __name__ == "__main__":
    # Initialise, create the window, show it, pump until it closes, tear down -- in
    # one call. The long form is dui.startup(); form = MainForm();
    # form.create_wnd("Hello"); form.post_quit_msg_when_closed(True);
    # form.show_window(); dui.run(); dui.shutdown(), which is worth spelling out only
    # when something has to happen between those steps.
    dui.run_window(MainForm, title="Hello")

    # The class-free version, if you prefer it:
    # dui.run_window(build_hello, title="Hello")

    print("closed cleanly")
