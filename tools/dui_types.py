"""Which C++ types a generated binding can accept, and what they become.

Binding every public method of every control means handling the ~130 distinct types
dui uses in signatures. Most are trivial -- a bool, an int, a string. The rest fall
into three groups:

  * types pybind11 converts on its own, passed through unchanged;
  * dui types the bindings register (bound in src/bind_types.cpp), qualified and
    passed by const reference where dui does;
  * everything else, which is skipped.

The third group is the point of this module. A method whose signature mentions
`CHARFORMAT2W`, `std::wstring` or `std::map<...>` cannot be bound without writing a
converter for a type no Python caller could construct anyway, so it is left out -- and
*reported*, so the gap is visible rather than silent.
"""

from __future__ import annotations

# pybind11 has casters for these already.
NATIVE = {
    "bool", "int", "int32_t", "uint32_t", "uint8_t", "int8_t", "int16_t", "uint16_t",
    "int64_t", "uint64_t", "size_t", "float", "double", "std::string",
    # A single byte of a UTF-8 string -- dui uses it for a separator character, which is
    # one character on every platform here, so pybind11's char caster is already right.
    # std::wstring's twin is deliberately absent: these bindings are UTF-8 throughout.
    "std::string::value_type",
}

# Registered as pybind11 classes in src/bind_types.cpp. Qualified ui:: on the way out,
# since the generated code names types fully.
VALUE_TYPES = {
    "UiRect", "UiSize", "UiPoint", "UiMargin", "UiPadding", "UiFixedInt",
    "UiPointF", "UiSize64", "UiColor",
    "UiRectF", "UiFixedSize", "UiEstSize", "UiEstInt", "UiFont",
    "UiFixedIntType", "UiEstIntType",
    "HorAlignType", "VerAlignType", "CursorType", "ControlStateType",
    "LayoutType", "EventType", "AnimationType", "EasingFunctionType",
    "ListCtrlType", "ListCtrlSubItemSortFlag", "RenderBackendType",
    "VirtualDirectoryType", "ModifierKey", "EstimateImageType", "StateImageType",
    "AnimationImagePos", "ColorAdjustMode",
    # Registered in bind_propertygrid.cpp, with the grid it belongs to.
    "PropertyGridPropertyType",
    # A path, registered in bind_utils.cpp. Taken by const reference like the rest.
    "FilePath",
    # Also bind_utils.cpp. Qualified because it is nested in FileDialog; registered so
    # that a std::vector<FileDialog::FileType> parameter can convert.
    "FileDialog::FileType",
    # The list control's data structs, from bind_listctrl.cpp. Registering ListCtrl for
    # its sub-objects is not enough: the accessors that matter most -- InsertColumn,
    # SetSubItemData, SetDataItemData -- take one of these, so until they were here the
    # whole data API stayed skipped.
    "ListCtrlColumn", "ListCtrlItemData", "ListCtrlSubItemData",
    "ListCtrlCompareParam", "ListCtrlSubItemData2",
}

# Registered as pybind11 classes in bind_layout.cpp. Like the controls these travel as
# pointers, since a layout belongs to whichever container installed it.
LAYOUT_TYPES = {
    "Layout", "HLayout", "VLayout", "GridLayout",
    "HFlowLayout", "VFlowLayout", "HTileLayout", "VTileLayout",
}

# Enums declared inside a class. Kept separate from VALUE_TYPES because that set is
# matched against the stripped base name, and the "::" check below would reject these
# before the lookup happened.
#
# A dict, not a set, because a nested enum is spelled two ways. Outside the owning class
# dui qualifies it (`SetShadowType(Shadow::ShadowType)` in Window.h), but inside it the
# enum is in scope and dui writes it bare (`SetEditFormat(EditFormat)` in DateTime.h).
# The bare spelling is the common case and the one that silently produced nothing: the
# name alone does not say which class it belongs to, so it cannot be resolved by rule,
# only by this table. The value is always the fully qualified name, which is what the
# generated code has to spell.
NESTED_ENUMS = {
    "Shadow::ShadowType": "Shadow::ShadowType",
    "UiFixedInt::Type": "UiFixedInt::Type",
    "DateTime::EditFormat": "DateTime::EditFormat",
    "EditFormat": "DateTime::EditFormat",
    "Combo::ComboType": "Combo::ComboType",
    "ComboType": "Combo::ComboType",
    "TabBox::FadeSwitchType": "TabBox::FadeSwitchType",
    "FadeSwitchType": "TabBox::FadeSwitchType",
    "ListCtrlHeaderItem::SortMode": "ListCtrlHeaderItem::SortMode",
    "SortMode": "ListCtrlHeaderItem::SortMode",
}

# Registered because they are entries in dui's own control factory, so a pointer to one
# is just another object pybind11 knows how to pass.
CONTROL_TYPES = {
    "Control", "Box", "Window", "WindowBase", "WindowImplBase",
}

# Explicitly refused, with the reason, so a skip report says something useful.
REFUSED = {
    "std::wstring": "wide strings: these bindings are UTF-8 throughout",
    "const std::wstring": "wide strings: these bindings are UTF-8 throughout",
    "WPARAM": "platform message parameter, meaningless from Python",
    "LPARAM": "platform message parameter, meaningless from Python",
    "DWORD": "Windows-only type",
    "UINT": "Windows-only type",
    "IRender": "internal rendering interface",
    "EventCallback": "bound as attach_* methods instead",
    "EventCallbackID": "bound as attach_* methods instead",
    "StdClosure": "a C++ closure; use post_to_ui instead",
    "EventArgs": "passed to handlers, not taken by setters",
}


