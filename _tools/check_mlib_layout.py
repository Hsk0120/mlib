"""mlib・mlib_* のうち、ruff が見ない並び・入力検証・列挙を検査する。

空白・空行・改行位置・引用符・import の並び・未使用名・Maya の import 形式・文字コード・
pathlib への置換は ruff(``ruff.toml``・``_tools/format_mlib.bat``)が担当する。
このツールは次だけを見る。

- 定数・``__all__``・``if TYPE_CHECKING:`` の位置(L004〜L006)
- クラス内メンバーの並びと、対になる操作の隣接(L020〜L023)
- 公開入口の入力assert(L040)と、単純な列挙の確認候補(L041)
- 内部名と function set の取得・関数内importの理由コメント(L050〜L052)
- 関数・メソッド・クラスの名前の形、モジュール直下の名前の形、mlib内部のimportの別名(L053〜L055)
- クラスの親は1つ(L056)
- 例外の文言とUndoチャンク名・fastの受け取り(L060〜L064)
- docstringの見出し・Raisesの並び・固定文・用語・定数の説明、Args:と引数名の一致、残ったTODO(L070〜L077)
- Python 3.7(Maya 2022)で動く書き方と、propertyのgetter(L080・L081)
- docstring・コメントの文章の書き方、cmdsの長いフラグ名、例外の文言の最後の値・boolと既定値の説明の言い方・文字列の連結、モジュール直下の関数の並び(L100〜L110。``check_mlib_text.py``)
- 上書きと同じ名前のメソッド(L090・L094〜L096。mlib全体を対象にしたときだけ): 上書きは基底と同じ引数
  (キーワード専用で既定値つきの引数を足すだけは許す)、親子でないクラスの同じ名前の公開メソッドは同じ引数名、
  同じ名前の引数は同じ種類の型(L095は情報)、もう違いが無いのに残っている許可(L096)。意図して違うものは
  ``OVERRIDE_ALLOWED``・``SIBLING_ALLOWED``・``ARGUMENT_ALLOWED`` に理由を書く

ast と tokenize だけを使うため通常の Python で実行でき、mlib や Maya を import しない。

--check     規則違反を一覧表示する(違反があれば終了コード1)。
--fix       クラス内メンバーの並び替えを書き込む(並べ替えた後の空行は ruff format が直す)。
--format    文章の書き方とモジュール直下の関数の並び(L100〜L102・L104〜L110。L109は一部)を直してから、--check と同じ検査をする。
--snapshot  各ファイルの関数本文・import束縛・モジュール文・コメントを JSON に保存する。
--compare   保存した JSON と現在のソースを比較し、差分があれば一覧表示して終了コード1。
--outline   クラスのメンバー構成(分類・行範囲)を表示する。
--fix-asserts TYPE  指定行の入力assertをTypeErrorまたはValueErrorへ変換する。
                   対象ファイル1つと --line 行番号を必ず指定する。
--template-docstrings  docstringが無いdefへ、署名と本文から組み立てたGoogle形式のテンプレートを
                   挿入する(対象ファイル1つを指定する)。書けない説明は TODO で残し、埋め忘れは
                   L077(情報)に出る。既存のdocstringは書き換えない。
"""

import argparse
import ast
import collections
import copy
import hashlib
import io
import json
import re
import sys
import tokenize
from pathlib import Path

