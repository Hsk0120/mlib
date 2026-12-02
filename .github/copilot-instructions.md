# mlib コーディングルール(GitHub Copilot 用)

mlib は `maya.api.OpenMaya`(API 2.0)を基盤にした Maya 用 Python ライブラリ。Node・Plug・Component・数学型と、
その隣接基盤(コマンド・共通処理・JSON 保存)を提供する。このファイルが「コードを書くときに守るルール」の正本。
個々の API の引数・戻り値・制限は各公開 API の docstring を正とする。

## 全体の原則

- リポジトリの直下がそのまま `mlib` パッケージ。テストは `__tests__/`、Sphinx 文書は `_docs/`、補助ツールは `_tools/`。
- 説明・作業報告・コメント・docstring・例外メッセージ・ログの文言は日本語(識別子は英字のまま)。
- Python 3.7(Maya 2022)で動く書き方にする(代入式 `:=`、`match`、`list[int]` 等の実行時の組込みジェネリクス、
  位置専用引数 `/`、`dict | dict` 等は使わない)。対象は Maya 2022〜2027。
- Qt 関連(PySide/PyQt/shiboken/qtpy 等)を import しない。Maya 標準 UI は利用側が cmds/mel で扱う。
- 独自の Maya プラグインを実装・同梱・自動ロードしない(`MPxCommand`・`MPxNode`・`MFnPlugin` による登録は
  Undo 対応やバージョン差の回避目的でも追加しない)。既存プラグインの状態照会・明示的なロード管理は可。
- 汎用 UI・設定ストア(OptionVar/Preferences)・専用 Color 型は本体へ追加しない。シーンのファイルの操作は `common/scene.py` の `Scene`(`pathlib.Path` の派生。照会・新規・開く・保存・インポート・リファレンス・書き出し)に置く。Path の `open()` などの名前は上書きしない(シーンを開くのは `openFile`)。
- 旧名の互換別名・互換ファイルは残さない。改名したら使用側・テスト・docstring・Sphinx を同時に更新する。
- 同じ処理の別名を増やさない。正式な入口へ集約する。
- **コミットの前に、必ず `_tools/format_mlib.bat --check --no-pause` を実行し、最後の行が `[OK]` であることを確かめる。**
  `[NG]` のままコミットしない(`_tools/format_mlib.bat --no-pause` で直せるものを直し、残りは手で直してからもう一度 `--check`)。
  コミット前のフックは置かない(ユーザー指定)ので、この確認はエージェントと人が毎回自分で行う。テストの前後・小さな修正でも省かない。
- 版番号は `_version.py` の `__version__` だけに書く(`__init__.py` はそこから import する。`__all__` に入れない)。
- 文書の紹介文(`_docs/source/whymlib.rst`)で比較に挙げる他のライブラリの名前は、紹介文だけに書く。コード・コメント・docstring・
  例外メッセージ・テスト・ほかの文書・ファイル名・コミットメッセージには書かない(このファイルにも書かない。
  `noMaya/test_mlib_wording.py` が検査する)。他のライブラリで使われる名前への案内は「maya.cmdsやほかのライブラリの名前」のように書く。

## 2026-11-19の未対応候補に限る例外

ユーザーの採否回答A〜Fにより、以下の範囲を検証・実装対象とする。実装済み・動作保証とは扱わず、
既存API全体のUndo・fast・API 2.0方針へ一般化しない。独自MayaプラグインとUndo設定の変更は禁止のまま。

- A: API 2.0に入口がなかった次の機能に限りAPI 1.0併用も許可する。DG計測の全体設定、DAGのactive/dormant/hilite色・hilite色使用状態・描画overrideの色/有効/参照/テンプレート状態、groupIdからの所属、カメラの非正規化near/farクリップ平面、Meshの重複点検査設定の照会、BlendShapeの履歴位置、Lambertの特殊な屈折色の取得/設定。Maya版ごとの同等性・型/値の境界・保持期間を検証する。
- B: カメラの視点コピー/一括姿勢/注視点変更、コンポーネント基準のピボット中央化、スキン強制正規化は、通常Undoの代替経路に加え、Undoなしを明示した限定APIも検討できる。単にUndoチャンクで囲んで復元可能と説明しない。
- C: NURBS曲面のUV割当/一括割当/解除と、共有法線番号を維持したMeshの法線配列更新は、検証できたものをfast=True専用で追加できる。fast省略/Falseは更新前に拒否し、ヒストリ等の未対応条件も更新前に拒否する。
- D: スキンのジョイント移動モード、Referenceのロック/解除/編集履歴削除は、Undo対象外と明示した専用操作として検証・実装する。特に編集履歴削除の保存内容への影響を説明する。cmdsの呼出しをfastと呼び替えない。
- E: BlendShapeのトポロジー/UV基準の対称編集は、既存mirrorTarget(flip=Trueを含む)の操作時指定として検証する。省略時のobject空間の動作を維持する。通常Undoが成立しない場合もUndoなしの限定版を検討できる。単独のsymmetry設定setterを形だけ追加しない。
- F: カーブのノット削除とカメラのクリップ状態照会は、API 1.0も含む代替経路を再検証する。結果が正しくない入口は公開しない。同じ意味なら既存APIへ集約し、解決できなければ理由付きで未対応とする。

BはカメラのsetView/copyViewFrom/setPoint(視点・注視点)をfast=True専用、ピボット中央化と強制正規化を通常Undo対応として実装する。EはmirrorTarget(flip=Trueを含む)のsymmetrySpace/symmetryEdgeでtopologyに対応し、object既定を維持する。API 1.0併用の明示許可はA/Fに限定する。
通常Undoなしの操作はdocstringとテストで区別する。既存APIの省略時動作や返却を変更しない。

2026-11-20の追加回答により、NurbsCurve.removeKnotは形状が変わり得る標準EP削除として限定実装する。
NurbsSurface.clearUVDataは同じShapeへの形状データ書き戻しで明示UVを消し、通常Undoに対応させる。
どちらも対応条件を更新前に検査し、Shapeの削除・再作成や独自補正は行わない。
既存setUVDataのfast専用仕様は維持する。BlendShapeのUV基準対称編集は再現例が得られるまで未対応として保留する。

## Maya2027標準Skin Tools

- ngSkinTools2を基盤とする標準Skin Toolsとの連携は本体の対応範囲に残す(2026-11-30のユーザー指定)。
- レイヤーの保存・復元では、ウェイト・mask/DQ・親子関係・ミラー効果・レイヤー別ロックを保持する。
- 合成結果だけを書き換える通常のウェイト編集は、レイヤーがある場合に更新前に拒否する。
  選択中のレイヤーを暗黙の書込先にせず、ベイクやレイヤー削除も自動では行わない。
- Maya2027の検証は標準同梱プラグインとPython APIを優先する。旧版の別途導入された版と区別する。

## パッケージ構成と責務

| 場所 | 責務 |
| --- | --- |
| `cmds/` | Maya コマンド相当の関数(1関数1ファイル、関数名とファイル名は同じ。同じ種類のものを作る複数のコマンドは `kind` で選ぶ1つの関数) |
| `nodes/` | Node ラッパー(Maya の nodeType ごと)と複数形 `Nodes` 等 |
| `plugs/` | Plug ラッパー(アトリビュートの型ごと)と `Plugs` |
| `components/` | Mesh・NurbsCurve・NurbsSurface・Lattice のコンポーネント(単数/複数) |
| `maths/` | om2 を継承した数学型と `easing`(標準 `math` のみ) |
| `common/` | 選択・名前空間・参照関係・単位・プラグイン導入状態・イベント・遅延実行・汎用計算の型 |
| `core/` | 共通基底 `Object`・型登録 `NodeRegistry`・reload・拡張管理・編集基盤(`fastWrite`・`nodeEdit`・`geometryEdit`・`attributeEdit` 等) |
| `json/` | シーンのデータの JSON 保存・復元の部品(codec・file・参照・名前の対応付け・`ValidationReport`) |
| `logger.py` | 横断的な診断ログ・通知 |
| `decorator.py` | デコレーター・コンテキストマネージャーと、fast/safe・フラグ正規化・Undo 文脈の内部補助 |
| `util.py` | クラスに属さない小さな汎用関数と中立な値処理(標準ライブラリだけを import) |
| `_docs/` | Sphinx 文書 |

- `common` は直下へ置き、領域別のサブフォルダを作らない。`core` も通常の実行パッケージで、フォルダ名で公開/非公開を区分しない。
- 公開/非公開は明示 import・`__all__`・文書で示し、集約した内部補助は先頭 `_` で示す。`core` の全関数を正式 API にしない。
- `util.__all__` は `legalizeName`・`measure`・`mirrorArguments` の3件。util から Node/Plug/core/decorator を import しない。
- `decorator.__all__` は `undoChunk`・`undoTransaction`・`nativeUnits`・`preservedSelection`・`preservedSkinShape`・`viewportOff`。
- `Object`(`core/object.py`)は単数の `Node`・`Plug`・`Component` の共通基底。`from mlib.core.object import Object` で取得し、
  ルートへ再公開しない。数学値・複数形コレクション・保存データは `Object` の派生にしない。
- 拡張管理の正式入口は `from mlib.core import extensions`(ルートへ再公開しない)。
- クラスに関係する処理はそのクラスのメソッドへ置く。nodes/plugs/components に補助関数だけのファイルを増やさない。
- Maya 依存の有無は責務分離の基準にしない。対象に固有の取得・計算・更新は同じクラスに置く。

### 共通ヘルパーの置き場

| 置き場 | 主な内部ヘルパー |
| --- | --- |
| `decorator.py` | `_require_bool`・`_pick_alias`・`_merge_flags`・`_validated_flags`・`_edit_context`・`_undo_recording` |
| `util.py` | `_UNSET`・`_ArgumentError`・`_world_space`・`_finite`・`_finite_vector`・`_checked_tolerance`・`_checked_index`・`_mirror_axis`・`_angle_unit`・`_time_unit` |
| `core/object.py` | `_exists`・`_selection_plug`・`_selection_component` |
| `core/fastWrite.py` | `require_supported_type`・`require_writable`・`require_range`・`set_plug`・`set_attr`・`prepare_data` |
| `core/nodeEdit.py` | `require_editable`・`check_deletion` |
| `nodes/node.py` | `Node._from_name`・`Node._require_valid`・`Node._input_name`・`Nodes._resolve_inputs` |

- 単位変換の境界は `core.attributeType._convert_units`、型継承照会とそのキャッシュは `core.registry` に集約する。

## 命名

| 対象 | 規則 | 例 |
| --- | --- | --- |
| クラス | PascalCase | `SkinCluster`・`EulerRotate` |
| 公開関数・メソッド・プロパティ | lowerCamelCase | `getMatrix()`・`orderName` |
| 公開の独自引数 | lowerCamelCase。Maya のフラグと同名ならその表記 | `worldSpace`・`uiUnits`・`transferToParent` |
| 内部関数・内部メソッド・ローカル変数 | snake_case | `_resolve_input`・`namespace_map` |
| core 層の関数 | snake_case | `set_positions`・`require_writable` |
| 定数(実行中に変わらない値) | UPPER_SNAKE_CASE、説明は `#:`。一覧は tuple、集合は frozenset | `LOAD_FAILED`・`_SPACE_KEYWORDS` |
| モジュールの状態・キャッシュ(実行中に変わる値) | snake_case | `_states`・`_om2_types` |
| 型・クラスの別名 | PascalCase | `_MVector = om2.MVector` |
| Maya コマンドのファイル | Maya と同じ camelCase | `cmds/createNode.py` |
| Maya ノードのファイル | nodeType と同じ表記 | `skinCluster.py`・`animCurveTL.py` |
| その他のファイル | lowerCamelCase | `scriptJobs.py`・`multiPlug.py` |
| パッケージ | 小文字 | `nodes`・`common` |

- 公開引数は `_tools/check_mlib_arguments.py` と noMaya テストで検査する。操作別に採用した改名は同ツールの `PARAMETER_RENAMES` に登録し、フォーマッターで定義・参照・docstringを補正する。利用側のキーワード・例・型スタブも同じ変更で更新する。`*args`/`**kwargs` と既存の登録プロトコル(`NodeRegistry`・`reload_package` 等)は対象外。
- 関数・メソッド・プロパティ・クラスの名前は `check_mlib_layout.py` の L053 が検査する。公開の名前の形(lowerCamelCase・PascalCase)を問うのは
  `core` と先頭が `_` のモジュール・クラスの外だけで、関数の中で定義した関数は対象外。先頭が `_` の関数・メソッドは、どこでも snake_case。
- モジュール直下の名前は L054 が検査する。大文字の名前を list・set で書かない。関数の中で書き足す(`NAME[key] = ...`・`NAME.append(...)` 等)か
  `global` で代入する名前は、実行中に変わる状態なので小文字にする。読み込み時にモジュール直下で組み立てるだけの表は定数として大文字のまま。
- om2 から継承・オーバーライドする名前、Python の特殊メソッド、`dump`/`load` 等の標準 API 名は維持する。
- 動詞: `get`/`set` は値の取得・設定、`is`/`has` は判定、`create`/`add`/`remove` は作成・追加・除外。
  独自の取得は `getName()`・`getChildren()` のように `get` を付ける。判定は正式な `isX` に一本化する(is 省略入口は作らない)。
