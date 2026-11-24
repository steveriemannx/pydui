"""Parsers for the dui source tree.

The bindings are generated from dui's own sources rather than hand-written, because
dui has ~95 bindable control classes and the list changes as the library grows. Each
parser here reads one authoritative table and asserts a hard count, so that a change
in dui shows up as a configure-time failure rather than as bindings that are quietly
missing a class.

Nothing here writes anything; gen_bindings.py consumes these.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

#    #define  DUI_CTR_OPTIONBOX   ("OptionBox")
# Indented, and with more than one space after `#define`, in the real file.
_MACRO_RE = re.compile(r'^\s*#define\s+(DUI_CTR_[A-Z0-9_]+)\s+\("([^"]*)"\)', re.MULTILINE)

# {DUI_CTR_BOX,  [](Window* pWindow) { return new Box(pWindow); }},
_FACTORY_ENTRY_RE = re.compile(
    r'\{\s*(DUI_CTR_[A-Z0-9_]+)\s*,\s*\[\]\s*\(\s*Window\s*\*\s*\w+\s*\)\s*'
    r'\{\s*return\s+new\s+([A-Za-z_]\w*)\s*\('
)

# Expected sizes, from the dui revision these bindings were generated against. A
# mismatch means dui changed: re-run the generator and review the diff rather than
# editing these numbers, which exist to make the change loud.
EXPECTED_MACROS = 131
EXPECTED_FACTORY_ENTRIES = 115


class DuilSourceError(RuntimeError):
    """A dui table did not parse, or did not have the expected shape."""


@dataclass(frozen=True)
class ControlClass:
    """One entry of dui's control factory."""

    type_name: str   # DUI_CTR_* string, e.g. "VBox"
    cxx_name: str    # the C++ type the factory constructs, e.g. "VBox"

    @property
    def qualified(self) -> str:
        return f"ui::{self.cxx_name}"


def read_macros(defs_header: Path) -> dict[str, str]:
    """DUI_CTR_* macro name -> the class-name string it expands to."""
    text = defs_header.read_text(encoding="utf-8")
    macros = {name: value for name, value in _MACRO_RE.findall(text)}
    if len(macros) != EXPECTED_MACROS:
        raise DuilSourceError(
            f"{defs_header}: parsed {len(macros)} DUI_CTR_* macros, expected "
            f"{EXPECTED_MACROS}. dui's control list changed -- regenerate and review."
        )
    return macros


def _extract_factory_map(text: str) -> str:
    """The text of the createControlMap initializer.

    Sliced by brace depth rather than by a closing-pattern regex, because the file
    contains further DUI_CTR_* uses elsewhere and a lazy match would stop early.
    """
    marker = "createControlMap"
    start = text.find(marker)
    if start < 0:
        raise DuilSourceError("createControlMap not found in WindowBuilder.cpp")

    open_brace = text.find("{", text.find("=", start))
    if open_brace < 0:
        raise DuilSourceError("createControlMap initializer not found")

    depth = 0
    for index in range(open_brace, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace : index + 1]
    raise DuilSourceError("createControlMap initializer is not brace-balanced")


def read_factory(window_builder: Path, macros: dict[str, str]) -> list[ControlClass]:
    """dui's control factory, in source order.

    This is the authoritative list of what can be constructed and what it is called:
    the map keys are the same strings Control::GetType() returns and the same ones XML
    uses for the class attribute. Note it is a function-local static inside a private
    method, so it cannot be enumerated at runtime -- parsing is the only way.
    """
    entries = _FACTORY_ENTRY_RE.findall(_extract_factory_map(window_builder.read_text(encoding="utf-8")))

    if len(entries) != EXPECTED_FACTORY_ENTRIES:
        raise DuilSourceError(
            f"{window_builder}: parsed {len(entries)} factory entries, expected "
            f"{EXPECTED_FACTORY_ENTRIES}. dui's control list changed -- regenerate and review."
        )

    classes: list[ControlClass] = []
    seen: set[str] = set()
    for macro, cxx_name in entries:
        if macro not in macros:
            raise DuilSourceError(f"{macro} is used by the factory but never defined in dui_defs.h")
        type_name = macros[macro]
        if type_name in seen:
            raise DuilSourceError(f"duplicate control type name {type_name!r}")
        seen.add(type_name)
        classes.append(ControlClass(type_name=type_name, cxx_name=cxx_name))

    return classes