import check_mlib_text as text_rules

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
ROOT = PACKAGE_ROOT.parent
DEFAULT_TARGETS = (PACKAGE_ROOT.name,)
EXCLUDED_DIRS = {"__tests__", "tests", "docs", "_docs", "_tools", "__pycache__", ".logs"}
MAYA_PACKAGES = {"maya", "maya.api"}
MAYA_SUBMODULES = {"cmds", "mel", "utils", "standalone", "OpenMaya", "OpenMayaAnim", "OpenMayaUI", "OpenMayaRender"}
CONSTANT_NAME = re.compile(r"^_?[A-Z][A-Z0-9_]*$")
# 例外の文言の言語を見分ける。英語の文は「英単語が空白や区切りを挟んで2つ以上続く」で判定する。
JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
ENGLISH_PROSE = re.compile(r"[A-Za-z]{2,}[ ,:;]+[A-Za-z]{2,}")
#: 空白や行頭で区切られた英単語(3文字以上)。``f"{count} skipped ({names})"`` のように、英単語が1つだけの文を見つける。
#: 日本語の文の中の識別子(``fastはboolで``)は空白で区切らないので当たらない。
ENGLISH_WORD = re.compile(r"(?:^|\s)[A-Za-z]{3,}(?=[\s(:;,]|$)")
#: ログの関数名(``logger.warning(...)`` など)。
LOGGER_METHODS = frozenset(("debug", "info", "warning", "error", "exception", "critical"))
PUBLIC_CONSTANT_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
#: 使わない内部名の接頭辞と、代わりに使う名前。
BANNED_INTERNAL_PREFIXES = {
    "_as_": "変換・解決は _resolve_<対象>",
    "_coerce_": "変換・解決は _resolve_<対象>",
    "_validate_": "例外を送出する検証は _require_<条件>、値を返すなら _validated_*",
    "_check_": "例外を送出する検証は _require_<条件>、boolを返すなら _is_*/_has_*",
    "_fast_": "書込みの分岐は _<method>_fast / _<method>_cmds",
}
#: 使わない内部名の末尾(「直接更新」を表す _direct。「直接の子」のような普通の語は対象外)。
BANNED_INTERNAL_SUFFIXES = {"_direct": "書込みの分岐は _<method>_fast / _<method>_cmds"}
#: 既存の登録プロトコル名。接頭辞の規則より優先して維持する。
KEPT_INTERNAL_NAMES = frozenset({"_validate_inputs"})
#: 公開の関数・メソッド・プロパティ、クラス、内部(先頭が _)の関数・メソッドの名前の形。
PUBLIC_FUNCTION_NAME = re.compile(r"^[a-z][a-zA-Z0-9]*$")
CLASS_NAME = re.compile(r"^_?[A-Z][a-zA-Z0-9]*$")
INTERNAL_FUNCTION_NAME = re.compile(r"^_[a-z0-9][a-z0-9_]*$")
#: 公開の名前を持たないモジュールの置き場所(mlib の直下からの最初のフォルダー名)。
INTERNAL_PACKAGES = frozenset({"core"})
#: 呼ぶと中身を書き換える list・dict・set のメソッド。
MUTATING_METHODS = frozenset({"append", "extend", "insert", "remove", "pop", "popitem", "clear", "update", "setdefault", "add", "discard", "sort", "reverse"})
#: 専用の取得メソッドがある function set(om2のクラス名 → 取得メソッド名)。
FUNCTION_SET_KINDS = {"MFnDependencyNode": "_dependency_fn", "MFnMesh": "_geometry_fn", "MFnNurbsCurve": "_geometry_fn", "MFnNurbsSurface": "_geometry_fn"}
FUNCTION_SET_GETTER = re.compile(r"^_\w*_fn$")
#: Undoチャンク名(mlib + クラス名 + メソッド名のPascalCase)。
UNDO_CHUNK_NAME = re.compile(r"^mlib[A-Z][A-Za-z0-9]*$")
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
#: 書き方が決まっている引数の説明。テンプレートではそのまま完成させる。
FIXED_ARGUMENT_TEXTS = {"fast": FIXED_FAST_TEXT, "ws": "ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。"}
#: 短縮名と元の名前。docstringでは元の名前の直後へ置く(署名ではキーワード専用のため後ろに来る)。
ARGUMENT_ALIASES = {"ws": "worldSpace"}
#: テンプレートの1行目。コロンを書かない(propertyのdocstringは1行目を型として読まれるため)。
TEMPLATE_SUMMARY = "TODO 概要を書く。"
#: テンプレートの埋め忘れを探す印。
TEMPLATE_MARK = "TODO"
#: docstringで使わない用語と、代わりに使う言葉。
BANNED_TERMS = {
    "インデックス": "「番号」を使う",
    "添字": "「番号」を使う",
    "配列": "list・doubleArray等のデータ型名か「マルチアトリビュート」を使う",
    "複合アトリビュート": "「コンパウンドアトリビュート」を使う",
}
#: 対応する最も古いPython(Maya 2022)。
PYTHON_FLOOR = (3, 7)
#: Python 3.8以降の自己文書化f-string。
SELF_DOCUMENTING_FSTRING = re.compile(r"""f(['"])[^'"]*=\}""")
#: Python 3.9以降の、組込み型そのものへ添字を付ける注釈。
BUILTIN_GENERICS = {"list", "dict", "set", "tuple", "frozenset", "type"}
#: propertyのgetterで呼ばない om2 のシーン照会。
OM2_SCENE_CALLS = {"MGlobal", "MSelectionList", "MDagPath", "MNamespace"}
ATTRIBUTE, INIT, SPECIAL, CLASS_PUBLIC, PROPERTY, PUBLIC, PRIVATE = range(7)
CATEGORY_LABELS = ("attribute", "init", "special", "classmethod", "property", "public", "private")
INIT_ORDER = {"__new__": 0, "__init__": 1, "__post_init__": 2}
OPERATORS = {"add", "sub", "mul", "matmul", "truediv", "floordiv", "mod", "divmod", "pow", "lshift", "rshift", "and", "xor", "or"}
DUNDER_FOLLOWERS = {
    "__ne__": (("__eq__",), 1),
    "__hash__": (("__eq__",), 2),
    "__str__": (("__repr__",), 1),
    "__setitem__": (("__getitem__",), 1),
    "__delitem__": (("__getitem__",), 2),
    "__deepcopy__": (("__copy__",), 1),
    "__exit__": (("__enter__",), 1),
    "__reduce_ex__": (("__reduce__",), 1),
}
PREFIX_PAIRS = (("disconnect", "connect"), ("unlock", "lock"), ("hide", "show"), ("remove", "add"))
INFORMATIONAL = {"L023", "L041", "L077", "L095"}
#: 上書きで引数を変えてよいもの(L090)。キーは ``"クラス.メソッド"``、値は理由。
#: 基底の引数をすべて同じ形で持ち、キーワード専用で既定値つきの引数を足すだけの上書きは、表に書かなくてよい。
OVERRIDE_ALLOWED = {}
#: 親子でないクラスで、同じ名前の公開メソッドの引数名が違ってよいもの(L094)。キーはメソッド名、値は ``{クラス名: 理由}``。
#: 表に無いクラスどうしは、引数名の集まりが同じでなければならない。``"*"`` はその名前のメソッドすべて(名前だけが共通のもの)。
SIBLING_ALLOWED = {
    "addMembers": {"ObjectSet": "forceElement は sets -forceElement(セットだけの指定)"},
    "capture": {"*": "クラスメソッドの作り方。何から作るかはクラスごと"},
    "delete": {
        "Keyframe": "キーの削除。keepCurve は空になったカーブを残すか(キーだけの指定)",
        "Keyframes": "キーの削除。keepCurve は空になったカーブを残すか(キーだけの指定)",
        "Namespace": "名前空間の削除。中身の扱い(deleteContents・destination)は名前空間だけの指定",
        "Plug": "アトリビュートの削除。unlock はロックを外して消す(アトリビュートだけの指定)",
    },
    "eulerFilter": {"Transform": "indirect はつながったカーブまでたどる(Transform だけの指定)"},
    "evaluate": {"AnimCurve": "カーブの値(MFnAnimCurve.evaluate)。Plug は DG の評価の要求で、入力の値を取らない"},
    "getArea": {"Face": "uv=True で UV 空間の面積を求める(UV を持つ面だけの指定)"},
    "getAtParam": {"NurbsSurface": "U・V の2つのパラメーターと、向きを決める軸を持つ"},
    "getCenter": {"Vector": "点の並びの中心を求める(コンポーネントの中心とは対象が違う)"},
    "getChildren": {
        "CompoundPlug": "コンパウンドアトリビュートの子は並びが決まっていて、絞り込みが無い",
        "Namespace": "子の名前空間。allDescendents だけが DAG と同じ意味で、ほかの絞り込みは無い",
        "Reference": "子のリファレンス(入れ子のファイル)。絞り込みが無い",
    },
    "getClosestPoint": {"Mesh": "what で法線・UV も取れ、uvSet を選べる(メッシュだけ。2026-11-23の共通化)"},
    "getColor": {"DagNode": "ノードの描画色・アウトライナーの色。頂点カラー(colorSet)とは別の物"},
    "getConnections": {"Plug": "checkChildren・checkElements・input・output は Plug 自身の接続だけの指定(2026-11-23)"},
    "getCurrent": {"Time": "時刻の数値の単位(timeUnit)を選ぶ"},
    "getEdges": {"Mesh": "メッシュ全体から番号で選んで取る。コンポーネントは隣の要素を取るので番号が無い"},
    "getFaces": {"Mesh": "メッシュ全体から番号で選んで取る。コンポーネントは隣の要素を取るので番号が無い"},
    "getKeyframes": {"Selection": "選んでいるキーを取る(番号・時刻の指定は無い)"},
    "getLength": {"NurbsCurve": "途中までの長さ(param)・精度(tolerance)を持つ(距離の単位は Edge と同じ distanceUnit)"},
    "getMatrix": {"DagPose": "メンバーを指定して、保存した値を取る(対象が違う)"},
    "getMembers": {"ObjectSet": "sets の問い合わせの絞り込み(セットだけの指定)"},
    "getName": {"Node": "short は DAG パスを含まない名前で、ノードだけの指定"},
    "getNames": {"Components": "compact は番号をまとめた名前(コンポーネントだけの指定)", "Nodes": "short はノードだけの指定(Node.getName と同じ)"},
    "getNode": {"Namespace": "名前空間の中の名前からノードを取る(Plug は持ち主のノードを返す)"},
    "getNodes": {"Reference": "リファレンスが読み込んだノード。reference コマンドに絞り込みが無い", "Selection": "選択の中のノード。子の名前空間は無い"},
    "getNormal": {
        "Vertex": "angleWeighted は頂点の法線の計算方法(頂点だけの指定)",
        "VertexFace": "lockedOnly は面頂点の法線のロックを調べる(面頂点だけの指定)",
    },
    "getParent": {
        "Namespace": "名前空間の親。DAG のインスタンス・間接の親・段数は無い",
        "Plug": "アトリビュートの親。includeMulti はマルチアトリビュートの全体を親に含めるか",
    },
    "getPlugs": {"Selection": "チャンネルボックスで選んでいるアトリビュートを取る(絞り込みは無い)"},
    "getPosition": {"UV": "UV は2次元の座標で、ワールド空間が無い", "UVs": "UV は2次元の座標で、ワールド空間が無い"},
    "getRange": {"Time": "再生範囲(アニメーションの範囲・選んだ範囲)。Plug の値の範囲とは別の物"},
    "getSkinClusters": {"DagPose": "このポーズを使う skinCluster(DAG ノードの形状・インフルエンスとは別の物)"},
    "getTangent": {"VertexFace": "面頂点の接線・従法線(キーの接線とは別の物)"},
    "getType": {"Node": "inherited はノード型の継承の並び(アトリビュートの型に継承は無い)"},
    "getUVData": {"NurbsSurface": "NURBS サーフェスは UV セットを1つしか持たない"},
    "getUVs": {"Mesh": "メッシュ全体から番号で選んで取る。コンポーネントは隣の要素を取るので番号が無い"},
    "getVersion": {"PluginPackage": "loaded で読み込んだ版か入っている版かを選ぶ。text は無い"},
    "getVertexFaces": {"Mesh": "メッシュ全体から番号で選んで取る。コンポーネントは隣の要素を取るので番号が無い"},
    "getVertices": {"Mesh": "メッシュ全体から番号で選んで取る。コンポーネントは隣の要素を取るので番号が無い"},
    "getWeights": {"SkinCluster": "頂点ごとのスキンウェイト(形状・頂点・インフルエンスで絞る)。コンストレイントのウェイトとは別の物"},
    "isValid": {"Plug": "elements はマルチアトリビュートの要素があるかまで確かめる(アトリビュートだけの指定)"},
    "mirror": {
        "EulerRotate": "回転は位置を持たないので pivot が無い",
        "Joint": "ジョイントの複製によるミラー(mirrorJoint)。面・振る舞い・名前の置き換えを持つ",
        "Quaternion": "回転は位置を持たないので pivot が無い",
        "_ControlPointShape": "形状の点をミラーする(点の番号・空間・fast・check を持つ)",
    },
    "moveKey": {"Plug": "Plug 自身が対象なので、アトリビュートを選ぶ attributes が無い"},
    "removeKey": {"Plug": "Plug 自身が対象なので、アトリビュートを選ぶ attributes が無い"},
    "removeKnot": {"NurbsSurface": "方向(U・V)を選び、all でその方向の線をすべて外す"},
    "removeMembers": {
        "Container": "force は container -removeNode -force(すべての container から外す。container だけの指定)",
        "DagContainer": "force は container -removeNode -force(すべての container から外す。container だけの指定)",
    },
    "removeTarget": {"BlendShape": "ターゲットの番号と中間の値を選ぶ(コンストレイントのターゲットとは別の物)"},
    "rename": {"Namespace": "名前空間の名前の変更。シェイプ・fast は無い"},
    "reorder": {"*": "名前だけが共通(DAG の並びの変更と、回転順序の変更)"},
    "replace": {"*": "名前だけが共通(登録表の置き換えと、版の値の置き換え)"},
    "reset": {"DagPose": "メンバーを保存した姿勢へ戻す(Plug は既定値へ戻す)"},
    "round": {"EulerRotate": "角度を丸める単位(unit)を選ぶ"},
    "select": {
        "Keyframe": "キーの選択(selectKey)。add は今の選択に加える",
        "Keyframes": "キーの選択(selectKey)。add は今の選択に加える",
        "Selection": "保存した選択を戻す。missing は無くなった対象の扱い",
    },
    "setColor": {"DagNode": "ノードの描画色・アウトライナーの色。頂点カラー(colorSet)とは別の物"},
    "setCurrent": {"Time": "時刻を設定する(値・単位・表示の更新を持つ)"},
    "setKey": {
        "DrivenKey": "ドライバーと駆動先の値の組にキーを打つ(アトリビュートへ打つ setKey とは対象が違う)",
        "Plug": "Plug 自身が対象なので、アトリビュートを選ぶ attributes が無い",
    },
    "setKeyTangent": {"Plug": "Plug 自身が対象なので、アトリビュートを選ぶ attributes が無い"},
    "setKnots": {"NurbsSurface": "U・V の2方向のノットを持つ"},
    "setLocked": {"Plug": "leaves はコンパウンドアトリビュートの末端の子まで掛ける(アトリビュートだけの指定)"},
    "setParent": {"Namespace": "名前空間の親の変更。DAG の相対・インスタンス・fast は無い"},
    "setPosition": {"UV": "UV は2次元の座標で、ワールド空間が無い", "UVs": "UV は2次元の座標で、ワールド空間が無い"},
    "setRange": {"Time": "再生範囲(アニメーションの範囲)。Plug の値の範囲とは別の物"},
    "setUVData": {"NurbsSurface": "NURBS サーフェスは UV セットを1つしか持たない"},
}
#: 同じ名前の引数で型の種類が違ってよいもの(L095)。キーは引数名、値は ``{"クラス.メソッド": 理由}``(``"クラス.*"`` はそのクラスのすべて)。
ARGUMENT_ALLOWED = {
    "input": {"AnimCurve.*": "カーブの入力の位置(時刻・ドライバーの値)。位置引数で渡すのが普通"},
    "relative": {"DagNode.reorder": "cmds.reorder -relative のフラグ名(動かす数)"},
}
#: 上書きを比べる dunder(公開メソッドのほかに)。
COMPARED_DUNDERS = frozenset(("__init__", "__getattr__", "__getitem__", "__contains__", "__iter__", "__len__", "__call__"))
#: 複数形のクラスの目印になる基底。``item_class``・``component_class`` を持つクラスも複数形とみなす。
#: 複数形と単数は、同じ名前のメソッドの引数名を比べない(複数形は ``each`` などを足すため)。
COLLECTION_BASES = frozenset(("_ListMethods", "Components", "Keyframes"))
#: docstringの型の名前を、L095で比べる大まかな種類へ直す表。ここに無い名前はクラス(``"object"``)として扱う。
TYPE_CATEGORIES = {
    "bool": "bool",
    "int": "number",
    "float": "number",
    "str": "str",
    "list": "sequence",
    "tuple": "sequence",
    "set": "sequence",
    "frozenset": "sequence",
    "Sequence": "sequence",
    "Iterable": "sequence",
    "Collection": "sequence",
    "dict": "mapping",
    "Mapping": "mapping",
    "Callable": "callable",
}
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
IMPORTS = (ast.Import, ast.ImportFrom)
FSTRING_START = getattr(tokenize, "FSTRING_START", -1)
FSTRING_END = getattr(tokenize, "FSTRING_END", -2)


class Unsupported(Exception):
    """自動整形の対象外にするクラス構成。"""


class Violation:
    """検出した規則違反(またはスキップの通知)。"""

    def __init__(self, path, line, code, message):
        self.path = path
        self.line = line
        self.code = code
        self.message = message

    def __str__(self):
        return f"{relative(self.path)}:{self.line}: {self.code} {self.message}"


class Source:
    """1ファイル分のテキスト・AST・トークン情報。"""

    def __init__(self, path, text):
        self.path = path
        self.lines = text.split("\n")
        if self.lines and self.lines[-1] == "":
            self.lines.pop()
        self.tree = ast.parse(text, filename=str(path))
        self.string_lines = set()
        self.comment_lines = {}
        self.tokens = []
        fstring_starts = []
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            self.tokens.append(tok)
            if tok.type == tokenize.STRING:
                self.string_lines.update(range(tok.start[0] + 1, tok.end[0] + 1))
            elif tok.type == FSTRING_START:
                fstring_starts.append(tok.start[0])
            elif tok.type == FSTRING_END and fstring_starts:
                self.string_lines.update(range(fstring_starts.pop() + 1, tok.end[0] + 1))
            elif tok.type == tokenize.COMMENT and tok.line[: tok.start[1]].strip() == "":
                self.comment_lines[tok.start[0]] = tok.start[1]

    def is_blank(self, lineno):
        return lineno not in self.string_lines and self.lines[lineno - 1].strip() == ""

    def is_comment(self, lineno):
        return lineno in self.comment_lines

    def blank_count(self, line_numbers):
        return sum(1 for n in line_numbers if self.is_blank(n))

    def leading_comment_top(self, start, indent):
        """start 行の直上に空行を挟まず続く、indent 以下の字下げのコメント行の先頭行番号。"""
        line = start
        while line > 1 and self.is_comment(line - 1) and self.comment_lines[line - 1] <= indent:
            line -= 1
        return line

    def header_end(self, node):
        """def/class ヘッダーを閉じるコロンがある行番号を返す。"""
        depth = 0
        for tok in self.tokens:
            if tok.start[0] < node.lineno or (tok.start[0] == node.lineno and tok.start[1] < node.col_offset):
                continue
            if tok.type != tokenize.OP:
                continue
            if tok.string in "([{":
                depth += 1
            elif tok.string in ")]}":
                depth -= 1
            elif tok.string == ":" and depth == 0:
                return tok.start[0]
        return node.lineno


