import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from realtime.venus_fast import Decoder, FrameMemory
from lab.realtime_check import frame, in_order


class FastPathTests(unittest.TestCase):
    def test_exact_frame_only_within_session(self):
        model = Mock()
        model.get_vision_embedding.side_effect = [1, 2, 3, 4]
        memory = FrameMemory(model)
        for key, hit, features in [(b'a',False,1), (b'a',True,1), (b'b',False,2), (b'a',False,3)]:
            memory.begin(key)
            self.assertEqual(memory.hit, hit)
            self.assertEqual(memory.get_vision_embedding(None), features)
        fresh = FrameMemory(model)
        fresh.begin(b'a')
        self.assertFalse(fresh.hit)
        self.assertEqual(fresh.get_vision_embedding(None), 4)

    def test_unit_order_and_projection(self):
        native = Mock()
        native.embed_token.side_effect = lambda token: token
        decoder = Decoder(native, [7])
        decoder.register_unit_start()
        inputs = []
        def cat(chunks, dim):
            inputs.append(list(chunks))
            return Mock()
        with patch.dict("sys.modules", {"torch": SimpleNamespace(cat=cat)}):
            native.m.model.return_value.last_hidden_state = unittest.mock.MagicMock()
            decoder.feed(decoder.embed_token(1))
            decoder.feed("pixels")
            decoder.feed("speech", return_logits=True)
            self.assertEqual(decoder.feed(decoder.embed_token(7), True), (None, None))
            with self.assertRaises(RuntimeError):
                decoder.register_unit_end()
            decoder.feed(decoder.embed_token(8))
            decoder.register_unit_end()
        self.assertEqual(inputs, [[1, "pixels", "speech"], [7, 8]])
        self.assertEqual(decoder.forwards, 2)
        native.m.lm_head.assert_called_once()
        native.register_unit_end.assert_called_once()

    def test_slide_keeps_full_units_and_prompt(self):
        native = SimpleNamespace(_unit_history=[dict(type="omni", length=n) for n in [2,3,7]],
                                 _system_preserve_length=4, _sliding_event_count=2, _total_dropped_units=4,
                                 _total_dropped_tokens=10, _window_enabled=True,
                                 _window_config=SimpleNamespace(basic_window_high_tokens=15,
                                                                basic_window_low_tokens=12),
                                 get_cache_length=Mock(side_effect=[16,11,11]),
                                 _drop_tokens_from_cache=Mock(return_value=True))
        decoder = Decoder(native, [])
        self.assertTrue(decoder.enforce_window())
        native._drop_tokens_from_cache.assert_called_once_with(5)
        self.assertEqual(native._unit_history, [dict(type="omni",length=7)])
        self.assertEqual((native._total_dropped_units, native._total_dropped_tokens), (6,15))
        self.assertFalse(decoder.enforce_window())

    def test_motion_and_order_scoring(self):
        names = ["Anna", "Sam"]
        self.assertNotEqual(frame(names, 1), frame(names, 2))
        self.assertTrue(in_order(names, "ANNA and Sam"))
        self.assertFalse(in_order(names, "Sam and Anna"))
        self.assertFalse(in_order(names, "Anna"))

    def test_projected_queue_includes_idle_catchup(self):
        from realtime.report import summarize
        rows = [dict(session="a", seq=i, ms=ms, held=False, text="", prefill_ms=100, decode_ms=40)
                for i, ms in enumerate([1500, 1200, 100, 800], 1)]
        stats = summarize(rows)
        self.assertEqual(stats["projected_queue_ms"], dict(p50=0, p95=700, p100=700))
        self.assertEqual(stats["over_budget"], 2)
        with self.assertRaises(ValueError):
            summarize(rows[1:])

    def test_comparison_checks_media_and_response_boundaries(self):
        from realtime.report import compare
        row = dict(session="base", seq=1, ms=50, held=False, text="name", prefill_ms=20,
                   decode_ms=20, turn=1, listen=False, end=True, input_sha256="hash")
        trial = dict(row, session="test", end=False)
        self.assertEqual(compare([row], [trial])["changed_packets"], [1])
        for change in (dict(input_sha256="other"), dict(held=True), dict(turn=2)):
            with self.assertRaises(ValueError):
                compare([row], [dict(trial, **change)])
