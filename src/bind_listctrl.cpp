// Bindings for the list control's data model, its header, and its pooled rows.
//
// ListCtrl itself is a factory control, so its ~180 accessors are generated. What is
// here is everything those accessors talk about: the structs a caller fills in
// (ListCtrlColumn, ListCtrlItemData, ListCtrlSubItemData), and the sub-objects the
// control hands back -- header, column headers, views, and the row controls themselves.
//
//   value structs   copied in and out, like UiRect; the caller builds them
//   sub-objects     owned by the control, bound non-owning and resolved through Live<T>
//
// The sub-objects are registered so that a method returning one can be bound at all.
// The generator refuses a signature whose types it does not know, so before this file
// existed GetColumn, GetHeaderCtrl and the whole GetFirstDisplayItem family were
// skipped -- and so were the data methods that take the structs above.
//
// Two things here are worth knowing before using the API:
//
// Pooled rows. ListCtrlItem, ListCtrlSubItem, ListCtrlIconViewItem and
// ListCtrlListViewItem are recycled by the view: dui keeps a pool of row controls and
// re-fills them on every refresh, so a Python reference to one is only good until the
// list is refreshed or scrolled. Their own docstrings say so. The dangle-free way to
// walk what is on screen is get_display_data_items(), which returns indices.
//
// The sort comparator. ListCtrlDataCompareFunc is a std::function dui calls from inside
// std::sort; the Python side of it is installed once through
// set_sort_compare_function, which api_binders.h's BindListCtrlExtras binds. See
// WrapCompareFunc below for what happens when the callable raises.

#include "pydui.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include "gen/bind_hand_registered_methods.h"

#include <memory>
#include <string>
#include <unordered_map>