# ---------------------------------------------------------------------------
# C++ type hierarchy
#
# dui builds most of its controls from CRTP mixins, so the class a factory entry
# constructs is often a typedef of a template instantiation:
#
#     template<typename T = Control> class LabelTemplate : public T, public LabelOwner;
#     typedef LabelTemplate<Control> Label;
#     typedef ButtonTemplate<Control> Button;      // ButtonTemplate : LabelTemplate<T>
#
# Resolving "what is Button's base?" therefore means expanding typedefs, substituting
# template arguments, and mapping instantiations back to the names dui actually
# exposes. Discarding the arguments at any step loses the substitution and leaks a
# bare "T" as if it were a class name, so TypeRef carries them the whole way.
# ---------------------------------------------------------------------------

_TYPEDEF_RE = re.compile(r"typedef\s+(\w+)\s*<([^<>]*(?:<[^<>]*>[^<>]*)*)>\s*(\w+)\s*;")
_CLASS_KEYWORD_RE = re.compile(r"\b(?:class|struct)\s+(?:\w+_API\s+)?(\w+)\s*(?::([^{;]+))?\{")

# Bases that exist in C++ but have no place in the Python API: internal interfaces,
# and the weak-callback root that PlaceHolder inherits virtually.
SKIPPED_BASES = {
    "SupportWeakCallback",
    "PlaceHolder",
    "IListBoxOwner",
    "IListBoxItem",
    "IListCtrlViewItem",
    "INativeWindow",
    "LabelOwner",
}


@dataclass(frozen=True)
class TypeRef:
    """A type as written: a name plus any template arguments."""

    name: str
    args: tuple[str, ...] = ()

    def key(self) -> str:
        return self.name if not self.args else f"{self.name}<{','.join(self.args)}>"


def _split_top_level(text: str) -> list[str]:
    """Split on commas that are not inside angle brackets."""
    parts, depth, current = [], 0, ""
    for char in text:
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current)
    return [part.strip() for part in parts if part.strip()]


def _parse_type_ref(text: str) -> TypeRef | None:
    text = text.strip()
    match = re.match(r"(\w+)\s*(?:<(.+)>)?$", text, re.DOTALL)
    if not match:
        return None
    name, args = match.group(1), match.group(2)
    return TypeRef(name, tuple(_split_top_level(args)) if args else ())


def _parse_base_clause(clause: str) -> list[TypeRef]:
    """Base types from a `: public A, public B<T>` clause.

    SKIPPED_BASES is deliberately not applied here. Those interfaces are not bindable,
    but they are how a class acquires a capability: LabelOwner is what gives a control
    its text API, so deciding whether to bind set_text means seeing it in the graph.
    The filtering happens where a base is chosen instead.
    """
    bases = []
    for part in _split_top_level(clause):
        part = re.sub(r"^(?:public|protected|private)\s+", "", part.strip())
        part = re.sub(r"^virtual\s+", "", part).strip()
        ref = _parse_type_ref(part)
        if ref is not None:
            bases.append(ref)
    return bases


