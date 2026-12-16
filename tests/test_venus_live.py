import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lab import venus_live as venus


class VenusLiveTests(unittest.TestCase):
    def test_requires_start(self):
        view = Mock()
        view.request.side_effect = ["OK", "OK", "OK", "NO", "YES"]
        with patch("lab.venus_live.time.sleep") as sleep:
            venus.wait_for_start(view)
        sleep.assert_called_once()
        self.assertEqual([c.args[0] for c in view.request.call_args_list][-3:],
                         ["ARM", "STARTED", "STARTED"])

    def test_captions_join_fragments_ignore_silence_and_reset(self):
        view = Mock()
        show = venus.Captions(view, 60, True)
        for i, (text, end) in enumerate([("First", False), (" row.", False), ("", True),
                                         ("", False), ("Hello\nCLICK 2 3", True)]):
            show(i, {"text": text, "end": end, "held": False, "listen": False})
        captions = [call.args[0] for call in view.request.call_args_list
                    if call.args[0].startswith("CAPTION ")]
        self.assertEqual(captions, ["CAPTION First", "CAPTION First row.", "CAPTION Hello CLICK 2 3"])

    def test_observer_never_dispatches_even_a_valid_click(self):
        view = Mock()
        view.png.return_value = b"pixels"
        ask = Mock(return_value=dict(text="C 400 600", end=True, listen=False, held=False))
        with patch("lab.omni_check.apply") as dispatch:
            rows = venus.stream(view, ask, SimpleNamespace(mic=False, execute=True), 250,
                                bytes(8000), io.StringIO(), observe=venus.Captions(view, 1, False))
        dispatch.assert_not_called()
        view.click.assert_not_called()
        self.assertEqual(rows[0]["outcome"], "caption")
        ask.assert_called_once_with(bytes(8000), b"pixels")
