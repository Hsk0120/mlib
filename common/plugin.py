"""Mayaのロード済み/登録済みプラグインを扱う。"""

import maya.cmds as cmds

from ..core.registry import _clear_type_hierarchy_cache
from ..decorator import _require_bool
from .versionedItem import _VersionedItem

# 旧構成からreloadした場合も、移動したコレクションクラスを残さない。
globals().pop("Plugins", None)

# Versionへ集約した旧関数参照をreload時に残さない。
for _name in ("parse_version", "is_at_least", "format_version"):
    globals().pop(_name, None)


class Plugin(_VersionedItem):
    """名前で指すMayaのプラグイン(.mll/.py/.so)。作るときには、存在するかを確かめない。

    名前は、拡張子を除いたプラグインファイル名(``"matrixNodes"`` など)で指定する。

    Examples:
        >>> plugin = mlib.Plugin("matrixNodes")
        >>> plugin.load(skipExisting=True)
        >>> plugin.isLoaded()
    """

    _HIK_NODE_TYPES = frozenset(("HIKCharacterNode", "HIKSolverNode", "HIKRetargeterNode", "HIKControlSetNode", "HIKSkeletonGeneratorNode"))

    def __eq__(self, other):
        """プラグイン名で、同じプラグインか判定する。

        Args:
            other (object): 比べる相手。

        Returns:
            bool | types.NotImplementedType: Pluginどうしなら、名前が同じときTrue。
                型が違えばNotImplemented。
        """
        if not isinstance(other, Plugin):
            return NotImplemented
        return self._name == other._name

    def __hash__(self):
        """プラグイン名を使ったハッシュ値を返す。

        Returns:
            int: 保持している名前のハッシュ。
        """
        return hash(self._name)

    def __repr__(self):
        """デバッグ用に、クラス名とプラグイン名を含む表示を返す。

        Returns:
            str: 型名とプラグイン名を含む文字列。
        """
        return f"{type(self).__name__}({self._name!r})"

    @classmethod
    def ensureNodePlugin(cls, nodeType):
        """指定したノード型に必要な、Maya標準のプラグインをロードする。

        Args:
            nodeType (str): 作るMayaのノード型。HumanIKの型でなければ何もしない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: nodeTypeが文字列でない場合。
            RuntimeError: Mayaがプラグインのロードを拒否した場合。
        """
        if not isinstance(nodeType, str):
            raise TypeError(f"nodeTypeはstrで指定してください: {nodeType.__class__.__name__}")
        if nodeType in cls._HIK_NODE_TYPES:
            cls("mayaHIK").load(skipExisting=True)

    @classmethod
    def loaded(cls):
        """ロードされているプラグインを取得する。

        Returns:
            list[Plugin]: プラグインの一覧。Mayaが返す順に並ぶ。
        """
        return [cls(name) for name in (cmds.pluginInfo(query=True, listPlugins=True) or [])]

    @classmethod
    def listUnknown(cls):
        """シーンが必要としているのに見つからない、未知のプラグインの名前を取得する。

        ``cmds.unknownPlugin(query=True, list=True)`` と同じ。読み込んだファイルの ``requires`` に
        書かれていて、Mayaが見つけられなかったプラグインが対象。

        Returns:
            list[str]: 未知のプラグインの名前。無ければ空リスト。
        """
        return list(cmds.unknownPlugin(query=True, list=True) or [])

    @classmethod
    def removeUnknownPluginRecords(cls, names=None):
        """未知のプラグインの記録を、シーンから外す。

        ``cmds.unknownPlugin(name, remove=True)`` と同じ。外した記録は、保存するファイルの ``requires`` に
        書かれなくなる。未知のノード(:meth:`listUnknownNodes`)は残るので、必要なら別に削除する。
        ``cmds.unknownPlugin`` はUndoに記録されないため、この操作はUndoできない。

        Args:
            names (str | list[str] | None): 外すプラグインの名前。Noneなら未知のプラグインすべて。既定はNone。

        Returns:
            list[str]: 外したプラグインの名前(指定した順)。

        Raises:
            TypeError: namesが文字列・文字列のリストかタプル・Noneのどれでもない場合。
            ValueError: 未知のプラグインに無い名前を含む場合(このときは何も外さない)。
        """
        unknown = cls.listUnknown()
        if names is None:
            targets = unknown
        elif isinstance(names, str):
            targets = [names]
        elif isinstance(names, (list, tuple)) and all(isinstance(name, str) for name in names):
            targets = list(names)
        else:
            raise TypeError("namesはstrか、strのリストか、Noneで指定してください")
        missing = [name for name in targets if name not in unknown]
        if missing:
            raise ValueError(f"不明なプラグインではありません: {', '.join(missing)}")
        removed = []
        for name in targets:
            if name in removed:
                continue
            cmds.unknownPlugin(name, remove=True)
            removed.append(name)
        return removed

    @classmethod
    def listUnknownNodes(cls):
        """型が分からない、未知のノードを取得する。

        対象は ``unknown``・``unknownDag``・``unknownTransform`` のノード。プラグインが見つからない
        ファイルを読み込んだときに、Mayaが元の型の代わりに作るノード。

        Returns:
            Nodes: 未知のノード。``cmds.ls`` の順に並ぶ。無ければ空の集まり。
        """
        # commonの初期化時にnodesを読み込まないよう、使用時にNodeを読み込む。
        from ..nodes.node import Node, Nodes

        names = cmds.ls(type=["unknown", "unknownDag", "unknownTransform"], long=True) or []
        return Nodes._wrap([Node(name) for name in names])

    def isRegistered(self):
        """Mayaがこのプラグインを認識しているか判定する。

        Returns:
            bool: 登録されていれば(ロード済みか、ロードしていないが見つけられれば) True。
                知らないプラグイン名ではFalse。
        """
        return bool(cmds.pluginInfo(self._name, query=True, registered=True))

    def isLoaded(self):
        """プラグインが現在ロードされているか判定する。

        Returns:
            bool: ロードされていればTrue。知らないプラグイン名でも、例外にはならずFalseを返す。
        """
        return bool(cmds.pluginInfo(self._name, query=True, loaded=True))

    def getPath(self):
        """プラグインファイルの絶対パスを取得する。

        Returns:
            str | None: 登録されているプラグインのファイルパス。登録されていない場合はNone。
        """
        if not self.isRegistered():
            return None
        return cmds.pluginInfo(self._name, query=True, path=True) or None

    def load(self, *, skipExisting=False, **kwargs):
        """プラグインをロードする。

        うまくロードできたら、mlibが持つノード型の継承のキャッシュを消す。
        次にクラスを選ぶときに、Mayaへ問い合わせ直す。
        cmds.loadPluginを直接使ってロードした場合の変化は、ここでは見張らない。

        Args:
            skipExisting (bool): Trueなら、すでに目的の状態のときは何もしない。既定はFalse。すでにロードされているときは、キャッシュも消さない。何度呼んでも結果は同じになる。
            **kwargs (object): ``cmds.loadPlugin`` に渡す、そのほかのキーワード引数(``quiet=True`` など)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: skipExistingがboolでない場合。
            RuntimeError: Mayaがロードを拒否した場合、または初期化のあともロードされていない場合。

        Note:
            ``cmds.loadPlugin`` と同じく、Undoに記録されない(Undoで取り消せない)。
        """
        _require_bool(skipExisting, "skipExisting")
        if skipExisting and self.isLoaded():
            return
        cmds.loadPlugin(self._name, **kwargs)
        # Pythonプラグインの初期化失敗は、例外なしのNoneとして返る場合がある。
        # 戻り値だけでは既にロード済みのquiet呼出しと区別できないため状態を照会する。
        if not self.isLoaded():
            raise RuntimeError(f"プラグインの初期化が完了しませんでした: {self._name}")
        _clear_type_hierarchy_cache()

    def unload(self, *, force=False):
        """プラグインをアンロードする。

        うまくアンロードできたら、mlibが持つノード型の継承のキャッシュを消す。
        ロードされていないプラグインでは、Mayaが警告を出すだけで、例外にはならない。

        Args:
            force (bool): Trueなら、使われていても強制的にアンロードする。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: forceがboolでない場合。
            RuntimeError: Mayaがアンロードを拒否した場合(使用中のノードがありforce=Falseの場合など)。

        Note:
            ``cmds.unloadPlugin`` と同じく、Undoに記録されない(Undoで取り消せない)。
        """
        _require_bool(force, "force")
        cmds.unloadPlugin(self._name, force=force)
        _clear_type_hierarchy_cache()

    def _version_text(self):
        """Mayaが返すプラグインの版の文字列を、そのまま取得する。

        Returns:
            str | None: 手を加えていない版の文字列。登録されていない場合と、空の場合はNone。
        """
        if not self.isRegistered():
            return None
        return cmds.pluginInfo(self._name, query=True, version=True) or None
