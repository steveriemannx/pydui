// Reporting Python exceptions from the places dui calls back into us.
//
// None of these may let an exception escape: dui dispatches events and virtuals
// through plain loops over std::function with no try around them, so an escaping
// exception unwinds through control and layout code that is not written for it. So
// every boundary reports and returns instead.
//
// Both helpers must hold the GIL.

#ifndef PYDUI_PY_ERRORS_H_
#define PYDUI_PY_ERRORS_H_

#include <pybind11/pybind11.h>

namespace pydui
{

namespace py = pybind11;

/** Print a caught Python exception, then clear it.
 *
 * The restore() matters. pybind11 builds error_already_set by calling PyErr_Fetch,
 * which *clears* the interpreter's error indicator -- so by the time the handler is
 * caught, PyErr_Print() has nothing to print and the exception disappears without a
 * trace. Putting it back first is what makes a raise inside an event handler visible
 * instead of silent; PyErr_Print then reports it and clears it again.
 */
inline void ReportPythonException(py::error_already_set& error)
{
    error.restore();
    PyErr_Print();
}

/** Warn about a C++ exception that arrived from a helper rather than from user code.
 *
 * Clears the error indicator first. pybind11's own cast_error sets one, so warning
 * while it is still set makes CPython raise
 * "SystemError: <class 'RuntimeWarning'> returned a result with an exception set"
 * instead -- which replaces a legible message with an inscrutable one.
 */
inline void WarnAboutCppException(const char* message)
{
    PyErr_Clear();
    PyErr_WarnEx(PyExc_RuntimeWarning, message, 1);
}

} // namespace pydui

#endif // PYDUI_PY_ERRORS_H_