def relative(path):
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return Path(path).as_posix()


def iter_files(targets):
    for target in targets:
        path = Path(target)
        if path.is_file():
            yield path
            continue
        for file in sorted(path.rglob("*.py")):
            if EXCLUDED_DIRS.isdisjoint(file.relative_to(path).parts[:-1]):
                yield file


def read_source(path):
    """テキストと、書き戻し用の改行コード・BOM の有無を返す。"""
    data = path.read_bytes()
    bom = data.startswith(b"\xef\xbb\xbf")
    text = data[3:].decode("utf-8") if bom else data.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), eol, bom


def write_source(path, text, eol, bom):
    data = text.replace("\n", eol).encode("utf-8")
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)


def load(path):
    text, eol, bom = read_source(path)
    return Source(path, text), eol, bom


def node_start(node):
    decorators = getattr(node, "decorator_list", None) or []
    return min([node.lineno] + [d.lineno for d in decorators])


def is_docstring(node):
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def is_type_checking(node):
    if not isinstance(node, ast.If):
        return False
    test = node.test
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")


def decorator_name(node):
    if isinstance(node, ast.Call):
        node = node.func
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def names_in(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


# ---------------------------------------------------------------- class members


class Member:
    """クラス本体の1文と、その分類・行範囲。"""

    def __init__(self, node):
        self.node = node
        self.indent = node.col_offset
        self.start = node_start(node)
        self.end = node.end_lineno
        self.name = getattr(node, "name", None)
        self.category = ATTRIBUTE
        self.subkey = 0
        self.attach_to = None  # 付随先の定義名、または Member(属性 docstring)
        self.decorators = [decorator_name(d) for d in getattr(node, "decorator_list", [])]


def is_type_declaration_block(stmt):
    """TYPE_CHECKING直下の、値を代入しない単純名の注釈宣言だけを許可する。"""
    if not is_type_checking(stmt) or stmt.orelse:
        return False
    test = stmt.test
    if isinstance(test, ast.Attribute) and not (isinstance(test.value, ast.Name) and test.value.id == "typing"):
        return False
    return all(isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name) and item.value is None for item in stmt.body)


def classify_members(cls):
    """クラス本体を Member の列に分類する。整形できない構成は Unsupported を送出する。"""
    body = list(cls.body)
    if body and is_docstring(body[0]):
        body = body[1:]
    def_names = {stmt.name for stmt in body if isinstance(stmt, FUNCTIONS)}
    members = []
    seen = set()
    for stmt in body:
        member = Member(stmt)
        if isinstance(stmt, FUNCTIONS):
            name = stmt.name
            decos = member.decorators
            accessor = any(d.endswith((".setter", ".deleter", ".getter")) for d in decos)
            property_like = accessor or any(d in ("property", "cached_property") or d.endswith(".cached_property") for d in decos)
            if accessor:
                if name not in seen:
                    raise Unsupported(f"property {name} の getter が先に定義されていない")
                member.category = PROPERTY
                member.attach_to = name
            else:
                if name in seen:
                    raise Unsupported(f"同名メンバー {name} が複数ある")
                if property_like:
                    member.category = PROPERTY
                elif name in INIT_ORDER:
                    member.category, member.subkey = INIT, INIT_ORDER[name]
                elif name.startswith("__") and name.endswith("__"):
                    member.category = SPECIAL
                elif name.startswith("_"):
                    member.category = PRIVATE
                elif "staticmethod" in decos or "classmethod" in decos:
                    member.category = CLASS_PUBLIC
                else:
                    member.category = PUBLIC
            referenced = set()
            for deco in stmt.decorator_list:
                referenced |= names_in(deco)
            for default in stmt.args.defaults + [d for d in stmt.args.kw_defaults if d is not None]:
                referenced |= names_in(default)
            if (referenced - {name}) & def_names:
                raise Unsupported(f"{name} のデコレータ・既定値がクラス内の定義を参照する")
            seen.add(name)
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            value = stmt.value
            signature_target = targets[0] if len(targets) == 1 else None
            if (
                isinstance(signature_target, ast.Attribute)
                and signature_target.attr == "__signature__"
                and isinstance(signature_target.value, ast.Name)
                and signature_target.value.id in def_names
            ):
                name = signature_target.value.id
                if name not in seen:
                    raise Unsupported(f"メソッド {name} の署名が定義より先にある")
                member.attach_to = name
                member.name = name + ".__signature__"
            elif isinstance(value, ast.Name) and value.id in def_names and len(targets) == 1 and isinstance(targets[0], ast.Name):
                member.attach_to = value.id
                member.name = targets[0].id
            elif value is not None and names_in(value) & def_names:
                raise Unsupported("クラス属性がメソッドを参照する")
            elif len(targets) == 1 and isinstance(targets[0], ast.Name):
                member.name = targets[0].id
        elif is_docstring(stmt) and members and isinstance(members[-1].node, (ast.Assign, ast.AnnAssign)):
            member.attach_to = members[-1]
        elif is_type_declaration_block(stmt) or isinstance(stmt, ast.Pass) or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)):
            pass
        else:
            raise Unsupported(f"クラス直下に {type(stmt).__name__} がある")
        members.append(member)
    return members


def follower_anchors(name):
    """対になる先行メンバーの候補名と、先行メンバーの直後での順位を返す。対にならなければ None。"""
    if name in DUNDER_FOLLOWERS:
        return DUNDER_FOLLOWERS[name]
    match = re.match(r"^__([ri])(\w+)__$", name)
    if match and match.group(2) in OPERATORS:
        return ((f"__{match.group(2)}__",), 1 if match.group(1) == "r" else 2)
    match = re.match(r"^set([A-Z].*)?$", name)
    if match:
        rest = match.group(1) or ""
        candidates = ["get" + rest, "is" + rest, "has" + rest]
        if rest:
            candidates.append(rest[0].lower() + rest[1:])
        return (tuple(candidates), 1)
    for prefix, anchor in PREFIX_PAIRS:
        match = re.match(rf"^{prefix}([A-Z].*)?$", name)
        if not match:
            continue
        rest = match.group(1) or ""
        candidates = [anchor + rest]
        if prefix == "disconnect" and rest:
            candidates.append(anchor)
        return (tuple(candidates), 1)
    return None


def primary_indices(members):
    return [i for i, m in enumerate(members) if m.attach_to is None]


def resolve_pairs(members):
    """直後に続けるべき先行メンバーを持つメンバーを {index: (anchor_index, rank)} で返す。"""
    index_of = {}
    for index in primary_indices(members):
        if members[index].name is not None:
            index_of.setdefault(members[index].name, index)
    pairs = {}
    for index in primary_indices(members):
        member = members[index]
        if member.name is None or member.category == ATTRIBUTE:
            continue
        found = follower_anchors(member.name)
        if found is None:
            continue
        candidates, rank = found
        for candidate in candidates:
            anchor = index_of.get(candidate)
            if anchor is not None and anchor != index and members[anchor].category == member.category:
                pairs[index] = (anchor, rank)
                break
    return pairs


def ordered_indices(members):
    """規則に沿ったメンバー順(付随メンバーを除く index の列)を返す。"""
    primary = sorted(primary_indices(members), key=lambda i: (members[i].category, members[i].subkey, i))
    pairs = resolve_pairs(members)
    followers = collections.defaultdict(list)
    for index, (anchor, rank) in pairs.items():
        followers[anchor].append((rank, index))
    emitted = set()
    result = []

    def emit(index):
        if index in emitted:
            return
        emitted.add(index)
        result.append(index)
        for _, follower in sorted(followers.get(index, ())):
            emit(follower)

    for index in primary:
        if index not in pairs:
            emit(index)
    for index in primary:
        emit(index)
    return result


def attached_indices(members):
    """付随メンバーを、付随先 index ごとにまとめる。"""
    attached = collections.defaultdict(list)
    by_name = {}
    for index in primary_indices(members):
        if members[index].name is not None:
            by_name.setdefault(members[index].name, index)
    # 判定省略入口に付随する署名・別名も、元の入口に結び付ける。
    for index, member in enumerate(members):
        if member.name is not None:
            by_name.setdefault(member.name, index)
    for index, member in enumerate(members):
        if member.attach_to is None:
            continue
        target = members.index(member.attach_to) if isinstance(member.attach_to, Member) else by_name[member.attach_to]
        attached[target].append(index)
    return attached


def attachment_groups(members):
    """先行定義と付随メンバーを、依存先が必ず先になる一塊へまとめる。"""
    attached = attached_indices(members)
    groups = {}
    visited = set()

    def collect(index, result):
        if index in visited:
            raise Unsupported("付随メンバーの依存が循環している")
        visited.add(index)
        result.append(index)
        for follower in attached[index]:
            collect(follower, result)

    for index in primary_indices(members):
        group = []
        collect(index, group)
        groups[index] = group
    if len(visited) != len(members):
        raise Unsupported("付随メンバーの依存先を解決できない")
    return groups


def member_blocks(src, cls, members):
    """各メンバーの行テキスト(付随コメント込み)を返す。"""
    docstring = cls.body[0] if cls.body and is_docstring(cls.body[0]) else None
    prev_end = docstring.end_lineno if docstring is not None else src.header_end(cls)
    blocks = []
    for member in members:
        top = src.leading_comment_top(member.start, member.indent)
        trailing = []
        floating = []
        for n in range(prev_end + 1, top):
            if src.is_blank(n):
                floating.append("")
            elif src.comment_lines.get(n, 0) > member.indent and blocks:
                trailing.append(src.lines[n - 1])
            else:
                floating.append(src.lines[n - 1])
        if blocks:
            blocks[-1].extend(trailing)
        while floating and floating[0] == "":
            floating.pop(0)
        while floating and floating[-1] == "":
            floating.pop()
        blocks.append(floating + [src.lines[n - 1] for n in range(top, member.end + 1)])
        prev_end = member.end
    return blocks


def reorder_class(src, cls):
    """クラス本体を規則順に並べ替えた置換 (start, end_exclusive, lines) を返す。"""
    members = classify_members(cls)
    if not members:
        return None
    blocks = member_blocks(src, cls, members)
    groups = attachment_groups(members)
    docstring = cls.body[0] if cls.body and is_docstring(cls.body[0]) else None
    start = node_start(cls)
    header_end = docstring.end_lineno if docstring is not None else src.header_end(cls)
    out = [src.lines[n - 1] for n in range(start, header_end + 1)]
    if docstring is not None:
        out.append("")
    previous = None
    for position, index in enumerate(ordered_indices(members)):
        member = members[index]
        if position:
            if previous.category == ATTRIBUTE and member.category == ATTRIBUTE:
                # 連続する属性(dataclass のフィールドなど)は元の空行数を保ち、離れていた属性は詰める。
                adjacent = members.index(previous) + 1 == index or (members.index(previous) + 2 == index and members[index - 1].attach_to is previous)
                gap = range(members[index - 1].end + 1, src.leading_comment_top(member.start, member.indent))
                out.extend([""] * (src.blank_count(gap) if adjacent else 0))
            else:
                out.append("")
        for offset, extra in enumerate(groups[index]):
            if offset and not is_docstring(members[extra].node):
                out.append("")
            out.extend(blocks[extra])
        previous = member
    return (start, cls.end_lineno + 1, out)


