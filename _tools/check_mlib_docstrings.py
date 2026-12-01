"""docstring の書き方を調べ、直せるものを直す(L070〜L079・L082・L111〜L119)。

``check_mlib_layout.py`` が読み込んで使う部品で、単独では実行しない
(``check_mlib_layout.py --check`` が検査し、``--format`` が直してから検査する)。

- L070〜L074 見出しの順・Raises の並び・1行目の句点・fast の固定文・用語
- L076 ``Args:`` の名前と並びが署名と合う。公開の def は、引数があるのに ``Args:`` が無いものも報告する。
  足りない行は、引数の表の決まり文句 → 上書き元の同じ引数の行 → ``TODO`` の順で足し、名前を変えた引数は行の名前を直す。
- L077 公開の def に docstring が無い(上書きなら上書き元を写し、それ以外は雛形を入れる)、``TODO`` が残っている
- L078 ``Returns:``・``Yields:`` が本文と合う(値を返さないなら固定文、値を返す・yield するなら ``TODO`` で足す)
- L079 本文で直接 raise する型が ``Raises:`` にある(足りない型は決まった順の位置へ ``TODO`` で足す)
- L082 property の docstring は「型: 説明。」で始める(「〜を返す。」+ ``Returns:`` の形は直す)
- L111 docstring の1行目は1文(2文目以降は次の段落へ移す)
- L112 ``Raises:`` の説明は条件(「〜場合。」「〜とき。」「〜と同じ。」)で書く(検査だけ)
- L113 ``TypeError("xはTで指定してください")`` と ``Args:`` の型が合う(検査だけ)
- L114 Examples の ``>>>`` の構文・mlib に無いメソッド・署名に無いキーワード(検査だけ)
- L115 ``:meth:``・``:func:``・``:class:``・``:data:``・``:attr:`` の参照先が mlib にある(検査だけ)
- L116 None を返す道があるなら ``Returns:`` の型に None がある(検査だけ)
- L117 選べる値を説明に並べた ``str`` の引数は ``Literal[...]`` で書く(「など」「例えば」は除く。検査だけ)
- L118 ``Literal`` の値と、本体が ``x not in _CONSTANT`` で確かめる選択肢が同じ(検査だけ)
- L119 公開クラスの docstring に ``Examples:`` と ``>>>`` の使用例がある(例外クラスは除く。検査だけ)

公開の def は、``core/`` と ``_`` で始まるモジュールの外の、モジュール直下の公開の関数と、公開のクラスの公開のメソッド
(``__init__`` を含む)。L076 の名前と並びの検査は、これまでどおり非公開の def も見る。

ast だけを使うため通常の Python で実行でき、mlib や Maya を import しない。
"""

import ast
import collections
import re
from pathlib import Path

import check_mlib_arguments as arguments_table

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

#: docstringの ``Args:`` に書かなくてよい引数(第1引数と可変長)。
IMPLICIT_ARGUMENTS = frozenset({"self", "cls"})
#: docstringの見出しと、その規則上の順序。
DOCSTRING_SECTIONS = ["Args:", "Returns:", "Yields:", "Raises:", "Note:", "Examples:"]
#: Raisesに並べる例外型の順序。ここに無い型は順序を見ない。
RAISES_ORDER = ["TypeError", "ValueError", "IndexError", "RuntimeError", "NotImplementedError"]
#: fastの説明の固定文。
FIXED_FAST_TEXT = "fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。"
#: 値を返さない処理のReturnsの固定文。
FIXED_NO_RETURN_TEXT = "None: 値を返さない。"
#: 値を渡さない yield(コンテキストマネージャー)の Yields の固定文。
FIXED_NO_YIELD_TEXT = "None: 値を渡さない。"
#: 書き方が決まっている引数の説明。テンプレートではそのまま完成させる。
FIXED_ARGUMENT_TEXTS = {"fast": FIXED_FAST_TEXT, "ws": "ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。"}
#: 短縮名と元の名前。docstringでは元の名前の直後へ置く(署名ではキーワード専用のため後ろに来る)。
ARGUMENT_ALIASES = {"ws": "worldSpace"}
#: テンプレートの1行目。コロンを書かない(propertyのdocstringは1行目を型として読まれるため)。
TEMPLATE_SUMMARY = "TODO概要を書く。"
#: テンプレートの埋め忘れを探す印。
TEMPLATE_MARK = "TODO"
#: docstringで使わない用語と、代わりに使う言葉。
BANNED_TERMS = {
    "インデックス": "「番号」を使う",
    "添字": "「番号」を使う",
    "配列": "list・doubleArray等のデータ型名か「マルチアトリビュート」を使う",
    "複合アトリビュート": "「コンパウンドアトリビュート」を使う",
}


def docstring_sections(doc):
    """docstring に現れた見出しを、出現順に返す。"""
    return [line.strip() for line in doc.splitlines() if line.strip() in DOCSTRING_SECTIONS]


def docstring_entries(doc, section):
    """``Raises:`` のような見出しの直下に並ぶ ``名前:`` の名前を順に返す。"""
    names = []
    inside = False
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped == section:
            inside = True
            continue
        if not inside:
            continue
        if stripped in DOCSTRING_SECTIONS:
            break
        match = re.match(r"^([A-Za-z_][\w.]*)\s*(\([^)]*\))?:", stripped)
        if match:
            names.append(match.group(1))
    return names


def docstring_arguments(doc):
    """``Args:`` に並ぶ引数名を順に返す。見出しが無ければNoneを返す。

    ``name (type):``・型を省いた ``name:``・型が次の行へ折り返したものを読み、``*args``・
    ``**kwargs`` の ``*`` は外す。説明の折り返しを名前と読み違えないよう、最初の項目と同じ
    深さの行だけを見る。
    """
    names = None
    depth = None
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped == "Args:":
            names = []
            continue
        if names is None:
            continue
        if stripped in DOCSTRING_SECTIONS:
            break
        indent = len(line) - len(line.lstrip())
        if depth is not None and indent != depth:
            continue
        match = re.match(r"^\*{0,2}([A-Za-z_]\w*)\s*[(:]", stripped)
        if match:
            names.append(match.group(1))
            depth = indent
    return names


