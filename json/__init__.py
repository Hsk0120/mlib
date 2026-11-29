"""シーンのデータをJSONへ保存・復元するための部品。

数学型の変換(:mod:`.codec`)、ヘッダー付きのファイル(:mod:`.file`)、ノード・Plugの参照、
名前の対応づけ、適用の結果(:class:`ValidationReport`)を持つ。

1つのノードが持つデータ(スキンウェイトなど)は、それぞれのノードのクラスのメソッドで保存する。
複数のノードにまたがるデータ(ポーズ・アニメーションなど)の保存は、ここには置かない(使う側のツールが持つ)。
"""

# reloadの前から残っている公開の値を、新しい公開一覧を作る前に取り除く。
for _name in globals().get("__all__", ()):
    globals().pop(_name, None)

from . import codec, file
from .file import Header
from .nameMapping import NameMapping
from .nodeRef import NodeRef
from .plugRef import PlugRef
from .validationReport import ValidationReport

__all__ = ["Header", "NameMapping", "NodeRef", "PlugRef", "ValidationReport", "codec", "file"]
