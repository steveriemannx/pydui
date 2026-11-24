// Bindings for dui's standalone utility types: paths, the clipboard, the system
// dialogs, and the tray icon.
//
// Unlike the controls, none of these belongs to a window or is owned by the framework.
// They are either value-like (FilePath), stateless (Clipboard, SystemUtil -- both of
// which are just namespaces full of statics), or owned by Python outright (TrayIcon,
// which dui hands back as a unique_ptr). So none of them needs the liveness guard the
// controls use, and TrayIcon gets an ordinary owning holder.

#include "pydui.h"

#include "py_errors.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <utility>
#include <vector>

namespace pydui
{

namespace py = pybind11;

namespace
{

/** `(label, pattern)` pairs as FileDialog's filter list.
 *
 * The C++ side wants a vector of FileType; from Python a list of tuples is the shape
 * that does not make the caller build a struct by hand.
 */
std::vector<ui::FileDialog::FileType> ToFileTypes(const py::object& types)
{
    std::vector<ui::FileDialog::FileType> result;
    if (types.is_none()) {
        return result;
    }
    for (auto item : types) {
        py::sequence pair = py::cast<py::sequence>(item);
        if (py::len(pair) != 2) {
            throw py::value_error("each file type must be a (label, pattern) pair");
        }
        result.push_back({py::cast<std::string>(pair[0]),
                          py::cast<std::string>(pair[1])});
    }
    return result;
}

} // namespace

void BindUtils(py::module_& m)
{
    // ---- FilePath --------------------------------------------------------
    //
    // The two-argument constructor dui uses to skip lexical normalisation is left out:
    // from Python it would be a second overload of the same string, and the default
    // behaviour is the one callers want.
    {
        auto cls = py::class_<ui::FilePath>(m, "FilePath", "A filesystem path.");
        cls.def(py::init<>())
            .def(py::init<const std::string&>(), py::arg("path"))
            .def("is_empty", &ui::FilePath::IsEmpty)
            .def("is_relative_path", &ui::FilePath::IsRelativePath)
            .def("is_absolute_path", &ui::FilePath::IsAbsolutePath)
            .def("exists", &ui::FilePath::IsExistsPath)
            .def("is_file", &ui::FilePath::IsExistsFile)
            .def("is_directory", &ui::FilePath::IsExistsDirectory)
            .def("to_string", &ui::FilePath::ToString)
            .def("file_name", &ui::FilePath::GetFileName)
            .def("file_extension", &ui::FilePath::GetFileExtension)
            .def("parent_path", &ui::FilePath::GetParentPath)
            .def("__str__", [](const ui::FilePath& self) { return self.ToString(); })
            .def("__repr__", [](const ui::FilePath& self) {
                return "<dui.FilePath '" + self.ToString() + "'>";
            })
            .def("__eq__", [](const ui::FilePath& a, const ui::FilePath& b) {
                return a.ToString() == b.ToString();
            });
    }

    // ---- Clipboard -------------------------------------------------------
    //
    // Two free functions rather than a class: dui's Clipboard is nothing but statics,
    // and a Python class holding only staticmethods is a namespace with extra steps.
    // The wide-string overloads beside these are skipped, as everywhere else.
    m.def("clipboard_get_text", []() -> py::object {
        std::string text;
        if (!ui::Clipboard::GetClipboardText(text)) {
            return py::none();   // the clipboard holds something that is not text
        }
        return py::str(text);
    }, "The clipboard's text, or None if it holds none.");

    m.def("clipboard_set_text", [](const std::string& text) -> bool {
        return ui::Clipboard::SetClipboardText(text);
    }, py::arg("text"));

    // ---- SystemUtil ------------------------------------------------------
    //
    // open_url is the one the C++ controls example uses for its hyperlinks; without it
    // a Python hyperlink has to reach for the webbrowser module instead.
    m.def("open_url", [](const std::string& url) -> bool {
        return ui::SystemUtil::OpenUrl(url);
    }, py::arg("url"), "Open a URL with the system's default handler.");

    m.def("show_message_box", [](py::object parent, const std::string& content,
                                 const std::string& title) {
        // Modal, and it runs a nested loop -- so it must be on the UI thread, which
        // RequireUIThread reports clearly rather than leaving a hang to diagnose.
        RequireUIThread();
        ui::Window* window = nullptr;
        if (!parent.is_none()) {
            window = ResolveWindow(parent);
        }
        ui::SystemUtil::ShowMessageBox(window, content, title);
    }, py::arg("content"), py::arg("title"), py::arg("parent") = py::none(),
       "Show a modal message box. Blocks until dismissed.");

    // ---- FileDialog ------------------------------------------------------
    //
    // The four Browse* methods all report through out-parameters; Python has no such
    // thing, so each becomes a free function that returns the path or None. The file
    // type filter becomes a list of (label, pattern) pairs rather than a struct the
    // caller would have to construct.
    //
    // FileType itself is registered because PropertyGrid::AddFileProperty takes a
    // std::vector<FileType> directly, and pybind11's list conversion needs the element
    // to be a type it knows -- there is no way to reach a Python-side-only convention
    // through that path. So the pair spelling above is a convenience of these four
    // functions, while a generated method takes the struct.
    {
        auto cls = py::class_<ui::FileDialog::FileType>(m, "FileDialogFileType",
                                                        "One file-type filter.");
        cls.def(py::init([](const std::string& name, const std::string& extension) {
                    ui::FileDialog::FileType value;
                    value.szName = name;
                    value.szExt = extension;
                    return value;
                }), py::arg("name"), py::arg("extension"),
                "The label shown in the dialog's filter list, and the pattern, e.g. "
                "('Text files', '*.txt').");
        cls.def_property("name", [](const ui::FileDialog::FileType& self) {
                    return self.szName;
                }, [](ui::FileDialog::FileType& self, const std::string& name) {
                    self.szName = name;
                });
        cls.def_property("extension", [](const ui::FileDialog::FileType& self) {
                    return self.szExt;
                }, [](ui::FileDialog::FileType& self, const std::string& extension) {
                    self.szExt = extension;
                });
        cls.def("__repr__", [](const ui::FileDialog::FileType& self) {
            return "<dui.FileDialogFileType '" + self.szName + "' '" + self.szExt + "'>";
        });
    }

    m.def("open_file", [](py::object window, py::object file_types,
                          const std::string& default_ext,
                          const std::string& file_name,
                          const std::string& start_dir) -> py::object {
        RequireUIThread();
        ui::FileDialog dialog;
        ui::FilePath path;
        if (!dialog.BrowseForFile(ResolveWindow(window), path, true,
                                  ToFileTypes(file_types), -1, default_ext, file_name,
                                  ui::FilePath(start_dir))) {
            return py::none();   // cancelled
        }
        return py::str(path.ToString());
    }, py::arg("window"), py::arg("file_types") = py::none(),
       py::arg("default_ext") = "", py::arg("file_name") = "",
       py::arg("start_dir") = "",
       "Ask for a file to open. Returns the path, or None if cancelled. file_types is "
       "a list of (label, pattern) pairs, e.g. [('Text', '*.txt')].");

    m.def("save_file", [](py::object window, py::object file_types,
                          const std::string& default_ext,
                          const std::string& file_name,
                          const std::string& start_dir) -> py::object {
        RequireUIThread();
        ui::FileDialog dialog;
        ui::FilePath path;
        if (!dialog.BrowseForFile(ResolveWindow(window), path, false,
                                  ToFileTypes(file_types), -1, default_ext, file_name,
                                  ui::FilePath(start_dir))) {
            return py::none();
        }
        return py::str(path.ToString());
    }, py::arg("window"), py::arg("file_types") = py::none(),
       py::arg("default_ext") = "", py::arg("file_name") = "",
       py::arg("start_dir") = "",
       "Ask for a file to save to. Returns the path, or None if cancelled.");

    m.def("open_files", [](py::object window, py::object file_types,
                           const std::string& default_ext,
                           const std::string& start_dir) -> py::object {
        RequireUIThread();
        ui::FileDialog dialog;
        std::vector<ui::FilePath> paths;
        if (!dialog.BrowseForFiles(ResolveWindow(window), paths,
                                   ToFileTypes(file_types), -1, default_ext,
                                   ui::FilePath(start_dir))) {
            return py::none();
        }
        py::list result;
        for (const auto& path : paths) {
            result.append(path.ToString());
        }
        return result;
    }, py::arg("window"), py::arg("file_types") = py::none(),
       py::arg("default_ext") = "", py::arg("start_dir") = "",
       "Ask for several files. Returns a list of paths, or None if cancelled.");

    m.def("browse_folder", [](py::object window,
                              const std::string& start_dir) -> py::object {
        RequireUIThread();
        ui::FileDialog dialog;
        ui::FilePath path;
        if (!dialog.BrowseForFolder(ResolveWindow(window), path, ui::FilePath(start_dir))) {
            return py::none();
        }
        return py::str(path.ToString());
    }, py::arg("window"), py::arg("start_dir") = "",
       "Ask for a folder. Returns the path, or None if cancelled.");

    m.def("browse_folders", [](py::object window,
                               const std::string& start_dir) -> py::object {
        RequireUIThread();
        ui::FileDialog dialog;
        std::vector<ui::FilePath> paths;
        if (!dialog.BrowseForFolders(ResolveWindow(window), paths, ui::FilePath(start_dir))) {
            return py::none();
        }
        py::list result;
        for (const auto& path : paths) {
            result.append(path.ToString());
        }
        return result;
    }, py::arg("window"), py::arg("start_dir") = "",
       "Ask for several folders. Returns a list of paths, or None if cancelled.");

    // ---- TrayIcon --------------------------------------------------------
    py::enum_<ui::TrayIconMessageType>(m, "TrayIconMessageType")
        .value("LeftClick", ui::TrayIconMessageType::kLeftClick)
        .value("LeftDoubleClick", ui::TrayIconMessageType::kLeftDoubleClick)
        .value("RightClick", ui::TrayIconMessageType::kRightClick)
        .value("RightDoubleClick", ui::TrayIconMessageType::kRightDoubleClick)
        .value("MiddleClick", ui::TrayIconMessageType::kMiddleClick)
        .value("MouseMove", ui::TrayIconMessageType::kMouseMove)
        .value("ShowBalloon", ui::TrayIconMessageType::kShowBalloon);

    {
        // An owning holder, unusually for this project: dui creates tray icons as
        // unique_ptr and never destroys them itself, so Python is the owner here.
        auto cls = py::class_<ui::TrayIcon>(m, "TrayIcon", "An icon in the system tray.");

        cls.def_static("create", [](py::object window, const std::string& icon_path,
                                    const std::string& tooltip) {
            // dui takes the owning window; without one the tray icon has nothing to
            // route its messages through.
            ui::Window* owner = ResolveWindow(window);
            auto icon = ui::TrayIcon::Create(owner, icon_path, tooltip);
            if (!icon) {
                throw std::runtime_error("dui: could not create the tray icon");
            }
            return icon.release();
        }, py::arg("window"), py::arg("icon_path"), py::arg("tooltip") = "",
           "Create and show a tray icon. Python owns the result.");

        cls.def("set_icon", [](ui::TrayIcon& self, py::object window,
                               const std::string& icon_path) -> bool {
            return self.SetIcon(ResolveWindow(window), icon_path);
        }, py::arg("window"), py::arg("icon_path"));

        cls.def("set_tooltip", &ui::TrayIcon::SetTooltip, py::arg("tooltip"));
        cls.def("show_balloon", &ui::TrayIcon::ShowBalloon, py::arg("title"),
                py::arg("content"), py::arg("timeout_ms") = 3000);
        cls.def("hide", &ui::TrayIcon::Hide);
        cls.def("show", &ui::TrayIcon::Show);
        cls.def("is_visible", &ui::TrayIcon::IsTrayVisible);
        cls.def("remove", &ui::TrayIcon::Remove);

        // Same shape as the event bridge: the lambda captures an integer, and the
        // Python callable lives in the registry, so no py::object is ever destroyed
        // on a thread without the GIL.
        cls.def("set_message_callback", [](ui::TrayIcon& self, py::object callable) {
            Registry* registry = GetRegistry();
            if (registry == nullptr) {
                throw std::runtime_error("dui is not initialised");
            }
            const std::uint64_t id = registry->AddCallback(std::move(callable), nullptr);
            self.SetMessageCallback(
                [id](ui::TrayIconMessageType type, int32_t x, int32_t y) {
                    py::gil_scoped_acquire gil;
                    Registry* live = GetRegistry();
                    if (live == nullptr) {
                        return;
                    }
                    try {
                        py::object fn = live->GetCallback(id);
                        if (!fn.is_none()) {
                            fn(type, x, y);
                        }
                    } catch (py::error_already_set& error) {
                        ReportPythonException(error);
                    } catch (...) {
                        WarnAboutCppException("unhandled C++ exception in a tray callback");
                    }
                });
        }, py::arg("callable"),
           "Call callable(message_type, x, y) on a tray icon event.");
    }
}

} // namespace pydui
