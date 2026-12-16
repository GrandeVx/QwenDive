"""Session-local optimizations for the pinned Venus duplex, text output only."""
from copy import copy


class FrameMemory:
    """One exact PNG per session. Replay its features at each new time position."""
    def __init__(self, model):
        self.model = model
        self.image = self.features = None

    def begin(self, image):
        self.hit = self.features is not None and image == self.image
        if not self.hit:
            self.image = image
            self.features = None

    def get_vision_embedding(self, processed):
        if self.features is None:
            self.features = self.model.get_vision_embedding(processed)
        return self.features

    def __getattr__(self, key):
        return getattr(self.model, key)


def grouped_attention(module, query, key, value, attention_mask, **kwargs):
    from torch.nn.functional import scaled_dot_product_attention
    from transformers.integrations.sdpa_attention import sdpa_attention_forward

    if "venus_kv" in kwargs:
        return kwargs["venus_kv"].attend(module.layer_idx, query, key, value, kwargs["scaling"])

    # Decode attends to the entire past. Keep the upstream causal mask for prefill.
    if query.size(2) != 1 or attention_mask is not None:
        return sdpa_attention_forward(module, query, key, value, attention_mask, **kwargs)
    out = scaled_dot_product_attention(query, key, value, scale=kwargs["scaling"], enable_gqa=True)
    return out.transpose(1, 2).contiguous(), None


def configure_attention(llm, fast):
    from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS

    # Keep the parent on SDPA so Qwen3Model continues to construct its normal mask.
    ALL_ATTENTION_FUNCTIONS["venus_gqa"] = grouped_attention
    config = copy(llm.model.config)
    if fast and config._attn_implementation == "sdpa":
        config._attn_implementation = "venus_gqa"
    for layer in llm.model.layers:
        layer.self_attn.config = config
    return config._attn_implementation


class Decoder:
    """Combine the unit marker, image and audio into one causal forward."""
    def __init__(self, native, terminators):
        self.native = native
        self.cancelled = None
        self.point_format = None
        self.kv = None
        self.terminators = set(terminators)
        self.terminating = False
        self.pending = []
        self.prefilling = False

    def __getattr__(self, key):
        return getattr(self.native, key)

    def register_unit_start(self):
        if self.prefilling or self.pending:
            raise RuntimeError("Incomplete Venus prefill")
        self.prefilling = True
        self.forwards = 0
        self.evicted = 0
        return self.native.register_unit_start()

    def embed_token(self, token):
        if not self.prefilling:
            self.terminating = token in self.terminators
        return self.native.embed_token(token)

    def check_onset(self):
        if self.cancelled is not None:
            onset = self.cancelled()
            if onset is not None:
                raise Revoked(onset)

    def decode(self, **kwargs):
        self.check_onset()
        token = (self.point_format.decode(self.native, **kwargs) if self.point_format
                 else self.native.decode(**kwargs))
        self.check_onset()
        return token

    def register_unit_end(self, **kwargs):
        self.check_onset()
        if self.pending or self.prefilling:
            raise RuntimeError("Incomplete Venus unit")
        return self.native.register_unit_end(**kwargs)

    def feed(self, embeds, return_logits=False):
        import torch
        # Explicit duplex discards logits for a chunk terminator and always
        # follows it with </unit>. Commit both before register_unit_end.
        if self.terminating:
            self.pending.append(embeds)
            return (None, None) if return_logits else None
        if self.prefilling or self.pending:
            self.pending.append(embeds)
            if self.prefilling and not return_logits:
                return
            embeds = torch.cat(self.pending, dim=0)
            self.pending.clear()
            self.prefilling = False

        self.forwards += 1
        if self.kv is not None:
            return self.kv.feed(embeds, return_logits)
        llm = self.native.m
        output = llm.model(inputs_embeds=embeds.unsqueeze(0), past_key_values=self.native.cache,
                           use_cache=True, return_dict=True, output_hidden_states=False)
        self.native.cache = output.past_key_values
        if return_logits:
            hidden = output.last_hidden_state
            return llm.lm_head(hidden[:, -1]), hidden

    def enforce_window(self):
        """Realign RoPE once for all expired units. Keep the same system and unit boundaries."""
        d = self.native
        cfg = d._window_config
        size = d.get_cache_length()
        if not d._window_enabled or size <= cfg.basic_window_high_tokens:
            return False
        length = 0
        for n, unit in enumerate(d._unit_history, 1):
            if unit["type"] == "system" or not unit["length"]:
                return d.enforce_window()
            length += unit["length"]
            if size - length <= cfg.basic_window_low_tokens:
                break
        if not length or not d._drop_tokens_from_cache(length):
            raise RuntimeError("Cannot slide Venus cache")
        del d._unit_history[:n]
        d._sliding_event_count += 1
        d._total_dropped_tokens += length
        d._total_dropped_units += n
        self.evicted = length
        if self.kv is not None:
            self.kv.restore()
        if d.get_cache_length() != d._system_preserve_length + sum(u["length"] for u in d._unit_history):
            raise RuntimeError("Invalid Venus cache length")
        return True


