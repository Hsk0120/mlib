"""mlib.common.progress の progressBar を検証するMaya内テスト。"""

import contextlib
import io
import sys
import unittest
from unittest import mock

import mlib

mlib.reload()
import maya.cmds as cmds

import mlib.common
from mlib.common.progress import ProgressCancelled, _active_bars, _MainProgressBar, progressBar


def _frames(output):
    """出力全体を行頭復帰で区切り、描画ごとの文字列の一覧にする。"""
    return [frame for frame in output.split("\r") if frame]


class _WriteOnlyStream:
    """flush を持たない最小の出力先。"""

    def __init__(self):
        self.parts = []

    def write(self, text):
        self.parts.append(text)


class _BrokenStream:
    """条件に合う書き込みで、呼び出し回数入りの OSError を送出する出力先。

    Args:
        should_fail (Callable[[str], bool]): 書き込む文字列を受け取り、
            失敗させるなら True を返す関数。
    """

    def __init__(self, should_fail):
        self.should_fail = should_fail
        self.parts = []
        self.failures = 0

    def write(self, text):
        if self.should_fail(text):
            self.failures += 1
            raise OSError(f"write failure #{self.failures}")
        self.parts.append(text)


class ProgressBarOutputTest(unittest.TestCase):
    """件数が分かる入力に対する描画内容を検証する。"""

    def test_exact_output_for_known_length(self):
        """長さが分かる並びでは、0件から全件までのバーと割合をCRで上書きし、最後だけ改行で閉じる。"""
        buffer = io.StringIO()
        result = list(progressBar(["a", "b", "c", "d"], width=8, stream=buffer))
        self.assertEqual(result, ["a", "b", "c", "d"])
        self.assertEqual(buffer.getvalue(), "\r|--------|   0% 0/4\r|==------|  25% 1/4\r|====----|  50% 2/4\r|======--|  75% 3/4\r|========| 100% 4/4\n")

    def test_percent_uses_integer_floor_without_float_error(self):
        """割合は整数の演算で切り捨て、100件中29件は29%と表示する。"""
        # 29/100 を浮動小数点で計算すると 28.99... になり得るため、整数演算で 29 になることを確認する。
        buffer = io.StringIO()
        items = list(range(100))
        received = []
        list(progressBar(items, width=10, stream=buffer, notify=received.append))
        self.assertTrue(received[29].endswith(" 29% 29/100"))
        self.assertIn("|==--------|", received[29])
        self.assertTrue(received[-1].endswith("100% 100/100"))

    def test_items_are_returned_unchanged(self):
        """progressBarは渡した要素を同じオブジェクトのまま同じ順で返す。"""
        marker = object()
        items = [marker, None, 0, ""]
        result = list(progressBar(items, stream=io.StringIO()))
        self.assertEqual(len(result), 4)
        self.assertIs(result[0], marker)
        self.assertEqual(result[1:], [None, 0, ""])

    def test_label_is_trimmed_and_separated_by_one_space(self):
        """labelは前後の空白を除き、バーとの間を空白1つで区切って表示する。"""
        buffer = io.StringIO()
        list(progressBar(["x"], label="mlibTest:   ", width=2, stream=buffer))
        self.assertEqual(_frames(buffer.getvalue())[-1], "mlibTest: |==| 100% 1/1\n")

    def test_blank_label_is_omitted(self):
        """空白だけのlabelは表示せず、バーから書き始める。"""
        buffer = io.StringIO()
        list(progressBar(["x"], label="  ", width=2, stream=buffer))
        self.assertTrue(_frames(buffer.getvalue())[0].startswith("|--|"))

    def test_bar_width_is_constant(self):
        """バーの中身の文字数は、どの進み具合でもwidthと同じになる。"""
        received = []
        list(progressBar(range(7), width=5, stream=io.StringIO(), notify=received.append))
        for text in received:
            bar = text.split("|")[1]
            self.assertEqual(len(bar), 5)

    def test_more_items_than_total_keeps_bar_full(self):
        """totalより多い要素を返しても、バーは満杯の100%のまま件数だけ3/2のように進む。"""
        received = []
        list(progressBar(["a", "b", "c"], total=2, width=4, stream=io.StringIO(), notify=received.append))
        self.assertEqual(received[-1], "|====| 100% 3/2")