@dataclass
class Hierarchy:
    """The C++ inheritance graph, flattened enough to answer "what is X's base?"."""

    # alias -> the template instantiation it names
    typedefs: dict[str, TypeRef]
    # class -> its direct bases
    bases: dict[str, list[TypeRef]]
    # template -> (parameter names, direct bases written in terms of them)
    templates: dict[str, tuple[list[str], list[TypeRef]]]
    # (template, args) -> the alias that names that instantiation, e.g.
    # LabelTemplate<Control> -> "Label". This is what turns an expanded base back into
    # a name a binding can declare.
    instantiations: dict[str, str]

    def base_of(self, cxx_name: str, registered: set[str]) -> str | None:
        """The nearest ancestor that is itself one of `registered`.

        Breadth-first, so a nearer ancestor wins: Button must resolve to Label rather
        than to Control, or its bindings would lose the text methods.
        """
        queue = [TypeRef(cxx_name)]
        seen: set[str] = set()
        while queue:
            ref = queue.pop(0)
            if ref.key() in seen:
                continue
            seen.add(ref.key())
            for parent in self.expand(ref):
                named = self.name_of(parent)
                if named is not None and named in registered and named != cxx_name:
                    return named
                queue.append(parent)
        return None

    def name_of(self, ref: TypeRef) -> str | None:
        """The name this type is known by, if it is a name at all.

        An instantiation that has a typedef resolves to the alias, so
        LabelTemplate<Control> answers "Label" -- which is what a pybind11 base
        declaration needs.
        """
        if ref.args:
            return self.instantiations.get(ref.key())
        return ref.name

    def ancestors(self, cxx_name: str) -> set[str]:
        """Every ancestor's name, registered or not.

        Used to answer capability questions -- does this control carry the LabelOwner
        text interface, is it a container -- which follow the real C++ hierarchy even
        through classes that have no Python counterpart of their own.
        """
        found: set[str] = set()
        queue = [TypeRef(cxx_name)]
        seen: set[str] = set()
        while queue:
            ref = queue.pop(0)
            key = ref.key()
            if key in seen:
                continue
            seen.add(key)
            for parent in self.expand(ref):
                if parent.name not in found:
                    found.add(parent.name)
                queue.append(parent)
        return found

    def reaches(self, cxx_name: str, target: str) -> bool:
        """Whether `target` is anywhere in this type's hierarchy.

        Unlike ancestors(), this follows typedefs and reports the name they resolve
        to as well. `RichText` is `RichTextT<Control>`, so a walk that only records
        base-clause names sees Control and never RichTextT -- which is where
        RichText's SetText actually lives.
        """
        seen: set[str] = set()
        queue = [TypeRef(cxx_name)]
        while queue:
            ref = queue.pop(0)
            if ref.key() in seen:
                continue
            seen.add(ref.key())

            if ref.name == target:
                return True
            if not ref.args and ref.name in self.typedefs:
                resolved = self.typedefs[ref.name]
                if resolved.name == target:
                    return True
                queue.append(resolved)
            for parent in self.expand(ref):
                if parent.name == target:
                    return True
                queue.append(parent)
        return False

    def ancestor_chain(self, cxx_name: str) -> list[str]:
        """Ancestors nearest-first, as C++ name lookup would see them."""
        ordered: list[str] = []
        seen: set[str] = set()
        queue = [TypeRef(cxx_name)]
        while queue:
            ref = queue.pop(0)
            if ref.key() in seen:
                continue
            seen.add(ref.key())
            for parent in self.expand(ref):
                if parent.name not in ordered:
                    ordered.append(parent.name)
                queue.append(parent)
        return ordered

    def expand(self, ref: TypeRef) -> list[TypeRef]:
        """The direct bases of `ref`, with template arguments substituted."""
        if not ref.args and ref.name in self.typedefs:
            ref = self.typedefs[ref.name]

        template = self.templates.get(ref.name)
        if template is None:
            return list(self.bases.get(ref.name, []))

        parameters, template_bases = template
        mapping = dict(zip(parameters, ref.args))
        return [self._substitute(base, mapping) for base in template_bases]

    def _substitute(self, base: TypeRef, mapping: dict[str, str]) -> TypeRef:
        name = mapping.get(base.name, base.name)
        # Substitute inside the arguments too: LabelTemplate<InheritType> with
        # InheritType=Control has to become LabelTemplate<Control>, or the lookup in
        # `instantiations` misses and the name is lost.
        args = tuple(mapping.get(arg, arg) for arg in base.args)
        return TypeRef(name, args)