def apply_replacements(lines, reps):
    """(start, end_exclusive, new_lines) を 1-based 行番号で後ろから適用する。"""
    reps = sorted(reps, key=lambda rep: (rep[0], rep[1]), reverse=True)
    last_start = None
    for start, end, new_lines in reps:
        if last_start is not None and end > last_start:
            raise RuntimeError(f"置換範囲が重なっている: {start}-{end} と {last_start}")
        last_start = start
        lines[start - 1 : end - 1] = list(new_lines)
    return lines


def rebuild(path, lines):
    while lines and lines[-1].strip() == "":
        lines.pop()
    return Source(path, "\n".join(lines) + "\n")


def classes_by_depth(tree):
    """ClassDef を、外側を囲む ClassDef の数(深さ)ごとにまとめた dict を返す。

    同じ深さのクラスは互いを含まないため、1回の置換でまとめて並べ替えられる。
    check_classes と同じく、関数内に定義したクラスも対象にする。
    """
    depths = collections.defaultdict(list)

    def visit(node, depth):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                depths[depth].append(child)
                visit(child, depth + 1)
            else:
                visit(child, depth)

    visit(tree, 0)
    return depths


def fix_text(path, text):
    """クラス内メンバーを並べ替えたテキストを返す。空行・空白は ruff format が直す。"""
    src = Source(path, text)
    depth = 0
    while True:
        # 外側のクラスから順に並べ替える。並べ替えで行番号が変わるため、深さごとに解析し直す。
        classes = classes_by_depth(src.tree).get(depth)
        if not classes:
            break
        reps = []
        for node in classes:
            try:
                rep = reorder_class(src, node)
            except Unsupported:
                rep = None
            if rep is not None:
                reps.append(rep)
        if reps:
            src = rebuild(path, apply_replacements(src.lines, reps))
        depth += 1
    return "\n".join(src.lines) + "\n"


# ---------------------------------------------------------------- check


def check_type_checking(src, violations):
    """``if TYPE_CHECKING:`` ブロックの後ろに通常のimportを置いていないか調べる。

    ruff の E402 は条件分岐の後のimportを許すため、この位置だけはここで見る。
    """
    seen = False
    for stmt in src.tree.body:
        if is_type_checking(stmt):
            seen = True
        elif isinstance(stmt, IMPORTS) and seen:
            violations.append(Violation(src.path, stmt.lineno, "L006", "if TYPE_CHECKING: ブロックを import群の後に置く"))
            seen = False


def is_assembled_all(stmt):
    """``__all__`` を文字列の並びではなく、他の名前から組み立てているかを返す。

    ルートの ``__init__.py`` は公開名を集めてから ``__all__`` を作るため、位置を問わない。
    各パッケージの ``__all__ = ["A", "B"]`` は従来どおり定義の前に置く。
    """
    value = stmt.value
    if not isinstance(value, (ast.List, ast.Tuple)):
        return True
    return not all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in value.elts)


def check_module(src, violations):
    body = src.tree.body
    first_def = next((i for i, stmt in enumerate(body) if isinstance(stmt, DEFINITIONS)), None)
    if first_def is None:
        return
    defined = set()
    index = first_def
    while index < len(body):
        stmt = body[index]
        if isinstance(stmt, DEFINITIONS):
            defined.add(stmt.name)
            index += 1
            continue
        # 連続した代入をひとまとまりとして扱い、先行定義に依存する値を含む並びは後置を許す。
        block = []
        while index < len(body) and isinstance(body[index], (ast.Assign, ast.AnnAssign)):
            block.append(body[index])
            index += 1
        if not block:
            index += 1
            continue
        if any(item.value is not None and names_in(item.value) & defined for item in block):
            continue
        for item in block:
            targets = item.targets if isinstance(item, ast.Assign) else [item.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            if any(CONSTANT_NAME.match(name) for name in names):
                violations.append(Violation(src.path, item.lineno, "L004", "定数 {} を関数・クラス定義の前に置く".format(", ".join(names))))
            elif "__all__" in names and not is_assembled_all(item):
                violations.append(Violation(src.path, item.lineno, "L005", "__all__ を関数・クラス定義の前に置く"))


def check_classes(src, violations):
    for cls in ast.walk(src.tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        try:
            members = classify_members(cls)
            attachments = attachment_groups(members)
        except Unsupported as error:
            violations.append(Violation(src.path, cls.lineno, "L023", f"クラス {cls.name} の並び検査をスキップ({error})"))
            continue
        primary = primary_indices(members)
        highest = (-1, 0)
        highest_name = None
        out_of_order = []
        for index in primary:
            member = members[index]
            rank = (member.category, member.subkey)
            if rank < highest:
                out_of_order.append(f"{member.name} ({CATEGORY_LABELS[member.category]}) を {highest_name} ({CATEGORY_LABELS[highest[0]]}) より前に置く")
            elif rank > highest:
                highest, highest_name = rank, member.name
        if out_of_order:
            violations.append(Violation(src.path, cls.lineno, "L020", f"クラス {cls.name}: メンバー順の違反 {len(out_of_order)}件(例: {out_of_order[0]})"))
        groups = collections.defaultdict(list)
        for index, (anchor, _) in resolve_pairs(members).items():
            groups[anchor].append(index)
        for anchor, followers in sorted(groups.items()):
            positions = sorted(primary.index(i) for i in [anchor, *followers])
            if positions[0] != primary.index(anchor) or positions != list(range(positions[0], positions[0] + len(positions))):
                violations.append(
                    Violation(
                        src.path,
                        members[anchor].start,
                        "L021",
                        "クラス {}: {} を {} の直後に置く".format(cls.name, ", ".join(members[i].name for i in followers), members[anchor].name),
                    )
                )
        for anchor, group in attachments.items():
            for offset, index in enumerate(group[1:], 1):
                if index != anchor + offset:
                    violations.append(
                        Violation(src.path, members[index].start, "L022", f"クラス {cls.name}: {members[index].name} を {members[anchor].name} の直後に置く")
                    )


def ast_position(src, node, end=False):
    """ASTのUTF-8バイト位置を、tokenizeと同じ文字位置へ変換する。"""
    line = node.end_lineno if end else node.lineno
    offset = node.end_col_offset if end else node.col_offset
    column = len(src.lines[line - 1].encode("utf-8")[:offset].decode("utf-8"))
    return line, column


def public_input_asserts(src):
    """公開入口の冒頭で引数に直接触れるassertを、入力検証の候補として返す。

    テスト、内部関数、self/clsだけの確認、処理開始後のassertは対象外。
    任意の関数内データフローや、入力検証と内部整合性の完全な判別は行わない。
    """
    if src.path.name.startswith("test_") or (src.path.name.startswith("_") and src.path.name != "__init__.py") or {"__tests__", "tests"} & set(src.path.parts):
        return []
    result = []

    def visit(body):
        for item in body:
            if isinstance(item, ast.ClassDef) and not item.name.startswith("_"):
                visit(item.body)
            elif isinstance(item, FUNCTIONS) and (not item.name.startswith("_") or item.name in {"__init__", "__new__"}):
                args = item.args
                inputs = {arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs}
                inputs.update(arg.arg for arg in (args.vararg, args.kwarg) if arg is not None)
                inputs -= {"self", "cls"}
                for stmt in item.body:
                    if is_docstring(stmt):
                        continue
                    if not isinstance(stmt, ast.Assert):
                        break
                    if names_in(stmt.test) & inputs:
                        result.append(stmt)

    visit(src.tree.body)
    return result


def rewrite_input_asserts(src, line_numbers, error_type):
    """選んだ入力assertだけを変換し、行の共有・コメント等は書換え前に拒否する。"""
    if error_type not in {"TypeError", "ValueError"}:
        raise ValueError("例外型はTypeErrorまたはValueErrorを指定してください")
    for node in ast.walk(src.tree):
        if (
            (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == error_type)
            or (isinstance(node, ast.arg) and node.arg == error_type)
            or (isinstance(node, DEFINITIONS) and node.name == error_type)
            or (isinstance(node, IMPORTS) and any((alias.asname or alias.name.split(".")[0]) == error_type for alias in node.names))
        ):
            raise ValueError("選択した例外名がソース内で再定義されているため、手動で修正してください")
    candidates = {node.lineno: node for node in public_input_asserts(src)}
    if not line_numbers or any(line not in candidates for line in line_numbers):
        raise ValueError("--lineにはL040で報告された入力assertの行を指定してください")
    reps = []
    for line in sorted(set(line_numbers)):
        node = candidates[line]
        _, column = ast_position(src, node)
        _, end_column = ast_position(src, node, end=True)
        indent = src.lines[line - 1][:column]
        if indent.strip() or src.lines[node.end_lineno - 1][end_column:].strip():
            raise ValueError("他の文・行末コメントと同じ行のassertは手動で修正してください")
        if any(tok.type == tokenize.COMMENT and line <= tok.start[0] <= node.end_lineno for tok in src.tokens):
            raise ValueError("コメントを含むassertは手動で修正してください")
        test = ast.unparse(node.test)
        message = ast.unparse(node.msg) if node.msg is not None else ""
        reps.append((line, node.end_lineno + 1, [indent + "if not (" + test + "):", indent + "    raise " + error_type + "(" + message + ")"]))
    text = "\n".join(apply_replacements(list(src.lines), reps)) + "\n"
    ast.parse(text, filename=str(src.path))
    return text


def check_simple_enumeration(src, violations):
    """要素を読む単純なrange(len(name))を、enumerate検討候補として表示する。"""
    for loop in ast.walk(src.tree):
        if not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name):
            continue
        outer = loop.iter
        if not (isinstance(outer, ast.Call) and isinstance(outer.func, ast.Name) and outer.func.id == "range" and len(outer.args) == 1 and not outer.keywords):
            continue
        inner = outer.args[0]
        if not (
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Name)
            and inner.func.id == "len"
            and len(inner.args) == 1
            and not inner.keywords
            and isinstance(inner.args[0], ast.Name)
        ):
            continue
        sequence = inner.args[0].id
        reads = False
        unsafe = False
        for stmt in loop.body:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == sequence:
                    if not isinstance(node.ctx, ast.Load) or not isinstance(node.slice, ast.Name) or node.slice.id != loop.target.id:
                        unsafe = True
                    else:
                        reads = True
                if isinstance(node, ast.Name) and node.id in {sequence, loop.target.id} and isinstance(node.ctx, (ast.Store, ast.Del)):
                    unsafe = True
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == sequence
                ):
                    unsafe = True
        if reads and not unsafe:
            violations.append(Violation(src.path, loop.lineno, "L041", f"確認候補: {sequence}の番号と要素はenumerateで取得できるか確認する(自動修正なし)"))


# ---------------------------------------------------------------- 内部名・function set・関数内import


def class_methods(tree):
    """(ClassDef, その直下のdef) を列挙する。入れ子のクラスも対象にする。"""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, FUNCTIONS):
                yield node, item


def called_names(node):
    """node の中で呼ばれている名前(``f()`` の f、``a.f()`` の f)を列挙する。"""
    for inner in ast.walk(node):
        if isinstance(inner, ast.Call):
            yield getattr(inner.func, "id", None) or getattr(inner.func, "attr", None) or "", inner


def check_internal_names(src, violations):
    """内部名の接頭辞が規則どおりかを調べる。

    検証は ``_require_*``、bool を返す判定は ``_is_*``/``_has_*``、検査済みの値を返すものは
    ``_validated_*``、書込みの分岐は ``_<method>_fast``/``_<method>_cmds`` に揃える。
    既存の登録プロトコル名(``Nodes._validate_inputs`` 等)は維持するため除く。
    """
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS) or node.name in KEPT_INTERNAL_NAMES:
            continue
        for prefix, reason in BANNED_INTERNAL_PREFIXES.items():
            if node.name.startswith(prefix):
                violations.append(Violation(src.path, node.lineno, "L050", f"内部名 {node.name}: {prefix}* は使わない({reason})"))
                break
        for suffix, reason in BANNED_INTERNAL_SUFFIXES.items():
            if node.name.endswith(suffix):
                violations.append(Violation(src.path, node.lineno, "L050", f"内部名 {node.name}: *{suffix} は使わない({reason})"))
                break