- シーン照会には get を付ける(`getNumVertices`・`getPoints`)。数学演算・保持値のプロパティ・om2 標準名は一律 get 化しない。
- 型変換は `as` 接頭辞。コピーを返す数学操作は `inverse`/`normal`/`mirror`、自身の更新は om2 から継承した名前(`invertIt`・`normalize()` など)だけで、独自の「…It」は置かない(`v = v.unit()` のようにコピーを受け取る)。
- 変換は Maya の表記に揃える: `Translate`/`EulerRotate`/`Scale`/`Shear`、`getTranslation`/`setTranslation`・`getRotate`/`setRotate`・
  `getScale`/`setScale`・`getShear`/`setShear`。`getT`・`getQ` 等の短縮アクセサーは作らない。
- アトリビュートを扱うメソッド名は `Attr`/`Attrs`。子クラスで基底メソッドと同名の別機能を公開しない。
- 状態の切替は `setVisibility(state)`・`setLocked(state)`・`setMuted(state)` の形。排他的な選択は `mode=` で指定する。
- 名前の取得は `getName()`(最短一意名)/`getName(full=True)`(完全パス。Node・Plug・コンポーネントで同じ。複数形は `getNames(full=True)`)。生 API 取得は `mnode()`・`mpath()`・`mplug()`、
  function set は `mfn()`(毎回新規の最も具体的な MFn)。

### 内部名の規則

- 検証(例外を送出)は `_require_<条件>`。bool を返す判定は `_is_*`/`_has_*`。検査済みの値を返す検証は `_validated_*`。
  例外を送出する `_validate_*`・`_check_*` は新規に作らない(既存の登録プロトコル名 `Nodes._validate_inputs` 等は維持)。
- 変換・解決は `_resolve_<対象>`(`_as_*`・`_coerce_*` は使わない)。
- 書込みの実装分岐は `_<method>_fast` / `_<method>_cmds`(`_direct`・`_fast_xxx` は使わない)。
- function set の取得は `_<kind>_fn`(`_dependency_fn`・`_geometry_fn`)。`om2.MFnDependencyNode(self.mnode())` を直接書かない。
- 内部専用の引数は先頭 `_`(`_fn=None`)。公開 def には置かない。
- 略語を使わず完全語にする(`_influence_index`・`_all_vertices`)。
- 入力の名前解決は `Node._from_name`・`Node._input_name`・`Nodes._resolve_inputs` を使い、`Node(n)` で二重解決しない。
  cmds へ渡す名前は DAG ノードでは完全パス。mlib の中では引数の検査を省くため `_full_name()`(Node・Plug・Component)を直接呼ぶ。

## メソッドとプロパティ

- Maya へ問い合わせる操作はメソッド、オブジェクトが保持する値はプロパティ。シーン更新は明示的なメソッドで行う。
- 公開メソッドを増やしすぎない。アトリビュート1つを読み書きするだけ・om2 の値を1つ返すだけの専用メソッドは、利用側で使うものだけを置く。
  それ以外は `node.getPlug("x").get()`/`set()`(enum は `Plug.getEnumNames(current=True)` と Maya のフィールド名の `Plug.set("Divide")`)や `mfn()` で書く。
  似たメソッドは、違いをキーワード専用の引数で選ぶ1つにまとめる。
- 計算ノード(`multiplyDivide`・`plusMinusAverage`・`condition`・`decomposeMatrix` など27型)のクラスは、型の選択と `isinstance` のために置き、専用メソッドは持たない。

| 対象 | 形式 | 例 |
| --- | --- | --- |
| Maya の現在の状態・名前・アトリビュート情報 | メソッド | `node.getName(full=True)`・`plug.isLocked()` |
| 評価済みの座標など | メソッド | `vertex.getPosition()`・`mesh.getNumVertices()` |
| Maya の状態の変更 | 明示的なメソッド | `plug.set(value)`・`node.rename(name)` |
| 保持している参照・番号 | プロパティ | `component.shape`・`component.index` |
| 数学値の成分 | プロパティ/フィールド | `vector.x`・`matrix.translate` |

- 引数が無い・軽い・戻り値が数値という理由だけでプロパティにしない。内部でキャッシュしていても現在のシーン状態ならメソッド。
- プロパティの getter で Maya への問い合わせ・ノード作成・シーン更新を行わない。
- シーン編集用の property setter は追加しない(数学型のローカル値の setter は可)。
- 例外: `node.tx` は `node.getPlug("tx")` の省略アクセスで、`node.tx = 10` は `getPlug("tx").set(10)` と同じ書込み(Undo あり、角度は度)。
  Maya アトリビュートの無い名前への代入は AttributeError(Node のインスタンスへ任意の Python 属性を足さない)。
- 戻り値の決まり(メソッドごとに変えない):
  - 既にあるものを書き換えるメソッド(`set*`・`rename`・`setParent`・`reset`・`addMembers`・`removeKey` など)は値を返さない
    (docstring は `None: 値を返さない。`)。自身を返さないので、つなげて書かず1行ずつ書く。複数形の明示メソッドと `sort` も同じ。
  - 例外は、計算だけをして値を返す指定(`get=True` は数学型)、`safe=True` の失敗数(`Plug.set`)、`Plug.setIfChanged` の bool。
  - 新しく作ったもの・相手を返すメソッドはそのオブジェクトを返す(`Node.addAttr()` は Plug、`Plug.connect()` は実際の接続先、
    `Joint.mirror()` は新しいルート、`resetAttrs()` は戻した Plugs)。
  - 名前(str)ではなく mlib のオブジェクトを返す。str を返すのは、名前そのものを聞くメソッド(`getName`・`getNames` など)、
    列挙の値(`getRotateOrder`・`getOperation` など)、ファイルパス、もう存在しないものの名前(`Transform.deleteConstraints`)だけ。
  - 一覧は list でなく複数形のクラスで返す: ノードは `Nodes`(要素が Joint と決まっていれば `Joints`、SkinCluster なら `SkinClusters`)、
    アトリビュートは `Plugs`、コンポーネントは `Vertices` など。docstring の型は `Nodes[Shape]` のように要素の型を書く。
    list のままにするのは、種類が混ざるもの(`ObjectSet.getMembers` など)・組の並び(`asPair`)・None を含む並び・ノード以外(Namespace・Plugin など)。
    戻り値は `Nodes._wrap(items)`・`Plugs._from_plugs(items)` で作る(解決と検査をやり直さない)。
  - 角度の3成分を返す get は `EulerRotate`(rad。`unit` 引数は置かない。度は `.asDegrees()`)、位置は `Translate`/`Vector`、スケールは `Scale`。
    回転ではない単独の角度(画角・リミット・キーの値・アトリビュートの値)は、数値と `unit` 引数(既定は度)で受け渡しする
    (`Plug.get`・`Camera.getFieldOfView`・`Transform.getLimits`・`Keyframe.getValue` など)。
    set は3つの数値(角度は度が既定、`unit="rad"` 可)と、その数学型の両方を受ける。

## cmds と OpenMaya の使い分け

- 読み取り・内部の照会・数値計算は om2 を基本とする。読み取りに `fast` を要求しない。
- 書き込みの通常経路は Undo 可能な `maya.cmds`。対応する `fast=True` は om2 による Undo なしの直接更新。
- `fast` は通常経路より実際に速くなる書き込みにだけ付ける。速くならない(約1.1倍以下)ものには付けず、
  docstring に「fast引数は持たない(理由)」と書く。1回の cmds で全体を処理するもの・om2 に同等機能が無いものも同様。
- `fast` は検証を省く指定ではない。入力検証・例外型・単位・戻り値の意味は通常経路と同じ。
- fast で扱えない操作・フラグは変更前に `NotImplementedError` で拒否する。Undo のグローバル設定変更や独自プラグインで補わない。
- 複数の om2 操作は1つの modifier に積んで `doIt` を1回にする。DAG 削除と DG 操作を同じ modifier に混在させない。
- 生の `om2.MPlug` 等は削除を検出できないので、削除操作をまたいで保持しない。有効性を確かめられる mlib のオブジェクトを保持する。
- cmds→om2 の読み取り置換は `__tests__/inMaya/integration/test_parity_cmds.py` に cmds の生値との突き合わせを同時に追加し、
  一致しないものは cmds に戻す。om2 に対応 API が無い照会(`attributeName -nice`・`nodeType` の継承照会・`ls` の検索と並び順・
  `referenceQuery` の edit 系・`keyTangent -g`・環境系)は cmds のまま。

### fast の定型

```python
def setFoo(self, value, *, fast=False):
    _require_bool(fast, "fast")
    with _edit_context("mlibTransformSetFoo", fast):
        target = self._resolve_foo(value)   # 対象解決・検証は with の内側に1回だけ
        if fast:
            self._set_foo_fast(target)
        else:
            self._set_foo_cmds(target)
    return self
```

- 署名は `*, fast=False` を keyword-only の先頭に置く。本体の冒頭で `_require_bool(fast, "fast")`(委譲型でも省かない)。
- Undo 文脈は `with _edit_context("mlib<Class><Method>", fast):`(fast なら nullcontext、通常は `undoChunk`)。
- `undoTransaction`(`transaction=True`)は Undo 無効時に拒否する必要がある構築処理だけに使い、理由コメントを付ける。
- 内側の更新先へは `fast=fast` を明示的に渡す。呼出元の状態で `fast` を上書きしない。デコレーター・コンテキストで fast を切り替えない。
- Undo チャンク名はメソッドが `mlib<Class><Method>`(短縮しない。単数クラスは自身のクラス名)、モジュール関数が `mlib<Func>`
  (`mlibCreateNode`・`mlibDelete`)。ドット区切りは使わない。

### Undo

- 通常の公開書き込みは1回の呼び出しを Undo 1回にまとめる(複数形・一括更新も1回)。
- `undoChunk` は例外時に先行更新を残す。自動ロールバックを意味しない。巻き戻しが必要なものは `undoTransaction`。
- 一括更新では、検証できる項目(対象名・所属・入力値)を更新前に全件検証する。
- 2026-11-14のユーザー指定により、Mayaのコマンドを1回だけ呼ぶ操作ではチャンクを開かない(1回のコマンドは、チャンクが無くても1回の Undo で戻る。
  `cmds.undoInfo` の3回の呼び出しを省くため)。`_edit_context(name, fast, single=True)` か、複数のコマンドになる場所だけの `undoChunk` で書く。
  対象は `Plug.set`・1件の `disconnect`・要素以外への `connect`・`setFlags`/`setLocked`・`setKey`・親を指定しない `createNode`・
  `Node.rename`・`Transform.setParent`/`setTranslation`/`setRotate`/`setQuaternion`/`setMatrix`(書くチャンネルが1つのとき)。
  Undo の表示名は Maya の既定になる。呼び出したメソッドと対象から表示名を作る処理は置かない(チャンク名は決めた名前をそのまま付ける)。
- 接続前の値を Undo へ記録する書き込み(`Plug.connect`)は、接続先がマルチアトリビュートの要素かその下のときだけ行う。
  それ以外は、接続の Undo で Maya が元の値へ戻す(Maya 2022〜2027で確認。`blendWeighted.input[n]` のような要素は値が0になる)。
- double2・double3 の通常の書き込みは、ロックや接続を前もって調べず、親への1回の `cmds.setAttr` を先に試す(`CompoundPlug._set_at_once`)。
  Maya が拒否したときだけ書き込めるかを調べ、これまでと同じ例外にする(Maya は親への書き込みを拒否するとき、どの子も変えない)。
  書き込めない定義(出力専用)は `setAttr` が拒否しないので、まとめた書き込みの対象にしない。
- `Node.addAttr` は、コマンドが1回で済む追加ではチャンクを開かない(子の追加・作った後の既定値・チャンネルボックスへの表示・
  プロキシの接続があるときだけ開く)。

### 書き込む前の検査(check)

- 2026-11-15のユーザー指定により、書き込む前の検査(値が有限か・書き込めるか)は既定では行わず、`check=True` を渡したときだけ行う。
  `safe` は「失敗を例外にせず数える」ままで、検査は足さない。fast でも既定では確かめない。
- `check` を持つのは、`Plug.set`、`Transform` の値の設定(`setMatrix`・`setTranslation` など)と `setParent`・`setPivot`・`centerPivot`、
  キーの設定(`AnimCurve`・`Keyframe`・`DrivenKey`)、`BlendShape` のデルタとウェイト、表示の設定(`setColor` など)、
  デフォーマーのウェイト、ポイントの書き込み(頂点・CV・`scaleGeometry`・`mirror`)、スキンのウェイト。
  fast の中で `require_writable` を呼ぶ処理を新しく書くときは、公開メソッドに `check=False` を足し、`check=True` のときだけ呼ぶ。
- 複数のコマンドで補償値まで書き換える通常の経路、構造を変える処理(インフルエンスの除去・頂点の並べ替え)、
  リファレンスやノードのロックの確認(`require_editable`)には `check` を付けず、これまでどおり変える前に確かめる。