def _template_parameters_before(text: str, position: int) -> list[str] | None:
    """Template parameter names, if a `template<...>` clause immediately precedes.

    "Immediately" is the point: a plain `class X : public Y` further down a file must
    not be mistaken for a template because some earlier declaration had parameters.
    """
    prefix = text[:position]
    last = None
    for match in re.finditer(r"template\s*<([^<>]*(?:<[^<>]*>[^<>]*)*)>", prefix):
        last = match
    if last is None or prefix[last.end() :].strip():
        return None
    return [
        part.split("=")[0].strip().split()[-1]
        for part in _split_top_level(last.group(1))
        if part.strip()
    ]


_CLASS_KEYWORD_WITH_KIND_RE = re.compile(
    r"\b(class|struct)\s+(?:\w+_API\s+)?(\w+)\s*(?::([^{;]+))?\{"
)


def _class_body(text: str, open_brace: int) -> str:
    depth = 0
    for index in range(open_brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace + 1 : index]
    return text[open_brace + 1 :]


#    void AttachClick(const EventCallback& callback, EventCallbackID callbackID = 0)
# On Control these are inline, with the event constant in the body; on WindowBase they
# are declarations whose definitions live in the .cpp. Either way the binding only
# needs the method name, because detaching goes through DetachEventByID(callbackID),
# which finds the callback by id without being told which event it was for.
# Anchored on leading whitespace, and the class bodies are deliberately *not* blanked:
# on Control these binders are inline definitions inside the class, so blanking would
# erase exactly what is being looked for. The character after the parameter list says
# which kind each one is -- `{` means the body is right there, `;` means it is defined
# in a .cpp somewhere, if at all.
_ATTACH_RE = re.compile(
    r"^[ \t]+void\s+(Attach\w+)\s*\(\s*const\s+EventCallback\s*&[^;{]*?\)\s*(\{|;)",
    re.MULTILINE,
)


def read_event_methods(header: Path) -> list[tuple[str, bool]]:
    """`(method name, defined inline)` for each Attach* declared in a header.

    The distinction matters because an inline method has no symbol in the archive:
    checking it against the symbol table would report every one of Control's binders as
    missing, when in fact they are defined a few lines up.
    """
    text = _strip_comments(header.read_text(encoding="utf-8"))
    return [(name, tail == "{") for name, tail in _ATTACH_RE.findall(text)]


def read_defined_methods(library: Path, candidates: list[str]) -> set[str]:
    """Which of these method names actually have a definition in the library.

    A header declaration is not a promise. dui declares
    WindowBase::AttachWindowDisplayScaleChangedMsg and never defines it anywhere, so
    binding it produces an extension module that fails to *load* -- the link succeeds
    because pybind11 builds a bundle with dynamic lookup, and the missing symbol only
    surfaces when the interpreter resolves it.

    Matched on the Itanium ABI's length prefix (`20AttachWindowCloseMsg`), because a
    plain substring search would see AttachLoading inside AttachLoadingStart.
    """
    symbols = subprocess.run(
        ["nm", "-g", str(library)], capture_output=True, text=True, check=False
    ).stdout
    return {name for name in candidates if f"{len(name)}{name}" in symbols}


def read_class_event_methods(include_root: Path, headers: set[Path],
                            defined: set[str]) -> dict[str, list[str]]:
    """Attach* event binders declared by each class, keyed by the declaring class.

    Separate from read_event_methods, which only looks at Control.h and WindowBase.h
    for the two *shared* sets. Plenty of classes declare their own on top of those --
    HyperLink::AttachLinkClick, Slider::AttachValueChanged, RichEdit::AttachTextChanged
    and twenty-odd on ListCtrl -- and those were reachable only through the generic
    attach_event(name, ...) until this existed.
    """
    per_class: dict[str, list[str]] = {}

    for header in sorted(headers):
        raw = apply_platform_guards(
            _strip_comments(header.read_text(encoding="utf-8")), defined)
        for match in _CLASS_KEYWORD_WITH_KIND_RE.finditer(raw):
            class_name = match.group(2)
            found = _ATTACH_RE.findall(_class_body(raw, match.end() - 1))
            if found:
                existing = per_class.setdefault(class_name, [])
                for name, _inline in found:
                    if name not in existing:
                        existing.append(name)
    return per_class


