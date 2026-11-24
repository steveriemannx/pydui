// The method surface shared by every dui control, bound once per type.
//
// dui has ~95 bindable control classes, but they do not have 95 different APIs: almost
// everything lives on PlaceHolder, Control, Box or the LabelOwner interface, and the
// leaf classes differ only in their constructor and their base. Binding each class's
// methods individually would mean ~110 methods re-declared 95 times. Instead the
// generated per-class code is a dozen lines that names four shared binders, and this
// header is where the methods actually live.
//
// Every method resolves its receiver through Live<T>(self) before touching it. That is
// the single check that keeps a stale Python reference from reaching a freed control,
// so it is not optional -- a method that forgets it reintroduces a use-after-free.

#ifndef PYDUI_API_BINDERS_H_
#define PYDUI_API_BINDERS_H_

#include <pybind11/pybind11.h>
// For std::vector: dui takes and reports through them, and the generated bindings pass
// them straight through. Included here rather than in each generated file because every
// one of them includes this header and none of them should have to know.
#include <pybind11/stl.h>

#include <dui/dui.h>

#include "guard.h"
#include "registry.h"

#include <cstdint>
#include <stdexcept>
#include <string>
#include <utility>

namespace pydui
{

namespace py = pybind11;

/** Borrow a control from Python without taking ownership.
 *
 * dui's containers own their children (Box::AddItem), so the wrapper must never
 * delete. reference keeps pybind11 from installing a deleter.
 */
template <class T>
py::object Borrow(T* control)
{
    if (control == nullptr) {
        return py::none();
    }
    // A control reached this way may not have been seen before -- for example one
    // created internally by a layout. Record it while it is definitely alive, so a
    // later access can tell that it has since died.
    NoteIfTracked(control);
    return py::cast(control, py::return_value_policy::reference);
}

/** PlaceHolder: identity, tree position, visibility, sizing. Present on everything. */
template <class T, class... Options>
void BindPlaceholderApi(py::class_<T, Options...>& cls)
{
    cls.def_property("name",
        [](py::object self) { return Live<T>(self)->GetName(); },
        [](py::object self, const std::string& value) { Live<T>(self)->SetName(value); },
        "The control's name, as looked up by Window.find().");

    cls.def_property_readonly("type",
        [](py::object self) { return Live<T>(self)->GetType(); },
        "The dui class name. Identical to the XML class attribute and to the Python "
        "class name.");

    cls.def("get_parent", [](py::object self) -> py::object {
        return Borrow(Live<T>(self)->GetParent());
    }, "The containing Box, or None for a window's root.");

    cls.def("get_window", [](py::object self) -> py::object {
        ui::Window* window = Live<T>(self)->GetWindow();
        return window == nullptr
            ? py::none()
            : py::cast(window, py::return_value_policy::reference);
    }, "The Window this control belongs to.");

    cls.def("is_visible", [](py::object self) { return Live<T>(self)->IsVisible(); });
    cls.def("set_visible", [](py::object self, bool visible) {
        Live<T>(self)->SetVisible(visible);
    }, py::arg("visible"));

    cls.def("is_enabled", [](py::object self) { return Live<T>(self)->IsEnabled(); });
    cls.def("set_enabled", [](py::object self, bool enabled) {
        Live<T>(self)->SetEnabled(enabled);
    }, py::arg("enabled"));

    cls.def("set_mouse_enabled", [](py::object self, bool enabled) {
        Live<T>(self)->SetMouseEnabled(enabled);
    }, py::arg("enabled"));

    cls.def("set_float", [](py::object self, bool floating) {
        Live<T>(self)->SetFloat(floating);
    }, py::arg("floating"));

    cls.def("invalidate", [](py::object self) { Live<T>(self)->Invalidate(); },
        "Mark the control for repaint.");
}

/** Control: attributes, lookup, colour, focus, and the event binders. */
template <class T, class... Options>
void BindControlApi(py::class_<T, Options...>& cls)
{
    // The universal setter. Every XML attribute a control understands is reachable
    // here, which is what makes the Python surface as complete as the XML one without
    // binding a setter per property.
    cls.def("set_attribute", [](py::object self, const std::string& name, const std::string& value) {
        Live<T>(self)->SetAttribute(name, value);
    }, py::arg("name"), py::arg("value"),
       "Apply one dui attribute, exactly as it would appear in XML.");

    cls.def("set_class", [](py::object self, const std::string& name) {
        Live<T>(self)->SetClass(name);
    }, py::arg("name"),
       "Apply a style class from the theme's global.xml, such as 'btn_global_blue_80x30'.");

    // Qualified on purpose. ui::Box re-declares the coordinate-search overload of
    // FindControl (include/dui/Core/Box.h), which hides the name-based one inherited
    // from Control -- so an unqualified call on a Box-derived type does not compile.
    // Any method bound here that a derived class also declares needs the same
    // treatment, so qualify rather than relying on lookup.
    cls.def("find", [](py::object self, const std::string& name) -> py::object {
        return Borrow(Live<T>(self)->ui::Control::FindControl(name));
    }, py::arg("name"),
       "Find a descendant control by name, or None.");

    cls.def("set_tooltip_text", [](py::object self, const std::string& text) {
        Live<T>(self)->SetToolTipText(text);
    }, py::arg("text"));

    cls.def("set_focus", [](py::object self) { Live<T>(self)->SetFocus(); });
    cls.def("is_focused", [](py::object self) { return Live<T>(self)->IsFocused(); });

    cls.def("get_pos", [](py::object self) {
        ui::UiRect rect = Live<T>(self)->GetPos();
        return py::make_tuple(rect.left, rect.top, rect.right, rect.bottom);
    }, "Position as (left, top, right, bottom).");

    // Event binders are not here: there are 33 of them, and binding that set on every
    // one of the 95 classes would be the same code 95 times over. They are bound once
    // on Control -- see BindEventMethod and the generated bind_events.inc -- and every
    // control inherits them.

    // The generic path. dui has 139 event types but only 33 with an Attach* binder on
    // Control, so without this the rest -- select, value changed, and every control
    // specific one -- would have no way in from Python at all.
    cls.def("attach_event", [](py::object self, const std::string& name,
                               py::object callable) -> std::uint64_t {
        const ui::EventType type = ui::EventUtils::StringToEventType(name);
        if (type == ui::kEventNone) {
            throw py::value_error("unknown dui event name: " + name);
        }
        T* control = Live<T>(self);
        Registry* registry = GetRegistry();
        if (registry == nullptr) {
            throw std::runtime_error("dui is not initialised");
        }
        const std::uint64_t id = registry->AddCallback(
            std::move(callable), static_cast<const void*>(control));
        control->AttachEvent(type, MakeEventBridge(id), static_cast<ui::EventCallbackID>(id));
        return id;
    }, py::arg("name"), py::arg("callable"),
       "Bind a handler to any dui event by name -- 'select', 'value_changed', and the "
       "rest that have no attach_* of their own. Returns an id for detach().");

    cls.def("detach", [](py::object self, std::uint64_t id) -> bool {
        T* control = Live<T>(self);
        // The one-argument overload, so the caller does not have to remember which
        // event the callback was attached to.
        control->DetachEventByID(static_cast<ui::EventCallbackID>(id));
        Registry* registry = GetRegistry();
        return registry != nullptr && registry->RemoveCallback(id);
    }, py::arg("id"), "Remove a callback, by the id any attach_* returned.");

    cls.def("send_event", [](py::object self, const std::string& name) {
        const ui::EventType type = ui::EventUtils::StringToEventType(name);
        if (type == ui::kEventNone) {
            throw py::value_error("unknown dui event name: " + name);
        }
        // dui routes these two around SendEvent on purpose: Control::SendEventMsg
        // skips FireAllEvents for them, because the hover handler fires them itself
        // from the mouse-tracking path. Sending one here would run to completion and
        // deliver nothing, which is the least useful possible outcome, so say so.
        if (type == ui::kEventMouseEnter || type == ui::kEventMouseLeave) {
            throw py::value_error(
                "'" + name + "' cannot be sent: dui fires mouse enter and leave from "
                "its own hover tracking, not through SendEvent. Move the pointer over "
                "the control instead.");
        }
        // Everything else goes through the same path a real input event would.
        Live<T>(self)->SendEvent(type, 0, 0);
    }, py::arg("name"),
       "Fire an event by name, e.g. 'click'. Handlers run synchronously.");
}

// Box: the container operations, one binder per method.
//
// Split rather than grouped because dui makes some of them inaccessible on some
// classes, and which ones is a per-class decision. TreeView declares them private
// under a comment saying that is deliberate, and a VirtualListBox's items are
// virtual -- so those classes get the ones they can actually support and no more.
// The generator decides which to emit.

/** Borrow a control argument, refusing one that has already been destroyed. */
inline ui::Control* LiveControlArg(const py::object& child)
{
    ui::Control* control = child.cast<ui::Control*>();
    if (!GuardTable::Instance().Alive(static_cast<const void*>(control))) {
        throw DeadObjectError();
    }
    return control;
}

template <class T, class... Options>
void BindBoxAddItem(py::class_<T, Options...>& cls)
{
    cls.def("add_item", [](py::object self, py::object child) -> bool {
        return Live<T>(self)->AddItem(LiveControlArg(child));
    }, py::arg("child"),
       "Append a control. The container takes ownership of it.");
}

template <class T, class... Options>
void BindBoxRemoveItem(py::class_<T, Options...>& cls)
{
    cls.def("remove_item", [](py::object self, py::object child) -> bool {
        return Live<T>(self)->RemoveItem(LiveControlArg(child));
    }, py::arg("child"));
}

template <class T, class... Options>
void BindBoxRemoveAllItems(py::class_<T, Options...>& cls)
{
    cls.def("remove_all_items", [](py::object self) {
        Live<T>(self)->RemoveAllItems();
    }, "Destroy every child control in this container.");
}

/** Bind one of dui's Attach* event methods under its snake_case name.
 *
 * Called once on the class that declares the method -- Control for the control events,
 * WindowBase for the window ones -- and inherited from there by every derived class.
 * Binding them per class would be the same twenty lines of lambda 95 times over, for
 * an API that is identical in every case.
 *
 * The method is passed as a pointer-to-member rather than named, so the generated code
 * is one line per event and the compiler catches a name that does not exist.
 */
template <class T, class... Options, class Method>
void BindEventMethod(py::class_<T, Options...>& cls, const char* python_name,
                     Method method, const char* doc)
{
    cls.def(python_name,
        [method](py::object self, py::object callable) -> std::uint64_t {
            T* object = Live<T>(self);
            Registry* registry = GetRegistry();
            if (registry == nullptr) {
                throw std::runtime_error("dui is not initialised");
            }
            // The owner is recorded as an address -- the same one GuardTable keys on --
            // so that a bound method does not pin its receiver after the object dies.
            const std::uint64_t id = registry->AddCallback(
                std::move(callable), static_cast<const void*>(object));
            // The registry id doubles as dui's EventCallbackID, which means detach()
            // needs no knowledge of which event this was, and cannot collide with a
            // callback the XML layer registered (those use id 0).
            (object->*method)(MakeEventBridge(id), static_cast<ui::EventCallbackID>(id));
            return id;
        },
        py::arg("callable"), doc);
}

/** set_text, for a class that declares SetText itself rather than through LabelOwner.
 *
 * Cannot share BindLabelOwnerApi's implementation: that one casts to LabelOwner, which
 * these classes do not implement. The return value is discarded deliberately --
 * RichText's SetText returns bool and takes a redraw flag, Combo's returns void and
 * takes only the text, and the difference is not worth two Python methods for.
 */
template <class T, class... Options>
void BindDirectTextApi(py::class_<T, Options...>& cls)
{
    cls.def("set_text", [](py::object self, const std::string& value) {
        Live<T>(self)->SetText(value);
    }, py::arg("text"), "Set the control's content.");
}

/** The read-side counterpart, for classes that carry a ToString.
 *
 * Separate from BindDirectTextApi rather than part of it: Combo and FilterCombo take
 * a SetText without offering any way to read it back, and binding a getter that does
 * not exist would not compile.
 */
template <class T, class... Options>
void BindTextToStringProperty(py::class_<T, Options...>& cls)
{
    cls.def_property("text",
        [](py::object self) -> std::string { return Live<T>(self)->ToString(); },
        [](py::object self, const std::string& value) { Live<T>(self)->SetText(value); },
        "The control's content, in its source form.");
}

/** Shadow a container method that dui forbids on this class.
 *
 * Leaving it out of the class's own bindings is not enough: Python inherits, so a
 * TreeView would still reach ScrollBox's add_item through the base class, and the
 * call would dispatch virtually into TreeView::AddItem -- which dui implements as
 * `ASSERT(0); return false;`, an abort in a debug build. Rebinding the name here turns
 * that into a legible error instead of a crash.
 */
template <class T, class... Options>
void BindBoxMethodForbidden(py::class_<T, Options...>& cls,
                            const char* method_name,
                            const char* explanation)
{
    const std::string name(method_name);
    const std::string why(explanation);
    cls.def(method_name,
        [name, why](py::object, py::args, py::kwargs) -> bool {
            throw std::runtime_error(name + " is not available on this control: " + why);
        },
        "Unavailable on this control; raises if called.");
}

/** The full container API, for the classes that expose all of it. */
template <class T, class... Options>
void BindBoxApi(py::class_<T, Options...>& cls)
{
    BindBoxAddItem(cls);
    BindBoxRemoveItem(cls);
    BindBoxRemoveAllItems(cls);
}

/** The LabelOwner interface: text.
 *
 * SetText is not on ui::Control -- it comes from this interface, implemented by
 * LabelTemplate<T>. So only the label-derived classes get these, which is why this is
 * a separate binder rather than part of BindControlApi.
 */
template <class T, class... Options>
void BindLabelOwnerApi(py::class_<T, Options...>& cls)
{
    cls.def_property("text",
        [](py::object self) -> std::string {
            return static_cast<ui::LabelOwner&>(*Live<T>(self)).GetText();
        },
        [](py::object self, const std::string& value) {
            static_cast<ui::LabelOwner&>(*Live<T>(self)).SetText(value);
        },
        "The control's text.");

    cls.def("get_text", [](py::object self) -> std::string {
        return static_cast<ui::LabelOwner&>(*Live<T>(self)).GetText();
    });

    cls.def("set_text", [](py::object self, const std::string& value) {
        static_cast<ui::LabelOwner&>(*Live<T>(self)).SetText(value);
    }, py::arg("text"));
}

/** Wrap a Python callable as dui's list comparator, with an exception firewall.
 *
 * dui calls the comparator from inside std::sort, on the UI thread, in the middle of
 * sorting. A Python exception unwinding out of that would cross a std::sort frame,
 * which is undefined behaviour -- so every failure is caught here, reported once, and
 * answered False rather than allowed through.
 *
 * `owner` is the list, and is what lets the registry drop the callable when the list
 * dies. Defined in bind_listctrl.cpp.
 */
ui::ListCtrlDataCompareFunc WrapCompareFunc(const py::object& callable, const void* owner);

/** The three ListCtrl sort methods, which no generated lambda can express.
 *
 * SetSortCompareFunction and SortDataItems both take a ListCtrlDataCompareFunc and a
 * trailing `void*` of user data. The first needs the firewall above; the second has no
 * Python equivalent at all, because a Python caller closes over its state rather than
 * threading a pointer through. So the Python signatures drop the `void*`, the
 * comparator is installed once, and the two Sort* find it through dui's own stored
 * fallback -- which is what dui does when the argument is null anyway.
 */
template <class T, class... Options>
void BindListCtrlExtras(py::class_<T, Options...>& cls)
{
    cls.def("set_sort_compare_function",
            [](py::object self, py::object callable) {
                T* list = Live<T>(self);
                list->SetSortCompareFunction(WrapCompareFunc(callable, list), nullptr);
            }, py::arg("callable"),
            "Install the comparison the sort methods use. dui keeps it, so this is once "
            "per list rather than once per sort. The callable takes (a, b, param) -- two "
            "rows as ListCtrlSubItemData2 and a ListCtrlCompareParam -- and returns True "
            "when a sorts before b. Pass None to go back to dui's own comparison.");

    cls.def("sort_data_items",
            [](py::object self, size_t column_index, bool sorted_up,
               ui::ListCtrlSubItemSortFlag sort_flag) -> bool {
                return Live<T>(self)->SortDataItems(column_index, sorted_up,
                                                    static_cast<uint8_t>(sort_flag),
                                                    nullptr, nullptr);
            }, py::arg("column_index"), py::arg("sorted_up"),
               py::arg("sort_flag") = ui::ListCtrlSubItemSortFlag::kDefault,
               "Sort by column index, using the comparison installed by "
               "set_sort_compare_function, or dui's own if none was. Returns False -- "
               "without raising -- when dui declines: an unknown column, or columns that "
               "do not all hold the same number of rows.");

    cls.def("sort_data_items_by_id",
            [](py::object self, size_t column_id, bool sorted_up,
               ui::ListCtrlSubItemSortFlag sort_flag) -> bool {
                return Live<T>(self)->SortDataItemsById(column_id, sorted_up,
                                                        static_cast<uint8_t>(sort_flag),
                                                        nullptr, nullptr);
            }, py::arg("column_id"), py::arg("sorted_up"),
               py::arg("sort_flag") = ui::ListCtrlSubItemSortFlag::kDefault,
               "Sort by column id -- the value ListCtrlHeaderItem.get_column_id returns "
               "-- for when the columns have been reordered.");
}

} // namespace pydui

#endif // PYDUI_API_BINDERS_H_