- `MFnTransform` の設定はロックのある成分を例外にせず飛ばし、`MFnMesh.setPoints` などのまとめて書く関数はロックを見ない。
  `check=False` の fast では、ロックされた成分が書き換わったり、書かれずに残ったりすることを説明に書く。
- `check=True` では、どの子も書く前に `_require_finite_value` と `_require_writable` で確かめ、何も書かずに例外にする。
  複数のPlug・要素・ノード・形状へ書くメソッドも、`check=True` なら書く前に対象を全部確かめ、途中まで書かない(通常の経路と fast の両方)。
- `check=False` では Maya の拒否に任せる。OpenMaya の MPlug はロック・入力の接続があると理由の分からない文言で拒否するので、
  `fastWrite.set_plug` は拒否されたときだけ理由を調べて、これまでと同じ文言の例外にする。
- fast の範囲の検査(min/max・enum)は `check` に関係なく残す(MPlug は範囲外の値をそのまま書くため)。
- mlib が子ごとに書く経路は、`check` に関係なく子を書く前に全部の子を確かめる。
- fast の書き込みは `core/fastWrite.py` と各クラスの `_<method>_fast` に集め、公開メソッドから OpenMaya の書き込みを直接呼ばない
  (あとで fast を Undo に載せる拡張を検討できるようにするため)。

### 定義から決まる情報を覚える

- 静的アトリビュートは削除も改名もできないので、`Node.getPlug` は一度解決した名前(`[` を含まないもの)を
  ノードのオブジェクトごとに覚え、次からは覚えた情報で新しい Plug を作る(`Plug._static_entry`・`_from_static_entry`)。
  動的アトリビュートとエイリアスは覚えない。登録した型のクラスは覚えず、型名から毎回選ぶ。返す Plug は毎回新しいオブジェクト。
- 有効なノードから今取得した MPlug は `Plug._wrap_owned(node, mplug)` で包み、ノードが有効か・持ち主が合っているかの確認を省く
  (アトリビュートの有無と決まっていない論理番号は確かめる)。クラスの選択は `Plug._target_class` の1か所で行う。
- `Transform` は `MFnTransform` をノードごとに1つだけ作って持つ(`_transform_fn`)。function set は覚えてよいが、値は覚えない。
- 単位の種類(角度・距離・時間)は、function set を作らずアトリビュートの定義の apiType で見分ける(`_is_unit_attribute`・`_unit_kind`)。
  Plug は、値を読む関数・単位の種類・UI 単位へ変換する関数を初回だけ定義から選んで持つ。値そのものは覚えない。

## 例外と通知

- 公開 API の入力検証は `assert` を使わず、型付きの `raise` にする(テスト・内部整合性の assert は可)。

| 分類 | 例外型 | 対象 |
| --- | --- | --- |
| 型違い・別名競合・必須欠落 | `TypeError`(別名系は `util._ArgumentError`。TypeError の派生) | bool でない fast、長短名の同時指定、必須引数の不足、受け付けない入力型 |
| 値違い | `ValueError` | 空文字、範囲外、特異マトリクス、空集合、fast と無関係な非対応値 |
| シーンの状態 | `RuntimeError` | ロック、接続済み、参照、削除済み・無効ノード、不在 |
| 実装上の未対応 | `NotImplementedError` | fast 経路で扱えない操作・フラグ(変更前に拒否) |

- 「空でない文字列」の検証は、非 str を TypeError、空文字を ValueError に分ける。
- 文言は日本語の f-string(`+` 連結は不可)。引数名・型名・メソッド名・ノード型名などの識別子は英字のまま書き、
  日本語との間に空白を入れない。括弧は半角 `()`。対象名は末尾に `: <_full_name() または plug.name()>`。
  用語は docstring と同じ(アトリビュート・マルチアトリビュート・コンパウンドアトリビュート・マトリクス・コンストレイント・
  クォータニオン・リファレンス・インフルエンス等)。
  - 型違い `<arg>は<型>で指定してください`(`fastはboolで指定してください`)/ 値違い `<arg>は<条件>で指定してください` または `<条件>を指定してください`
  - 別名競合 `'<long>'と'<short>'は同時に指定できません` / 必須欠落 `必須の引数がありません: '<long>'`
  - 状態 `<対象>がロックされています|接続されています|リファレンスです: <名前>`、`無効な<type>のため、<動作>はできません`
    (`Node._require_valid(action)`。`action` は「名前の変更」「アトリビュートの取得」のような名詞句)
  - fast 非対応 `fastの<publicMethodName>は<条件>に対応していません`(公開メソッド名を書く)
  - 英語の文を残さない(`check_mlib_layout.py` の L060 が、日本語を含まない英語の文を報告する)。ログ(`logger.warning` 等)も日本語で書く。
- 名前を解決できない(存在しない・複数に一致)場合は最初の一致を返さず例外。名前変換の内部処理では、対応しない型は TypeError、
  空・削除済みは ValueError、解決できない文字列は RuntimeError。`Node(...)`/`mlib.getNode` の削除済みは RuntimeError のまま。
- アトリビュートが無い場合は `MissingAttributeError(AttributeError, RuntimeError)`、削除済みのアトリビュートは
  `DeletedAttributeError(ValueError, RuntimeError)`(どちらも `plugs/plug.py`)。
- Maya が範囲外の番号を黙って別の番号へ変換する場合も、読み替えずに例外にする。扱えないノード種別へ解決したら TypeError。
- 公開例外型の変更は破壊的変更。テストが `assertRaisesRegex` で文言を見ている箇所も同時に更新する。
- mlib 本体は例外を送出するだけで、同じ内容を `logger.error` で重ねて表示しない。通知して中断する利用側の入口は `logger.raiseWithNotify`。
- 捕捉して戻り値・検証結果へ変換する失敗に画面通知を足さない。広い `except` は拡張単位の隔離・後始末・再送出の境界だけ。
- ログは `mlib.logger` に集約し、`logger.warning("Failed: %s", error)` のように標準 logging の遅延書式へ渡す。
- Script Editor のエラー表示は mlib 内部のフレームを省く(`MLIB_FULL_TRACEBACK=1` で省略しない)。例外オブジェクト自体は変えない。

## 引数の規則

- mlib 独自メソッドは長名だけを持ち、通常の既定値を置く(`index=0` 等)。短縮名の別名・`_UNSET` の省略判定を追加しない。
- 短縮名の別名は Maya コマンドのフラグを受ける入口だけに置く: `cmds/` の関数(`ls`・`createNode`・`duplicate`・`select`・
  作成関数の Maya の短縮フラグ。`parent` の `p` は付けない)、`Node.addAttr`・`Transform.addConstraint`・`Transform.makeIdentity`・
  `Plug.setKey`・`DagNode.reorder`(`f/b/r`)、`getConnections` の `s/d/c/t/et/scn`、`Plug.connect/disconnect` の `f/l/na`。`delete` はフラグを受けない。
- 例外: `worldSpace` を受ける公開メソッドはすべて keyword-only の短縮名 `ws` も受ける(`test_world_space_has_short_alias` が検査)。

```python
def getFoo(self, worldSpace=_UNSET, *, ws=_UNSET):
    """..."""
    worldSpace = _pick_alias(worldSpace, ws, "worldSpace", "ws", default=False)
```

- 長短の選択は `_pick_alias(long, short, longName, shortName, default=_UNSET)` で行い、インラインの `is not _UNSET` 展開は書かない。
  `_UNSET` の定義は `util` だけで、False/None の明示指定と省略の区別にだけ使う。`**kwargs` で渡すフラグ群は `_merge_flags` でよい。
- 空間指定は `worldSpace=True/False`(True はワールド、False はローカル)。bool 検査は `util._world_space()` に一本化する。
  既定値は各メソッドの仕様を維持する。om2 の `MSpace` 引数は変えない。
- 内部関数へ渡すときも `fast`・`worldSpace` 等の同じ名前を使い、`world_space` のような別名を増やさない。
- ミラーの面を受ける引数は `plane`(`Joint.mirror`・`SkinCluster.mirrorWeights`。ミラー面 `"YZ"`/`"XZ"`/`"XY"` と反転軸 `"x"`/`"y"`/`"z"`・0/1/2 の両方を受ける)、
  反転軸を受ける引数は `axis`(数学型・形状の `mirror`)。解釈は `util._mirror_axis` に集約する(2026-11-26)。
- キーワード専用にする引数: `fast`・`check`・`safe`・`skipExisting`・`skipConnected`・`get`・`force`・`unlock`・`repair`・`unit`・`timeUnit`・`distanceUnit`・`type`(絞り込み)・`kind`・`what`・`index`・
  `geometryIndex`・`transferToParent`・`removeInfluence`・`influence`・`leaves`・`children`・`includeSelf`・`sortBy`・`asPair`・`asPlug`・`asNode`・`locked`/`keyable`/`channelBox`(`setAttrFlags`・`setFlags`)・
  `normalize`・`colorSet`・`uvSet`・`vertices`・`relative`・`add`・`mode`・`missing`・`zeroScaleOrient`・`aimAxis`/`upAxis`・
  `tolerance`(ノード・コンポーネントのメソッド。数学型の `isEquivalent(other, tolerance)` などは OpenMaya と同じ位置引数のまま)と、
  `getConnections` のフラグ全部。位置で受けるのは、必須の引数・最初の引数・`worldSpace`・`state` だけ(A008。2026-11-28)。以前の言い方では、そのメソッドの主な値(書き込む値・対象・`worldSpace`・`at`)だけ。
  同じ意味の引数を、メソッドによって位置引数とキーワード専用で分けない。
- オン・オフを受ける set の引数名は `state`、既定は True(`setLocked`・`setVisibility`・`setMuted`・
  `setShadingOverride`・`setSegmentScaleCompensate`・`setInfluenceLocked`・`Edge.setSmooth`)。
- `fast` を持つ値の書き込みは `check` も持つ(UV・頂点カラーのように、切り替える事前確認が無いものは除く)。
- 意味ごとに引数名を分ける(2026-11-16)。`safe=True` は「失敗しても例外にしない」だけに使う(`Plug.set` は失敗数を返す、
  Transform の set 系は書けるチャンネルだけ更新して値は返さない)。「すでに目的の状態なら何もしない」は `skipExisting=True`
  (`addAttr`・`connect`・`connectTo`・`setAlias`)、「接続があるノードは消さない」は `skipConnected=True`(`Node.delete`・`Joint.delete`・`Joints.delete`)。
  別の意味の指定を `safe` という名前で増やさない。
- 同じ名前の引数は、どのメソッドでも同じ働き・同じ種類の型・同じ受け方(位置かキーワード専用か)・同じ既定値と None の意味にする(2026-11-26)。
  同じ働きは mlib の中で1つの名前にする(Maya のフラグ名が割れていても1つ)。Maya のフラグをそのまま受ける入口(`cmds/` の作成関数・`addAttr`・
  `getConnections` の短縮名など)だけは Maya の名前のまま。
  - `force` は「障害があっても実行」だけ(`Scene`・`Plugin.unload`・`Plug.connect`・`Container.removeMembers`・`normalizeWeights` など Maya の意味)。
    ロックを外すのは `unlock`(`Plug.connect`・`disconnect`・`delete`。どれも既定 False で、`force=True` だけではロックを外さない。2026-11-27)、不正なウェイトを直してから処理するのは `repair`(`Joint.removeInfluence`・`Node.delete`・`SkinCluster.removeInfluences`)。
  - bool の引数に名詞を使わない: `getName(short=True)`・`ShadingEngine.getShader(asPlug=True)`・`Keyframe.getValue(readInput=True)`・`getMatrix(exclusive=True)`・
    `IkHandle.getJoints(tipOnly=True)`・`getColor`/`setColor(toShape=True)`・`getNormal(lockedOnly=True)`。
  - 末端は `leaves`、自身を含めるかは `includeSelf`(`getInstances` は True、`getChildren` は False)、組で返すのは `asPair`(`connections`・`c` は置かない)、接続の向きは `input`/`output`、
    子孫まで含めるのは `allDescendents`、並べる順は `sortBy`、距離の単位は `distanceUnit`(`unit` は角度)、ミラーの面は `plane`。
  - `remove`・`clear` は list の意味だけに使う。自身を消すのは `delete`(`Namespace.delete`・`Keyframe(s).delete`)、名前空間の中身を消すのは `Namespace.deleteNodes`、
    親の変更は `setParent`(`Namespace.setParent`)。
  - mlib 独自のメソッドに短縮名を置かない(`getMatrix` の `p`・`inv`、`getQuaternion` の `ra`・`r`・`jo` は消した)。短縮名は Maya のフラグを受ける入口と `ws` だけ。
- 上書き(オーバーライド)で引数・意味・戻り値を変えない(2026-11-26)。基底の引数をすべて同じ形で持ち、その種類だけの引数をキーワード専用・既定値つきで
  足すだけは許す(`Mesh.getShadingEngines(perFace=)`)。派生クラスだけで要る引数は、基底へ上げて揃える
  (`Node.delete(removeInfluence=, transferToParent=, repair=)` は Joint 以外では型の確認だけ)。対象を切り替える上書きは、基底の引数で選ぶ形にする
  (`DagNode.getSkinClusters(asInfluence=True)`)。
