"""Fixed-address KV storage for the pinned, batch-one Venus Qwen3 backbone."""
import time

import torch
from flash_attn import flash_attn_with_kvcache


class KV:
    def __init__(self, llm, cache, graphs, extra=0):
        self.llm = llm
        self.cache = cache
        self.graphs = {} if graphs else None
        self.lazy = ((77, True), (1, True), (2, False))
        # 8000-token high watermark plus room for one complete unit.
        self.capacity = 8192 + extra
        self.position = torch.zeros(1, device=llm.device, dtype=torch.int32)
        if llm.config.sliding_window is not None and llm.config.use_sliding_window:
            raise ValueError("This path requires full causal attention")
        self.storage = []
        for keys, values in cache:
            shape = (1, self.capacity, keys.size(1), keys.size(-1))
            self.storage.append((keys.new_zeros(shape), values.new_zeros(shape)))
        self.restore()
        self.captures_ms = 0
        self.replays = 0

    def restore(self):
        # Native window compression replaces tensors. Restore the original addresses.
        n = self.cache.get_seq_length()
        for (k, v), (keys, values) in zip(self.storage, self.cache):
            k[:, :n].copy_(keys.transpose(1, 2))
            v[:, :n].copy_(values.transpose(1, 2))
        self.commit(n)

    def commit(self, n):
        self.cache._seen_tokens = n
        for i, (k, v) in enumerate(self.storage):
            self.cache.key_cache[i] = k[:, :n].transpose(1, 2)
            self.cache.value_cache[i] = v[:, :n].transpose(1, 2)

    def attend(self, layer, q, k, v, scale):
        # The kernel appends the rotated keys and values before causal attention.
        keys, values = self.storage[layer]
        return flash_attn_with_kvcache(q.transpose(1, 2), keys, values,
                                       k=k.transpose(1, 2), v=v.transpose(1, 2),
                                       cache_seqlens=self.position, softmax_scale=scale,
                                       causal=True), None

    def forward(self, x, logits):
        positions = torch.arange(x.size(0), device=x.device) + self.position
        hidden = self.llm.model(inputs_embeds=x.unsqueeze(0), use_cache=False,
                                cache_position=positions, venus_kv=self,
                                output_hidden_states=False, return_dict=True).last_hidden_state
        if logits:
            return self.llm.lm_head(hidden[:, -1]), hidden

    def capture(self, x, logits):
        # Repeated warmup writes overwrite the same new positions, never the prefix.
        start = time.monotonic()
        graph = torch.cuda.CUDAGraph()
        buf = x.clone()
        stream = torch.cuda.Stream()
        stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(stream):
            for _ in range(2):
                self.forward(buf, logits)
        torch.cuda.current_stream().wait_stream(stream)
        with torch.cuda.graph(graph, stream=stream):
            output = self.forward(buf, logits)
        self.captures_ms += (time.monotonic()-start)*1000
        return graph, buf, output

    def prepare_stream(self, prototype):
        """Capture before audio and vision threads exist. Never advance logical KV."""
        self.lazy = ()
        self.position.fill_(self.cache.get_seq_length())
        for size, logits in ((1, False), (1, True), (2, False), (3, False),
                             (68, False), (72, True), (74, False)):
            buf = prototype[:1].expand(size, -1).contiguous()
            self.graphs[size, logits] = self.capture(buf, logits)
        torch.cuda.synchronize()

    def feed(self, x, logits):
        start = self.cache.get_seq_length()
        n = start + x.size(0)
        if x.ndim != 2 or not x.size(0):
            raise ValueError("Expected one nonempty sequence")
        if n > self.capacity:
            raise RuntimeError("Venus KV capacity exceeded")
        self.position.fill_(start)
        key = (x.size(0), logits)
        if self.graphs is None or (key not in self.graphs and key not in self.lazy):
            output = self.forward(x, logits)
        else:
            if key not in self.graphs:
                self.graphs[key] = self.capture(x, logits)
            graph, buf, output = self.graphs[key]
            buf.copy_(x)
            graph.replay()
            self.replays += 1
        self.commit(n)
        return output