_ENUM_RE = "enum\\s+{name}\\s*(?::\\s*\\w+)?\\s*\\{{"


def read_enum_values(header: Path, enum_name: str) -> list[tuple[str, str]]:
    """`(name, value)` for each enumerator of a plain enum, in source order.

    Values may be implicit (the previous one plus one) or an explicit expression; the
    expression is kept as written and handed to the C++ compiler, which is the only
    thing that can evaluate dui's `kEventLast = kEventNone - 1` style entries.
    """
    text = _strip_comments(header.read_text(encoding="utf-8"))
    match = re.search(r"enum\s+" + re.escape(enum_name) + r"\s*(?::\s*\w+)?\s*\{", text)
    if match is None:
        return []

    depth = 0
    end = len(text)
    for index in range(match.end() - 1, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                end = index
                break
    body = text[match.end():end]

    values = []
    for entry in body.split(","):
        entry = entry.strip()
        if not entry:
            continue
        name, _, value = entry.partition("=")
        name = name.strip()
        if not re.fullmatch(r"\w+", name):
            continue
        values.append((name, value.strip()))
    return values


def camel_to_snake(name: str) -> str:
    """AttachRButtonDown -> attach_r_button_down, SetBkIconID -> set_bk_icon_id.

    The second pattern keeps an acronym together: splitting on every capital would
    turn SetBkIconID into set_bk_icon_i_d.
    """
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def read_declared_access(include_root: Path) -> dict[tuple[str, str], str]:
    """(class, method) -> the access specifier dui declared it under.

    Some containers make a method non-public on purpose. TreeView, for instance, puts
    AddItem in a private section with the comment "intentionally made private to
    indicate that they are forbidden; the related functions in TreeNode should be used
    instead". Binding it anyway -- which is what calling through the Box base would do
    -- would skip TreeView's own bookkeeping, so those methods are left out.
    """
    declared: dict[tuple[str, str], str] = {}
    methods = ("AddItem", "AddItemAt", "RemoveItem", "RemoveItemAt", "RemoveAllItems")

    for header in sorted(include_root.rglob("*.h")):
        text = _blank_class_bodies(_strip_comments(header.read_text(encoding="utf-8")))
        raw = _strip_comments(header.read_text(encoding="utf-8"))
        for match in _CLASS_KEYWORD_WITH_KIND_RE.finditer(text):
            kind, name = match.group(1), match.group(2)
            body = _class_body(raw, match.end() - 1)
            # A class body starts private; a struct body starts public.
            access = "private" if kind == "class" else "public"
            for line in body.splitlines():
                stripped = line.strip()
                if stripped in ("public:", "private:", "protected:"):
                    access = stripped[:-1]
                    continue
                for method in methods:
                    if re.search(rf"\b{method}\s*\(", stripped):
                        declared[(name, method)] = access
    return declared


def read_text_declarations(include_root: Path) -> dict[str, bool]:
    """Classes that declare a public SetText of their own -> whether it has a ToString.

    Separate from LabelOwner, which is the interface most controls get their text API
    through. RichText is the exception: it declares `bool SetText(const std::string&,
    bool bRedraw)` directly on the template, so a check that only looks for LabelOwner
    leaves it with no way to set its content at all.
    """
    declaring: dict[str, bool] = {}
    for header in sorted(include_root.rglob("*.h")):
        raw = _strip_comments(header.read_text(encoding="utf-8"))
        for match in _CLASS_KEYWORD_WITH_KIND_RE.finditer(raw):
            kind, name = match.group(1), match.group(2)
            body = _class_body(raw, match.end() - 1)

            # Both flags are collected in one pass over the body and combined
            # afterwards: ToString can be declared above or below SetText, so
            # deciding on the fly would depend on source order.
            has_set_text = False
            has_to_string = False
            access = "private" if kind == "class" else "public"
            for line in body.splitlines():
                stripped = line.strip()
                if stripped in ("public:", "private:", "protected:"):
                    access = stripped[:-1]
                elif access == "public":
                    if re.search(r"\bSetText\s*\(\s*const std::string", stripped):
                        has_set_text = True
                    elif re.search(r"\bToString\s*\(\s*\)\s*const", stripped):
                        has_to_string = True

            if has_set_text:
                declaring[name] = declaring.get(name, False) or has_to_string
    return declaring


_COND_RE = re.compile(r"^\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)$")
_DEFINED_RE = re.compile(r"defined\s*\(?\s*(\w+)\s*\)?")
_INCLUDE_RE = re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE)


