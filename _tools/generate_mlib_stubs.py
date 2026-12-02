"""mlib の docstring から型スタブ(.pyi)を生成し、各 ``.py`` の隣へ置く。

mlib の公開関数・メソッドは型注釈を持たず、型は Google 形式の docstring
(``Args:`` の ``name (type):`` と ``Returns:``/``Yields:`` の先頭の ``type:``)にだけ書かれている。
Pylance/pyright は docstring を型として読まないため、そのままでは ``mlib.ls()`` などの
戻り値の型が分からず、補完・引数ヒントが出ない。このスクリプトは docstring の型を
注釈として書き出したスタブを作り、エディターに型を伝える。Pylance は ``.py`` の隣の ``.pyi`` を
設定なしで優先して読むため、mlib のフォルダーだけを開いた場合や、別のプロジェクトから mlib を
import した場合も補完が効く。

- 本体の ``.py`` は読むだけで変更しない。Python は実行時に ``.pyi`` を読まないため、Maya 2022
  (Python 3.7)の動作にも影響しない。スタブは Git で管理し、docstring の型を変えたら作り直して
  一緒にコミットする(``--check`` が古いスタブを検出する。静的解析・テストは検査しない)。
- 内容が変わったファイルだけを書き換え、元の ``.py`` が無くなったスタブ(先頭行が生成の印のもの)を削除する。
- 引数で戻り値の型が変わる ``ls``・``createNode``・``getConnections`` 等は、引数ごとの戻り値を
  ``@overload`` で補う。
  ``ls(type=...)`` の型名とクラスの対応は ``nodes/__init__.py`` の ``_WRAPPER_CLASSES`` から読む。
- ルートの ``__getattr__`` で取得する ``mlib.Joint`` 等のクラスは、``mlib/__init__.pyi`` に
  ``from .nodes import Joint as Joint`` の形で書き出す。対象と優先順位はルートの ``_CLASS_PACKAGES``・
  ``_EXCLUDED_CLASSES`` と各パッケージの ``__all__`` から、実行時と同じ規則で求める。
- docstring の型がPythonの型の式として読めない、または名前を解決できない場合は、その注釈を省く
  (エディター上は型不明になる)。``--report`` で一覧を表示する。

使い方::

    py -3 _tools/generate_mlib_stubs.py            # スタブを作り直す
    py -3 _tools/generate_mlib_stubs.py --report   # 省いた注釈も表示する
    py -3 _tools/generate_mlib_stubs.py --check    # 現在のスタブが最新かだけを確かめる(古ければ終了コード1)

通常のPython 3.9以降で動き、Mayaは不要。Pythonが無い環境では mayapy(Maya 2023以降)でも動く
(``generate_mlib_stubs.bat`` は ``py`` の 3.14〜3.9 を新しい順に探し、無ければ mayapy を使う)。どのPythonでも同じ内容を生成する。
"""

import argparse
import ast
import builtins
import contextlib
import re
import shutil
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
DEST = SOURCE
PACKAGE = "mlib"
SKIP_DIRS = {"__tests__", "_docs", "_tools", "__pycache__"}
# 生成したスタブの先頭行。この印で始まる .pyi だけを、元の .py が無くなったときに削除する。
HEADER_MARK = "# _tools/generate_mlib_stubs.py が"
HEADER = HEADER_MARK + " mlib の docstring から生成した型スタブ。直接編集しない。\n"

# スタブへ残すデコレーター。ほかの(Undo等の)デコレーターは引数と戻り値を変えないため省く。
KEPT_DECORATORS = {"property", "staticmethod", "classmethod", "dataclass", "total_ordering"}
CONTEXT_MANAGERS = {"contextmanager", "contextlib.contextmanager"}
TYPING_NAMES = {
    "Any",
    "Callable",
    "ContextManager",
    "Dict",
    "Generator",
    "Iterable",
    "Iterator",
    "Hashable",
    "List",
    "Literal",
    "Mapping",
    "NoReturn",
    "Optional",
    "Sequence",
    "Set",
    "TextIO",
    "Tuple",
    "Type",
    "Union",
}
# モジュール名を付けずに書かれた標準ライブラリの型と、型の式で使うモジュールのimport。
QUALIFIED = {"NotImplementedType": "types.NotImplementedType", "Match": "re.Match"}
MODULE_IMPORTS = {
    "types": "import types",
    "re": "import re",
    "contextlib": "import contextlib",
    "os": "import os",
    "pathlib": "import pathlib",
    "om2": "import maya.api.OpenMaya as om2",
}
# docstring で使われる、型名ではない慣用の呼び方の読み替え。
ALIASES = {
    "module": "ModuleType",
    "callable": "Callable[..., Any]",
    "function": "Callable[..., Any]",
    "iterable": "Iterable[Any]",
    "sequence": "Sequence[Any]",
    "any": "Any",
}
GENERIC_ALIASES = {"iterable": "Iterable", "sequence": "Sequence"}
# docstring の型を置き換える型。ContextDecorator は with に使える型として扱われない。
REPLACEMENTS = {"contextlib.ContextDecorator": "ContextDecorator"}
# 基底クラスへスタブだけで足すメンバー(ソースで定義済みの名前は足さない)。
# 未定義の属性を Any とみなし、基底クラスのメソッドの補完は残したまま、その警告を出さない。
# Node はソースの __getattr__ (docstring の戻り値は Plug)を使うため、ここには置かない。
LENIENT_GETATTR = "def __getattr__(self, name: str) -> Any: ..."
LENIENT_MEMBERS = {
    "Object": {"__getattr__": LENIENT_GETATTR},
    "Component": {"__getattr__": LENIENT_GETATTR},
    # getPlug() はマルチ・コンパウンドアトリビュートでも Plug 型になるため、[] と for も受け付ける。
    "Plug": {
        "__getattr__": LENIENT_GETATTR,
        "__getitem__": "def __getitem__(self, key: int | str) -> Plug: ...",
        "__iter__": "def __iter__(self) -> Iterator[Plug]: ...",
    },
}
# 置き換え先の型の定義。生成先の mlib/_stubtypes.pyi に書き出す(実行時には存在しないモジュール)。
STUB_TYPES = '''# _tools/generate_mlib_stubs.py が生成した、スタブだけで使う補助の型。実行時には存在しない。
import contextlib
from typing import Any, Callable, Generic, TypeVar

_F = TypeVar("_F", bound=Callable[..., Any])
_T = TypeVar("_T")


class ContextDecorator(contextlib.ContextDecorator, contextlib.AbstractContextManager[Any]):
    """with とデコレーターの両方に使えるコンテキスト。"""

    def __call__(self, func: _F) -> _F: ...


class GeneratorContextManager(contextlib.ContextDecorator, contextlib.AbstractContextManager[_T], Generic[_T]):
    """contextlib.contextmanager が返す、with とデコレーターの両方に使えるコンテキスト。"""

    def __enter__(self) -> _T: ...

    def __call__(self, func: _F) -> _F: ...
'''
BUILTIN_NAMES = set(dir(builtins))
SECTION = re.compile(
    r"^(\s*)(Args|Arguments|Returns|Yields|Raises|Note|Notes|Example|Examples"
    r"|Attributes|Warning|Warnings|See Also|Todo):\s*$"
)
ARG_LINE = re.compile(r"^\s*(\*{0,2}[A-Za-z_]\w*)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*:")


def _section_lines(doc, names):
    """docstring の指定セクション(Args等)の本文行を返す。

    Args:
        doc (str): ``inspect.cleandoc`` 済みの docstring。
        names (set[str]): 対象セクション名。

    Returns:
        list[str]: セクション見出しの次の行から、次の見出しの前までの行。無ければ空リスト。
    """
    lines = doc.splitlines()
    result, inside, indent = [], False, 0
    for line in lines:
        match = SECTION.match(line)
        if match:
            inside, indent = match.group(2) in names, len(match.group(1))
            continue
        if inside:
            if line.strip() and len(line) - len(line.lstrip()) <= indent:
                break
            result.append(line)
    return result


def _arg_types(doc):
    """``Args:`` の ``name (type):`` から引数名と型の文字列の対応を返す。

    Args:
        doc (str): docstring。

    Returns:
        dict[str, str]: ``*`` を除いた引数名から型の文字列への対応。
    """
    types = {}
    for line in _section_lines(doc, {"Args", "Arguments"}):
        match = ARG_LINE.match(line)
        if match:
            text = re.sub(r",\s*optional\s*$", "", match.group(2).strip())
            types.setdefault(match.group(1).lstrip("*"), text)
    return types


def _first_entry_type(lines):
    """セクション本文の最初の項目 ``type: 説明`` から型の文字列を返す。

    Args:
        lines (list[str]): セクションの本文行。

    Returns:
        str | None: 型の文字列。見つからなければNone。
    """
    for line in lines:
        if line.strip():
            match = re.match(r"^\s*(.+?):(\s|$)", line)
            return match.group(1).strip() if match else None
    return None


def _return_type(doc, is_property=False):
    """docstring から戻り値の型の文字列を返す。

    ``Returns:`` が無いプロパティは、Google 形式の先頭行 ``type: 説明`` を使う。
    ``Yields:`` はジェネレーターとして ``Iterator[...]`` に包む。

    Args:
        doc (str): docstring。
        is_property (bool): プロパティの getter か。

    Returns:
        str | None: 型の文字列。見つからなければNone。
    """
    text = _first_entry_type(_section_lines(doc, {"Returns"}))
    if text:
        return text
    text = _first_entry_type(_section_lines(doc, {"Yields"}))
    if text:
        return f"Iterator[{text}]"
    if is_property:
        return _first_entry_type(doc.splitlines()[:1])
    return None


