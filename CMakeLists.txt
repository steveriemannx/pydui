cmake_minimum_required(VERSION 4.0)

project(pydui CXX)

# The dui source tree this project binds: the sibling checkout of this repository
# (../dui), overridable with -DDUI_ROOT=<path>.
if(NOT DEFINED DUI_ROOT)
  set(DUI_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../dui")
  get_filename_component(DUI_ROOT "${DUI_ROOT}" ABSOLUTE)
endif()

if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_CURRENT_BINARY_DIR)
  message(FATAL_ERROR "Prevented in-tree build. Run: cmake -S . -B build")
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)   # match dui: strict -std=c++20

# ---------------------------------------------------------------------------
# dui, via its installed CMake package.
#
# Consuming the *installed* package rather than the source tree is deliberate:
# dui::app's INTERFACE link list names bare targets (dui, dui-cximage, dui_skia_libs)
# that only exist inside dui's own build tree, so an out-of-tree configure cannot
# resolve them. The installed duiConfig.cmake rebuilds the whole closure instead --
# Freetype/Fontconfig/ZLIB, dui::skia, and the macOS frameworks.
#
#   cmake --install <dui>/build --prefix <this dir>/.dui-prefix
# ---------------------------------------------------------------------------
if(NOT DEFINED DUI_PREFIX)
  set(DUI_PREFIX "${CMAKE_CURRENT_SOURCE_DIR}/.dui-prefix")
elseif(NOT IS_ABSOLUTE "${DUI_PREFIX}")
  # A wheel build passes a relative prefix (see pyproject.toml); CMake would resolve
  # it against the build directory, which is empty, so anchor it here.
  get_filename_component(DUI_PREFIX "${CMAKE_CURRENT_SOURCE_DIR}/${DUI_PREFIX}" ABSOLUTE)
endif()
if(NOT EXISTS "${DUI_PREFIX}/lib/cmake/dui/duiConfig.cmake")
  message(FATAL_ERROR
    "dui is not installed at DUI_PREFIX=${DUI_PREFIX}\n"
    "Build it first:\n"
    "  cmake --install ${DUI_ROOT}/build --prefix ${DUI_PREFIX}")
endif()

# On Unix outside Apple, dui links against pkg-config dependencies (Wayland, EGL,
# GLES, xkbcommon) whose imported targets its installed duiConfig.cmake refers to but
# does not recreate. Create them here first, or find_package(dui) fails with "the link
# interface of dui::dui contains PkgConfig::WAYLAND_CLIENT but the target was not
# found". Modules pkg-config does not know are skipped, so a dui built for another
# backend still resolves the rest.
if(UNIX AND NOT APPLE)
  find_package(PkgConfig QUIET)
  if(PkgConfig_FOUND)
    # Prefix, module-name transform: WAYLAND_CLIENT -> PkgConfig::WAYLAND_CLIENT
    # from pkg-config module wayland-client.
    foreach(_pydui_pc EGL GLESV2 WAYLAND_CLIENT WAYLAND_CURSOR WAYLAND_EGL XKBCOMMON)
      string(TOLOWER "${_pydui_pc}" _pydui_pc_module)
      string(REPLACE "_" "-" _pydui_pc_module "${_pydui_pc_module}")
      if(NOT TARGET PkgConfig::${_pydui_pc})
        pkg_check_modules(${_pydui_pc} QUIET IMPORTED_TARGET "${_pydui_pc_module}")
      endif()
    endforeach()
  endif()
endif()

list(APPEND CMAKE_PREFIX_PATH "${DUI_PREFIX}")
find_package(dui CONFIG REQUIRED)

# ---------------------------------------------------------------------------
# Python + pybind11
#
# Which interpreter matters: the extension is ABI-locked to it, so it must be the
# one that will import the module. Left to its own devices FindPython3 picks
# whatever it finds first, which on this machine is miniconda's 3.11 rather than
# the python3 on PATH -- and an extension built for 3.11 cannot be imported by
# 3.14. Pin it to PATH's python3 unless the caller overrides Python3_EXECUTABLE.
# ---------------------------------------------------------------------------
if(NOT DEFINED Python3_EXECUTABLE)
  find_program(_pydui_python3 NAMES python3)
  if(_pydui_python3)
    set(Python3_EXECUTABLE "${_pydui_python3}")
  endif()
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module)
message(STATUS "pydui: building for ${Python3_EXECUTABLE} (${Python3_VERSION})")

# Take pybind11 from the *same* interpreter that will import the module, so the
# headers and the runtime agree (a Homebrew pybind11 could target another Python).
execute_process(
  COMMAND "${Python3_EXECUTABLE}" -m pybind11 --cmakedir
  OUTPUT_VARIABLE _pydui_pybind11_dir
  OUTPUT_STRIP_TRAILING_WHITESPACE
  RESULT_VARIABLE _pydui_pybind11_rc)
if(_pydui_pybind11_rc EQUAL 0 AND EXISTS "${_pydui_pybind11_dir}")
  list(APPEND CMAKE_PREFIX_PATH "${_pydui_pybind11_dir}")
endif()
find_package(pybind11 CONFIG REQUIRED)

# ---------------------------------------------------------------------------
# Generated bindings
#
# dui's ~95 control classes are registered by code generated from dui's own control
# factory, not by hand. The output is written into the source tree rather than the
# build tree so the binding surface shows up in diffs and can be reviewed; --check
# (a CTest below) fails when it has drifted from the dui revision it was made from.
# ---------------------------------------------------------------------------
if(NOT DEFINED DUI_SRC)
  set(DUI_SRC "${DUI_ROOT}" CACHE PATH "dui source tree")