class ProgressBarUnknownLengthTest(unittest.TestCase):
    """len() を持たない入力と total 指定を検証する。"""

    def test_generator_without_total_shows_count_only(self):
        """totalなしのジェネレーターでは、バーと割合を出さず「件数/?」だけを表示する。"""
        buffer = io.StringIO()
        generator = (value * 2 for value in range(3))
        result = list(progressBar(generator, label="scan", stream=buffer))
        self.assertEqual(result, [0, 2, 4])
        self.assertEqual(_frames(buffer.getvalue()), ["scan 0/?", "scan 1/?", "scan 2/?", "scan 3/?\n"])
        self.assertNotIn("%", buffer.getvalue())

    def test_generator_with_explicit_total_shows_bar(self):
        """ジェネレーターにtotalを渡すと、バーと割合を表示する。"""
        received = []
        generator = iter(["a", "b"])
        list(progressBar(generator, total=2, width=2, stream=io.StringIO(), notify=received.append))
        self.assertEqual(received, ["|--|   0% 0/2", "|=-|  50% 1/2", "|==| 100% 2/2"])

    def test_empty_generator_produces_no_output(self):
        """空のジェネレーターでは、streamにもnotifyにも何も出さない。"""
        buffer = io.StringIO()
        received = []
        result = list(progressBar(iter([]), stream=buffer, notify=received.append))
        self.assertEqual(result, [])
        self.assertEqual(buffer.getvalue(), "")
        self.assertEqual(received, [])


