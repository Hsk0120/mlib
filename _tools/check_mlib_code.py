"""コードの書き方を調べ、直せるものを直す(L120〜L127)。

``check_mlib_layout.py`` が読み込んで使う部品で、単独では実行しない
(``check_mlib_layout.py --check`` が検査し、``--format`` が直してから検査する)。

- L120 ``__repr__`` のクラス名は ``type(self).__name__`` で書く(f-string の先頭の直書きのクラス名を直す)
- L121 mlib の関数・メソッドへ True・False を位置で渡さない(引数名が1つに決まるものは ``name=True`` へ直す。
  ``worldSpace``(短縮名 ``ws``)・``state`` は位置で渡してよい)
- L122 呼び出しのキーワード引数を、呼ぶ先の署名の順に並べる(値が名前・定数・属性だけのときに直す)
- L123 ``isinstance`` の型の並びを決まった順(組み込みの型を :data:`BUILTIN_ORDER` の順に先、ほかは元の順)にする
- L124 数値・bool の入力の検査は補助関数(``util._require_number``・``util._finite``・``decorator._require_bool``)で書く(検査だけ)
- L125 使われていない非公開の関数・クラス・定数(mlib・テスト・ツールのどこにも名前が無い。検査だけ)
- L126 本体の ``TODO``・``FIXME``・``XXX``・``HACK`` のコメント(検査だけ)
- L127 例外の文言が案内する ``名前=`` が、その関数の引数にも(非公開の補助なら)公開の呼び出し元の引数にも無い(検査だけ)

L121・L122 は、呼ぶ先を名前で決めるので、``self.x(...)``・``cls.x(...)``・``super().x(...)``・モジュール直下の関数の
``x(...)``・mlib のモジュールの ``module.x(...)`` だけを見る(OpenMaya の同じ名前のメソッドを書き換えないため)。

ast と tokenize だけを使うため通常の Python で実行でき、mlib や Maya を import しない。
"""

import ast
import re
import tokenize

#: ``isinstance`` で先に並べる組み込みの型と、その順。
BUILTIN_ORDER = ["bool", "int", "float", "complex", "str", "bytes", "list", "tuple", "set", "frozenset", "dict"]
#: 位置で True・False を渡してよい引数(L121)。
POSITIONAL_BOOLS = frozenset({"worldSpace", "ws", "state"})
#: 残さないコメントの印(L126)。
LEFTOVER_COMMENT = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
#: 呼ぶ先を名前で決めてよい、呼び出しの左側の名前。
SAFE_BASES = frozenset({"self", "cls"})

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _column(line, offset):
    """ASTの桁(UTF-8のバイト数)を、文字数の桁へ直す。"""
    return len(line.encode("utf-8")[:offset].decode("utf-8", "ignore"))


def _span(src, node):
    """1行に収まるノードの (行番号, 始めの桁, 終わりの桁)(文字数)。複数行ならNone。"""
    if node.lineno != node.end_lineno:
        return None
    line = src.lines[node.lineno - 1]
    return node.lineno, _column(line, node.col_offset), _column(line, node.end_col_offset)


class _Edits:
    """行ごとの置き換えを集め、後ろから当てる。"""

    def __init__(self, src):
        self.src = src
        self.items = []

    def replace(self, lineno, start, end, text):
        self.items.append((lineno, start, end, text))

    def apply(self):
        if not self.items:
            return None
        lines = list(self.src.lines)
        taken = {}
        for lineno, start, end, text in sorted(self.items, key=lambda item: (item[0], item[1]), reverse=True):
            # 重なる置き換え(入れ子の呼び出し)は、外側だけを当てて次の回に回す。
            if any(start < other_end and other_start < end for other_start, other_end in taken.get(lineno, [])):
                continue
            line = lines[lineno - 1]
            lines[lineno - 1] = line[:start] + text + line[end:]
            taken.setdefault(lineno, []).append((start, end))
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- L120 __repr__