def _eval_condition(rest: str, defined: set[str]) -> bool:
    """Evaluate the subset of #if conditions dui uses, keeping code when unsure.

    Only `defined(X)`, `!`, `&&` and `||` appear in the headers. Anything more
    elaborate is treated as true, which errs towards parsing a declaration that may
    not be compiled -- a duplicate binding is easier to notice than a missing one.
    """
    text = rest.strip()
    if not text or any(token in text for token in ("(", ")") if token not in "()"):
        pass

    # `defined(X)` / `defined X` -> 1 or 0.
    def replace(match: re.Match) -> str:
        return "1" if match.group(1) in defined else "0"

    expression = _DEFINED_RE.sub(replace, text)
    if not expression or any(ch.isalpha() for ch in expression.replace("true", "").replace("false", "")):
        return True
    try:
        return bool(eval(expression.replace("||", " or ").replace("&&", " and ")
                         .replace("!", " not "), {"__builtins__": {}}, {}))
    except Exception:
        return True


def apply_platform_guards(text: str, defined: set[str]) -> str:
    """Blank the regions the target platform does not compile.

    dui dispatches whole classes by platform -- RichEdit.h includes one of three
    implementation headers depending on DUI_BUILD_FOR_*. Without this, every variant's
    methods get attributed to the same class name, and the bindings reference members
    that the build never compiled.
    """
    out = list(text)
    stack: list[list[bool]] = []   # [active, taken-so-far]
    position = 0

    for line in text.splitlines(keepends=True):
        match = _COND_RE.match(line)
        if match:
            directive, rest = match.group(1), match.group(2)
            if directive in ("if", "ifdef", "ifndef"):
                if directive == "ifdef":
                    active = rest.strip() in defined
                elif directive == "ifndef":
                    active = rest.strip() not in defined
                else:
                    active = _eval_condition(rest, defined)
                stack.append([active, active])
            elif directive == "elif":
                if stack:
                    frame = stack[-1]
                    if frame[1]:
                        frame[0] = False
                    else:
                        frame[0] = _eval_condition(rest, defined)
                        frame[1] = frame[1] or frame[0]
            elif directive == "else":
                if stack:
                    frame = stack[-1]
                    frame[0] = not frame[1]
                    frame[1] = True
            elif directive == "endif":
                if stack:
                    stack.pop()
        elif any(not frame[0] for frame in stack):
            for index in range(position, position + len(line)):
                if out[index] != "\n":
                    out[index] = " "
        position += len(line)

    return "".join(out)


def reachable_headers(include_root: Path, entry: Path, defined: set[str]) -> set[Path]:
    """Headers actually included from `entry`, following platform guards.

    The point is the include lines inside a guarded block: dui's dispatcher headers
    name all three platform implementations, and only one of them is compiled.
    """
    seen: set[Path] = set()
    queue = [entry]

    while queue:
        path = queue.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)

        text = apply_platform_guards(
            _strip_comments(path.read_text(encoding="utf-8")), defined)
        for target in _INCLUDE_RE.findall(text):
            # dui headers are included as "dui/..." from the include root, and as
            # bare names relative to the includer.
            for candidate in (include_root / target, path.parent / target):
                if candidate.is_file():
                    queue.append(candidate)
                    break

    return seen


@dataclass(frozen=True)
class MethodDecl:
    """One public method declaration inside a class body."""

    name: str
    returns: str
    params: tuple[tuple[str, str, str | None], ...]   # (type, name, C++ default)
    is_const: bool
    is_static: bool


