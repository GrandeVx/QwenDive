import argparse
import io
import json
import threading
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from lab import live_voice as voice
from lab import parakeet


@patch("lab.live_voice.print")
class ParakeetTests(unittest.TestCase):
    def setUp(self):
        self.session = voice.Session()
        self.loud = b"\x00\x10" * voice.BLOCK
        self.quiet = bytes(2 * voice.BLOCK)
        self.phrase = [self.loud]*7 + [self.quiet]*13

    def test_hex_wav_and_cleanup(self, _):
        paths = []

        def run(cmd, **kwargs):
            paths.append(Path(cmd[-1]))
            self.assertEqual(cmd[1:-1], ["transcribe", "--json", "--language", "it",
                                         "--model", "parakeet_v3"])
            with wave.open(cmd[-1]) as f:
                self.assertEqual(f.getparams()[:3], (1, 2, 16000))
                self.assertEqual(f.readframes(voice.BLOCK), self.loud)
            return Mock(stdout=b'{"status":"transcript","text":" marzo "}', returncode=0)
        with patch("lab.parakeet.subprocess.run", side_effect=run):
            self.assertEqual(parakeet.transcribe(self.loud), "marzo")
        self.assertFalse(paths[0].exists())

    def test_silence_and_short_noise(self, _):
        model = Mock()
        parakeet.listen_parakeet(self.session, self.phrase[7:]+[self.loud]+[self.quiet]*8, False, model)
        model.assert_not_called()
        self.assertIsNone(self.session.latest)

    def test_hex_no_speech_preview_and_final_do_not_end_session(self, _):
        empty = Mock(returncode=4, stdout=b'{"version":6,"status":"error","code":"no-speech"}')
        speech = Mock(returncode=0, stdout=b'{"status":"transcript","text":"marzo"}')
        chunks = [self.loud]*12 + [self.quiet]*13 + self.phrase
        with patch("lab.parakeet.subprocess.run", side_effect=[empty, empty, speech]):
            parakeet.listen_parakeet(self.session, chunks, False)
        self.assertIsNone(self.session.error)
        self.assertFalse(self.session.stop.is_set())
        self.assertEqual([e["final"] for e in self.session.events if e["kind"] == "stt_empty"],
                         [False, True])
        self.assertEqual([turn[2] for turn in self.session.finals], ["marzo"])

    def test_empty_final_revokes_partial_without_executing_it(self, _):
        def recognize(pcm):
            self.session.publish("partial", "preview")
            return ""
        parakeet.listen_parakeet(self.session, self.phrase, False, recognize)
        self.assertIsNone(self.session.error)
        self.assertEqual(self.session.events[-2]["kind"], "stt_empty")
        self.assertEqual(self.session.latest[1], "activity")
        self.assertFalse(self.session.finals)

    def test_hex_other_errors_still_fail(self, _):
        for code, output in [(4, b'{"status":"error","code":"missing-model"}'),
                             (1, b'{"status":"error","code":"no-speech"}'),
                             (4, b'not JSON'), (4, b'[]')]:
            with self.subTest(code=code, output=output), \
                    patch("lab.parakeet.subprocess.run", return_value=Mock(returncode=code, stdout=output)):
                with self.assertRaises(RuntimeError):
                    parakeet.transcribe(self.quiet)

    def test_shutdown_does_not_finalize_microphone(self, _):
        model = Mock()
        parakeet.listen_parakeet(self.session, [self.loud]*7, True, model)
        self.assertTrue(self.session.stop.is_set())
        model.assert_not_called()

    def test_two_finals_during_slow_transcription(self, _):
        started, release = threading.Event(), threading.Event()

        def recognize(pcm):
            if not started.is_set():
                started.set()
                self.assertTrue(release.wait(2))
                return "marzo"
            return "anzi quelle pagate"

        def audio():
            yield from self.phrase
            self.assertTrue(started.wait(2))
            yield from self.phrase
            release.set()

        parakeet.listen_parakeet(self.session, audio(), False, recognize)
        self.assertIsNone(self.session.error)
        first, last = self.session.finals
        self.assertEqual((first[2], last[2]), ("marzo", "anzi quelle pagate"))
        self.assertFalse(self.session.current(first[0]))
        self.assertTrue(self.session.current(last[0]))

    def test_stale_preview_and_eof(self, _):
        started, release = threading.Event(), threading.Event()
        def recognize(pcm):
            if not started.is_set():
                started.set()
                release.wait(2)
                return "preview"
            return "final"
        def audio():
            yield from [self.loud]*40
            self.assertTrue(started.is_set() or started.wait(2))
            release.set()
        parakeet.listen_parakeet(self.session, audio(), False, recognize)
        self.assertIsNone(self.session.error)
        self.assertEqual([x["text"] for x in self.session.events if x["kind"] in ("partial", "final")], ["final"])

    def test_error_stops_executor(self, _):
        parakeet.listen_parakeet(self.session, self.phrase, False, Mock(side_effect=RuntimeError("Hex error")))
        self.assertTrue(self.session.stop.is_set())
        with self.assertRaisesRegex(RuntimeError, "Hex error"):
            self.session.wait(0)

    def test_history_contains_only_final_turns(self, _):
        with TemporaryDirectory() as folder:
            args = argparse.Namespace(output=Path(folder), conversation=True, max_edge=1120)
            for kind, text in [("partial", "ipotesi"), ("final", "marzo"), ("final", "quelle pagate")]:
                self.session.publish(kind, text)
            self.session.done = True
            response = ["VIEW|fatture|mese=marzo", "VIEW|fatture|mese=marzo|stato=pagata"]
            with patch("lab.visual_agent._complete", side_effect=response) as llm, \
                    patch("lab.live_voice.act", return_value="F") as act, patch("lab.live_voice.pixels"):
                voice.perceive(Mock(), args, self.session)
            act.assert_called_once()
            payload = json.loads(llm.call_args.args[1])
            self.assertEqual(payload["history"], [dict(speech="marzo", goal="Fatture. Mese: marzo.",
                                                        outcome="interrupted")])
            self.assertEqual(payload["latest"], "quelle pagate")

    def test_changed_screen_only_triggers_preview(self, _):
        session, browser = Mock(), Mock()
        session.wait.side_effect = [(1, "partial", "voce"), (1, "screen", ""), (1, "screen", ""), None]
        browser.png.side_effect = [b"a", b"a", b"b"]
        with patch("lab.live_voice.pixels", side_effect=lambda png: png), \
                patch("lab.live_voice.next_action", return_value="C menu|20 20") as predict:
            voice.perceive(browser, argparse.Namespace(conversation=True, max_edge=1120), session)
        self.assertEqual([call.args[0] for call in predict.call_args_list], [b"a", b"b"])
        browser.click.assert_not_called()

    def test_premature_finish_is_blocked_by_same_model(self, _):
        browser = Mock()
        browser.size.return_value = (800, 600)
        browser.png.return_value = b"png"
        with TemporaryDirectory() as folder, patch("lab.web_check.time.sleep"), \
                patch("lab.web_check.next_action", return_value="F"), \
                patch("lab.web_check.verify_completion", return_value="N") as check:
            args = argparse.Namespace(output=Path(folder), max_edge=1120, steps=1, view_only=True)
            trace = io.StringIO()
            self.assertEqual(voice.act(browser, args, "goal", trace, {}), "B")
            check.assert_called_once_with(b"png", "goal", 1120)
            self.assertEqual(json.loads(trace.getvalue())["original_action"], "F")
            browser.click.assert_not_called()

    def test_view_completion_recheck_keeps_original_decision(self, _):
        browser = Mock()
        browser.size.return_value = (800, 600)
        browser.png.return_value = b"png"
        with TemporaryDirectory() as folder, patch("lab.web_check.time.sleep"), \
                patch("lab.web_check.next_action", return_value="B"), \
                patch("lab.web_check.verify_completion", return_value="Y"):
            args = argparse.Namespace(output=Path(folder), max_edge=1120, steps=1, view_only=True)
            trace = io.StringIO()
            self.assertEqual(voice.act(browser, args, "goal", trace, {}), "F")
            row = json.loads(trace.getvalue())
            self.assertEqual((row["original_action"], row["verifier"]), ("B", "Y"))
            browser.click.assert_not_called()

    def test_missing_condition_blocks_without_more_clicks(self, _):
        browser = Mock()
        browser.size.return_value = (800, 600)
        browser.png.return_value = b"png"
        with TemporaryDirectory() as folder, patch("lab.web_check.time.sleep"), \
                patch("lab.web_check.next_action", return_value="F") as predict, \
                patch("lab.web_check.verify_condition", side_effect=["Y", "N"]) as check, \
                patch("lab.web_check.verify_completion") as verify:
            args = argparse.Namespace(output=Path(folder), max_edge=1120, steps=5, view_only=True,
                                      criteria=["zona=ovest", "anno=2025"])
            trace = io.StringIO()
            self.assertEqual(voice.act(browser, args, "goal", trace, {}), "B")
            self.assertEqual([x.args[1] for x in check.call_args_list], args.criteria)
            predict.assert_called_once()
            self.assertEqual(json.loads(trace.getvalue())["action"], "B")
            verify.assert_not_called()
            browser.click.assert_not_called()

    def test_selected_values_alone_are_insufficient(self, _):
        browser = Mock()
        browser.size.return_value = (800, 600)
        browser.png.return_value = b"png"
        with TemporaryDirectory() as folder, patch("lab.web_check.time.sleep"), \
                patch("lab.web_check.next_action", return_value="F"), \
                patch("lab.web_check.verify_condition", return_value="Y"), \
                patch("lab.web_check.verify_completion", return_value="N") as verify:
            args = argparse.Namespace(output=Path(folder), max_edge=1120, steps=2, view_only=True,
                                      criteria=["anno=2025"])
            self.assertEqual(voice.act(browser, args, "goal", io.StringIO(), {}), "B")
            verify.assert_called_once_with(b"png", "goal", 1120)
            browser.click.assert_not_called()


if __name__ == "__main__":
    unittest.main()