def repr_problems(src, edits):
    """``__repr__`` で直書きしたクラス名を探し、直せるものを直す。"""
    found = []
    for cls in ast.walk(src.tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        for item in cls.body:
            if not (isinstance(item, FUNCTIONS) and item.name == "__repr__"):
                continue
            for node in ast.walk(item):
                if isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant):
                    head = node.values[0].value
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    head = node.value
                else:
                    continue
                match = re.match(rf"^(<?){re.escape(cls.name)}(?=[( ])", head)
                if not match:
                    continue
                found.append((node.lineno, "L120", f"{cls.name}.__repr__: クラス名は type(self).__name__ で書く"))
                span = _span(src, node) if isinstance(node, ast.JoinedStr) else None
                if span:
                    lineno, start, end = span
                    text = src.lines[lineno - 1][start:end]
                    fixed = re.sub(rf"^(f[\"'])({re.escape(match.group(1))}){re.escape(cls.name)}", r"\1\2{type(self).__name__}", text, count=1)
                    if fixed != text:
                        edits.replace(lineno, start, end, fixed)
                break
    return found


# ---------------------------------------------------------------- L121・L122 呼び出し


def _callee(call, index):
    """呼ぶ先の名前と、mlib の中の候補の署名(引数のずれつき)を返す。決められなければ (None, [])。"""
    func = call.func
    if isinstance(func, ast.Name):
        name, method = func.id, False
    elif isinstance(func, ast.Attribute):
        base = func.value
        if (isinstance(base, ast.Name) and base.id in SAFE_BASES) or (
            isinstance(base, ast.Call) and isinstance(base.func, ast.Name) and base.func.id == "super"
        ):
            name, method = func.attr, True
        elif isinstance(base, ast.Name) and base.id in index.modules and base.id not in ("cmds", "mel"):
            name, method = func.attr, False
        else:
            return None, []
    else:
        return None, []
    candidates = []
    for signature in index.signatures.get(name, []):
        is_method = bool(signature.positional) and signature.positional[0] in ("self", "cls")
        if is_method != method:
            continue
        candidates.append(signature)
    return name, candidates


def _positional_names(signature, method):
    names = list(signature.positional)
    return names[1:] if method and names and names[0] in ("self", "cls") else names


def call_problems(src, index, edits):
    """True・False の位置渡し(L121)と、キーワード引数の順(L122)を調べ、直せるものを直す。"""
    found = []
    if index is None:
        return found
    for call in ast.walk(src.tree):
        if not isinstance(call, ast.Call) or any(isinstance(arg, ast.Starred) for arg in call.args):
            continue
        name, candidates = _callee(call, index)
        if not candidates or any(signature.varargs for signature in candidates):
            continue
        method = isinstance(call.func, ast.Attribute)
        bools = [position for position, arg in enumerate(call.args) if isinstance(arg, ast.Constant) and isinstance(arg.value, bool)]
        if bools:
            labels = {}
            for position in range(len(call.args)):
                options = set()
                for signature in candidates:
                    names = _positional_names(signature, method)
                    options.add(names[position] if position < len(names) else None)
                labels[position] = options.pop() if len(options) == 1 else None
            flagged = [position for position in bools if labels[position] not in POSITIONAL_BOOLS]
            if flagged:
                # 位置で渡す引数の後ろに名前つきの引数は置けないので、最初の1つから後ろをすべて名前つきにする。
                tail = list(range(flagged[0], len(call.args)))
                if any(labels[position] is None for position in tail):
                    found.append((call.lineno, "L121", f"{name}(...) へ True・False を位置で渡している(引数名が決まらないので手で直す)"))
                else:
                    found.append((call.lineno, "L121", f"{name}(...) の True・False は {', '.join(labels[position] + '=' for position in flagged)} で渡す"))
                    spans = [_span(src, call.args[position]) for position in tail]
                    if all(spans):
                        for position, span in zip(tail, spans):
                            edits.replace(span[0], span[1], span[1], f"{labels[position]}=")
        named = [keyword for keyword in call.keywords if keyword.arg]
        if len(named) < 2 or any(keyword.arg is None for keyword in call.keywords[: call.keywords.index(named[-1])]):
            continue
        orders = {tuple(signature.names) for signature in candidates}
        wanted = None
        for order in orders:
            if not all(keyword.arg in order for keyword in named):
                wanted = None
                break
            current = sorted(named, key=lambda keyword, order=order: order.index(keyword.arg))
            if wanted is None:
                wanted = current
            elif [keyword.arg for keyword in wanted] != [keyword.arg for keyword in current]:
                wanted = None
                break
        if wanted is None or [keyword.arg for keyword in wanted] == [keyword.arg for keyword in named]:
            continue
        found.append((call.lineno, "L122", f"{name}(...) のキーワード引数を署名の順({', '.join(keyword.arg for keyword in wanted)})に並べる"))
        simple = all(isinstance(keyword.value, (ast.Name, ast.Constant, ast.Attribute)) for keyword in named)
        spans = [_span(src, keyword) for keyword in named]
        if simple and all(spans):
            texts = {keyword.arg: src.lines[span[0] - 1][span[1] : span[2]] for keyword, span in zip(named, spans)}
            for span, keyword in zip(spans, wanted):
                edits.replace(span[0], span[1], span[2], texts[keyword.arg])
    return found


