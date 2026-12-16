import os
import unittest
from unittest.mock import patch

from native.diagnostics.revision import percentiles, validate, validate_context
from realtime.link import connect


class RevisionTests(unittest.TestCase):
    def row(self, seq, window):
        return dict(seq=seq, audio_window_blocks=window, audio_tokens=1, unit_closed=seq%5==0,
                    autonomous=True, forced_listen=False, revoked=False, audio_ms=2.5)

    def test_only_opt_in_routes_to_revision(self):
        for native, revise, command in (
            ("0", "1", "python3 -u qwendive-realtime/connect.py"),
            ("1", "0", "bash qwendive-native/run.sh"),
            ("1", "1", "bash qwendive-native/revision/run.sh"),
        ):
            with patch.dict(os.environ, QWENDIVE_NATIVE=native, QWENDIVE_REVISE=revise), \
                    patch("realtime.link.subprocess.Popen") as popen, \
                    patch("realtime.link.Link"), patch("realtime.link.NativeLink"):
                with connect():
                    self.assertEqual(popen.call_args.args[0][-1], command)

    def test_revision_stops_at_unit_boundary(self):
        for window, counts in [(1, [1]*5), (3, [1, 2, 3, 3, 3]), (5, [1, 2, 3, 4, 5])]:
            for seq, size in enumerate(counts*3, 1):
                validate(self.row(seq, size), seq, window)
        with self.assertRaises(ValueError):
            validate(self.row(6, 5), 6, 5)

    def test_no_extra_tokens_or_invalid_decisions(self):
        for key, value in (("audio_tokens", 5), ("seq", 4), ("unit_closed", False),
                           ("audio_ms", float("nan")), ("forced_listen", True), ("revoked", True)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                validate(dict(self.row(5, 5), **{key: value}), 5, 5)

    def test_revision_never_appends_duplicate_audio(self):
        rows = [dict(self.row(i, (i-1)%5+1), context_tokens=121+74*(i//5),
                     output_tokens=int(i%5==0), evicted_tokens=0) for i in range(1, 11)]
        validate_context(rows, 5)
        rows[-1]["context_tokens"] += 4
        with self.assertRaisesRegex(ValueError, "context growth"):
            validate_context(rows, 5)

    def test_nearest_rank(self):
        self.assertEqual(percentiles(range(20, 0, -1)), [10, 19])
