"""Emit the pybind11 bindings for dui's control classes.

dui has 95 entries in its control factory, and the set changes as the library grows.
Hand-writing a binding per class would be 95 chances to forget one, so the list is
derived from dui's own sources and this script writes the registrations out.

The output is checked in. It is generated from another repository, so a stale copy
would silently expose the wrong classes -- run with --check in CI to catch that.

    python3 tools/gen_bindings.py --dui-src <dui> --out src/gen
    python3 tools/gen_bindings.py --dui-src <dui> --out src/gen --check
"""

from __future__ import annotations

import argparse
import keyword
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from dui_parse import (
    ControlClass,
    MethodDecl,
    camel_to_snake,
    read_class_event_methods,
    read_declared_access,
    read_defined_methods,
    read_enum_values,
    read_event_methods,
    read_factory,
    read_hierarchy,
    read_text_declarations,
    read_macros,
    read_method_declarations,
    reachable_headers,
)
from dui_types import (
    NATIVE as NATIVE_TYPE_NAMES,
    convert,
    is_bound_object_pointer,
    refusal_reason,
)

# Registered by hand in bind_core.cpp rather than generated: they are the base of
# every other class and the generator's output refers to them.
HAND_WRITTEN = {"Control", "Box"}

# The window classes are hand-written too, but their *own* methods -- CenterWindow,
# MoveWindow, the DPI and fullscreen calls -- are generated like the controls': there
# are over a hundred of them, and hand-binding the window plumbing had left them out
# entirely.
# Hand-registered in bind_core.cpp / bind_window.cpp, but their *own* methods are
# generated all the same -- there are hundreds of them, and skipping the class entirely
# because its registration is hand-written is how Control ended up without any of
# PlaceHolder's sizing and layout API.
HAND_REGISTERED = ("Control", "Box", "WindowBase", "Window", "WindowImplBase")

# Registered by hand, and *not* entries in dui's control factory, but their own methods
# are still generated. These are the sub-objects a control makes rather than the caller:
# a property grid's rows, a list control's header and pooled items. dui creates them
# itself and hands one back from an Add*/Get* call, so Python never constructs one --
# which is exactly why they are not in the factory, and why the factory-derived class
# list alone is not enough to reach their API.
#
# Two things follow from their absence from the factory. Their registration is written
# by hand (src/bind_propertygrid.cpp, src/bind_listctrl.cpp), because the factory is what
# the generated registrations are derived from -- so this tuple only controls which
# classes the generator *knows about*. And knowing about them is what makes a method
# like PropertyGrid::AddTextProperty convertible at all: its return type is a pointer to
# one of these, and a pointer to an unknown class is a method that gets skipped.
EXTRA_REGISTERED_CLASSES = (
    # ---- the property grid's rows ----------------------------------------
    "PropertyGridGroup",
    "PropertyGridProperty",
    "PropertyGridTextProperty",
    "PropertyGridComboProperty",
    "PropertyGridFontProperty",
    "PropertyGridFontSizeProperty",
    "PropertyGridColorProperty",
    "PropertyGridDateTimeProperty",
    "PropertyGridIPAddressProperty",
    "PropertyGridHotKeyProperty",
    "PropertyGridFileProperty",
    "PropertyGridDirectoryProperty",
    # ---- the list control's header, views and pooled rows ----------------
    #
    # Registered in bind_listctrl.cpp. More of these are controls than not -- a row is an
    # HBox, a column header is a check box -- but like the grid's rows they are made by
    # the control, handed back from a method, and never constructed by the caller.
    #
    # Two of them are the exception worth knowing about: ListCtrlItem and its siblings
    # are pooled and recycled, so a Python reference to one is only good until the next
    # refresh. That is documented where they are registered, and it is why the index
    # API (get_display_data_items) is the one to prefer.
    "ListCtrlHeader",
    "ListCtrlHeaderItem",
    "ListCtrlItem",
    "ListCtrlSubItem",
    "ListCtrlIconViewItem",
    "ListCtrlListViewItem",
    "ListCtrlReportView",
    "ListCtrlIconView",
    "ListCtrlListView",
)

# Classes whose registration is generated but whose methods need more than a lambda can
# say, so the generated code ends with a call into hand-written C++. The value is that
# function's name; it must be a template on the class_ type, declared in
# src/api_binders.h -- which is what every generated file includes, so no include has to
# be threaded through.
#
# This is the same split BindEventMethod and BindBoxAddItem already use, one level up:
# there the generator calls a helper per method, here it hands over a whole class.
EXTRA_BINDER_CALLS = {
    # The sort comparator. dui takes a std::function<bool(const ListCtrlSubItemData2&,
    # const ListCtrlSubItemData2&, const ListCtrlCompareParam&)>, and it is called from
    # inside std::sort -- where a Python exception unwinding out is undefined behaviour.
    # Wrapping it needs a try/catch the generator has nowhere to put, and the trailing
    # void* user-data argument has no Python equivalent at all (closures carry state),
    # so the three sort methods are written by hand.
    "ListCtrl": "BindListCtrlExtras",
}

# Methods an EXTRA_BINDER_CALLS function binds. They are skipped by the converter rules
# anyway -- no converter accepts ListCtrlDataCompareFunc or void* -- but they are named
# here so that stays true deliberately: adding a converter for either type would
# otherwise produce a second, colliding definition of the same Python method.
EXTRA_BOUND_METHODS = {
    "set_sort_compare_function",
    "sort_data_items",
    "sort_data_items_by_id",
}