def _is_accessor(node):
    """property の setter・deleter の定義(同じ名前の2つ目の def)かを返す。

    Args:
        node (ast.FunctionDef | ast.AsyncFunctionDef): 関数の定義。

    Returns:
        bool: ``@x.setter``・``@x.deleter`` が付いていればTrue。
    """
    return any(ast.unparse(d).endswith((".setter", ".deleter")) for d in node.decorator_list)


class _TypeChecker(ast.NodeVisitor):
    """型の式に許される構文かを調べ、使っている名前を集める。"""

    ALLOWED = (
        ast.Expression,
        ast.Name,
        ast.Attribute,
        ast.Subscript,
        ast.Tuple,
        ast.List,
        ast.BinOp,
        ast.BitOr,
        ast.Load,
        ast.Index if hasattr(ast, "Index") else ast.Load,
    )

    def __init__(self):
        self.names = set()
        self.ok = True

    def generic_visit(self, node):
        if isinstance(node, ast.Constant):
            # None・...・Literal の値だけを許す。
            if not (node.value is None or node.value is Ellipsis or isinstance(node.value, (str, int, bool))):
                self.ok = False
            return
        if not isinstance(node, self.ALLOWED):
            self.ok = False
            return
        if isinstance(node, ast.BinOp) and not isinstance(node.op, ast.BitOr):
            self.ok = False
            return
        if isinstance(node, ast.Name):
            self.names.add(node.id)
        elif isinstance(node, ast.Attribute):
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name):
                self.names.add(root.id)
                return
            self.ok = False
            return
        super().generic_visit(node)


# 型検査で、宣言元のクラス外(派生クラスを含む)から参照する内部属性。
_SHARED_ATTRIBUTES = {
    "Components": frozenset({"_shape", "_indices"}),
    "Joints": frozenset({"_items"}),
    "Node": frozenset({"_registry", "_mobject", "_dag_path", "_handle", "_fn_cache"}),
    "Plug": frozenset({"_registry", "_reader", "_node", "_mplug", "_attribute"}),
}


