// Bindings for dui's optional data-binding module (ui::binding).
//
// It binds a control's attributes to a source object's properties and refreshes them
// when that object says something changed. dui builds it by default -- DUI_ENABLE_MVVM
// is off but DUI_BUILD_MVVM_EXAMPLES is on, and src/CMakeLists.txt compiles the module
// when either is set -- so the headers are installed and the symbols are already in
// libdui.a. Nothing in dui had to change for this file to exist.
//
// Two deliberate departures from the C++ API:
//
//   * RegisterProperty is not bound. It takes a `std::string&` to a C++ member, which
//     Python has no way to supply, and it exists only because C++ has no reflection.
//     Python does, so the module's Python-side helper derives properties from ordinary
//     attributes instead -- see python/dui/binding.py.
//
//   * RaisePropertyChanged and RaiseAllPropertiesChanged are protected. The trampoline
//     re-exposes them, because a Python model has no other way to signal a change.
//
// GetProperty/SetProperty are the extension point the engine actually calls, and they
// are virtual, so overriding them in Python is enough to make any object bindable.

#include "pydui.h"

#include "py_errors.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>
#include <dui/Binding/BindingGroup.h>
#include <dui/Binding/ObservableObject.h>

#include <memory>
#include <string>
#include <vector>
#include <utility>

namespace pydui
{

namespace py = pybind11;

namespace
{

/** The Python-subclassable model object.
 *
 * GetProperty/SetProperty map onto Python as `get_property(name)` returning the value
 * or None, and `set_property(name, value)` returning bool. The out-parameter form the
 * C++ signature uses does not survive the crossing -- a Python string is immutable --
 * so the value travels back as a return instead.
 */
class PyObservableObject : public ui::binding::ObservableObject
{
public:
    PyObservableObject() = default;
    ~PyObservableObject() override = default;

    /** The notification API, which is protected in the base. */
    void Raise(const std::string& name) { RaisePropertyChanged(name); }
    void RaiseAll() { RaiseAllPropertiesChanged(); }

protected:
    bool GetProperty(const std::string& name, std::string& value) const override
    {
        py::gil_scoped_acquire gil;
        py::function override = pybind11::get_override(
            static_cast<const ui::binding::ObservableObject*>(this), "get_property");
        if (!override) {
            return ui::binding::ObservableObject::GetProperty(name, value);
        }
        try {
            py::object result = override(name);
            if (result.is_none()) {
                return false;   // "no such property", matching the C++ contract
            }
            value = result.cast<std::string>();
            return true;
        } catch (py::error_already_set& error) {
            ReportPythonException(error);
            return false;
        } catch (const std::exception& error) {
            WarnAboutCppException(error.what());
            return false;
        } catch (...) {
            WarnAboutCppException("unhandled C++ exception in get_property");
            return false;
        }
    }

    bool SetProperty(const std::string& name, const std::string& value) override
    {
        py::gil_scoped_acquire gil;
        py::function override = pybind11::get_override(
            static_cast<ui::binding::ObservableObject*>(this), "set_property");
        if (!override) {
            return ui::binding::ObservableObject::SetProperty(name, value);
        }
        try {
            return override(name, value).cast<bool>();
        } catch (py::error_already_set& error) {
            ReportPythonException(error);
            return false;
        } catch (...) {
            WarnAboutCppException("unhandled C++ exception in set_property");
            return false;
        }
    }
};

/** A click command holding a Python callable at arm's length.
 *
 * BindCommand insists its context derive from ObservableObject and takes a member
 * pointer, so a Python callable cannot be handed to it directly. This is the smallest
 * thing that satisfies both: it derives from ObservableObject, and Invoke() is the
 * zero-argument member the template wants.
 *
 * The binding holds its context weakly, so something has to keep these alive --
 * LiveCommands() below does, for the life of the process. They hold no Python object
 * (just a registry id), so their destruction needs no interpreter and a plain static
 * is safe here where a py::object would not be.
 */
class PyCommand : public ui::binding::ObservableObject
{
public:
    explicit PyCommand(std::uint64_t callbackId) : m_callbackId(callbackId) {}

