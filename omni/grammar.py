"""Constrain one duplex turn to a canonical visual action. No task-specific tokens."""
DIGITS = "0123456789"
TURN = "<|turn_eos|>"
CHUNK = "<|chunk_eos|>"
LISTEN = "<|listen|>"
SPEAK = "<|speak|>"
BOS = "<|tts_bos|>"
EOS = "<|tts_eos|>"


def choices(prefix):
    if not prefix:
        return [LISTEN, SPEAK]
    if prefix[-1] == TURN:
        return [CHUNK]
    if prefix[-1] == EOS:
        return [TURN]
    if prefix[-1] == SPEAK:
        return [BOS]
    body = "".join(prefix[2:])
    if not body:
        return list("CWFB")
    if body == "C":
        return [" "]
    if body.startswith("C "):
        number = body.split(" ")[-1]
        if not number:
            return list(DIGITS)
        more = "" if number == "0" or len(number) >= 3 else DIGITS
        if number == "100":
            more = "0"
        return list(more) + ([" "] if body.count(" ") == 1 else [EOS])
    return [EOS]


class ActionDecoder:
    """Greedy selection on allowed IDs, with native listen and speech delimiters."""
    def __init__(self, tokenizer):
        self.prefix = []
        self.ids = {}
        for symbol in [LISTEN, SPEAK, BOS, EOS, TURN, CHUNK, *"CWFB ", *DIGITS]:
            ids = tokenizer.encode(symbol, add_special_tokens=False)
            if len(ids) != 1 or tokenizer.decode(ids) != symbol or ids[0] in self.ids.values():
                raise ValueError(f"Expected a unique single token for {symbol!r}")
            self.ids[symbol] = ids[0]

    def decode(self, logits, **kwargs):
        import torch
        options = choices(self.prefix)
        ids = [self.ids[s] for s in options]
        i = logits[0, ids].argmax().item() if len(ids) > 1 else 0
        self.prefix.append(options[i])
        if options[i] in (LISTEN, CHUNK):
            self.prefix.clear()
        return logits.new_tensor([ids[i]], dtype=torch.long)
