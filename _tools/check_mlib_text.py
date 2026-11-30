"""docstring・コメントの文章の書き方と、モジュール直下の関数の並びを調べ、直せるものを直す(L100〜L110)。

``check_mlib_layout.py`` が読み込んで使う部品で、単独では実行しない
(``check_mlib_layout.py --check`` が検査し、``--format`` が直してから検査する)。

- L100 docstring の一重のバッククォート(RST では斜体になる。コードは二重で囲む)
- L101 docstring で、日本語と英数字・括弧の間に空白を入れない
- L102 コメントで、日本語と英数字・括弧の間に空白を入れない
- L103 日本語のコメントは句点で終える(検査だけ)
- L104 ``cmds`` の呼び出しは長いフラグ名で書く
- L105 クラスのあるファイルでは、非公開の関数を最初のクラスの前に置く
- L106 関数だけのファイルでは、公開の関数を先に、非公開の関数を後に置く
- L107 例外の文言の最後の値(``: {value}``)には ``!r`` を付けない
- L108 bool の値の説明は「Trueなら」「Falseなら」で書く(「Trueは」「Trueのとき」「Trueの場合」「Trueにすると」と、文の始めの「Trueで」を直す)
- L109 既定値は「既定は」で書く(「既定False」は直す。「省略時」「省略すると」「デフォルト」「既定で」は検査だけ。
  文章では「既定では」「省略したときは」「省略した側は」と書く)
- L110 文字列リテラルと式は ``+`` でつながず、f-string で書く(リテラルどうしの連結と、raw文字列を含む正規表現の組み立ては対象外。
  式にバックスラッシュ・複数行・両方の引用符があるものは検査だけ)

L101・L102 が見るのは、日本語の文字と英数字(``A-Z a-z 0-9 _``)の間の1つの空白と、日本語の文字と括弧の間の
1つの空白だけ。``` ``x`` ``` や ``:meth:`x``` の前後の空白は RST に要るので、そのままにする。
docstring の ``Examples:`` より後と ``>>>`` の行、``noqa`` などの指示を持つコメントは見ない。

L105・L106 は、移すと読み込みのときに壊れる関数(デコレーター・既定値・モジュール直下の文が先に使うもの)を
対象にしない。``__init__.py`` は初期化の順が仕様なので見ない。

ast と tokenize だけを使うため通常の Python で実行でき、mlib や Maya を import しない。
"""

import ast
import re
import tokenize

_JP = "぀-ヿ一-鿿"
JAPANESE = re.compile(f"[{_JP}]")
#: 日本語の文字と英数字の間の、1つだけの空白。
SPACE_AFTER_JAPANESE = re.compile(f"(?<=[{_JP}]) (?=[A-Za-z0-9_])")
SPACE_BEFORE_JAPANESE = re.compile(f"(?<=[A-Za-z0-9_])(?<!`_) (?=[{_JP}])")
#: 日本語の文字と括弧の間の、1つだけの空白。
SPACE_BEFORE_PAREN = re.compile(f"(?<=[{_JP}]) (?=\\()")
SPACE_AFTER_PAREN = re.compile(f"(?<=\\)) (?=[{_JP}])")
SPACES = (SPACE_AFTER_JAPANESE, SPACE_BEFORE_JAPANESE, SPACE_BEFORE_PAREN, SPACE_AFTER_PAREN)
#: ロール(``:meth:`x```)でもリンク(```x`_``)でもない、一重のバッククォートで囲んだ語。
SINGLE_BACKTICK = re.compile(r"(?<![`:\\\w])`(?!`)([^`\n]+?)`(?![`_\w])")
#: 中身を書き換えないコメントの目印(ツールが読む指示)。
DIRECTIVE_COMMENT = re.compile(r"noqa|type:|pragma|fmt:|byMlib-gap|pylint|pyright|ruff:")
#: コメントの終わりとして認める文字。
COMMENT_ENDINGS = ("。", ")", ":", "、", "…", "」")
#: Python の予約語と重なるため、短縮名でしか書けないフラグ(長い名前は break・global)。
KEYWORD_FLAGS = frozenset({"b", "g"})
#: 3文字以上の短縮名と、長い名前。2文字以下の名前は、この表に無くても短縮名として報告する。
SHORT_FLAGS = {"q": "query", "e": "edit", "amg": "assistMessage", "pos": "position"}

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
#: bool の値の説明で「なら」に揃える言い方(``name=True`` の形、「Trueのときだけ」「Trueの場合と同じ」などは対象外)。
BOOL_WORDING = re.compile(r"(?<![=\w`.])(True|False)(?:は(?![ずじ])|のとき(?![だもにの])は?|の場合(?![だもにとのや])は?|にすると|だと)")
#: 文の始めの「Trueで」「Falseで」(「Trueでも」「Trueでない」などは対象外)。
BOOL_WORDING_START = re.compile(r"(^\s*|[、。(]|\): )(True|False)で(?![もはきあすな、使])")
#: 「既定False」のように、「は」の無い既定値の書き方。
DEFAULT_BARE = re.compile(r"既定(?=True|False|None|-?\d)")
#: 既定値の説明に使わない言い方(引数の説明は「既定は」、文章は「既定では」「省略した…」で書く)。
DEFAULT_WORDING = re.compile(r"省略時|省略すると|デフォルト|既定で(?!は)")
#: 1つのトークンの文字列リテラル(接頭辞・引用符・中身)。
STRING_LITERAL = re.compile(r"""^([A-Za-z]*)("{1,3}|'{1,3})(.*)\2$""", re.DOTALL)