- 引数の表(2026-11-27): 2か所以上で使う引数名の決まり(働き・受け方・既定値・docstring の型・説明の決まり文句)は `_tools/check_mlib_arguments.py` の
  `ARGUMENTS` に1行ずつ書く(正本。上の「キーワード専用にする引数」の一覧もこの表が正)。`format_mlib.bat` の4番目の手順が、署名と docstring を表と比べる:
  - A001: キーワード専用と決めた名前を、既定値つきの位置引数で受けない(必須の主な値は位置でよい。例外は表の `kindAllowed` に理由)。
  - A002: 既定値は表と同じにする(種類ごとに違うものは `default=VARIES` と理由、1か所だけ違うものは `defaultAllowed` に理由)。
  - A003: bool の既定値を持つ引数は、`worldSpace`・`state` を除いてキーワード専用にする(`f(True, False)` と書けて読み違えるため)。
  - A008(2026-11-28): 既定値つきの引数は、maya.cmds のフラグと同じくキーワード専用にする。位置で渡せるのは、必須の引数・最初の引数(主な値)・
    `worldSpace`・`state` だけ(`createCurve(points, *, degree=3)`・`Matrix.compose(translate, *, rotate=, scale=, shear=)`・`setTranslation(value, worldSpace, *, at=2)`・
    `addAttr(longName, *, type=)`・`BlendShape.getTargetWeights(target, *, base=)`)。残すものは `POSITIONAL_ALLOWED` に理由を書く
    (om2 と同じ `isEquivalent(other, tolerance)`、list と同じ `Components.index(value, start, stop)`、主な値の組の `Plug.setRange(minimum, maximum)`・
    `SkinCluster.setWeights(joints, weights)`・`AnimCurve.addKey(input, value)`・`Components(shape, indices)` など)。
  - A016: 同じ名前の引数で、型の中身が同じなら並びも同じにする(`Node | str` と `str | Node` を混ぜない。`--fix` が多い方へ揃える)。
  - A004: 表に無い名前を、2か所以上で受け方・既定値を変えて使わない(表に足して決める)。A005: 使わなくなった表の行・許可は消す。
  - A010〜A013: docstring の型は既定値を含む(None・bool・数・str)、既定値つきの引数の説明には「既定は…。」を書く(Maya のフラグを番兵で受ける入口は除く)、
    `fast`・`check`・`safe`・`skipExisting`・`skipConnected` の説明は決まり文句で始め(その後へそのメソッドだけの説明を足す)、`ws` は決まり文句だけにする。
  - A014・A015: キーワード専用の引数は「その他 → `fast` → `check` → `safe` → 位置引数の短縮名(`ws` など)」の順(キーワード専用の引数の短縮名は元の名前の直後)、
    `Args:` は署名の順(短縮名は元の名前の直後、可変長は最後)。
  - `--check` を付けない `format_mlib.bat` は、動きを変えずに直せるもの(None の型・既定値の追記・決まり文句・型の書き方・並び)を書き込み、
    引数の一覧のページ(`_docs/source/arguments.rst`。A006 が古くないかを見る)を作り直す。位置引数をキーワード専用へ変える・既定値を変える・名前を変えるのは、
    呼び出し側が壊れるので自動では直さない。引数を足す前に `py -3 _tools/check_mlib_arguments.py --list <引数名>` で、同じ名前の使われ方を確かめる。
- 既定値の食い違いの決定(2026-11-27): 取得と設定でふつうの空間が分かれるもの・取り違えると結果が大きく違うものは、省けない引数にする
  (`Camera.getPoint`・`setPoint`・`getDirection` の `worldSpace`、`Transform.setRotateOrder` の `preserve`)。「指定なし」は `None` で書く
  (`createGroup(nodes=None)`・`createContainer(members=None)`・`Nodes(nodes=None)`・`Selection(items=None)`。空の並びも受ける)。
  オン・オフと別の操作は別のメソッドにする(`setNodeDgTimingEnabled(state=True)` と `resetDgTimer()`)。理由があって違うまま残す既定値は、
  `_tools/check_mlib_arguments.py` の表の `defaultAllowed`・`reason` に書いてある。
- 親子でないクラスの同じ名前の公開メソッドは引数名を揃える。対象が違って意味の無い引数は置かず、違いは `_tools/check_mlib_layout.py` の許可表に
  理由を書く: 上書きは `OVERRIDE_ALLOWED`(L090)、同じ名前の公開メソッドは `SIBLING_ALLOWED`(L094)、同じ名前の引数の型は `ARGUMENT_ALLOWED`
  (L095。情報)。もう違いの無い許可は L096 が報告するので消す。許可表に載せず別の名前にするのが先(同じ名前で意味が違うものを許可表で残さない)。
- 名前を変えたら互換の別名を残さず、`core/object.py` の `_MEMBER_HINTS`(消した名前の案内)と `_tools/generate_mlib_stubs.py` の `OVERLOADS`(引数で戻り値の型が変わるもの)も合わせる。
- 似た操作は、違いをキーワード専用の引数で選ぶ1つのメソッドにまとめる(2026-11-23)。既定値は、いちばんふつうの呼び方と同じ動きにする。
  種類を選ぶ引数で戻り値の型が変わってよい(`Face.getConnected(componentType="edge")`・`VertexFace.getNormal(lockedOnly=True)`。型スタブはオーバーロードで書く)。
  更新する対象が違う操作も、同じ種類の値ならフラグでまとめてよい(`setPosition(..., axis="x")`・`relative=True`・`each=True`)。
  壊し方(破壊性)・単位が違う操作と、向きが逆の変換(`Face.getPointAtUV`/`getUVAtPoint`)は別のメソッドにする。
- 基本のノードでの形(2026-11-24): 表示・非表示は `setVisibility(state)` だけ(`show`・`hide` は置かない。2026-10-26 の「両方残す」を改めた)。
  相対の変更は `setTranslation`・`setRotate`・`setScale`・`setShear` の `relative=True`(scale・shear は掛ける)、表示色は `getColor`/`setColor(outliner=)`、
  描画色は `getDrawColor(kind=)`、1つと全部は `getShape(all=True)`・`getParent(instances=True)`・`IkHandle.getJoints(tipOnly=True)`・`getGeometry(geometryIndex=)`、
  名前は `Node.getName(full=True | short=True, removeNamespace=)`(`full` と `short`・`removeNamespace` の同時指定は TypeError)、スキンは `getInfluences(locked=, unused=)`・
  `removeInfluences(joints | unused=True, requireAncestor=)`・`normalizeWeights(force=)`・`getMode`/`setMode(kind=)`・`getWeights`/`setWeights` の `vertex=`(頂点1つの辞書の形)。
  2つの形で既定が逆になる引数(`setWeights` の `normalize`)は、後から足した形(`vertex=`)では省けない引数にして、取り違えを TypeError にする。
  上書きで対象を切り替えない: インフルエンスとして使う skinCluster は `DagNode.getSkinClusters(asInfluence=True)`(以前の `Joint.getSkinClusters` をまとめた。2026-11-26)。
  兄弟クラスの同じ本体は、ミックスインでなく間に置く非公開の基底クラスへ上げる(`_InterpCacheConstraint`: `OrientConstraint`・`ParentConstraint` の `createCache`・`deleteCache`)。
  意味が通らない引数の組み合わせは TypeError にし、取り違えても黙って別の結果にならないようにする。
- 形状・デフォーマー・カメラ・リファレンス・アニメーションカーブでの形(2026-11-24):
  - 番号1つと並びは同じメソッドで受ける(`mesh.getVertices(3)` は Vertex、`getVertices([3])`・`getVertices()` は Vertices。`getEdges`・`getFaces`・`getUVs`・`getCVs`・`AnimCurve.getKeyframes` も同じ。
    `getVertex` のような単数の名前は置かない)。サーフェスの (u, v) は `getCVs([(u, v)])[0]`(`getCVs((u, v))` は通し番号2つのまま)。
  - 頂点ごとと面頂点ごとは `perFace=`(`getVertexNormals`・`getVertexColors`・`setVertexColors`・`getShadingEngines`)、法線のロックを調べるのは `lockedOnly=`、掛けるのは `locked=`
    (`getVertexNormals(perFaceVertex=True, lockedOnly=True)`・`setFaceVertexNormals(locked=)`。`VertexFace.getNormal(lockedOnly=)`・`setNormal(locked=)` と同じ形)、接線と従法線は `binormal=`。
  - UV セットとカラーセットは同じ7つのメソッド(`getSetNames`・`getCurrentSet`・`setCurrentSet`・`createSet`・`copySet`・`renameSet`・`deleteSet`)の `kind="uv"|"color"` で選ぶ(既定は UV セット。2026-11-26 に `color=True` から改めた)。
  - 取得する結果の種類を選ぶ引数は `resultType=`(Reference.getEditsは文字列の内容を選ぶため `resultKind=`)(`getAtParam(param, resultType="tangent")`・`Mesh.getClosestPoint(point, resultType="normal")`・`Reference.getEdits(resultKind="string")`)、対象の種類は `kind=`
    (`Camera.getPoint(kind="eye")`・`getDirection(kind="view")`・`getFrustum(kind="viewing")`・`getProjectionMatrix(kind="post")`・`Mesh.getSetNames(kind="color")`)、返すコンポーネントの種類は `type=`(`Mesh.getBorder(type="vertex")`)。
    その種類でしか使わない引数(`secondOrder`・`aimAxis`・`uvSet`・`apply…`)をほかの種類で渡すと TypeError。名前の検査は `util._require_choice`。
  - 主な値を2通りで受けるものは、どちらか1つだけを必須にする(`NurbsCurve.getParam(point=/length=)`・`Camera.setFocusDistance(near=/far=)`・`BlendShape.resetTargetVertices(vertices | tolerance=)`)。
    値を省くと別の操作になるもの(`AnimCurve.addKey(input)` は形を変えない挿入、`BlendShape.getTargetWeights()`・`setTargetWeights(None, w)` はベース、`NurbsCurve.getLength(param)` は始点からの長さ)は、その操作で使えない引数を TypeError にする。
  - 取得と設定で既定の種類が食い違うときは、設定側の種類を省けない引数にする(`Camera.setDirection(direction, kind="up")`)。
  - 点の位置は、メッシュ・カーブ・サーフェスとも `getPoints`・`setPoints`・`mirror`(`getCvPositions` は置かない)。3つは非公開の基底 `_ControlPointShape`(`nodes/controlPointShape.py`)の1つの定義で、
    種類ごとの違いは `_raw_points`・`_set_points`・`_point_components` と `_mirror_chunk` が持つ。Undo チャンク名は、まとめる前の名前を分岐でそのまま使う(値として決めたものなので変えない)。
  - まとめないもの: `NurbsCurve.removeKnot` と `reduceKnotMultiplicity`、`AnimCurve.addKeys` と `replaceKeys`(壊し方が違う)、`Camera.getFilmFrustum`(戻り値の意味が違うのに型が同じ)、
    `Reference.getCopyNumber` と `getCopyNumbers`(別の情報)、`Mesh.removeFaceVertexColors`。
  - カーブのキーの編集は `AnimCurve.addKey` と、`getKeyframes(indices | time=)` が返す `Keyframe`・`Keyframes` の `delete`・`move`・`getTangent`・`setTangent`・
    `isBreakdown`・`setBreakdown` に寄せる(2026-11-26。`AnimCurve` の番号を渡す `removeKey`・`moveKey`・`getTangent` などは置かない)。`AnimCurve` で呼ぶ `setKey`・`removeKey`・`moveKey` は
    `Node` と同じ意味(そのカーブのアトリビュートへのキー)。
- common・cmds・数学型での形(2026-11-24):
  - 同じ種類のものを作る複数の Maya コマンドは、作るものを必須の `kind` で選ぶ1つの作成関数にする(`createPoly("cube"|"sphere"|"cylinder"|"plane", ...)`・
    `createDeformer("cluster"|"lattice"|"wire", targets, ...)`)。`kind` より後(`createDeformer` は targets より後)はキーワード専用、その種類で使えない引数は TypeError、
    Undo チャンク名は種類ごとの元の名前のまま。型の違いだけなら bool の引数(`createContainer(dag=True)`)。`cmds.deformer(type=)` で作るほかのデフォーマーは扱わない(ValueError)。
  - 版は `getVersion(*, text=False)`(`text=True` は Maya の文字列そのまま)、比較は `Version.isAtLeast`(`v >= "1.2"` のような str との比較は足さない)。
    `PluginPackage.getVersion(*, loaded=False)`。ロード済みなら何もしないロードは `Plugin.load(skipExisting=True)`。
  - 時間の範囲は `Time.getRange(*, animation=False, selected=False)`・`setRange(start, end, *, animation=False)`。`setRange`・`setCurrent` は値を返さない。
  - UI の単位との変換は `convertDistance`・`convertAngle`・`convertTime` の片方の単位を None にして書く(`…ToUi`・`…FromUi`・`secondsPerFrame` は置かない)。
  - シーンの確認のイベント(`…Check`)も `Callbacks.addSceneCallback` で登録する(偽を返すと操作を止める)。
  - 数学型: om2 と同じ名前のメソッドは om2 と同じ動きのまま残し、mlib 独自の名前(`asCanonicalAxisAngle`・`safeLog`・`asUnitMatrix`・`unit` など)もまとめない。
    コンストラクターで同じことが書ける生成(`Matrix.identity`・`fromMMatrix`・`fromTransformation`、`Vector`・`EulerRotate` の `fromIterable`、`EulerRotate.fromDegrees`)は置かない
    (`Matrix()`・`Matrix(m)`・`EulerRotate(x, y, z, order, unit="deg")`)。成分だけのマトリクスは `Matrix.extract("translate"|"rotate"|"scale"|"3x3")`
    (om2 の `asMatrix`・`asRotateMatrix` と紛れない名前)、距離の2乗は `distanceTo(squared=True)`、対話のセッションかは `not Environment.isBatch()`。

