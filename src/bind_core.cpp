// Bindings for the event payload and the two control classes every other one derives
// from. The remaining 93 come from tools/gen_bindings.py -- see src/gen/.
//
// Control and Box are hand-written rather than generated because the generated code
// declares them as bases: pybind11 resolves a base by looking it up at registration
// time, so these have to exist first.
//
// The registered Python class name is the same string Control::GetType() returns and
// the same one XML uses for the class attribute, so `type(x).__name__ == x.type` holds
// across the whole API.

#include "pydui.h"

#include "gen/bind_events.h"

#include "bind_box_layout.h"
#include "gen/bind_hand_registered_methods.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <string>

namespace pydui
{

namespace py = pybind11;

void BindCore(py::module_& m)
{
    // ---- events ----------------------------------------------------------
    //
    // Bound by value. The event bridge copies the EventArgs before handing it to
    // Python, so a handler receives an ordinary object it can hold on to, and the
    // sender pointer inside it is checked rather than assumed.
    {
        py::class_<ui::EventArgs>(m, "EventArgs", "The event passed to a handler.")
            .def_property_readonly("event_name", [](const ui::EventArgs& self) {
                return ui::EventUtils::EventTypeToString(self.eventType);
            }, "The event's name, e.g. 'click'.")
            .def_property_readonly("sender", [](const ui::EventArgs& self) -> py::object {
                // A handler can outlive its sender, and EventArgs tracks that.
                if (self.IsSenderExpired()) {
                    return py::none();
                }
                return Borrow(self.GetSender());
            }, "The control that raised the event, or None if it is already gone.")
            .def_readonly("w_param", &ui::EventArgs::wParam)
            .def_readonly("l_param", &ui::EventArgs::lParam)
            .def_readonly("event_data", &ui::EventArgs::eventData)
            .def("__repr__", [](const ui::EventArgs& self) {
                return "<dui.EventArgs " + ui::EventUtils::EventTypeToString(self.eventType) + ">";
            });
    }

    // ---- the control tree root -------------------------------------------
    //
    // PlaceHolder is deliberately not bound. It is the class that inherits
    // SupportWeakCallback *virtually*, and registering it would only add a virtual
    // base for pybind11 to reason about -- nothing in Python needs it, since every
    // method it carries is reachable through Control.
    {
        auto cls = NonOwningClass<ui::Control>(m, "Control", py::dynamic_attr());
        cls.def(py::init(&MakeControl<ui::Control>), py::arg("parent"),
            "Create a Control. Keyword arguments are applied as dui attributes.");
        BindPlaceholderApi(cls);
        BindControlApi(cls);
        // The 33 event binders, bound here rather than per class: every control
        // inherits them, so emitting them 95 times would be the same lambdas repeated.
        BindControlEvents(cls);
        // Control's own methods -- which is mostly PlaceHolder's, since PlaceHolder has
        // no pybind11 class of its own. This is the sizing and layout API every control
        // inherits: set_fixed_width, set_margin, set_padding, set_halign and the rest.
        BindControlOwnMethods(cls);
    }

    {
        auto cls = NonOwningClass<ui::Box, ui::Control>(m, "Box", py::dynamic_attr());
        cls.def(py::init(&MakeControl<ui::Box>), py::arg("parent"),
            "Create a Box. Keyword arguments are applied as dui attributes.");
        BindPlaceholderApi(cls);
        BindControlApi(cls);
        BindBoxApi(cls);
        BindBoxOwnMethods(cls);
        // Layout is not a control, so its Box-side API is bound by hand.
        BindBoxLayoutApi(cls);
    }
}

} // namespace pydui