class ProgressBarLifecycleTest(unittest.TestCase):
    """空入力、notify、途中終了の扱いを検証する。"""

    def test_empty_sequence_produces_no_output(self):
        """空のlistでは、streamにもnotifyにも何も出さない。"""
        buffer = io.StringIO()
        received = []
        result = list(progressBar([], stream=buffer, notify=received.append))
        self.assertEqual(result, [])
        self.assertEqual(buffer.getvalue(), "")
        self.assertEqual(received, [])

    def test_notify_receives_each_drawn_line_without_control_characters(self):
        """notifyは描画した行をCRや改行なしの文字列で、0件の表示を含めて1行ずつ受け取る。"""
        buffer = io.StringIO()
        received = []
        list(progressBar(["x", "y"], width=4, stream=buffer, notify=received.append))
        # 最初の要素を取り出した時点の0件表示と、各要素の処理後で計3回。
        self.assertEqual(received, ["|----|   0% 0/2", "|==--|  50% 1/2", "|====| 100% 2/2"])
        for text in received:
            self.assertNotIn("\r", text)
            self.assertNotIn("\n", text)
        self.assertEqual(_frames(buffer.getvalue())[:-1], received[:-1])

    def test_notify_return_value_is_ignored(self):
        """notifyの戻り値は使わず、要素をそのまま返す。"""
        result = list(progressBar(["a"], stream=io.StringIO(), notify=lambda text: "ignored"))
        self.assertEqual(result, ["a"])

    def test_progress_counts_only_finished_items(self):
        """要素を受け取った時点ではまだ処理済みに数えず、次の要素を求めたときに件数が進む。"""
        received = []
        iterator = progressBar(["a", "b", "c"], width=3, stream=io.StringIO(), notify=received.append)
        self.assertEqual(next(iterator), "a")
        # 最初の要素を受け取った直後は、まだ1件も処理済みではない。
        self.assertEqual(received, ["|---|   0% 0/3"])
        self.assertEqual(next(iterator), "b")
        self.assertEqual(received[-1], "|=--|  33% 1/3")
        iterator.close()

    def test_break_closes_line_with_newline(self):
        """途中でやめてcloseすると、行を改行1つで閉じ、件数は処理済みの分で止まる。"""
        buffer = io.StringIO()
        received = []
        iterator = progressBar(["a", "b", "c", "d"], width=4, stream=buffer, notify=received.append)
        for item in iterator:
            if item == "b":
                break
        iterator.close()
        self.assertTrue(buffer.getvalue().endswith("\n"))
        self.assertEqual(buffer.getvalue().count("\n"), 1)
        self.assertEqual(received[-1], "|=---|  25% 1/4")

    def test_exception_in_loop_body_closes_line(self):
        """ループの中で例外が出ても、closeで行を改行で閉じる。"""
        buffer = io.StringIO()
        iterator = progressBar(["a", "b"], stream=buffer)
        with self.assertRaises(RuntimeError):
            for _ in iterator:
                raise RuntimeError("stop")
        iterator.close()
        self.assertTrue(buffer.getvalue().endswith("\n"))

    def test_notify_error_on_first_draw_closes_line(self):
        """最初の描画でnotifyが例外を出しても、書いた行を改行で閉じてからその例外を伝える。"""
        # 最初の描画で notify が失敗しても、書き出し済みの行は改行で閉じてから例外を伝える。
        buffer = io.StringIO()

        def failing_notify(text):
            raise RuntimeError("notify failed")

        iterator = progressBar(["a", "b"], width=2, stream=buffer, notify=failing_notify)
        with self.assertRaises(RuntimeError):
            next(iterator)
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/2\n")

    def test_notify_error_on_later_draw_closes_line(self):
        """2回目の描画でnotifyが例外を出しても、行を改行1つで閉じてからその例外を伝える。"""
        buffer = io.StringIO()
        calls = []

        def notify_fails_on_second_call(text):
            calls.append(text)
            if len(calls) == 2:
                raise RuntimeError("notify failed")

        iterator = progressBar(["a", "b"], width=2, stream=buffer, notify=notify_fails_on_second_call)
        self.assertEqual(next(iterator), "a")
        with self.assertRaises(RuntimeError):
            next(iterator)
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/2\r|=-|  50% 1/2\n")
        self.assertEqual(buffer.getvalue().count("\n"), 1)


class ProgressBarStreamFailureTest(unittest.TestCase):
    """出力先への書き込みが失敗した場合に、先に起きた例外が伝わることを検証する。"""

    def test_first_write_failure_is_not_replaced_by_closing_newline(self):
        """最初の書き込みのOSErrorは、行を閉じる改行の失敗で置き換わらずに伝わる。"""
        # 書き込みが毎回失敗する出力先。行を閉じる改行の失敗(2回目)で置き換わらないこと。
        stream = _BrokenStream(lambda text: True)
        iterator = progressBar(["a", "b"], stream=stream)
        with self.assertRaises(OSError) as caught:
            next(iterator)
        self.assertEqual(str(caught.exception), "write failure #1")
        self.assertEqual(stream.failures, 2)

    def test_later_write_failure_is_not_replaced_by_closing_newline(self):
        """2回目の書き込みのOSErrorは、行を閉じる改行の失敗で置き換わらずに伝わる。"""
        stream = _BrokenStream(lambda text: "1/2" in text or text == "\n")
        iterator = progressBar(["a", "b"], width=2, stream=stream)
        self.assertEqual(next(iterator), "a")
        with self.assertRaises(OSError) as caught:
            next(iterator)
        self.assertEqual(str(caught.exception), "write failure #1")
        self.assertEqual(stream.parts, ["\r|--|   0% 0/2"])

    def test_source_error_wins_over_closing_newline_failure(self):
        """反復する対象が出したValueErrorは、行を閉じる改行の失敗より優先して伝わる。"""

        # 反復対象そのものが途中で失敗した場合も、その例外が伝わること。
        def source():
            yield "a"
            raise ValueError("source failed")

        stream = _BrokenStream(lambda text: text == "\n")
        iterator = progressBar(source(), stream=stream)
        self.assertEqual(next(iterator), "a")
        with self.assertRaises(ValueError) as caught:
            next(iterator)
        self.assertEqual(str(caught.exception), "source failed")
        self.assertEqual(stream.failures, 1)
        self.assertEqual(stream.parts, ["\r0/?", "\r1/?"])

    def test_closing_newline_failure_on_early_close_is_not_raised(self):
        """途中でcloseしたときの改行の失敗は、例外として送出しない。"""
        # break 後の close では、改行の失敗を送出しない(GeneratorExit を優先する)。
        stream = _BrokenStream(lambda text: text == "\n")
        iterator = progressBar(["a", "b"], stream=stream)
        self.assertEqual(next(iterator), "a")
        iterator.close()
        self.assertEqual(stream.failures, 1)

    def test_closing_newline_failure_after_completion_is_raised(self):
        """最後まで反復したあとの改行の失敗は、OSErrorとして呼び出し側へ伝える。"""
        # 反復が最後まで終わった後の改行の失敗は、捨てずに呼び出し側へ伝える。
        stream = _BrokenStream(lambda text: text == "\n")
        with self.assertRaises(OSError) as caught:
            list(progressBar(["a"], width=2, stream=stream))
        self.assertEqual(str(caught.exception), "write failure #1")
        self.assertEqual(stream.parts, ["\r|--|   0% 0/1", "\r|==| 100% 1/1"])