def check_function_sets(src, violations):
    """専用の取得メソッドがある function set を直接作っていないかを調べる。

    ``om2.MFnDependencyNode(self.mnode())`` のように、自身から専用の取得メソッドで得られる
    function set だけを対象にする(``_dependency_fn`` は ``Node``、``_geometry_fn`` は各Shapeが持つ)。
    他のノードを指す引数と、取得メソッドの定義自体(``mfn``・``_<kind>_fn``)は対象外。
    """
    for _, node in class_methods(src.tree):
        if node.name == "mfn" or FUNCTION_SET_GETTER.match(node.name):
            continue
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Call) or not isinstance(inner.func, ast.Attribute):
                continue
            getter = FUNCTION_SET_KINDS.get(inner.func.attr)
            if getter is None or getattr(inner.func.value, "id", "") != "om2" or not inner.args:
                continue
            source = inner.args[0]
            if not (isinstance(source, ast.Call) and getattr(source.func, "attr", "") in {"mnode", "mpath"}):
                continue
            if getattr(getattr(source.func, "value", None), "id", "") == "self":
                violations.append(Violation(src.path, inner.lineno, "L051", f"function setは self.{getter}() で取得する(om2.{inner.func.attr} の直書き)"))


def check_inner_imports(src, violations):
    """関数内 import の直前に、理由のコメントがあるかを調べる。

    連続した import の群は先頭の1つにコメントがあればよい。モジュール直下の import は対象外。
    """
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS):
            continue
        for inner in ast.walk(node):
            if not isinstance(inner, IMPORTS):
                continue
            above = src.lines[inner.lineno - 2].strip() if inner.lineno >= 2 else ""
            if above.startswith(("#", "import ", "from ")):
                continue
            violations.append(Violation(src.path, inner.lineno, "L052", "関数内importの直前に、必要な理由の短いコメントを置く"))


def module_parts(path):
    """パッケージ(mlib・mlib_*)の直下からのモジュールの位置を、フォルダー名とファイル名の並びで返す。

    Args:
        path (Path): 対象のファイル。

    Returns:
        list[str]: ``["nodes", "joint.py"]`` のような並び。パッケージの外のファイルはファイル名だけ。
    """
    parts = list(Path(path).parts)
    for index in range(len(parts) - 1, -1, -1):
        if parts[index] == "mlib" or parts[index].startswith("mlib_"):
            return parts[index + 1 :]
    return parts[-1:]


def is_public_module(path):
    """公開の名前を持つモジュールか(core と、先頭が _ のフォルダー・ファイルの中は内部)。

    Args:
        path (Path): 対象のファイル。

    Returns:
        bool: 公開の名前を持つモジュールならTrue。
    """
    parts = module_parts(path)
    if len(parts) > 1 and parts[0] in INTERNAL_PACKAGES:
        return False
    return not any(part.startswith("_") and part != "__init__.py" for part in parts)


def check_definition_names(src, violations):
    """関数・メソッド・プロパティ・クラスの名前の形を調べる。

    公開の関数・メソッド・プロパティは lowerCamelCase、クラスは PascalCase、先頭が _ の関数・
    メソッドは snake_case にする。公開かどうかはモジュールとクラスから決め、core と先頭が _ の
    モジュール・クラスの中、関数の中で定義した関数とクラスは公開の形を問わない。
    特殊メソッド(``__init__`` 等)は対象外。
    """
    public_module = is_public_module(src.path)

    def visit(body, public_scope):
        for node in body:
            if isinstance(node, ast.ClassDef):
                if not CLASS_NAME.match(node.name):
                    violations.append(Violation(src.path, node.lineno, "L053", f"クラス {node.name} の名前は PascalCase にする"))
                visit(node.body, public_scope and not node.name.startswith("_"))
            elif isinstance(node, FUNCTIONS):
                name = node.name
                if name.startswith("__") and name.endswith("__"):
                    continue
                if name.startswith("_"):
                    if not INTERNAL_FUNCTION_NAME.match(name):
                        violations.append(Violation(src.path, node.lineno, "L053", f"内部の名前 {name} は snake_case にする"))
                elif public_scope and not PUBLIC_FUNCTION_NAME.match(name):
                    violations.append(Violation(src.path, node.lineno, "L053", f"公開の名前 {name} は lowerCamelCase にする"))

    visit(src.tree.body, public_module)


def check_module_names(src, violations):
    """モジュール直下の名前の形を、値が実行中に変わるかどうかに合わせて調べる。

    大文字の名前は変わらない値に使い、一覧は tuple、集合は frozenset で書く。同じファイルの関数の中で
    書き足す(``NAME[key] = ...``・``NAME.append(...)`` 等)か ``global`` で代入する名前は、
    実行中に変わる状態として小文字の snake_case にする。読み込み時にモジュール直下で組み立てるだけの
    表は定数として扱う。
    """
    constants = {}
    for node in src.tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        value = getattr(node, "value", None)
        for target in targets:
            if not isinstance(target, ast.Name) or not CONSTANT_NAME.match(target.id):
                continue
            constants.setdefault(target.id, node.lineno)
            is_list = isinstance(value, (ast.List, ast.ListComp)) or (isinstance(value, ast.Call) and getattr(value.func, "id", "") == "list")
            is_set = isinstance(value, (ast.Set, ast.SetComp)) or (isinstance(value, ast.Call) and getattr(value.func, "id", "") == "set")
            if is_list or is_set:
                kind = "一覧は tuple" if is_list else "集合は frozenset"
                violations.append(Violation(src.path, node.lineno, "L054", f"定数 {target.id} の{kind}で書く(書き換えるなら小文字の名前にする)"))
    mutated = {}
    for node in (inner for function in ast.walk(src.tree) if isinstance(function, FUNCTIONS) for inner in ast.walk(function)):
        name = None
        if isinstance(node, ast.Global):
            for global_name in node.names:
                if global_name in constants:
                    mutated.setdefault(global_name, node.lineno)
            continue
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)):
            for target in node.targets if isinstance(node, (ast.Assign, ast.Delete)) else [node.target]:
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    name = target.value.id
        elif (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in MUTATING_METHODS and isinstance(node.func.value, ast.Name)
        ):
            name = node.func.value.id
        if name in constants:
            mutated.setdefault(name, node.lineno)
    for name, line in mutated.items():
        violations.append(Violation(src.path, constants[name], "L054", f"{name} は実行中に書き換える({line}行目)ので、小文字の snake_case にする"))


def check_import_aliases(src, violations):
    """mlib の中の import に別名を付けていないかを調べる。

    元の名前の先頭に _ を付けるだけの別名(公開の名前から隠す用途)は認める。
    """
    for node in ast.walk(src.tree):
        if isinstance(node, ast.ImportFrom):
            internal = node.level > 0 or (node.module or "").split(".")[0].startswith("mlib")
            names = [(alias.name, alias.asname) for alias in node.names]
        elif isinstance(node, ast.Import):
            internal = True
            names = [(alias.name, alias.asname) for alias in node.names if alias.name.split(".")[0].startswith("mlib")]
        else:
            continue
        if not internal:
            continue
        for name, asname in names:
            original = name.rsplit(".", 1)[-1]
            if asname and asname != "_" + original:
                violations.append(Violation(src.path, node.lineno, "L055", f"mlibの中のimportに別名を付けない({name} as {asname})。隠すだけなら _{original}"))


def check_single_base(src, violations):
    """クラスの親が1つだけかを調べる。

    ミックスイン・多重継承は使わない(責務を1本の継承の中に収める)。例外クラスも同じ。
    関数の中で定義したクラスも対象にする。
    """
    for node in ast.walk(src.tree):
        if isinstance(node, ast.ClassDef) and len(node.bases) > 1:
            bases = ", ".join(ast.unparse(base) for base in node.bases)
            violations.append(Violation(src.path, node.lineno, "L056", f"クラス {node.name} の親は1つにする({bases})。ミックスイン・多重継承は使わない"))


# ---------------------------------------------------------------- 例外・ログ・fast


def _is_english_message(text):
    """日本語を含まず、英語の文(英単語が2つ以上続く、または空白で区切った英単語がある)かを返す。"""
    return not JAPANESE.search(text) and bool(ENGLISH_PROSE.search(text) or ENGLISH_WORD.search(text))


def _message_text(node):
    """文言の式から、文字列の定数の部分だけを空白でつないで返す(f-stringの差し込みは除く)。"""
    return " ".join(part.value for part in ast.walk(node) if isinstance(part, ast.Constant) and isinstance(part.value, str))


def _is_logger_call(node):
    """``logger.warning(...)`` などのログの呼び出しかを返す。"""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in LOGGER_METHODS
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "logger"
    )


def check_raise_messages(src, violations):
    """例外とログの文言が日本語で、例外の文言が f-string 1つで書かれているかを調べる。

    引数名・型名・パスだけの文言(``f"{name}: {error}"`` など)は対象にせず、日本語を含まない英語の文
    (英単語が空白で2つ以上続く、または空白で区切った英単語がある)を報告する。対象は次の3つ。

    - 例外の文言(raise の最初の引数)。
    - ログの文言(``logger.warning`` などの最初の引数)。
    - ログを出す関数の中の f-string。ログの文言を ``parts.append(f"...")`` のように別に組み立ててから
      ``"; ".join(parts)`` で渡す場合も見つけるため(差し込む値ではなく、組み立てる文の言葉を調べる)。
    """
    for node in ast.walk(src.tree):
        if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call) or not node.exc.args:
            continue
        message = node.exc.args[0]
        if isinstance(message, ast.BinOp) and isinstance(message.op, ast.Add):
            violations.append(Violation(src.path, node.lineno, "L061", "例外の文言は f-string 1つで書く(+ での連結は使わない)"))
        if _is_english_message(_message_text(message)):
            violations.append(Violation(src.path, node.lineno, "L060", "例外の文言は日本語で書く(引数名・型名などの識別子は英字のまま)"))
    reported = set()
    for function in ast.walk(src.tree):
        if not isinstance(function, FUNCTIONS):
            continue
        calls = [inner for inner in ast.walk(function) if _is_logger_call(inner)]
        if not calls:
            continue
        messages = [call.args[0] for call in calls if call.args]
        messages += [inner for inner in ast.walk(function) if isinstance(inner, ast.JoinedStr)]
        for message in messages:
            if message.lineno not in reported and _is_english_message(_message_text(message)):
                reported.add(message.lineno)
                violations.append(Violation(src.path, message.lineno, "L060", "ログの文言は日本語で書く(引数名・型名などの識別子は英字のまま)"))


def check_notify_and_raise(src, violations):
    """同じ関数で logger.error と raise を併せていないかを調べる。"""
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS):
            continue
        notifies = [inner for name, inner in called_names(node) if name == "error" and getattr(getattr(inner.func, "value", None), "id", "") == "logger"]
        if notifies and any(isinstance(inner, ast.Raise) for inner in ast.walk(node)):
            violations.append(Violation(src.path, notifies[0].lineno, "L062", "例外を送出する処理で logger.error を重ねない(通知は利用側の入口)"))


