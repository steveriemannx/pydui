// Bindings for the property grid's row classes.
//
// The registrations are here; the methods are generated. Each class calls into the
// Bind<Class>OwnMethods template the generator emits into gen/, which is the same split
// the window classes use (see bind_window.cpp): a class dui's control factory does not
// build has no generated registration, but its own declarations are still worth
// generating rather than hand-writing, because a caller reads a group's name through
// them.
//
// Registering these is also what makes PropertyGrid's own methods convertible at all.
// AddGroup and the ten Add*Property overloads return a pointer to one of these classes,
// and the generator refuses a method whose return type it does not know -- so before
// these existed, the whole of PropertyGrid's data API was skipped.
//
// Most of these deliberately have no Python constructor. A group or a property is made
// by the grid that owns it (AddGroup, AddTextProperty, ...), which also puts it in the
// tree; constructing one free-standing would produce an item belonging to nothing. That
// is also why they are listed in python/dui/__init__.py's _EXTRA_CLASSES rather than
// left to the issubclass sweep: they are reachable through the grid, not through
// create_by_name.

#include "pydui.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include "gen/bind_hand_registered_methods.h"

namespace pydui
{

namespace py = pybind11;

namespace
{

/** Register one row class under its C++ base, with its generated methods.
 *
 * `bind_own` is a generic lambda rather than a template argument: the generated
 * Bind*OwnMethods functions are templated on the exact class_ type, and the holder
 * NonOwningClass adds is not something a call site can spell. Letting the lambda deduce
 * it is what keeps these registrations to one line each.
 */
template <class T, class Base, class BindOwn>
void BindGridItem(py::module_& m, const char* name, const char* doc, BindOwn bind_own)
{
    auto cls = NonOwningClass<T, Base>(m, name, doc);
    BindPlaceholderApi(cls);
    BindControlApi(cls);
    bind_own(cls);
}

} // namespace

void BindPropertyGrid(py::module_& m)
{
    // Which kind of editor a row uses. A plain enum at ui:: scope, so the enumerators
    // are ui::PropertyGridPropertyType::kText. Registered here rather than in
    // bind_types.cpp for the same reason TrayIconMessageType is registered in
    // bind_utils.cpp: the general-purpose types live there, a feature's own type lives
    // with the feature.
    py::enum_<ui::PropertyGridPropertyType>(m, "PropertyGridPropertyType",
                                            "Which editor a property row uses.")
        .value("NoType", ui::PropertyGridPropertyType::kNone)
        .value("Text", ui::PropertyGridPropertyType::kText)
        .value("Combo", ui::PropertyGridPropertyType::kCombo)
        .value("Font", ui::PropertyGridPropertyType::kFont)
        .value("FontSize", ui::PropertyGridPropertyType::kFontSize)
        .value("Color", ui::PropertyGridPropertyType::kColor)
        .value("DateTime", ui::PropertyGridPropertyType::kDateTime)
        .value("IPAddress", ui::PropertyGridPropertyType::kIPAddress)
        .value("HotKey", ui::PropertyGridPropertyType::kHotKey)
        .value("File", ui::PropertyGridPropertyType::kFile)
        .value("Directory", ui::PropertyGridPropertyType::kDirectory)
        .value("Custom", ui::PropertyGridPropertyType::kCustom);

    // Base classes first: pybind11 resolves a declared base by looking it up, so
    // registering a derived one before its parent fails.
    BindGridItem<ui::PropertyGridGroup, ui::TreeNode>(
        m, "PropertyGridGroup",
        "A group of properties. Created by PropertyGrid.add_group().",
        [](auto& cls) { BindPropertyGridGroupOwnMethods(cls); });

    BindGridItem<ui::PropertyGridProperty, ui::TreeNode>(
        m, "PropertyGridProperty",
        "Base of the property rows. Created by the grid's add_*_property methods.",
        [](auto& cls) { BindPropertyGridPropertyOwnMethods(cls); });

    BindGridItem<ui::PropertyGridTextProperty, ui::PropertyGridProperty>(
        m, "PropertyGridTextProperty", "A property edited as text.",
        [](auto& cls) { BindPropertyGridTextPropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridComboProperty, ui::PropertyGridProperty>(
        m, "PropertyGridComboProperty", "A property chosen from a dropdown.",
        [](auto& cls) { BindPropertyGridComboPropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridColorProperty, ui::PropertyGridProperty>(
        m, "PropertyGridColorProperty", "A property holding a colour.",
        [](auto& cls) { BindPropertyGridColorPropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridDateTimeProperty, ui::PropertyGridProperty>(
        m, "PropertyGridDateTimeProperty", "A property holding a date and time.",
        [](auto& cls) { BindPropertyGridDateTimePropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridIPAddressProperty, ui::PropertyGridProperty>(
        m, "PropertyGridIPAddressProperty", "A property holding an IP address.",
        [](auto& cls) { BindPropertyGridIPAddressPropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridHotKeyProperty, ui::PropertyGridProperty>(
        m, "PropertyGridHotKeyProperty", "A property holding a hot key.",
        [](auto& cls) { BindPropertyGridHotKeyPropertyOwnMethods(cls); });

    BindGridItem<ui::PropertyGridFontProperty, ui::PropertyGridComboProperty>(
        m, "PropertyGridFontProperty", "A property choosing a font.",
        [](auto& cls) { BindPropertyGridFontPropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridFontSizeProperty, ui::PropertyGridComboProperty>(
        m, "PropertyGridFontSizeProperty", "A property choosing a font size.",
        [](auto& cls) { BindPropertyGridFontSizePropertyOwnMethods(cls); });

    BindGridItem<ui::PropertyGridFileProperty, ui::PropertyGridTextProperty>(
        m, "PropertyGridFileProperty", "A property holding a file path.",
        [](auto& cls) { BindPropertyGridFilePropertyOwnMethods(cls); });
    BindGridItem<ui::PropertyGridDirectoryProperty, ui::PropertyGridTextProperty>(
        m, "PropertyGridDirectoryProperty", "A property holding a directory path.",
        [](auto& cls) { BindPropertyGridDirectoryPropertyOwnMethods(cls); });
}

} // namespace pydui