class ProgressBarStreamTest(unittest.TestCase):
    """出力先の解決、flush を持たない出力先、パッケージからの公開を検証する。"""

    def test_default_stream_is_resolved_at_call_time(self):
        """streamを省くと、呼び出した時点のsys.stdoutへ書く(redirect_stdoutが効く)。"""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            result = list(progressBar(["a"], width=2, gui=False))
        self.assertEqual(result, ["a"])
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")

    def test_stream_without_flush_is_supported(self):
        """flushを持たないstreamにも、同じ表示を書ける。"""
        stream = _WriteOnlyStream()
        list(progressBar(["a"], width=2, stream=stream))
        self.assertEqual("".join(stream.parts), "\r|--|   0% 0/1\r|==| 100% 1/1\n")

    def test_exported_from_common_package(self):
        """mlib.common.progressBarは、progressモジュールのprogressBarと同じ関数。"""
        self.assertIs(mlib.common.progressBar, progressBar)


class ProgressBarValidationTest(unittest.TestCase):
    """引数の検証が反復前(呼び出し時)に行われることを検証する。"""

    def test_invalid_width_raises_immediately(self):
        """widthが0ならValueError、floatやboolならTypeErrorを、反復の前に送出する。"""
        with self.assertRaises(ValueError):
            progressBar(["a"], width=0)
        with self.assertRaises(TypeError):
            progressBar(["a"], width=2.5)
        with self.assertRaises(TypeError):
            progressBar(["a"], width=True)

    def test_invalid_total_raises_immediately(self):
        """totalが負ならValueError、strならTypeErrorを、反復の前に送出する。"""
        with self.assertRaises(ValueError):
            progressBar(["a"], total=-1)
        with self.assertRaises(TypeError):
            progressBar(["a"], total="3")

    def test_non_str_label_raises_immediately(self):
        """labelがstrでない(Noneや数値)と、反復の前にTypeErrorを送出する。"""
        # 反復を始める前(呼び出し時)に型の誤りを検出する。
        with self.assertRaises(TypeError):
            progressBar(["a"], label=None)
        with self.assertRaises(TypeError):
            progressBar(["a"], label=3)

    def test_options_are_keyword_only(self):
        """labelなどの指定はキーワード専用で、位置で渡すとTypeError。"""
        with self.assertRaises(TypeError):
            progressBar(["a"], "label")

    def test_invalid_gui_raises_immediately(self):
        """guiがboolでない(1・"yes"・0.0)と、反復の前にTypeErrorを送出する。"""
        for value in (1, "yes", 0.0):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    progressBar(["a"], gui=value)