# Classes whose own declarations are emitted onto another class, because they are not
# registered themselves. PlaceHolder is the big one: it is not in the control factory,
# so it has no pybind11 class of its own, yet it declares the whole sizing and layout
# API -- SetFixedWidth, SetMargin, SetPadding, SetHorAlignType and 70-odd more -- which
# every control inherits. Emitting them onto Control is what makes them reachable.
METHOD_SOURCES = {"Control": ("PlaceHolder",)}

# Classes per generated file. Large enough to keep the file count down, small enough
# that reviewing a diff does not mean scrolling through a thousand lines.
CLASSES_PER_FILE = 24

# Python names the shared binders in api_binders.h already define. A generated method
# with one of these names would shadow it (or be shadowed), so they are left to the
# hand-written binding -- which also means the generator must never invent a name that
# collides, and this list is the contract between the two.
SHARED_BINDER_NAMES = {
    "name", "type", "get_parent", "get_window", "is_visible", "set_visible",
    "is_enabled", "set_enabled", "set_mouse_enabled", "set_float", "invalidate",
    "set_attribute", "set_class", "find", "set_tooltip_text", "set_focus",
    "is_focused", "get_pos", "attach_event", "detach", "send_event",
    "add_item", "remove_item", "remove_all_items",
    "text", "get_text", "set_text",
    # Also hand-written, in bind_window.cpp's BindWindowBaseApi / BindWindowTreeApi.
    # Without these the generator would emit a second, identical overload alongside
    # each one.
    "create_wnd", "show_window", "close", "set_window_size", "update_window",
    "post_quit_msg_when_closed", "invalidate_all", "attach_box",
    # And in bind_box_layout.h, which is where the layout handover is handled.
    "get_layout", "reset_layout", "free_layout",
}

GENERATED_NOTICE = """\
// GENERATED by tools/gen_bindings.py -- DO NOT EDIT BY HAND.
//
// Source: dui's control factory (src/Core/WindowBuilder.cpp) and its headers.
// Regenerate with:  python3 tools/gen_bindings.py --dui-src <dui> --out src/gen
"""


@dataclass
class GenContext:
    """Everything the per-class emission needs beyond the class list itself."""

    methods: dict
    control_names: set[str]
    declared_by: dict[str, set[str]]
    hierarchy: object
    bound_names: set[str]      # every class that gets a pybind11 registration
    events: dict[str, list[str]]   # per-class Attach* methods
    shared_event_names: set[str]   # attach_* names Control/WindowBase already bind


@dataclass(frozen=True)
class Binding:
    """One control class, resolved into everything the emitted code needs."""

    control: ControlClass
    base: str | None          # the nearest registered ancestor, or None for Control
    box_methods: tuple[str, ...]   # accessible container methods, [] for non-containers
    box_methods_forbidden: tuple[str, ...]  # present but unusable here
    has_text: bool            # text through the LabelOwner interface
    direct_text: str | None   # binder kind when the class declares its own SetText


# The container methods, and the binder each one maps to. A method dui made
# inaccessible on a class is simply left out of the emitted code.
BOX_METHOD_BINDERS = {
    "AddItem": "BindBoxAddItem",
    "RemoveItem": "BindBoxRemoveItem",
    "RemoveAllItems": "BindBoxRemoveAllItems",
}

BOX_METHOD_NAMES = {
    "AddItem": "add_item",
    "RemoveItem": "remove_item",
    "RemoveAllItems": "remove_all_items",
}

FORBIDDEN_REASON = {
    "AddItem": "dui forbids it here; add nodes through this control's own API",
    "RemoveItem": "dui forbids it here; remove nodes through this control's own API",
    "RemoveAllItems": "dui forbids it here; clear through this control's own API",
}


def _is_accessible(class_name: str, method: str, hierarchy, declared: dict) -> bool:
    """Whether a container method is callable on this class.

    The nearest declaration wins, as in C++ name lookup: a class that re-declares the
    method publicly makes it reachable again, and one that declares it private hides
    the public version further up. TreeView does the latter, under a comment saying it
    is deliberate. Erring towards excluding is the safe direction -- the method simply
    is not bound.
    """
    for klass in [class_name, *hierarchy.ancestor_chain(class_name)]:
        access = declared.get((klass, method))
        if access is not None:
            return access == "public"
    return False


def resolve(classes: list[ControlClass], hierarchy, declared: dict,
            text_declarers: set[str]) -> list[Binding]:
    registered = {c.cxx_name for c in classes}
    bindings = []
    for control in classes:
        if control.cxx_name in HAND_WRITTEN:
            continue
        ancestors = hierarchy.ancestors(control.cxx_name)
        # Box itself is excluded from the generated set, so a class whose ancestor
        # chain reaches Box still needs the container API.
        is_box = "Box" in ancestors
        methods = tuple(
            method
            for method in BOX_METHOD_BINDERS
            if is_box and _is_accessible(control.cxx_name, method, hierarchy, declared)
        )
        forbidden = tuple(
            method
            for method in BOX_METHOD_BINDERS
            if is_box and method not in methods
        )
        bindings.append(
            Binding(
                control=control,
                base=hierarchy.base_of(control.cxx_name, registered),
                box_methods=methods,
                box_methods_forbidden=forbidden,
                has_text=hierarchy.reaches(control.cxx_name, "LabelOwner"),
                # Not a fallback for has_text: the two binders differ because the C++
                # signatures differ, so exactly one of them applies.
                direct_text=_direct_text_style(control.cxx_name, hierarchy, text_declarers),
            )
        )
    return bindings