# A class-level member, at the four-space indent dui's headers use. Templates,
# typedefs and using-declarations are not methods; constructors and destructors start
# with the class name or a tilde, and are excluded by requiring an upper-case name.
#
# The tail is `;` (a declaration), `{` (an inline body on the same line) or the end of
# the line. The last one matters: dui writes some inline bodies with the brace on the
# *next* line --
#
#     virtual PropertyGridPropertyType GetPropertyType() const
#     {
#         return PropertyGridPropertyType::kNone;
#     }
#
# -- and _join_continued_declarations stops at the balanced `)`, so that first line
# arrives here with nothing after it. Requiring a terminator dropped every such method
# silently: PropertyGridProperty::GetPropertyType, the whole of GridBoxT, and
# ListCtrl*ViewItem's GetLabelText were all invisible to the bindings because of it.
_METHOD_DECL_RE = re.compile(
    r"^(?P<indent>\s{4})(?!template|typedef|using|friend|enum|struct|class|public|private|protected)"
    r"(?P<static>static\s+)?"
    r"(?P<ret>[A-Za-z_][\w:<>,\s\*&]*?)\s+"
    r"(?P<name>[A-Z]\w+)\s*\((?P<params>[^;{]*)\)\s*"
    r"(?P<const>const\b)?\s*(?:noexcept\b)?\s*(?P<tail>[;{=]|$)"
)


def _join_continued_declarations(body: str) -> list[str]:
    """Class-body lines, with declarations that span lines collapsed onto one.

    dui wraps long parameter lists, so a line-based scan would drop signatures like
    `virtual void SetStyle(const std::string& a,` / `int32_t b);`. Lines are joined
    until the parentheses balance.
    """
    joined: list[str] = []
    pending = ""
    depth = 0
    for line in body.splitlines():
        if pending:
            pending += " " + line.strip()
        else:
            pending = line
        depth += line.count("(") - line.count(")")
        if depth <= 0:
            joined.append(pending)
            pending = ""
            depth = 0
    if pending:
        joined.append(pending)
    return joined


def _split_parameters(text: str) -> tuple[tuple[str, str, str | None], ...]:
    """`(type, name, default)` for each parameter; `void` yields none.

    The C++ default is kept rather than dropped: dui leans on it heavily
    (`SetExpand(bool, bool bTriggerEvent = false)`), and without it every Python call
    would have to spell out arguments the header already supplies.
    """
    if not text.strip() or text.strip() == "void":
        return ()
    params = []
    for part in _split_top_level(text):
        default = None
        if "=" in part:
            part, _, default = part.partition("=")
            default = default.strip()
        part = part.strip()
        if not part:
            continue
        # Split off the trailing identifier as the name, keeping any * or & with the
        # type: matching the separator as `[\s*&]+` would swallow the star, turning
        # `const uint8_t* pData` into a parameter of type uint8_t.
        match = re.match(r"^(.*?)(\w+)$", part)
        if match and match.group(1).strip():
            params.append((match.group(1).strip(), match.group(2), default))
        else:
            params.append((part, "", default))
    return tuple(params)