class ModuleStub:
    """1モジュール分のスタブを組み立てる。

    Args:
        name (str): ``mlib.nodes.node`` のようなモジュールの完全名。
        path (Path): 元の ``.py``。
        index (dict[str, str]): クラス名から定義モジュールの完全名への対応。
        overloads (dict[str, Callable]): ``Class.method`` 等の修飾名からオーバーロードの生成関数。
    """

    def __init__(self, name, path, index, overloads, collections=None, root_classes=None, forwards=None):
        self.name = name
        self.path = path
        self.source = path.read_text(encoding="utf-8")
        self.tree = ast.parse(self.source)
        self.index = index
        self.overloads = overloads
        self.collections = collections or {}
        self.root_classes = root_classes or {}
        self.forwards = forwards or {}
        self.bound = set()
        self.variables = set()
        self.imports = []
        self.extra_imports = {}
        self.typing = set()
        self.unresolved = []
        self.is_package = path.name == "__init__.py"

    # --- 名前と型 ---------------------------------------------------------------

    def _collect_bound(self):
        """モジュール直下で定義・importされる名前を集める。"""
        for stmt in self._top_level(self.tree.body):
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                for alias in stmt.names:
                    self.bound.add((alias.asname or alias.name).split(".")[0])
            elif isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                self.bound.add(stmt.name)
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        self.bound.add(target.id)
                        if self._namedtuple_fields(stmt.value) is None:
                            self.variables.add(target.id)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                self.bound.add(stmt.target.id)
                self.variables.add(stmt.target.id)

    @staticmethod
    def _top_level(body):
        """モジュール直下の文を、``if``・``try`` の中も含めて順に返す。

        Args:
            body (list[ast.stmt]): 文の列。

        Yields:
            ast.stmt: 関数・クラスの中を除く文。
        """
        for stmt in body:
            if isinstance(stmt, ast.If):
                yield from ModuleStub._top_level(stmt.body)
                yield from ModuleStub._top_level(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                yield from ModuleStub._top_level(stmt.body)
                for handler in stmt.handlers:
                    yield from ModuleStub._top_level(handler.body)
            else:
                yield stmt

    def _resolve_name(self, name):
        """型の式に出てくる名前を、スタブの中で使えるようにする。

        Args:
            name (str): 名前。

        Returns:
            bool: 使える(またはimportを追加した)ならTrue。
        """
        if name in self.variables:
            # 変数は型の式に使えない。
            return False
        if name in self.bound or name in BUILTIN_NAMES:
            return True
        if name in TYPING_NAMES:
            self.typing.add(name)
            return True
        if name == "ModuleType":
            self.extra_imports["ModuleType"] = "from types import ModuleType"
            return True
        if name == "Path":
            # 転送メソッドは引数の型を定義元と別のモジュールへ書き出すため、pathlib の Path を補う。
            self.extra_imports["Path"] = "from pathlib import Path"
            return True
        if name == "ContextDecorator":
            self.extra_imports[name] = "from mlib._stubtypes import ContextDecorator"
            return True
        if name in MODULE_IMPORTS:
            self.extra_imports[name] = MODULE_IMPORTS[name]
            return True
        module = self.index.get(name)
        if module:
            if module != self.name:
                self.extra_imports[name] = f"from {module} import {name}"
            return True
        return False

    def annotation(self, text, where):
        """docstring の型の文字列を、スタブの注釈として使える文字列にする。

        Args:
            text (str | None): docstring の型の文字列。
            where (str): 省いた場合の報告に使う場所の名前。

        Returns:
            str | None: 注釈の文字列。使えなければNone。
        """
        if not text:
            return None
        text = ALIASES.get(text) or text
        for word, replacement in ALIASES.items():
            text = re.sub(rf"(?<![\w.]){word}(?![\w.\[])", replacement, text)
        for word, replacement in GENERIC_ALIASES.items():
            text = re.sub(rf"(?<![\w.]){word}\[", replacement + "[", text)
        for word, replacement in REPLACEMENTS.items():
            text = text.replace(word, replacement)
        for word, replacement in QUALIFIED.items():
            text = re.sub(rf"(?<![\w.]){word}(?![\w])", replacement, text)
        # OpenMayaのクラスは om2.MObject のように書くが、MObject とだけ書かれた場合も補う。
        text = re.sub(r"(?<![\w.])(M[A-Z]\w+)", lambda m: m.group(1) if m.group(1) in self.bound else "om2." + m.group(1), text)
        try:
            tree = ast.parse(text, mode="eval")
        except SyntaxError:
            self.unresolved.append((where, text, "syntax"))
            return None
        checker = _TypeChecker()
        checker.visit(tree)
        if not checker.ok:
            self.unresolved.append((where, text, "not a type expression"))
            return None
        missing = sorted(name for name in checker.names if not self._resolve_name(name))
        if missing:
            self.unresolved.append((where, text, "unknown " + ", ".join(missing)))
            return None
        return text

    # --- 出力 -------------------------------------------------------------------

    def _docstring(self, node, indent):
        """定義の docstring を元のソースのまま書き出す行を返す。

        Args:
            node (ast.AST): モジュール・クラス・関数。
            indent (str): 書き出す字下げ。

        Returns:
            list[str]: docstring の行。無ければ空リスト。
        """
        body = getattr(node, "body", None)
        if not (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)):
            return []
        segment = ast.get_source_segment(self.source, body[0].value)
        return [indent + segment] if segment else []

    def _params(self, args, doc_types, qualname, overrides=None, kwonly_from=None):
        """引数リストを注釈付きの文字列にする。

        Args:
            args (ast.arguments): 元の引数。
            doc_types (dict[str, str]): docstring の引数の型。
            qualname (str): 報告用の修飾名。
            overrides (dict[str, tuple[str, bool]] | None): 引数名から(注釈, 既定値を持つか)。
            kwonly_from (str | None): この引数以降をキーワード専用にする。

        Returns:
            str: ``self, name: str = ...`` のような引数リスト。
        """
        overrides = overrides or {}
        positional = list(args.posonlyargs) + list(args.args)
        defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
        parts = []

        def render(arg, has_default):
            if arg.arg in overrides:
                note, has_default = overrides[arg.arg]
            elif arg.annotation is not None:
                note = ast.unparse(arg.annotation)
            elif arg.arg in ("self", "cls"):
                note = None
            else:
                note = self.annotation(doc_types.get(arg.arg), f"{qualname}({arg.arg})")
            text = arg.arg + (": " + note if note else "")
            if has_default:
                text += " = ..." if note else "=..."
            return text

        kwonly_started = False
        for position, (arg, default) in enumerate(zip(positional, defaults)):
            if kwonly_from and arg.arg == kwonly_from and not args.vararg:
                parts.append("*")
                kwonly_started = True
            if kwonly_started:
                parts.append(render(arg, default is not None))
                continue
            parts.append(render(arg, default is not None))
            if args.posonlyargs and position == len(args.posonlyargs) - 1:
                parts.append("/")
        if args.vararg:
            note = args.vararg.annotation and ast.unparse(args.vararg.annotation)
            note = note or self.annotation(doc_types.get(args.vararg.arg), f"{qualname}(*{args.vararg.arg})")
            parts.append("*" + args.vararg.arg + (": " + note if note else ""))
        elif args.kwonlyargs and not kwonly_started:
            parts.append("*")
        for arg, default in zip(args.kwonlyargs, args.kw_defaults):
            parts.append(render(arg, default is not None))
        if args.kwarg:
            note = args.kwarg.annotation and ast.unparse(args.kwarg.annotation)
            note = note or self.annotation(doc_types.get(args.kwarg.arg), f"{qualname}(**{args.kwarg.arg})")
            parts.append("**" + args.kwarg.arg + (": " + note if note else ""))
        return ", ".join(parts)

    def _function(self, node, indent, qualname, in_class):
        """関数・メソッドのスタブ行を返す。

        Args:
            node (ast.FunctionDef | ast.AsyncFunctionDef): 元の定義。
            indent (str): 字下げ。
            qualname (str): ``Class.method`` のような修飾名。
            in_class (bool): クラスの中の定義か。

        Returns:
            list[str]: スタブの行。
        """
        doc = ast.get_docstring(node) or ""
        decorators, is_property, is_context = [], False, False
        for decorator in node.decorator_list:
            text = ast.unparse(decorator)
            if text in CONTEXT_MANAGERS:
                is_context = True
            elif text in KEPT_DECORATORS or text.endswith((".setter", ".deleter")):
                decorators.append(text)
                is_property = is_property or text == "property"
        lines = []
        for variant in self.overloads.get(f"{self.name}:{qualname}", lambda _stub, _fn: [])(self, node):
            self.typing.update({"Literal"})
            self.extra_imports["overload"] = "from typing import overload"
            lines += [indent + "@overload", indent + variant]
        if lines:
            lines.append(indent + "@overload")
        lines += [indent + "@" + text for text in decorators]
        returns = ast.unparse(node.returns) if node.returns is not None else None
        if returns is None:
            override = self.overloads.get(f"{self.name}:{qualname}#return")
            returns = override(self, node) if override else self.annotation(_return_type(doc, is_property), qualname + "(return)")
            if returns and re.fullmatch(r"object( \| None)?", returns):
                # docstring の object は「任意の値」の意味。戻り値を object にすると、受け取った値を
                # float や str として使うたびに警告になるため Any にする。
                self.typing.add("Any")
                returns = "Any"
        if is_context:
            # contextmanager の戻り値は with にもデコレーターにも使える(ContextDecorator)。
            returns = "GeneratorContextManager[%s]" % (returns[len("Iterator[") : -1] if returns and returns.startswith("Iterator[") else "Any")
            self.typing.add("Any")
            self.extra_imports["GeneratorContextManager"] = "from mlib._stubtypes import GeneratorContextManager"
        if returns is None and node.name == "__init__":
            returns = "None"
        if in_class and node.name == "__new__":
            # docstring は基底の型(Node等)で書かれているため、Joint(...) 等の構築結果が基底の型にならないよう
            # 呼び出したクラス自身を返すとする。
            self.extra_imports["Self"] = "from typing_extensions import Self"
            returns = "Self"
        keyword = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        signature = "{} {}({}){}:".format(keyword, node.name, self._params(node.args, _arg_types(doc), qualname), " -> " + returns if returns else "")
        docstring = self._docstring(node, indent + "    ")
        if docstring:
            lines += [indent + signature, *docstring, indent + "    ..."]
        else:
            lines.append(indent + signature + " ...")
        return lines

    def _forward_function(self, node, module, owner, indent):
        """複数形のコレクションが要素へ転送する単数のメソッドのスタブ行を返す。

        実行時は ``Nodes.__getattr__``・``Components.__getattr__`` が各要素の同名メソッドを呼び、
        戻り値を保持順のリストで返す。引数は単数のメソッドと同じにし、戻り値をその型のリストにする。

        Args:
            node (ast.FunctionDef): 単数のメソッドの定義。
            module (str): 単数のメソッドを定義したモジュールの完全名。
            owner (str): 単数のメソッドを定義したクラス名。
            indent (str): 字下げ。

        Returns:
            list[str]: スタブの行。
        """
        doc = ast.get_docstring(node) or ""
        qualname = f"{owner}.{node.name}"
        override = self.overloads.get(f"{module}:{qualname}#return")
        returns = (owner if self._resolve_name(owner) else None) if override is _self_return else self.annotation(_return_type(doc), qualname + "(return)")
        if returns is None or re.fullmatch(r"object( \| None)?", returns):
            self.typing.add("Any")
            returns = "Any"
        signature = f"def {node.name}({self._params(node.args, _arg_types(doc), qualname)}) -> list[{returns}]:"
        text = f"各要素の :meth:`~{module}.{qualname}` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"
        return [indent + signature, indent + f'    """{text}"""', indent + "    ..."]

    def _value_type(self, value):
        """代入の右辺から、スタブで使う変数の型を推定する。

        Args:
            value (ast.expr): 右辺。

        Returns:
            str: 型の文字列。分からなければ ``Any``。
        """
        if isinstance(value, ast.Constant):
            return "None" if value.value is None else type(value.value).__name__
        literal = {ast.List: "list", ast.Tuple: "tuple", ast.Dict: "dict", ast.Set: "set", ast.ListComp: "list", ast.DictComp: "dict", ast.SetComp: "set"}
        for kind, text in literal.items():
            if isinstance(value, kind):
                return text
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
            name = value.func.id
            if name in ("frozenset", "set", "dict", "list", "tuple", "str", "int", "float"):
                return name
            if name[:1].isupper() and self._resolve_name(name):
                return name
        self.typing.add("Any")
        return "Any"

    def _class(self, node, indent, prefix=""):
        """クラスのスタブ行を返す。

        Args:
            node (ast.ClassDef): 元の定義。
            indent (str): 字下げ。
            prefix (str): 入れ子のクラスの修飾名の前置き。

        Returns:
            list[str]: スタブの行。
        """
        qualname = prefix + node.name
        lines = ["@" + ast.unparse(d) for d in node.decorator_list if ast.unparse(d) in KEPT_DECORATORS]
        lines = [indent + line for line in lines]
        bases = [ast.unparse(base) for base in node.bases] + [ast.unparse(k) for k in node.keywords]
        generic = GENERIC_COLLECTIONS.get(qualname)
        if generic:
            # 要素の型を引数に取る(ls(type="transform")[0] を Transform にする)。既定は基底の要素の型。
            variable, bound = generic
            self.extra_imports["TypeVar"] = "from typing_extensions import TypeVar"
            self.typing.add("Generic")
            lines.append(indent + f'{variable} = TypeVar("{variable}", bound={bound}, default={bound}, covariant=True)')
            bases.append(f"Generic[{variable}]")
        for base_index, base in enumerate(bases):
            if base in GENERIC_COLLECTIONS and self.collections.get(node.name):
                # 派生のコレクション(Joints 等)は、基底へ自分の要素の型を渡す。
                bases[base_index] = f"{base}[{self.collections[node.name]}]"
        lines.append(indent + "class {}{}:".format(node.name, "({})".format(", ".join(bases)) if bases else ""))
        inner = indent + "    "
        body = self._docstring(node, inner)
        defined = set()
        shared = _SHARED_ATTRIBUTES.get(qualname, ())

        def include_attribute(name):
            """公開・dunder・型検査で共有する属性を残す。"""
            return not name.startswith("_") or name.startswith("__") or name in shared

        item = generic[0] if generic else self.collections.get(node.name)
        if item:
            # コレクションの要素の型を補う(docstring は Node・Component 等の基底型で書かれている)。
            self.typing.update({"Iterator"})
            self.extra_imports["overload"] = "from typing import overload"
            self._resolve_name(item)
            body += [
                inner + f"def __iter__(self) -> Iterator[{item}]: ...",
                inner + "@overload",
                inner + f"def __getitem__(self, index: int) -> {item}: ...",
                inner + "@overload",
                inner + "def __getitem__(self, index: slice) -> %s: ..." % (f"{node.name}[{item}]" if generic else node.name),
            ]
            defined.update({"__iter__", "__getitem__"})
        for stmt in node.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name in defined and not _is_accessor(stmt):
                continue
            if isinstance(stmt, ast.FunctionDef) and generic and stmt.name == "__class_getitem__":
                # 要素の型の引数は Generic が受け持つ。
                continue
            if isinstance(stmt, ast.FunctionDef) and stmt.name == "__call__" and "type" in bases:
                # メタクラスの __call__ に戻り値の型があると、pyright は Container(...) 等の構築結果を
                # その型(Object)とみなす。省けば各クラスの __new__・__init__ から型を求める。
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body += self._function(stmt, inner, qualname + "." + stmt.name, True)
                defined.add(stmt.name)
            elif isinstance(stmt, ast.ClassDef):
                body += self._class(stmt, inner, qualname + ".")
                defined.add(stmt.name)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and include_attribute(stmt.target.id):
                body.append(inner + f"{stmt.target.id}: {ast.unparse(stmt.annotation)}" + (" = ..." if stmt.value is not None else ""))
                defined.add(stmt.target.id)
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name) and target.id not in defined and include_attribute(target.id):
                        body.append(inner + f"{target.id}: {self._value_type(stmt.value)}")
                        defined.add(target.id)
        # __init__ で設定する公開の属性も補完に出す。
        for stmt in node.body:
            if isinstance(stmt, ast.FunctionDef) and stmt.name == "__init__":
                for sub in ast.walk(stmt):
                    targets = sub.targets if isinstance(sub, ast.Assign) else ([sub.target] if isinstance(sub, ast.AnnAssign) else [])
                    for target in targets:
                        if (
                            isinstance(target, ast.Attribute)
                            and isinstance(target.value, ast.Name)
                            and target.value.id == "self"
                            and not target.attr.startswith("_")
                            and target.attr not in defined
                        ):
                            self.typing.add("Any")
                            body.append(inner + f"{target.attr}: Any")
                            defined.add(target.attr)
        for name, text in LENIENT_MEMBERS.get(qualname, {}).items():
            if name not in defined:
                self.typing.update({"Any", "Iterator"})
                body.append(inner + text)
        for name, (method, module, owner) in self.forwards.get(qualname, {}).items():
            if name not in defined:
                body += self._forward_function(method, module, owner, inner)
                defined.add(name)
        if not body:
            body = [inner + "..."]
        return lines + body

    @staticmethod
    def _namedtuple_fields(value):
        """``namedtuple("Name", ("a", "b"))`` の形なら、フィールド名を返す。

        Args:
            value (ast.expr): 代入の右辺。

        Returns:
            list[str] | None: フィールド名。namedtuple でなければNone。
        """
        if not (isinstance(value, ast.Call) and ast.unparse(value.func) in ("namedtuple", "collections.namedtuple") and len(value.args) == 2):
            return None
        fields = value.args[1]
        if isinstance(fields, ast.Constant) and isinstance(fields.value, str):
            return fields.value.replace(",", " ").split()
        if isinstance(fields, (ast.List, ast.Tuple)) and all(isinstance(e, ast.Constant) for e in fields.elts):
            return [str(e.value) for e in fields.elts if isinstance(e, ast.Constant)]
        return None

    def _all_names(self, value):
        """``__all__`` の右辺から公開名の一覧を求める。

        リテラルのほか、遅延公開の ``sorted(_exports)`` のように辞書リテラルのキーから作る形に対応する。

        Args:
            value (ast.expr): ``__all__`` の右辺。

        Returns:
            list[str] | None: 公開名。求められなければNone。
        """
        if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add) and isinstance(value.left, ast.Name) and self.root_classes:
            # ルートの ``_names + sorted(_classes)`` は、明示した名前に __getattr__ で取得するクラスを加える。
            names = _literal(self.tree, value.left.id)
            return list(names) + sorted(self.root_classes) if names is not None else None
        if isinstance(value, (ast.List, ast.Tuple)):
            names = [item.value for item in value.elts if isinstance(item, ast.Constant)]
            return names if len(names) == len(value.elts) else None
        if (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id in ("sorted", "list")
            and len(value.args) == 1
            and isinstance(value.args[0], ast.Name)
        ):
            for stmt in self._top_level(self.tree.body):
                if (
                    isinstance(stmt, ast.Assign)
                    and isinstance(stmt.value, ast.Dict)
                    and any(isinstance(t, ast.Name) and t.id == value.args[0].id for t in stmt.targets)
                ):
                    return sorted(str(key.value) for key in stmt.value.keys if isinstance(key, ast.Constant))
        return None

    def render(self):
        """スタブ全体の文字列を返す。

        Returns:
            str: ``.pyi`` の内容。
        """
        self._collect_bound()
        body, defined = [], set()
        for stmt in self._top_level(self.tree.body):
            if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
                continue
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                self.imports.append(ast.unparse(stmt))
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name not in defined:
                body += ["", *self._function(stmt, "", stmt.name, False)]
                defined.add(stmt.name)
            elif isinstance(stmt, ast.ClassDef) and stmt.name not in defined:
                body += ["", "", *self._class(stmt, "")]
                defined.add(stmt.name)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if stmt.target.id not in defined:
                    body.append(f"{stmt.target.id}: {ast.unparse(stmt.annotation)}")
                    defined.add(stmt.target.id)
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if not isinstance(target, ast.Name) or target.id in defined:
                        continue
                    defined.add(target.id)
                    names = self._all_names(stmt.value) if target.id == "__all__" else None
                    fields = self._namedtuple_fields(stmt.value)
                    if fields is not None:
                        # namedtuple は型の式に使われるため、変数ではなくクラスとして書き出す。
                        self.typing.update({"NamedTuple", "Any"})
                        body += ["", f"class {target.id}(NamedTuple):"] + [f"    {field}: Any" for field in fields]
                    elif names is not None:
                        # スタブではimportした名前は __all__ に無いと公開扱いにならない。
                        body.append("__all__ = " + repr(names))
                    elif isinstance(stmt.value, ast.Name) and stmt.value.id in defined:
                        # 同じモジュールのクラス・関数の別名(MultDL = MultDoubleLinear 等)は別名のまま書き出す。
                        body.append(f"{target.id} = {stmt.value.id}")
                    elif target.id != "__all__":
                        body.append(f"{target.id}: {self._value_type(stmt.value)}")
        head = [HEADER.rstrip("\n"), *self._docstring(self.tree, "")]
        imports = list(dict.fromkeys(self.imports))
        packages = {}
        for cls, package in self.root_classes.items():
            packages.setdefault(package, []).append(f"{cls} as {cls}")
        # スタブでは ``X as X`` の形のimportを公開の再エクスポートとして扱う。
        imports += ["from .{} import {}".format(package, ", ".join(names)) for package, names in packages.items()]
        if self.typing:
            imports.append("from typing import " + ", ".join(sorted(self.typing)))
        imports += sorted(set(self.extra_imports.values()) - set(imports))
        return "\n".join([*head, "", *imports, "", *body]).rstrip() + "\n"