def _direct_text_style(class_name: str, hierarchy, text_declarers: dict) -> str | None:
    """How to bind text for a class that declares SetText itself, or None.

    Classes reached through LabelOwner are excluded: they have a binder of their own,
    and RichText's SetText returns bool where LabelOwner's returns void, so the two
    cannot share an implementation.
    """
    if hierarchy.reaches(class_name, "LabelOwner"):
        return None
    for declarer, has_to_string in text_declarers.items():
        if hierarchy.reaches(class_name, declarer):
            return "with_tostring" if has_to_string else "set_only"
    return None


def topo_sort(bindings: list[Binding]) -> list[Binding]:
    """Order so that a base is registered before anything deriving from it.

    pybind11 resolves a declared base by looking it up at construction time, so a
    derived class registered first would fail at import.
    """
    by_name = {b.control.cxx_name: b for b in bindings}
    ordered: list[Binding] = []
    placed: set[str] = set()

    def place(binding: Binding, chain: tuple[str, ...] = ()) -> None:
        name = binding.control.cxx_name
        if name in placed or name in chain:
            return
        parent = by_name.get(binding.base) if binding.base else None
        if parent is not None:
            place(parent, chain + (name,))
        if name not in placed:
            ordered.append(binding)
            placed.add(name)

    for binding in bindings:
        place(binding)
    return ordered


def emit_class(binding: Binding, context: "GenContext") -> str:
    control = binding.control
    cxx = control.qualified
    base = f", ui::{binding.base}" if binding.base else ""

    lines = [f"    // {control.type_name}"]
    if binding.base:
        lines.append(f"    //   derives from ui::{binding.base}")
    lines.append("    {")
    lines.append(
        f'        auto cls = NonOwningClass<{cxx}{base}>(m, "{control.type_name}", py::dynamic_attr());'
    )
    lines.append(
        f'        cls.def(py::init(&MakeControl<{cxx}>), py::arg("parent"), '
        f'"Create a {control.type_name}.");'
    )
    lines.append("        BindPlaceholderApi(cls);")
    lines.append("        BindControlApi(cls);")
    for method in binding.box_methods:
        lines.append(f"        {BOX_METHOD_BINDERS[method]}(cls);")
    for method in binding.box_methods_forbidden:
        # Shadowed rather than merely omitted: Python inherits, so without this the
        # base class's binding stays reachable and would dispatch into dui's
        # forbidden override.
        lines.append(
            f'        BindBoxMethodForbidden(cls, "{BOX_METHOD_NAMES[method]}", '
            f'"{FORBIDDEN_REASON[method]}");'
        )
    if binding.has_text:
        lines.append("        BindLabelOwnerApi(cls);")
    if binding.direct_text:
        lines.append("        BindDirectTextApi(cls);")
        if binding.direct_text == "with_tostring":
            lines.append("        BindTextToStringProperty(cls);")

    own = _own_method_lines(binding, context.methods, context.control_names,
                            context.declared_by, context.hierarchy,
                            context.bound_names, context.events,
                            context.shared_event_names)
    if own:
        lines.append("")
        lines.append(f"        // Methods {control.type_name} declares itself -- "
                     f"{len(own) // 6} of them.")
        lines.extend(own)

    extras = EXTRA_BINDER_CALLS.get(control.cxx_name)
    if extras:
        lines.append("")
        lines.append(f"        // Not expressible as a lambda; see {extras} in api_binders.h.")
        lines.append(f"        {extras}(cls);")

    lines.append("    }")
    return "\n".join(lines)