def _strip(cxx_type: str) -> tuple[str, str, str]:
    """(base name, leading decoration, trailing * and &).

    The suffix is kept verbatim because a reference and a pointer are not
    interchangeable here: dui writes `const UiSize&` far more often than `UiSize*`, and
    turning the first into the second does not compile.
    """
    decoration = ""
    text = cxx_type.strip()
    while True:
        if text.startswith("const "):
            text = text[6:].strip()
            decoration += "const "
        elif text.startswith("class ") or text.startswith("struct "):
            text = text.split(" ", 1)[1].strip()
        elif text.startswith("enum "):
            text = text[5:].strip()
        else:
            break
    suffix = ""
    while text.endswith("*") or text.endswith("&"):
        suffix = text[-1] + suffix
        text = text[:-1].strip()
    return text, decoration, suffix


def convert(cxx_type: str, control_names: set[str], *, for_return: bool = False) -> str | None:
    """The C++ type to use in a generated binding, or None to skip the method.

    `control_names` is the set of dui control class names, so a pointer to any of them
    is accepted; they are all registered by the time these bindings run.

    `for_return` matters for value types. A parameter declared by value is best taken
    as a const reference -- pybind11 converts either way and the reference copies less.
    A *return* declared by value must stay by value: `UiMargin GetX()` bound as
    `const ui::UiMargin&` hands back a reference to the temporary the call produced,
    which the compiler flags and which pybind11 would then copy from.
    """
    base, decoration, suffix = _strip(cxx_type)
    if not base:
        return None
    is_pointer = "*" in suffix

    # The known names are matched first, and exactly. Testing for "::" as a way of
    # spotting qualified types would otherwise reject std::string itself, which is the
    # single most common parameter type in the whole API.
    if base in NATIVE:
        # Whatever dui wrote: pybind11 handles value, const& and rvalue alike.
        return f"{decoration}{base}{suffix}" if suffix else base

    if cxx_type.strip() in NESTED_ENUMS:
        # Bound as a pybind11 enum under ui::; spelled in full because the generated
        # code names types fully. The table resolves a bare spelling to its owner.
        return f"ui::{NESTED_ENUMS[cxx_type.strip()]}"

    if base in VALUE_TYPES:
        if for_return:
            # Keep exactly what was declared: by value stays by value. Const-ness on a
            # returned reference is preserved too, since dui has getters that hand back
            # a reference to their own state.
            return f"{decoration}ui::{base}{suffix}"
        # A parameter. Const-ness is preserved rather than assumed: dui has
        # out-parameters like `GetChildWindowRect(UiRect& rect)`, and passing a const
        # reference there does not compile. A by-value declaration becomes a const
        # reference, which pybind11 converts the same way and copies less.
        qualifier = "const " if decoration or not suffix else ""
        return f"{qualifier}ui::{base}{suffix or '&'}"

    if base in LAYOUT_TYPES:
        # Non-owning either way: a layout is owned by the container that installed it,
        # so a pointer in is borrowed and a pointer out is borrowed too.
        return f"ui::{base}*" if is_pointer else None

    if base in CONTROL_TYPES or base in control_names:
        # A registered pybind11 class. Pointers only: dui never takes a control by value.
        return f"ui::{base}*" if is_pointer else None

    # A std::vector parameter. pybind11's stl.h turns a Python list into one, provided
    # the element type is something it can convert -- so the element is converted first
    # and the vector is accepted only if that succeeded. for_return is what asks for the
    # element *by value*: `std::vector<const ui::UiRect&>` would not compile, and a
    # const-qualified element type is exactly what the parameter path would have given.
    #
    # The vector keeps the const-ness it had. Most of dui's are non-const
    # out-parameters, and binding one as a const reference would not compile.
    if base.startswith("std::vector<") and base.endswith(">"):
        element = convert(base[len("std::vector<"):-1], control_names, for_return=True)
        if element is None:
            return None
        if for_return:
            # Exactly what was declared. A by-value vector stays by value: appending a
            # reference here would declare `std::vector<T>&` for a call that returns a
            # temporary, which binds a reference nothing owns.
            return f"{decoration}std::vector<{element}>{suffix}"
        return f"{decoration}std::vector<{element}>{suffix or '&'}"

    return None


def is_bound_object_pointer(cxx_type: str, control_names: set[str]) -> bool:
    """Whether this parameter is a pointer to a dui object the liveness table tracks.

    Only those may be handed to RequireAlive, which asks GuardTable whether the address
    was ever recorded -- and GuardTable answers *no* for an address it was never told
    about. A `std::vector<size_t>*` or a `const uint8_t*` is not a dui object and never
    was recorded, so checking one refuses every call with a DeadObjectError naming an
    object that was never destroyed.
    """
    base, _, suffix = _strip(cxx_type)
    if "*" not in suffix:
        return False
    return base in CONTROL_TYPES or base in control_names or base in LAYOUT_TYPES


def refusal_reason(cxx_type: str, control_names: set[str]) -> str:
    """Why a type could not be converted, for the skip report."""
    base, _, _ = _strip(cxx_type)
    if base in REFUSED:
        return REFUSED[base]
    if "<" in cxx_type:
        return "template or container type"
    if "::" in cxx_type:
        return "nested or qualified type"
    if base in REFUSED or base in {"void"}:
        return REFUSED.get(base, "unsupported")
    return "no converter"
