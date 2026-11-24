"""The Python-side convenience layer for dui's data binding.

The C++ module needs `RegisterProperty("name", m_sName)` for every bindable property,
because C++ has no reflection: without a name-keyed read, the engine would have to know
the concrete type of every model it binds. Python does have reflection, so that table is
not needed here -- any ordinary attribute is a property.

    class Counter(dui.binding.Observable):
        def __init__(self):
            super().__init__()
            self.count = 0
            self.label = "Count: 0"

        def increase(self):
            self.count += 1
            self.label = f"Count: {self.count}"     # raises on its own

    group = dui.binding.BindingGroup()
    group.set_context(counter)
    group.bind(window, "count_label", "text", "label")
    group.bind_command(window, "btn_inc", counter.increase)

Compare with C++, which needs RegisterProperty in the constructor, a RaisePropertyChanged
call at every site that mutates, and a member pointer for the command.

This attaches Observable onto the native binding submodule, so dui.binding holds the
whole module rather than a Python half and a C++ half under different names.
"""

from . import _native

binding = _native.binding


class Observable(binding.ObservableObject):
    """A model whose ordinary attributes are its properties.

    Assigning an attribute raises it, so a binding follows without any explicit
    notification. Only assignments to attributes that already exist raise: setting an
    attribute for the first time is taken as initialization, not a change, which keeps
    a constructor from announcing every field it sets.

    Attributes whose name starts with an underscore are left alone -- they are private
    state, not something to bind a control to.
    """

    def __setattr__(self, name, value):
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return

        existed = name in self.__dict__
        previous = self.__dict__.get(name)
        object.__setattr__(self, name, value)

        # The C++ module's own advice: compare before raising, since every raise
        # re-pulls every bound target and raising for an unchanged value is wasted.
        if existed and previous != value:
            self.raise_property_changed(name)

    # ---- what the binding engine calls ----------------------------------

    def get_property(self, name):
        """The property as a string, or None when there is no such property.

        Values cross the binding boundary as strings, the same way Control.set_attribute
        takes them -- the module has no type system, so a string is what a control will
        understand.

        Booleans are spelled the way XML spells them, lower case. str(True) would give
        "True", which dui's attribute parser does not recognize, and the failure is
        silent: the attribute simply does not apply.
        """
        if not hasattr(self, name):
            return None
        value = getattr(self, name)
        if value is None:
            return None
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)

    def set_property(self, name, value):
        """Write a property from a string; this is what two-way binding uses."""
        if not hasattr(self, name):
            return False
        setattr(self, name, value)
        return True


binding.Observable = Observable