def check_docstring_arguments(node, doc):
    """``Args:`` の名前と並びが ``def`` の引数と合っているかを調べ、違いの説明を返す。

    位置引数は署名と同じ順に書く。キーワード専用引数(``fast``・短縮名等)の順は問わない。
    短縮名は元の名前の直後へ置くため、署名の並びとは変わる。``self``・``cls`` と
    ``*args``・``**kwargs`` は、書いても省いても求めない。

    Args:
        node (ast.FunctionDef | ast.AsyncFunctionDef): 対象のdef。
        doc (str): そのdocstring。

    Returns:
        str | None: 違いの説明。合っていればNone。
    """
    documented = docstring_arguments(doc)
    if documented is None:
        return None
    arguments = node.args
    positional = [arg.arg for arg in arguments.posonlyargs + arguments.args if arg.arg not in IMPLICIT_ARGUMENTS]
    declared = positional + [arg.arg for arg in arguments.kwonlyargs]
    allowed = IMPLICIT_ARGUMENTS | {arg.arg for arg in (arguments.vararg, arguments.kwarg) if arg}
    unknown = [name for name in documented if name not in declared and name not in allowed]
    undocumented = [name for name in declared if name not in documented]
    if unknown or undocumented:
        detail = []
        if unknown:
            detail.append("引数に無い: " + ", ".join(unknown))
        if undocumented:
            detail.append("Args:に無い: " + ", ".join(undocumented))
        return " / ".join(detail)
    written = [name for name in documented if name in positional]
    if written != [name for name in positional if name in documented]:
        return "位置引数の順: {}(署名は {})".format(" → ".join(written), " → ".join(positional))
    return None


def own_statements(node):
    """``def`` 自身の本文を、入れ子の def・class の中へ入らずに辿る。"""
    stack = list(node.body)
    while stack:
        current = stack.pop()
        yield current
        if not isinstance(current, DEFINITIONS):
            stack.extend(ast.iter_child_nodes(current))


def raised_types(statements):
    """``raise`` 文の例外型名を、Raisesの規則の順(規則外は名前順)で返す。"""
    names = []
    for statement in statements:
        if not isinstance(statement, ast.Raise) or statement.exc is None:
            continue
        exception = statement.exc.func if isinstance(statement.exc, ast.Call) else statement.exc
        name = getattr(exception, "id", "") or getattr(exception, "attr", "")
        if name and name not in names:
            names.append(name)
    return [name for name in RAISES_ORDER if name in names] + sorted(name for name in names if name not in RAISES_ORDER)


def docstring_template(node):
    """``def`` の署名と本文から、Google形式のdocstringの行を組み立てて返す。

    署名から引数の名前と並び、本文から ``Returns``・``Yields``・``Raises`` を決める。``fast``・``ws``・
    値を返さない ``Returns`` は固定文でそのまま完成させ、書けない説明だけを :data:`TEMPLATE_MARK` にする。
    その印は型として読まれない形(引数は型を省き、戻り値はコロンを書かない)にして、スタブ生成と
    Sphinxのビルドが止まらないようにする。

    Args:
        node (ast.FunctionDef | ast.AsyncFunctionDef): 対象のdef。

    Returns:
        list[str]: docstringの各行。インデントと引用符は付けない。
    """
    arguments = node.args
    ordered = [arg.arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs if arg.arg not in IMPLICIT_ARGUMENTS]
    for short, long in ARGUMENT_ALIASES.items():
        if short in ordered and long in ordered:
            ordered.remove(short)
            ordered.insert(ordered.index(long) + 1, short)
    ordered += [f"*{arguments.vararg.arg}"] if arguments.vararg else []
    ordered += [f"**{arguments.kwarg.arg}"] if arguments.kwarg else []
    lines = [TEMPLATE_SUMMARY]
    if ordered:
        lines += ["", "Args:"]
        lines += ["    " + FIXED_ARGUMENT_TEXTS.get(name, f"{name}: {TEMPLATE_MARK}。") for name in ordered]
    statements = list(own_statements(node))
    if any(isinstance(statement, (ast.Yield, ast.YieldFrom)) for statement in statements):
        lines += ["", "Yields:", "    " + TEMPLATE_MARK]
    elif any(isinstance(statement, ast.Return) and statement.value is not None for statement in statements):
        lines += ["", "Returns:", "    " + TEMPLATE_MARK]
    else:
        lines += ["", "Returns:", "    " + FIXED_NO_RETURN_TEXT]
    raised = raised_types(statements)
    if raised:
        lines += ["", "Raises:"]
        lines += [f"    {name}: {TEMPLATE_MARK}。" for name in raised]
    return lines


def insert_docstring_templates(src):
    """docstringが無い ``def`` へテンプレートを入れたテキストと、入れた場所を返す。

    既存のdocstringは書き換えない。本文を同じ行に書いた ``def`` は、挿入すると壊れるため対象にしない。

    Args:
        src (Source): 対象のファイル。

    Returns:
        tuple[str, list[tuple[str, int]]]: 挿入後のテキストと、(def名, 行番号)の一覧。
    """
    targets = []
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS) or ast.get_docstring(node):
            continue
        first = node.body[0]
        if first.lineno != node.lineno:
            targets.append((first.lineno, first.col_offset, node))
    lines = list(src.lines)
    inserted = []
    # 行番号がずれないよう、後ろの def から順に入れる。
    for lineno, column, node in sorted(targets, key=lambda target: target[0], reverse=True):
        indent = " " * column
        body = docstring_template(node)
        block = [f'{indent}"""{body[0]}'] + [indent + line if line else "" for line in body[1:]] + [f'{indent}"""']
        lines[lineno - 1 : lineno - 1] = block
        inserted.append((node.name, lineno))
    return "\n".join(lines) + "\n", list(reversed(inserted))


# ---------------------------------------------------------------- 公開の範囲


def is_public_file(path):
    """公開のdocstringの決まりを当てるファイルかを返す(``core/`` と ``_`` で始まるモジュールは内部)。"""
    parts = Path(path).parts
    name = Path(path).name
    return not {"core", "__tests__", "_tools"} & set(parts) and (name == "__init__.py" or not name.startswith("_"))


def public_functions(src):
    """公開の決まりを当てる def を、(def, 入っているクラスかNone) で返す。

    モジュール直下の公開の関数と、公開のクラスの公開のメソッド(``__init__`` を含む)。入れ子の def は含めない。
    """
    if not is_public_file(src.path):
        return []
    result = []
    for stmt in src.tree.body:
        if isinstance(stmt, FUNCTIONS) and not stmt.name.startswith("_"):
            result.append((stmt, None))
        elif isinstance(stmt, ast.ClassDef) and not stmt.name.startswith("_"):
            result.extend((item, stmt) for item in stmt.body if isinstance(item, FUNCTIONS) and (not item.name.startswith("_") or item.name == "__init__"))
    return result


