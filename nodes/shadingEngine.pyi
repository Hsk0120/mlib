# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マテリアル接続と形状への割り当てを扱う。"""

import maya.api.OpenMaya as om2
import maya.cmds as cmds
from ..core.object import Object
from ..decorator import _edit_context, _require_bool, undoTransaction
from .node import Node
from .objectSet import ObjectSet
from typing import Iterable, Literal
from mlib.components.face import Face
from mlib.components.face import Faces
from mlib.nodes.dagNode import DagNode
from mlib.nodes.node import Nodes
from mlib.plugs.plug import Plug
from typing import overload



class ShadingEngine(ObjectSet):
    """Mayaのレンダー用のセット(shadingEngine)を扱うクラス。

    表面・ボリューム・ディスプレイスメントの3種類のシェーダーを接続して持つ。
    マテリアルを割り当てるには、まず :meth:`setShader` でシェーダーを接続し、
    次に :meth:`assign` で形状やフェースへ割り当てる。

    .. code-block:: python

        import maya.cmds as cmds
        import mlib
        from mlib.nodes import ShadingEngine

        shader = mlib.createNode("lambert", name="red_MAT")
        shader.getPlug("color").set((1, 0, 0))
        engine = ShadingEngine(cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="red_SG"))
        engine.setShader(shader)        # shader.outColor -> red_SG.surfaceShader
        engine.assign(mlib.getNode("pCube1"))  # 形状全体。フェースはFace/Facesや "pCube1.f[0:3]"

    Examples:
        >>> engine = mlib.createShadingEngine(name="red_SG")
        >>> engine.setShader(mlib.createNode("lambert", name="red_MAT"))
        >>> engine.assign(mlib.getNode("pCube1"))
        >>> engine.getShader()
    """
    @overload
    def getShader(self, *, kind: str = ..., asPlug: Literal[True]) -> Plug | None: ...
    @overload
    def getShader(self, *, kind: str = ..., asPlug: Literal[False] = ...) -> Node | None: ...
    @overload
    def getShader(self, *, kind: str = ..., asPlug: bool = ...) -> Node | Plug | None:
        """接続しているシェーダーのノードを取得する。

        ``asPlug=True`` なら、シェーダーの出力アトリビュートを取得する。

        Args:
            kind (str): シェーダーの種類。surface・volume・displacementのどれか。既定はsurface。
            asPlug (bool): Trueなら、ノードの代わりに接続元の出力のPlugを返す。既定はFalse。

        Returns:
            Node | Plug | None: シェーダーのノード。ノード型に合ったクラスのオブジェクトになる。接続されていなければNone。
                asPlug=Trueなら、接続元の出力のPlug。

        Raises:
            TypeError: asPlugがboolでない場合。
            ValueError: kindがsurface/volume/displacement以外の場合。
            RuntimeError: ノードが無効な場合。
        """
        ...
    def setShader(self, shader: Node | Plug | str, *, kind: str = ..., outputAttr: str | None = ..., fast: bool = ...) -> None:
        """シェーダーを接続する。

        例えば ``engine.setShader(lambert)`` は、``lambert.outColor`` を ``surfaceShader`` へ接続する。
        すでにある接続は置き換える。同じ接続元がすでに接続されていれば、何も変えない。
        形状への割り当ては :meth:`assign` で行う(クラスの説明の例を参照)。

        Args:
            shader (Node | Plug | str): シェーダーのノード、またはその出力のPlug。
            kind (str): シェーダーの種類。surface・volume・displacementのどれか。既定はsurface。
            outputAttr (str | None): shaderにノードを渡したときに使う出力のアトリビュート名。
                Noneならdisplacementではdisplacement、それ以外ではoutColorを使う。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: fastがboolでない場合、またはshaderの型が不正な場合。
            ValueError: kindが対応していない値の場合、またはshaderにノードを渡してoutputAttrが文字列でない場合。
            MissingAttributeError: 出力のアトリビュート(outputAttrか、省いたときのoutColor・displacement)がシェーダーに無い場合
                (AttributeErrorの派生)。
            RuntimeError: shaderの名前に一致するノードが無いか複数ある場合、shaderのノードが削除されている場合、
                接続元と接続先が同じアトリビュートの場合(fastの指定に関係なく)、またはMayaが接続を拒否した場合。
        """
        ...
    def assign(self, targets: Node | Face | Faces | str | Iterable) -> None:
        """形状またはフェースへ割り当てる。

        すでにある割り当ては、この割り当てに置き換わる。``cmds.sets(forceElement=...)`` と同じ。
        例えば ``engine.assign(mlib.getNode("pCube1"))`` は形状全体へ、
        ``engine.assign("pCube1.f[0:3]")`` はそのフェースだけへ割り当てる。
        シェーダーの接続は :meth:`setShader` で行う(クラスの説明の例を参照)。
        OpenMayaでの割り当ては ``cmds.sets`` より遅いため、fast引数は持たない。

        Mayaは割り当てられない対象(頂点・形状の無いTransformなど)を警告だけで飛ばすため、割り当てた後に
        対象ごとに所属を確かめる。割り当てられなかった対象があれば、Undoで割り当てをすべて戻してから
        RuntimeErrorにする(undoTransactionと同じく、Undoが有効なことが前提)。

        Args:
            targets (Node | Face | Faces | str | Iterable): 割り当てる対象。選択されているものには関係しない。
                Transformを渡すと、その下の中間オブジェクトでない形状へ割り当てる。

        Returns:
            None: 値を返さない。targetsが空なら何も変えない。

        Raises:
            TypeError: DAGでないノード(DGノード・セットなど)やPlugを渡した場合。何も変えない。
            ValueError: 名前に一致するものが無い場合、または渡したものが無効な(削除された)場合。何も変えない。
            RuntimeError: Mayaが割り当てなかった対象(頂点・形状の無いTransformなど)がある場合。
                割り当てた分も戻す。

        Note:
            一部のフェースへ割り当て済みの形状全体へ割り当てると、使われなくなったgroupIdノードが残る。
            Undoの後のredoでは、Mayaがそのノードを消す(``cmds.sets(forceElement=...)`` でも同じMayaの制限)。
        """
        ...
    @overload
    def getMembers(self, *, flatten: bool = ..., dagOnly: Literal[True], shadingOnly: bool = ...) -> Nodes[DagNode]: ...
    @overload
    def getMembers(self, *, flatten: bool = ..., dagOnly: Literal[False] = ..., shadingOnly: Literal[False] = ...) -> list[Node | Face]: ...
    @overload
    def getMembers(self, *, flatten: bool = ..., dagOnly: bool = ..., shadingOnly: bool = ...) -> list[Node | Face] | Nodes[DagNode]:
        """割り当てている先を取得する。

        Args:
            flatten (bool): :meth:`ObjectSet.getMembers` と同じ引数。割り当て先は入れ子のセットを持たないので、
                TrueでもFalseでも結果は同じ。既定はFalse。
            dagOnly (bool): Trueなら、:meth:`ObjectSet.getMembers` と同じく、DAGパスだけをNodesで返す。既定はFalse。
            shadingOnly (bool): dagOnly=Trueのときに、Trueならマテリアルの割り当てに関係するDAGパスだけを返す。既定はFalse。

        Returns:
            list[Node | Face] | Nodes[DagNode]: 形状全体に割り当てていればそのノード、フェースに割り当てていれば
                フェース1つずつのオブジェクト。どれもインスタンスのDAGパスを保つ。
                dagOnly=Trueなら、Mayaの順に並ぶパスごとのノードの集まり。

        Raises:
            TypeError: flatten・dagOnly・shadingOnlyがboolでない場合、
                またはdagOnly=TrueなしでshadingOnlyを指定した場合。
            NotImplementedError: dagOnly=Trueで、使っているMayaに対応するAPI 2.0のメソッドが無い場合。
        """
        ...
    @staticmethod
    def _is_assigned(name: str, engine: str) -> bool:
        """1つの対象が、割り当てた後にこのシェーディングエンジンへ所属しているかを返す。

        Transformはそれ自身ではなく形状が所属するので、中間オブジェクトでない形状がすべて所属しているかを見る。

        Args:
            name (str): 割り当てた対象の名前。
            engine (str): シェーディングエンジンの名前。

        Returns:
            bool: 所属していればTrue。
        """
        ...
    @staticmethod
    def _shader_attribute(kind: str) -> str:
        """シェーダーの種類を、接続先のアトリビュート名へ変える。

        Args:
            kind (str): surface・volume・displacementのどれか。

        Returns:
            str: 接続先のアトリビュート名。

        Raises:
            ValueError: kindが対応していない値の場合。
        """
        ...