## 単位

- オブジェクト層: 距離 cm、角度の数値は度、時間の数値は現在の UI 時間単位のフレーム。数学層は om2 の概念(角度 rad)。コマンド層は maya.cmds の単位・フラグ。
- 角度の数値を受け渡す公開 API は `unit="deg"|"rad"`(既定は度)、時間は `timeUnit="frame"|"sec"`(既定はフレーム)を別の引数で受ける。
  単位名を逆の引数へ渡したら正しい引数名を示す ValueError。`uiUnits=True` は UI 単位で、`unit`/`timeUnit` と同時指定は ValueError。
- `EulerRotate`・`Quaternion`・`MTime`・`MAngle` は値自身が単位を持つので換算しない。数学型の生成は既定 rad(`unit="deg"` で度)。
- 内部は rad で計算し、公開境界で一度だけ換算する(通常・fast・safe で同じ)。fast は同じ内部単位の値を om2 へ直接渡す。
- `Plug.get()` の既定はオブジェクト層の単位(角度は度・距離は cm・時間は UI 時間単位のフレーム。`unit="rad"`・`timeUnit="sec"` で変える)、`get(uiUnits=True)` で UI 単位。Maya コマンド自体の単位解釈の例外(`addAttr` の範囲は内部単位等)に注意し、全コマンドへ UI 単位変換を機械的に当てない。
- 形状の作成関数の大きさは cm(UI 単位に依存しない)。

## 公開名と型の登録

- 公開名は所属パッケージの `__init__.py` に通常の import と `__all__` で明示する。ファイルを置くだけでは公開されない。
  クラスの走査・登録デコレーター・実行時の注入は使わない。漏れを実行時に黙って補わない。
- `common` は初期化順と reload のため遅延公開の `_exports` と `if TYPE_CHECKING:` を更新する。
- Node/Plug の型対応は `nodes/__init__.py`・`plugs/__init__.py` の `_WRAPPER_CLASSES`(Maya 型名 → クラス)に宣言する。
  `"constraint"` は `Constraint` として登録し、`"node"` は登録しない。
- ルートの `__getattr__` が `nodes`・`plugs`・`components`・`maths`・`common` の `__all__` にあるクラスを `mlib.Joint` のように
  毎回所属パッケージから返す(推奨の書き方)。ルートへ import して保持しない。名前が重なればルート→nodes→plugs→components→maths→common→生成クラスの順。
  定数・関数・`Object` は対象外。ルートの `__all__` は `_names + sorted(_classes)`。
- コマンドの追加は `cmds/__init__.py` とルート `__init__.py` の両方の import と `__all__`(`_names`)へ足す。
- 追加・削除後は `_tools/check_mlib_exports.py`(`_tools/format_mlib.bat` に含まれる)を通す。
- `mlib.reload()` は依存順に再読み込みする。reload 後は保持中の Node/Plug・クラス・生成クラスを取り直す。改名・移動は reload 後も廃止名が残らないことを確かめる。

### 動的クラス

- `_WRAPPER_CLASSES` に無い nodeType は要求時にクラスを生成する(型名の先頭を大文字にした名前。`pointLight` → `PointLight`)。
  `Node` へのフォールバックは Maya が認識しない型名だけ。手書きクラスの明示登録を優先し、生成はその補完に限る。
- 生成クラスの基底は Maya の継承チェーン上で最も近い登録クラス。間の抽象型のクラスは生成しない。
- `mlib.nodes.<TypeName>`・`mlib.<TypeName>` でも取得できる。認識しない型名は AttributeError(それ以外の例外を出さない)。
- 生成クラスは `__all__`・モジュール属性・Sphinx に載せない。登録表の変更・reload・`Plugin.load/unload` で廃棄される。
  テストの期待値は `type(node).__name__`・`issubclass` で書き、クラスの同一性に依存しない。
- Maya の継承に基づく判定は `isType()`、Maya 型名は `getType()`(Node は nodeType 名、`inherited=True` で基底→自身の list。
  Plug はアトリビュートの定義型名で generic は None)。Python クラスは `type()`/`isinstance`。
- 手書きクラスの基底は Maya の親に揃える。具体型を明示した構築(`mlib.Joint("pointLight1")`)は型が合わなければ TypeError で、別の型へ差し替えない。

### 拡張

- 任意拡張は `MLIB_EXTENSION_API = 1` を宣言したパッケージを `mlib.core.extensions` が検出・登録する。
- 拡張も `nodes`・`plugs` の明示 import・`__all__`・`_WRAPPER_CLASSES` を使う。拡張の明示登録は生成クラスより優先する。
- 拡張は mlib の公開 API に依存し、他の拡張を import・継承しない。`__init__.py` は宣言を先に完了し、mlib を先行 import しない。
- `mlib.reload()` は拡張の解除 → 本体の再読み込み → 再検出・登録の順。外部 SDK と Maya プラグインは再ロードしない。

## Node・Plug・Component

- ノードの作成は `mlib.createNode(type, name=, parent=, shared=, skipSelect=, fast=False)` だけで行う。`Node.create`・
  型付き create・`Node(name, create=True)` は作らない。constructor `Node(node)` は既存ノードの取得専用。
- createNode 以上の処理をする作成は `cmds/` の作成関数(`createIkHandle`・`createBlendShape`・`createCurve`・`bindSkin` 等)。
  単なる createNode の言い換えは追加しない。形状の作成関数は Shape を返す。既存ノードへの操作(`Container.createNode`・`Joint.mirror`・
  `Transform.addConstraint`)と common の作成(`Namespace.create`)はクラス側に置く。
- その他の Maya コマンドは利用側で直接使い、結果を `getNode`/`getPlug` で包む。汎用の cmds 転送クラスは作らない。
- 入力解決は各基底(`Node._resolve_input`・`Plug._resolve_input`・`Component._resolve_input`)に集約し、各 API で判定を複製しない。
- ノード対象列で文字列と Node の混在は変更前に TypeError(名前だけ/Node だけは可)。
- Node の `==` は生存中の同じ Maya 対象(DAG はインスタンスパスも含む)。`sameNode` はパスに関係なく同じノードか。
  hash は生成時の値を保持し、改名・削除で変えない。永続 ID として保存しない。
- 保持 DAG パスの消失を別インスタンスへの自動切替で補わない。
- 具象 Node は対象 Plug・値の意味・更新順を決め、値の設定は Plug へ委譲する。型付き書込みと単位境界をノードごとに再実装しない。

### maya.cmds との受け渡し

- `Node`・`Plug`・`Component` はそのまま `maya.cmds` に渡せる。`__str__` は呼ぶたびに現在のシーンから一意な名前を求める
  (Node は最短一意名、Plug は「ノードの一意名.ロング名のアトリビュートパス」、Component はシェイプの完全パス付き)。
- 単一の対象を表すクラスを str の派生にしない。`__len__`/`__iter__` を持たせない(cmds がシーケンスとして展開する)。
- `MultiPlug` も `__len__` を持たない(cmds が位置 0〜len-1 として展開し、論理番号と違う値を黙って返すため)。要素数は
  `len(multi.getIndices())`、`in` は論理番号の存在。MultiPlug と `om2.MObject` は cmds に直接渡せない(`str(multi)` で渡す)。
- 複数の対象を表すコレクションは反復可能にしてよい(cmds が各要素へ展開する)。
- mlib のコマンド・メソッドは文字列・mlib オブジェクト・`MObject`・`MDagPath`・`MPlug` を受ける。
  ノードが必要な引数は Plug を所有ノード、Component を所有シェイプへ解決する。
- `repr` は実際のラッパー型名を表示する(`MultiPlug('pma.input1D')`)。
- オブジェクトの取得・接続の列挙は値を評価せず、マルチアトリビュートの要素を作らない。要素の作成は `multi[i].set()` か接続で明示する。

### Plug

- 用語: 要素を持つものは「マルチアトリビュート」(`MultiPlug`・`isMulti()`、要素は `isMulti(element=True)`・`getMulti()`・論理番号 `getIndex()`)、
  子を持つものは「コンパウンドアトリビュート」(`CompoundPlug`・`isCompound()`、子は `isCompound(child=True)`・`getParent()`)。
  om2 の `MPlug.isArray`/`isElement` の名前を mlib 側に持ち込まない。例外の文言でも「マルチアトリビュート」「マルチアトリビュートの要素」「コンパウンドアトリビュート」と書く。
- `multi[index]`・`getElement(index)` は未作成の要素も参照を返す。既存要素だけは `getElement()`(index を省く)か反復、存在は `index in multi`。
  接続のある番号は `getIndices(connected=True)`、物理番号は `getElement(index, physical=True)`。
- コンパウンドアトリビュートの子は `compound[index]`・`compound[name]`。
- `Plug.get/set` は対象アトリビュートだけを扱い、マトリクスアトリビュートから所有ノードの TRS 更新へ暗黙に切り替えない(ノードの変換は `Transform.getMatrix/setMatrix`)。
- 演算子は `src >> dst`・`dst << src`・`src // dst` の3つだけ。`__len__`・`__add__` 等を足さない。
- 接続の相手は `getConnections` の1つ。この Plug 自身の入力元(1つか None)は `getConnections(input=True)`、出力先(Plugs)は `getConnections(output=True)`
  (子・要素はたどらない。向き・たどり方の指定とは同時に指定できない)。`getConnections(destination=False)` は子・要素もたどる Plugs なので、`is None` の判定に使わない。
  `skipConversionNodes`(`scn`)の既定は False。接続の有無は `isConnected(other=None, *, source=True, destination=True)`
  (入力があるかは `isConnected(destination=False)`、出力があるかは `isConnected(source=False)`。引数は調べる相手の側)。入力だけ切るのは `disconnectAll(destination=False)`。
- 似たメソッドは引数でまとめてある(単機能の別名を足さない): 範囲は `getRange(*, soft=False)`・`setRange(minimum, maximum, *, soft=False)`(省略した側は変えず、None は制限を外す)、
  状態は `setFlags(locked=, keyable=, channelBox=, children=, leaves=)` と `getFlags()`(`locked`・`keyable`・`channelBox`・`hidden` の辞書。`isLocked`/`setLocked` は残す)、
  アトリビュート自身の名前は `getAttributeName(kind="long"|"short"|"nice")`(ノード名・親・番号を含まない。`getName` とは別)、
  親は `getParent(*, all=False, includeMulti=False)`、要素まで実在するかは `isValid(checkElementExists=True)`、enum は `getEnumNames(*, value=None, name=None, current=False)`、
  この Plug に合うアニメーションカーブの型は `getAnimCurve(suitableType=True)`(つながっているカーブの型ではない)。

### 複数形

- ノードコレクションは `Nodes` 基底(`Joints`・`SkinClusters` は派生)。`Nodes` は `Node` を継承しない。
- `item_class` で受け入れる型を宣言する。型の不一致は黙って除外せず例外。重複は同一ノードかつ同一 DAG パスで判定する。
- `Nodes`・コンポーネントの複数形は、自分に無い公開メソッド名を `__getattr__` で各要素の同名メソッドへ転送し、戻り値を保持順の
  list で返す(書込みも常に list。明示メソッドが優先。通常は Undo 1回)。`Nodes.callEach(methodName, ...)` も同じ。`Plugs` も同じ決まりで転送する。
- 複数形に置く明示メソッドは list としての振る舞い・入力検証と、転送と動きが違う一括の処理(書く前に全要素を確かめる・結果を1つにまとめる・
  空の集まりでも呼べるようにする)に限る。転送と同じ動きのものは置かない。
- 複数形は Python の list と同じ名前の `append`・`extend`・`insert`・`remove`・`pop`・`index`・`count`・`clear`・`reverse`・`sort`・`in`・
  `del`・`+=` を持つ(`Nodes`・`Plugs` は番号への代入も。`core/listMethods.py` の `_ListMethods`、コンポーネントは `Components` に直接)。
  足す値は作るときと同じ決まりで解決して確かめ、同じ要素は2つ持たない(すでにある要素の追加は何もしない)。シーンは変えない。
  これらの名前は各要素へ転送しない(転送は `callEach`)。`Keyframes` は list のメソッドを持たない(キーの削除は `delete`)。
  ノード・アトリビュート・コンポーネントの単数のクラスには、list のメソッドと同じ名前(`clear`・`reverse` など)の公開メソッドを
  置かない(複数形から呼んだときに、シーンではなく集まりを操作してしまうため。`ObjectSet.removeMembers(all=True)`・`NurbsCurve.reverseDirection`)。