def docstring_lines(src):
    """docstring の行番号を返す(``Examples:`` より後と ``>>>`` の行を除く)。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[int]: 書き方を調べる行の番号(1始まり)。
    """
    result = []
    for node in ast.walk(src.tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, *FUNCTIONS)) or not node.body:
            continue
        first = node.body[0]
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)):
            continue
        for lineno in range(first.lineno, first.end_lineno + 1):
            stripped = src.lines[lineno - 1].strip()
            if stripped in ("Examples:", "Example:"):
                break
            if not stripped.startswith((">>>", "...")):
                result.append(lineno)
    return result


def comment_tokens(src):
    """書き方を調べるコメントのトークンを返す(日本語を含み、ツールへの指示でないもの)。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[tokenize.TokenInfo]: コメントのトークン。
    """
    return [tok for tok in src.tokens if tok.type == tokenize.COMMENT and JAPANESE.search(tok.string) and not DIRECTIVE_COMMENT.search(tok.string)]


def remove_spaces(text):
    """日本語と英数字・括弧の間の空白を取り除いた文字列を返す。

    Args:
        text (str): 1行の文字列。

    Returns:
        str: 空白を取り除いた文字列。
    """
    for pattern in SPACES:
        text = pattern.sub("", text)
    return text


def short_flags(src):
    """``cmds`` の呼び出しにある短縮名のフラグを返す。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[tuple[ast.keyword, str, str | None]]: (キーワード, コマンド名, 長い名前。分からなければNone)の並び。
    """
    result = []
    for node in ast.walk(src.tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if not (isinstance(node.func.value, ast.Name) and node.func.value.id == "cmds"):
            continue
        for keyword in node.keywords:
            name = keyword.arg
            if name is None or name in KEYWORD_FLAGS:
                continue
            if name in SHORT_FLAGS or len(name) <= 2:
                result.append((keyword, node.func.attr, SHORT_FLAGS.get(name)))
    return result


def _is_private(node):
    """モジュール直下の非公開の関数(先頭が ``_`` で、``__getattr__`` のような特殊な名前でないもの)かを返す。"""
    return isinstance(node, FUNCTIONS) and node.name.startswith("_") and not node.name.startswith("__")


def _names(node):
    """ノードの中で使っている名前を返す。"""
    return {inner.id for inner in ast.walk(node) if isinstance(inner, ast.Name)}


def _definition_time_names(node):
    """関数を定義するときに評価される式(デコレーター・既定値・注釈)が使う名前を返す。"""
    names = set()
    arguments = node.args
    parts = [*node.decorator_list, *arguments.defaults, *(d for d in arguments.kw_defaults if d is not None)]
    parts += [a.annotation for a in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs) if a.annotation is not None]
    if node.returns is not None:
        parts.append(node.returns)
    for part in parts:
        names |= _names(part)
    return names


def _import_time_names(stmt):
    """モジュールを読み込むときに、この文が使う名前を返す(関数は定義のときの式だけ)。"""
    if isinstance(stmt, FUNCTIONS):
        return _definition_time_names(stmt)
    return _names(stmt)


def _bound_names(stmt):
    """モジュール直下の文が作る名前を返す。"""
    if isinstance(stmt, (*FUNCTIONS, ast.ClassDef)):
        return {stmt.name}
    return {inner.id for inner in ast.walk(stmt) if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store)}