def _own_method_lines(binding: Binding, methods: dict, control_names: set[str],
                      declared_by: dict[str, set[str]], hierarchy,
                      bound_names: set[str], events: dict[str, list[str]],
                      shared_event_names: set[str]) -> list[str]:
    """`cls.def` lines for the methods this class declares itself.

    A method a registered ancestor already declares is left to that ancestor: Python
    inherits it, and binding it again on every class down the chain would be the same
    lambda repeated -- the same reason the events are bound once on Control.
    """
    cxx = binding.control.qualified
    lines: list[str] = []
    seen: set[str] = set()

    # The class's own Attach* binders first: they follow the same inheritance rule as
    # the plain methods, so a class that re-declares one keeps it and the rest are left
    # to whichever ancestor declared them.
    for source in (binding.control.cxx_name,
                   *METHOD_SOURCES.get(binding.control.cxx_name, ())):
        for method in events.get(source, []):
            python_name = camel_to_snake(method)
            if python_name in shared_event_names or python_name in seen:
                continue
            if any(ancestor in bound_names and ancestor in events
                   and method in events[ancestor]
                   for ancestor in hierarchy.ancestor_chain(binding.control.cxx_name)):
                continue
            seen.add(python_name)
            event_label = python_name.removeprefix("attach_").replace("_", " ")
            lines.append(
                f'        BindEventMethod(cls, "{python_name}", &ui::{source}::{method},')
            lines.append(
                f'                        "Handle the {event_label} event on this '
                f'control. Returns an id for detach().");')

    sources = (binding.control.cxx_name, *METHOD_SOURCES.get(binding.control.cxx_name, ()))
    declarations = [d for source in sources for d in methods.get(source, [])]

    for decl in declarations:
        if decl.is_static:
            continue
        python_name = camel_to_snake(decl.name)
        if (python_name in SHARED_BINDER_NAMES or python_name in EXTRA_BOUND_METHODS
                or python_name in seen):
            continue

        # Declared by an ancestor that is itself bound? Leave it there -- but only
        # count ancestors that actually get a registration. PlaceHolder is in
        # Control's chain and is never bound, so leaving these to it would drop them.
        if any(ancestor in declared_by.get(decl.name, set())
               for ancestor in hierarchy.ancestor_chain(binding.control.cxx_name)
               if ancestor in bound_names):
            continue

        returns = ("void" if decl.returns == "void"
                   else convert(decl.returns, control_names, for_return=True))
        if returns is None:
            continue

        # dui reports through out-parameters -- void GetSelectedDataItems(std::vector<size_t>&)
        # -- and Python cannot pass a reference it never gets to see. A trailing
        # non-const vector reference (or pointer) is therefore dropped from the signature
        # and its contents become the return value. That is the same shape bind_utils.cpp
        # gives the file dialogs' out-parameters by hand; doing it here covers the rest.
        declared_params = decl.params
        out_element: str | None = None
        out_native = 0
        if returns in ("void", "bool") and declared_params:
            last_type = declared_params[-1][0].strip()
            if (last_type.startswith("std::vector<") and last_type.endswith(("&", "*"))
                    and not last_type.startswith("const ")):
                # Peel the vector off from the outside in: the trailing reference or
                # pointer first, then the closing angle bracket. Slicing straight to the
                # last character would leave the `>` on, and `PropertyGridGroup*>` is a
                # type no converter knows -- which is how this silently did nothing.
                element = last_type[len("std::vector<"):].rstrip("&*").rstrip(">").strip()
                out_element = convert(element, control_names, for_return=True)
                if out_element is not None:
                    declared_params = declared_params[:-1]
            else:
                # A run of native references -- `void GetSel(int32_t& start, int32_t& end)`.
                # These are the out-parameters pybind11 cannot do in place: a Python int
                # becomes a temporary C++ value and the write is lost, so the call would
                # quietly answer nothing. The class-typed ones (UiRect& and friends) are
                # left alone, because for those pybind11 hands over a reference to the
                # Python object's own instance and the caller *can* read the result back.
                for param_type, _, _ in reversed(declared_params):
                    text = param_type.strip()
                    if text.startswith("const ") or not text.endswith("&"):
                        break
                    if text[:-1].strip() not in NATIVE_TYPE_NAMES:
                        break
                    out_native += 1
                if out_native:
                    declared_params = declared_params[:-out_native]

        params = [convert(t, control_names) for t, _, _ in declared_params]
        if any(p is None for p in params):
            continue

        seen.add(python_name)
        # Every lambda parameter needs a name, not just a type: the body forwards them
        # to the C++ method. dui does not name every parameter in its headers, so a
        # missing one becomes argN -- and the same name is used in the call. Named over
        # the *declared* parameters and then split, so an out-parameter keeps the name
        # dui gave it for the local that stands in for it.
        all_names = [
            name if name and name not in _CPP_KEYWORDS else f"arg{index}"
            for index, (_, name, _) in enumerate(decl.params)
        ]
        argument_names = all_names[:len(declared_params)]
        out_names = all_names[len(declared_params):]
        # The types the locals holding the native out-parameters should have. Taken
        # without the reference: `int32_t& x = 0` is not a thing that compiles.
        out_types = [convert(t.strip()[:-1], control_names, for_return=True)
                     for t, _, _ in decl.params[len(declared_params):]]
        signature = ", ".join(
            ["py::object self"]
            + [f"{param_type} {argument_names[index]}"
               for index, param_type in enumerate(params)]
        )
        call_args = ", ".join(argument_names)
        # A pointer return goes out through Borrow, which yields a py::object rather
        # than the raw pointer, so the lambda's return type has to say so. The
        # out-parameter shapes say so the same way.
        if out_element is not None:
            arrow = "-> py::list "
        elif out_native:
            # A bool return means "was there one": False becomes None, so the answer and
            # the value arrive together instead of the caller having to check separately.
            if returns == "bool":
                arrow = "-> py::object "
            elif out_native == 1:
                arrow = "-> " + out_types[0] + " "
            else:
                arrow = "-> py::tuple "
        elif returns == "void":
            arrow = ""
        elif "*" in returns:
            arrow = "-> py::object "
        else:
            arrow = "-> " + returns + " "

        lines.append(f'        cls.def("{python_name}",')
        lines.append(f"            []({signature}) {arrow}{{")
        # A pointer parameter is checked before use, and a pointer return is handed out
        # through Borrow -- which records the object's liveness token. Returning the
        # raw pointer would leave the object unrecorded, and an unrecorded object
        # reads as dead the moment anything touches it.
        #
        # Only for pointers to dui objects, though. `*` alone would catch a
        # std::vector<size_t>* or a const uint8_t* -- pybind11 materialises those from
        # the Python argument, so RequireAlive would ask about an address the liveness
        # table has never seen and refuse a call that was perfectly good.
        for index, (declared_type, _, _) in enumerate(declared_params):
            if is_bound_object_pointer(declared_type, control_names):
                lines.append(f"                RequireAlive({argument_names[index]});")
        call = f"Live<{cxx}>(self)->{decl.name}({call_args})"
        if out_element is not None:
            # The out-parameter is the last argument, so the call is the same one the
            # C++ signature expects -- only the Python side has lost the parameter.
            lines.append(f"                std::vector<{out_element}> out;")
            call = f"Live<{cxx}>(self)->{decl.name}({', '.join([*argument_names, 'out'])})"
            lines.append(f"                {call};")
            lines.append("                py::list result;")
            lines.append("                for (const auto& element : out) {")
            if "*" in out_element:
                # A pointer element goes through Borrow for the same reason a pointer
                # return does: an unrecorded object reads as dead on first touch.
                lines.append("                    result.append(Borrow(element));")
            else:
                lines.append("                    result.append(py::cast(element));")
            lines.append("                }")
            lines.append("                return result;")
        elif out_native:
            for name, out_type in zip(out_names, out_types):
                # A value-initialised local, not `= 0`. They agree for the arithmetic
                # types, but a std::string out-parameter would be built from a null
                # char* -- which compiles with a warning and is undefined at runtime.
                lines.append(f"                {out_type} {name}{{}};")
            call = (f"Live<{cxx}>(self)->{decl.name}"
                    f"({', '.join([*argument_names, *out_names])})")
            if returns == "bool":
                lines.append(f"                if (!{call}) {{")
                lines.append("                    return py::none();")
                lines.append("                }")
                if out_native == 1:
                    lines.append(f"                return py::cast({out_names[0]});")
                else:
                    lines.append("                return py::make_tuple("
                                 f"{', '.join(out_names)});")
            elif out_native == 1:
                lines.append(f"                {call};")
                lines.append(f"                return {out_names[0]};")
            else:
                lines.append(f"                {call};")
                lines.append("                return py::make_tuple("
                             f"{', '.join(out_names)});")
        elif returns == "void":
            lines.append(f"                {call};")
        elif "*" in returns:
            lines.append(f"                return Borrow({call});")
        else:
            lines.append(f"                return {call};")
        lines.append("            },")

        # A default only when it can be written in Python. Anything else -- a
        # constructor call, a container literal -- is left for the caller to supply
        # rather than translated wrongly.
        keywords = []
        for index, (name, (_, _, default)) in enumerate(zip(argument_names,
                                                           declared_params)):
            if name.startswith("arg"):
                continue
            python_default = _python_default(default, params[index])
            keywords.append(f'py::arg("{name}"){python_default}')
        if keywords:
            lines.append("            " + ", ".join(keywords) + ",")
        if out_element is not None or out_native:
            lines.append(f'            "Calls {decl.name}; dui reports through out-'
                         f'parameters, so the result is the return value.");')
        else:
            lines.append(f'            "Calls {decl.name}.");')

    return lines