- `Nodes._wrap(items)` と `mlib.ls` は、要素がすべて Joint なら `Joints`、すべて SkinCluster なら `SkinClusters` にする。
  こうして自動で決まった型の集まりは、型の合わない要素を `append`・`extend`・`insert`・`+` で足すと `Nodes` へ戻る
  (中身によって足せなくならないようにする)。`Joints([...])` のように自分で作った集まりは、これまでどおり TypeError。
- 名前の一覧は、`Nodes`・`Plugs` とも `getNames(*, full=False)` の1つ(`full=True` は完全な名前)。コンポーネントは `getNames(*, full=False, compact=False)` の1つ(既定は `cmds.ls(flatten=True)` と同じ1要素ずつの最短の名前、`full=True` は完全パス、`compact=True` は続き番号を `[0:3]` にまとめる。cmds へ渡すときは `full=True, compact=True`)。
- 複数形の明示メソッドは、単数形と同じ引数を受ける(`check`・`children` などを落とさない)。
- `mlib.ls` は常に集まりで返す(`Nodes`/`Joints`/`SkinClusters`、`Plugs`、同じシェイプ・同じ種類なら `Vertices` 等。混在のみ list)。

### Component

- 作成時に番号を固定した参照。座標は都度シーンから取得する。トポロジー変更後の番号の同一性は保証しない。
- 点の位置は単体なら `mlib.Vector`、複数なら `list[Vector]`(w で割らない)。UV は `(u, v)` の tuple。
- 座標の書込み(`setPosition`・`mirror`)は `worldSpace`・`fast` を持つ。形状の座標書込みは `core/geometryEdit` を共有する。
- 座標の書込みは `setPosition` の1つ: `axis="x"`(UV は `"u"`・`"v"`)で1成分だけ、`relative=True` で今の位置からの移動(頂点・CV)、
  複数形の `each=True` で要素ごとの値(既定は全要素に同じ値)。1成分の読みは `getPosition().x`・`getPosition()[0]`。
- メッシュのコンポーネントの照会: フェースの形の判定は `Face.isKind(kind)`(`isOnBoundary` は Vertex・Edge・Face に残す)、隣は `getConnected()`
  (Face は `type="face"|"edge"|"vertex"`)、面積は `Face.getArea(uv=True)`、ループとリングは `getLoop(ring=True)`、
  頂点フェースは `getTangent(binormal=True)`・`setNormal(locked=...)`・`getNormal(lockedOnly=True)`。
- 周期カーブの末尾の重複 CV は先頭の対応 CV へ写す。

## 数学型(maths)

- `Vector`/`Translate`/`Scale`/`Shear` は `om2.MVector`、`Quaternion` は `MQuaternion`、`EulerRotate` は `MEulerRotation`
  (`Vector` の派生ではない)、`Matrix` は `MMatrix` を継承する。om2 の関数へそのまま渡せ、演算は om2 の実装で行う。
- 意味は om2 に合わせる: `q1 * q2` は q1 を先に適用、`v * m` は行ベクトルの方向変換、`m * v` は列ベクトルの積、
  位置の変換は `Matrix.transformPoint()`、分解は `MTransformationMatrix` の規約。
- 値は可変でハッシュ不可。`EulerRotate` は内部 rad、`order` は om2 の番号(名前は `orderName`)。
- 継承メソッドの数学値の戻り型も対応する mlib 型へ揃える。対応型の無いもの(MPoint・単位値・クラス定数)はそのまま。
- 独自の正規化・分解補助は `asUnitMatrix`・`asCanonicalAxisAngle`・`asDecomposedEulerRotate` 等の独自名で標準名と区別する。
  ゼロ値を拒否する正規化は `unit`、標準のコピー正規化は `normal`。
- `Transformation` は `om2.MTransformationMatrix` を継承し、translate・rotate(回転順序つき)・scale・shear・rotateAxis・ピボット4種に加えて、
  Joint のための jointOrient と inverseScale を持つ(距離 cm・角度 rad)。値はプロパティで読み書きし、取得した値は複製。
  om2 と同じ名前のメソッド(`scale(space)`・`shear(space)`・`rotatePivot(space)`・`scalePivot(space)`)は om2 のまま残し、
  値のプロパティは `scaleValue`・`shearValue`・`rotatePivotValue`・`scalePivotValue` と別の名前にする(2026-11-26。生成のキーワード `scale=` などと JSON のキーはそのまま)。
  `matrix` プロパティは Maya の transform・joint のローカルのマトリクスと同じ決まりで合成する(jointOrient・inverseScale を含む)。
  継承した `asMatrix()` は om2 の計算のままで、この2つを含まない。ノード側は `Transform.getTransformation()`・`setTransformation(value, *, fast=False)`(ローカルだけ)。
- 型付きデータ配列の getter は常に list(空は `[]`)。点・ベクトルは 1 要素でも外側の list を省かない。

## JSON 保存・復元(json)

- 下の層: `codec`(数学型を `{"type": ..., "value": [...]}` で書く。EulerRotate は度と回転順の名前)、`file`(`{"header", "data"}`。
  ヘッダーは形式名・版・mlib/Maya の版・単位(cm・度・保存時の UI フレームと fps))、`NodeRef`・`PlugRef`(名前・完全パス・型で記録。UUID は持たない)、`NameMapping`。
- `Transformation` は `{"type": "Transformation", "value": {成分名: [x, y, z], "rotateOrder": "xyz"}}` で書く。角度は度。
  既定値のままの rotateAxis・ピボット・jointOrient・inverseScale は書かず、読むときに既定値で補う。
- 適用の結果は `ValidationReport`(`validationReport.py`。見つからないもの・飛ばしたもの・適用できない問題)。
- mlib の中だけが使う部品は先頭に `_` を付ける(参照クラスの `_from_data`・`_to_data`・`_mapped_name`、`ValidationReport._add_missing` など、
  `Header._from_data`・`_to_data`、`codec._encode`・`_decode`、`file._dump`・`_load`・`_current_fps`、`NameMapping._apply_path`)。
  公開するのは、参照クラスの `capture`・`resolve`、`NameMapping.convert` と、結果・ヘッダーを読むプロパティ。
- 1つのノードが持つデータはノードクラスのメソッドに直接書く(`SkinCluster.exportWeights`・`Transform.exportCurveShapes`・
  `BlendShape.exportTargets` と、それぞれの `get…Data`・`set…Data`・`import…`)。`exportData` のような汎用名にしない。
  json 側に中間の内部クラスを置かず、nodes からはメソッド内で `mlib.json` を import する(循環参照の回避)。
- 複数ノードにまたがるデータ(ポーズ・アニメーション・アトリビュート・ドリブンキー・選択)を保存・復元するクラスは mlib に置かない
  (2026-11-29。Maya のオブジェクトから離れた処理は mlib の範囲の外。使う側のツールが持つ)。`mlib.json` に残すのは、ノードのメソッドが使う部品だけ。
- 形式名・版が期待と違うファイルは ValueError で読まない(版の変換は持たない)。書き出しは UTF-8 で一時ファイル経由、失敗しても既存のファイルを壊さない。
- 名前の対応付けは `nameMap`(名前空間を除いた名前)→ `replace`(順に置換)→ `namespaceMap` の順。見つからないノードは飛ばして最後にまとめて警告する。
  型が違うノード・1つに絞れない名前は対応させない。
- 時間は保存時のフレームで書き、読み込み時に `timing="frame"`(既定)か `"second"` を選ぶ。
- 保存キー・保存フィールド・外部形式は公開メソッドの改名に巻き込まない。通常の JSON 文字列は標準 `json` を使う。
- `mlib/json` は標準の `json` と同名なので、mlib のフォルダ自体を `sys.path` に入れる実行方法を作らない。

## ファイル・クラスのレイアウト

- 原則1クラス1ファイル。単数クラスと対応する複数クラスは単数形のファイルにまとめる(`joint.py` に `Joint`/`Joints`、`vertex.py` に `Vertex`/`Vertices`)。
- クラスの親は1つにする。ミックスイン・多重継承は使わない(例外クラスも同じ。`check_mlib_layout.py` の L056)。
  責務は1本の継承の中に収める。別の系統のクラスで同じ処理が要るときは、共通の親へ上げるか、モジュールの関数に置いて各クラスから呼ぶ。
  種類ごとの違いは、クラス属性(`index_size` など)と、派生クラスが上書きする先頭 `_` のメソッドで持つ。
- ファイル内の順: docstring → `from __future__` → import → `if TYPE_CHECKING:` → `__all__`・定数 → 関数・クラス。
  `__all__` は import 群の直後に置く。定数は原則 import 群の直後(先行定義を参照するものは依存先の後)。
- import は標準ライブラリ → `maya.*` 等の外部 → mlib 内部(相対 import・`mlib.*`)の3グループ、間に空行1行。
  グループ内は `import x` を先、続けて `from x import y`、それぞれモジュール名順(大文字小文字を区別しない。`..` は `.` より先)。
- Maya のモジュールの別名は決まった名前だけにする(`ruff.toml` の `ICN` の表。別名なしの `import maya.utils` も報告される):
  `maya.cmds`→`cmds`・`maya.mel`→`mel`・`maya.utils`→`maya_utils`・`maya.api.OpenMaya`→`om2`・`maya.api.OpenMayaAnim`→`oma2`・
  `maya.OpenMaya`→`om1`・`maya.OpenMayaAnim`→`oma1`・`maya.OpenMayaUI`→`omui`。`from maya import cmds` の形は使わない(個別名の `from` import は可)。
- mlib の中の import(相対 import・`mlib.*`)に別名を付けない(`check_mlib_layout.py` の L055)。`from ..core import geometryEdit` のように
  元の名前で読み、`geometryEdit as geometry_edit`・`Object as _InputObject` のような別名にしない。公開の名前から隠すために
  先頭へ `_` を付けるだけの別名(`NodeRegistry as _NodeRegistry`)は可。
- `import os, sys` は分離する。`from x import A, B` は可、`from x import *` は禁止。
- 関数内 import は循環参照の回避・任意依存・Maya 非依存の維持など理由がある場合だけ使い、直前に短い理由コメントを付ける(連続した同じ理由の群は1つ)。
- 初期化順が仕様の `__init__.py`(ルート・`core`・`cmds`・`nodes`・`plugs`)は import の並び替え対象外(`ruff.toml` で `I001` を除外)。理由のある遅延 import・
  `try/except ImportError`・`TYPE_CHECKING` の中身を機械的に先頭へ移さない。
- 整形は `ruff format` が行う(設定は `ruff.toml`、入口は `_tools/format_mlib.bat`)。空白・空行・改行位置・引用符を手で直さない。
- 互換のために残す引数は置かない。使わなくなった引数は削除し、呼出し側・docstring・型スタブも直す(`ruff check` の `ARG` が検出する)。
  残すのは呼ぶ側が引数を決めるものだけ: 基底クラスの契約(派生が使い基底は無視する)・Mayaのコールバック・差し替える関数の表。
  その場合は `# noqa: ARG002` 等と理由を同じ行に書き、docstring にも「使わない」と書く。`*args`・`**kwargs` は対象外。
  先頭に `_` を付けて残すのはこの場合だけで、それ以外は削除する。
  import の並び替え・未使用名・Maya の import 形式は `ruff check --fix`(I001・F・ICN)が直す。未使用引数は `ARG` が報告する。下の空白・空行・import の規則は、
  ruff が実際に出力する形を文章にしたもの。
- 空白: 代入・複合代入・比較演算子の前後は空白1つ。カンマの後は空白1つ(末尾カンマ・括弧内改行は可)。括弧の内側に空白を置かない。
- 既定値・キーワード指定は型注釈なしなら `fast=False`、型注釈付きなら `fast: bool = False`。
- 行末コメントはコードとの間に空白2つ以上、`#` の後に空白1つ(`index += 1  # 次の要素へ`)。Sphinx の `#:` は維持する。
- 名前へ直接代入する lambda(`f = lambda ...`)は `def` にする。コールバック引数等の lambda は可。
- インデントはスペース4、末尾空白なし、長い式は括弧内で改行する。行幅は160(`ruff.toml`)で、超える式は ruff が括弧内で改行する。ファイル末尾は改行1つ。
- 文字列は原則ダブル引用符、単純な埋込みは f-string。改行形式は Git の設定を尊重し、書式整理だけで全ファイルの改行を変えない。
- 空行: トップレベルの定義間は2行、クラス内のメンバー間は1行、`class` 行と docstring の間・デコレーターと `def` の間は0行、3行以上は不可。
  クラス内に区切り線のコメントを置かない。
- クラス内の順: docstring → クラス属性 → `__new__`/`__init__`/`__post_init__` → その他の特殊メソッド → 公開 classmethod/staticmethod →
  property → 公開メソッド → 非公開メソッド。公開メソッドをアルファベット順に並べ替えない。
- 対になる操作は隣接させる(`getX`/`setX`、`isX`/`setX`、`connect`/`disconnect*`、`addX`/`removeX`、`__eq__`/`__ne__`/`__hash__`、
  `__repr__`/`__str__`、演算子と `__r*__`/`__i*__`)。property の setter は getter の直後。
