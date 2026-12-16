"""Split encoders and ordered, text-only Venus inference on the pinned checkpoint."""
import base64
import hashlib
from collections import OrderedDict
from copy import copy
from time import monotonic

import torch
import worker


class AudioSink:
    """Let the native streaming processor manage sample overlap and speech KV."""
    def register_unit_start(self):
        pass

    def embed_token(self, token):
        return None

    def feed(self, embeddings, return_logits=False):
        if return_logits:
            return embeddings, None


class Stream:
    def __init__(self, engine):
        self.engine = engine
        self.live = engine.live
        self.watch = None
        if self.live:
            from duplex import TurnWatch
            self.watch = TurnWatch()
        self.d = d = engine.agent.duplex
        self.speech = copy(d)
        self.speech.decoder = AudioSink()
        self.speech.prefill_schema_tokens = []
        self.images = OrderedDict() if engine.flow else None
        self.hits = 0
        self.unit = None
        if engine.progressive:
            from duplex import AudioUnit
            self.unit = AudioUnit(engine.early)
            self.tail = []
            self.unit_prefix = None
        self.prefix = None
        self.preview = None
        self.sound = torch.cuda.Stream()
        self.sight = torch.cuda.Stream()
        self.history = torch.cuda.current_stream()
        self.tokens = d.decoder.embed_tokens([d.unit_token_id, d.image_start_token_id,
                                            d.image_end_token_id, d.listen_token_id,
                                            d.tokenizer.convert_tokens_to_ids("</unit>")])
        if self.live:
            self.slice_tokens = d.decoder.embed_tokens([d.slice_start_token_id, d.slice_end_token_id])
        if engine.flow_graphs:
            d.decoder.kv.prepare_stream(self.tokens)
        self.sound.wait_stream(self.history)
        self.sight.wait_stream(self.history)

    @torch.inference_mode()
    def video(self, image, slices=1):
        start = monotonic()
        if self.images is not None:
            key = (slices, hashlib.sha256(image.encode("ascii")).digest())
            if key in self.images:
                self.images.move_to_end(key)
                self.hits += 1
                return self.images[key], (monotonic()-start)*1000
        with torch.cuda.stream(self.sight):
            pixels = self.d.processor.process_image([worker.image(image)], max_slice_nums=slices)
            features = self.engine.model.get_vision_embedding(pixels.to(self.d.device))[0]
            if features.ndim != 3 or not 1 <= features.size(0) <= (1 if slices == 1 else slices + 1) or features.size(1) != 64:
                raise ValueError("Unexpected vision embedding shape")
            self.sight.synchronize()
        if self.images is not None:
            self.images[key] = features
            if len(self.images) > 4:
                self.images.popitem(last=False)
        return features, (monotonic()-start)*1000

    @torch.inference_mode()
    def audio(self, pcm):
        start = monotonic()
        raw = base64.b64decode(pcm, validate=True)
        if len(raw) != self.d.CHUNK_MS * 32:
            raise ValueError("Invalid audio duration")
        with torch.cuda.stream(self.sound):
            result = self.speech.streaming_prefill(audio_waveform=worker.audio(pcm))
            if not result["success"]:
                raise RuntimeError(result["reason"])
            features = self.speech.pending_logits
            self.speech.pending_logits = None
            self.speech.prefill_schema_tokens.clear()
            self.sound.synchronize()
        return features, raw, (monotonic()-start)*1000

    @torch.inference_mode()
    def observe(self, encoded):
        image, elapsed = encoded
        start = monotonic()
        with torch.cuda.stream(self.history):
            image.record_stream(self.history)
            self.overview = self.prefix = torch.cat([self.tokens[:2], image[0], self.tokens[2:3]])
            self.image_tokens = 64 * len(image)
            if len(image) > 1:
                parts = [self.prefix]
                for tile in image[1:]:
                    parts.extend([self.slice_tokens[:1], tile, self.slice_tokens[1:]])
                self.prefix = torch.cat(parts)
            decoder = self.d.decoder
            if self.engine.speculate:
                # The candidate is never in unit history. Restore only its tail
                # on replacement. Compute at most one speculative prefix per unit.
                if self.preview is None:
                    self.preview = decoder.get_cache_length()
                    decoder.kv.feed(self.prefix, False)
                elif self.preview >= 0:
                    decoder.kv.commit(self.preview)
                    self.preview = -1
            self.history.synchronize()
        return elapsed + (monotonic()-start)*1000

    @torch.inference_mode()
    def respond(self, encoded, defer=False, cancelled=None):
        audio, raw, elapsed = encoded
        d = self.d
        decoder = d.decoder
        flow = getattr(self, "images", None) is not None
        prior_replays = decoder.kv.replays if flow else 0
        close = True
        if self.unit is None:
            flags = self.engine.gate.before(d, raw)
        else:
            close, flags = self.unit.advance(self.engine.gate, d, raw)
        # A queued older boundary can already be obsolete before its
        # first forward. Commit the input once without opening a decode.
        superseded = close and cancelled is not None and cancelled() is not None
        if superseded:
            flags["forced_listen"] = True
            self.engine.gate.pending = False
        watch = getattr(self, "watch", None)
        if watch and watch.revision != self.engine.gate.activity.revision:
            from venus_fast import PointFormat
            decoder.point_format = PointFormat(d)
        retry = watch and watch.before(self.engine.gate, flags, close)
        start = monotonic()
        with torch.cuda.stream(self.history):
            audio.record_stream(self.history)
            prepared = self.preview is not None and self.preview >= 0
            decoder.forwards = 1
            decoder.evicted = 0
            refreshed = False
            deferred = defer and not close
            if self.unit is not None:
                if len(audio) != 1:
                    raise RuntimeError("Expected one progressive audio token")
                if not self.tail:
                    self.written = 0
                    self.base = decoder.get_cache_length()
                    decoder.native.register_unit_start()
                # Venus requires image before audio. Only the unfinished unit
                # may be rewritten when a newer frame replaces its prefix.
                if deferred:
                    if not flow:
                        self.unit_prefix = None
                elif self.unit_prefix is not self.prefix:
                    refreshed = bool(self.written if flow else self.tail)
                    if refreshed:
                        decoder.kv.commit(self.base)
                    self.unit_prefix = self.prefix
                    embeddings = [self.prefix, *self.tail, audio]
                else:
                    prepared = True
                    embeddings = [*self.tail[self.written:], audio]
                self.tail.append(audio)
                if not deferred:
                    self.written = len(self.tail)
                if close:
                    self.unit_prefix = None
                    self.tail.clear()
            else:
                if prepared:
                    decoder.kv.commit(self.preview)
                decoder.native.register_unit_start()
                if prepared:
                    decoder.kv.commit(self.preview + len(self.prefix))
                self.preview = None
                embeddings = [audio] if prepared else [self.prefix, audio]
            if close:
                d.audio_chunk_idx += 1
                d.current_mode = "OMNI"
            if not close:
                if deferred:
                    decoder.forwards = 0
                else:
                    decoder.kv.feed(torch.cat(embeddings), False)
                    self.history.synchronize()
                middle = monotonic()
                reply = dict(text="", listen=True, end=False, output_tokens=0)
            elif flags["forced_listen"]:
                # Known control tokens need no vocabulary projection or sampling.
                decoder.kv.feed(torch.cat([*embeddings, self.tokens[3:]]), False)
                decoder.register_unit_end(input_type="omni", is_listen=True, generated_text="")
                decoder.enforce_window()
                d._streaming_generate_count += 1
                self.history.synchronize()
                middle = monotonic()
                reply = dict(text="", listen=True, end=False, output_tokens=0)
            else:
                d.pending_logits, _ = decoder.kv.feed(torch.cat(embeddings), True)
                self.history.synchronize()
                middle = monotonic()
                if cancelled is None:
                    result = d.streaming_generate(decode_mode="greedy", max_new_speak_tokens_per_chunk=20)
                else:
                    from venus_fast import interruptible_generate
                    if retry:
                        # Give the native speak token one extra chance, never force a reply.
                        d.pending_logits[0, d.speak_token_id] += 5
                    result = interruptible_generate(d, cancelled, self.tokens[3:], 8 if watch else 20)
                self.history.synchronize()
                reply = dict(text=result["text"], listen=result["is_listen"],
                             end=result["end_of_turn"], output_tokens=result["n_tokens"])
                if watch and "revoked" not in result and not reply["listen"]:
                    # Venus omits position zero assuming a speech delimiter. It
                    # can be a visible token in the text-only stream.
                    reply["text"] = d.tokenizer.decode(d.total_ids, skip_special_tokens=True)
                if "revoked" in result:
                    # Only the later onset, still queued as PCM, can rearm.
                    self.engine.gate.pending = False
                    flags["interrupted"] = True
                    reply.update(revoked=result["revoked"], stop_ms=result["stop_ms"],
                                 settled_ms=round((monotonic()-result["onset_at"])*1000, 2))
                d.total_hidden.clear()
                d.total_ids.clear()
        if watch:
            watch.after(self.engine.gate, d, reply, flags, close)
            reply["retry"] = bool(retry)
        image_tokens = getattr(self, "image_tokens", 0)
        if watch and close:
            self.prefix = self.overview
            self.image_tokens = 64
        if flow:
            reply.update(graph_hits=decoder.kv.replays-prior_replays, image_hits=self.hits,
                         capture_ms=round(decoder.kv.captures_ms, 2))
        self.engine.gate.after(reply)
        return dict(**reply, **flags, prepared=prepared, audio_tokens=len(audio),
                    unit_closed=close, refreshed=refreshed, deferred=deferred, superseded=superseded,
                    image_tokens=image_tokens, precision="bf16",
                    audio_ms=round(elapsed, 2), prefill_ms=round(1000*(middle-start), 2),
                    decode_ms=round(1000*(monotonic()-middle), 2),
                    context_tokens=decoder.get_cache_length(), forwards=decoder.forwards,
                    evicted_tokens=decoder.evicted, attention="flash_kv")