# --- 引数で戻り値が変わるAPIのオーバーロード -------------------------------------


def _wrapper_classes():
    """``nodes/__init__.py`` の ``_WRAPPER_CLASSES`` から、Mayaの型名とクラス名の対応を読む。

    Returns:
        dict[str, str]: Mayaの型名からクラス名への対応。
    """
    tree = ast.parse((SOURCE / "nodes" / "__init__.py").read_text(encoding="utf-8"))
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and isinstance(stmt.value, ast.Dict)
            and any(isinstance(t, ast.Name) and t.id == "_WRAPPER_CLASSES" for t in stmt.targets)
        ):
            return {
                str(key.value): value.id
                for key, value in zip(stmt.value.keys, stmt.value.values)
                if isinstance(key, ast.Constant) and isinstance(value, ast.Name)
            }
    raise RuntimeError("nodes/__init__.py に _WRAPPER_CLASSES が見つかりません")


# ls(type=...) の特別な戻り値。joint・skinCluster は専用コレクション、component はその要素群
# (0件はシェイプが決まらないため空の Nodes)。それ以外のノード型は Nodes。
LS_SPECIAL = {
    "joint": "Joints",
    "skinCluster": "SkinClusters",
    "vertex": "Vertices | Nodes",
    "edge": "Edges | Nodes",
    "face": "Faces | Nodes",
    "uv": "UVs | Nodes",
    "controlVertex": "CVs | Nodes",
}

# ls のノードでない値を返すフラグ。nodeTypes は型名の一覧、uuid・showType・showNamespace は(対象, 値)の組。
LS_VALUE_FLAGS = [
    (flag, returns)
    for flags, returns in (
        (("nodeTypes", "nt"), "list[str]"),
        (("uuid", "uid", "showType", "st", "showNamespace", "sns"), "list[tuple[Node | Plug | Component, str]]"),
    )
    for flag in flags
]


def _ls_overloads(stub, node):
    """``ls`` の ``type`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``ls`` の定義。

    Returns:
        list[str]: ``def ls(...) -> ...: ...`` の行。
    """
    doc_types = _arg_types(ast.get_docstring(node) or "")
    table = {name: f"Nodes[{cls}]" for name, cls in _wrapper_classes().items()}
    table.update(LS_SPECIAL)
    stub.annotation("Keyframes", "ls")
    params = stub._params(node.args, doc_types, "ls", {"selectedKeyframes": ("Literal[True]", False)})
    variants = [f"def ls({params}) -> Keyframes: ..."]
    # ノードでない値を返すフラグ(長い名前と短縮名のそれぞれ)。type より先に置き、type と一緒に指定しても値の形にする。
    for flag, returns in LS_VALUE_FLAGS:
        stub.annotation(returns, "ls")
        params = stub._params(node.args, doc_types, "ls", {flag: ("Literal[True]", False)})
        variants.append(f"def ls({params}) -> {returns}: ...")
    for maya_type, returns in sorted(table.items()):
        stub.annotation(returns, "ls")
        params = stub._params(node.args, doc_types, "ls", {"type": (f'Literal["{maya_type}"]', False)})
        variants.append(f"def ls({params}) -> {returns}: ...")
    stub.annotation("Nodes", "ls")
    params = stub._params(node.args, doc_types, "ls", {"type": ("str", False)})
    variants.append(f"def ls({params}) -> Nodes: ...")
    return variants


def _ls_return(stub, _node):
    """``type`` を指定しない ``ls`` の戻り値。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``ls`` の定義。

    Returns:
        str: 戻り値の注釈。
    """
    return stub.annotation(
        "Nodes | Joints | SkinClusters | Plugs | Vertices | Edges | Faces | UVs | CVs | Keyframes | list[Node | Plug | Component]"
        " | list[str] | list[tuple[Node | Plug | Component, str]]",
        "ls(return)",
    )