- `@dataclass` のフィールド順、先行定義を参照する代入(`__str__ = __repr__`)、`item_class = Node` 等は参照先の後の位置を保つ。
- 単純な番号と要素の列挙は `enumerate`、ファイルパスは `pathlib`、テキストの読み書きは明示的な `encoding`。
  後ろ2つは ruff の `PTH`・`PLW1514` が見る。Maya の DAG パス・アトリビュート名をファイルパスとして扱わない。
  外部ファイルの文字コードを UTF-8 と推測しない。フレームのファイル名を大小を無視して比べる `logger.py`・`decorator.py` は
  `os.path.normcase` のままにし、テストはパスを Maya のコマンドへ文字列で渡すため `os.path` を使う(どちらも `ruff.toml` で除外)。
- 書式の入口は `_tools/format_mlib.bat`(`ruff format` → `ruff check --fix` → `check_mlib_layout.py --check` → `check_mlib_arguments.py` → `check_mlib_exports.py` の順)。
  選ぶルールと除外の理由は `ruff.toml` に1行ずつ書く。別の版の ruff は `required-version` で拒否し、preview のルールは
  `explicit-preview-rules` でコードを明示したものだけ有効にする。日本語の文中でも括弧は半角 `()` で書く(`RUF001`〜`003`)。
  `--check` は何も変えずに検査するので、コミット前(必ず。上の「全体の原則」)と workflow で使う。ターミナルからは `--no-pause` を付ける。
  2026-11-22 にユーザーと1つずつ決めて、書き方の揃え方とバグになりやすい書き方のルールを足した(族ごとでなくコードを1つずつ選ぶ。用途は
  `ruff.toml` の各行): `print` は本体で使わず `logger` を使う(`T20`)、何でも受ける `except Exception` は後始末だけに使い
  `# noqa: BLE001 <理由>` を同じ行に書く(それ以外は受ける例外を絞る)、ループ変数をループの中で上書きしない(本体だけ。`PLW2901`)、
  リスト・タプルは `+` でなく `[a, *b]` でつなぐ(`RUF005`。左側が `Vector` やmlibの複数形なら `+` は加算・連結なので書き換えない。
  ruff の自動修正はこれを区別しないので、かけたら左側の型を必ず確かめる)、使わない値は `_` 付きの名前で受ける(`RUF059`)、代入だけの if/else は三項演算子
  (`SIM108`)、`try/except: pass` は `contextlib.suppress`(`SIM105`)、条件式の重ね書き・入れ子の if をまとめる(`SIM101`・`SIM102`・`SIM103`・
  `SIM114`・`SIM300`・`PLR1714`・`PLR5501`・`FURB171`)、docstring の要約(1行目)の後に空行を置き、複数行なら閉じの `"""` を独立した行に置く
  (`D202`・`D205`・`D209`・`D301`)。160 桁を超える文字列・コメントは折らなくてよい(`E501` は選ばない)。
  導入は `_tools/setup.bat` 1本で、`_tools/.venv` へ ruff と Sphinx をまとめて入れる(環境はこの1つだけ。
  Sphinx 8.2 の都合で Python 3.11 以上、mayapy 代替は Maya 2027〜2025)。ruff の版は `_tools/requirements-dev.txt` で固定する。
- `check_mlib_layout.py --check` に残る検査は、定数・`__all__`・`if TYPE_CHECKING:` の位置(L004〜L006)・
  クラス内メンバー順と対になる操作の隣接(L020〜L023)・公開入口の入力 assert(L040)・列挙(L041 は確認候補)・
  内部名と function set の取得・関数内 import の理由コメント(L050〜L052)・関数・メソッド・クラスの名前の形(L053)・
  モジュール直下の名前の形(L054)・mlib の中の import の別名(L055)・クラスの親は1つ(L056)・例外の文言と Undo チャンク名・
  fast の受け取り(L060〜L064)・docstring の見出し・Raises の並び・1行目・fast の固定文・用語・公開定数の
  説明・`Args:` の名前と位置引数の順・docstring が無い・`TODO` が残る(L070〜L077)・docstring の補いと後追い(L078・L079・L082・L111〜L119。`_tools/check_mlib_docstrings.py`)・コードの書き方(L120〜L126。`_tools/check_mlib_code.py`)・
  Python 3.7 で動く書き方と property の getter(L080・L081)・上書きと同じ名前のメソッドの引数(L090・L094〜L096。mlib 全体を対象にしたときだけ。L095 は情報)・
  docstring とコメントの文章の書き方・`cmds` の長いフラグ名・例外の文言の最後の値・bool と既定値の説明の言い方・文字列の連結・モジュール直下の関数の並び(L100〜L110。`_tools/check_mlib_text.py`)。
  空白・空行・import 順・encoding・pathlib・未使用名は ruff が見るので、同じ検査を二重に持たない。
  `--fix` が直すのはクラス内メンバーの順だけで、並べ替えた後の空行は `ruff format` が直す。
  `--format`(`--check` を付けない `format_mlib.bat` が使う)は、L100〜L102・L104〜L110(L109 は一部)・docstring の補い(L076〜L079・L082・L111)・コードの書き方(L120〜L123)を直してから `--check` と同じ検査をする。
  入力 assert の修正は `--fix-asserts TypeError|ValueError <ファイル> --line <行>` で対象を明示し、例外型を推測しない。

## docstring とコメント

- 文章の書き方(2026-11-29。`check_mlib_layout.py` の L100〜L103。`format_mlib.bat` が L100〜L102 を直す):
  - docstring とコメントでは、日本語と英数字の間・日本語と括弧の間に空白を入れない(例外の文言と同じ。`Mayaのノードを2つ(必須)`)。
    ` ``x`` ` や `:meth:` の前後の空白は RST に要るので入れる。`Examples:` より後と `>>>` の行は対象外。
  - docstring のコードは二重のバッククォートで囲む(一重は RST では斜体になる)。
  - 日本語のコメントは句点で終える(次の行へ続くコメントの途中の行は除く)。
- `cmds` の呼び出しは長いフラグ名で書く(`query=True`。L104)。予約語と重なる `b`(break)・`g`(global)だけは短縮名で書く。
- モジュール直下の関数の並び(L105・L106。`format_mlib.bat` が直す): クラスのあるファイルでは、非公開の関数を最初のクラスの前に置く。
  関数だけのファイルでは、公開の関数を先に、非公開の関数を後に置く。読み込みのときに使われて動かせない関数と `__init__.py` は対象外。
- 言い方と式の形(2026-11-30。L107〜L110。`format_mlib.bat` が直す。L109 は「既定False」だけ直し、ほかは検査だけ):
  - 例外の文言の最後の値には `!r` を付けない(`f"アトリビュートが見つかりません: {name}"`。L107)。文の途中の値(`ターゲット{name!r}の項目`)は対象外。
  - bool の値の説明は「Trueなら」「Falseなら」で書く(`state (bool): Trueなら開始、Falseなら停止。`。L108)。「Trueは」「Trueのとき」「Trueの場合」「Trueで」は使わない。
    `fast=Trueで` のような `名前=値` の形、「Trueでも」「Trueのときだけ」「Trueになる」は対象外。
  - 既定値は「既定は」で書く(`既定はFalse。`・`既定はNoneで、新しく作る。`・Maya に任せるフラグは `既定はMayaに任せる。`。L109)。
    「既定False」「省略時」「省略すると」「デフォルト」「既定で」は使わない。引数の説明でない文章では「既定では…」「省略したときは…」「省略した側は…」と書く。
  - 文字列リテラルと式は `+` でつながず、f-string で書く(`f"{node}.tx"`。L110)。リテラルどうしの連結と、raw 文字列を含む正規表現の組み立ては対象外。
    Python 3.7 では f-string の式にバックスラッシュと外側と同じ引用符を書けないので、そういう式は先に変数へ入れる。
- テストのメソッド(クラスの中の `test…`)には、確かめる内容を書いた日本語の1行の docstring を付ける(`noMaya/test_runAll.py` が検査する。2026-11-30)。
  どの API へ何を渡して、何になる(どの例外になる)かを書く。メソッド名の言い換えや「正しく動く」だけの文にしない。
- テストのメソッドを持つクラスの名前は `…Test` にする(`noMaya/test_runAll.py` が検査する)。

- Google 形式・日本語。項目順は 概要 → 詳細 → `Args:` → `Returns:`(`Yields:`)→ `Raises:` → `Note:` → `Examples:`、見出し間に空行。
  非標準の見出しや見出し無しの自由文(Returns/Raises の後)は置かず、Note へ移す。
- 1行目は動詞文「〜する。」。get 系は「〜を取得する。」、set 系は「〜を設定する。」。Returns は型と値の説明にし、概要と逐語一致させない。
- 引数は署名の順に、self/cls を除く公開引数・単位・既定動作・別名を書く。値を返さない処理も `None: 値を返さない。`、必ず例外を送出する処理は `NoReturn`。
  `L076` が名前の食い違いと位置引数の順を検査する(内部の `def`・`__init__` も対象。docstring は型スタブにも出る)。
  `self`・`cls`・`*args`・`**kwargs` は書いても省いてもよく、短縮名を元の名前の直後へ置くためキーワード専用引数の順は問わない。
- docstring の補いと後追い(2026-12-02。`_tools/check_mlib_docstrings.py`。範囲は公開の def で、`core/`・`_` で始まるモジュール・テストは除く):
  - docstring が無い公開の `def` には、`format_mlib.bat` が雛形を入れる(上書きのメソッドなら、雛形でなく上書き元の docstring を写す)。
    property の setter と、クラスの docstring に `Args:` を書いた `__init__` は対象外。手で入れるときは `check_mlib_layout.py --template-docstrings <ファイル>`。
  - 足りない `Args:` の行は、引数の表の決まり文句 → 上書き元の同じ引数の行 → `TODO説明を書く。既定はX。` の順で足す(L076)。
    引数があるのに `Args:` が無い公開の def も報告する。名前を変えた引数(同じ位置で1つずつ食い違う)は、行の名前だけを直す。
  - `Returns:`・`Yields:` を本文に合わせる(L078): 値を返さないなら `None: 値を返さない。`、値を渡さない yield なら `None: 値を渡さない。`、
    値を返す・yield するのに無ければ `TODO` で足す。None を返す道があるなら型に None を書く(L116)。
  - 本文で直接 raise する型が `Raises:` に無ければ、決まった順の位置へ `TODO` で足す(L079)。`Raises:` の説明は条件(「〜場合。」「〜とき。」「〜と同じ。」)で書く(L112)。
  - `TODO` が残っていたら `--check` は `[NG]`(L077)。`TODO` は型として読まれない形なので、型スタブの生成と Sphinx のビルドは止まらない。
  - 1行目は1文(L111)。2文目以降は次の段落へ移す(`format_mlib.bat` が直す)。
  - property の docstring は「型: 説明。」で始める(`"""Shape: このコンポーネントを持つシェイプ。"""`。L082)。「〜を返す。」と `Returns:` の形は直す。
  - 選べる値が決まった `str` の引数は `Literal[...]` で書く(L117)。実行で受ける値(別名・大文字)もすべて並べる
    (`unit` は `Literal["deg", "degree", "degrees", "rad", "radian", "radians"]`、`timeUnit` は `Literal["frame", "frames", "sec", "second", "seconds"]`。引数の表が決める)。
    例を挙げるだけの説明には「など」「例えば」を書く。本体が `x not in _CONSTANT` で確かめる選択肢と値を揃える(L118)。
  - `TypeError("xはTで指定してください")` と `Args:` の型を揃える(L113)。
  - Examples の `>>>` は、mlib にあるメソッドと署名にあるキーワードだけを使う(L114)。`:meth:` などの参照先は mlib にあること(L115)。
  - 公開クラスの docstring には `Examples:` と `>>>` の使用例を書く(例外クラスは除く。L119)。
  - 使用例は Maya のテスト `__tests__/inMaya/integration/test_workflow_docExamples.py` が実行する。例ごとに作り直すシーンのノード
    (`pCube1`・`pSphere1`・`pCylinder1`(`joint1`〜`joint3` に `skinCluster1`)・`curve1`・`nurbsCircle1`・`nurbsPlane1`・`locator1`・`group1`・
    `multiplyDivide1`・`plusMinusAverage1`)を前提に書く。シーンに無いもの(ファイル・GUI など)が要る例は、最初の `>>>` の行の末尾に `# doctest: +SKIP` を書く。
  - docstring は実装に合わせる(2026-12-02 に全 def を見直した)。実装の方が誤りらしいときも、直すまでは docstring を今の動きに合わせて書く。
- コードの書き方(2026-12-02。`_tools/check_mlib_code.py`):
  - `__repr__` のクラス名は `type(self).__name__` で書く(L120。直書きを直す)。
  - mlib の関数・メソッドへ True・False を位置で渡さない(`_edit_context("x", fast=False)`。L121)。`worldSpace`(`ws`)・`state` は位置でよい。
  - 呼び出しのキーワード引数は、呼ぶ先の署名の順に並べる(L122)。`isinstance` の型は組み込みの型を決まった順に先へ並べる(`(int, float)`・`(list, tuple)`。L123)。
  - 数値・bool の入力の検査は補助関数で書く(L124): `util._require_number`(実数。bool は除く)・`util._finite`(有限な実数を float に)・`decorator._require_bool`。
  - 使われていない非公開の関数・クラス・定数を残さない(L125)。本体に `TODO`・`FIXME` のコメントを残さない(L126)。
  - 例外の文言で案内する `名前=` は、その関数の引数か、非公開の補助なら公開の呼び出し元の引数にする(L127。検査だけ。`**kwargs` を受ける入口と、文言の中の `getName(short=True)` のような呼び出しの例は対象外)。