namespace pydui
{

namespace py = pybind11;

namespace
{

/** Bind one of the control-derived sub-objects: inherited API plus its own methods.
 *
 * Same shape as bind_propertygrid.cpp's BindGridItem, and for the same reason -- the
 * generated Bind*OwnMethods functions are templated on the exact class_ type, holder
 * and all, which a call site cannot spell. The lambda lets it deduce.
 *
 * ListCtrlSubItem is the one that also needs BindLabelOwnerApi: it is the label inside a
 * row, so its text comes from LabelOwner, and the generator leaves set_text out precisely
 * because that binder provides it.
 */
template <bool WithPlaceholderApi, class T, class Base, class BindOwn>
void BindSubObjectImpl(py::module_& m, const char* name, const char* doc, BindOwn bind_own)
{
    auto cls = NonOwningClass<T, Base>(m, name, doc);
    if constexpr (WithPlaceholderApi) {
        BindPlaceholderApi(cls);
    }
    BindControlApi(cls);
    bind_own(cls);
}

template <class T, class Base, class BindOwn>
void BindSubObject(py::module_& m, const char* name, const char* doc, BindOwn bind_own)
{
    // T and Base are named again rather than deduced: they appear only in the body of
    // BindSubObjectImpl, so nothing in the arguments could deduce them.
    BindSubObjectImpl<true, T, Base>(m, name, doc, bind_own);
}

/** The same, for a class that re-declares SetVisible as protected.
 *
 * ListCtrlHeaderItem does, under a comment saying external calls are forbidden because
 * they desynchronise the header -- so binding it does not compile, and not compiling is
 * the right answer. The inherited binding from CheckBoxHBox is still reachable from
 * Python; a column is hidden with set_column_width(0), which goes through dui's own path.
 */
template <class T, class Base, class BindOwn>
void BindSubObjectWithoutVisibility(py::module_& m, const char* name, const char* doc,
                                    BindOwn bind_own)
{
    BindSubObjectImpl<false, T, Base>(m, name, doc, bind_own);
}

/** The UiString fields above, as ordinary str.
 *
 * UiString is dui's string wrapper and pybind11 has no caster for it, so every one of
 * these goes through c_str() -- which is a std::string of UTF-8 on every platform, the
 * same thing every other string in these bindings already is.
 */

} // namespace

ui::ListCtrlDataCompareFunc WrapCompareFunc(const py::object& callable, const void* owner)
{
    Registry* registry = GetRegistry();
    if (registry == nullptr) {
        return nullptr;
    }

    // Replacing a comparator drops the one it replaces. Nothing else would: the registry
    // only sweeps an entry when its owner dies, and a list that is sorted twice with two
    // comparators is one list, still alive. Keyed by the list because that is what
    // identifies "the comparator this list is using". Integers only -- no py::object
    // lives here, so it is safe for this to be an ordinary static.
    static std::unordered_map<const void*, std::uint64_t> current;

    // Drop the entries of lists that are gone, or the map grows by one per list ever
    // given a comparator: the registry sweeps the callable when its owner dies, but
    // nothing sweeps this. Alive() is safe on a dead address -- it compares the address
    // without dereferencing it, and reads only a weak_ptr's control block.
    for (auto it = current.begin(); it != current.end();) {
        if (GuardTable::Instance().Alive(it->first)) {
            ++it;
        } else {
            registry->RemoveCallback(it->second);
            it = current.erase(it);
        }
    }

    const auto previous = current.find(owner);
    if (previous != current.end()) {
        registry->RemoveCallback(previous->second);
        current.erase(previous);
    }

    if (callable.is_none()) {
        return nullptr;
    }
    if (!PyCallable_Check(callable.ptr())) {
        throw py::type_error("the comparison must be callable, or None");
    }

    const std::uint64_t id = registry->AddCallback(callable, owner);
    current[owner] = id;

    // Shared rather than captured by value: the lambda is copied into the std::function
    // dui stores, and every copy has to agree on whether the complaint was already made.
    auto reported = std::make_shared<bool>(false);

    // The id and nothing else. Capturing the callable would put a py::object inside the
    // std::function dui keeps, and dui destroys that when the list dies -- inside the
    // message loop, where the GIL is released, so the destructor's Py_DECREF would touch
    // the interpreter with no lock held. The registry exists for exactly this reason; see
    // its header.
    return [id, reported](const ui::ListCtrlSubItemData2& a,
                          const ui::ListCtrlSubItemData2& b,
                          const ui::ListCtrlCompareParam& param) -> bool {
        // Not optional. A sort runs inside std::sort, which dui may reach from the
        // message loop as well as from a call this binding made from Python.
        py::gil_scoped_acquire gil;
        Registry* live = GetRegistry();
        if (live == nullptr) {
            return false;
        }
        py::object fn = live->GetCallback(id);
        // is_none, not `!fn`: GetCallback answers with py::none() for an id it does not
        // hold, and a py::object is false only when its pointer is null.
        if (fn.is_none()) {
            return false;   // the list is gone, or the comparator was replaced
        }
        try {
            return fn(py::cast(a), py::cast(b), py::cast(param)).cast<bool>();
        } catch (py::error_already_set& error) {
            // A Python exception must not unwind through std::sort: that is undefined
            // behaviour, and what it does in practice is corrupt the sort rather than
            // raise. So it is reported as unraisable -- once, because a comparator that
            // raises once raises on every comparison and this runs O(n log n) times --
            // and then answered consistently, which leaves the list merely unsorted.
            if (!*reported) {
                *reported = true;
                error.discard_as_unraisable(fn);
            }
            // Otherwise dropped. error_already_set's constructor already fetched the
            // error out of the interpreter's indicator, so there is nothing left to
            // clear and nothing to restore -- the destructor is the whole cleanup.
            (void)error;
            return false;
        } catch (const std::exception&) {
            // A C++ failure on the way in (a bad cast, say). Nothing to report it to.
            return false;
        }
    };
}

void BindListCtrl(py::module_& m)
{
    // ---- the structs the data API is written in terms of -----------------
    {
        auto cls = py::class_<ui::ListCtrlColumn>(m, "ListCtrlColumn",
                                                  "A list column, as inserted.");
        cls.def(py::init<>())
            .def(py::init([](const std::string& text, int32_t width) {
                     ui::ListCtrlColumn column;
                     column.text = text;
                     column.nColumnWidth = width;
                     return column;
                 }), py::arg("text"), py::arg("width") = 100)
            .def_readwrite("text", &ui::ListCtrlColumn::text)
            .def_readwrite("width", &ui::ListCtrlColumn::nColumnWidth)
            .def_readwrite("width_min", &ui::ListCtrlColumn::nColumnWidthMin)
            .def_readwrite("width_max", &ui::ListCtrlColumn::nColumnWidthMax)
            .def_readwrite("text_format", &ui::ListCtrlColumn::nTextFormat)
            .def_readwrite("image_id", &ui::ListCtrlColumn::nImageId)
            .def_readwrite("sortable", &ui::ListCtrlColumn::bSortable)
            .def_readwrite("resizeable", &ui::ListCtrlColumn::bResizeable)
            .def_readwrite("show_checkbox", &ui::ListCtrlColumn::bShowCheckBox)
            .def_readwrite("dpi_scale", &ui::ListCtrlColumn::bNeedDpiScale)
            .def("__repr__", [](const ui::ListCtrlColumn& self) {
                return std::string("<dui.ListCtrlColumn '") + self.text + "' "
                       + std::to_string(self.nColumnWidth) + ">";
            });
    }

    {
        auto cls = py::class_<ui::ListCtrlItemData>(m, "ListCtrlItemData",
                                                    "Per-row attributes.");
        cls.def(py::init<>())
            .def_readwrite("visible", &ui::ListCtrlItemData::bVisible)
            .def_readwrite("selected", &ui::ListCtrlItemData::bSelected)
            .def_readwrite("checked", &ui::ListCtrlItemData::bChecked)
            .def_readwrite("always_at_top", &ui::ListCtrlItemData::nAlwaysAtTop,
                           "-1 for no pinning; higher positive values sort first.")
            .def_readwrite("item_height", &ui::ListCtrlItemData::nItemHeight,
                           "-1 to use the control's own row height.")
            .def_readwrite("image_id", &ui::ListCtrlItemData::nImageId)
            .def_readwrite("user_data", &ui::ListCtrlItemData::nUserData);
    }

    {
        auto cls = py::class_<ui::ListCtrlSubItemData>(
            m, "ListCtrlSubItemData", "One (row, column) cell, as written.");
        cls.def(py::init<>())
            .def(py::init([](const std::string& text) {
                     ui::ListCtrlSubItemData data;
                     data.text = text;
                     return data;
                 }), py::arg("text"))
            .def_readwrite("text", &ui::ListCtrlSubItemData::text)
            .def_readwrite("text_format", &ui::ListCtrlSubItemData::nTextFormat)
            .def_readwrite("image_id", &ui::ListCtrlSubItemData::nImageId)
            .def_readwrite("text_color", &ui::ListCtrlSubItemData::textColor)
            .def_readwrite("bk_color", &ui::ListCtrlSubItemData::bkColor)
            .def_readwrite("user_data_n", &ui::ListCtrlSubItemData::userDataN)
            .def_property("user_data_s",
                          [](const ui::ListCtrlSubItemData& self) {
                              return self.userDataS.c_str();
                          },
                          [](ui::ListCtrlSubItemData& self, const std::string& value) {
                              self.userDataS = value;
                          })
            .def_readwrite("sort_group", &ui::ListCtrlSubItemData::nSortGroup)
            .def_readwrite("show_checkbox", &ui::ListCtrlSubItemData::bShowCheckBox)
            .def_readwrite("checked", &ui::ListCtrlSubItemData::bChecked)
            .def_readwrite("editable", &ui::ListCtrlSubItemData::bEditable)
            .def("__repr__", [](const ui::ListCtrlSubItemData& self) {
                return "<dui.ListCtrlSubItemData '" + self.text + "'>";
            });
    }

    // What the comparator is told about the sort in progress. Bound read-only: dui makes
    // it and hands it over, and a caller writing to its own copy would change nothing.
    py::class_<ui::ListCtrlCompareParam>(m, "ListCtrlCompareParam",
                                         "Which column a sort is comparing.")
        .def_readonly("column_index", &ui::ListCtrlCompareParam::nColumnIndex)
        .def_readonly("column_id", &ui::ListCtrlCompareParam::nColumnId,
                      "The column's id, which survives reordering.")
        .def_readonly("sort_flag", &ui::ListCtrlCompareParam::nSortFlag)
        .def("__repr__", [](const ui::ListCtrlCompareParam& self) {
            return "<dui.ListCtrlCompareParam column " +
                   std::to_string(self.nColumnIndex) + ">";
        });

    // The stored form of a cell, which is what the comparator receives. Distinct from
    // ListCtrlSubItemData above: that is the shape a caller writes, this is the shape dui
    // keeps. They differ in type (text is a UiString here, the color fields carry
    // defaults) but not much in meaning, so this is read-only -- dui owns these and
    // writes them back on the next SetSubItemData.
    {
        auto cls = py::class_<ui::ListCtrlSubItemData2>(
            m, "ListCtrlSubItemData2",
            "A stored cell, as the sort comparator sees it.");
        cls.def_property_readonly("text", [](const ui::ListCtrlSubItemData2& self) {
            return self.text.c_str();
        });
        cls.def_property_readonly("user_data_s", [](const ui::ListCtrlSubItemData2& self) {
            return self.userDataS.c_str();
        });
        cls.def_readonly("image_id", &ui::ListCtrlSubItemData2::nImageId)
            .def_readonly("text_color", &ui::ListCtrlSubItemData2::textColor)
            .def_readonly("bk_color", &ui::ListCtrlSubItemData2::bkColor)
            .def_readonly("text_format", &ui::ListCtrlSubItemData2::nTextFormat)
            .def_readonly("show_checkbox", &ui::ListCtrlSubItemData2::bShowCheckBox)
            .def_readonly("checked", &ui::ListCtrlSubItemData2::bChecked)
            .def_readonly("user_data_n", &ui::ListCtrlSubItemData2::userDataN)
            .def_readonly("sort_group", &ui::ListCtrlSubItemData2::nSortGroup)
            .def_readonly("editable", &ui::ListCtrlSubItemData2::bEditable)
            .def("__repr__", [](const ui::ListCtrlSubItemData2& self) {
                return std::string("<dui.ListCtrlSubItemData2 '") + self.text.c_str()
                       + "'>";
            });
    }

    // ---- the sub-objects the control hands back --------------------------
    //
    // Bases first: pybind11 resolves a declared base by looking it up, so a derived
    // class registered before its parent fails.

    // The header bar of a report view. InsertColumn and the column lookups live here;
    // the rows above them are the ListCtrl accessors of the same name.
    BindSubObject<ui::ListCtrlHeader, ui::CheckBoxHBox>(
        m, "ListCtrlHeader",
        "The column header bar. From ListCtrl.get_header_ctrl().",
        [](auto& cls) { BindListCtrlHeaderOwnMethods(cls); });

    // One column header. This is where a column's id, sort state and width live.
    BindSubObjectWithoutVisibility<ui::ListCtrlHeaderItem, ui::CheckBoxHBox>(
        m, "ListCtrlHeaderItem",
        "One column header. From InsertColumn or ListCtrl.get_column().",
        [](auto& cls) { BindListCtrlHeaderItemOwnMethods(cls); });

    // The views that lay rows out. Each ListCtrl owns one of each and shows one.
    BindSubObject<ui::ListCtrlReportView, ui::ScrollBox>(
        m, "ListCtrlReportView", "The report (table) view. From ListCtrl.get_report_view().",
        [](auto& cls) { BindListCtrlReportViewOwnMethods(cls); });
    BindSubObject<ui::ListCtrlIconView, ui::ScrollBox>(
        m, "ListCtrlIconView", "The icon view. From ListCtrl.get_icon_view().",
        [](auto& cls) { BindListCtrlIconViewOwnMethods(cls); });
    BindSubObject<ui::ListCtrlListView, ui::ScrollBox>(
        m, "ListCtrlListView", "The list view. From ListCtrl.get_list_view().",
        [](auto& cls) { BindListCtrlListViewOwnMethods(cls); });

    // The pooled rows. dui recycles these, so the docstrings say what the guard cannot:
    // a reference held across a refresh points at whatever row took that slot.
    //
    // Built into named locals rather than into the argument list: a temporary's c_str()
    // would be passed to pybind11 as a pointer, and whether that survives the call is
    // pybind11's business. A local certainly does.
    const std::string kPooled =
        " Pooled: dui reuses these controls across refreshes, so a reference is only "
        "good until the next one. Use get_display_data_items() for indices that last.";
    const std::string item_doc = "One row of a report or list view." + kPooled;
    const std::string tile_doc = "One tile of an icon view." + kPooled;
    const std::string list_row_doc = "One row of a list view." + kPooled;
    const std::string cell_doc = "One cell within a row." + kPooled;

    BindSubObject<ui::ListCtrlItem, ui::CheckBoxHBox>(
        m, "ListCtrlItem", item_doc.c_str(),
        [](auto& cls) { BindListCtrlItemOwnMethods(cls); });
    BindSubObject<ui::ListCtrlIconViewItem, ui::CheckBoxVBox>(
        m, "ListCtrlIconViewItem", tile_doc.c_str(),
        [](auto& cls) { BindListCtrlIconViewItemOwnMethods(cls); });
    BindSubObject<ui::ListCtrlListViewItem, ui::CheckBoxHBox>(
        m, "ListCtrlListViewItem", list_row_doc.c_str(),
        [](auto& cls) { BindListCtrlListViewItemOwnMethods(cls); });

    // The one row class that is a label rather than a plain box, so it is registered
    // here rather than through the helper above: its text comes from LabelOwner, and
    // set_text is one of the binders the generator deliberately leaves to that.
    {
        auto cls = NonOwningClass<ui::ListCtrlSubItem, ui::CheckBoxHBox>(
            m, "ListCtrlSubItem", cell_doc.c_str());
        BindPlaceholderApi(cls);
        BindControlApi(cls);
        BindLabelOwnerApi(cls);
        BindListCtrlSubItemOwnMethods(cls);
    }
}

} // namespace pydui