class Revoked(Exception):
    """A later speech onset superseded this unpublished generation."""


def interruptible_generate(d, cancelled, listen_tokens, budget=20):
    """Roll back only the unpublished decode, leaving its multimodal input."""
    from time import monotonic
    decoder = d.decoder
    native = decoder.native
    cursor = decoder.get_cache_length()
    history = [(seq, len(seq)) for seq in (native.generated_tokens, native.generated_special_tokens,
                                          d.res_ids, d.total_ids, d.total_hidden)]
    count, context = d.speak_count, native.context
    decoder.cancelled = cancelled
    try:
        return d.streaming_generate(decode_mode="greedy", max_new_speak_tokens_per_chunk=budget)
    except Revoked as signal:
        decoder.cancelled = None
        stopped = monotonic()
        revoked = decoder.get_cache_length() - cursor
        decoder.pending.clear()
        decoder.terminating = False
        decoder.kv.commit(cursor)
        for seq, length in history:
            del seq[length:]
        d.speak_count, native.context = count, context
        d.pending_logits = None
        d.current_turn_ended = True
        decoder.kv.feed(listen_tokens, False)
        decoder.forwards += 1
        decoder.register_unit_end(input_type="omni", is_listen=True, generated_text="")
        decoder.enforce_window()
        return dict(text="", is_listen=True, end_of_turn=False, n_tokens=0,
                    revoked=revoked, onset_at=signal.args[0], stop_ms=round((stopped-signal.args[0])*1000, 2))
    finally:
        decoder.cancelled = None


class PointFormat:
    """Constrain only a model-initiated POINT| prefix, never ordinary captions."""
    def __init__(self, duplex):
        self.tokenizer = duplex.tokenizer
        self.end = duplex.turn_eos_token_id
        self.chunk = duplex.chunk_eos_token_id
        self.digits = [self.tokenizer.convert_tokens_to_ids(s) for s in "0123456789"]
        self.bar = self.tokenizer.convert_tokens_to_ids("|")
        self.body = ""
        self.ended = False

    def choices(self):
        if self.body is None or not self.body.startswith("POINT|"):
            return None
        if self.ended:
            return [self.chunk]
        part = self.body.split("|")[-1]
        stop = self.bar if self.body.count("|") == 1 else self.end
        if not part:
            return self.digits
        if part == "100":
            return [stop, self.digits[0]]
        if part == "0" or len(part) >= 3:
            return [stop]
        return [stop, *self.digits]

    def decode(self, native, **kwargs):
        options = self.choices()
        if options is None:
            token = native.decode(**kwargs)
            if self.body is not None:
                self.body += self.tokenizer.decode([token.item()], skip_special_tokens=True).strip().upper()
                if not "POINT|".startswith(self.body):
                    self.body = None
            return token
        logits = kwargs["logits"]
        selected = options[logits[0, options].argmax().item()] if len(options) > 1 else options[0]
        if selected == self.end:
            self.ended = True
        elif selected != self.chunk:
            self.body += "|" if selected == self.bar else str(self.digits.index(selected))
        import torch
        return logits.new_tensor([selected], dtype=torch.long)