# ---------------------------------------------------------------- L123 isinstance


def isinstance_problems(src, edits):
    """``isinstance`` の型の並びを調べ、決まった順へ直す。"""
    found = []
    for call in ast.walk(src.tree):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "isinstance" and len(call.args) == 2):
            continue
        types = call.args[1]
        if not isinstance(types, ast.Tuple) or not all(isinstance(item, (ast.Name, ast.Attribute)) for item in types.elts):
            continue
        names = [ast.unparse(item) for item in types.elts]
        order = sorted(range(len(names)), key=lambda position: (0, BUILTIN_ORDER.index(names[position])) if names[position] in BUILTIN_ORDER else (1, position))
        wanted = [names[position] for position in order]
        if wanted == names:
            continue
        found.append((call.lineno, "L123", f"isinstance の型は ({', '.join(wanted)}) の順に並べる"))
        span = _span(src, types)
        if span:
            edits.replace(span[0], span[1], span[2], "(" + ", ".join(wanted) + ")")
    return found


# ---------------------------------------------------------------- L124 入力の検査


NUMBER_CHECK = re.compile(r"isinstance\((\w+), bool\) or not isinstance\(\1, (\(int, float\)|numbers\.Real)\)")
BOOL_CHECK = re.compile(r"^not isinstance\((\w+), bool\)$")


def input_check_problems(src):
    """その場で書いた数値・bool の型の検査を探す(補助関数そのものは除く)。"""
    found = []
    helpers = {"_require_number", "_finite", "_finite_vector", "_require_bool"}
    for function in ast.walk(src.tree):
        if not isinstance(function, FUNCTIONS) or function.name in helpers:
            continue
        for node in ast.walk(function):
            if not isinstance(node, ast.If) or not any(isinstance(stmt, ast.Raise) for stmt in node.body):
                continue
            test = ast.unparse(node.test)
            if NUMBER_CHECK.search(test):
                found.append((node.lineno, "L124", f"{function.name}: 数値の型の検査は util._require_number か util._finite で書く"))
            elif BOOL_CHECK.match(test):
                found.append((node.lineno, "L124", f"{function.name}: bool の型の検査は decorator._require_bool で書く"))
    return found


# ---------------------------------------------------------------- L125・L126


