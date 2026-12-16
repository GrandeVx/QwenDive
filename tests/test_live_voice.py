import argparse
import io
import json
import os
import secrets
import threading
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from lab import live_voice as voice
from lab.web_check import act


@patch("lab.live_voice.print")
class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.session = voice.Session()
        self.stt = Mock()
        self.stt.FinalResult.return_value = '{"text":""}'
        self.silence = bytes(2 * voice.BLOCK)
        self.browser = Mock()
        self.browser.size.return_value = (800, 600)
        self.browser.png.return_value = b"png"
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.args = argparse.Namespace(output=Path(tmp.name), max_edge=1280, steps=3)

    def test_partial_is_preview_only_and_latest_wins(self, _):
        self.stt.AcceptWaveform.return_value = False
        self.stt.PartialResult.side_effect = ['{"partial":"a"}', '{"partial":"a"}', '{"partial":"b"}']
        voice.listen(self.session, self.stt, [self.silence] * 3, False)
        with patch("lab.live_voice.next_action", return_value="C Data|500 400") as predict:
            voice.perceive(self.browser, self.args, self.session)
        predict.assert_called_once()
        self.assertEqual(predict.call_args.args[1], "b")
        self.assertEqual(self.session.latest[0], 2)
        self.browser.click.assert_not_called()

    def test_interrupt_before_next_word(self, _):
        self.stt.AcceptWaveform.side_effect = [True, False, False]
        self.stt.Result.return_value = '{"text":"uno"}'
        self.stt.PartialResult.return_value = '{"partial":""}'
        loud = b"\\x00\\x10" * voice.BLOCK
        voice.listen(self.session, self.stt, [self.silence, loud, loud], False)
        self.assertFalse(self.session.current(1))
        self.assertEqual(self.session.latest[1], "activity")

    def test_interruption_during_prediction(self, _):
        self.session.publish("final", "uno")
        def predict(*args, **kwargs):
            self.session.publish("partial", "due")
            return "C 500 400"
        trace = io.StringIO()
        with patch("lab.web_check.time.sleep"), patch("lab.web_check.next_action", side_effect=predict):
            result = act(self.browser, self.args, "uno", trace, {}, current=lambda: self.session.current(1))
        self.assertEqual(result, "interrupted")
        self.assertTrue(json.loads(trace.getvalue())["interrupted"])
        self.browser.click.assert_not_called()

    def test_interruption_during_freshness_check(self, _):
        self.session.publish("final", "uno")
        def pixels(data):
            self.session.publish("activity")
            return data
        with patch("lab.web_check.time.sleep"), patch("lab.web_check.pixels", side_effect=pixels), \
                patch("lab.web_check.next_action", return_value="C 500 400"):
            result = act(self.browser, self.args, "uno", io.StringIO(), {},
                         current=lambda: self.session.current(1))
        self.assertEqual(result, "interrupted")
        self.browser.click.assert_not_called()

    def test_superseded_request_is_context_only(self, _):
        self.session.publish("final", "le spedizioni di aprile in ritardo")
        self.session.publish("partial", "anzi")
        self.session.publish("final", "anzi quelle consegnate")
        self.session.done = True
        first = "VIEW|spedizioni|mese=aprile|stato=in ritardo"
        second = "VIEW|spedizioni|mese=aprile|stato=consegnate"
        with patch("lab.live_voice.resolve_goal", side_effect=[first, second]) as resolve, \
                patch("lab.live_voice.act", return_value="F") as run:
            voice.perceive(self.browser, self.args, self.session)
        self.assertEqual(resolve.call_args.args, (first, "anzi quelle consegnate"))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[2], "Spedizioni. Mese: aprile. Stato: consegnate.")

    def test_explicit_clear_does_not_restore_view_or_rewrite_edits(self, _):
        speech = "modifica solo la seconda riga"
        self.assertEqual(voice.unpack_goal("TASK|modifica riga", speech), ("", speech))
        self.assertEqual(voice.unpack_goal("TASK|azzera", "azzera"), ("", "azzera"))

    def test_stop_or_malformed_goal_does_not_execute(self, _):
        for result in ("STOP", "TASK|", "VIEW|test|missing", "VIEW|x|a=1|A=2", "VIEW|x\nTASK|y"):
            self.assertEqual(voice.unpack_goal(result, "test"), ("", ""))

    def test_preview_uses_view_without_committing_partial(self, _):
        self.session.publish("final", "le spedizioni di aprile")
        self.session.publish("partial", "quelle consegnate")
        self.session.done = True
        with patch("lab.live_voice.resolve_goal", return_value="VIEW|spedizioni|mese=aprile") as resolve, \
                patch("lab.live_voice.next_action", return_value="W") as predict:
            voice.perceive(self.browser, self.args, self.session)
        resolve.assert_called_once()
        self.assertIn("mese=aprile", predict.call_args.kwargs["context"])
        self.browser.click.assert_not_called()

    def test_deadline_discards_unfinished_speech(self, _):
        self.stt.AcceptWaveform.return_value = False
        self.stt.PartialResult.return_value = '{"partial":"uno"}'
        voice.listen(self.session, self.stt, [self.silence], True)
        self.assertIsNone(self.session.wait(0))
        self.stt.FinalResult.assert_not_called()

    def test_audio_error_cancels_pending_action(self, _):
        self.session.publish("final", "uno")
        self.stt.AcceptWaveform.side_effect = RuntimeError("overflow")
        voice.listen(self.session, self.stt, [self.silence], True)
        self.assertFalse(self.session.current(1))
        with self.assertRaisesRegex(RuntimeError, "overflow"):
            self.session.wait(1)

    def test_reject_stereo(self, _):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setparams((2, 2, voice.RATE, 0, "NONE", "not compressed"))
            out.writeframes(self.silence)
        buf.seek(0)
        with self.assertRaisesRegex(ValueError, "mono"):
            list(voice.replay(buf, threading.Event()))


@unittest.skipUnless(os.getenv("QWENDIVE_LIVE") == "1", "Requires WebKit and the local Spark tunnel")
class CorrectionReplay(unittest.TestCase):
    def test_correct_after_first_click(self):
        for phrase, status in (("anzi no quelle scadute per marzo", "Scaduta"),
                               ("anzi no quelle pagate", "Pagata"),
                               ("anzi no quelle scadute", "Scaduta")):
            with self.subTest(phrase=phrase), TemporaryDirectory() as tmp:
                args = argparse.Namespace(output=Path(tmp), steps=12, max_edge=1280,
                                          memory=True, intent=True, check_first=True)
                url = f"{voice.FIXTURE}?seed=73&run={secrets.token_hex(16)}"
                with voice.webkit(url, 1120, 740) as browser:
                    session = voice.Session()
                    session.publish("final", "mi mostri le fatture da pagare per marzo")
                    session.done = True
                    click = browser.click

                    def interrupt(x, y):
                        click(x, y)
                        if session.current(1):
                            session.publish("final", phrase)

                    with patch.object(browser, "click", side_effect=interrupt):
                        voice.perceive(browser, args, session)
                    stops = [e["result"] for e in session.events if e["kind"] == "stop"]
                    self.assertEqual(stops, ["interrupted", "F"])
                    end = browser.state()
                    self.assertFalse(end["menu"] or end["editing"])
                    browser.reload()
                    for state in (end, browser.state()):
                        self.assertEqual(state["changes"], [])
                        self.assertEqual(state["filters"], dict(customer="", status=status, month="2026-03"))
                        self.assertEqual(len(state["filteredIds"]), 4)