endif()

execute_process(
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/gen_bindings.py"
          --dui-src "${DUI_SRC}" --out "${CMAKE_CURRENT_SOURCE_DIR}/src/gen"
  RESULT_VARIABLE _pydui_gen_result
  ERROR_VARIABLE _pydui_gen_error)
if(NOT _pydui_gen_result EQUAL 0)
  message(FATAL_ERROR "binding generation failed:\n${_pydui_gen_error}")
endif()

file(GLOB PYDUI_GENERATED CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/gen/*.cpp")

# ---------------------------------------------------------------------------
# The extension module
#
# pybind11_add_module rather than a bare add_library(MODULE): it sets the
# interpreter-specific suffix (_native.cpython-314-darwin.so) that CMake's plain
# MODULE default (.so) does not, plus the empty prefix and the pybind11/Python
# include paths. OUTPUT_NAME must match the name in PYBIND11_MODULE(), because
# that is what fixes the PyInit_<name> symbol the interpreter looks for.
# ---------------------------------------------------------------------------
pybind11_add_module(pydui_native
  src/app.cpp
  src/bind_binding.cpp
  src/bind_core.cpp
  src/bind_image.cpp
  src/bind_layout.cpp
  src/bind_listctrl.cpp
  src/bind_managers.cpp
  src/bind_menu.cpp
  src/bind_propertygrid.cpp
  src/bind_types.cpp
  src/bind_utils.cpp
  src/bind_window.cpp
  src/guard.cpp
  src/module.cpp
  src/py_window.cpp
  src/registry.cpp
  ${PYDUI_GENERATED}
)

target_include_directories(pydui_native PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")

# dui::dui already carries dui::skia: the Skia archives follow libdui.a on the link
# line, which static-link order requires.
target_link_libraries(pydui_native PRIVATE dui::dui)

set_target_properties(pydui_native PROPERTIES OUTPUT_NAME "_native")

if(DEFINED SKBUILD)
  # A wheel build: scikit-build-core packages what the project installs, so the
  # extension is installed into the wheel's dui/ package rather than written back
  # into the source tree.
  install(TARGETS pydui_native LIBRARY DESTINATION dui)
else()
  # The PYTHONPATH workflow: drop it straight into python/dui so `import dui` works
  # with no install step.
  set_target_properties(pydui_native PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/python/dui")
endif()

# Only the archives actually referenced get pulled out of libdui.a, which is what
# keeps the unused CEF/WebView2 members off the link. macOS ld needs an explicit
# -dead_strip for that; ELF linkers already drop unreferenced archive members.
if(APPLE)
  target_link_options(pydui_native PRIVATE "-Wl,-dead_strip")
endif()

# ---------------------------------------------------------------------------
# Resources
#
# dui resolves its default resource path from the *executable's* directory, which for
# a Python process is the interpreter (src/Utils/FilePathUtil.cpp uses
# _NSGetExecutablePath on macOS). It can therefore never find anything inside
# site-packages, so the bindings always pass an explicit path -- and this copy is what
# they pass by default.
# ---------------------------------------------------------------------------
set(PYDUI_RESOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/python/dui/resources")
if(DEFINED SKBUILD)
  # Into the wheel's package, alongside the extension.
  install(DIRECTORY "${DUI_RESOURCES_DIR}/" DESTINATION dui/resources)
else()
  add_custom_command(TARGET pydui_native POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E copy_directory
            "${DUI_RESOURCES_DIR}" "${PYDUI_RESOURCE_DIR}"
    COMMENT "Staging dui resources into the package")
endif()

# ---------------------------------------------------------------------------
# Tests
#
# The drift check matters most: the bindings are generated from another repository's
# source and checked in, so a dui that moved ahead would leave them describing classes
# that no longer exist -- with no other symptom.
# ---------------------------------------------------------------------------
enable_testing()

# Python3_EXECUTABLE is already resolved above, together with the matching pybind11.
add_test(NAME generated_bindings_up_to_date
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/gen_bindings.py"
          --dui-src "${DUI_SRC}" --out "${CMAKE_CURRENT_SOURCE_DIR}/src/gen" --check)

add_test(NAME dui_conformance
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_conformance.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_smoke
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/smoke.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_control_api
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_control_api.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_binding
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_binding.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_xml_mode
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_xml_mode.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_file_dialogs
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_file_dialogs.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_image
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_image.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_managers
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_managers.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_propertygrid
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_propertygrid.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_listctrl
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_listctrl.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

add_test(NAME dui_memory_resources
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_memory_resources.py"
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

# The stubs are generated from the built module, so this only makes sense after a
# build -- and its job is to notice when the bindings moved and they did not.
add_test(NAME stubs_up_to_date
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/gen_stubs.py"
          --out "${CMAKE_CURRENT_SOURCE_DIR}/python/dui/__init__.pyi" --check
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

set_tests_properties(dui_conformance dui_smoke dui_control_api dui_binding
                     dui_xml_mode dui_file_dialogs dui_image dui_managers
                     dui_propertygrid dui_listctrl dui_memory_resources
                     stubs_up_to_date PROPERTIES
  ENVIRONMENT "PYTHONPATH=${CMAKE_CURRENT_SOURCE_DIR}/python"
  TIMEOUT 120)
