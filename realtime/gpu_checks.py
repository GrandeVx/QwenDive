"""Run inside the Spark benchmark container with python -m unittest gpu_checks."""
import unittest

import torch
from transformers import Qwen3Config, Qwen3ForCausalLM

from venus_fast import configure_attention
from venus_graph import KV


class CacheTests(unittest.TestCase):
    @torch.inference_mode()
    def test_graph_positions_relocation_and_reuse(self):
        torch.manual_seed(45)
        config = Qwen3Config(vocab_size=1024, hidden_size=512, num_hidden_layers=2,
                             num_attention_heads=4, num_key_value_heads=2, head_dim=128,
                             intermediate_size=640, attn_implementation="sdpa",
                             use_sliding_window=False, sliding_window=None)
        llm = Qwen3ForCausalLM(config).to(device="cuda", dtype=torch.bfloat16).eval()
        x = torch.randn(1, 270, 512, dtype=torch.bfloat16, device="cuda")
        reference = llm(inputs_embeds=x, use_cache=False).logits
        self.assertEqual(configure_attention(llm, True), "venus_gqa")
        for graphs in (False, True):
            cache = llm(inputs_embeds=x[:, :8], use_cache=True).past_key_values
            kv = KV(llm, cache, graphs)
            pointers = [k.data_ptr() for k,v in kv.storage]
            start = 8
            for n in [77, 1, 1, 2]*3:
                answer = kv.feed(x[0, start:start+n], n != 2)
                start += n
                self.assertEqual(cache.get_seq_length(), start)
                if answer:
                    expected = reference[:, start-1]
                    torch.testing.assert_close(answer[0], expected, rtol=0.03, atol=0.04)
                    self.assertEqual(answer[0].argmax().item(), expected.argmax().item())
            self.assertEqual(kv.replays, 12 if graphs else 0)
            if graphs:
                start = cache.get_seq_length()
                kv.prepare_stream(x[0])
                self.assertEqual(cache.get_seq_length(), start)
                # Reuse the same graph after rollback, with entirely new inputs.
                for origin in (8, 24):
                    kv.commit(origin)
                    cursor = origin
                    hits = kv.replays
                    for n, project in [(68, False), (1, False), (1, True), (3, False),
                                       (74, False), (72, True), (2, False), (1, True)]:
                        out = kv.feed(x[0, cursor:cursor+n], project)
                        cursor += n
                        if project:
                            torch.testing.assert_close(out[0], reference[:,cursor-1], rtol=0.03, atol=0.04)
                    self.assertEqual(kv.replays-hits, 8)
            # Replace a long prefix with shorter, independent KV tensors as after a slide.
            other = llm(inputs_embeds=x[:, :31], use_cache=True).past_key_values
            cache.key_cache, cache.value_cache = other.key_cache, other.value_cache
            kv.restore()
            self.assertEqual([k.data_ptr() for k,v in kv.storage], pointers)
            logits, _ = kv.feed(x[0, 31:32], True)
            torch.testing.assert_close(logits, reference[:, 31], rtol=0.03, atol=0.04)
            with self.assertRaises(RuntimeError):
                kv.feed(x[0, :1].expand(kv.capacity, -1), True)