def _connection_variants(stub, node, qualname):
    """``getConnections`` の ``asPair``・``asNode``・``index`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``getConnections`` の定義。
        qualname (str): 報告用の修飾名。

    Returns:
        list[str]: ``def getConnections(...) -> ...: ...`` の行。
    """
    true, false = ("Literal[True]", False), ("Literal[False]", True)
    no_pair = {"asPair": false}
    cases = [
        ({"asPair": true, "asNode": true, "index": ("int", False)}, "tuple[Plug, Node] | None"),
        ({"asPair": true, "asNode": true, "index": ("None", True)}, "list[tuple[Plug, Node]]"),
        ({"asPair": true, "asNode": false, "index": ("int", False)}, "tuple[Plug, Plug] | None"),
        ({"asPair": true, "asNode": false, "index": ("None", True)}, "list[tuple[Plug, Plug]]"),
        (dict(no_pair, asNode=true, index=("int", False)), "Node | None"),
        (dict(no_pair, asNode=true, index=("None", True)), "Nodes"),
        (dict(no_pair, asNode=false, index=("int", False)), "Plug | None"),
        (dict(no_pair, asNode=false, index=("None", True)), "Plugs"),
    ]
    doc_types = _arg_types(ast.get_docstring(node) or "")
    variants = []
    if any(argument.arg == "input" for argument in node.args.kwonlyargs):
        # Plug: このPlug自身の入力元(1件かNone)・出力先(一覧。indexを渡せば1件かNone)。
        one = {"input": true, "output": false, "index": ("None", True)}
        many = {"input": false, "output": true}
        own = [
            (dict(one, asPair=true, asNode=true), "tuple[Plug, Node] | None"),
            (dict(one, asPair=true, asNode=false), "tuple[Plug, Plug] | None"),
            (dict(one, **no_pair, asNode=true), "Node | None"),
            (dict(one, **no_pair, asNode=false), "Plug | None"),
        ]
        own += [(dict(overrides, **many), returns) for overrides, returns in cases]
        for overrides, returns in own:
            stub.annotation(returns, qualname)
            params = stub._params(node.args, doc_types, qualname, overrides, kwonly_from="asPair")
            variants.append(f"def getConnections({params}) -> {returns}: ...")
        cases = [(dict(overrides, input=false, output=false), returns) for overrides, returns in cases]
    for overrides, returns in cases:
        stub.annotation(returns, qualname)
        params = stub._params(node.args, doc_types, qualname, overrides, kwonly_from="asPair")
        variants.append(f"def getConnections({params}) -> {returns}: ...")
    return variants


def _plug_get_parent_overloads(stub, node):
    """``Plug.getParent`` の ``all`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``getParent`` の定義。

    Returns:
        list[str]: オーバーロードの行。
    """
    stub.typing.add("Literal")
    doc_types = _arg_types(ast.get_docstring(node) or "")
    qualname = "Plug.getParent"
    stub.annotation("Plugs", qualname)
    many = stub._params(node.args, doc_types, qualname, {"all": ("Literal[True]", False)})
    one = stub._params(node.args, doc_types, qualname, {"all": ("Literal[False]", True)})
    return [f"def getParent({many}) -> Plugs: ...", f"def getParent({one}) -> Plug | None: ..."]


def _plug_get_anim_curve_overloads(stub, node):
    """``Plug.getAnimCurve`` の ``suitableType`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``getAnimCurve`` の定義。

    Returns:
        list[str]: オーバーロードの行。
    """
    stub.typing.add("Literal")
    doc_types = _arg_types(ast.get_docstring(node) or "")
    qualname = "Plug.getAnimCurve"
    stub.annotation("Node", qualname)
    name = stub._params(node.args, doc_types, qualname, {"suitableType": ("Literal[True]", False)})
    curve = stub._params(node.args, doc_types, qualname, {"suitableType": ("Literal[False]", True)})
    return [f"def getAnimCurve({name}) -> str | None: ...", f"def getAnimCurve({curve}) -> Node | None: ..."]


def _plug_get_enum_names_overloads(stub, node):
    """``Plug.getEnumNames`` の ``value``・``name``・``current`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``getEnumNames`` の定義。

    Returns:
        list[str]: オーバーロードの行。
    """
    stub.typing.add("Literal")
    doc_types = _arg_types(ast.get_docstring(node) or "")
    qualname = "Plug.getEnumNames"
    none, false = ("None", True), ("Literal[False]", True)
    cases = [
        ({"value": ("int", False), "name": none, "current": false}, "str"),
        ({"value": none, "name": ("str", False), "current": false}, "int"),
        ({"value": none, "name": none, "current": ("Literal[True]", False)}, "str"),
        ({"value": none, "name": none, "current": false}, "list[tuple[str, int]]"),
    ]
    return [f"def getEnumNames({stub._params(node.args, doc_types, qualname, overrides)}) -> {returns}: ..." for overrides, returns in cases]


def _multi_get_element_overloads(stub, node):
    """``MultiPlug.getElement`` の ``index`` の有無ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``getElement`` の定義。

    Returns:
        list[str]: オーバーロードの行。
    """
    doc_types = _arg_types(ast.get_docstring(node) or "")
    qualname = "MultiPlug.getElement"
    stub.annotation("Plugs", qualname)
    one = stub._params(node.args, doc_types, qualname, {"index": ("int", False)})
    many = stub._params(node.args, doc_types, qualname, {"index": ("None", True)})
    return [f"def getElement({one}) -> Plug: ...", f"def getElement({many}) -> Plugs: ..."]


def _get_type_overloads(stub):
    """``Node.getType`` の ``inherited`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。

    Returns:
        list[str]: オーバーロードの行。
    """
    stub.typing.add("Literal")
    return ["def getType(self, *, inherited: Literal[True]) -> list[str]: ...", "def getType(self, *, inherited: Literal[False] = ...) -> str: ..."]


def _angle_unit_overloads(_stub):
    """既定値があれば None を返さないことを表す ``util._angle_unit`` のオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。

    Returns:
        list[str]: オーバーロードの行。
    """
    return ["def _angle_unit(unit: str | None, default: str = ...) -> str: ...", "def _angle_unit(unit: str | None, default: None) -> str | None: ..."]


def _create_node_overloads(stub, node):
    """``createNode`` の登録済みの型名ごとのオーバーロードを返す。

    作成したノードは指定した型そのものなので、登録表のクラスで返る。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``createNode`` の定義。

    Returns:
        list[str]: ``def createNode(...) -> ...: ...`` の行。
    """
    doc_types = _arg_types(ast.get_docstring(node) or "")
    variants = []
    for maya_type, cls in sorted(_wrapper_classes().items()):
        stub.annotation(cls, "createNode")
        params = stub._params(node.args, doc_types, "createNode", {"type": (f'Literal["{maya_type}"]', False)})
        variants.append(f"def createNode({params}) -> {cls}: ...")
    return variants


def _get_connected_overloads(owner, default):
    """``Face``・``Edge``・``Vertex`` の ``getConnected`` の ``type`` ごとのオーバーロードを作る関数を返す。

    Args:
        owner (str): クラス名。
        default (str): ``type`` の既定値(自身と同じ種類)。

    Returns:
        Callable: ``OVERLOADS`` に登録する関数。
    """
    qualname = f"{owner}.getConnected"

    def build(stub, node):
        """オーバーロードの行を返す。"""
        stub.typing.add("Literal")
        doc_types = _arg_types(ast.get_docstring(node) or "")
        variants = []
        for name, cls in (("face", "Faces"), ("edge", "Edges"), ("vertex", "Vertices")):
            stub.annotation(cls, qualname)
            params = stub._params(node.args, doc_types, qualname, {"componentType": (f'Literal["{name}"]', name == default)})
            variants.append(f"def getConnected({params}) -> {cls}: ...")
        return variants

    return build


def _vertex_face_get_normal_overloads(stub, node):
    """``VertexFace.getNormal`` の ``lockedOnly`` ごとのオーバーロードを返す。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): ``getNormal`` の定義。

    Returns:
        list[str]: オーバーロードの行。
    """
    stub.typing.add("Literal")
    doc_types = _arg_types(ast.get_docstring(node) or "")
    qualname = "VertexFace.getNormal"
    stub.annotation("Vector", qualname)
    state = stub._params(node.args, doc_types, qualname, {"lockedOnly": ("Literal[True]", False)})
    value = stub._params(node.args, doc_types, qualname, {"lockedOnly": ("Literal[False]", True)})
    return [f"def getNormal({state}) -> bool: ...", f"def getNormal({value}) -> Vector: ..."]


def _self_return(stub, _node):
    """自身を返すメソッドの戻り値を ``Self`` にする(``Joints.sort()`` が ``Joints`` のままになるように)。

    Args:
        stub (ModuleStub): 出力中のモジュール。
        node (ast.FunctionDef): メソッドの定義。

    Returns:
        str: 戻り値の型。
    """
    stub.extra_imports["Self"] = "from typing_extensions import Self"
    return "Self"


def _flag_overloads(qualname, cases):
    """フラグや引数の有無で戻り値の型が変わるメソッドの、オーバーロードを作る関数を返す。

    Args:
        qualname (str): ``クラス名.メソッド名``。
        cases (list[tuple[dict, str]]): 引数の型の上書き(``{引数名: (型, 既定値があるか)}``)と、戻り値の型の組。
            上から順に書き出す(先に書いたものが優先される)。

    Returns:
        Callable: ``OVERLOADS`` に登録する関数。
    """

    def build(stub, node):
        """オーバーロードの行を返す。"""
        stub.typing.add("Literal")
        doc_types = _arg_types(ast.get_docstring(node) or "")
        lines = []
        for overrides, returns in cases:
            returns = stub.annotation(returns, qualname) or returns
            lines.append(f"def {node.name}({stub._params(node.args, doc_types, qualname, overrides)}) -> {returns}: ...")
        return lines

    return build