@unittest.skipUnless(cmds.about(batch=True), "Batch-only output selection")
class ProgressBarBatchTest(unittest.TestCase):
    """バッチ・mayapyでは自動でテキストを出力し、gui=Trueは使えないことを検証する。"""

    def test_auto_uses_text_in_batch(self):
        """バッチモードでguiを省くと、標準出力へ文字のバーを書く。"""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            result = list(progressBar(["a"], width=2))
        self.assertEqual(result, ["a"])
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")

    def test_gui_true_raises_in_batch(self):
        """バッチモードでgui=Trueを渡すとRuntimeError。"""
        with self.assertRaises(RuntimeError):
            progressBar(["a"], gui=True)


@unittest.skipIf(cmds.about(batch=True), "Requires Maya GUI main progress bar")
class ProgressBarGuiTest(unittest.TestCase):
    """Maya GUIではメインプログレスバーを使い、テキストを書かないことを検証する。"""

    def setUp(self):
        import maya.mel as mel

        self.bar = mel.eval("global string $gMainProgressBar; $mlibTestBar = $gMainProgressBar;")

    def test_main_bar_is_used_without_text(self):
        """GUIではメインのプログレスバーのprogress・maxValue・statusを進め、標準出力には書かずnotifyには渡す。"""
        buffer = io.StringIO()
        received = []
        states = []
        with contextlib.redirect_stdout(buffer):
            states.extend(
                (
                    cmds.progressBar(self.bar, query=True, progress=True),
                    cmds.progressBar(self.bar, query=True, maxValue=True),
                    cmds.progressBar(self.bar, query=True, status=True),
                )
                for _item in progressBar(["a", "b", "c"], label="demo", width=4, notify=received.append)
            )
        self.assertEqual(buffer.getvalue(), "")
        self.assertEqual([state[0] for state in states], [0, 1, 2])
        self.assertEqual({state[1] for state in states}, {3})
        self.assertEqual(states[0][2], "demo 0/3")
        self.assertEqual(received[-1], "demo |====| 100% 3/3")
        self.assertEqual(len(received), 4)

    def test_explicit_stream_and_gui_false_use_text(self):
        """GUIでも、streamを渡すかgui=Falseにすると文字のバーを書く。"""
        buffer = io.StringIO()
        list(progressBar(["a"], width=2, stream=buffer))
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            list(progressBar(["a"], width=2, gui=False))
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")

    def test_nested_progress_falls_back_to_text(self):
        """メインのバーを使用中の内側のprogressBarは文字の表示になってgui=TrueはRuntimeError、外側が終わると再び使える。"""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            for _ in progressBar(["outer"]):
                inner = list(progressBar(["x"], width=2))
                self.assertEqual(inner, ["x"])
                with self.assertRaises(RuntimeError):
                    progressBar(["y"], gui=True)
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")
        # 外側の反復が終われば、再びメインプログレスバーを使える。
        self.assertEqual(list(progressBar(["z"], gui=True)), ["z"])

    def test_break_ends_progress(self):
        """途中でcloseすると使用中の登録が外れ、次のprogressBar(gui=True)がメインのバーを開ける。"""
        iterator = progressBar(range(5))
        next(iterator)
        iterator.close()
        # 閉じた後は同じバーを再び開ける(使用中の登録が解除されている)。
        self.assertEqual(list(progressBar(range(2), gui=True)), [0, 1])

    def test_cancel_raises_progress_cancelled(self):
        """中止が照会されるとKeyboardInterruptの派生のProgressCancelledを送出し、そのあともメインのバーを開ける。"""
        self.assertTrue(issubclass(ProgressCancelled, KeyboardInterrupt))
        self.assertIs(mlib.ProgressCancelled, ProgressCancelled)
        processed = []
        original = cmds.progressBar

        def cancelled(*args, **kwargs):
            # Escキーの入力は自動化できないため、中止の照会だけを差し替える。
            if kwargs.get("query") and kwargs.get("isCancelled"):
                return True
            return original(*args, **kwargs)

        cmds.progressBar = cancelled
        try:
            with self.assertRaises(ProgressCancelled):
                processed.extend(progressBar(range(5)))
        finally:
            cmds.progressBar = original
        self.assertEqual(processed, [0])
        self.assertEqual(list(progressBar(range(2), gui=True)), [0, 1])