def decorators_of(node):
    """デコレーターの名前(``property``・``x.setter`` など)を返す。"""
    names = []
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        names.append(ast.unparse(target))
    return names


def is_property(node):
    """property の getter かを返す。"""
    return any(name in ("property", "cached_property", "functools.cached_property") for name in decorators_of(node))


def is_accessor(node):
    """property の setter・deleter と、overload の宣言かを返す。"""
    return any(name.endswith((".setter", ".deleter")) or name in ("overload", "typing.overload") for name in decorators_of(node))


def is_abstract(node):
    """本文が docstring と ``raise NotImplementedError`` だけ(派生クラスが書く)かを返す。"""
    body = [stmt for stmt in node.body if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))]
    return len(body) == 1 and isinstance(body[0], ast.Raise) and "NotImplementedError" in ast.unparse(body[0])


def always_raises(node):
    """最後の文が raise で、値を返す return が無い(正常には戻らない)かを返す。"""
    body = [stmt for stmt in node.body if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))]
    return bool(body) and isinstance(body[-1], ast.Raise)


# ---------------------------------------------------------------- docstring の行の編集


class DocBlock:
    """ソースの中の1つの docstring を、行の並び(先頭の字下げを除いたもの)として編集する。

    ``lines[0]`` が1行目(要約)。``Args:`` などの見出しは字下げ0、項目は4、続きの行は8以上になる。
    :meth:`render` で、元の字下げと引用符を付けたソースの行に戻す。
    """

    def __init__(self, src_lines, expr):
        self.start = expr.lineno
        self.end = expr.end_lineno
        first = src_lines[self.start - 1]
        self.indent = first[: len(first) - len(first.lstrip())]
        head = first.lstrip()
        match = re.match(r'^([rRuU]?)"""', head)
        if not match:
            raise ValueError("三重の二重引用符でない docstring")
        self.prefix = match.group(1)
        raw = [head[match.end() :], *src_lines[self.start : self.end]]
        last = raw[-1].rstrip()
        if not last.endswith('"""'):
            raise ValueError("閉じの引用符の後に文がある docstring")
        raw[-1] = last[:-3]
        lines = [raw[0]]
        lines.extend(line[len(self.indent) :] if line.startswith(self.indent) else line.lstrip() for line in raw[1:])
        while len(lines) > 1 and not lines[-1].strip():
            lines.pop()
        self.lines = [line.rstrip() for line in lines]
        self.original = list(self.lines)

    @classmethod
    def from_text(cls, text):
        """``ast.get_docstring`` で取り出した文字列から作る(行の編集だけに使う。:meth:`render` は使えない)。"""
        block = cls.__new__(cls)
        block.start = block.end = 0
        block.indent = block.prefix = ""
        block.lines = [line.rstrip() for line in text.splitlines()] or [""]
        block.original = list(block.lines)
        return block

    @property
    def changed(self):
        return self.lines != self.original

    def render(self):
        """ソースの行の並びを返す。"""
        quote = f'{self.indent}{self.prefix}"""'
        if len(self.lines) == 1:
            return [f'{quote}{self.lines[0]}"""']
        body = [f"{self.indent}{line}" if line.strip() else "" for line in self.lines[1:]]
        return [quote + self.lines[0], *body, f'{self.indent}"""']

    # ---- 見出し

    def headers(self):
        """(見出し, 行の番号) の並び。"""
        return [(line.strip(), index) for index, line in enumerate(self.lines) if line.strip() in DOCSTRING_SECTIONS and not line.startswith(" ")]

    def section_range(self, header):
        """見出しの中身の範囲 (始め, 終わり)。見出しが無ければNone。"""
        found = dict(self.headers())
        if header not in found:
            return None
        start = found[header] + 1
        later = [index for _name, index in self.headers() if index > found[header]]
        end = later[0] if later else len(self.lines)
        while end > start and not self.lines[end - 1].strip():
            end -= 1
        return start, end

    def ensure_section(self, header):
        """見出しが無ければ、決まった順の位置へ足して、中身の始めの番号を返す。"""
        span = self.section_range(header)
        if span:
            return span[1]
        order = DOCSTRING_SECTIONS.index(header)
        later = [index for name, index in self.headers() if DOCSTRING_SECTIONS.index(name) > order]
        if later:
            position = later[0]
            self.lines[position:position] = [header, ""]
            return position + 1
        while len(self.lines) > 1 and not self.lines[-1].strip():
            self.lines.pop()
        self.lines += ["", header]
        return len(self.lines)

    def entries(self, header):
        """見出しの中の項目を (名前, 始め, 終わり) で返す(終わりは続きの行を含めた次の番号)。"""
        span = self.section_range(header)
        if not span:
            return []
        result = []
        for index in range(*span):
            line = self.lines[index]
            if line.startswith("    ") and not line.startswith("     "):
                if header in ("Returns:", "Yields:"):
                    # 戻り値の項目は型(``list[str]``・``Node | None``)で始まる。
                    result.append([line.strip().split(":", 1)[0], index, index + 1])
                    continue
                match = re.match(r"^\s{4}(\*{0,2}[A-Za-z_][\w.]*)\s*(?:\(|:)", line)
                if match:
                    result.append([match.group(1).lstrip("*"), index, index + 1])
                    continue
            if result and (line.startswith("     ") or not line.strip()):
                result[-1][2] = index + 1
        for entry in result:
            while entry[2] > entry[1] + 1 and not self.lines[entry[2] - 1].strip():
                entry[2] -= 1
        return [tuple(entry) for entry in result]

    def entry_text(self, header, name):
        """項目の行(字下げ4を除いたもの)を返す。無ければNone。"""
        for entry, start, end in self.entries(header):
            if entry == name:
                return [line[4:] for line in self.lines[start:end]]
        return None


# ---------------------------------------------------------------- 引数の行の補い


def _literal_kind(text):
    try:
        value = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return None
    if value is None:
        return "None"
    for kind in (bool, int, float, str):
        if type(value) is kind:
            return kind.__name__
    return None