def function_moves(src):
    """モジュール直下の関数の移動の計画を返す。

    Args:
        src (Source): 対象のソース。

    Returns:
        tuple[str | None, list[int], int]: (規則のコード, 移す文の位置(``tree.body`` の番号), 移す先の位置)。
            移すものが無ければ ``(None, [], 0)``。L105 は移す先の文の前へ、L106 は移す先の文の後へ移す。
    """
    body = src.tree.body
    if src.path.name == "__init__.py":
        return None, [], 0
    classes = [i for i, stmt in enumerate(body) if isinstance(stmt, ast.ClassDef)]
    if classes:
        first = classes[0]
        moving = []
        for index in range(first + 1, len(body)):
            stmt = body[index]
            if not _is_private(stmt):
                continue
            # 前へ移すので、定義のときに使う名前が、移す先より後で作られるなら動かせない。
            later = set()
            for between in body[first:index]:
                later |= _bound_names(between)
            if not (_definition_time_names(stmt) & later):
                moving.append(index)
        return ("L105", moving, first) if moving else (None, [], 0)
    public = [i for i, stmt in enumerate(body) if isinstance(stmt, FUNCTIONS) and not _is_private(stmt)]
    if not public:
        return None, [], 0
    last = public[-1]
    moving = []
    for index in range(last):
        stmt = body[index]
        if not _is_private(stmt):
            continue
        # 後ろへ移すので、移す先までの文が読み込みのときに使うなら動かせない。
        used = set()
        for between in body[index + 1 : last + 1]:
            used |= _import_time_names(between)
        if stmt.name not in used:
            moving.append(index)
    return ("L106", moving, last) if moving else (None, [], 0)


def _column(line, offset):
    """ASTの桁(UTF-8のバイト数)を、文字数の桁へ直す。"""
    return len(line.encode("utf-8")[:offset].decode("utf-8", "ignore"))


def trailing_reprs(src):
    """例外の文言の最後の値に付いた ``!r`` を返す(L107)。

    ``raise X(f"...: {value!r}")`` のように、文言が「: 」と ``!r`` つきの値で終わるものだけを見る。
    文の途中の値は見ない。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[tuple[int, int | None]]: (行番号, ``!r`` の桁)の並び。自動で直せないものは桁がNone。
    """
    found = []
    for node in ast.walk(src.tree):
        if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args):
            continue
        message = node.exc.args[0]
        if not isinstance(message, ast.JoinedStr) or len(message.values) < 2:
            continue
        before, last = message.values[-2:]
        if not (isinstance(last, ast.FormattedValue) and last.conversion == ord("r") and last.format_spec is None):
            continue
        if not (isinstance(before, ast.Constant) and isinstance(before.value, str) and before.value.endswith(": ")):
            continue
        line = src.lines[message.end_lineno - 1]
        end = _column(line, message.end_col_offset)
        fixable = line[:end].endswith(('!r}"', "!r}'"))
        found.append((message.end_lineno, end - 4 if fixable else None))
    return found


def fix_bool_wording(line):
    """bool の値の説明を「Trueなら」「Falseなら」の言い方にした行を返す(L108)。

    Args:
        line (str): docstringの1行。

    Returns:
        str: 直した行。
    """
    return BOOL_WORDING_START.sub(r"\1\2なら", BOOL_WORDING.sub(r"\1なら", line))


def fix_default_wording(line):
    """既定値の説明を「既定は」の言い方にした行を返す(L109。機械で直せる形だけ)。

    Args:
        line (str): docstringの1行。

    Returns:
        str: 直した行。
    """
    return DEFAULT_BARE.sub("既定は", line)


def _segment(src, node):
    """ノードのソースの文字列を返す。複数行にまたがるものはNone。"""
    if node.lineno != node.end_lineno:
        return None
    line = src.lines[node.lineno - 1]
    return line[_column(line, node.col_offset) : _column(line, node.end_col_offset)]


def _is_literal(node):
    return isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str))


def _parts(node):
    """``+`` でつないだ式を、左から順の部品に分ける(文字列の連結と分かる所だけを分ける)。"""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _parts(node.left)
        if _is_literal(node.right) or any(_is_literal(part) for part in left):
            return [*left, node.right]
    return [node]