def _python_default(cxx_default: str | None, param_type: str = "") -> str:
    """` = <value>` for py::arg, or empty when the default cannot be expressed.

    Literals are translated directly. A qualified enumerator is translated too, but
    only when the parameter's own type converted -- the emitter has to hand pybind11 a
    value it can cast, and a default whose enum was never registered would raise at
    *import*, not at the call, which is a much worse failure.

    Anything else -- a constructor call, a container literal -- is left out, which makes
    the argument required rather than defaulted. That is the honest failure: a wrong
    default would be silently wrong for every call that omitted it.
    """
    if not cxx_default:
        return ""
    text = cxx_default.strip()
    # C++ spellings, not Python ones: py::arg's operator= takes a bool, so `= true`
    # is right and `= True` would not compile.
    if text == "true":
        return " = true"
    if text == "false":
        return " = false"
    if text == "nullptr":
        # None becomes a null pointer for a dui object, but not for a container or a byte
        # buffer: those go through casters with no None case, so a default of None makes
        # every call that omitted the argument a TypeError. A required argument is better
        # than a default nobody can pass.
        if param_type.startswith("ui::") and "*" in param_type:
            return " = py::none()"
        return ""
    if text == '""':
        return ' = ""'
    if re.fullmatch(r"-?\d+(\.\d+)?[fF]?", text):
        return f" = {text.rstrip('fF')}"
    if re.fullmatch(r'"[^"]*"', text):
        return f" = {text}"
    # A qualified enumerator, e.g. DateTime::EditFormat::kDateCalendar on a parameter
    # whose type converted to ui::DateTime::EditFormat. Matching the prefix against the
    # converted type is what keeps this from reaching an enum that has no registration.
    if "::" in text and param_type.startswith("ui::") and text.startswith(param_type[4:] + "::"):
        return f" = ui::{text}"
    # A default-constructed container, which is how dui spells "no list given":
    # `const std::vector<FileDialog::FileType>& fileTypes = std::vector<FileDialog::FileType>()`.
    # An empty Python list converts to precisely that, so the argument stops being
    # required -- which is the difference between add_file_property being callable with
    # the three arguments that matter and needing all nine.
    if re.fullmatch(r"std::vector<.*>\(\s*\)", text) and "std::vector<" in param_type:
        return " = py::list()"
    return ""


_CPP_KEYWORDS = {
    "and", "or", "not", "xor", "class", "delete", "new", "operator", "template",
    "this", "true", "false", "default", "register", "typename", "export", "int",
    "bool", "float", "double", "char", "void", "long", "short", "signed", "unsigned",
    "break", "case", "const", "continue", "else", "for", "if", "return", "switch",
    "while", "do", "struct", "union", "enum", "typedef", "static", "virtual",
    "namespace", "using", "try", "catch", "throw", "typeid", "sizeof",
}