def unused_problems(src, index):
    """使われていない非公開の関数・クラス・定数を探す。"""
    found = []
    if index is None or not getattr(index, "words", None):
        return found
    for stmt in src.tree.body:
        names = []
        if isinstance(stmt, (*FUNCTIONS, ast.ClassDef)):
            names = [stmt.name]
        elif isinstance(stmt, ast.Assign):
            names = [target.id for target in stmt.targets if isinstance(target, ast.Name)]
        found.extend(
            (stmt.lineno, "L125", f"使われていない非公開の名前: {name}")
            for name in names
            if name.startswith("_") and not name.startswith("__") and index.words.get(name, 0) <= 1
        )
    return found


def comment_problems(src):
    """残した ``TODO`` などのコメントを探す。"""
    return [
        (tok.start[0], "L126", f"コメントに {LEFTOVER_COMMENT.search(tok.string).group(1)} を残さない")
        for tok in src.tokens
        if tok.type == tokenize.COMMENT and LEFTOVER_COMMENT.search(tok.string)
    ]


# ---------------------------------------------------------------- L127 例外の文言の引数名


#: 例外の文言の中の ``名前=`` の形。日本語の直後にも書くので、前の文字は ASCII の英数字と ``.`` だけを除く。
MESSAGE_ARGUMENT = re.compile(r"(?<![A-Za-z0-9_.])([A-Za-z_][A-Za-z0-9_]*)=(?!=)")
#: 文言の中の呼び出しの例(``getName(short=True)``)。中の ``名前=`` はその呼ぶ先の引数なので、調べる前に除く。
MESSAGE_CALL = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*\([^()]*\)")
#: 公開の呼び出し元をたどる深さ(非公開の補助が何段か重なっていても、公開の入口まで届く数)。
CALLER_DEPTH = 6
#: 引数名の集まりで、``**kwargs`` を受けることを表す印(Mayaのフラグをそのまま受ける入口は、どの名前も案内できる)。
ANY_KEYWORD = "**"


def _is_public(name):
    """公開の名前か。

    ``__init__`` のような特殊メソッドは、利用者が呼ぶ入口として公開に数える。公開の名前は lowerCamelCase なので、
    ``core`` の ``create_node`` のような snake_case の名前は内部の補助に数える。
    """
    if name.startswith("__") and name.endswith("__"):
        return True
    return "_" not in name


def _call_name(call):
    """呼び出しの名前(``f(...)``・``x.f(...)`` の ``f``)。決まらなければNone。"""
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _own_nodes(function):
    """関数の本体のノード(入れ子の def・class の中は除く)。"""
    stack = list(function.body)
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (*FUNCTIONS, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(node))


def _signature_names(function):
    """def の引数名。``**kwargs`` を受けるときは :data:`ANY_KEYWORD` も入れる。"""
    arguments = function.args
    names = {arg.arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs}
    if arguments.kwarg is not None:
        names.add(ANY_KEYWORD)
    return names


def collect_callers(sources):
    """mlib 全体で、関数の名前からその名前を呼ぶ def の一覧を作る(L127 で公開の呼び出し元をたどるのに使う)。

    呼ぶ先は名前だけで決める(同じ名前のメソッドはどれも呼び出し元に数える)。

    Args:
        sources (Iterable[Source]): mlib のソース。

    Returns:
        dict[str, list[tuple[str, set[str]]]]: 呼ばれる名前 → (呼び出し元の名前, その引数名) の並び。
    """
    callers = {}
    for src in sources:
        for function in ast.walk(src.tree):
            if not isinstance(function, FUNCTIONS):
                continue
            entry = (function.name, _signature_names(function))
            called = {_call_name(node) for node in _own_nodes(function) if isinstance(node, ast.Call)}
            for name in called - {None, function.name}:
                callers.setdefault(name, []).append(entry)
    return callers