def check_undo_chunk_names(src, violations):
    """Undoチャンク名が ``mlib<Class><Method>`` の形かを調べる。"""
    for node in ast.walk(src.tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        name = getattr(node.func, "id", "") or getattr(node.func, "attr", "")
        if name not in {"_edit_context", "undoChunk", "undoTransaction"}:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str) and not UNDO_CHUNK_NAME.match(first.value):
            violations.append(
                Violation(src.path, node.lineno, "L063", f"Undoチャンク名 {first.value!r} は mlib<Class><Method> の形にする(短縮・ドット・_ は使わない)")
            )


def check_fast_argument(src, violations):
    """fast を受ける公開メソッドが、検証も転送もしていないかを調べる。

    ``_require_bool(fast, "fast")``・``_edit_context(..., fast)``・内側への ``fast`` の受け渡しの
    どれも無い場合、指定が黙って無視されるため報告する。
    """
    for cls, node in class_methods(src.tree):
        if node.name.startswith("_") or not any(arg.arg == "fast" for arg in node.args.kwonlyargs):
            continue
        for _, inner in called_names(node):
            if any(getattr(arg, "id", "") == "fast" for arg in inner.args):
                break
            if any(keyword.arg == "fast" and getattr(keyword.value, "id", "") == "fast" for keyword in inner.keywords):
                break
        else:
            violations.append(Violation(src.path, node.lineno, "L064", f"{cls.name}.{node.name}: fast を検証も転送もしていない"))


# ---------------------------------------------------------------- docstring・定数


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


def check_docstring_todo(src, violations):
    """テンプレートの ``TODO`` が残っているdocstringを、情報として報告する。"""
    for node in [src.tree] + [node for node in ast.walk(src.tree) if isinstance(node, DEFINITIONS)]:
        doc = ast.get_docstring(node)
        if doc and TEMPLATE_MARK in doc:
            name = getattr(node, "name", src.path.stem)
            violations.append(Violation(src.path, node.body[0].lineno, "L077", f"{name}: docstringの{TEMPLATE_MARK}が残っている"))


def check_docstring_argument_names(src, violations):
    """``Args:`` の名前と並びを、内部の def・``__init__`` も含めて調べる。

    docstringは型スタブにも出るため、公開・非公開を問わず署名と一致させる。
    """
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS):
            continue
        doc = ast.get_docstring(node)
        if not doc:
            continue
        detail = check_docstring_arguments(node, doc)
        if detail:
            violations.append(Violation(src.path, node.lineno, "L076", f"{node.name}: {detail}"))


def check_docstrings(src, violations):
    """公開 def の docstring の見出し順・Raisesの並び・1行目・固定文・用語を調べる。"""
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS) or node.name.startswith("_"):
            continue
        doc = ast.get_docstring(node)
        if not doc:
            continue
        sections = docstring_sections(doc)
        if sections != sorted(sections, key=DOCSTRING_SECTIONS.index):
            violations.append(Violation(src.path, node.lineno, "L070", f"docstringの見出しの順: {' → '.join(sections)}"))
        raised = [name for name in docstring_entries(doc, "Raises:") if name in RAISES_ORDER]
        if raised != sorted(raised, key=RAISES_ORDER.index):
            violations.append(Violation(src.path, node.lineno, "L071", f"Raisesの並び: {' → '.join(raised)}(規則は {' → '.join(RAISES_ORDER)})"))
        summary = doc.splitlines()[0].rstrip()
        if summary and not summary.endswith("。"):
            violations.append(Violation(src.path, node.lineno, "L072", "docstringの1行目は動詞文「〜する。」で終える"))
        if any(arg.arg == "fast" for arg in node.args.kwonlyargs) and "fast (bool)" in doc and FIXED_FAST_TEXT not in doc:
            violations.append(Violation(src.path, node.lineno, "L073", f"fastの説明は固定文にする: {FIXED_FAST_TEXT}"))
        for word, replacement in BANNED_TERMS.items():
            if word in doc:
                violations.append(Violation(src.path, node.lineno, "L074", f"用語「{word}」は使わない({replacement})"))


def check_module_constants(src, violations):
    """公開のモジュール定数に説明があるかを調べる。

    直前の ``#:`` コメント、または代入の直後の文字列(``\"\"\"str: ...\"\"\"``)のどちらかを認める。
    """
    body = src.tree.body
    for index, node in enumerate(body):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            continue
        name = node.targets[0].id
        if not PUBLIC_CONSTANT_NAME.match(name):
            continue
        above = src.lines[node.lineno - 2].strip() if node.lineno >= 2 else ""
        following = body[index + 1] if index + 1 < len(body) else None
        if above.startswith("#:") or is_docstring(following):
            continue
        violations.append(Violation(src.path, node.lineno, "L075", f"公開定数 {name} の説明を #: か直後の文字列で書く"))


# ---------------------------------------------------------------- Python版・property


def check_python_version(src, violations):
    """Python 3.7(Maya 2022)で動く書き方かを調べる。

    構文は ``ast.parse(feature_version=(3, 7))`` で判定し、構文としては通る新しい書き方
    (``f"{x=}"``・``list[int]`` や ``X | Y`` の注釈)を続けて調べる。
    """
    text = "\n".join(src.lines) + "\n"
    try:
        ast.parse(text, filename=str(src.path), feature_version=PYTHON_FLOOR)
    except SyntaxError as error:
        violations.append(Violation(src.path, error.lineno or 1, "L080", f"Python {PYTHON_FLOOR[0]}.{PYTHON_FLOOR[1]} で動かない: {error.msg}"))
    except TypeError:  # feature_version を持たない古いPython。構文の判定は省く。
        pass
    for number, line in enumerate(src.lines, 1):
        if SELF_DOCUMENTING_FSTRING.search(line):
            violations.append(Violation(src.path, number, "L080", 'f"{値=}" はPython 3.8以降の書き方'))
    for annotation, lineno in annotations_in(src.tree):
        for inner in ast.walk(annotation):
            if isinstance(inner, ast.Subscript) and getattr(inner.value, "id", "") in BUILTIN_GENERICS:
                violations.append(Violation(src.path, lineno, "L080", f"注釈の {ast.unparse(inner.value)}[...] はPython 3.9以降(typing を使うか文字列にする)"))
            elif isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.BitOr):
                violations.append(Violation(src.path, lineno, "L080", "注釈の X | Y はPython 3.10以降(typing.Union を使うか文字列にする)"))