def emit_chunk(index: int, bindings: list[Binding], context: "GenContext") -> str:
    names = ", ".join(b.control.type_name for b in bindings)
    body = "\n\n".join(emit_class(b, context) for b in bindings)
    return (
        f"{GENERATED_NOTICE}\n"
        f"//\n"
        f"// {names}\n"
        f"\n"
        f'#include "pydui.h"\n'
        f"\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        f"void BindGenerated{index:02d}(py::module_& m)\n"
        f"{{\n"
        f"{body}\n"
        f"}}\n"
        f"\n"
        f"}} // namespace pydui\n"
    )


def emit_asserts(bindings: list[Binding]) -> str:
    """Compile-time check that each declared base really is the nearest one.

    A base that is merely *an* ancestor still compiles -- but it silently flattens the
    Python hierarchy, and a method declared on the class in between disappears from
    the derived type. That failure is invisible at runtime, so it is checked here.
    """
    names = ", ".join(
        f"ui::{b.control.cxx_name}" for b in sorted(bindings, key=lambda b: b.control.cxx_name)
    )
    checks = []
    for binding in bindings:
        if binding.base is None:
            continue
        checks.append(
            f"static_assert(!pydui::kHasRegisteredIntermediate<ui::{binding.control.cxx_name}, "
            f"ui::{binding.base}>,\n"
            f'              "a registered control sits between {binding.control.cxx_name} '
            f'and its declared base {binding.base}");'
        )

    joined = "\n".join(checks)
    return (
        f"{GENERATED_NOTICE}\n"
        f"\n"
        f"#pragma once\n"
        f"\n"
        f"#include <dui/dui.h>\n"
        f"\n"
        f"#include <tuple>\n"
        f"#include <type_traits>\n"
        f"\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        f"/** Every generated control type, as a list to fold over. */\n"
        f"using RegisteredControls = std::tuple<{names}>;\n"
        f"\n"
        f"inline RegisteredControls* const kRegistered = nullptr;\n"
        f"\n"
        f"/** Whether some registered class sits strictly between Derived and Base.\n"
        f" *\n"
        f" * Unpacked through the tuple rather than over a pointer to one: a `const`\n"
        f" * pointer is not usable in a constant expression, so passing kRegistered to a\n"
        f" * constexpr function would not compile.\n"
        f" */\n"
        f"template <class Derived, class Base, class Tuple>\n"
        f"struct HasRegisteredIntermediate;\n"
        f"\n"
        f"template <class Derived, class Base, class... All>\n"
        f"struct HasRegisteredIntermediate<Derived, Base, std::tuple<All...>>\n"
        f"    : std::bool_constant<((std::is_base_of_v<Base, All> && std::is_base_of_v<All, Derived>\n"
        f"                           && !std::is_same_v<All, Base>\n"
        f"                           && !std::is_same_v<All, Derived>) || ...)>\n"
        f"{{}};\n"
        f"\n"
        f"template <class Derived, class Base>\n"
        f"inline constexpr bool kHasRegisteredIntermediate =\n"
        f"    HasRegisteredIntermediate<Derived, Base, RegisteredControls>::value;\n"
        f"\n"
        f"{joined}\n"
        f"\n"
        f"}} // namespace pydui\n"
    )


def _drop_unimplemented(control_events, window_events, library: Path):
    """Filter out binders dui declares but never defines.

    An inline binder is defined in the header and has no archive symbol, so only the
    out-of-line ones are checked against the symbol table. Two window binders fail that
    check in the current dui: AttachWindowDisplayScaleChangedMsg and
    AttachWindowDisplayResolutionChangedMsg. Binding them produces a module that
    imports with a "symbol not found" error, so they are left out and reported.
    """
    out_of_line = [name for name, inline in [*control_events, *window_events] if not inline]
    implemented = read_defined_methods(library, out_of_line)

    def keep(methods):
        kept, skipped = [], []
        for name, inline in methods:
            if inline or name in implemented:
                kept.append(name)
            else:
                skipped.append(name)
        return kept, skipped

    kept_control, skipped_control = keep(control_events)
    kept_window, skipped_window = keep(window_events)
    for missing in [*skipped_control, *skipped_window]:
        print(f"  note: {missing} is declared in a header but never defined; skipping")
    return kept_control, kept_window


def emit_events(control_methods: list[str], window_methods: list[str]) -> str:
    """The event binders, as two template functions.

    Templated on the class_ type rather than fixed to one, because the same function is
    called on Control and on WindowBase, whose pybind11 classes differ in their holder
    and base arguments.
    """

    def one(cxx_class: str, method: str) -> str:
        python_name = camel_to_snake(method)
        event = python_name.removeprefix("attach_")
        return (
            f'    BindEventMethod(cls, "{python_name}", &{cxx_class}::{method},\n'
            f'                    "Register a handler for the \'{event}\' event. "\n'
            f'                    "Return True from it to mark the event handled. "\n'
            f'                    "Returns an id for detach().");'
        )

    control_body = "\n".join(one("ui::Control", m) for m in control_methods)
    window_body = "\n".join(one("ui::WindowBase", m) for m in window_methods)

    return (
        f"{GENERATED_NOTICE}\n"
        f"//\n"
        f"// {len(control_methods)} control events, {len(window_methods)} window events.\n"
        f"\n"
        f"#pragma once\n"
        f"\n"
        f'#include "api_binders.h"\n'
        f"\n"
        f"#include <dui/dui.h>\n"
        f"\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        f"/** The events every control raises. Bound on Control, inherited by all 95. */\n"
        f"template <class T, class... Options>\n"
        f"void BindControlEvents(py::class_<T, Options...>& cls)\n"
        f"{{\n"
        f"{control_body}\n"
        f"}}\n"
        f"\n"
        f"/** The events a window raises. Bound on WindowBase, inherited by every window. */\n"
        f"template <class T, class... Options>\n"
        f"void BindWindowEvents(py::class_<T, Options...>& cls)\n"
        f"{{\n"
        f"{window_body}\n"
        f"}}\n"
        f"\n"
        f"}} // namespace pydui\n"
    )