def _defaults(node):
    """引数名から既定値の式の文字列への対応(既定値の無い引数は入らない)。"""
    arguments = node.args
    positional = arguments.posonlyargs + arguments.args
    result = {}
    for arg, default in zip(positional[len(positional) - len(arguments.defaults) :], arguments.defaults):
        result[arg.arg] = ast.unparse(default)
    for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        if default is not None:
            result[arg.arg] = ast.unparse(default)
    return result


def expected_arguments(node):
    """``Args:`` に書く引数の名前を、書く順に返す(短縮名は元の名前の直後)。"""
    arguments = node.args
    ordered = [arg.arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs if arg.arg not in IMPLICIT_ARGUMENTS]
    for short, long in ARGUMENT_ALIASES.items():
        if short in ordered and long in ordered:
            ordered.remove(short)
            ordered.insert(ordered.index(long) + 1, short)
    return ordered


def argument_entry(name, node, inherited=None):
    """足りない引数の行(字下げ4を除いたもの)を作る。

    引数の表の決まり文句 → 基底の同じメソッドの行 → ``TODO`` の順に探す。

    Args:
        name (str): 引数名。
        node (ast.FunctionDef | ast.AsyncFunctionDef): 対象のdef。
        inherited (list[str] | None): 基底の同じメソッドの、同じ引数の行。

    Returns:
        list[str]: 項目の行。
    """
    if name in FIXED_ARGUMENT_TEXTS:
        return [FIXED_ARGUMENT_TEXTS[name]]
    spec = arguments_table.ARGUMENTS.get(name)
    default = _defaults(node).get(name)
    if spec is not None and spec.text and spec.whole and spec.type:
        type_text = spec.type + (" | None" if default == "None" and "None" not in spec.type else "")
        return [f"{name} ({type_text}): {spec.text}"]
    if inherited:
        return list(inherited)
    type_text = spec.type if spec is not None and spec.type else None
    kind = _literal_kind(default) if default is not None else None
    if type_text is None and kind and kind != "None":
        type_text = kind
    if type_text and default == "None" and "None" not in type_text:
        type_text += " | None"
    text = f"{TEMPLATE_MARK}説明を書く。"
    if kind:
        text += f"既定は{arguments_table.format_default(default)}。"
    return [f"{name} ({type_text}): {text}"] if type_text else [f"{name}: {text}"]


def fix_arguments(block, node, inherited_entry=None, *, create=False):
    """``Args:`` の足りない行を足し、名前を変えた引数の行の名前を直す。

    Args:
        block (DocBlock): 対象のdocstring。
        node (ast.FunctionDef | ast.AsyncFunctionDef): 対象のdef。
        inherited_entry (Callable[[str], list[str] | None] | None): 引数名から基底の行を返す関数。
        create (bool): Trueなら、``Args:`` が無いときに見出しから作る。
    """
    expected = expected_arguments(node)
    if not expected:
        return
    if block.section_range("Args:") is None:
        if not create:
            return
        block.ensure_section("Args:")
    arguments = node.args
    allowed = IMPLICIT_ARGUMENTS | {arg.arg for arg in (arguments.vararg, arguments.kwarg) if arg}
    documented = [name for name, _start, _end in block.entries("Args:")]
    unknown = [name for name in documented if name not in expected and name not in allowed]
    missing = [name for name in expected if name not in documented]
    if len(unknown) == 1 and len(missing) == 1:
        known = [name for name in documented if name not in allowed]
        if known.index(unknown[0]) == expected.index(missing[0]):
            for _name, start, _end in block.entries("Args:"):
                if _name == unknown[0]:
                    block.lines[start] = re.sub(rf"^(\s{{4}}\*{{0,2}}){re.escape(unknown[0])}\b", rf"\g<1>{missing[0]}", block.lines[start])
            return
    for name in missing:
        entries = block.entries("Args:")
        positions = {entry: (start, end) for entry, start, end in entries}
        before = [other for other in expected[: expected.index(name)] if other in positions]
        after = [other for other in expected[expected.index(name) + 1 :] if other in positions]
        if before:
            at = positions[before[-1]][1]
        elif after:
            at = positions[after[0]][0]
        else:
            span = block.section_range("Args:")
            at = span[1] if span else block.ensure_section("Args:")
        lines = argument_entry(name, node, inherited_entry(name) if inherited_entry else None)
        block.lines[at:at] = ["    " + lines[0], *("    " + line for line in lines[1:])]


# ---------------------------------------------------------------- Returns・Yields・Raises


def _returns_value(statements):
    return any(
        isinstance(stmt, ast.Return) and stmt.value is not None and not (isinstance(stmt.value, ast.Constant) and stmt.value.value is None)
        for stmt in statements
    )


def _returns_none(statements):
    return any(
        isinstance(stmt, ast.Return) and (stmt.value is None or (isinstance(stmt.value, ast.Constant) and stmt.value.value is None)) for stmt in statements
    )


def _yields(statements):
    return [stmt for stmt in statements if isinstance(stmt, (ast.Yield, ast.YieldFrom))]


def _first_entry_type(block, header):
    span = block.section_range(header)
    if not span:
        return None
    for line in block.lines[span[0] : span[1]]:
        if line.strip():
            text = line.strip()
            return text.split(":", 1)[0] if ":" in text else text
    return None


def direct_raises(node):
    """本文で直接 raise する例外の型名(呼んだ先の例外と動的な raise は含めない)。"""
    if is_abstract(node):
        return []
    return [name for name in raised_types(list(own_statements(node))) if re.match(r"^[A-Z]\w*$", name)]


