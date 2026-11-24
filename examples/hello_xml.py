"""A window whose layout comes from XML.

dui's original mode, and the one the library's own examples use: the layout lives in
resources/themes/<theme>/<folder>/<file>.xml and WindowBuilder parses it at runtime.
From Python the whole of it is the two overrides below -- everything else about the
window works exactly as it does in code mode, including event handlers, which are still
Python callables attached to controls the XML declared.

Worth knowing: the XML's own <Event> tags are declarative (they name an attribute to
apply, not a function to call), so they need no Python at all. Handlers that must run
Python are attached the usual way, as on_click is here.

    PYTHONPATH=python python3 examples/hello_xml.py
"""

import dui


class MainForm(dui.WindowImplBase):
    # The only XML-specific part: which layout file to load.
    def get_skin_folder(self):
        return "hello"

    def get_skin_file(self):
        return "hello.xml"

    def on_init_window(self):
        # Runs after the XML has been parsed, so the controls are already there.
        # Adding to the tree here would replace what the XML built.
        button = self.find("hello_btn")
        if button is not None:
            button.attach_click(self.on_click)

    def on_click(self, args):
        label = self.find("hello_label")
        if label is not None:
            label.set_text("Hello from Python!")
        return True


if __name__ == "__main__":
    dui.run_window(MainForm, title="Hello (XML)")
    print("closed cleanly")