def _message_texts(function):
    """関数の中の raise の引数に書いた文字列(f-string の地の文と、文字列を入れたローカル変数の中身)。"""
    assigned = {}
    for node in _own_nodes(function):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            assigned.setdefault(node.targets[0].id, []).append(node.value)

    def texts(value, depth=0):
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            yield value.value
        elif isinstance(value, ast.JoinedStr):
            for part in value.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    yield part.value
                elif isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.Name) and depth < 2:
                    for other in assigned.get(part.value.id, []):
                        yield from texts(other, depth + 1)
        elif isinstance(value, ast.BinOp):
            yield from texts(value.left, depth)
            yield from texts(value.right, depth)

    for node in _own_nodes(function):
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            for arg in node.exc.args:
                for text in texts(arg):
                    yield node.lineno, text


def _caller_names(name, callers):
    """名前の関数を呼ぶ、公開の呼び出し元の引数名を集める(非公開の呼び出し元はさらに上へたどる)。"""
    found = set()
    seen = {name}
    current = [name]
    for _depth in range(CALLER_DEPTH):
        following = []
        for callee in current:
            for caller, arguments in callers.get(callee, []):
                if _is_public(caller):
                    found |= arguments
                elif caller not in seen:
                    seen.add(caller)
                    following.append(caller)
        if not following:
            break
        current = following
    return found


def message_argument_problems(src, index):
    """例外の文言が案内する ``名前=`` が、その関数の署名にも公開の呼び出し元の署名にも無いものを探す(検査だけ)。

    - 公開の関数・メソッドは、自身の署名だけと比べる。
    - 非公開の補助は、公開の呼び出し元の署名とも比べる。呼び出し元は名前で決め、非公開の呼び出し元はさらに上の
      公開の呼び出し元までたどる(:func:`collect_callers`)。
    - 同じ関数の同じ名前は1回だけ報告する。
    - 関数か公開の呼び出し元が ``**kwargs`` を受けるときは、Mayaのフラグを案内していることがあるので報告しない。
    - 文言の中の呼び出しの例(``getName(short=True)``)の引数は、ほかのメソッドの引数なので調べない。
    """
    found = []
    callers = getattr(index, "callers", None)
    if callers is None:
        callers = collect_callers([src])
    for function in ast.walk(src.tree):
        if not isinstance(function, FUNCTIONS):
            continue
        own = _signature_names(function)
        if ANY_KEYWORD in own:
            continue
        known = None
        reported = set()
        for lineno, text in _message_texts(function):
            for name in MESSAGE_ARGUMENT.findall(MESSAGE_CALL.sub("", text)):
                if name in own or name in reported:
                    continue
                if known is None:
                    # 公開の関数の文言は、その関数の引数を案内する。非公開の補助だけ、呼び出し元の引数も見る。
                    known = set() if _is_public(function.name) else _caller_names(function.name, callers)
                if name in known or ANY_KEYWORD in known:
                    continue
                reported.add(name)
                found.append((lineno, "L127", f"{function.name}: 例外の文言の {name}= は、この関数にも公開の呼び出し元にも無い引数名"))
    return found


# ---------------------------------------------------------------- 入口


def analyze(src, index=None):
    """1ファイルのコードの書き方を調べ、直せるものを直したテキストを作る。

    Args:
        src (Source): 対象のソース。
        index (PackageIndex | None): mlib 全体の名前(呼び出しと未使用の検査に使う)。

    Returns:
        tuple[list[tuple[int, str, str]], str | None]: (違反の並び, 直したテキスト。直すものが無ければNone)。
    """
    edits = _Edits(src)
    found = repr_problems(src, edits)
    found += call_problems(src, index, edits)
    found += isinstance_problems(src, edits)
    found += input_check_problems(src)
    found += unused_problems(src, index)
    found += comment_problems(src)
    found += message_argument_problems(src, index)
    return found, edits.apply()


def check(src, index=None):
    """1ファイルの違反を返す(書き換えない)。"""
    return analyze(src, index)[0]


def fix(src, index=None):
    """1ファイルを直したテキストを返す。直すものが無ければNone。"""
    return analyze(src, index)[1]