def returns_problems(node, block):
    """``Returns:``・``Yields:`` と本文の食い違いを返し、直せるものは直す。

    Returns:
        list[tuple[str, str]]: 直せなかった食い違いの (コード, 説明)。
    """
    if is_property(node) or is_accessor(node) or node.name == "__init__" or is_abstract(node):
        return []
    statements = list(own_statements(node))
    yields = _yields(statements)
    value = _returns_value(statements)
    headers = [name for name, _index in block.headers()]
    problems = []
    if yields:
        if "Yields:" not in headers:
            if "Returns:" in headers:
                problems.append(("L078", "yield するのに Returns: に書いている(Yields: にする)"))
            else:
                bare = all(
                    isinstance(item, ast.Yield) and (item.value is None or (isinstance(item.value, ast.Constant) and item.value.value is None))
                    for item in yields
                )
                at = block.ensure_section("Yields:")
                block.lines[at:at] = ["    " + (FIXED_NO_YIELD_TEXT if bare else f"{TEMPLATE_MARK}渡す値の型と説明を書く。")]
        return problems
    if "Yields:" in headers:
        problems.append(("L078", "yield しないのに Yields: がある"))
    if "Returns:" not in headers:
        if value:
            at = block.ensure_section("Returns:")
            block.lines[at:at] = [f"    {TEMPLATE_MARK}戻り値の型と説明を書く。"]
        elif not always_raises(node):
            at = block.ensure_section("Returns:")
            block.lines[at:at] = ["    " + FIXED_NO_RETURN_TEXT]
        return problems
    first = _first_entry_type(block, "Returns:") or ""
    if not value and not first.startswith(("None", "NoReturn", TEMPLATE_MARK)) and not always_raises(node):
        problems.append(("L078", f"値を返さないのに Returns: の型が {first}"))
    if value and _returns_none(statements) and first and not re.search(r"\bNone\b|\bAny\b|\bobject\b", first):
        problems.append(("L116", f"None を返す道があるのに Returns: の型({first})に None が無い"))
    return problems


def fix_raises(block, node):
    """本文で直接 raise する型のうち ``Raises:`` に無いものを、決まった順の位置へ足す。"""
    raised = direct_raises(node)
    listed = [name for name, _start, _end in block.entries("Raises:")]
    for name in raised:
        if name in listed:
            continue
        at = block.ensure_section("Raises:")
        entries = block.entries("Raises:")
        if name in RAISES_ORDER:
            later = [start for entry, start, _end in entries if entry in RAISES_ORDER and RAISES_ORDER.index(entry) > RAISES_ORDER.index(name)]
            others = [start for entry, start, _end in entries if entry not in RAISES_ORDER]
            candidates = later + others
            at = min(candidates) if candidates else (entries[-1][2] if entries else at)
        else:
            at = entries[-1][2] if entries else at
        block.lines[at:at] = [f"    {name}: {TEMPLATE_MARK}条件を書く。"]
        listed.append(name)


def raises_wording(block):
    """条件で書いていない ``Raises:`` の項目の名前を返す。"""
    bad = []
    for name, start, end in block.entries("Raises:"):
        text = " ".join(line.strip() for line in block.lines[start:end])
        if not re.search(r"場合|とき|と同じ|" + TEMPLATE_MARK, text):
            bad.append(name)
    return bad


# ---------------------------------------------------------------- 1行目・property


def _is_prose(line):
    """字下げの無い、箇条書きでも図表でもない文章の行かを返す。"""
    return bool(line.strip()) and not line.startswith(" ") and not re.match(r"^(?:[-*+] |\d+\. |\.\. |>>> |\|)", line) and not line.rstrip().endswith("::")


def split_summary(block):
    """1行目が2文以上なら、2文目以降を次の段落へ移す。"""
    first = block.lines[0]
    depth = 0
    quoted = False
    index = 0
    cut = None
    while index < len(first):
        if first.startswith("``", index):
            quoted = not quoted
            index += 2
            continue
        char = first[index]
        if not quoted:
            if char in "(「":
                depth += 1
            elif char in ")」" and depth:
                depth -= 1
            elif char == "。" and depth == 0 and index < len(first) - 1:
                cut = index + 1
                break
        index += 1
    if cut is None:
        return False
    rest = first[cut:].strip()
    if not rest:
        return False
    body = block.lines[1:]
    while body and not body[0].strip():
        body.pop(0)
    if body and body[0].strip() not in DOCSTRING_SECTIONS and _is_prose(body[0]) and (len(body) < 2 or not body[1].strip() or _is_prose(body[1])):
        # 次の段落が文章なら、移した文をその段落の先頭へつなぐ(箇条書き・字下げした行の直前には空行が要るので、つながない)。
        block.lines = [first[:cut], "", rest, *body]
    else:
        block.lines = [first[:cut], "", rest] + (["", *body] if body else [])
    return True


PROPERTY_FIRST_LINE = re.compile(r"^[^\s:][^:]*: \S")
PROPERTY_SUMMARY = re.compile(r"^(?P<noun>[^を]+)を(?:返す|取得する|取得・設定する)。$")


def fix_property(block):
    """「〜を返す。」と ``Returns:`` で書いた property の docstring を「型: 説明。」へ直す。

    Returns:
        bool | None: 直したらTrue、もともと決まりどおりならFalse、直せなければNone。
    """
    headers = [name for name, _index in block.headers()]
    if PROPERTY_FIRST_LINE.match(block.lines[0]) and "Returns:" not in headers:
        # 2段落目が1行目の説明の言い直しだけなら消す(「int: 形式の版。」の後の「版。」)。
        noun = block.lines[0].split(": ", 1)[1].rstrip("。")
        if len(block.lines) == 3 and not block.lines[1].strip() and block.lines[2].strip().rstrip("。") in noun:
            block.lines = block.lines[:1]
            return True
        return False
    match = PROPERTY_SUMMARY.match(block.lines[0])
    entries = block.entries("Returns:")
    if not match or len(entries) != 1:
        return None
    _name, start, end = entries[0]
    entry = [line[4:] for line in block.lines[start:end]]
    head = re.match(r"^(?P<type>[^:]+?):\s*(?P<text>.*)$", entry[0])
    if not head:
        return None
    description = [head.group("text")] + [line.strip() for line in entry[1:]]
    description = [line for line in description if line]
    span_start = dict(block.headers())["Returns:"]
    span_end = block.section_range("Returns:")[1]
    middle = list(block.lines[1:span_start])
    tail = block.lines[span_end:]
    while middle and not middle[0].strip():
        middle.pop(0)
    while middle and not middle[-1].strip():
        middle.pop()
    while tail and not tail[0].strip():
        tail.pop(0)
    lines = [f"{head.group('type')}: {match.group('noun')}。"]
    if description and not (len(description) == 1 and description[0].rstrip("。") in match.group("noun")):
        lines += ["", *description]
    if middle:
        lines += ["", *middle]
    if tail:
        lines += ["", *tail]
    block.lines = lines
    return True


# ---------------------------------------------------------------- 型・参照・例の後追い


CHOICE = re.compile(r'``"([^"`]+)"``')
LITERAL = re.compile(r"Literal\[([^\]]*)\]")