def annotations_in(tree):
    """(型注釈のAST, 行番号) を列挙する。文字列の注釈は実行時に評価されないため除く。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and node.annotation is not None:
            yield node.annotation, node.lineno
        elif isinstance(node, FUNCTIONS):
            args = node.args
            for arg in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg]:
                if arg is not None and arg.annotation is not None:
                    yield arg.annotation, arg.lineno
            if node.returns is not None:
                yield node.returns, node.lineno


def check_property_getters(src, violations):
    """property の getter が Maya へ問い合わせていないかを調べる。

    保持する値はプロパティ、Maya へ問い合わせる操作はメソッドという規則の検査。
    cmds・mel の呼出しと、function set・選択・グローバルの om2 呼出しを対象にする。
    """
    for node in ast.walk(src.tree):
        if not isinstance(node, FUNCTIONS):
            continue
        if "property" not in {decorator_name(d) for d in node.decorator_list}:
            continue
        for _, inner in called_names(node):
            func = inner.func
            root = func
            while isinstance(root, ast.Attribute):
                root = root.value
            module = getattr(root, "id", "")
            attribute = getattr(func, "attr", "")
            if module in {"cmds", "mel"} or (module == "om2" and (attribute.startswith("MFn") or attribute in OM2_SCENE_CALLS)):
                violations.append(Violation(src.path, inner.lineno, "L081", f"propertyのgetterでMayaへ問い合わせない({module}.{attribute} はメソッドで行う)"))
                break


def check_source(src):
    violations = []
    check_type_checking(src, violations)
    check_module(src, violations)
    check_classes(src, violations)
    violations.extend(
        Violation(src.path, node.lineno, "L040", "入力検証候補: assertを型付きraiseへ変更する。内部整合性なら用途を個別確認する")
        for node in public_input_asserts(src)
    )
    check_simple_enumeration(src, violations)
    check_internal_names(src, violations)
    check_function_sets(src, violations)
    check_inner_imports(src, violations)
    check_definition_names(src, violations)
    check_module_names(src, violations)
    check_import_aliases(src, violations)
    check_single_base(src, violations)
    check_raise_messages(src, violations)
    check_notify_and_raise(src, violations)
    check_undo_chunk_names(src, violations)
    check_fast_argument(src, violations)
    check_docstrings(src, violations)
    check_docstring_argument_names(src, violations)
    check_docstring_todo(src, violations)
    check_module_constants(src, violations)
    check_python_version(src, violations)
    check_property_getters(src, violations)
    violations.extend(Violation(src.path, line, code, message) for line, code, message in text_rules.check(src))
    violations.sort(key=lambda v: v.line)
    return violations


# ---------------------------------------------------------------- 上書きと同じ名前のメソッド(L090〜L096)


class ClassInfo:
    """パッケージ全体で集めた1つのクラス。"""

    def __init__(self, module, node, path):
        self.module = module
        self.name = node.name
        self.node = node
        self.path = path
        self.bases = []
        self.methods = {}
        for item in node.body:
            if not isinstance(item, FUNCTIONS):
                continue
            decorators = [decorator_name(d) for d in item.decorator_list]
            if any(name.endswith((".setter", ".deleter")) or name == "overload" for name in decorators):
                continue
            if "property" in decorators or "cached_property" in decorators:
                kind = "property"
            elif "classmethod" in decorators:
                kind = "classmethod"
            elif "staticmethod" in decorators:
                kind = "staticmethod"
            else:
                kind = "method"
            self.methods[item.name] = (kind, item)

    def __repr__(self):
        return f"{self.module}:{self.name}"

    def label(self, method):
        return f"{self.name}.{method}"

    def ancestors(self):
        """親をたどった全部のクラス(近い順。``X if 条件 else Y`` の親は両方)。"""
        seen = []
        queue = list(self.bases)
        while queue:
            current = queue.pop(0)
            if current not in seen and current is not self:
                seen.append(current)
                queue.extend(current.bases)
        return seen

    def nearest_definers(self, method):
        """``method`` を定義している最も近い祖先(同じ深さに2つあれば両方)。"""
        level = list(self.bases)
        seen = set()
        while level:
            found = [cls for cls in level if method in cls.methods]
            if found:
                return list(dict.fromkeys(found))
            seen.update(level)
            level = [base for cls in level for base in cls.bases if base not in seen]
        return []


def module_name(path, root):
    """パッケージの中のファイルから、``nodes.joint`` の形のモジュール名を作る。"""
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def resolve_relative(module, is_package, level, target):
    """``from ..x import y`` の ``..x`` を、パッケージの中のモジュール名へ直す。"""
    parts = module.split(".") if module else []
    if not is_package:
        parts = parts[:-1]
    if level > 1:
        parts = parts[: len(parts) - (level - 1)]
    if target:
        parts += target.split(".")
    return ".".join(parts)


def collect_classes(root, files):
    """パッケージ全体のモジュール直下のクラスを集め、親を解決する。

    Args:
        root (Path): パッケージのフォルダー。
        files (list[Path]): 読むファイル。

    Returns:
        list[ClassInfo]: 集めたクラス。
    """
    modules = {}
    for path in files:
        try:
            path.relative_to(root)
        except ValueError:
            continue
        src = load(path)[0]
        name = module_name(path, root)
        bindings = {}
        assigned = {}
        classes = {}
        for stmt in src.tree.body:
            if isinstance(stmt, ast.ImportFrom) and stmt.level:
                target = resolve_relative(name, path.name == "__init__.py", stmt.level, stmt.module)
                for alias in stmt.names:
                    bindings[alias.asname or alias.name] = (target, alias.name)
            elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                value = stmt.value
                candidates = [value.body, value.orelse] if isinstance(value, ast.IfExp) else [value]
                names = [c.id for c in candidates if isinstance(c, ast.Name)]
                if names:
                    assigned[stmt.targets[0].id] = names
            elif isinstance(stmt, ast.ClassDef):
                classes[stmt.name] = ClassInfo(name, stmt, path)
        modules[name] = (bindings, assigned, classes)
    by_name = collections.defaultdict(list)
    for _bindings, _assigned, classes in modules.values():
        for cls in classes.values():
            by_name[cls.name].append(cls)

    def find(module, name, depth=0):
        if depth > 8 or module not in modules:
            return []
        bindings, assigned, classes = modules[module]
        if name in classes:
            return [classes[name]]
        if name in assigned:
            return [found for candidate in assigned[name] for found in find(module, candidate, depth + 1)]
        if name in bindings:
            target, original = bindings[name]
            found = find(target, original, depth + 1)
            if found:
                return found
            return by_name.get(original, [])[:1] if len(by_name.get(original, [])) == 1 else []
        return []

    result = []
    for module, (_bindings, _assigned, classes) in modules.items():
        for cls in classes.values():
            for base in cls.node.bases:
                expressions = [base.body, base.orelse] if isinstance(base, ast.IfExp) else [base]
                for expression in expressions:
                    if isinstance(expression, ast.Name):
                        cls.bases.extend(found for found in find(module, expression.id) if found is not cls)
            cls.bases = list(dict.fromkeys(cls.bases))
            result.append(cls)
    return result


def signature_of(kind, func):
    """引数を ``(名前, 種類, 既定値の式)`` の並びにする。``self``・``cls`` は除く。"""
    arguments = func.args
    positional = arguments.posonlyargs + arguments.args
    defaults = [None] * (len(positional) - len(arguments.defaults)) + [ast.unparse(d) for d in arguments.defaults]
    params = [(arg.arg, "positional", default) for arg, default in zip(positional, defaults)]
    if kind != "staticmethod" and params and params[0][0] in IMPLICIT_ARGUMENTS:
        params = params[1:]
    if arguments.vararg:
        params.append(("*", "vararg", None))
    params += [(arg.arg, "keyword", None if default is None else ast.unparse(default)) for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults)]
    if arguments.kwarg:
        params.append(("**", "varkw", None))
    return params


def format_signature(params):
    text = []
    keyword = False
    for name, kind, default in params:
        if kind == "keyword" and not keyword:
            keyword = True
            text.append("*")
        if kind in ("vararg", "varkw"):
            keyword = keyword or kind == "vararg"
            text.append(name + ("args" if kind == "vararg" else "kwargs"))
            continue
        text.append(name if default is None else f"{name}={default}")
    return "(" + ", ".join(text) + ")"


def is_extension(base, derived):
    """派生の引数が、基底の引数をすべて同じ形で持ち、キーワード専用で既定値つきの引数を足しただけかを返す。"""
    if [p for p in derived if p[1] != "keyword"] != [p for p in base if p[1] != "keyword"]:
        return False
    base_keywords = {p[0]: p for p in base if p[1] == "keyword"}
    derived_keywords = {p[0]: p for p in derived if p[1] == "keyword"}
    if any(derived_keywords.get(name) != param for name, param in base_keywords.items()):
        return False
    return all(param[2] is not None for name, param in derived_keywords.items() if name not in base_keywords)


def signature_difference(base, derived):
    """2つの引数の並びの違いを短く説明する。"""
    base_names = [p[0] for p in base]
    derived_names = [p[0] for p in derived]
    detail = []
    missing = [n for n in base_names if n not in derived_names]
    added = [n for n in derived_names if n not in base_names]
    if missing:
        detail.append("無い: " + ", ".join(missing))
    if added:
        detail.append("足した: " + ", ".join(added))
    base_map = {p[0]: p for p in base}
    changed = [p[0] for p in derived if p[0] in base_map and base_map[p[0]] != p]
    if changed:
        detail.append("種類・既定値が違う: " + ", ".join(changed))
    if not detail:
        detail.append("並びが違う")
    return "、".join(detail)


def is_public_facing(cls, classes):
    """公開のクラスか、公開のクラスの祖先(``_ListMethods`` など)なら True。内部だけの補助クラスは比べない。"""
    if not cls.name.startswith("_"):
        return True
    return any(cls in other.ancestors() for other in classes if not other.name.startswith("_"))


def is_collection(cls):
    """複数形のクラス(要素を並べて持つクラス)かを返す。"""
    for current in [cls, *cls.ancestors()]:
        if current.name in COLLECTION_BASES:
            return True
        for item in current.node.body:
            if isinstance(item, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("item_class", "component_class") for t in item.targets):
                return True
    return False


def argument_names(params):
    """引数名の集まり(短縮名は元の名前に直す。可変長は除く)。"""
    return frozenset(ARGUMENT_ALIASES.get(p[0], p[0]) for p in params if p[1] in ("positional", "keyword"))


def split_union(text):
    """型の文字列を、括弧の外の ``|`` で分ける。"""
    parts, depth, current = [], 0, ""
    for char in text:
        if char in "[(":
            depth += 1
        elif char in "])":
            depth -= 1
        if char == "|" and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return [part.strip() for part in parts if part.strip()]


def type_categories(text):
    """docstringの型の文字列を、比べるための大まかな種類の集まりにする。何でも受けるならNone。"""
    categories = set()
    for part in split_union(text):
        head = part.split("[")[0].strip().split(".")[-1]
        if head in ("None", ""):
            continue
        if head in ("object", "Any"):
            return None
        categories.add(TYPE_CATEGORIES.get(head, "object"))
    return frozenset(categories)


def documented_types(doc):
    """``Args:`` の ``名前 (型):`` を読み、名前から型の文字列への対応を返す。"""
    result = {}
    inside = False
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped == "Args:":
            inside = True
            continue
        if not inside:
            continue
        if stripped in DOCSTRING_SECTIONS:
            break
        match = re.match(r"^\*{0,2}([A-Za-z_]\w*) \(", stripped)
        if not match:
            continue
        depth, start = 0, match.end() - 1
        for index in range(start, len(stripped)):
            if stripped[index] == "(":
                depth += 1
            elif stripped[index] == ")":
                depth -= 1
                if depth == 0:
                    if stripped[index + 1 : index + 2] == ":":
                        result[match.group(1)] = stripped[start + 1 : index]
                    break
    return result


def allowance_line(key):
    """許可表の項目が書いてある、このファイルの行番号を返す(見つからなければ1)。"""
    for number, line in enumerate(Path(__file__).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip().startswith(f'"{key}"') or line.strip().startswith(f"'{key}'"):
            return number
    return 1


def check_overrides(classes, violations):
    """上書きは基底と同じ引数か(足すだけは許す)を調べる(L090)。"""
    used = set()
    for cls in classes:
        if not is_public_facing(cls, classes):
            continue
        for method, (kind, func) in cls.methods.items():
            if method.startswith("_") and method not in COMPARED_DUNDERS:
                continue
            for base in cls.nearest_definers(method):
                base_kind, base_func = base.methods[method]
                key = cls.label(method)
                if base_kind != kind:
                    detail = f"種類が違う({base_kind} → {kind})"
                else:
                    base_params = signature_of(base_kind, base_func)
                    params = signature_of(kind, func)
                    if params == base_params or is_extension(base_params, params):
                        continue
                    detail = signature_difference(base_params, params)
                if key in OVERRIDE_ALLOWED:
                    used.add(key)
                    continue
                violations.append(
                    Violation(
                        cls.path, func.lineno, "L090", f"{key} の引数が基底 {base.label(method)} と違う({detail})。揃えるか、OVERRIDE_ALLOWED に理由を書く"
                    )
                )
    for key in OVERRIDE_ALLOWED:
        if key not in used:
            violations.append(
                Violation(Path(__file__), allowance_line(key), "L096", f"OVERRIDE_ALLOWED の {key} は、もう基底と違いが無い(または無い名前)。表から消す")
            )


def check_siblings(classes, violations):
    """親子でないクラスどうしで、同じ名前の公開メソッドの引数名が同じかを調べる(L094)。"""
    definers = collections.defaultdict(list)
    for cls in classes:
        if not is_public_facing(cls, classes):
            continue
        for method, (kind, _func) in cls.methods.items():
            if method.startswith("_") or kind == "property":
                continue
            definers[method].append(cls)
    used = collections.defaultdict(set)
    for method, owners in sorted(definers.items()):
        roots = [cls for cls in owners if not any(other in cls.ancestors() for other in owners if other is not cls)]
        allowed = SIBLING_ALLOWED.get(method, {})
        for group in (False, True):
            members = [cls for cls in roots if is_collection(cls) == group]
            if len(members) < 2:
                continue
            names = {cls: argument_names(signature_of(*cls.methods[method])) for cls in members}
            if "*" in allowed:
                if len(set(names.values())) > 1:
                    used[method].add("*")
                continue
            reference = [cls for cls in members if cls.name not in allowed]
            reference_sets = {names[cls] for cls in reference}
            for cls in members:
                if cls.name in allowed and (any(names[cls] != s for s in reference_sets) or (not reference_sets and len(set(names.values())) > 1)):
                    used[method].add(cls.name)
            if len(reference_sets) > 1:
                groups = collections.defaultdict(list)
                for cls in reference:
                    groups[names[cls]].append(cls.name)
                text = " と ".join(
                    f"{'・'.join(sorted(owner))}({', '.join(sorted(args)) or 'なし'})"
                    for args, owner in sorted(groups.items(), key=lambda item: sorted(item[1]))
                )
                first = reference[0]
                violations.append(
                    Violation(first.path, first.methods[method][1].lineno, "L094", f"{method}: {text} の引数名が違う。揃えるか、SIBLING_ALLOWED に理由を書く")
                )
    for method, entries in SIBLING_ALLOWED.items():
        for owner in entries:
            if owner not in used.get(method, ()):
                violations.append(
                    Violation(
                        Path(__file__),
                        allowance_line(method),
                        "L096",
                        f"SIBLING_ALLOWED の {method}・{owner} は、もう引数名の違いが無い(または無い名前)。表から消す",
                    )
                )


def check_argument_types(classes, violations):
    """同じ名前の引数の型が、メソッドごとに違わないかを調べる(L095。情報)。"""
    usages = collections.defaultdict(list)
    for cls in classes:
        if not is_public_facing(cls, classes):
            continue
        for method, (kind, func) in cls.methods.items():
            if method.startswith("_") or kind == "property":
                continue
            for argument, text in documented_types(ast.get_docstring(func) or "").items():
                categories = type_categories(text)
                if categories:
                    usages[argument].append((cls, method, func, categories, text))
    used = set()
    for argument, entries in sorted(usages.items()):
        allowed = ARGUMENT_ALLOWED.get(argument, {})

        def is_allowed(cls, method, allowed=allowed, argument=argument):
            for key in (f"{cls.name}.{method}", f"{cls.name}.*"):
                if key in allowed:
                    used.add((argument, key))
                    return True
            return False

        clashes = [
            (a, b) for index, a in enumerate(entries) for b in entries[index + 1 :] if a[3].isdisjoint(b[3]) and not (is_allowed(*a[:2]) or is_allowed(*b[:2]))
        ]
        if clashes:
            a, b = clashes[0]
            violations.append(
                Violation(
                    a[0].path,
                    a[2].lineno,
                    "L095",
                    f"引数 {argument} の型が {a[0].label(a[1])}({a[4]}) と {b[0].label(b[1])}({b[4]}) で違う(ほか{len(clashes) - 1}組)。"
                    "名前を分けるか、ARGUMENT_ALLOWED に理由を書く",
                )
            )
    for argument, entries in ARGUMENT_ALLOWED.items():
        for key in entries:
            if (argument, key) not in used:
                violations.append(
                    Violation(
                        Path(__file__),
                        allowance_line(argument),
                        "L096",
                        f"ARGUMENT_ALLOWED の {argument}・{key} は、もう型の違いが無い(または無い名前)。表から消す",
                    )
                )


def check_package(root, files):
    """パッケージ全体を読んだ後に1回だけ行う検査(L090・L094〜L096)。"""
    violations = []
    classes = collect_classes(root, files)
    check_overrides(classes, violations)
    check_siblings(classes, violations)
    check_argument_types(classes, violations)
    violations.sort(key=lambda v: (relative(v.path), v.line))
    return violations


# ---------------------------------------------------------------- snapshot / compare


def digest(node):
    return hashlib.sha1(ast.dump(node).encode("utf-8")).hexdigest()[:16]


def import_bindings(stmt):
    """import が束縛する名前と参照先を、import 形式の違いを吸収した文字列で返す。"""
    bindings = []
    if isinstance(stmt, ast.Import):
        for alias in stmt.names:
            if alias.asname:
                bindings.append(f"{alias.asname}<-{alias.name}")
            else:
                bindings.append("{}<-import {}".format(alias.name.split(".")[0], alias.name))
        return bindings
    module = "." * stmt.level + (stmt.module or "")
    for alias in stmt.names:
        if not stmt.level and stmt.module in MAYA_PACKAGES and alias.name in MAYA_SUBMODULES:
            bindings.append(f"{alias.asname or alias.name}<-{stmt.module}.{alias.name}")
        else:
            bindings.append(f"{alias.asname or alias.name}<-{module}:{alias.name}")
    return bindings


def snapshot_source(src):
    functions = collections.defaultdict(list)
    classes = {}
    imports = []
    statements = []

    def visit_class(cls, prefix):
        header = copy.copy(cls)
        header.body = [ast.Pass()]
        qualname = prefix + cls.name
        classes[qualname] = {"header": digest(header), "members": sorted(digest(stmt) for stmt in cls.body)}
        for stmt in cls.body:
            if isinstance(stmt, FUNCTIONS):
                functions[qualname + "." + stmt.name].append(digest(stmt))
            elif isinstance(stmt, ast.ClassDef):
                visit_class(stmt, qualname + ".")

    for stmt in src.tree.body:
        if isinstance(stmt, IMPORTS):
            imports.extend(import_bindings(stmt))
        elif isinstance(stmt, FUNCTIONS):
            functions[stmt.name].append(digest(stmt))
        elif isinstance(stmt, ast.ClassDef):
            visit_class(stmt, "")
        else:
            statements.append(ast.dump(stmt))
    return {
        "functions": {name: sorted(values) for name, values in functions.items()},
        "classes": classes,
        "imports": sorted(imports),
        "statements": sorted(statements),
        "comments": sorted(tok.string for tok in src.tokens if tok.type == tokenize.COMMENT),
    }


def compare_snapshots(before, after):
    """差分の説明文の一覧を返す。"""
    messages = []
    for name in sorted(set(before["functions"]) | set(after["functions"])):
        old = before["functions"].get(name)
        new = after["functions"].get(name)
        if old is None:
            messages.append(f"関数が追加: {name}")
        elif new is None:
            messages.append(f"関数が削除: {name}")
        elif old != new:
            messages.append(f"関数の内容が変化: {name}")
    for name in sorted(set(before["classes"]) | set(after["classes"])):
        old = before["classes"].get(name)
        new = after["classes"].get(name)
        if old is None or new is None:
            messages.append("クラスの{}: {}".format("追加" if old is None else "削除", name))
            continue
        if old["header"] != new["header"]:
            messages.append(f"クラス宣言が変化: {name}")
        if old["members"] != new["members"]:
            messages.append("クラス直下の文が変化: {} ({} -> {} 件)".format(name, len(old["members"]), len(new["members"])))
    for label, key in (("import束縛", "imports"), ("モジュール文", "statements"), ("コメント", "comments")):
        old = collections.Counter(before[key])
        new = collections.Counter(after[key])
        messages.extend(f"{label}が削除: {item[:160]}" for item in sorted((old - new).elements()))
        messages.extend(f"{label}が追加: {item[:160]}" for item in sorted((new - old).elements()))
    return messages


# ---------------------------------------------------------------- outline / main


def outline(src):
    lines = []
    for cls in ast.walk(src.tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        lines.append(f"class {cls.name} (L{cls.lineno}-{cls.end_lineno})")
        try:
            members = classify_members(cls)
        except Unsupported as error:
            lines.append(f"  (skip: {error})")
            continue
        for member in members:
            label = CATEGORY_LABELS[member.category] if member.attach_to is None else "attached"
            decos = " ".join("@" + d for d in member.decorators)
            lines.append(f"  L{member.start:>5}-{member.end:<5} {label:<10} {member.name or type(member.node).__name__} {decos}".rstrip())
    return lines


def package_of(path):
    parts = relative(path).split("/")
    if parts[:2] == ["maya", "inhouse"]:
        return "/".join(parts[2:4]) if len(parts) > 4 else parts[2]
    return parts[0]


def _fix_wording(src):
    """文章の書き方を直したテキストを返す。"""
    return "\n".join(text_rules.fix_lines(src)) + "\n"


def format_text(path, text):
    """文章の書き方(L100〜L102・L104・L107〜L110)と、モジュール直下の関数の並び(L105・L106)を直したテキストを返す。

    Args:
        path (Path): 対象のファイル。
        text (str): 元のテキスト。

    Returns:
        str: 直した後のテキスト。構文が壊れる変更は捨てて、その手前までを返す。
    """
    for step in (_fix_wording, *[text_rules.fix_concatenations] * 3, text_rules.fix_function_order):
        fixed = step(Source(path, text))
        if fixed is None or fixed == text:
            continue
        try:
            ast.parse(fixed, filename=str(path))
        except SyntaxError:
            continue
        text = fixed
    return text


def format_files(files):
    """ファイルを :func:`format_text` で直して書き込む。

    Args:
        files (Iterable[Path]): 対象のファイル。

    Returns:
        list[Path]: 書き換えたファイル。
    """
    changed = []
    for path in files:
        text, eol, bom = read_source(path)
        fixed = format_text(path, text)
        if fixed != text:
            write_source(path, fixed, eol, bom)
            changed.append(path)
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="*", help="対象のファイル・ディレクトリ(既定: このテストを含むmlib)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="規則違反を一覧表示する")
    mode.add_argument("--fix", action="store_true", help="クラス内メンバーの並び替えを書き込む")
    mode.add_argument("--format", action="store_true", help="文章の書き方と関数の並びを直してから検査する")
    mode.add_argument("--snapshot", metavar="JSON", help="構造の要約を保存する")
    mode.add_argument("--compare", metavar="JSON", help="保存した要約と比較する")
    mode.add_argument("--outline", action="store_true", help="クラスのメンバー構成を表示する")
    mode.add_argument("--fix-asserts", choices=("TypeError", "ValueError"), help="選んだ入力assertを、指定した例外型のraiseへ変換する")
    mode.add_argument("--template-docstrings", action="store_true", help="docstringが無いdefへGoogle形式のテンプレートを挿入する")
    parser.add_argument("--line", action="append", type=int, dest="assert_lines", help="--fix-assertsで修正するL040の行番号(繰り返し指定可)")
    args = parser.parse_args(argv)
    if args.assert_lines and not args.fix_asserts:
        parser.error("--lineは--fix-assertsと組み合わせて指定してください")
    if args.fix_asserts:
        if len(args.paths) != 1 or not Path(args.paths[0]).is_file() or not args.assert_lines:
            parser.error("--fix-assertsには対象ファイル1つと--lineを指定してください")
        path = Path(args.paths[0]).resolve()
        source, eol, bom = load(path)
        try:
            fixed = rewrite_input_asserts(source, args.assert_lines, args.fix_asserts)
        except ValueError as error:
            print(f"修正中止: {error}", file=sys.stderr)
            return 1
        write_source(path, fixed, eol, bom)
        print(f"直した入力assert: {relative(path)} ({args.fix_asserts})")
        return 0
    if args.template_docstrings:
        if len(args.paths) != 1 or not Path(args.paths[0]).is_file():
            parser.error("--template-docstringsには対象ファイル1つを指定してください")
        path = Path(args.paths[0]).resolve()
        src, eol, bom = load(path)
        text, inserted = insert_docstring_templates(src)
        if not inserted:
            print(f"docstringが無いdefはありません: {relative(path)}")
            return 0
        write_source(path, text, eol, bom)
        print(f"入れたdocstringの雛形: {relative(path)} ({len(inserted)})")
        for name, lineno in inserted:
            print(f"  {lineno}: {name}")
        print(f"{TEMPLATE_MARK} を書き換えてから、_tools/format_mlib.bat で整形・検査してください(残りはL077に出ます)。")
        return 0
    targets = [Path(p).resolve() for p in args.paths] if args.paths else [PACKAGE_ROOT]
    files = list(iter_files(targets))
    if args.format:
        changed = format_files(files)
        for path in changed:
            print(f"formatted: {relative(path)}")
    if args.check or args.format:
        violations = []
        for path in files:
            violations.extend(check_source(load(path)[0]))
        if PACKAGE_ROOT in targets:
            # クラスの親をまたぐ検査は、mlib全体を読んだときだけ行う(一部のファイルでは親が見つからない)。
            violations.extend(check_package(PACKAGE_ROOT, files))
        for violation in violations:
            print(violation)
        counted = [v for v in violations if v.code not in INFORMATIONAL]
        per_code = collections.Counter(v.code for v in violations)
        per_package = collections.Counter(package_of(v.path) for v in counted)
        print(f"files: {len(files)}  violations: {len(counted)}  informational: {len(violations) - len(counted)}")
        print("by code: " + ", ".join(f"{code}={count}" for code, count in sorted(per_code.items())))
        print("by package: " + ", ".join(f"{name}={count}" for name, count in sorted(per_package.items())))
        return 1 if counted else 0
    if args.fix:
        changed = []
        for path in files:
            text, eol, bom = read_source(path)
            fixed = fix_text(path, text)
            if fixed != text:
                ast.parse(fixed, filename=str(path))
                write_source(path, fixed, eol, bom)
                changed.append(path)
        for path in changed:
            print(f"fixed: {relative(path)}")
        print(f"changed {len(changed)} / {len(files)} files")
        return 0
    if args.snapshot:
        data = {"files": {relative(path): snapshot_source(load(path)[0]) for path in files}}
        output = Path(args.snapshot)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"snapshot: {len(files)} files -> {output}")
        return 0
    if args.compare:
        before = json.loads(Path(args.compare).read_text(encoding="utf-8"))["files"]
        after = {relative(path): snapshot_source(load(path)[0]) for path in files}
        prefixes = tuple(relative(t) + "/" for t in targets if t.is_dir())
        differences = 0
        for name in sorted(set(before) | set(after)):
            if name not in after:
                if name.startswith(prefixes):
                    print(f"{name}: ファイルが無い")
                    differences += 1
                continue
            if name not in before:
                print(f"{name}: 要約に無いファイル")
                differences += 1
                continue
            messages = compare_snapshots(before[name], after[name])
            for message in messages:
                print(f"{name}: {message}")
            differences += len(messages)
        print(f"compared {len(after)} files, {differences} differences")
        return 1 if differences else 0
    for path in files:
        print(f"== {relative(path)}")
        for line in outline(load(path)[0]):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