_TRUE, _FALSE, _NONE = ("Literal[True]", False), ("Literal[False]", True), ("None", True)


def _one_or_many(qualname, argument, single, plural, many):
    """番号1つなら要素1つ、並び・Noneならコレクションを返すメソッドのオーバーロードを作る関数を返す。

    Args:
        qualname (str): ``クラス名.メソッド名``。
        argument (str): 番号を受ける引数の名前。
        single (str): 番号1つのときの戻り値の型。
        plural (str): 並び・Noneのときの戻り値の型。
        many (str): 並びの引数の型。

    Returns:
        Callable: ``OVERLOADS`` に登録する関数。
    """
    return _flag_overloads(qualname, [({argument: ("int", False)}, single), ({argument: (f"{many} | None", True)}, plural)])


def _choice_overloads(qualname, argument, cases):
    """名前で種類を選ぶ引数ごとのオーバーロードを作る関数を返す。先頭の名前を既定値として扱う。

    Args:
        qualname (str): ``クラス名.メソッド名``。
        argument (str): 種類を選ぶ引数の名前。
        cases (list[tuple[str, str]]): ``(種類の名前, 戻り値の型)``。

    Returns:
        Callable: ``OVERLOADS`` に登録する関数。
    """
    return _flag_overloads(qualname, [({argument: (f'Literal["{name}"]', index == 0)}, returns) for index, (name, returns) in enumerate(cases)])


def _kind_overloads(qualname, argument, cases):
    """種類を選ぶ必須の引数ごとに、使える引数だけを並べたオーバーロードを作る関数を返す。

    Args:
        qualname (str): ``クラス名.メソッド名`` か関数名。
        argument (str): 種類を選ぶ引数の名前(既定値なし)。
        cases (list[tuple[str, str, Iterable[str], Iterable[str]]]): ``(種類の名前, 戻り値の型, 外すキーワード専用の引数, 必須にするキーワード専用の引数)``。

    Returns:
        Callable: ``OVERLOADS`` に登録する関数。
    """

    def build(stub, node):
        """オーバーロードの行を返す。"""
        stub.typing.add("Literal")
        doc_types = _arg_types(ast.get_docstring(node) or "")
        lines = []
        for name, returns, dropped, required in cases:
            args = ast.arguments(
                posonlyargs=node.args.posonlyargs,
                args=node.args.args,
                vararg=node.args.vararg,
                kwonlyargs=[arg for arg in node.args.kwonlyargs if arg.arg not in dropped],
                kw_defaults=[default for arg, default in zip(node.args.kwonlyargs, node.args.kw_defaults) if arg.arg not in dropped],
                kwarg=node.args.kwarg,
                defaults=node.args.defaults,
            )
            overrides = {argument: (f'Literal["{name}"]', False)}
            for key in required:
                overrides[key] = (stub.annotation(doc_types.get(key), f"{qualname}({key})"), False)
            returns = stub.annotation(returns, qualname) or returns
            lines.append(f"def {node.name}({stub._params(args, doc_types, qualname, overrides)}) -> {returns}: ...")
        return lines

    return build


#: ``createPoly`` で形ごとに使えない引数(長い名前と短縮名)。
_POLY_UNUSABLE = {
    "cube": ("radius", "r", "axis", "ax", "roundCap", "rcp"),
    "sphere": ("width", "w", "height", "h", "depth", "d", "roundCap", "rcp"),
    "cylinder": ("width", "w", "depth", "d"),
    "plane": ("radius", "r", "depth", "d", "roundCap", "rcp"),
}


OVERLOADS = {
    "mlib.common.versionedItem:_VersionedItem.getVersion": _flag_overloads(
        "_VersionedItem.getVersion", [({"text": _TRUE}, "str | None"), ({"text": _FALSE}, "Version | None")]
    ),
    "mlib.common.sceneTime:Time.getRange": _flag_overloads(
        "Time.getRange", [({"selected": _TRUE, "animation": _FALSE}, "tuple[float, float] | None"), ({"selected": _FALSE}, "tuple[float, float]")]
    ),
    "mlib.cmds.createContainer:createContainer": _flag_overloads("createContainer", [({"dag": _TRUE}, "DagContainer"), ({"dag": _FALSE}, "Container")]),
    "mlib.cmds.createPoly:createPoly": _kind_overloads("createPoly", "kind", [(name, "Mesh", unusable, ()) for name, unusable in _POLY_UNUSABLE.items()]),
    "mlib.cmds.createDeformer:createDeformer": _kind_overloads(
        "createDeformer",
        "kind",
        [
            ("cluster", "Cluster", ("curves", "divisions", "dv", "ldivisions", "ldv", "objectCentered", "oc", "dropoffDistance", "dds"), ()),
            ("lattice", "GeometryFilter", ("curves", "relative", "rel", "dropoffDistance", "dds"), ()),
            ("wire", "GeometryFilter", ("relative", "rel", "divisions", "dv", "ldivisions", "ldv", "objectCentered", "oc"), ("curves",)),
        ],
    ),
    "mlib.nodes.mesh:Mesh.getVertices": _one_or_many("Mesh.getVertices", "indices", "Vertex", "Vertices", "Iterable[int]"),
    "mlib.nodes.mesh:Mesh.getEdges": _one_or_many("Mesh.getEdges", "indices", "Edge", "Edges", "Iterable[int]"),
    "mlib.nodes.mesh:Mesh.getFaces": _one_or_many("Mesh.getFaces", "indices", "Face", "Faces", "Iterable[int]"),
    "mlib.nodes.mesh:Mesh.getUVs": _one_or_many("Mesh.getUVs", "indices", "UV", "UVs", "Iterable[int]"),
    "mlib.nodes.nurbsCurve:NurbsCurve.getCVs": _one_or_many("NurbsCurve.getCVs", "indices", "CV", "CVs", "Iterable[int]"),
    "mlib.nodes.nurbsSurface:NurbsSurface.getCVs": _one_or_many("NurbsSurface.getCVs", "indices", "SurfaceCV", "SurfaceCVs", "Iterable[int | tuple[int, int]]"),
    "mlib.nodes.animCurve:AnimCurve.getKeyframes": _one_or_many("AnimCurve.getKeyframes", "indices", "Keyframe", "Keyframes", "Iterable[int]"),
    "mlib.nodes.mesh:Mesh.getShadingEngines": _flag_overloads(
        "Mesh.getShadingEngines", [({"perFace": _TRUE}, "list[ShadingEngine | None]"), ({"perFace": _FALSE}, "Nodes[ShadingEngine]")]
    ),
    "mlib.nodes.mesh:Mesh.getVertexNormals": _flag_overloads(
        "Mesh.getVertexNormals", [({"perFaceVertex": _TRUE, "lockedOnly": _TRUE}, "list[bool]"), ({"lockedOnly": _FALSE}, "list[Vector]")]
    ),
    "mlib.nodes.mesh:Mesh.getShells": _flag_overloads("Mesh.getShells", [({"uv": _TRUE}, "list[list[int]]"), ({"uv": _FALSE}, "list[Vertices]")]),
    "mlib.nodes.mesh:Mesh.getBorder": _choice_overloads("Mesh.getBorder", "type", [("edge", "Edges"), ("vertex", "Vertices")]),
    "mlib.nodes.mesh:Mesh.getClosestPoint": _choice_overloads(
        "Mesh.getClosestPoint", "resultType", [("point", "tuple[Vector, int]"), ("normal", "Vector"), ("uv", "tuple[float, float]")]
    ),
    "mlib.nodes.nurbsCurve:NurbsCurve.getAtParam": _choice_overloads(
        "NurbsCurve.getAtParam", "resultType", [("point", "Vector"), ("tangent", "Vector"), ("normal", "Vector"), ("derivatives", "tuple[Vector, ...]")]
    ),
    "mlib.nodes.nurbsSurface:NurbsSurface.getAtParam": _choice_overloads(
        "NurbsSurface.getAtParam",
        "resultType",
        [("point", "Vector"), ("normal", "Vector"), ("tangents", "tuple[Vector, Vector]"), ("matrix", "Matrix"), ("derivatives", "tuple[Vector, ...]")],
    ),
    "mlib.cmds.createNode:createNode": _create_node_overloads,
    "mlib.plugs.matrixPlug:MatrixPlug.get": _flag_overloads("MatrixPlug.get", [({"xform": _TRUE}, "XformMatrix | None"), ({"xform": _FALSE}, "Matrix | None")]),
    "mlib.plugs.xformMatrixPlug:XformMatrixPlug.get": _flag_overloads(
        "XformMatrixPlug.get", [({"xform": ("Literal[True]", True)}, "XformMatrix | None"), ({"xform": ("Literal[False]", False)}, "Matrix | None")]
    ),
    "mlib.nodes.skinCluster:SkinCluster.getWeights": _flag_overloads(
        "SkinCluster.getWeights",
        [
            ({"component": ("Component | int | str", False), "rows": _FALSE}, "dict[Node, float]"),
            ({"component": _NONE, "rows": _TRUE}, "list[list[float]]"),
            ({"component": _NONE, "rows": _FALSE}, "om2.MDoubleArray"),
        ],
    ),
    "mlib.nodes.skinCluster:SkinCluster.getMaxInfluences": _flag_overloads(
        "SkinCluster.getMaxInfluences", [({"maintain": _TRUE}, "bool"), ({"maintain": _FALSE}, "int")]
    ),
    "mlib.nodes.geometryFilter:GeometryFilter.getGeometry": _flag_overloads(
        "GeometryFilter.getGeometry", [({"all": _TRUE}, "Nodes"), ({"all": _FALSE}, "Node | None")]
    ),
    "mlib.nodes.geometryFilter:GeometryFilter.getGeometryIndices": _flag_overloads(
        "GeometryFilter.getGeometryIndices", [({"geometry": ("str | Node | om2.MObject | om2.MDagPath", False)}, "int"), ({"geometry": _NONE}, "list[int]")]
    ),
    "mlib.nodes.dagNode:DagNode.getBoundingBox": _flag_overloads(
        "DagNode.getBoundingBox", [({"corners": _TRUE}, "list[Vector]"), ({"corners": _FALSE}, "om2.MBoundingBox")]
    ),
    "mlib.nodes.dagNode:DagNode.getParent": _flag_overloads(
        "DagNode.getParent", [({"instances": _TRUE}, "Nodes[Transform]"), ({"instances": _FALSE, "indirect": _FALSE}, "Transform | None")]
    ),
    "mlib.nodes.dagNode:DagNode.getShape": _flag_overloads("DagNode.getShape", [({"all": _TRUE}, "Nodes[DagNode]"), ({"all": _FALSE}, "DagNode | None")]),
    "mlib.nodes.transform:Transform.getShape": _flag_overloads("Transform.getShape", [({"all": _TRUE}, "Nodes[Shape]"), ({"all": _FALSE}, "Shape | None")]),
    "mlib.nodes.transform:Transform.getPivot": _flag_overloads(
        "Transform.getPivot", [({"pivotTranslate": _TRUE}, "Vector"), ({"pivotTranslate": _FALSE}, "Translate")]
    ),
    "mlib.nodes.objectSet:ObjectSet.getMembers": _flag_overloads(
        "ObjectSet.getMembers", [({"dagOnly": _TRUE}, "Nodes[DagNode]"), ({"dagOnly": _FALSE, "shadingOnly": _FALSE}, "list[Node | Plug | Components]")]
    ),
    "mlib.nodes.shadingEngine:ShadingEngine.getMembers": _flag_overloads(
        "ShadingEngine.getMembers", [({"dagOnly": _TRUE}, "Nodes[DagNode]"), ({"dagOnly": _FALSE, "shadingOnly": _FALSE}, "list[Node | Face]")]
    ),
    "mlib.nodes.shadingEngine:ShadingEngine.getShader": _flag_overloads(
        "ShadingEngine.getShader", [({"asPlug": _TRUE}, "Plug | None"), ({"asPlug": _FALSE}, "Node | None")]
    ),
    "mlib.nodes.constraint:Constraint.getWeightPlugs": _flag_overloads(
        "Constraint.getWeightPlugs", [({"asAliasNames": _TRUE}, "list[str]"), ({"asAliasNames": _FALSE}, "Plugs")]
    ),
    "mlib.nodes.dagPose:DagPose.getMemberIndices": _flag_overloads(
        "DagPose.getMemberIndices", [({"member": ("Node | str", False)}, "int"), ({"member": _NONE}, "list[int]")]
    ),
    "mlib.nodes.ikHandle:IkHandle.getJoints": _flag_overloads("IkHandle.getJoints", [({"tipOnly": _TRUE}, "Joint | None"), ({"tipOnly": _FALSE}, "Joints")]),
    "mlib.nodes.node:Node.getDgTimer": _flag_overloads(
        "Node.getDgTimer",
        [
            ({"metric": _NONE, "kind": ('Literal["callbacks"]', False)}, "list[tuple[str, float]]"),
            ({"metric": _NONE, "kind": ('Literal["state"]', False)}, "int"),
            ({"metric": ("int", False), "kind": ('Literal["metric"]', True)}, "float"),
        ],
    ),
    "mlib.nodes.node:Node.getType": lambda stub, _node: _get_type_overloads(stub),
    "mlib.util:_angle_unit": lambda _stub, _node: _angle_unit_overloads(_stub),
    "mlib.cmds.ls:ls": _ls_overloads,
    "mlib.cmds.ls:ls#return": _ls_return,
    "mlib.nodes.node:Node.duplicate#return": _self_return,
    "mlib.nodes.node:Node.getConnections": lambda stub, node: _connection_variants(stub, node, "Node.getConnections"),
    "mlib.plugs.plug:Plug.getConnections": lambda stub, node: _connection_variants(stub, node, "Plug.getConnections"),
    "mlib.plugs.plug:Plug.getParent": _plug_get_parent_overloads,
    "mlib.plugs.plug:Plug.getAnimCurve": _plug_get_anim_curve_overloads,
    "mlib.plugs.plug:Plug.getEnumNames": _plug_get_enum_names_overloads,
    "mlib.plugs.multiPlug:MultiPlug.getElement": _multi_get_element_overloads,
    "mlib.components.face:Face.getConnected": _get_connected_overloads("Face", "face"),
    "mlib.components.edge:Edge.getConnected": _get_connected_overloads("Edge", "edge"),
    "mlib.components.vertex:Vertex.getConnected": _get_connected_overloads("Vertex", "vertex"),
    "mlib.components.vertexFace:VertexFace.getNormal": _vertex_face_get_normal_overloads,
}