def _render(src, parts):
    """部品を1つのf-stringにした文字列を返す。

    Returns:
        str | None: f-string。対象外(正規表現などのraw文字列を含む)なら ``""``、自動で直せなければNone。
    """
    pieces = []
    fixable = True
    for part in parts:
        text = _segment(src, part)
        if _is_literal(part):
            match = STRING_LITERAL.match(text or "")
            if match and set(match.group(1).lower()) & set("rb"):
                return ""
            if not match or len(match.group(2)) != 1 or (match.group(2) == "'" and ('"' in match.group(3) or "\\'" in match.group(3))):
                fixable = False
                continue
            body = match.group(3)
            pieces.append(body if "f" in match.group(1).lower() else body.replace("{", "{{").replace("}", "}}"))
            continue
        if isinstance(part, ast.Call) and isinstance(part.func, ast.Name) and part.func.id == "str" and len(part.args) == 1 and not part.keywords:
            # f-stringは値を文字列にするので、str() は要らない。
            text = _segment(src, part.args[0])
            part = part.args[0]
        if text is None or "\\" in text or "#" in text or isinstance(part, (ast.Lambda, ast.Dict, ast.Set, ast.DictComp, ast.SetComp)):
            fixable = False
            continue
        if '"' in text:
            # Python 3.7では、f-stringの式に外側と同じ引用符を書けない。
            if "'" in text:
                fixable = False
                continue
            text = text.replace('"', "'")
        pieces.append("{" + text + "}")
    return 'f"' + "".join(pieces) + '"' if fixable else None


def concatenations(src):
    """文字列リテラルと式を ``+`` でつないだ式を返す(L110)。

    リテラルどうしの連結、raw文字列(正規表現の組み立て)を含むもの、f-stringの中の式は対象外。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[tuple[ast.BinOp, str | None]]: (式, 置き換えるf-string)の並び。自動で直せないものはNone。
    """
    parents = {}
    inside = set()
    for node in ast.walk(src.tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
            if isinstance(node, ast.JoinedStr) or node in inside:
                inside.add(child)
    found = []
    for node in ast.walk(src.tree):
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add)) or node in inside:
            continue
        parts = _parts(node)
        if not any(_is_literal(part) for part in parts) or all(_is_literal(part) for part in parts):
            continue
        parent = parents.get(node)
        if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Add) and parent.left is node:
            continue
        rendered = _render(src, parts)
        if rendered != "":
            found.append((node, rendered))
    return found


def fix_concatenations(src):
    """文字列リテラルと式の ``+`` での連結を、f-stringへ書き換えたテキストを返す(L110)。

    入れ子になった連結は内側から直すので、1回で直らないものは呼び出し側がもう一度呼ぶ。

    Args:
        src (Source): 対象のソース。

    Returns:
        str | None: 直した後のテキスト。直すものが無ければNone。
    """
    found = [(node, text) for node, text in concatenations(src) if text is not None and node.lineno == node.end_lineno]
    spans = [(node.lineno, node.col_offset, node.end_col_offset) for node, _text in found]
    lines = list(src.lines)
    changed = False
    for node, text in sorted(found, key=lambda item: (item[0].lineno, item[0].col_offset), reverse=True):
        # 中に別の連結を含むものは、内側を直した次の回に直す。
        if any(
            line == node.lineno and node.col_offset <= start and end <= node.end_col_offset and (start, end) != (node.col_offset, node.end_col_offset)
            for line, start, end in spans
        ):
            continue
        line = lines[node.lineno - 1]
        original = src.lines[node.lineno - 1]
        start, end = _column(original, node.col_offset), _column(original, node.end_col_offset)
        if line[start:end] != original[start:end]:
            continue
        lines[node.lineno - 1] = line[:start] + text + line[end:]
        changed = True
    return "\n".join(lines) + "\n" if changed else None


