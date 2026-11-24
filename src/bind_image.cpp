// Bindings for decoding images, and for the bitmap that comes out.
//
// The ImageDecoder_* classes are deliberately not bound: dui registers one per format
// with its factory at startup and picks by file header, so binding them would only
// expose machinery the caller never chooses. What is bound is the entry point they
// serve -- GlobalManager::ImageDecoders() -- which takes bytes or a path and gives back
// a decoded bitmap.
//
// IBitmap has no save-to-file: dui only ever hands bitmaps to its own renderer. What it
// does have is LockPixelBits(), the pixels as width * height * 4 bytes, which is enough
// for Python's own image tooling to take over from there.
//
// The channel order is the platform's native one, not a fixed A-R-G-B: on macOS it was
// verified byte-for-byte against PIL as R-G-B-A (see tests/test_image.py, which is what
// caught the earlier claim being wrong). Skia's N32 layout differs by platform, so
// anything reading the bytes should check rather than assume.

#include "pydui.h"

#include <pybind11/pybind11.h>

#include <dui/dui.h>

#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace pydui
{

namespace py = pybind11;

namespace
{

/** Build the decode parameters dui's image pipeline expects.
 *
 * The struct is not bound itself: most of its fields are tuning knobs whose defaults
 * are what a caller wants, and the two that matter -- where the bytes come from and how
 * far to scale them -- are better as keyword arguments.
 */
ui::ImageDecodeParam MakeDecodeParam(const py::object& path, const py::object& data,
                                     float scale)
{
    ui::ImageDecodeParam param;
    param.m_fImageSizeScale = scale;

    const bool hasPath = !path.is_none();
    const bool hasData = !data.is_none();
    if (hasPath == hasData) {
        throw py::value_error("pass exactly one of 'path' or 'data'");
    }

    if (hasPath) {
        param.m_imageFilePath = ui::FilePath(path.cast<std::string>());
        return param;
    }

    // dui keeps the buffer rather than copying it, so it has to own one: the Python
    // bytes object may go away as soon as this function returns.
    auto bytes = data.cast<py::bytes>();
    char* buffer = nullptr;
    Py_ssize_t length = 0;
    if (PyBytes_AsStringAndSize(bytes.ptr(), &buffer, &length) != 0) {
        throw py::type_error("data must be a bytes object");
    }
    auto storage = std::make_shared<std::vector<std::uint8_t>>(
        reinterpret_cast<const std::uint8_t*>(buffer),
        reinterpret_cast<const std::uint8_t*>(buffer) + length);
    param.m_pFileData = storage;
    return param;
}

} // namespace

void BindImage(py::module_& m)
{
    // ---- the bitmap ------------------------------------------------------
    {
        auto cls = py::class_<ui::IBitmap, std::shared_ptr<ui::IBitmap>>(
            m, "IBitmap", "A decoded image. Read the pixels; dui has no encoder.");
        cls.def_property_readonly("width", &ui::IBitmap::GetWidth);
        cls.def_property_readonly("height", &ui::IBitmap::GetHeight);
        cls.def_property_readonly("size", &ui::IBitmap::GetSize,
                                  "As a UiSize, matching the control API.");
        cls.def("pixels", [](ui::IBitmap& self) -> py::bytes {
            // Locked, copied, unlocked: the lock is not held past this call, so a
            // bitmap the renderer is also using is not left locked.
            void* bits = self.LockPixelBits();
            if (bits == nullptr) {
                throw std::runtime_error("dui: the bitmap has no pixel data");
            }
            const std::size_t length =
                static_cast<std::size_t>(self.GetWidth()) * self.GetHeight() * 4;
            py::bytes result(static_cast<const char*>(bits), length);
            self.UnLockPixelBits();
            return result;
        }, "The pixels as bytes: width * height * 4. The channel order is the "
           "platform's native one -- verified as RGBA on macOS, but Skia's layout "
           "differs by platform, so check before relying on it. Alpha is premultiplied "
           "per the bitmap's alpha type.");
        cls.def("clone", [](ui::IBitmap& self) {
            // Clone says the caller releases the result, so Python owns this one.
            return std::shared_ptr<ui::IBitmap>(self.Clone());
        }, "A copy Python owns outright.");
        cls.def("__repr__", [](const ui::IBitmap& self) {
            return "<dui.IBitmap " + std::to_string(self.GetWidth()) + "x"
                 + std::to_string(self.GetHeight()) + ">";
        });
    }

    // ---- decoding --------------------------------------------------------
    m.def("decode_image", [](py::object path, py::object data, float scale) {
        ui::ImageDecodeParam param = MakeDecodeParam(path, data, scale);
        auto bitmap = ui::GlobalManager::Instance().ImageDecoders().DecodeImageData(param);
        if (!bitmap) {
            // Either no decoder claimed the format or the data was malformed; dui does
            // not distinguish, so neither can this.
            throw std::runtime_error(
                "dui: could not decode the image (unsupported format or bad data)");
        }
        return bitmap;
    }, py::arg("path") = py::none(), py::arg("data") = py::none(),
       py::arg("scale") = 1.0f,
       "Decode an image into an IBitmap. Pass either path or data (bytes). dui picks "
       "the decoder by the file header, so the format follows from the content rather "
       "than from the name -- there is no format argument, and no way to ask which "
       "formats are compiled in.");

}

} // namespace pydui