def emit_hand_registered_methods(methods: dict, control_names: set[str],
                        declared_by: dict[str, set[str]], hierarchy,
                        events: dict[str, list[str]],
                        shared_event_names: set[str]) -> str:
    """Methods of the hand-registered classes, as one template function each.

    Templated on the class_ type because these classes are registered with different
    holder and base arguments, and a plain function would have to name one.
    """
    bound_names = set(HAND_REGISTERED) | set(EXTRA_REGISTERED_CLASSES)

    def body(class_name: str) -> str:
        # The same Binding shape _own_method_lines expects; none of these classes is in
        # the control factory, so one is built here to reuse the emission.
        binding = Binding(
            control=ControlClass(type_name=class_name, cxx_name=class_name),
            base=None, box_methods=(), box_methods_forbidden=(),
            has_text=False, direct_text=None,
        )
        return "\n".join(_own_method_lines(binding, methods, control_names,
                                           declared_by, hierarchy, bound_names,
                                           events, shared_event_names))

    blocks = []
    for class_name in (*HAND_REGISTERED, *EXTRA_REGISTERED_CLASSES):
        emitted = body(class_name)
        count = emitted.count("cls.def(")
        blocks.append(
            f"/** {class_name}: {count} methods it declares itself. */\n"
            f"template <class T, class... Options>\n"
            f"void Bind{class_name}OwnMethods(py::class_<T, Options...>& cls)\n"
            f"{{\n{emitted}\n}}"
        )

    return (
        f"{GENERATED_NOTICE}\n"
        f"//\n"
        f"// The window classes' own methods. Bound on the class that declares them and\n"
        f"// inherited from there, the same way the control methods are.\n"
        f"\n"
        f"#pragma once\n"
        f"\n"
        f'#include "api_binders.h"\n'
        f"\n"
        f"#include <dui/dui.h>\n"
        f"\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        + "\n\n".join(blocks) +
        f"\n\n}} // namespace pydui\n"
    )


def emit_event_type(values: list[tuple[str, str]]) -> str:
    """The 130-odd EventType enumerators, as a pybind11 enum.

    Generated rather than hand-written because of the count, and because the names are
    dui's: kEventClick becomes EventType.Click, matching how the event-name table and
    the attach_* binders already spell things.
    """
    entries = []
    for name, value in values:
        # kEventClick -> Click, kWindowCreateMsg -> WindowCreateMsg
        prefix = re.match(r"^k(Event|Window)", name)
        member = re.sub(r"^k(Event|Window)", "", name)
        if not member or not re.fullmatch(r"\w+", member):
            continue
        if keyword.iskeyword(member):
            # A keyword cannot follow a dot, so kEventNone would have been registered
            # under a name no caller could write -- `EventType.None` is a SyntaxError,
            # and only getattr could have reached it. Renamed to the reading dui gives
            # it: no event, which is the value a control message starts from.
            member = "No" + (prefix.group(1) if prefix else "Value")
        entries.append(f'        .value("{member}", ui::{name})')

    return (
        f"{GENERATED_NOTICE}\n"
        f"//\n"
        f"// {len(entries)} EventType enumerators.\n"
        f"\n"
        f"#pragma once\n"
        f"\n"
        f"#include <pybind11/pybind11.h>\n"
        f"\n"
        f"#include <dui/dui.h>\n"
        f"\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        f"namespace py = pybind11;\n"
        f"\n"
        f"inline void BindEventType(py::module_& m)\n"
        f"{{\n"
        f'    py::enum_<ui::EventType>(m, "EventType", "Every event dui can raise, "\n'
        f'                            "control and window alike.")\n'
        + "\n".join(entries) + ";\n"
        f"}}\n"
        f"\n"
        f"}} // namespace pydui\n"
    )


