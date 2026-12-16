import hashlib
import unittest
from unittest.mock import Mock, call

from desktop import Turns, studio_action
from studio import dispatch, execute


class StudioTests(unittest.TestCase):
    def test_commands(self):
        for command in ["CLICK|0|1000", "POINT|700|199", "WRITE|7|9|A|B", "NOTE|caffè", "ERASE"]:
            self.assertEqual(studio_action(command), command)
        for command in ["CLICK|0|1001", "CLICK|-1|2", "WRITE|1|2| ", "NOTE|\nCLICK|1|2",
                        "WRITE|1|2|abc\rQUIT", "ERASE|1", "POINT|12|23|4", "NOTE|"+"a"*121,
                        "WRITE|0|0|"+"a"*97, "NOTE|\0", "NOTE|", "KEY|cmd q"]:
            self.assertIsNone(studio_action(command))
            view = Mock()
            self.assertEqual(execute(view, command), "Invalid action")
            view.request.assert_not_called()

    def test_only_complete_same_frame_in_studio(self):
        for profile, frame, expected in [(False, 1, None), (True, 1, "CLICK|200|300"), (True, 2, None)]:
            turns = Turns(live=True, studio=profile)
            first = turns.update(dict(text="CLICK|2", end=False, committed_frame=1))
            self.assertNotIn("action", first)
            last = turns.update(dict(text="00|300", end=True, committed_frame=frame))
            self.assertEqual(last.get("action"), expected)

    def test_stale_actions_never_reach_webkit(self):
        event = dict(action="CLICK|1000|0", decision_hash=hashlib.sha256(b"a").digest(), revision=1)
        for image, voice, stopped in [(b"b", 1, False), (b"a", 2, False), (b"a", 1, True), (b"a", 1, False)]:
            view, session = Mock(), Mock()
            view.png.return_value = image
            view.request.return_value = "OK"
            session.activity.revision = voice
            session.done.is_set.return_value = stopped
            result = dispatch(view, session, event)
            if (image, voice, stopped) == (b"a", 1, False):
                self.assertEqual(result, "Clicked")
                self.assertEqual(view.request.call_args_list, [call("POINT 959 0"), call("APPLY CLICK|1000|0")])
            else:
                self.assertIn("discarded", result)
                view.request.assert_not_called()