# --- 全体 -------------------------------------------------------------------------


def _literal(tree, name):
    """モジュール直下で ``name`` に代入したリテラルの値を返す。

    ``frozenset({...})`` のように集合を作る呼び出しは、引数のリテラルを読む。

    Args:
        tree (ast.Module): モジュールの構文木。
        name (str): 変数名。

    Returns:
        object: 値。リテラルとして読めなければNone。
    """
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in stmt.targets):
            value = stmt.value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("frozenset", "set", "tuple") and len(value.args) == 1:
                value = value.args[0]
            try:
                return ast.literal_eval(value)
            except (ValueError, TypeError):
                return None
    return None


def _package_names(path):
    """パッケージの ``__init__.py`` の ``__all__`` を読む(``sorted(_exports)`` は辞書のキー)。

    Args:
        path (Path): ``__init__.py`` のパス。

    Returns:
        list[str]: 公開名。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in stmt.targets):
            if isinstance(stmt.value, ast.Call) and stmt.value.args and isinstance(stmt.value.args[0], ast.Name):
                exports = stmt.value.args[0].id
                for other in tree.body:
                    if (
                        isinstance(other, ast.Assign)
                        and isinstance(other.value, ast.Dict)
                        and any(isinstance(t, ast.Name) and t.id == exports for t in other.targets)
                    ):
                        return sorted(str(key.value) for key in other.value.keys if isinstance(key, ast.Constant))
            return list(ast.literal_eval(stmt.value))
    raise RuntimeError(f"__all__ が見つかりません: {path}")


def _root_classes():
    """ルートの ``__getattr__`` で取得するクラス名と、その所属パッケージの対応を求める。

    ルートの ``_class_sources()`` と同じく、``_CLASS_PACKAGES`` の先にあるパッケージを優先し、ルートの
    ``_names`` と ``_EXCLUDED_CLASSES`` を除く。

    Returns:
        dict[str, str]: クラス名から所属パッケージ名への対応。
    """
    tree = ast.parse((SOURCE / "__init__.py").read_text(encoding="utf-8"))
    names = set(_literal(tree, "_names") or ())
    excluded = set(_literal(tree, "_EXCLUDED_CLASSES") or ())
    result = {}
    for package in _literal(tree, "_CLASS_PACKAGES") or ():
        for name in _package_names(SOURCE / package / "__init__.py"):
            if name in result or name in names or name in excluded or not name[:1].isupper():
                continue
            # commonは遅延公開のため、実行時と同じく大文字だけの名前(定数)を除く。ほかのパッケージの
            # 先頭が大文字の公開名はクラスとその別名(AddDL 等)だけ(check_mlib_exports.py が検査する)。
            if package != "common" or not name.isupper():
                result[name] = package
    return result


def _modules(source):
    """スタブを作る ``.py`` と、そのモジュールの完全名を返す。

    Args:
        source (Path): mlib パッケージのフォルダー。

    Returns:
        list[tuple[str, Path]]: (完全名, パス) のリスト。
    """
    result = []
    for path in sorted(source.rglob("*.py")):
        relative = path.relative_to(source)
        if SKIP_DIRS.intersection(relative.parts):
            continue
        parts = [PACKAGE, *relative.with_suffix("").parts]
        if parts[-1] == "__init__":
            parts.pop()
        result.append((".".join(parts), path))
    return result


def _class_index(modules):
    """クラス名から定義モジュールへの対応を作る。

    同じ名前のクラスが複数ある場合は、パッケージの階層が浅い方(公開の入口に近い方)を使う。

    Args:
        modules (list[tuple[str, Path]]): (完全名, パス) のリスト。

    Returns:
        dict[str, str]: クラス名からモジュールの完全名への対応。
    """
    index = {}
    for name, path in modules:
        for stmt in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(stmt, ast.ClassDef) and not stmt.name.startswith("_"):
                current = index.get(stmt.name)
                if current is None or name.count(".") < current.count("."):
                    index[stmt.name] = name
    return index


COLLECTION_ROOTS = {"Nodes", "Components", "Plugs"}
#: 要素の型を引数に取るコレクション(スタブだけ)。{クラス名: (型変数, 要素の基底の型)}。
GENERIC_COLLECTIONS = {"Nodes": ("_NodeT", "Node")}


def _collections(modules):
    """複数形のコレクションクラスと、その要素のクラスの対応をモジュールごとに求める。

    ``Nodes``・``Components``・``Plugs`` の派生を複数形のクラスとし、同じファイルにある単数形のクラス
    (名前の先頭が最も長く一致するもの。例: Joints → Joint、Vertices → Vertex)を要素とする。

    Args:
        modules (list[tuple[str, Path]]): (完全名, パス) のリスト。

    Returns:
        dict[str, dict[str, str]]: モジュールの完全名から{複数形のクラス名: 要素のクラス名}。

    Raises:
        RuntimeError: 要素のクラスが同じファイルに見つからない場合。
    """
    bases, classes = {}, {}
    for name, path in modules:
        for stmt in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(stmt, ast.ClassDef):
                bases[stmt.name] = [b.id for b in stmt.bases if isinstance(b, ast.Name)]
                classes.setdefault(name, []).append(stmt.name)

    def is_collection(cls, seen=()):
        if cls in COLLECTION_ROOTS:
            return True
        return any(base not in seen and is_collection(base, (*seen, cls)) for base in bases.get(cls, ()))

    def common(a, b):
        size = 0
        while size < min(len(a), len(b)) and a[size] == b[size]:
            size += 1
        return size

    result = {}
    for module, names in classes.items():
        for cls in names:
            if not is_collection(cls):
                continue
            singles = [n for n in names if not is_collection(n) and not n.startswith("_")]
            if not singles:
                raise RuntimeError(f"{module}.{cls}の要素のクラスが見つかりません")
            result.setdefault(module, {})[cls] = max(singles, key=lambda n: common(n, cls))
    return result


#: 要素のクラスに加えて転送メソッドをスタブへ書き出すクラス(Nodes は Transform 等も入れるため)。
EXTRA_FORWARD_CLASSES = {"Nodes": ("DagNode", "Transform")}


def _forwards(modules, collections, index):
    """複数形のコレクションごとに、要素へ転送する単数のメソッドを求める。

    要素のクラスの継承を Maya の基底へたどり、公開の通常メソッド(property・staticmethod・classmethod・
    contextmanager を除く)を集める。コレクション自身と基底が持つ名前は実行時もそちらが優先されるため除く。

    Args:
        modules (list[tuple[str, Path]]): (完全名, パス) のリスト。
        collections (dict[str, dict[str, str]]): :func:`_collections` の結果。
        index (dict[str, str]): :func:`_class_index` の結果。

    Returns:
        dict[str, dict[str, dict[str, tuple[ast.FunctionDef, str, str]]]]: モジュールの完全名から
            {コレクション名: {メソッド名: (定義, 定義モジュール, 定義クラス)}}。
    """
    paths = dict(modules)
    classes = {}
    for name, cls_module in index.items():
        for stmt in ast.parse(paths[cls_module].read_text(encoding="utf-8")).body:
            if isinstance(stmt, ast.ClassDef) and stmt.name == name:
                classes[name] = (stmt, cls_module)

    def mro(name, seen=None):
        seen = [] if seen is None else seen
        if name in classes and name not in seen:
            seen.append(name)
            for base in classes[name][0].bases:
                if isinstance(base, ast.Name):
                    mro(base.id, seen)
        return seen

    def members(name):
        names = set()
        for cls in mro(name):
            for stmt in classes[cls][0].body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(stmt.name)
                elif isinstance(stmt, ast.Assign):
                    names.update(t.id for t in stmt.targets if isinstance(t, ast.Name))
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    names.add(stmt.target.id)
        return names

    def methods(name, result):
        for cls in mro(name):
            stmt, cls_module = classes[cls]
            for sub in stmt.body:
                if (
                    not isinstance(sub, ast.FunctionDef)
                    or sub.name.startswith("_")
                    or sub.name in result
                    or any(ast.unparse(d) in KEPT_DECORATORS | CONTEXT_MANAGERS for d in sub.decorator_list)
                ):
                    continue
                result[sub.name] = (sub, cls_module, cls)
        return result

    result = {}
    for module, mapping in collections.items():
        for collection, item in mapping.items():
            own = members(collection)
            found = {}
            for name in (item, *EXTRA_FORWARD_CLASSES.get(collection, ())):
                methods(name, found)
            result.setdefault(module, {})[collection] = {k: v for k, v in found.items() if k not in own}
    return result


def _write_text(path, text):
    """スタブをUTF-8・LFの改行で書き出す。

    ``Path.write_text`` の ``newline`` はPython 3.10以降の引数のため、3.9(Maya 2023のmayapy)でも
    動くように ``Path.open`` で書く。

    Args:
        path (Path): 書き出すファイル。
        text (str): 内容。
    """
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def generate(dest):
    """スタブを ``dest`` の下に書き出す。

    Args:
        dest (Path): 出力先(``mlib`` パッケージに当たるフォルダー)。

    Returns:
        list[tuple[str, str, str, str]]: 省いた注釈の(モジュール, 場所, 型の文字列, 理由)。
    """
    modules = _modules(SOURCE)
    index = _class_index(modules)
    collections = _collections(modules)
    forwards = _forwards(modules, collections, index)
    root_classes = _root_classes()
    unresolved = []
    for name, path in modules:
        stub = ModuleStub(name, path, index, OVERLOADS, collections.get(name), root_classes if name == PACKAGE else None, forwards.get(name))
        text = stub.render()
        target = dest / path.relative_to(SOURCE).with_suffix(".pyi")
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_text(target, text)
        unresolved += [(name, *item) for item in stub.unresolved]
    _write_text(dest / "_stubtypes.pyi", STUB_TYPES)
    return unresolved


def _stub_files(root):
    """出力先にある ``.pyi`` を、相対パスから改行を揃えた内容への対応で返す。

    mlib の中の ``_docs``(Sphinx の仮想環境)と ``__tests__`` は対象外。Git の改行変換(CRLF)で
    内容が変わって見えないよう、改行は LF に揃えて比べる。

    Args:
        root (Path): 出力先。

    Returns:
        dict[Path, str]: 相対パスから内容への対応。
    """
    if not root.is_dir():
        return {}
    result = {}
    for path in root.rglob("*.pyi"):
        relative = path.relative_to(root)
        if not SKIP_DIRS.intersection(relative.parts):
            result[relative] = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    return result


def _sync(work, dest):
    """作り直したスタブを出力先へ反映し、変更・削除したファイル数を返す。

    内容が同じファイルは書き換えない。出力先にだけある ``.pyi`` は、このスクリプトが作ったもの
    (先頭行が生成の印)だけを削除し、手書きのスタブは残す。

    Args:
        work (Path): 作り直したスタブのフォルダー。
        dest (Path): 出力先。

    Returns:
        tuple[int, int]: (書き込んだ数, 削除した数)。
    """
    fresh, current = _stub_files(work), _stub_files(dest)
    written = removed = 0
    for relative, text in fresh.items():
        if current.get(relative) != text:
            target = dest / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            _write_text(target, text)
            written += 1
    for relative, text in current.items():
        if relative not in fresh and text.startswith(HEADER_MARK):
            (dest / relative).unlink()
            removed += 1
    return written, removed


@contextlib.contextmanager
def _work_directory():
    """スタブを書き出す作業用のフォルダーを作り、抜けるときに消す。

    システムの一時フォルダーは、mlibと別のドライブにあることがある。作業用のファイルは mlib の
    ``_tools/.temp`` の中(Gitの対象外)へ作る。書き込めないときは、止めずにシステムの一時フォルダーを使う。

    Yields:
        str: 作業用のフォルダーのパス。
    """
    local = Path(__file__).resolve().parent / ".temp"
    try:
        local.mkdir(exist_ok=True)
        work = tempfile.mkdtemp(prefix="stubs-", dir=str(local))
    except OSError:
        work = tempfile.mkdtemp(prefix="mlib-stubs-")
    try:
        yield work
    finally:
        shutil.rmtree(work, ignore_errors=True)
        with contextlib.suppress(OSError):
            # ほかの実行が使っていなければ(空なら)、置き場所のフォルダーも消す。
            local.rmdir()


def main(argv=None):
    """コマンドラインの入口。

    Args:
        argv (list[str] | None): 引数。Noneは ``sys.argv``。

    Returns:
        int: 終了コード。
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--dest", type=Path, default=DEST, help="出力先(既定は mlib 本体のフォルダー)")
    parser.add_argument("--check", action="store_true", help="書き出さず、現在のスタブが最新かだけを確かめる")
    parser.add_argument("--report", action="store_true", help="省いた注釈を一覧表示する")
    options = parser.parse_args(argv)
    with _work_directory() as work:
        work = Path(work) / PACKAGE
        unresolved = generate(work)
        if options.report:
            for module, where, text, reason in unresolved:
                print(f"{module}: {where}: {text!r} ({reason})")
        if options.check:
            fresh, current = _stub_files(work), _stub_files(options.dest)
            stale = sorted(str(r) for r in set(fresh) | set(current) if fresh.get(r) != current.get(r) and (r in fresh or current[r].startswith(HEADER_MARK)))
            if not stale:
                print(f"スタブは最新です: {options.dest}")
                return 0
            print(f"スタブが古いか、ありません({len(stale):d} ファイル): {', '.join(stale[:5])}")
            print("python _tools/generate_mlib_stubs.py で作り直してください。")
            return 1
        written, removed = _sync(work, options.dest)
    print(f"スタブを更新しました: {options.dest} (書き込み {written:d}、削除 {removed:d}、型を省いた注釈 {len(unresolved):d} 件)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