    void Invoke()
    {
        py::gil_scoped_acquire gil;
        Registry* registry = GetRegistry();
        if (registry == nullptr) {
            return;
        }
        try {
            py::object fn = registry->GetCallback(m_callbackId);
            if (!fn.is_none()) {
                fn();
            }
        } catch (py::error_already_set& error) {
            ReportPythonException(error);
        } catch (...) {
            WarnAboutCppException("unhandled C++ exception in a bound command");
        }
    }

private:
    std::uint64_t m_callbackId = 0;
};

std::vector<std::shared_ptr<PyCommand>>& LiveCommands()
{
    static std::vector<std::shared_ptr<PyCommand>> commands;
    return commands;
}

/** Find a control by name on whichever container the caller passed. */
ui::Control* FindTarget(py::object container, const std::string& name)
{
    if (py::isinstance<ui::Window>(container)) {
        return container.cast<ui::Window*>()->FindControl(name);
    }
    if (py::isinstance<ui::Box>(container)) {
        return container.cast<ui::Box*>()->ui::Control::FindControl(name);
    }
    throw py::type_error("expected a dui Window or Box to look the control up in");
}

} // namespace

void BindBinding(py::module_& m)
{
    // A submodule, matching the C++ namespace: dui.binding.BindingGroup rather than a
    // BindingGroup loose among the controls.
    py::module_ binding = m.def_submodule(
        "binding", "Data binding: connect a control's attributes to an object's "
                   "properties and have them refresh themselves.");

    // ---- ObservableObject ------------------------------------------------
    {
        // Held by shared_ptr, because BindingGroup::SetContext takes one and keeps it:
        // the group shares ownership of the model rather than borrowing it.
        auto cls = py::class_<ui::binding::ObservableObject, PyObservableObject,
                              std::shared_ptr<ui::binding::ObservableObject>>(
            binding, "ObservableObject",
            "A model a view can bind to. Change a property, raise it, and every control "
            "bound to that property follows.");

        cls.def(py::init<>());

        // Both are called by the binding engine; the defaults consult the C++ property
        // table, which Python never fills, so a Python model overrides them.
        cls.def("get_property", [](ui::binding::ObservableObject& self,
                                   const std::string& name) -> py::object {
            std::string value;
            if (!self.GetProperty(name, value)) {
                return py::none();
            }
            return py::str(value);
        }, py::arg("name"),
           "The property's current value as a string, or None if there is no such "
           "property. Override it, or derive from dui.binding.Observable.");

        cls.def("set_property", [](ui::binding::ObservableObject& self,
                                   const std::string& name,
                                   const std::string& value) -> bool {
            return self.SetProperty(name, value);
        }, py::arg("name"), py::arg("value"),
           "Write a property from a string; this is what two-way binding uses. "
           "Returns False when there is no such property.");

        // Re-exposed from protected: a Python model has no other way to say "this
        // changed". Compare old and new before calling -- every raise re-pulls every
        // bound target, so raising for an unchanged value is wasted work.
        cls.def("raise_property_changed",
                [](PyObservableObject& self, const std::string& name) {
                    self.Raise(name);
                }, py::arg("name"),
                "Tell the bindings that this property changed.");

        cls.def("raise_all_properties_changed", [](PyObservableObject& self) {
            self.RaiseAll();
        }, "Tell the bindings to re-pull everything, for when the whole model changed.");

        cls.def("attach_property_changed",
                [](ui::binding::ObservableObject& self, py::object callable) -> std::uint64_t {
                    Registry* registry = GetRegistry();
                    if (registry == nullptr) {
                        throw std::runtime_error("dui is not initialised");
                    }
                    const std::uint64_t id = registry->AddCallback(
                        std::move(callable), static_cast<const void*>(&self));
                    const std::size_t duiId = self.AttachPropertyChanged(
                        [id](const std::string& property) {
                            py::gil_scoped_acquire gil;
                            Registry* live = GetRegistry();
                            if (live == nullptr) {
                                return;
                            }
                            try {
                                py::object fn = live->GetCallback(id);
                                if (!fn.is_none()) {
                                    fn(property);
                                }
                            } catch (py::error_already_set& error) {
                                ReportPythonException(error);
                            } catch (...) {
                                WarnAboutCppException(
                                    "unhandled C++ exception in a property observer");
                            }
                        });
                    // The subscription id is dui's; the registry id is what detach needs.
                    // Both are kept so detach can undo exactly this pair.
                    registry->NoteTimer(duiId, id);
                    return duiId;
                }, py::arg("callable"),
                "Call callable(property_name) whenever a property is raised.");

        cls.def("detach_property_changed",
                [](ui::binding::ObservableObject& self, std::uint64_t id) {
                    self.DetachPropertyChanged(static_cast<std::size_t>(id));
                    if (Registry* registry = GetRegistry()) {
                        registry->RemoveCallback(registry->TakeTimer(id));
                    }
                }, py::arg("id"));
    }

    // ---- BindingGroup ----------------------------------------------------
    {
        auto cls = py::class_<ui::binding::BindingGroup>(binding, "BindingGroup",
                                                         "Declares bindings and keeps "
                                                         "them alive as one unit.");
        cls.def(py::init<>());

        cls.def("set_context", [](ui::binding::BindingGroup& self, py::object context) {
            // Bindings declared before this would have nothing to read from.
            self.SetContext(context.cast<std::shared_ptr<ui::binding::ObservableObject>>());
        }, py::arg("context"),
           "The object the bindings read from. Call it before adding bindings.");

        cls.def("bind", [](ui::binding::BindingGroup& self, py::object container,
                           const std::string& target, const std::string& attribute,
                           const std::string& property) -> bool {
            ui::Control* control = FindTarget(std::move(container), target);
            if (control == nullptr) {
                throw py::value_error("no control named '" + target + "'");
            }
            // The attribute name is the same string XML and set_attribute use, and it is
            // a whitelist: an unknown name returns False rather than silently doing
            // nothing, which is what a typo would otherwise look like.
            return self.Bind(control, attribute, property);
        }, py::arg("container"), py::arg("target"), py::arg("attribute"),
           py::arg("property"),
           "Make a control's attribute follow a property. The container is the window "
           "or a box to find the control in.");

        cls.def("bind_two_way", [](ui::binding::BindingGroup& self, py::object container,
                                   const std::string& target, const std::string& attribute,
                                   const std::string& property) -> bool {
            ui::Control* control = FindTarget(std::move(container), target);
            if (control == nullptr) {
                throw py::value_error("no control named '" + target + "'");
            }
            // False when the control cannot report changes -- a Progress never fires
            // value changed, so its value can only be bound one way.
            return self.BindTwoWay(control, attribute, property);
        }, py::arg("container"), py::arg("target"), py::arg("attribute"),
           py::arg("property"),
           "Like bind, but the user's edits write back. Returns False when the control "
           "cannot report changes.");

        cls.def("bind_command", [](ui::binding::BindingGroup& self, py::object container,
                                   const std::string& target,
                                   py::object callable) -> bool {
            ui::Control* control = FindTarget(std::move(container), target);
            if (control == nullptr) {
                throw py::value_error("no control named '" + target + "'");
            }
            Registry* registry = GetRegistry();
            if (registry == nullptr) {
                throw std::runtime_error("dui is not initialised");
            }
            const std::uint64_t id = registry->AddCallback(std::move(callable), nullptr);
            auto command = std::make_shared<PyCommand>(id);
            // Kept alive for the process: the group holds its context weakly, so a
            // command that nothing owned would expire before the first click.
            LiveCommands().push_back(command);
            return self.BindCommand(control, command, &PyCommand::Invoke);
        }, py::arg("container"), py::arg("target"), py::arg("callable"),
           "Run callable() when the control is clicked. The binding owns it, so "
           "unbind_all releases it too.");

        cls.def("unbind_all", &ui::binding::BindingGroup::UnbindAll,
                "Drop every binding. The group does this on destruction as well.");
        cls.def("refresh_all", &ui::binding::BindingGroup::RefreshAll,
                "Re-pull every bound target from the context.");
    }
}

} // namespace pydui