def literal_values(type_text):
    """型の文字列に書いた ``Literal[...]`` の値を返す。"""
    values = []
    for match in LITERAL.finditer(type_text or ""):
        try:
            parsed = ast.literal_eval(f"[{match.group(1)}]")
        except (ValueError, SyntaxError):
            continue
        values += [value for value in parsed if value not in values]
    return values


def argument_types(block):
    """``Args:`` の (名前, 型の文字列, 説明) の並び。"""
    result = []
    for name, start, end in block.entries("Args:"):
        lines = [line.strip() for line in block.lines[start:end]]
        joined = " ".join(lines)
        match = re.match(r"^\*{0,2}\w+\s*\(((?:[^()]|\([^()]*\))*)\)\s*:\s*(.*)$", joined)
        if match:
            result.append((name, match.group(1), match.group(2)))
    return result


TYPE_WORDS = {
    "bool": "bool",
    "int": "int",
    "float": "float",
    "数値": "float",
    "文字列": "str",
    "str": "str",
    "None": "None",
    "list": "list",
    "tuple": "tuple",
    "dict": "dict",
}


def type_message_problems(node, block):
    """``TypeError("xはTで指定してください")`` と ``Args:`` の型が合わないものを返す。"""
    types = {name: type_text for name, type_text, _text in argument_types(block)}
    problems = []
    for stmt in own_statements(node):
        if not (isinstance(stmt, ast.Raise) and isinstance(stmt.exc, ast.Call) and getattr(stmt.exc.func, "id", "") == "TypeError" and stmt.exc.args):
            continue
        message = stmt.exc.args[0]
        if isinstance(message, ast.Constant) and isinstance(message.value, str):
            text = message.value
        elif isinstance(message, ast.JoinedStr):
            text = "".join(part.value if isinstance(part, ast.Constant) else "{}" for part in message.values)
        else:
            continue
        match = re.match(r"^(\w+)は(.+?)で指定してください", text)
        if not match or match.group(1) not in types:
            continue
        have = types[match.group(1)]
        wanted = [TYPE_WORDS[word] for word in re.split(r"[・か、]|または", match.group(2)) if word in TYPE_WORDS]
        missing = []
        for word in wanted:
            if word in have or (word == "float" and "int" in have) or (word == "str" and "Literal" in have):
                continue
            if word in ("list", "tuple") and re.search(r"Sequence|Iterable", have):
                continue
            missing.append(word)
        if missing:
            problems.append(f"{match.group(1)} の型({have})に、TypeErrorの文言が言う {'・'.join(missing)} が無い")
    return problems


def choice_problems(node, block, module_constants):
    """選べる値を説明に並べた ``str`` と、``Literal`` と本体の選択肢の食い違いを返す。"""
    problems = []
    body_text = ast.unparse(node)
    for name, type_text, text in argument_types(block):
        parts = [part.strip() for part in type_text.split("|")]
        if "str" in parts and len(set(CHOICE.findall(text))) >= 2 and not re.search(r"など|例えば|のような|のように", text):
            problems.append(f"{name} は選べる値を説明に並べているので、型を Literal[...] で書く")
        values = literal_values(type_text)
        if not values:
            continue
        for constant, choices in module_constants.items():
            if re.search(rf"\b{re.escape(name)}\b not in {re.escape(constant)}\b", body_text) and set(choices) != set(values):
                problems.append(f"{name} の Literal の値が、本体の {constant} と違う")
    return problems


def string_constants(tree):
    """モジュール直下の、文字列だけを並べた tuple・list・set・frozenset の定数。"""
    result = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            value = stmt.value
            if isinstance(value, ast.Call) and getattr(value.func, "id", "") == "frozenset" and value.args:
                value = value.args[0]
            if (
                isinstance(value, (ast.Tuple, ast.List, ast.Set))
                and value.elts
                and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in value.elts)
            ):
                result[stmt.targets[0].id] = [item.value for item in value.elts]
    return result


ROLE = re.compile(r":(meth|func|class|data|attr):`~?([^`<]+?)(?:\s*<([^>]+)>)?`")


def reference_problems(doc, index, owner):
    """``:meth:`` などの参照先と、Examples の呼び出しを調べる。

    Args:
        doc (str): docstring。
        index (PackageIndex | None): mlib 全体の名前。Noneなら調べない。
        owner (str | None): docstring を持つクラスの名前。

    Returns:
        list[tuple[str, str]]: (コード, 説明) の並び。
    """
    if index is None:
        return []
    problems = []
    for match in ROLE.finditer(doc):
        role, target = match.group(1), (match.group(3) or match.group(2)).strip().rstrip("()")
        if target.startswith(("om2.", "oma2.", "maya.", "OpenMaya", "cmds.", "mel.")):
            continue
        parts = target.split(".")
        if parts[0] == "mlib":
            parts = parts[1:]
        message = index.reference_problem(role, parts, owner)
        if message:
            problems.append(("L115", f"{match.group(0)}: {message}"))
    code = [line.strip()[4:] for line in doc.splitlines() if line.strip().startswith((">>> ", "... "))]
    if code:
        try:
            tree = ast.parse("\n".join(code))
        except SyntaxError as error:
            problems.append(("L114", f"Examples の構文の誤り: {error.msg}"))
            return problems
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            base = call.func.value
            if isinstance(base, ast.Name) and base.id in FOREIGN_MODULES:
                continue
            name = call.func.attr
            if isinstance(base, ast.Name) and base.id == "mlib":
                if not index.has_public(name):
                    problems.append(("L114", f"Examples の mlib.{name} が mlib に無い"))
                continue
            if name.startswith("_") or not re.search(r"[A-Z]", name):
                continue
            signatures = index.signatures.get(name)
            if signatures is None:
                problems.append(("L114", f"Examples の .{name}( が mlib に無い"))
                continue
            if any(signature.kwargs for signature in signatures):
                continue
            known = set().union(*(signature.names for signature in signatures))
            problems.extend(
                ("L114", f"Examples の {name}({keyword.arg}=) が署名に無い") for keyword in call.keywords if keyword.arg and keyword.arg not in known
            )
    return problems


#: Examples で mlib 以外のモジュールとして扱う名前。
FOREIGN_MODULES = {"cmds", "mel", "om2", "oma2", "om1", "oma1", "omui", "os", "sys", "json", "math", "re", "io", "pathlib", "maya"}