def check(src):
    """1ファイルの文章の書き方と関数の並びを調べる。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[tuple[int, str, str]]: (行番号, コード, 説明)の並び。
    """
    found = []
    for lineno in docstring_lines(src):
        line = src.lines[lineno - 1]
        if SINGLE_BACKTICK.search(line):
            found.append((lineno, "L100", "docstring のコードは二重のバッククォートで囲む(一重は RST では斜体になる)"))
        if remove_spaces(line) != line:
            found.append((lineno, "L101", "docstring で、日本語と英数字・括弧の間に空白を入れない"))
        if fix_bool_wording(line) != line:
            found.append((lineno, "L108", "bool の値の説明は「Trueなら」「Falseなら」で書く"))
        if fix_default_wording(line) != line or DEFAULT_WORDING.search(line):
            found.append((lineno, "L109", "既定値は「既定は」(文章では「既定では」「省略した…」)で書く"))
    for lineno, _fix in trailing_reprs(src):
        found.append((lineno, "L107", "例外の文言の最後の値には !r を付けない"))
    for node, _text in concatenations(src):
        found.append((node.lineno, "L110", "文字列リテラルと式は + でつながず、f-string で書く"))
    comments = comment_tokens(src)
    own_lines = {tok.start[0] for tok in src.tokens if tok.type == tokenize.COMMENT and tok.line[: tok.start[1]].strip() == ""}
    for tok in comments:
        if remove_spaces(tok.string) != tok.string:
            found.append((tok.start[0], "L102", "コメントで、日本語と英数字・括弧の間に空白を入れない"))
        continued = tok.start[0] in own_lines and tok.start[0] + 1 in own_lines
        if not continued and not tok.string.rstrip().endswith(COMMENT_ENDINGS):
            found.append((tok.start[0], "L103", "日本語のコメントは句点で終える"))
    for keyword, command, long_name in short_flags(src):
        hint = f"{long_name}=" if long_name else "長い名前"
        found.append((keyword.value.lineno, "L104", f"cmds.{command} のフラグ {keyword.arg}= は {hint} で書く"))
    code, moving, _target = function_moves(src)
    for index in moving:
        stmt = src.tree.body[index]
        message = "非公開の関数は、最初のクラスの前に置く" if code == "L105" else "関数だけのファイルでは、非公開の関数を公開の関数の後に置く"
        found.append((stmt.lineno, code, f"{message}: {stmt.name}"))
    return found


def fix_lines(src):
    """文章の書き方(L100〜L102)と短縮名のフラグ(L104。長い名前が分かるもの)を直した行を返す。

    Args:
        src (Source): 対象のソース。

    Returns:
        list[str]: 直した後の行。変わらなければ ``src.lines`` と同じ内容。
    """
    lines = list(src.lines)
    for lineno in docstring_lines(src):
        lines[lineno - 1] = fix_default_wording(fix_bool_wording(remove_spaces(SINGLE_BACKTICK.sub(r"``\1``", lines[lineno - 1]))))
    for lineno, column in trailing_reprs(src):
        if column is not None:
            lines[lineno - 1] = lines[lineno - 1][:column] + lines[lineno - 1][column + 2 :]
    for tok in comment_tokens(src):
        line = lines[tok.start[0] - 1]
        start = len(line) - len(tok.string) if line.endswith(tok.string) else tok.start[1]
        lines[tok.start[0] - 1] = line[:start] + remove_spaces(line[start:])
    for keyword, _command, long_name in short_flags(src):
        if long_name is None:
            continue
        # キーワードの名前は、値の式の直前の「名前=」にある。
        lineno = keyword.value.lineno
        line = lines[lineno - 1]
        column = keyword.value.col_offset
        head = line[:column]
        match = re.search(r"\b" + re.escape(keyword.arg) + r"\s*=\s*$", head)
        if match:
            lines[lineno - 1] = head[: match.start()] + long_name + "=" + line[column:]
    return lines


def fix_function_order(src):
    """モジュール直下の関数を、L105・L106 の並びへ移したテキストを返す。

    空行の数は ruff format が直す前提で、移した関数の前後に空行を2つ置く。

    Args:
        src (Source): 対象のソース。

    Returns:
        str | None: 直した後のテキスト。移すものが無ければNone。
    """
    code, moving, target = function_moves(src)
    if not moving:
        return None
    body = src.tree.body
    starts = []
    for stmt in body:
        first = min([stmt.lineno, *(d.lineno for d in getattr(stmt, "decorator_list", ()))])
        starts.append(src.leading_comment_top(first, 0))
    ends = [*(start - 1 for start in starts[1:]), len(src.lines)]
    # 各文は、次の文の手前までの空行を含めて1かたまりにする(動かさない所の空行を変えないため)。
    segments = [src.lines[start - 1 : end] for start, end in zip(starts, ends)]
    order = [index for index in range(len(body)) if index not in moving]
    position = order.index(target) + (0 if code == "L105" else 1)
    order[position:position] = moving
    lines = list(src.lines[: starts[0] - 1])
    for place, index in enumerate(order):
        segment = list(segments[index])
        following = order[place + 1] if place + 1 < len(order) else None
        if index in moving or following in moving or following is None:
            while segment and segment[-1].strip() == "":
                segment.pop()
            if following is not None:
                segment += ["", ""]
        lines += segment
    return "\n".join(lines) + "\n"