def emit_register_all(chunk_count: int) -> str:
    # Each chunk is its own translation unit, so the entry points need declaring
    # before they can be called from here.
    declarations = "\n".join(
        f"void BindGenerated{index:02d}(py::module_& m);" for index in range(chunk_count)
    )
    calls = "\n".join(f"    BindGenerated{index:02d}(m);" for index in range(chunk_count))
    return (
        f"{GENERATED_NOTICE}\n"
        f"\n"
        f"#pragma once\n"
        f"\n"
        f"#include <pybind11/pybind11.h>\n"
        f"\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        f"{declarations}\n"
        f"\n"
        f"void RegisterGeneratedControls(py::module_& m);\n"
        f"\n"
        f"}} // namespace pydui\n"
        f"\n"
        f"// Implementation, included into module.cpp's translation unit.\n"
        f"namespace pydui\n"
        f"{{\n"
        f"\n"
        f"void RegisterGeneratedControls(py::module_& m)\n"
        f"{{\n"
        f"{calls}\n"
        f"}}\n"
        f"\n"
        f"}} // namespace pydui\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dui-src", type=Path, required=True, help="dui source tree")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--platform", default="macos",
                        choices=["macos", "win", "x11", "wayland"],
                        help="which DUI_BUILD_FOR_* branch to parse")
    parser.add_argument("--dui-lib", type=Path, default=None,
                        help="libdui.a, used to confirm declared methods are implemented")
    parser.add_argument("--check", action="store_true",
                        help="fail if the files on disk differ from what would be generated")
    args = parser.parse_args()

    dui_library = args.dui_lib or (args.dui_src / "build/lib/libdui.a")
    if not dui_library.exists():
        raise SystemExit(f"dui library not found: {dui_library} (pass --dui-lib)")

    macros = read_macros(args.dui_src / "include/dui/dui_defs.h")
    classes = read_factory(args.dui_src / "src/Core/WindowBuilder.cpp", macros)
    hierarchy = read_hierarchy(args.dui_src / "include/dui")
    declared = read_declared_access(args.dui_src / "include/dui")

    bindings = resolve(classes, hierarchy, declared,
                       read_text_declarations(args.dui_src / "include/dui"))
    ordered = topo_sort(bindings)
    chunks = [ordered[i : i + CLASSES_PER_FILE] for i in range(0, len(ordered), CLASSES_PER_FILE)]

    # Only the headers the target platform actually compiles: dui selects whole
    # implementations per platform, and the alternatives are not in this build.
    include_root = args.dui_src / "include"
    platform_macros = {f"DUI_BUILD_FOR_{args.platform.upper()}"}
    headers = reachable_headers(include_root, include_root / "dui/dui.h", platform_macros)
    methods = read_method_declarations(include_root / "dui", headers, platform_macros)
    declared_by: dict[str, set[str]] = {}
    for class_name, decls in methods.items():
        for decl in decls:
            declared_by.setdefault(decl.name, set()).add(class_name)

    # The factory's classes plus the hand-registered sub-objects. convert() accepts a
    # pointer only to a class it knows about, so a method returning a
    # PropertyGridGroup* stays skipped until that name is in here -- which is the whole
    # reason PropertyGrid had no Add*Property methods despite the classes being written.
    control_names = {c.cxx_name for c in classes} | set(EXTRA_REGISTERED_CLASSES)
    events = read_class_event_methods(include_root / "dui", headers, platform_macros)
    shared_event_names = {camel_to_snake(m)
                          for m, _ in read_event_methods(include_root / "dui/Core/Control.h")
                          + read_event_methods(include_root / "dui/Core/WindowBase.h")}

    context = GenContext(
        methods=methods, control_names=control_names, declared_by=declared_by,
        hierarchy=hierarchy, events=events, shared_event_names=shared_event_names,
        bound_names=control_names | set(HAND_REGISTERED),)

    outputs: dict[str, str] = {}
    for index, chunk in enumerate(chunks):
        outputs[f"bind_generated_{index:02d}.cpp"] = emit_chunk(index, chunk, context)
    outputs["base_asserts.h"] = emit_asserts(ordered)
    outputs["register_all.inc"] = emit_register_all(len(chunks))
    control_events = read_event_methods(args.dui_src / "include/dui/Core/Control.h")
    window_events = read_event_methods(args.dui_src / "include/dui/Core/WindowBase.h")
    control_events, window_events = _drop_unimplemented(
        control_events, window_events, dui_library)
    outputs["bind_events.h"] = emit_events(control_events, window_events)
    outputs["bind_event_type.h"] = emit_event_type(
        read_enum_values(args.dui_src / "include/dui/dui_defs.h", "EventType"))
    outputs["bind_hand_registered_methods.h"] = emit_hand_registered_methods(
        methods, control_names, declared_by, hierarchy, events,
        shared_event_names)

    args.out.mkdir(parents=True, exist_ok=True)
    stale: list[str] = []
    for name, content in outputs.items():
        path = args.out / name
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(name)
            continue
        path.write_text(content, encoding="utf-8")

    if args.check:
        if stale:
            print(
                "generated bindings are out of date: " + ", ".join(stale) +
                "\nrun: python3 tools/gen_bindings.py --dui-src "
                f"{args.dui_src} --out {args.out}",
                file=sys.stderr,
            )
            return 1
        print(f"generated bindings are up to date ({len(outputs)} files)")
        return 0

    print(f"wrote {len(outputs)} files to {args.out}: {len(ordered)} control classes")
    print(f"  full container API: {sum(1 for b in ordered if len(b.box_methods) == 3)}")
    print(f"  partial container API: "
          f"{sum(1 for b in ordered if 0 < len(b.box_methods) < 3)}")
    print(f"  with text:  {sum(1 for b in ordered if b.has_text)}")
    print(f"  direct text: {sum(1 for b in ordered if b.direct_text)} "
          f"({sum(1 for b in ordered if b.direct_text == 'with_tostring')} readable)")
    print(f"  events:     {len(control_events)} control, {len(window_events)} window")
    own = sum(len(_own_method_lines(b, context.methods, context.control_names,
                                    context.declared_by, context.hierarchy,
                                    context.bound_names, context.events,
                                    context.shared_event_names))
              for b in ordered) // 6
    print(f"  own methods: {own}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