def read_method_declarations(include_root: Path,
                             headers: set[Path] | None = None,
                             defined: set[str] | None = None) -> dict[str, list[MethodDecl]]:
    """Public methods per class, with overloads kept in source order.

    `headers` should be the reachable set from reachable_headers; without it, every
    file under include_root is read, including the platform variants dui did not
    compile -- which is how ui::RichEdit briefly came to have methods belonging to the
    Windows implementation.

    Only what a binding needs: dui's control APIs take and return plain values and
    control pointers, so there is no need to model const-ness of pointees or
    ref-qualifiers.
    """
    methods: dict[str, list[MethodDecl]] = {}

    for header in sorted(headers if headers is not None else include_root.rglob("*.h")):
        raw = _strip_comments(header.read_text(encoding="utf-8"))
        if defined is not None:
            # Declarations behind a platform guard the build did not take are
            # not members of the compiled class, and binding one produces a
            # module that fails to load rather than to link.
            raw = apply_platform_guards(raw, defined)
        for match in _CLASS_KEYWORD_WITH_KIND_RE.finditer(raw):
            kind, class_name = match.group(1), match.group(2)
            body = _class_body(raw, match.end() - 1)
            access = "private" if kind == "class" else "public"

            for line in _join_continued_declarations(body):
                stripped = line.strip()
                if stripped in ("public:", "private:", "protected:"):
                    access = stripped[:-1]
                    continue
                if access != "public":
                    continue

                decl = _METHOD_DECL_RE.match(line)
                if decl is None:
                    continue
                name = decl.group("name")
                # Constructors and destructors: the binding supplies those.
                if name == class_name or name.startswith("~"):
                    continue
                returns = re.sub(r"^(?:virtual|inline|explicit)\s+", "",
                                 decl.group("ret").strip())
                methods.setdefault(class_name, []).append(
                    MethodDecl(
                        name=name,
                        returns=returns,
                        params=_split_parameters(decl.group("params")),
                        is_const=bool(decl.group("const")),
                        is_static=bool(decl.group("static")),
                    )
                )
    return methods


def _strip_comments(text: str) -> str:
    """Blank out comments so their braces and semicolons cannot confuse the parsers."""
    out = list(text)
    index = 0
    while index < len(text):
        if text[index] == "/" and index + 1 < len(text):
            nxt = text[index + 1]
            if nxt == "/":
                end = text.find("\n", index)
                end = len(text) if end < 0 else end
            elif nxt == "*":
                found = text.find("*/", index + 2)
                end = len(text) if found < 0 else found + 2
            else:
                index += 1
                continue
            for pos in range(index, end):
                if out[pos] != "\n":
                    out[pos] = " "
            index = end
            continue
        index += 1
    return "".join(out)


def _blank_class_bodies(text: str) -> str:
    """Blank the interior of every class body, keeping the declarations themselves.

    Only namespace-scope declarations matter here. dui's CRTP classes each carry a
    member `typedef LabelTemplate<HBox> BaseClass;` naming their own base, and those
    would otherwise compete with the real public aliases: scanned first in file order,
    `BaseClass` wins the name, and every HBox-derived label silently resolves to
    something called BaseClass.

    Class bodies specifically, not "anything inside braces" -- every declaration in
    dui sits inside `namespace ui { ... }`, so blanking by brace depth would erase the
    entire file.
    """
    out = list(text)
    for match in list(_CLASS_KEYWORD_RE.finditer(text)):
        open_brace = match.end() - 1  # the regex consumes the opening brace
        depth = 0
        for index in range(open_brace, len(text)):
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    for pos in range(open_brace + 1, index):
                        if out[pos] != "\n":
                            out[pos] = " "
                    break
    return "".join(out)


def read_hierarchy(include_root: Path) -> Hierarchy:
    """Build the inheritance graph from dui's public headers."""
    typedefs: dict[str, TypeRef] = {}
    bases: dict[str, list[TypeRef]] = {}
    templates: dict[str, tuple[list[str], list[TypeRef]]] = {}
    instantiations: dict[str, str] = {}

    for header in sorted(include_root.rglob("*.h")):
        text = _blank_class_bodies(_strip_comments(header.read_text(encoding="utf-8")))

        for template_name, arguments, alias in _TYPEDEF_RE.findall(text):
            ref = TypeRef(template_name, tuple(_split_top_level(arguments)))
            typedefs[alias] = ref
            instantiations.setdefault(ref.key(), alias)

        for match in _CLASS_KEYWORD_RE.finditer(text):
            name, clause = match.group(1), match.group(2) or ""
            parsed = _parse_base_clause(clause)
            parameters = _template_parameters_before(text, match.start())
            if parameters is not None:
                # Symbolic: these bases mention the template's own parameters and are
                # only meaningful once an instantiation supplies arguments.
                templates[name] = (parameters, parsed)
            else:
                bases[name] = parsed

    return Hierarchy(
        typedefs=typedefs,
        bases=bases,
        templates=templates,
        instantiations=instantiations,
    )