- `fast`/`safe`/`get` 等で返却・副作用が変わる場合は条件ごとに書く。fast を持たない書き込みは「fast引数は持たない」と理由を書く。
- 固定文:
  - `fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。`
  - `worldSpace (bool): Trueならワールド空間、Falseならローカル空間。`(Shape 系は「Falseならオブジェクト空間」)
  - `e (bool): editの別名。同時指定は不可。`(Maya フラグの短名)
  - Raises の `TypeError: fastがbool以外の場合。`
- Raises の並びは `TypeError → ValueError → IndexError → RuntimeError → NotImplementedError`。
- 型表記は `Nodes[Shape]`・`list[str]`・`tuple[float, float, float]`・`dict[str, Any]` のように要素型を書き、裸の `list`/`tuple`/`dict` を使わない
  (スタブ生成が docstring の型を読む)。型注釈の全面導入はしない。
- 用語: アトリビュート、マトリクス(determinant は「行列式」)、コンストレイント、クォータニオン、ワールド空間/ローカル空間/オブジェクト空間、
  番号(インデックス・添字は使わない)、ウェイト、マルチアトリビュート/要素/論理番号/コンパウンドアトリビュート/子。
  「配列」「multi」「複合」等の略称は使わない(Python の list・`doubleArray` 等のデータ型・om2 の API 名はそのまま)。
- 括弧は半角、文の区切りは句点。モジュール定数には `#:` を付ける。
- 使用例のノード検索は `mlib.ls` を中心にし、`Object` の直接呼び出しを推奨例にしない。クラスは `mlib.Joint` の形で書く。
- OpenMaya への文書リンクは Maya 2027 の公式リファレンスを使う。
- `cmds/` のコマンドの説明・Args・Returns・Raises・Examples は、すべて同名の関数の docstring に書く(Sphinx の専用テンプレート・型スタブ・補完が読む)。
  モジュールの docstring は、何をするコマンドかの1行だけにし、Maya のどのコマンドに当たるかを「(``cmds.spaceLocator`` 相当)」のように添える。
  使用例は関数の docstring の末尾に `Examples:` の見出しで、`>>> import mlib` から `>>>` の形で書く。

## 型スタブ(.pyi)

- 型スタブと Sphinx は任意の工程で、2本のバッチ(`_tools/format_mlib.bat` と `_tools/test_mlib.bat`)の後に行う。どちらもスタブと Sphinx を
  検査しないので、スタブの鮮度は `--check`、注釈にできなかった型は `--report`、Sphinx の参照切れは
  `_tools/build_mlib_docs.bat` の `-n -W` で確かめる。書いた後に流す順番の正本は `CONTRIBUTING.md`。

- 公開 API の型は docstring にしか無いので、`_tools/generate_mlib_stubs.py`(`.bat`)が docstring から各 `.py` の隣に `.pyi` を生成する。
- `.pyi` は手で編集しない。docstring の型・引数・公開名を変えたら `_tools/generate_mlib_stubs.bat`(`py -3 _tools/generate_mlib_stubs.py`)で作り直し、`.py` と一緒にコミットする
  (`--check` で最新か確認、`--report` で省いた注釈を表示)。Python 3.9 以降で動き、Maya 2023 以降の mayapy でも同じ内容を生成する(`.bat` は `py -3.14`〜`py -3.9` を新しい順 → mayapy の順に探し、最後に pause する。端末・スクリプトからは `--no-pause`)。生成スクリプトは 3.9 で動く書き方を保つ。古いスタブは `--check` が検出する。
- 引数で戻り値が変わる API(`ls`・`createNode`・`getConnections` 等)の `@overload`、ルートの `__init__.pyi` の再公開、
  複数形の転送メソッドは同スクリプトに書く。`Nodes` は要素の型を引数に取る(`Nodes[Transform]`)。

## テスト

- 公開の関数・メソッドを足したら、引数を網羅するテストの表(`__tests__/inMaya/unit/<パッケージ>/test_<ファイル名>_argumentSweep.py`)に行を足す(2026-11-28)。
  引数の無いメソッド・コンストラクター(`Method("__init__", …)`)も対象で、`noMaya/test_argumentSweep_coverage.py` が行の無い公開 def を失敗にする。
  行を書けない内部のクラスだけ、同じテストの `EXCLUDED` に理由を書く。
- ドライブに依存する書き方をしない。バッチ・ツール・テストは、mlib・作業フォルダー・システムの一時フォルダー・Maya が
  別々のドライブにあっても動くようにする。
  - 作業用の一時ファイルは、システムの一時フォルダー(`%TEMP%`)ではなく手元へ作る: Maya 不要のテストと型スタブの生成は
    `_tools/.temp/`(Git の対象外。終わったら消す)、Maya のテストは `__tests__/_output/` の中。`__tests__` の中へ noMaya の一時ファイルを
    置かない(検査のツールがテストのファイルとして扱う)。手元へ書き込めないときは、止めずにシステムの一時フォルダーを使う。
  - 別のドライブどうしでは相対パスを作れない(`os.path.relpath`・`Path.relative_to` は ValueError)。別の場所どうしの相対パスを
    求めない。相対パスが要るテストは、その場所へ `os.chdir` してから渡す。
  - 別のドライブへは `os.rename`・`os.replace`・ハードリンクができない。同じフォルダーの中だけで使うか、複製(`shutil`)で行う。
  - Maya の場所を `C:\Program Files` と決め打ちしない(`%ProgramFiles%`・`os.environ["ProgramFiles"]` を使う)。
  - バッチは `%~dp0` からの絶対パスで呼び、作業フォルダーに頼らない。移動するときは `cd /d`。

- pytest は使わない。Maya のテストは mayapy 経由で実行する。入口のバッチはすべて `_tools/` に置き(`setup.bat`・`format_mlib.bat`・
  `test_mlib.bat`・`generate_mlib_stubs.bat`・`build_mlib_docs.bat`・`build_mlib_markdown.bat`)、`__tests__/`・`_docs/` には中身だけを置く。
  - 流れは2本。コードは `_tools/format_mlib.bat`(整形 → ruff → レイアウト → 公開名の一致。`--check` は書き換えない)、
    テストは `_tools/test_mlib.bat`(`noMaya/` → `inMaya/`。`--no-maya` で前半だけ)。各入口のバッチは、最後に結果を日本語で表示して(最後の行が `[OK]` か `[NG]`。`format_mlib.bat`・`test_mlib.bat` は手順ごとの `[OK]`・`[NG]`・`[--]` も並べる)キー入力を待つので、ターミナル・スクリプトからは `--no-pause` を付ける。バッチは Shift-JIS(CP932)・CRLF で保存し、コメントは日本語で書く(`.gitattributes` の `working-tree-encoding=CP932` で、リポジトリの中は UTF-8、作業フォルダーは Shift-JIS。UTF-8 のまま保存すると cmd が GOTO の後の行を読み誤る)。編集ツールが UTF-8 で書き出したら CP932 へ変換し直す。バッチに書く日本語はコメント(`::`・`rem`)だけにし、表示する文は `_tools/messages.txt`(UTF-8。`キー=表示する行`、`%名前%` は環境変数)へ置いて `_tools/_message.bat` で表示する(コンソールのコードページが Shift-JIS でなくても文字化けしない。`chcp` でコードページは変えない)。`noMaya/test_mlib_batchFiles.py` が文字コード・改行・日本語の位置・キーの過不足を検査する。`.gitignore`・workflow・設定ファイルのコメントも日本語で書く。公開名の追加・削除、レイアウト変更の後は必ず通す。
  - Maya 不要のテストだけ: `_tools/test_mlib.bat --no-maya --no-pause`(`py -3 __tests__/runNoMaya.py` も同じ。`noMaya/test_*.py`)。リントは `format_mlib.bat` が持つので含まない。
  - Maya: `_tools/test_mlib.bat --no-pause --versions 2027 --suite all`(`py -3 __tests__/runMaya.py ...` は `inMaya/` だけを実行する)。`--suite unit|integration|all`、
    `--tests test_xxx.py`(同名が別フォルダーにあるときは `json/test_file.py` のようにフォルダー付き)、`--versions 2022 2027` で複数版。結果は `__tests__/_output/`(Git 対象外)。
    `--versions` を省いたときの既定は Maya 2025 の1版だけ(`runMaya.py` の `DEFAULT_VERSIONS`。1回のテストが重くなりすぎないようにする)。対応する全版を確かめるときは年を並べて指定する。
  - GUI 限定の確認: `py -3 __tests__/runGui.py --versions 2027 --suite unit|integration|visual`(使い捨ての専用 Maya GUI。`--versions` の既定は `runMaya.py` と同じ1版)。
  - 引数の表との突き合わせを個別に使うときは `py -3 _tools/check_mlib_arguments.py --check`(`--fix`・`--list [引数名]`・`--rst <ファイル>` も同じ入口)。
  - ruff に無い検査を個別に使うときは `py -3 _tools/check_mlib_layout.py --check`(`--fix`・`--fix-asserts`・`--template-docstrings`・`--outline` も同じ入口。専用のバッチは置かない)。
- Windows でコマンドを書くときは `python` でなく `py -3`(Python ランチャー)を使う。`python` は Microsoft Store を開くだけの
  ものが先に見つかることがある。バッチは `py -3.14` から新しい順に探し、3.15 以降は使わない(Sphinx の依存の PyYAML をpipが
  ビルド済みで取得できず止まるため)。GitHub Actions の `python` はそのままでよい。
- テストはシーンを初期化するので、作業中の Maya GUI へ一式を送らない。調査用の使い捨てスクリプトはリポジトリに入れない。
- 配置: フォルダーは Maya が要るかどうか、ファイル名は確かめる対象で決める(`noMaya/test_runAll.py` が検査する)。
  - `noMaya/`: Maya 不要のもの。`inMaya/unit/<パッケージ>/`: 1つのモジュールを確かめるもの(パッケージはソースと同じ
    `cmds`・`nodes`・`plugs`・`components`・`maths`・`common`・`core`・`json`、mlib 直下のモジュールは `root`)。
    `inMaya/integration/`: 複数のパッケージにまたがるもの(フォルダーを作らない)。`support/` はテストではない。
  - 名前は `test_<対象>[_<話題>].py`。`_` は区切りだけに使い、各部分は lowerCamelCase。対象はソースのファイル名のまま
    (`__init__.py` は `init`、先頭の `_` は付けない。スネークケースのツールは lowerCamelCase に直す)。
    `inMaya/integration/` の対象は観点 `naming`・`units`・`fast`・`parity`・`undo`・`errors`・`interop`・`performance`・`workflow`・`reload`・`compat`。
    GUI が要るものは話題を `gui` にする。`spec`・`refactoring`・`consolidated`・`changes`・`additions`・`backlog`・`misc`・`api`・
    `contracts` や番号・記号は名前に使わない。
  - 各ファイルの末尾に `if __name__ == "__main__": unittest.main(argv=[sys.argv[0]])` を置く(ランナーがファイル単位で実行する)。
- 一時名前空間でノードを作るテストは `support/namespaceCase.py` の `NamespaceCase` を基底にし、tearDown で後片付けする
  (名前空間・Undo 設定・UI 単位・選択を戻す)。補助は `name()`・`make()`・`flushUndo()`・`assertUndoesInOneStep()`・`assertUndoEmpty()`。
- 変えた API ごとに `subTest` で、フラグの組合せ・cmds/om2 の突き合わせ・通常は Undo 1回/fast は Undo なし・不正入力の例外型・
  複数形(一括)を確かめる。
- cmds→om2 の読み取り置換は `inMaya/integration/test_parity_cmds.py` に cmds の生値との突き合わせを同時に追加する(既存の一覧はファイル冒頭の docstring)。
- 生成クラスの期待値は `type(x).__name__`・`issubclass` で書く。テストも Python 3.7 で動く書き方にする。

## Sphinx 文書(_docs)

- Wiki向けのページ別Markdownは`_tools/build_mlib_markdown.bat --no-pause`で`_docs/_build/markdown/`へ作る。RST・docstringを原本とし、HTMLと同時にビルドしない。Markdown用の図・表の補正は`_docs/_ext/mlibMarkdown.py`へ置き、HTMLの本文は変更しない。

- 初回は `_tools/setup.bat`(ruff と共通)、ビルドは `_tools/build_mlib_docs.bat --no-pause`(`_docs/_build/html/` に出力。生成物の `source/autoapi/`・`_build/` は編集しない)。
- 検査は `_tools/check_mlib_docs.py --check-directory ..\_docs\_build\html`(文書用の Python で実行)。
- API の本文は docstring から AutoAPI が作る。説明を直すときは docstring か `source/` の元の RST を編集する。
- 公開文書には実装済み機能の仕様・使い方だけを書く。検討中の案・経緯・調査メモ・変更履歴は載せない。
