import argparse
import io
import json
import queue
import threading
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from lab import continuous
from lab import spark_session
from lab.continuous_check import score
from lab.live_voice import Session
from lab.prefill_check import delta
from lab.speech_check import passed


def frame(name):
    return (((800, 600), (800, 600), name), b"png")


class SessionTests(unittest.TestCase):
    def setUp(self):
        capture = patch("lab.continuous.capture", return_value=frame("a"))
        self.capture = capture.start()
        quiet = patch("lab.live_voice.print")
        quiet.start()
        self.addCleanup(capture.stop)
        normalize = patch("lab.continuous.normalized_png", side_effect=lambda png: png)
        normalize.start()
        self.addCleanup(normalize.stop)
        self.addCleanup(quiet.stop)
        self.browser, self.link, self.session = Mock(), Mock(), Session()
        self.browser.request.return_value = "OK"
        self.controller = continuous.Controller(self.browser, self.link, self.session,
                                                argparse.Namespace(early=False))

    def submit(self, kind, text):
        self.session.publish(kind, text)
        self.controller.listen()
        self.controller.observe()
        return dict(id=self.controller.serial, reply="C Example|500 400")

    def plan(self, op, *goals):
        self.controller.dialogue = True
        self.controller.args.mic = False
        rid = self.submit("final", op)["id"]
        self.assertIn("plan", self.link.send.call_args.kwargs)
        self.controller.handle(dict(id=rid, operation=op, goals=list(goals)))

    def test_notes_are_separate_from_app_and_suspended_work(self):
        c = self.controller
        self.plan("DO", "Current", "Next")
        c.args.mic = True
        def annotate(op, **fields):
            rid = self.submit("final", op)["id"]
            c.handle(dict(id=rid, operation=op, goals=[], **fields))
            self.assertIsNone(c.phase)
            self.assertEqual(c.suspended, ["Current", "Next"])
        annotate("NOTE", text="Zoe", point=[900, 50])
        self.assertEqual(json.loads(self.browser.request.call_args.args[0][5:]), c.notes[1])
        annotate("MOVE", slot=1, point=[90, 900])
        self.assertEqual(c.notes[1]["point"], [90, 900])
        self.submit("activity", "")
        annotate("NOTE", text="Lia", point=[990, 50])
        annotate("ERASE", slot=1)
        self.assertEqual(c.notes, {2: dict(id=2, text="Lia", point=[990, 50])})
        self.assertNotIn("Zoe", json.dumps(self.session.events))
        self.browser.click.assert_not_called()
        self.plan("RESUME")
        self.assertEqual(c.tasks, ["Current", "Next"])

    def test_stale_note_cannot_be_shown(self):
        c = self.controller
        c.dialogue = True
        rid = self.submit("final", "Note")["id"]
        self.session.publish("activity")
        c.handle(dict(id=rid, operation="NOTE", goals=[], text="Old", point=[0, 0]))
        self.assertFalse(c.notes)
        self.browser.request.assert_not_called()

    def test_question_panel_is_separate_and_disappears_on_answer(self):
        c = self.controller
        c.dialogue = True
        c.card(1, "Note")
        rid = self.submit("final", "Edit")["id"]
        c.handle(dict(id=rid, operation="ASK", question="Which?", point=[12, 340], goals=[]))
        self.assertEqual(json.loads(self.browser.request.call_args.args[0][5:]),
                         dict(id=0, text="Which?", point=[12, 340]))
        self.plan("DO", "Answer")
        self.assertEqual(json.loads(self.browser.request.call_args.args[0][5:])["text"], "")
        self.assertEqual(c.notes[1]["text"], "Note")

    def test_comment_then_queued_goal_preserve_progress(self):
        c = self.controller
        self.plan("DO", "First")
        c.steps = 7
        c.clicks.add("prior")
        self.plan("KEEP")
        self.plan("ADD", "Second")
        self.assertEqual((c.tasks, c.steps, c.clicks), (["First", "Second"], 7, {"prior"}))
        c.observe()
        self.assertEqual(self.link.send.call_args.kwargs["target"], "First")
        c.handle(dict(id=c.serial, reply="F"))
        self.assertEqual((c.tasks, c.steps, c.clicks), (["Second"], 0, set()))
        c.observe()
        request = self.link.send.call_args.kwargs
        self.assertEqual((request["previous"], request["target"]), ("First", "Second"))
        c.handle(dict(id=c.serial, reply="B"))
        self.assertFalse(c.tasks)
        self.assertIsNone(c.phase)
        self.submit("final", "All")
        self.assertEqual(self.link.send.call_args.kwargs["plan"]["unfinished"], "Second")
        self.assertIsNone(self.link.send.call_args.kwargs["plan"]["previous"])

    def test_correction_stop_and_idle_comment(self):
        self.plan("DO", "First", "Second")
        self.submit("activity", "")
        self.plan("DO", "Replacement")
        self.assertEqual(self.controller.tasks, ["Replacement"])
        self.plan("STOP")
        self.assertEqual(self.session.events[-1]["result"], "cancelled")
        self.plan("KEEP")
        self.assertFalse(self.controller.tasks)
        self.assertIsNone(self.controller.phase)

    def test_resume_restores_queue_and_click_guard_with_fresh_budget(self):
        c = self.controller
        self.plan("DO", "First", "Then")
        c.steps = c.limit
        c.clicks.add("executed")
        c.finish("limit")
        self.plan("KEEP")
        self.assertIsNone(c.phase)
        self.assertEqual(c.suspended, ["First", "Then"])
        self.plan("RESUME")
        self.assertEqual((c.tasks, c.steps, c.clicks), (["First", "Then"], 0, {"executed"}))
        c.observe()
        request = self.link.send.call_args.kwargs
        self.assertEqual(request["target"], "First")
        self.assertTrue(request["retry"])
        c.handle(dict(id=c.serial, reply="F"))
        self.assertEqual(c.tasks, ["Then"])
        self.assertFalse(c.retry)
        c.finish("B")
        self.plan("STOP")
        self.plan("RESUME")
        self.assertFalse(c.suspended or c.tasks)
        self.assertIsNone(c.phase)

    def test_clarification_is_not_a_resumable_goal(self):
        c = self.controller
        c.dialogue = True
        c.args.mic = False
        rid = self.submit("final", "Edit three")["id"]
        c.handle(dict(id=rid, operation="ASK", question="Which IDs?", goals=[]))
        self.assertEqual(c.status, "Which IDs?")
        self.plan("KEEP")
        self.assertIsNone(c.phase)
        self.assertEqual(c.clarification["request"], ["Edit three"])
        rid = self.submit("final", "103 and 203")["id"]
        request = self.link.send.call_args.kwargs["plan"]
        self.assertEqual(request["clarification"]["question"], "Which IDs?")
        self.assertEqual(request["speech"], ["103 and 203"])
        c.handle(dict(id=rid, operation="DO", goals=["Edit 103 and 203"]))
        self.assertIsNone(c.clarification)
        self.assertEqual(c.tasks, ["Edit 103 and 203"])
        self.browser.click.assert_not_called()

    def test_no_click_if_speech_resumes_during_pointer_motion(self):
        c = self.controller
        self.plan("DO", "First")
        c.observe()
        def resume(seconds):
            self.browser.request.assert_called_with("POINT 400 240")
            self.session.publish("activity")
        with patch.object(self.session.stop, "wait", side_effect=resume):
            c.handle(dict(id=c.serial, reply="C Test|500 400"))
        self.browser.click.assert_not_called()
        self.assertEqual(c.steps, 0)

    def test_limit_clears_queue_and_stale_pixels_do_not_count(self):
        c = self.controller
        c.limit = 1
        self.plan("DO", "First", "Second")
        c.observe()
        self.capture.side_effect = [frame("a"), frame("b")]
        with patch.object(self.session.stop, "wait", return_value=False):
            c.handle(dict(id=c.serial, reply="C Test|500 400"))
            self.browser.click.assert_not_called()
            self.assertEqual(c.steps, 0)
            self.capture.side_effect = None
            c.observe()
            c.handle(dict(id=c.serial, reply="C Test|500 400"))
        self.browser.click.assert_called_once_with(400, 240)
        self.assertEqual(self.session.events[-1]["result"], "limit")
        self.assertFalse(c.tasks)

    def test_failed_plan_cannot_resume_old_task(self):
        self.plan("DO", "First")
        self.controller.handle(dict(self.submit("final", "Correction"), error="Invalid work list"))
        self.assertFalse(self.controller.tasks)
        self.assertIsNone(self.controller.phase)
        self.browser.click.assert_not_called()

    def test_exact_reuse(self):
        self.controller.handle(self.submit("partial", "Richiesta"))
        self.browser.request.assert_called_once_with("POINT 400 240")
        self.browser.click.assert_not_called()
        self.session.publish("final", "Richiesta")
        self.controller.listen()
        self.browser.click.assert_called_once_with(400, 240)
        self.link.send.assert_called_with(accept=1)
        self.assertEqual(self.controller.serial, 1)

    def test_focus_requires_final_resolution_even_for_identical_preview(self):
        self.controller.args.focus = self.controller.args.mic = True
        self.controller.handle(self.submit("partial", "Richiesta"))
        self.assertNotIn("resolve", self.link.send.call_args.kwargs)
        self.submit("final", "Richiesta")
        self.browser.click.assert_not_called()
        self.assertTrue(self.link.send.call_args.kwargs["resolve"])
        self.assertFalse(self.link.send.call_args.kwargs["trace_goal"])

    def test_prefill_is_observational_even_on_error(self):
        self.controller.args.prefill = True
        self.submit("activity", "")
        self.assertTrue(self.link.send.call_args.kwargs["prefill"])
        self.controller.handle(dict(id=1, error="No continuation"))
        self.browser.click.assert_not_called()
        self.assertIsNone(self.controller.phase)
        self.submit("partial", "Richiesta")
        self.assertNotIn("prefill", self.link.send.call_args.kwargs)

    def test_late_prefill_does_not_replace_decision(self):
        self.controller.args.prefill = True
        self.submit("activity", "")
        response = self.submit("final", "Richiesta")
        self.controller.handle(dict(id=1, prefill=True))
        self.controller.handle(response)
        self.browser.click.assert_called_once()

    def test_native_marks_only_provisional_speech(self):
        self.controller.args.native = self.controller.args.prefill = True
        self.submit("activity", "")
        self.link.send.assert_not_called()
        self.submit("partial", "Uno")
        self.assertTrue(self.link.send.call_args.kwargs["native"])
        self.submit("final", "Uno due")
        self.assertNotIn("native", self.link.send.call_args.kwargs)

    def test_native_text_keeps_visual_prefill_and_shared_final_layout(self):
        self.controller.args.native_text = self.controller.args.prefill = True
        self.submit("activity", "")
        self.assertTrue(self.link.send.call_args.kwargs["prefill"])
        self.submit("partial", "Città")
        self.assertTrue(self.link.send.call_args.kwargs["native_text"])
        self.submit("final", "Città di marzo")
        self.assertTrue(self.link.send.call_args.kwargs["incremental"])
        self.assertNotIn("native_text", self.link.send.call_args.kwargs)

    def test_intervening_speech_revokes_preview(self):
        self.controller.handle(self.submit("partial", "Richiesta"))
        self.session.publish("activity")
        self.submit("final", "Richiesta")
        self.browser.click.assert_not_called()
        self.assertEqual(self.controller.serial, 2)

    def test_checkpoint_is_telemetry_only(self):
        self.controller.args.incremental = True
        fresh = self.submit("final", "Due")
        self.assertTrue(self.link.send.call_args.kwargs["incremental"])
        self.controller.handle(dict(checkpoint=1, cancelled=True))
        self.controller.handle(dict(checkpoint=1, prefill=True, cached=500))
        self.browser.click.assert_not_called()
        self.controller.handle(fresh)
        self.browser.click.assert_called_once()

    def test_preview_requires_identical_pixels_and_speech(self):
        self.controller.handle(self.submit("partial", "Richiesta"))
        self.capture.return_value = frame("b")
        self.submit("final", "Richiesta")
        self.browser.click.assert_not_called()
        self.assertEqual(self.controller.serial, 2)
        self.controller.handle(self.submit("partial", "Altra"))
        self.submit("final", "Altra richiesta")
        self.browser.click.assert_not_called()

    def test_early_budget_and_changed_frame(self):
        self.controller.args.early = True
        self.controller.handle(self.submit("partial", "Uno"))
        self.browser.click.assert_not_called()
        self.capture.return_value = frame("b")
        self.controller.handle(self.submit("partial", "Uno due"))
        self.browser.click.assert_not_called()
        self.controller.handle(self.submit("partial", "Uno due tre"))
        self.controller.handle(self.submit("partial", "Uno due tre quattro"))
        self.browser.click.assert_called_once()
        self.session.publish("activity")
        self.controller.listen()
        self.controller.handle(self.submit("partial", "Altro"))
        self.browser.click.assert_called_once()
        self.controller.handle(self.submit("partial", "Altro ancora"))
        self.assertEqual(self.browser.click.call_count, 2)

    def test_correction_in_flight_preserves_transcripts(self):
        old = self.submit("final", "Uno")
        new = self.submit("final", "Due")
        self.controller.handle(old)
        self.browser.click.assert_not_called()
        self.assertEqual(self.link.send.call_args.kwargs["finals"], ["Uno", "Due"])
        self.assertNotIn("png", self.link.send.call_args.kwargs)
        self.controller.handle(new)
        self.browser.click.assert_called_once()

    def test_early_requires_agreement_on_label_and_point(self):
        self.controller.args.early = True
        self.controller.handle(self.submit("partial", "Uno"))
        self.controller.handle(dict(self.submit("partial", "Due"), reply="C Other|500 400"))
        self.controller.handle(dict(self.submit("partial", "Tre"), reply="C Other|520 400"))
        self.browser.click.assert_not_called()
        self.controller.handle(dict(self.submit("partial", "Quattro"), reply="C Other|521 401"))
        self.browser.click.assert_called_once()

    def test_stop_during_freshness_check(self):
        response = self.submit("final", "Uno")
        def stop(browser):
            self.session.publish("activity")
            return frame("a")
        self.capture.side_effect = stop
        self.controller.handle(response)
        self.browser.click.assert_not_called()

    def test_changed_frame_replaces_inflight(self):
        old = self.submit("final", "Uno")
        self.capture.return_value = frame("b")
        self.controller.next_sample = 0
        self.controller.observe()
        self.assertEqual(self.controller.serial, 2)
        self.controller.handle(old)
        self.browser.click.assert_not_called()
        self.assertEqual(self.controller.request["id"], 2)

    def test_passive_screen_cannot_start_new_task(self):
        result = self.submit("final", "Uno")
        self.controller.handle(dict(result, reply="F"))
        self.capture.return_value = frame("b")
        self.controller.next_sample = 0
        self.controller.observe()
        self.controller.handle(dict(result, id=2))
        self.browser.click.assert_not_called()
        self.assertIsNone(self.controller.phase)

    def test_duplicate_click_and_bounds(self):
        result = self.submit("final", "Uno")
        self.controller.handle(dict(result, reply="C Test|1000 1000"))
        self.controller.next_sample = 0
        self.controller.observe()
        self.controller.handle(dict(result, id=2, reply="C Test|1000 1000"))
        self.browser.click.assert_called_once_with(799, 599)
        self.assertEqual(self.session.events[-1]["result"], "repeat")

    def test_unverified_finish_does_not_pass(self):
        state = dict(filters=dict(status="Pagata", customer="", month=""), matches=12,
                     open_editor=False, open_menu="", query="", changes=[])
        self.assertFalse(score([dict(kind="stop", result="F")], state)["passed"])