class Signature:
    """1つの def の引数名。"""

    def __init__(self, node):
        arguments = node.args
        self.names = [arg.arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs]
        self.positional = [arg.arg for arg in arguments.posonlyargs + arguments.args]
        self.keyword_only = [arg.arg for arg in arguments.kwonlyargs]
        self.kwargs = arguments.kwarg is not None
        self.varargs = arguments.vararg is not None


class PackageIndex:
    """mlib 全体の def・クラス・モジュール直下の名前(参照と呼び出しの検査に使う)。

    Args:
        sources (Iterable[Source]): mlib のソース。
        classes (Iterable[ClassInfo]): ``collect_classes`` で集めたクラス(親を解決したもの)。
    """

    def __init__(self, sources, classes):
        self.signatures = collections.defaultdict(list)
        self.module_names = set()
        self.module_constants = set()
        self.modules = set()
        self.classes = {}
        for cls in classes:
            self.classes.setdefault(cls.name, []).append(cls)
        for src in sources:
            self.modules.add(src.path.stem)
            for node in ast.walk(src.tree):
                if isinstance(node, FUNCTIONS):
                    self.signatures[node.name].append(Signature(node))
            for stmt in src.tree.body:
                if isinstance(stmt, (*FUNCTIONS, ast.ClassDef)):
                    self.module_names.add(stmt.name)
                elif isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name):
                            self.module_constants.add(target.id)
                elif isinstance(stmt, ast.ImportFrom):
                    for alias in stmt.names:
                        self.module_names.add(alias.asname or alias.name)

    def has_public(self, name):
        return name in self.module_names or name in self.classes or name in self.modules

    def has_method(self, class_name, method):
        for cls in self.classes.get(class_name, []):
            for current in [cls, *cls.ancestors()]:
                if method in current.methods:
                    return True
                for item in current.node.body:
                    if isinstance(item, (ast.Assign, ast.AnnAssign)):
                        targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                        if any(isinstance(target, ast.Name) and target.id == method for target in targets):
                            return True
        return False

    def reference_problem(self, role, parts, owner):
        """参照先が見つからなければ説明を返す。"""
        last = parts[-1]
        if role == "class":
            return None if last in self.classes or last in self.module_names else "クラスが mlib に無い"
        if role in ("data", "attr"):
            if last in self.module_constants or last in self.module_names:
                return None
            if len(parts) >= 2 and parts[-2] in self.classes:
                return None if self.has_method(parts[-2], last) else "クラスにその名前が無い"
            return None if owner and self.has_method(owner, last) else "名前が mlib に無い"
        # meth・func
        if len(parts) >= 2 and parts[-2] in self.classes:
            return None if self.has_method(parts[-2], last) else f"{parts[-2]} に {last} が無い"
        if len(parts) >= 2 and parts[-2] not in self.modules and parts[-2][:1].isupper():
            # mlib に無いクラス(list・dict など)のメソッドは調べない。
            return None
        return None if last in self.signatures or last in self.module_names else "名前が mlib に無い"


# ---------------------------------------------------------------- 基底の docstring


class Inheritance:
    """クラスの親をたどって、上書き元のメソッドの docstring を探す。

    Args:
        classes (Iterable[ClassInfo]): ``collect_classes`` で集めたクラス。
    """

    def __init__(self, classes):
        self._classes = {(Path(cls.path).resolve(), cls.name): cls for cls in classes}

    def base_docs(self, path, class_name, method):
        """上書き元のメソッドの docstring(近い順)。"""
        cls = self._classes.get((Path(path).resolve(), class_name))
        if cls is None:
            return []
        result = []
        for ancestor in cls.ancestors():
            found = ancestor.methods.get(method)
            if found:
                doc = ast.get_docstring(found[1])
                if doc:
                    result.append(doc)
        return result

    def entry(self, path, class_name, method, argument):
        """上書き元のメソッドの ``Args:`` の、同じ引数の行(字下げ4を除いたもの)。"""
        for doc in self.base_docs(path, class_name, method):
            lines = DocBlock.from_text(doc).entry_text("Args:", argument)
            if lines:
                return lines
        return None


# ---------------------------------------------------------------- 1ファイルの検査と修正


def _docstring_expr(node):
    first = node.body[0] if node.body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return first
    return None


def _needs_docstring(node, owner):
    """docstring が無いときに求めるかを返す。"""
    if is_accessor(node):
        return False
    if node.name == "__init__":
        arguments = node.args
        if not [arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs if arg.arg not in IMPLICIT_ARGUMENTS]:
            return False
        return "Args:" not in (ast.get_docstring(owner) or "")
    return True


