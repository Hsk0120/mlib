"""Mayaのclusterデフォーマを扱う。"""

from .geometryFilter import GeometryFilter


class Cluster(GeometryFilter):
    """Mayaのclusterデフォーマを扱うクラス。

    Examples:
        >>> cluster = mlib.createDeformer("cluster", "body_geo.vtx[0:20]", name="chest_cluster")
        >>> handle = cluster.getWeightedNode()
    """

    def getWeightedNode(self):
        """このクラスターのハンドル(Transform)を取得する。

        ``matrix`` アトリビュートの接続元のノードを返す。

        Returns:
            Node | None: クラスターハンドルのTransform。見つからない場合は ``None``。
        """
        source = self.getPlug("matrix").getConnections(input=True)
        return None if source is None else source.getNode()
