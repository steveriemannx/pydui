// Bindings for dui's small value types and the enums its setters take.
//
// These are prerequisites for the per-class methods, not a convenience: a control API
// like SetMargin(const UiMargin&, bool) is reachable from Python only once UiMargin
// exists as a registered type that pybind11 can convert to. The same goes for the
// alignment and state enums, which appear in a few hundred signatures.
//
// Every one of these is a plain value with public fields and no ownership, so they are
// bound by value -- copied in and out -- rather than borrowed, and none of them needs
// the liveness guard that the controls use.

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include "gen/bind_event_type.h"

#include <cstdio>
#include <string>

namespace pydui
{

namespace py = pybind11;

namespace
{

/** A rect-like type: four int32 fields, a 4-argument constructor, and equality.
 *
 * UiRect, UiMargin and UiPadding are separate C++ types that happen to be shaped
 * identically, so they share this rather than repeating it three times.
 */
template <class T, class... Options>
void BindQuadType(py::class_<T, Options...>& cls, const char* type_name)
{
    cls.def(py::init<>())
        .def(py::init<int32_t, int32_t, int32_t, int32_t>(),
             py::arg("left"), py::arg("top"), py::arg("right"), py::arg("bottom"))
        .def_readwrite("left", &T::left)
        .def_readwrite("top", &T::top)
        .def_readwrite("right", &T::right)
        .def_readwrite("bottom", &T::bottom)
        .def("__repr__", [type_name](const T& self) {
            return "<dui." + std::string(type_name) + "(" + std::to_string(self.left) + ", "
                 + std::to_string(self.top) + ", " + std::to_string(self.right) + ", "
                 + std::to_string(self.bottom) + ")>";
        })
        .def("__eq__", [](const T& a, const T& b) {
            return a.left == b.left && a.top == b.top && a.right == b.right
                && a.bottom == b.bottom;
        });
}

} // namespace

void BindTypes(py::module_& m)
{
    // ---- enums -----------------------------------------------------------
    //
    // Member names lose dui's `k` prefix, matching how the event names are handled:
    // HorAlignType.AlignLeft rather than HorAlignType.kAlignLeft.

    py::enum_<ui::HorAlignType>(m, "HorAlignType", "Horizontal alignment.")
        .value("Left", ui::HorAlignType::kAlignLeft)
        .value("Center", ui::HorAlignType::kAlignCenter)
        .value("Right", ui::HorAlignType::kAlignRight);

    py::enum_<ui::VerAlignType>(m, "VerAlignType", "Vertical alignment.")
        .value("Top", ui::VerAlignType::kAlignTop)
        .value("Center", ui::VerAlignType::kAlignCenter)
        .value("Bottom", ui::VerAlignType::kAlignBottom);

    py::enum_<ui::CursorType>(m, "CursorType", "Mouse cursor shape.")
        .value("Arrow", ui::CursorType::kCursorArrow)
        .value("IBeam", ui::CursorType::kCursorIBeam)
        .value("Hand", ui::CursorType::kCursorHand)
        .value("Wait", ui::CursorType::kCursorWait)
        .value("Cross", ui::CursorType::kCursorCross)
        .value("SizeWE", ui::CursorType::kCursorSizeWE)
        .value("SizeNS", ui::CursorType::kCursorSizeNS)
        .value("SizeNWSE", ui::CursorType::kCursorSizeNWSE)
        .value("SizeNESW", ui::CursorType::kCursorSizeNESW)
        .value("SizeAll", ui::CursorType::kCursorSizeAll)
        .value("No", ui::CursorType::kCursorNo);

    py::enum_<ui::ControlStateType>(m, "ControlStateType",
                                    "Which state a control's colours or images apply to.")
        .value("Normal", ui::kControlStateNormal)
        .value("Hot", ui::kControlStateHot)
        .value("Pushed", ui::kControlStatePushed)
        .value("Disabled", ui::kControlStateDisabled);

    py::enum_<ui::UiFixedInt::Type>(m, "UiFixedIntType",
                                    "How a fixed dimension is interpreted.")
        .value("Int32", ui::UiFixedInt::Type::Int32)
        .value("Stretch", ui::UiFixedInt::Type::Stretch)
        .value("Auto", ui::UiFixedInt::Type::Auto);

    // ---- value types -----------------------------------------------------

    // Each class_ is a named local: py::class_ registers on construction and a
    // temporary would be destroyed at the end of the statement.
    {
        auto cls = py::class_<ui::UiRect>(m, "UiRect", "A rectangle.");
        BindQuadType(cls, "UiRect");
    }
    {
        auto cls = py::class_<ui::UiMargin>(m, "UiMargin", "Margins outside a control.");
        BindQuadType(cls, "UiMargin");
    }
    {
        auto cls = py::class_<ui::UiPadding>(m, "UiPadding", "Padding inside a control.");
        BindQuadType(cls, "UiPadding");
    }

    py::class_<ui::UiSize>(m, "UiSize", "A width and a height.")
        .def(py::init<>())
        .def(py::init<int32_t, int32_t>(), py::arg("cx"), py::arg("cy"))
        .def_readwrite("cx", &ui::UiSize::cx)
        .def_readwrite("cy", &ui::UiSize::cy)
        .def("__repr__", [](const ui::UiSize& self) {
            return "<dui.UiSize(" + std::to_string(self.cx) + ", " + std::to_string(self.cy) + ")>";
        })
        .def("__eq__", [](const ui::UiSize& a, const ui::UiSize& b) {
            return a.cx == b.cx && a.cy == b.cy;
        });

    py::class_<ui::UiPoint>(m, "UiPoint", "An x and a y.")
        .def(py::init<>())
        .def(py::init<int32_t, int32_t>(), py::arg("x"), py::arg("y"))
        .def_readwrite("x", &ui::UiPoint::x)
        .def_readwrite("y", &ui::UiPoint::y)
        .def("__repr__", [](const ui::UiPoint& self) {
            return "<dui.UiPoint(" + std::to_string(self.x) + ", " + std::to_string(self.y) + ")>";
        })
        .def("__eq__", [](const ui::UiPoint& a, const ui::UiPoint& b) {
            return a.x == b.x && a.y == b.y;
        });

    py::class_<ui::UiFixedInt>(m, "UiFixedInt",
                               "A dimension that is a fixed size, a stretch, or automatic.")
        .def(py::init<>())
        .def(py::init<int32_t>(), py::arg("value"))
        .def_readwrite("type", &ui::UiFixedInt::type)
        .def_readwrite("value", &ui::UiFixedInt::value)
        .def("__repr__", [](const ui::UiFixedInt& self) {
            return "<dui.UiFixedInt(type=" + std::to_string(static_cast<int>(self.type))
                   + ", value=" + std::to_string(self.value) + ")>";
        });

    // UiColor travels as a packed ARGB word. Only the uint32 form of the constructor is
    // bound, not the int32 one beside it: Python has one integer type, so offering both
    // would just make every call ambiguous.
    {
        auto cls = py::class_<ui::UiColor>(m, "UiColor", "A packed ARGB colour.");
        cls.def(py::init<>())
            .def(py::init<uint8_t, uint8_t, uint8_t>(),
                 py::arg("r"), py::arg("g"), py::arg("b"),
                 "An opaque colour.")
            .def(py::init<uint8_t, uint8_t, uint8_t, uint8_t>(),
                 py::arg("a"), py::arg("r"), py::arg("g"), py::arg("b"))
            .def(py::init<uint32_t>(), py::arg("argb"), "From a packed 0xAARRGGBB word.")
            .def_property("argb", &ui::UiColor::GetARGB, &ui::UiColor::SetARGB,
                          "The packed 0xAARRGGBB value.")
            .def("is_empty", &ui::UiColor::IsEmpty)
            .def("to_colorref", &ui::UiColor::ToCOLORREF,
                 "The Windows COLORREF form, 0x00BBGGRR.")
            .def("set_from_colorref", &ui::UiColor::SetFromCOLORREF, py::arg("rgb"))
            .def("__eq__", [](const ui::UiColor& a, const ui::UiColor& b) {
                return a.Equals(b);
            })
            .def("__repr__", [](const ui::UiColor& self) {
                char buffer[16];
                std::snprintf(buffer, sizeof(buffer), "#%08X", self.GetARGB());
                return "<dui.UiColor " + std::string(buffer) + ">";
            });
    }

    py::class_<ui::UiPointF>(m, "UiPointF", "An x and a y, as floats.")
        .def(py::init<>())
        // Only the float form: Python's ints convert to float, so binding the int32
        // overload as well would make UiPointF(1, 2) ambiguous.
        .def(py::init<float, float>(), py::arg("x"), py::arg("y"))
        .def_readwrite("x", &ui::UiPointF::x)
        .def_readwrite("y", &ui::UiPointF::y)
        .def("__repr__", [](const ui::UiPointF& self) {
            return "<dui.UiPointF(" + std::to_string(self.x) + ", "
                 + std::to_string(self.y) + ")>";
        });

    py::class_<ui::UiSize64>(m, "UiSize64", "A width and a height, as 64-bit integers.")
        .def(py::init<>())
        .def(py::init<int64_t, int64_t>(), py::arg("cx"), py::arg("cy"))
        .def_readwrite("cx", &ui::UiSize64::cx)
        .def_readwrite("cy", &ui::UiSize64::cy);

    // ---- more enums ------------------------------------------------------

    BindEventType(m);

    py::enum_<ui::LayoutType>(m, "LayoutType", "How a container arranges its children.")
        .value("Float", ui::LayoutType::FloatLayout)
        .value("H", ui::LayoutType::HLayout)
        .value("V", ui::LayoutType::VLayout)
        .value("HTile", ui::LayoutType::HTileLayout)
        .value("VTile", ui::LayoutType::VTileLayout)
        .value("HFlow", ui::LayoutType::HFlowLayout)
        .value("VFlow", ui::LayoutType::VFlowLayout)
        .value("VirtualH", ui::LayoutType::VirtualHLayout)
        .value("VirtualV", ui::LayoutType::VirtualVLayout)
        .value("VirtualHTile", ui::LayoutType::VirtualHTileLayout)
        .value("VirtualVTile", ui::LayoutType::VirtualVTileLayout)
        .value("Grid", ui::LayoutType::GridLayout);

    py::enum_<ui::DpiAwarenessMode>(m, "DpiAwarenessMode",
                                    "How the process relates to screen DPI.")
        .value("FromManifest", ui::DpiAwarenessMode::kFromManifest)
        .value("Unaware", ui::DpiAwarenessMode::kDpiUnaware)
        .value("SystemAware", ui::DpiAwarenessMode::kSystemDpiAware)
        .value("PerMonitorAware", ui::DpiAwarenessMode::kPerMonitorDpiAware)
        .value("PerMonitorAwareV2", ui::DpiAwarenessMode::kPerMonitorDpiAware_V2);

    // Registered as NoAnimation rather than None: `dui.AnimationType.None` is a
    // SyntaxError, because a keyword cannot follow a dot -- so a member named None is
    // one no caller can write. Every enum here that has a "none" value names it the
    // same way, and tests/test_conformance.py fails if one does not.
    py::enum_<ui::AnimationType>(m, "AnimationType", "What a control animation does.")
        .value("NoAnimation", ui::AnimationType::kAnimationNone)
        .value("Hot", ui::AnimationType::kAnimationHot)
        .value("Alpha", ui::AnimationType::kAnimationAlpha)
        .value("Height", ui::AnimationType::kAnimationHeight)
        .value("Width", ui::AnimationType::kAnimationWidth)
        .value("Size", ui::AnimationType::kAnimationSize)
        .value("InoutXFromLeft", ui::AnimationType::kAnimationInoutXFromLeft)
        .value("InoutXFromRight", ui::AnimationType::kAnimationInoutXFromRight)
        .value("InoutYFromTop", ui::AnimationType::kAnimationInoutYFromTop)
        .value("InoutYFromBottom", ui::AnimationType::kAnimationInoutYFromBottom);

    py::enum_<ui::EasingFunctionType>(m, "EasingFunctionType",
                                      "The curve an animation follows. Named the way "
                                      "dui names them.")
        .value("EaseLinear", ui::EaseLinear)
        .value("EaseInSine", ui::EaseInSine)
        .value("EaseOutSine", ui::EaseOutSine)
        .value("EaseInOutSine", ui::EaseInOutSine)
        .value("EaseInQuad", ui::EaseInQuad)
        .value("EaseOutQuad", ui::EaseOutQuad)
        .value("EaseInOutQuad", ui::EaseInOutQuad)
        .value("EaseInCubic", ui::EaseInCubic)
        .value("EaseOutCubic", ui::EaseOutCubic)
        .value("EaseInOutCubic", ui::EaseInOutCubic)
        .value("EaseInQuart", ui::EaseInQuart)
        .value("EaseOutQuart", ui::EaseOutQuart)
        .value("EaseInOutQuart", ui::EaseInOutQuart)
        .value("EaseInQuint", ui::EaseInQuint)
        .value("EaseOutQuint", ui::EaseOutQuint)
        .value("EaseInOutQuint", ui::EaseInOutQuint)
        .value("EaseInExpo", ui::EaseInExpo)
        .value("EaseOutExpo", ui::EaseOutExpo)
        .value("EaseInOutExpo", ui::EaseInOutExpo)
        .value("EaseInCirc", ui::EaseInCirc)
        .value("EaseOutCirc", ui::EaseOutCirc)
        .value("EaseInOutCirc", ui::EaseInOutCirc)
        .value("EaseInBack", ui::EaseInBack)
        .value("EaseOutBack", ui::EaseOutBack)
        .value("EaseInOutBack", ui::EaseInOutBack)
        .value("EaseInElastic", ui::EaseInElastic)
        .value("EaseOutElastic", ui::EaseOutElastic)
        .value("EaseInOutElastic", ui::EaseInOutElastic)
        .value("EaseInBounce", ui::EaseInBounce)
        .value("EaseOutBounce", ui::EaseOutBounce)
        .value("EaseInOutBounce", ui::EaseInOutBounce);

    // Shadow::ShadowType is a plain enum nested in a class, so the values live at
    // ui::Shadow::kShadowDrawBig. The sentinels and the kShadowDrawDefault alias are
    // left out: they name values that are already bound under their real names.
    py::enum_<ui::Shadow::ShadowType>(m, "ShadowType", "The window's drop shadow.")
        .value("DrawBig", ui::Shadow::kShadowDrawBig)
        .value("DrawBigRound", ui::Shadow::kShadowDrawBigRound)
        .value("DrawSmall", ui::Shadow::kShadowDrawSmall)
        .value("DrawSmallRound", ui::Shadow::kShadowDrawSmallRound)
        .value("DrawMenu", ui::Shadow::kShadowDrawMenu)
        .value("DrawMenuRound", ui::Shadow::kShadowDrawMenuRound)
        .value("DrawNone", ui::Shadow::kShadowDrawNone)
        .value("DrawNoneRound", ui::Shadow::kShadowDrawNoneRound)
        .value("DrawCustom", ui::Shadow::kShadowDrawCustom)
        .value("SystemDefault", ui::Shadow::kShadowSystemDefault)
        .value("SystemDoNotRound", ui::Shadow::kShadowSystemDoNotRound)
        .value("SystemRound", ui::Shadow::kShadowSystemRound)
        .value("SystemSmallRound", ui::Shadow::kShadowSystemSmallRound);

    // ---- the enums the remaining control APIs take -----------------------
    //
    // Registering an enum is what makes a method that mentions it bindable at all: the
    // generator skips a signature it cannot convert, so Combo::SetComboType,
    // DateTime::SetEditFormat and ListCtrl::SetListCtrlType were all unreachable for
    // want of a block like the ones below.
    //
    // Nested enums keep the owner's name in front, flattened -- UiFixedInt::Type is
    // dui.UiFixedIntType above, so Combo::ComboType is dui.ComboType and
    // DateTime::EditFormat is dui.DateTimeEditFormat. Two are bit flags rather than
    // alternatives and are registered arithmetic, which is the only reason
    // `ModifierKey.Shift | ModifierKey.Control` works.

    py::enum_<ui::ListCtrlType>(m, "ListCtrlType", "Which view a ListCtrl shows.")
        .value("Report", ui::ListCtrlType::Report)
        .value("Icon", ui::ListCtrlType::Icon)
        .value("List", ui::ListCtrlType::List);

    py::enum_<ui::ListCtrlSubItemSortFlag>(m, "ListCtrlSubItemSortFlag",
                                           "What a list sort compares. Combine with |.",
                                           py::arithmetic())
        .value("Default", ui::kDefault)
        .value("ByGroup", ui::kSortByGroup)
        .value("NoCase", ui::kSortNoCase)
        .value("ByText", ui::kSortByText)
        .value("ByUserDataN", ui::kSortByUserDataN)
        .value("ByUserDataS", ui::kSortByUserDataS);

    py::enum_<ui::Combo::ComboType>(m, "ComboType", "Whether a combo box can be typed in.")
        .value("DropList", ui::Combo::kCombo_DropList)
        .value("DropDown", ui::Combo::kCombo_DropDown);

    py::enum_<ui::DateTime::EditFormat>(m, "DateTimeEditFormat",
                                        "What a date-time control shows and edits.")
        .value("DateCalendar", ui::DateTime::EditFormat::kDateCalendar)
        .value("DateUpDown", ui::DateTime::EditFormat::kDateUpDown)
        .value("DateTimeUpDown", ui::DateTime::EditFormat::kDateTimeUpDown)
        .value("DateMinuteUpDown", ui::DateTime::EditFormat::kDateMinuteUpDown)
        .value("TimeUpDown", ui::DateTime::EditFormat::kTimeUpDown)
        .value("MinuteUpDown", ui::DateTime::EditFormat::kMinuteUpDown);

    py::enum_<ui::RenderBackendType>(m, "RenderBackendType", "Which renderer a window uses.")
        .value("Raster", ui::RenderBackendType::kRaster_BackendType)
        .value("NativeGL", ui::RenderBackendType::kNativeGL_BackendType)
        .value("Metal", ui::RenderBackendType::kMetal_BackendType);

    py::enum_<ui::VirtualDirectoryType>(m, "VirtualDirectoryType",
                                        "A well-known folder. Resolved per platform.")
        .value("UserHome", ui::VirtualDirectoryType::kUserHome)
        .value("Desktop", ui::VirtualDirectoryType::kDesktop)
        .value("Documents", ui::VirtualDirectoryType::kDocuments)
        .value("Pictures", ui::VirtualDirectoryType::kPictures)
        .value("Music", ui::VirtualDirectoryType::kMusic)
        .value("Videos", ui::VirtualDirectoryType::kVideos)
        .value("Downloads", ui::VirtualDirectoryType::kDownloads);

    // A bit mask, so arithmetic: a caller asks about a combination, not one key.
    // kIsSystemKey is Windows-only and is kept because dui defines it unconditionally.
    py::enum_<ui::ModifierKey>(m, "ModifierKey", "Held keyboard modifiers. Combine with |.",
                               py::arithmetic())
        .value("NoModifier", ui::kNone)
        .value("Shift", ui::kShift)
        .value("Control", ui::kControl)
        .value("Alt", ui::kAlt)
        .value("Win", ui::kWin)
        .value("FirstPress", ui::kFirstPress)
        .value("IsSystemKey", ui::kIsSystemKey);

    py::enum_<ui::EstimateImageType>(m, "EstimateImageType",
                                     "Which dimensions an image estimate solves for.")
        .value("Both", ui::EstimateImageType::kBoth)
        .value("WidthOnly", ui::EstimateImageType::kWidthOnly)
        .value("HeightOnly", ui::EstimateImageType::kHeightOnly);

    // A plain enum in dui_defs.h, so the enumerators are ui::kStateImageBk rather than
    // ui::StateImageType::kStateImageBk.
    py::enum_<ui::StateImageType>(m, "StateImageType",
                                  "Which of a control's state images is meant.")
        .value("Bk", ui::kStateImageBk)
        .value("Fore", ui::kStateImageFore)
        .value("SelectedBk", ui::kStateImageSelectedBk)
        .value("SelectedFore", ui::kStateImageSelectedFore)
        .value("PartSelectedBk", ui::kStateImagePartSelectedBk)
        .value("PartSelectedFore", ui::kStateImagePartSelectedFore);

    py::enum_<ui::AnimationImagePos>(m, "AnimationImagePos",
                                     "Which frame of an image animation to start from.")
        .value("FrameFirst", ui::AnimationImagePos::kFrameFirst)
        .value("FrameCurrent", ui::AnimationImagePos::kFrameCurrent)
        .value("FrameLast", ui::AnimationImagePos::kFrameLast);

    py::enum_<ui::ColorAdjustMode>(m, "ColorAdjustMode",
                                   "Which channel a colour slider adjusts.")
        .value("ARGB_A", ui::ColorAdjustMode::kMode_ARGB_A)
        .value("ARGB_R", ui::ColorAdjustMode::kMode_ARGB_R)
        .value("ARGB_G", ui::ColorAdjustMode::kMode_ARGB_G)
        .value("ARGB_B", ui::ColorAdjustMode::kMode_ARGB_B)
        .value("HSV_H", ui::ColorAdjustMode::kMode_HSV_H)
        .value("HSV_S", ui::ColorAdjustMode::kMode_HSV_S)
        .value("HSV_V", ui::ColorAdjustMode::kMode_HSV_V)
        .value("HSL_H", ui::ColorAdjustMode::kMode_HSL_H)
        .value("HSL_S", ui::ColorAdjustMode::kMode_HSL_S)
        .value("HSL_L", ui::ColorAdjustMode::kMode_HSL_L);

    py::enum_<ui::TabBox::FadeSwitchType>(m, "TabBoxFadeSwitchType",
                                          "How a tab box animates a page switch.")
        .value("NoFade", ui::TabBox::FadeSwitchType::kNone)
        .value("FadeInOutX", ui::TabBox::FadeSwitchType::kFadeInOutX)
        .value("FadeInOut", ui::TabBox::FadeSwitchType::kFadeInOut);

    py::enum_<ui::ListCtrlHeaderItem::SortMode>(m, "ListCtrlHeaderItemSortMode",
                                                "Which way a list column is sorted.")
        .value("NoSort", ui::ListCtrlHeaderItem::SortMode::kNone)
        .value("Up", ui::ListCtrlHeaderItem::SortMode::kUp)
        .value("Down", ui::ListCtrlHeaderItem::SortMode::kDown);

    // ---- the value types those APIs take and return ----------------------

    // The float twin of the quad types above. Not BindQuadType: that one constructs
    // from int32_t, and UiRectF takes floats -- binding the int form would round.
    py::class_<ui::UiRectF>(m, "UiRectF", "A rectangle, in floating point.")
        .def(py::init<>())
        .def(py::init<float, float, float, float>(),
             py::arg("left"), py::arg("top"), py::arg("right"), py::arg("bottom"))
        .def_readwrite("left", &ui::UiRectF::left)
        .def_readwrite("top", &ui::UiRectF::top)
        .def_readwrite("right", &ui::UiRectF::right)
        .def_readwrite("bottom", &ui::UiRectF::bottom)
        .def("__repr__", [](const ui::UiRectF& self) {
            return "<dui.UiRectF(" + std::to_string(self.left) + ", "
                 + std::to_string(self.top) + ", " + std::to_string(self.right) + ", "
                 + std::to_string(self.bottom) + ")>";
        })
        .def("__eq__", [](const ui::UiRectF& a, const ui::UiRectF& b) {
            return a.left == b.left && a.top == b.top && a.right == b.right
                && a.bottom == b.bottom;
        });

    // UiEstInt is UiFixedInt's counterpart for estimated sizes, but it packs its type
    // and value into a single word as bit-fields (`Type type : 2; int32_t value : 30;`),
    // and a bit-field has no address for pybind11 to take. So this one goes through the
    // accessors dui provides rather than def_readwrite, and the type/value pair becomes
    // is_int32/is_stretch plus get_int32 -- which reads better than the raw fields would
    // have anyway, since for a stretch the "value" is a percentage, not a length.
    // UiEstInt::Type, the counterpart of UiFixedIntType above. Its property returns
    // this, so it has to be registered or the getter raises rather than answering.
    py::enum_<ui::UiEstInt::Type>(m, "UiEstIntType",
                                  "How an estimated dimension is interpreted.")
        .value("Int32", ui::UiEstInt::Type::Int32)
        .value("Stretch", ui::UiEstInt::Type::Stretch);

    py::class_<ui::UiEstInt>(m, "UiEstInt",
                             "An estimated dimension: a fixed value, or a stretch.")
        .def(py::init<>())
        .def(py::init<int32_t>(), py::arg("value"))
        .def_property_readonly("type", [](const ui::UiEstInt& self) {
            // UiEstInt::Type has no Auto, unlike UiFixedInt's: an estimate is always
            // either concrete or a share.
            return self.IsStretch() ? ui::UiEstInt::Type::Stretch
                                    : ui::UiEstInt::Type::Int32;
        })
        .def("is_stretch", &ui::UiEstInt::IsStretch)
        .def("is_int32", &ui::UiEstInt::IsInt32)
        .def("is_valid", &ui::UiEstInt::IsValid)
        .def("get_int32", &ui::UiEstInt::GetInt32, "The value; 0 when it is a stretch.")
        .def("set_int32", &ui::UiEstInt::SetInt32, py::arg("value"))
        .def("get_stretch_percent", &ui::UiEstInt::GetStretchPercentValue,
             "The share of the parent, 1-100. 0 when it is not a stretch.")
        .def("set_stretch",
             py::overload_cast<>(&ui::UiEstInt::SetStretch),
             "Stretch, taking an equal share.")
        .def("set_stretch_percent",
             py::overload_cast<int32_t>(&ui::UiEstInt::SetStretch), py::arg("percent"),
             "Stretch by this percentage of the parent.")
        .def("__eq__", [](const ui::UiEstInt& a, const ui::UiEstInt& b) {
            return a.Equals(b);
        })
        .def("__repr__", [](const ui::UiEstInt& self) {
            return self.IsStretch()
                       ? "<dui.UiEstInt stretch " + std::to_string(
                             self.GetStretchPercentValue()) + "%>"
                       : "<dui.UiEstInt " + std::to_string(self.GetInt32()) + ">";
        });

    py::class_<ui::UiFixedSize>(m, "UiFixedSize", "A width and a height, each fixed ints.")
        .def(py::init<>())
        .def_readwrite("cx", &ui::UiFixedSize::cx)
        .def_readwrite("cy", &ui::UiFixedSize::cy)
        .def("__repr__", [](const ui::UiFixedSize& self) {
            return "<dui.UiFixedSize(cx=" + std::to_string(self.cx.value) + ", cy="
                 + std::to_string(self.cy.value) + ")>";
        });

    py::class_<ui::UiEstSize>(m, "UiEstSize", "A width and a height, as estimates.")
        .def(py::init<>())
        .def_readwrite("cx", &ui::UiEstSize::cx)
        .def_readwrite("cy", &ui::UiEstSize::cy)
        .def("__repr__", [](const ui::UiEstSize& self) {
            return "<dui.UiEstSize(cx=" + std::to_string(self.cx.GetInt32()) + ", cy="
                 + std::to_string(self.cy.GetInt32()) + ")>";
        });

    // UiFont carries a name, a size and three style flags. Its name field is a UiString,
    // which pybind11 has no caster for, so it goes through std::string -- which is what
    // UiString holds anyway (all of dui's strings are UTF-8 std::string on every
    // platform, see the README).
    py::class_<ui::UiFont>(m, "UiFont", "A font description.")
        .def(py::init<>())
        .def_property("font_name",
                      [](const ui::UiFont& self) { return self.m_fontName.c_str(); },
                      [](ui::UiFont& self, const std::string& name) {
                          self.m_fontName = name;
                      },
                      "The font's name; empty means none is included.")
        .def_readwrite("font_size", &ui::UiFont::m_fontSize)
        .def_readwrite("bold", &ui::UiFont::m_bBold)
        .def_readwrite("underline", &ui::UiFont::m_bUnderline)
        .def_readwrite("italic", &ui::UiFont::m_bItalic)
        .def_readwrite("strike_out", &ui::UiFont::m_bStrikeOut)
        .def("__repr__", [](const ui::UiFont& self) {
            return std::string("<dui.UiFont(") + self.m_fontName.c_str() + " "
                 + std::to_string(self.m_fontSize) + ")>";
        })
        .def("__eq__", [](const ui::UiFont& a, const ui::UiFont& b) {
            return a.m_fontName == b.m_fontName && a.m_fontSize == b.m_fontSize
                && a.m_bBold == b.m_bBold && a.m_bUnderline == b.m_bUnderline
                && a.m_bItalic == b.m_bItalic && a.m_bStrikeOut == b.m_bStrikeOut;
        });
}

} // namespace pydui