def analyze(src, index=None, inheritance=None):
    """1ファイルの docstring を調べ、直せるものを直したテキストを作る。

    Args:
        src (Source): 対象のソース。
        index (PackageIndex | None): mlib 全体の名前(参照と Examples の検査に使う)。
        inheritance (Inheritance | None): 上書き元の docstring を探すもの。

    Returns:
        tuple[list[tuple[int, str, str]], str | None]: (違反の (行, コード, 説明) の並び, 直したテキスト)。
        直すものが無ければテキストはNone。
    """
    found = []
    replacements = []
    publics = public_functions(src)
    public_ids = {id(node) for node, _owner in publics}
    owners = {id(node): owner for node, owner in publics}
    constants = string_constants(src.tree)

    # 公開の決まり(L070〜L074)は、これまでどおり名前が _ で始まらない def のすべてに当てる。
    for node in ast.walk(src.tree):
        if isinstance(node, FUNCTIONS) and not node.name.startswith("_"):
            doc = ast.get_docstring(node)
            if doc:
                found += _basic_problems(node, doc)

    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS):
            continue
        public = id(node) in public_ids
        owner = owners.get(id(node))
        expr = _docstring_expr(node)
        if expr is None:
            if public and _needs_docstring(node, owner) and node.body and node.body[0].lineno != node.lineno:
                base = inheritance.base_docs(src.path, owner.name, node.name) if inheritance and owner is not None else []
                if base:
                    # 上書き元の docstring が古くても、写した先で足りない引数の行を同じ回に補う。
                    copied = DocBlock.from_text(base[0])

                    def entry(argument, node=node, owner=owner):
                        return inheritance.entry(src.path, owner.name, node.name, argument)

                    fix_arguments(copied, node, entry, create=True)
                    lines = copied.lines
                else:
                    lines = docstring_template(node)
                found.append((node.lineno, "L077", f"{node.name}: docstring が無い" + ("(上書き元を写す)" if base else "(雛形を入れる)")))
                replacements.append((node.body[0].lineno, node.body[0].lineno - 1, _render_new(lines, node.body[0].col_offset)))
            continue
        try:
            block = DocBlock(src.lines, expr)
        except ValueError:
            continue
        doc = ast.get_docstring(node) or ""
        detail = check_docstring_arguments(node, doc)
        if detail:
            found.append((node.lineno, "L076", f"{node.name}: {detail}"))
        inherited = None
        if inheritance is not None and owner is not None:

            def inherited(argument, node=node, owner=owner):
                return inheritance.entry(src.path, owner.name, node.name, argument)

        if public:
            if is_property(node):
                result = fix_property(block)
                if result is None:
                    found.append((node.lineno, "L082", f"{node.name}: property の docstring は「型: 説明。」の1行で始める"))
                elif result:
                    found.append((node.lineno, "L082", f"{node.name}: property の docstring を「型: 説明。」へ直す"))
            if split_summary(block):
                found.append((node.lineno, "L111", f"{node.name}: docstring の1行目は1文にする(2文目以降は次の段落へ)"))
            if expected_arguments(node) and block.section_range("Args:") is None and not is_property(node):
                found.append((node.lineno, "L076", f"{node.name}: 引数があるのに Args: が無い"))
            fix_arguments(block, node, inherited, create=not is_property(node))
            before = list(block.lines)
            for code, message in returns_problems(node, block):
                found.append((node.lineno, code, f"{node.name}: {message}"))
            if block.lines != before:
                found.append((node.lineno, "L078", f"{node.name}: Returns:・Yields: を本文に合わせて足す"))
            missing = [name for name in direct_raises(node) if name not in [entry for entry, _s, _e in block.entries("Raises:")]]
            if missing:
                found.append((node.lineno, "L079", f"{node.name}: 本文で raise する {'・'.join(missing)} が Raises: に無い"))
                fix_raises(block, node)
            for name in raises_wording(block):
                found.append((node.lineno, "L112", f"{node.name}: Raises: の {name} は条件(「〜場合。」「〜とき。」)で書く"))
            for message in type_message_problems(node, block):
                found.append((node.lineno, "L113", f"{node.name}: {message}"))
            for message in choice_problems(node, block, constants):
                found.append((node.lineno, "L117" if "Literal[...]" in message else "L118", f"{node.name}: {message}"))
            for code, message in reference_problems("\n".join(block.lines), index, owner.name if owner is not None else None):
                found.append((node.lineno, code, f"{node.name}: {message}"))
        else:
            fix_arguments(block, node, inherited)
        if block.changed:
            replacements.append((block.start, block.end, block.render()))

    for node in ast.walk(src.tree):
        if isinstance(node, (ast.Module, *DEFINITIONS)):
            doc = ast.get_docstring(node)
            if doc and TEMPLATE_MARK in doc:
                name = getattr(node, "name", src.path.stem)
                found.append((node.body[0].lineno, "L077", f"{name}: docstring の {TEMPLATE_MARK} が残っている"))
    if is_public_file(src.path):
        for stmt in src.tree.body:
            if isinstance(stmt, ast.ClassDef) and not stmt.name.startswith("_") and not _is_exception(stmt):
                doc = ast.get_docstring(stmt) or ""
                if not re.search(r"^Examples?:\s*$", doc, re.MULTILINE) or ">>>" not in doc:
                    found.append((stmt.lineno, "L119", f"{stmt.name}: 公開クラスの docstring に Examples: と >>> の使用例を書く"))
                elif index is not None:
                    for code, message in reference_problems(doc, index, stmt.name):
                        found.append((stmt.lineno, code, f"{stmt.name}: {message}"))
    if not replacements:
        return found, None
    lines = list(src.lines)
    for start, end, new in sorted(replacements, key=lambda item: item[0], reverse=True):
        lines[start - 1 : end] = new
    return found, "\n".join(lines) + "\n"


def _is_exception(node):
    """例外クラス(名前が Error・Exception・Warning・Cancelled で終わる)かを返す。"""
    return node.name.endswith(("Error", "Exception", "Warning", "Cancelled"))


def _render_new(lines, column):
    indent = " " * column
    if len(lines) == 1:
        return [f'{indent}"""{lines[0]}"""']
    return [f'{indent}"""{lines[0]}'] + [indent + line if line else "" for line in lines[1:]] + [f'{indent}"""']


def _basic_problems(node, doc):
    """見出しの順・Raisesの並び・1行目・固定文・用語(L070〜L074)。"""
    found = []
    sections = docstring_sections(doc)
    if sections != sorted(sections, key=DOCSTRING_SECTIONS.index):
        found.append((node.lineno, "L070", f"docstringの見出しの順: {' → '.join(sections)}"))
    raised = [name for name in docstring_entries(doc, "Raises:") if name in RAISES_ORDER]
    if raised != sorted(raised, key=RAISES_ORDER.index):
        found.append((node.lineno, "L071", f"Raisesの並び: {' → '.join(raised)}(規則は {' → '.join(RAISES_ORDER)})"))
    summary = doc.splitlines()[0].rstrip()
    if summary and not summary.endswith("。"):
        found.append((node.lineno, "L072", "docstringの1行目は動詞文「〜する。」で終える"))
    if any(arg.arg == "fast" for arg in node.args.kwonlyargs) and "fast (bool)" in doc and FIXED_FAST_TEXT not in doc:
        found.append((node.lineno, "L073", f"fastの説明は固定文にする: {FIXED_FAST_TEXT}"))
    for word, replacement in BANNED_TERMS.items():
        if word in doc:
            found.append((node.lineno, "L074", f"用語「{word}」は使わない({replacement})"))
    return found


def check(src, index=None, inheritance=None):
    """1ファイルの docstring の違反を返す(書き換えない)。

    Returns:
        list[tuple[int, str, str]]: (行番号, コード, 説明) の並び。
    """
    return analyze(src, index, inheritance)[0]


def fix(src, index=None, inheritance=None):
    """1ファイルの docstring を直したテキストを返す。直すものが無ければNone。"""
    return analyze(src, index, inheritance)[1]