class _FakeMainBar:
    """cmds.progressBar の代役。編集の引数を記録し、中止と閉じる処理の失敗を差し込める。"""

    def __init__(self, name="mlibFakeMainBar"):
        self.name = name
        self.exists = True
        self.cancelled = False
        self.fail_end = False
        self.edits = []

    def __call__(self, bar, **kwargs):
        if kwargs.get("exists"):
            return bar == self.name and self.exists
        if kwargs.get("query"):
            if kwargs.get("isCancelled"):
                return self.cancelled
            raise AssertionError(kwargs)
        if kwargs.get("edit"):
            if kwargs.get("endProgress") and self.fail_end:
                raise RuntimeError("endProgress failed")
            self.edits.append({key: value for key, value in kwargs.items() if key != "edit"})
            return None
        raise AssertionError(kwargs)


class ProgressBarSimulatedMainBarTest(unittest.TestCase):
    """mayapyでも、メインのプログレスバーの代役でGUIの経路(開始・更新・中止・終了)を確かめる。"""

    def setUp(self):
        import maya.mel as mel

        self.fake = _FakeMainBar()
        self.mel_answer = self.fake.name
        original_about = cmds.about

        def about(*args, **kwargs):
            if kwargs.get("batch"):
                return False
            return original_about(*args, **kwargs)

        def mel_eval(command):
            if isinstance(self.mel_answer, Exception):
                raise self.mel_answer
            return self.mel_answer

        for owner, name, value in ((cmds, "about", about), (cmds, "progressBar", self.fake), (mel, "eval", mel_eval)):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_main_bar_progress_and_status(self):
        """開始でmaxValueと見出し付きの状態を設定し、1件ごとにprogressを進め、最後にendProgressで閉じる。"""
        received = []
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            result = list(progressBar(["a", "b", "c"], label="demo ", width=4, notify=received.append))
        self.assertEqual(result, ["a", "b", "c"])
        self.assertEqual(buffer.getvalue(), "")
        begin = self.fake.edits[0]
        self.assertTrue(begin["beginProgress"])
        self.assertTrue(begin["isInterruptable"])
        self.assertEqual((begin["minValue"], begin["maxValue"], begin["status"]), (0, 3, "demo 0/3"))
        self.assertEqual(self.fake.edits[1], {"progress": 0})
        updates = [edit for edit in self.fake.edits[2:] if "status" in edit]
        self.assertEqual([(edit["progress"], edit["status"]) for edit in updates], [(1, "demo 1/3"), (2, "demo 2/3"), (3, "demo 3/3")])
        self.assertEqual(self.fake.edits[-1], {"endProgress": True})
        self.assertEqual(received[0], "demo |----|   0% 0/3")
        self.assertEqual(received[-1], "demo |====| 100% 3/3")

    def test_draw_returns_the_text_given_to_notify(self):
        """メインのバーの draw は、notifyへ渡すものと同じ表示文字列を返す(通知先が無くても返す)。"""
        received = []
        for notify in (received.append, None):
            with self.subTest(notify=notify is not None):
                line = _MainProgressBar("demo", 2, 4, self.fake.name, notify)
                self.assertEqual(line.draw(), "demo |----|   0% 0/2")
                line.done = 1
                self.assertEqual(line.draw(), "demo |==--|  50% 1/2")
                _active_bars.discard(self.fake.name)
        self.assertEqual(received, ["demo |----|   0% 0/2", "demo |==--|  50% 1/2"])

    def test_unknown_total_keeps_progress_zero(self):
        """長さの分からない反復は、maxValue=1・progress=0のまま、状態に件数と?を出す(見出しが空なら件数だけ)。"""
        list(progressBar(iter("ab")))
        self.assertEqual(self.fake.edits[0]["maxValue"], 1)
        self.assertEqual(self.fake.edits[0]["status"], "0/?")
        updates = [edit for edit in self.fake.edits if "status" in edit and "progress" in edit]
        self.assertEqual([(edit["progress"], edit["status"]) for edit in updates], [(0, "1/?"), (0, "2/?")])

    def test_cancel_raises_and_closes(self):
        """中止されたらProgressCancelledを送出し、バーを閉じて、次の反復でまた使える。"""
        processed = []
        self.fake.cancelled = True
        with self.assertRaises(ProgressCancelled):
            processed.extend(progressBar(range(3), gui=True))
        self.assertEqual(processed, [0])
        self.assertEqual(self.fake.edits[-1], {"endProgress": True})
        self.fake.cancelled = False
        self.assertEqual(list(progressBar(range(2), gui=True)), [0, 1])

    def test_nested_progress_uses_text(self):
        """使用中のバーは入れ子で開き直さず、テキストへ切り替える。gui=Trueの入れ子はRuntimeError。"""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            for _ in progressBar(["outer"]):
                self.assertEqual(list(progressBar(["x"], width=2)), ["x"])
                with self.assertRaises(RuntimeError):
                    progressBar(["y"], gui=True)
        self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")
        self.assertEqual(sum(1 for edit in self.fake.edits if edit.get("beginProgress")), 1)

    def test_end_failure_is_raised_only_after_completion(self):
        """最後まで回したあとの閉じる処理の失敗は送出し、本文の例外があればそちらを優先する。"""
        self.fake.fail_end = True
        with self.assertRaises(RuntimeError):
            list(progressBar(range(2), gui=True))
        with self.assertRaises(ValueError):
            for _ in progressBar(range(2), gui=True):
                raise ValueError("body")
        # 失敗しても使用中の登録は外れるので、次の反復でまたバーを使える。
        self.fake.fail_end = False
        self.assertEqual(list(progressBar(range(1), gui=True)), [0])

    def test_empty_input_does_not_open_bar(self):
        """入力が空ならバーを開かず、通知もせず、使用中の登録も残さない(次の反復でバーを使える)。"""
        from mlib.common import progress as progress_module

        received = []
        self.assertEqual(list(progressBar([], gui=True, notify=received.append)), [])
        self.assertEqual(list(progressBar(iter(()), gui=True)), [])
        self.assertEqual((self.fake.edits, received), ([], []))
        self.assertNotIn(self.fake.name, progress_module._active_bars)
        self.assertEqual(list(progressBar(["a"], gui=True)), ["a"])
        self.assertTrue(self.fake.edits[0]["beginProgress"])

    def test_finish_before_begin_does_not_end_progress(self):
        """表示を始める前に閉じても endProgress を呼ばず、使用中の登録だけを外す。"""
        from mlib.common import progress as progress_module

        bar = progress_module._MainProgressBar("demo", 2, 4, self.fake.name, None)
        progress_module._active_bars.add(self.fake.name)
        bar.finish()
        self.assertEqual(self.fake.edits, [])
        self.assertNotIn(self.fake.name, progress_module._active_bars)

    def test_unavailable_bar_falls_back_to_text(self):
        """バーの名前が取れない・バーが無い場合は自動でテキストにし、gui=TrueはRuntimeError。"""
        for answer in (RuntimeError("no variable"), "", "mlibNoSuchBar"):
            with self.subTest(answer=answer):
                self.mel_answer = answer
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    self.assertEqual(list(progressBar(["a"], width=2)), ["a"])
                self.assertEqual(buffer.getvalue(), "\r|--|   0% 0/1\r|==| 100% 1/1\n")
                with self.assertRaises(RuntimeError):
                    progressBar(["a"], gui=True)
        self.assertEqual(self.fake.edits, [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
