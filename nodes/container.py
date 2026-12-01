"""Maya containerによる計算ノードの所有管理。"""

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from ..decorator import _require_bool, undoTransaction
from ..plugs.plug import Plug, Plugs
from .node import Node, Nodes, _resolve_node


class Container(Node):
    """containerノードを扱うクラス。直接のメンバーと、公開名と内部のアトリビュートの対応を管理する。

    つながっているノードを自動で集めるクラスではない。Mayaのcontainerのメンバーと、
    公開名のバインド(内部のアトリビュートとの対応付け)を扱う。
    メンバーや公開したPlugを調べるにはOpenMayaを、メンバーや公開名を変えるにはcmdsを使う。

    変更はundoTransactionでまとめる(Undoが有効であることが前提)。失敗したときはUndoで元に戻そうとするが、
    その戻す処理まで失敗しないとは限らない。fast引数は無い。
    createNodeでノードを作るときも、通常のUndoできる変更を使う。

    :class:`~mlib.nodes.dagContainer.DagContainer` は同じ名前のメソッドを持ち、このクラスのメソッドを呼ぶ
    (クラスの親は1つにする決まりのため、DagContainerはTransformだけを親にする)。

    Examples:
        >>> import mlib
        >>> container = mlib.createContainer(name="arm_graph")
        >>> node = container.createNode("multiplyDivide", name="arm_mdv")
        >>> container.publishAndBind("scale", node.getPlug("input1X"))
        >>> container.getMembers()
    """

    def getExternalConnections(self):
        """コンテナ内部から外部へつながる、外部側のPlugを取得する。

        Mayaのcontainer(connectionList=True)の順を保持する。接続を変更しない。

        Returns:
            Plugs: 外部側のアトリビュート。接続がなければ空。

        Raises:
            RuntimeError: コンテナが無効、またはMayaが照会を拒否した場合。
        """
        self._require_valid("外部への接続の照会")
        return Plugs(cmds.container(self._full_name(), query=True, connectionList=True) or [])

    def publishConnections(self):
        """内部ノードから外部への接続を、Mayaの方法でコンテナへ公開する。

        公開名とバインドを追加する。既存名との衝突や公開する親アトリビュートの選択はMayaに従う。
        通常Undoに対応する。fast引数は持たない(1回のcontainerコマンドを使うため)。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: コンテナが無効な場合、またはコンテナのロック等でMayaが公開を拒否した場合。
        """
        self._require_valid("接続の公開")
        cmds.container(self._full_name(), edit=True, publishConnections=True)

    def getMembers(self):
        """containerに直接入っているメンバーを取得する。

        MFnContainerNode.getMembers()が返すものをそのまま使う。
        つながっているノードや、入れ子のcontainerの中身はたどらない。DAG階層の子孫を集めるものでもない。

        Returns:
            Nodes: メンバーの新しいオブジェクト。ノードは複製しない。
                並びはMayaが返す順のままで、並べ替えない。
        """
        # Node(obj)と同じ解決(DAGは最初のパス)・型選択を、生成の入口の再判定なしで行う。
        return Nodes._wrap([Node._wrap_resolved(*_resolve_node(obj)) for obj in om2.MFnContainerNode(self.mnode()).getMembers()])

    @undoTransaction("mlibContainerAddMembers")
    def addMembers(self, *members):
        """ノードをメンバーに加える。

        別のcontainerに入っているノードを、無理に移すことはしない。すでにこのcontainerのメンバーなら、何もしない。
        変える前に、すべてのノードがあり、ほかのcontainerに入っていないかを確かめる。

        Args:
            *members (str | Node | Iterable[Node | str]): メンバーに加えるノード。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 対応していない型(数値など)を渡した場合、または名前とNodeなどのオブジェクトを混ぜて渡した場合。
            RuntimeError: ノードが見つからない場合、またはほかのcontainerに入っているノードを含む場合。
        """
        names = Container._resolve_new_members(members, self)
        if names:
            cmds.container(self._full_name(), edit=True, addNode=names)

    def removeMembers(self, *members, all=False, force=False):
        """ノードをメンバーから外す。

        ``all=True`` なら、直接入っているメンバーをすべて外す。
        変える前に、指定したノードがすべてメンバーかを確かめる。メンバーでないノードがあれば、
        force=Trueでもエラーにする。ノードそのものは削除しない。
        containerが入れ子になっている場合、外したノードはふつう親のcontainerのメンバーになる。

        Args:
            all (bool): Trueなら、直接入っているメンバーをすべて外す。既定はFalse。
            force (bool): Trueなら、すべてのcontainerから外す(``container -removeNode -force``)。ロックを外すという意味ではない。既定はFalse。
            *members (Node | str | Iterable[Node]): 外すメンバー。all=Trueとは同時に指定できない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: all・forceがboolでない場合、membersとall=Trueを同時に指定した場合、対応していない型を渡した場合、
                または名前とNodeなどのオブジェクトを混ぜて渡した場合。
            ValueError: メンバーでないノードが含まれる場合。
            RuntimeError: ノードが見つからない(名前に一致しない・削除された)場合。
        """
        _require_bool(all, "all")
        _require_bool(force, "force")
        if all and members:
            raise TypeError("membersとall=Trueは同時に指定できません")
        with undoTransaction("mlibContainerRemoveMembers"):
            if all:
                members = (self.getMembers(),)
            nodes = [Node._resolve_input(node) for node in Nodes._resolve_inputs(members)]
            # Nodeの等価なら__hash__も等しいため、集合での所属判定はリストの`in`と同じ結果になる。
            current = set(self.getMembers())
            if any(node not in current for node in nodes):
                raise ValueError("nodesはすべてこのコンテナのメンバーで指定してください")
            if nodes:
                cmds.container(self._full_name(), edit=True, removeNode=[node._full_name() for node in nodes], force=force)

    @undoTransaction("mlibContainerCreateNode")
    def createNode(self, type, *, name=None):
        """ノードを作り、このcontainerのメンバーにする。

        Args:
            type (str): Mayaのノード型。
            name (str | None): 付けたい名前。既定はNoneで、container名の後ろに ``_`` と型名を付けた名前になる。

        Returns:
            Node: 作ったノード。実際のノード型に合ったクラスのオブジェクトになる。

        Raises:
            ValueError: typeが空文字列、または文字列でない場合。
            RuntimeError: Mayaが知らないtypeの場合。unknownノードは残さない。
        """
        if not isinstance(type, str) or not type:
            raise ValueError("typeは空でない文字列で指定してください")
        node = Node._create_node(type, {"name": name or f"{self.getName()}_{type}", "skipSelect": True})
        self.addMembers(node)
        return node

    @undoTransaction("mlibContainerRemoveContainer")
    def removeContainer(self):
        """containerを解除する。

        直接のメンバーを先に外してから、container自身を取り除く。
        先に外すのは、MayaのremoveContainerがメンバーまで削除してしまうのを防ぐため。

        - container自身のアトリビュートの接続は失われる。出力をつなぎ替えたり、設定を移したりはしない。
        - 通常のdeleteとは、削除される範囲が違う。
        - 成功すると、このオブジェクトは無効になる。

        Returns:
            None: メンバーノードを返す操作ではない。
        """
        # removeContainer単独では未接続のDGメンバーも削除される版がある。
        # 所属を先に外し、メンバーの生存を保証してから空の箱を除去する。
        members = self.getMembers()
        if members:
            cmds.container(self._full_name(), edit=True, removeNode=[node._full_name() for node in members])
        cmds.container(self._full_name(), edit=True, removeContainer=True)

    @undoTransaction("mlibContainerPublishName")
    def publishName(self, name):
        """公開名を作る。

        作った公開名は、まだどのアトリビュートにもバインドされていない。

        Args:
            name (str): 作りたい公開名。

        Returns:
            str: 作成した公開名。

        Raises:
            ValueError: 同じ公開名がすでにある場合。
            RuntimeError: ノードが無効な場合、またはMayaが公開名の作成を拒否した場合。
        """
        self._require_valid("公開名の作成")
        if name in self.getPublishedAttrs():
            raise ValueError(f"パブリッシュ名はすでに存在します: {name}")
        result = cmds.container(self._full_name(), edit=True, publishName=name)
        return result[0] if isinstance(result, (list, tuple)) else result

    def getPublishedAttrs(self):
        """公開名と、バインドされている内部のアトリビュートを取得する。

        バインドされていない公開名の値はNoneになる。
        公開ノードのアンカーは扱わない。Plugの値を取得したり、転送用のアトリビュートを作ったりもしない。

        Returns:
            dict[str, Plug | None]: 公開名からPlugへの新しい辞書。Plugは内部のアトリビュートを指す。
                辞書を変えても、公開名やバインドは変わらない。
        """
        fn = om2.MFnContainerNode(self.mnode())
        result = dict.fromkeys(fn.getPublishedNames(False))
        plugs, names = fn.getPublishedPlugs()
        for plug, name in zip(plugs, names):
            result[name] = Plug._resolve_input(plug)
        return result

    @undoTransaction("mlibContainerBindAttr")
    def bindAttr(self, name, plug):
        """公開名へ内部のアトリビュートをバインドする。

        Args:
            name (str): すでにある、バインドされていない公開名。
            plug (Plug | str): このcontainerの直接のメンバーが持つアトリビュート。

        Returns:
            Plug: 対応付けた内部アトリビュート。

        Raises:
            TypeError: plugの型が不正な場合、または文字列がアトリビュートを指していない場合。
            ValueError: nameがバインドされていない公開名でない場合、またはplugのノードが直接のメンバーでない場合。
            MissingAttributeError: plugの文字列のアトリビュート(またはノード)が無い場合(AttributeErrorの派生)。
            RuntimeError: コンテナが無効な場合、またはplugの文字列が複数に一致する場合。
        """
        self._require_valid("アトリビュートのバインド")
        published = self.getPublishedAttrs()
        if name not in published or published[name] is not None:
            raise ValueError(f"バインドされていないパブリッシュ名を指定してください: {name}")
        plug = Plug._resolve_input(plug)
        if plug.getNode() not in self.getMembers():
            raise ValueError("plugはメンバーのノードのものを指定してください")
        cmds.container(self._full_name(), edit=True, bindAttr=(plug._full_name(), name))
        return plug

    @undoTransaction("mlibContainerPublishAndBind")
    def publishAndBind(self, name, plug):
        """公開名を作り、内部のアトリビュートへバインドする。

        Args:
            name (str): 新しい公開名。
            plug (Plug | str): このcontainerの直接のメンバーが持つアトリビュート。

        Returns:
            Plug: 対応付けた内部アトリビュート。

        Raises:
            TypeError: plugの型が不正な場合、または文字列がアトリビュートを指していない場合。
            ValueError: nameがすでにある公開名の場合、またはplugのノードが直接のメンバーでない場合。
            MissingAttributeError: plugの文字列のアトリビュート(またはノード)が無い場合(AttributeErrorの派生)。
            RuntimeError: コンテナが無効な場合、またはplugの文字列が複数に一致する場合。
        """
        self._require_valid("公開名の作成")
        if name in self.getPublishedAttrs():
            raise ValueError(f"パブリッシュ名はすでに存在します: {name}")
        plug = Plug._resolve_input(plug)
        if plug.getNode() not in self.getMembers():
            raise ValueError("plugはメンバーのノードのものを指定してください")
        cmds.container(self._full_name(), edit=True, publishAndBind=(plug._full_name(), name))
        return plug

    @undoTransaction("mlibContainerUnbindAttr")
    def unbindAttr(self, name):
        """公開名のバインドを外す。

        公開名そのものは残す。

        Args:
            name (str): バインドされている公開名。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: nameが公開名でない場合、またはバインドされていない場合。このときは何も変えない。
        """
        plug = self.getPublishedAttrs().get(name)
        if plug is None:
            raise ValueError(f"バインドされたパブリッシュ名を指定してください: {name}")
        cmds.container(self._full_name(), edit=True, unbindAttr=(plug._full_name(), name))

    @undoTransaction("mlibContainerUnpublishName")
    def unpublishName(self, name):
        """バインドされていない公開名を削除する。

        Args:
            name (str): バインドされていない公開名。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: nameが公開名でない場合、またはバインドされている場合。このときは何も変えない。
        """
        published = self.getPublishedAttrs()
        if name not in published or published[name] is not None:
            raise ValueError(f"バインドされていないパブリッシュ名を指定してください: {name}")
        cmds.container(self._full_name(), edit=True, unpublishName=name)

    @staticmethod
    def _resolve_new_members(members, owner=None):
        """containerへ加えるノードを確かめ、完全な名前の並びにする。

        containerを作る前に呼べるよう、staticmethodにしている(作ってから失敗してUndoで戻すと、
        今の名前空間がルート以外のときにMayaが壊れることがあるため、作る前に確かめる)。

        Args:
            members (tuple): ``addMembers`` が受けた値の並び。
            owner (Container | DagContainer | None): 加える先のcontainer。そのメンバーはほかのcontainerに入っているとみなさない。

        Returns:
            list[str]: 加えるノードの完全な名前。

        Raises:
            RuntimeError: ノードが見つからない場合、またはほかのcontainerに入っているノードを含む場合。
        """
        names = []
        for item in Nodes._resolve_inputs(members):
            name = Node._resolve_input(item)._full_name()
            current = cmds.container(query=True, findContainer=[name])
            if current and (owner is None or Node(current) != owner):
                raise RuntimeError(f"ほかのcontainerに入っているノードは加えられません: {name}({current})")
            if name not in names:
                names.append(name)
        return names