class WorkerTests(unittest.TestCase):
    def test_note_protocol(self):
        with patch("lab.spark_session.infer") as infer:
            def route(line):
                infer.return_value = dict(reply=line)
                return spark_session.route(None, dict(notes=[dict(id=2, text="Lia", point=[10, 10])]), "img")
            self.assertEqual(route("NOTE|L'été è qui|1000 0"),
                             dict(operation="NOTE", goals=[], text="L'été è qui", point=[1000, 0]))
            self.assertEqual(route("MOVE|2|0 20")["point"], [0, 20])
            self.assertEqual(route("ERASE|2")["slot"], 2)
            self.assertEqual(route("ASK|Dove?|45 50")["point"], [45, 50])
            for line in ("ERASE|1", "ERASE|0", "MOVE|2|1001 0", "NOTE||100 100", "NOTE|a|x 0",
                         "NOTE|hi\nQUIT|0 0", "NOTE|hello", "MOVE|1|0 0"):
                with self.assertRaises(ValueError):
                    route(line)

    def test_navigation_recheck_only_for_idle_speech(self):
        with patch("lab.spark_session.infer") as infer:
            infer.side_effect = [dict(reply=r) for r in ("KEEP", "DO|Apri pagina", "KEEP", "KEEP")]
            plan = dict(previous="Old", speech=["Uh vai alla pagina"], pending=[])
            self.assertEqual(spark_session.route(None, plan, "img")["goals"], ["Apri pagina"])
            self.assertNotIn("image_url", str(infer.call_args))
            self.assertNotIn("Old", str(infer.call_args))
            for extra in (dict(pending=["Active"]), dict(unfinished="Paused")):
                self.assertEqual(spark_session.route(None, dict(plan, **extra), "img")["operation"], "KEEP")
            self.assertEqual(infer.call_count, 4)

    def test_retry_grounds_afresh_without_erasing_history(self):
        m = spark_session.Memory(3)
        event = dict(finals=["First"], ms=10, dialogue=True, target="First")
        m.commit(m.request(event, "old")[-1], "B", 1)
        retry = m.request(dict(event, retry=True), "current")
        self.assertEqual([msg["role"] for msg in retry], ["system", "user"])
        self.assertEqual(retry[-1]["content"][0]["image_url"]["url"], "current")
        self.assertEqual(m.turns[-1]["content"], "B")

    def test_recovery_routing(self):
        with patch("lab.spark_session.infer") as infer:
            infer.return_value = dict(reply="RESUME")
            self.assertEqual(spark_session.route(None, {}, "img")["operation"], "KEEP")
            plan = dict(unfinished="Pending", speech=["Continua"])
            self.assertEqual(spark_session.route(None, plan, "img"), dict(operation="RESUME", goals=[]))
            self.assertNotIn("image_url", str(infer.call_args))
            infer.return_value = dict(reply="ASK|Quale numero?")
            self.assertEqual(spark_session.route(None, {}, "img")["question"], "Quale numero?")
            for bad in ("ASK|", "ASK|A|B", "RESUME|Other"):
                infer.return_value = dict(reply=bad)
                with self.assertRaises(ValueError):
                    spark_session.route(None, plan, "img")

    def test_normalization_preserves_relative_position(self):
        image = Image.new("RGB", (1120, 740), "white")
        image.paste("red", (550, 170, 570, 200))
        png = io.BytesIO()
        image.save(png, "PNG")
        with Image.open(io.BytesIO(continuous.normalized_png(png.getvalue()))) as square:
            self.assertEqual(square.size, (1000, 1000))
            self.assertEqual(square.getpixel((500, 250)), (255, 0, 0))

    def test_blind_point_check_needs_agreement(self):
        with patch("lab.spark_session.infer") as infer:
            def check(*answers):
                infer.side_effect = [dict(reply=answer if answer == "B" else "C Example|"+answer) for answer in answers]
                return spark_session.check_point(None, "img", "C Example|100 200")
            self.assertEqual(check("112 209"), "C Example|100 200")
            self.assertNotIn("100 200", str(infer.call_args))
            self.assertEqual(check("101 306", "103 310"), "C Example|101 306")
            self.assertEqual(check("101 306", "105 212"), "C Example|100 200")
            self.assertEqual(check("101 306", "602 500"), "B")
            self.assertEqual(check("B"), "B")

    def test_route_requires_complete_work_list(self):
        with patch("lab.spark_session.infer") as infer:
            for line in ("KEEP|Do", "DO|", "ADD|a| ", "DO|1|2|3|4|5|6", "STOP|a", "C"):
                infer.return_value = dict(reply=line)
                with self.assertRaises(ValueError):
                    spark_session.route(None, {}, "image")
            infer.return_value = dict(reply="ADD|Uno|Due")
            plan = spark_session.route(None, {}, "image")
            self.assertEqual(plan, dict(operation="ADD", goals=["Uno", "Due"]))
            self.assertEqual(infer.call_args.args[1][-1]["content"][0]["image_url"]["url"], "image")
            spark_session.route(None, dict(pending=["First"], speech=["Poi uno e due"]), "image")
            self.assertEqual([x["type"] for x in infer.call_args.args[1][-1]["content"]], ["text"])

    def test_resolver_uses_only_final_words_and_rejects_truncation(self):
        conn = Mock()
        conn.getresponse.return_value.status = 200
        def answer(text, reason="stop"):
            conn.getresponse.return_value.read.return_value = json.dumps({
                "choices": [dict(message=dict(content=text), finish_reason=reason)]
            }).encode()
            return spark_session.resolve(conn, ["Scegli \"uno\"", "Anzi, due"])
        self.assertEqual(answer("G Scegli due"), "Scegli due")
        body = json.loads(conn.request.call_args.args[2])
        self.assertEqual(json.loads(body["messages"][1]["content"]),
                         dict(previous=['Scegli "uno"'], latest="Anzi, due"))
        self.assertIsNone(answer("STOP"))
        self.assertIsNone(answer("G STOP"))
        for invalid, reason in [("G Scegli", "length"), ("C X|0 0", "stop"), ("G A\nB", "stop")]:
            with self.assertRaises(ValueError):
                answer(invalid, reason)

    def test_focus_survives_click_and_resolves_again_only_on_new_speech(self):
        worker = spark_session.Worker(1)
        output = queue.Queue()
        def exchange(rid, finals):
            worker.receive(dict(id=rid, ms=rid, focus=True, resolve=True, finals=finals, png=str(rid)))
            return output.get(timeout=2)
        with patch("lab.spark_session.emit", side_effect=lambda **kw: output.put(kw)), \
                patch("lab.spark_session.resolve", side_effect=["Scegli due", None]) as resolve, \
                patch("lab.spark_session.infer", return_value={"reply":"C X|0 0"}) as infer:
            thread = threading.Thread(target=worker.run, daemon=True)
            thread.start()
            try:
                first = exchange(1, ["Uno, anzi due"])
                self.assertIn("resolve_ms", first)
                self.assertNotIn("goal", first)
                worker.receive(dict(accept=1))
                self.assertNotIn("resolve_ms", exchange(2, ["Uno, anzi due"]))
                resolve.assert_called_once()
                prompt = infer.call_args.args[1][-1]["content"][-1]["text"]
                self.assertEqual(json.loads(prompt)["active_goal"], "Scegli due")
                self.assertNotIn("Uno", prompt)
                self.assertEqual(exchange(3, ["Uno, anzi due", "Basta"])["reply"], "B")
                self.assertEqual(infer.call_count, 2)
                self.assertIsNone(worker.memory.goal)
            finally:
                worker.receive(dict(close=True))
                thread.join(2)

    def test_superseded_goal_cannot_trigger_a_decision(self):
        worker = spark_session.Worker(3)
        start, release, output = threading.Event(), threading.Event(), queue.Queue()
        def resolve(conn, finals):
            start.set()
            release.wait(2)
            return finals[-1]
        with patch("lab.spark_session.emit", side_effect=lambda **kw: output.put(kw)), \
                patch("lab.spark_session.resolve", side_effect=resolve), \
                patch("lab.spark_session.infer", return_value={"reply":"F"}) as infer:
            thread = threading.Thread(target=worker.run, daemon=True)
            thread.start()
            try:
                event = dict(focus=True, resolve=True, ms=1)
                worker.receive(dict(event, id=1, png="a", finals=["Old"]))
                self.assertTrue(start.wait(2))
                worker.receive(dict(event, id=2, finals=["Old", "New"]))
                release.set()
                self.assertEqual(output.get(timeout=2), dict(cancelled=1))
                self.assertEqual(output.get(timeout=2)["id"], 2)
                self.assertEqual(worker.memory.goal, "New")
                infer.assert_called_once()
            finally:
                release.set()
                worker.receive(dict(close=True))
                thread.join(2)

    def test_native_text_uses_utf8_bytes_and_no_idle_request(self):
        for port in (18894, 8894):
            worker = spark_session.Worker(3, port)
            ready = threading.Event()
            with patch("lab.spark_session.emit", side_effect=lambda **kw: ready.set()) as emitted, \
                    patch("lab.spark_session.infer", return_value=dict(reply="W")) as call:
                thread = threading.Thread(target=worker.run, daemon=True)
                thread.start()
                try:
                    worker.receive(dict(id=1, ms=10, png="a", finals=[], partial="Città...",
                                        incremental=True, native_text=True))
                    self.assertTrue(ready.wait(2))
                    if port == 18894:
                        call.assert_called_once()
                        self.assertEqual(call.call_args.kwargs, dict(prefix_bytes=len('{"speech": ["Città'.encode())))
                        self.assertIsNone(worker.pending)
                        self.assertEqual(worker.last[0], 1)
                    else:
                        call.assert_not_called()
                        self.assertIn("error", emitted.call_args.kwargs)
                finally:
                    worker.receive(dict(close=True))
                    thread.join(2)

    def test_speech_probe_requires_text_reuse_and_new_vision(self):
        trial = dict(mode="extra", vision=1, changed=dict(vision=1), requests=[
            dict(kind="image", prompt=100), dict(kind="checkpoint", cached=105),
            dict(kind="partial", cached=100)])
        self.assertFalse(passed(trial))
        trial["requests"][-1]["cached"] = 110
        self.assertTrue(passed(trial))
        self.assertFalse(passed(dict(trial, changed=dict(vision=0))))

    def test_incremental_revisions_and_final_share_only_exact_text(self):
        memory = spark_session.Memory(3)
        event = dict(finals=["Prima"], ms=10, incremental=True)
        stem = 'Perché "lì" \\ è\nmarzo'
        partial = memory.request(dict(event, partial=stem+"..."), "frame")
        prefix = spark_session.speech_prefix(partial)
        final = memory.request(dict(event, finals=["Prima", stem+" e poi"], ms=20), "frame")
        corrected = memory.request(dict(event, partial="Aprile"), "frame")
        for msg in (partial, final):
            self.assertTrue(msg[-1]["content"][-1]["text"].startswith(prefix))
        self.assertFalse(corrected[-1]["content"][-1]["text"].startswith(prefix))
        self.assertIsNone(spark_session.speech_prefix(final))
        self.assertIsNone(spark_session.speech_prefix(memory.request(dict(event, partial="..."), "frame")))
        self.assertEqual(event["finals"], ["Prima"])
        self.assertFalse(json.loads(final[-1]["content"][-1]["text"])["partial"])
        self.assertFalse(memory.turns)

    def test_checkpoint_cannot_replace_or_commit_a_proposal(self):
        for accept in (False, True):
            worker = spark_session.Worker(3)
            started, release, completed = threading.Event(), threading.Event(), threading.Event()
            emitted = []
            def emit(**kw):
                emitted.append(kw)
                if kw.get("id") == 2:
                    completed.set()
            def infer(conn, messages, *, prefill, native):
                if prefill:
                    started.set()
                    release.wait(2)
                    return dict(prefill=True)
                return dict(reply="W")
            with patch("lab.spark_session.HTTPConnection"), patch("lab.spark_session.emit", side_effect=emit), \
                    patch("lab.spark_session.infer", side_effect=infer):
                thread = threading.Thread(target=worker.run, daemon=True)
                thread.start()
                try:
                    worker.receive(dict(id=1, ms=10, png="a", finals=[], partial="Marte.", incremental=True))
                    self.assertTrue(started.wait(2))
                    if accept:
                        worker.receive(dict(accept=1))
                    worker.receive(dict(id=2, ms=20, png="b", finals=["Marzo"], incremental=True))
                    release.set()
                    self.assertTrue(completed.wait(2))
                    self.assertEqual(emitted[1], dict(checkpoint=1, cancelled=True))
                    self.assertEqual(len(emitted), 3)
                    self.assertEqual(worker.last[0], 2)
                    self.assertEqual("Marte." in json.dumps(worker.memory.turns), accept)
                finally:
                    release.set()
                    worker.receive(dict(close=True))
                    thread.join(2)

    def test_prefill_does_not_contribute_generated_tokens(self):
        memory = spark_session.Memory(3)
        event = dict(finals=["precedente"], ms=100)
        messages = memory.request(dict(event, prefill=True), "frame")
        current = memory.request(dict(event, partial="altra"), "frame")
        self.assertTrue(current[-1]["content"][-1]["text"].startswith(messages[-1]["content"][-1]["text"]))
        conn = Mock()
        conn.getresponse.return_value.status = 200
        conn.getresponse.return_value.read.return_value = b'{"choices":[{"message":{"content":"C X|0 0"}}]}'
        result = spark_session.infer(conn, messages, prefill=True)
        body = json.loads(conn.request.call_args.args[2])
        self.assertNotIn("grammar", body)
        self.assertEqual(body["max_tokens"], 1)
        self.assertTrue(body["chat_template_kwargs"]["continue_final_message"])
        self.assertNotIn("reply", result)
        self.assertFalse(memory.turns)
        spark_session.infer(conn, current, native=True)
        body = json.loads(conn.request.call_args.args[2])
        self.assertTrue(body["chat_template_kwargs"]["cache_last_image"])
        self.assertEqual(body["grammar"], spark_session.GRAMMAR)

    def test_superseded_prefill_continues_only_for_same_frame(self):
        worker = spark_session.Worker(3)
        conn = Mock()
        worker.priming = True
        worker.active = conn, 1
        worker.image = "frame"
        worker.receive(dict(cancel=True))
        worker.receive(dict(id=2))
        worker.receive(dict(id=3))
        self.assertEqual(worker.pending["id"], 3)
        conn.sock.shutdown.assert_not_called()
        with patch("lab.spark_session.emit") as emit:
            worker.receive(dict(id=4, png="new"))
            emit.assert_called_once_with(cancelled=1)
        conn.sock.shutdown.assert_called_once()
        self.assertIsNone(worker.active)

    def test_metrics_require_quiet_endpoint(self):
        before = dict(vision=3, complete=4, admitted=4, failed=0, cancelled=0, prefill=6)
        after = dict(before, complete=5, admitted=5)
        self.assertEqual(delta(before, after)["vision"], 0)
        for bad in (dict(vision=2), dict(complete=6), dict(admitted=6), dict(cancelled=1), dict(failed=1),
                    dict(prefill=0)):
            with self.assertRaises(RuntimeError):
                delta(before, dict(after, **bad))

    def test_prefix_and_window(self):
        m = spark_session.Memory(3)
        for i in range(5):
            event = dict(finals=["uno", "due"][:min(i+1, 2)], ms=i)
            msg = m.request(event, f"frame{i}")
            if i == 1:
                self.assertEqual(msg[:-2], first)
            if i == 0:
                first = msg
            m.commit(msg[-1], "C Test|1 2", len(event["finals"]))
        data = json.dumps(m.turns)
        for word in ("uno", "due", "frame3", "frame4"):
            self.assertEqual(data.count(word), 1)
        self.assertNotIn("frame2", data)

    def test_slow_reply_cancel_and_ack(self):
        w = spark_session.Worker(3)
        start, release, complete = threading.Event(), threading.Event(), threading.Event()
        emitted = []
        def emit(**kw):
            emitted.append(kw)
            if kw.get("id") == 3:
                complete.set()
        def infer(conn, messages, *, prefill, native):
            start.set()
            release.wait(2)
            return dict(reply="F")
        with patch("lab.spark_session.emit", side_effect=emit), patch("lab.spark_session.infer", side_effect=infer):
            thread = threading.Thread(target=w.run, daemon=True)
            thread.start()
            try:
                w.receive(dict(id=1, ms=0, finals=[], png="test"))
                self.assertTrue(start.wait(2))
                w.receive(dict(id=2, ms=1, finals=["old"]))
                w.receive(dict(id=3, ms=2, finals=["new"]))
                release.set()
                self.assertTrue(complete.wait(2))
                self.assertEqual(emitted, [dict(cancelled=1), dict(id=3, reply="F", backend_ms=emitted[-1]["backend_ms"])])
                self.assertFalse(w.memory.turns)
                with self.assertRaises(ValueError):
                    w.receive(dict(accept=1))
                w.receive(dict(accept=3))
                self.assertNotIn("old", json.dumps(w.memory.turns))
            finally:
                w.receive(dict(close=True))
                thread.join(2)
            self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
