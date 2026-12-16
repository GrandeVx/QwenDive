"""One-time conversion of the pinned checkpoint. Runtime needs no Python process."""
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F
from PIL import Image

from adapter import pack
from fp8_probe import quantize
from venus import PROFILES, Venus


class Vision(nn.Module):
    """Trace the checkpoint's image tower at a fixed patch grid."""
    def __init__(self, model, grid):
        super().__init__()
        self.vpm = model.vpm
        self.resampler = model.resampler
        self.register_buffer("grid", grid)
        self.register_buffer("mask", torch.ones(1, 1, int(grid.prod()), dtype=torch.bool, device="cuda"))

    def forward(self, rgb):
        h, w = rgb.shape[:2]
        x = rgb.permute(2, 0, 1).float() / 127.5 - 1
        x = x.reshape(3, h//14, 14, w//14, 14).permute(0, 2, 1, 3, 4)
        x = x.reshape(1, 3, 14, -1).bfloat16()
        y = self.vpm(x, patch_attention_mask=self.mask, tgt_sizes=self.grid).last_hidden_state
        return self.resampler(y, self.grid)[0]


class Speech(nn.Module):
    """Five Whisper positions per 100 ms of the current window. The caller owns all previous keys and values."""
    def __init__(self, model):
        super().__init__()
        self.encoder = model.apm
        self.project = model.audio_projection_layer
        self.pool = model.audio_avg_pooler
        self.heads = model.apm.config.encoder_attention_heads

    def forward(self, mel, positions, past):
        enc = self.encoder
        size = positions.size(0)
        h = F.gelu(enc.conv2(F.gelu(enc.conv1(mel))))[:, :, -size-1:-1].transpose(1, 2)
        h = h + enc.embed_positions.weight.index_select(0, positions)
        update = []
        for i, layer in enumerate(enc.layers):
            a = layer.self_attn
            z = layer.self_attn_layer_norm(h)
            q, k, v = [p(z).view(1, size, self.heads, -1).transpose(1, 2)
                       for p in (a.q_proj, a.k_proj, a.v_proj)]
            update.extend((k, v))
            k = torch.cat((past[2*i], k), 2)
            v = torch.cat((past[2*i+1], v), 2)
            z = F.scaled_dot_product_attention(q, k, v)
            h = h + a.out_proj(z.transpose(1, 2).reshape(1, size, -1))
            h = h + layer.fc2(layer.activation_fn(layer.fc1(layer.final_layer_norm(h))))
        x = self.project(enc.layer_norm(h))
        return self.pool(x.transpose(1, 2)).transpose(1, 2)[0], torch.stack(update)


def export_speech(model, out, bins=80):
    speech = Speech(model).eval()
    n = len(model.apm.layers)
    heads = speech.heads
    width = model.apm.config.d_model//heads
    past = torch.zeros(2*n, 1, heads, 25, width, device="cuda", dtype=torch.bfloat16)
    mel = torch.randn(1, bins, 104, dtype=torch.bfloat16, device="cuda")
    example = (mel[:, :, :14].contiguous(), torch.arange(5, device="cuda"), past)
    # Freezing changes BF16 results for 20- and 25-position windows on GB10.
    # The checkpoint directory name contains hyphens, which LibTorch rejects
    # in the qualified names of submodules retained by an unfrozen graph.
    modules = {type(m): type(m).__module__ for m in speech.modules() if "-" in type(m).__module__}
    try:
        for cls, module in modules.items():
            cls.__module__ = module.replace("-", "_")
        trace = torch.jit.trace(speech, example, check_trace=False)
    finally:
        for cls, module in modules.items():
            cls.__module__ = module
    trace.save(str(out/"speech.pt"))
    trace = torch.jit.load(str(out/"speech.pt"))
    # Match the native worker, which disables JIT graph specialization.
    with torch.jit.optimized_execution(False):
        for count in range(1, 11):
            for offset in (0, 25):
                x = mel[:, :, :10*count+(4 if offset else 2)].contiguous()
                pos = torch.arange(offset, offset+5*count, device="cuda")
                kv = past[:, :, :, :offset]
                result = trace(x, pos, kv)
                assert result[0].shape == (count, 4096) and result[1].size(3) == 5*count
                torch.testing.assert_close(result, speech(x, pos, kv))
    return n, heads, width


def encoders(model, d, out):
    image = d.processor.process_image([Image.new("RGB", (1280, 720))], max_slice_nums=1)
    grid = image["tgt_sizes"][0].to("cuda", torch.int32)
    print("grid", grid)
    h, w = [14*int(x) for x in grid[0]]
    vision = Vision(model, grid).eval()
    rgb = torch.randint(0, 256, (h, w, 3), dtype=torch.uint8, device="cuda")
    trace = torch.jit.trace(vision, (rgb,), check_trace=False)
    torch.testing.assert_close(trace(rgb), vision(rgb))
    torch.jit.freeze(trace.eval()).save(str(out/"vision.pt"))
    filters = d.processor._streaming_mel_processor.feature_extractor.mel_filters
    torch.from_numpy(filters).float().numpy().tofile(out/"mel.bin")
    n, heads, width = export_speech(model, out, filters.shape[1])
    params = [h, w, n, heads, width, filters.shape[1], len(model.apm.embed_positions.weight)]
    print("encoders", params)
    (out/"geometry").write_text(" ".join(map(str, params)))


def language(model, d, out):
    llm = model.llm
    cfg = llm.config
    tok = d.tokenizer
    assert (cfg.hidden_size, cfg.intermediate_size, cfg.num_attention_heads,
            cfg.num_key_value_heads, cfg.head_dim) == (4096, 12288, 32, 8, 128)
    assert d.ls_mode == "explicit"
    prompt = Path(__file__).with_name("actions.txt").read_text().strip()
    actions = tok.encode("<|im_start|>system\n"+prompt+"<|im_end|>", add_special_tokens=False)
    (out/"actions").write_text(" ".join(map(str, actions)))
    with (out/"language").open("w") as f:
        print("QD1", len(llm.model.layers), cfg.vocab_size, cfg.rms_norm_eps, file=f)
        print(d.unit_token_id, d.image_start_token_id, d.image_end_token_id, d.slice_start_token_id,
              d.slice_end_token_id, d.listen_token_id, tok.convert_tokens_to_ids("</unit>"),
              d.chunk_eos_token_id, d.speak_token_id, d.tts_bos_token_id, file=f)
        for group in (d.chunk_terminator_token_ids, d.turn_terminator_token_ids,
                      d.decoder.native.forbidden_token_ids or [], tok.all_special_ids):
            print(len(group), *group, file=f)
        for prompt in (PROFILES["live"], PROFILES["studio"]):
            ids = tok.encode("<|im_start|>system\n"+prompt+"<|im_end|>", add_special_tokens=False)
            print(len(ids), *ids, file=f)
    with (out/"vocab").open("w") as f:
        size = len(tok)
        for i in range(cfg.vocab_size):
            text = tok.decode([i], skip_special_tokens=True) if i < size else ""
            print(text.encode().hex(), file=f)
    with (out/"weights.bin").open("wb") as file:
        def write(t):
            t.detach().contiguous().view(-1).view(torch.uint8).cpu().numpy().tofile(file)

        write(llm.model.rotary_emb.inv_freq.float())
        write(llm.model.embed_tokens.weight)
        write(llm.model.norm.weight)
        write(llm.lm_head.weight)
        for layer in llm.model.layers:
            a = layer.self_attn
            for mod in (layer.input_layernorm, a.q_proj, a.k_proj, a.v_proj, a.q_norm, a.k_norm,
                        a.o_proj, layer.post_attention_layernorm):
                write(mod.weight)
            scales = []
            for mod in (layer.mlp.gate_proj, layer.mlp.up_proj, layer.mlp.down_proj):
                rows, scale = pack(mod.weight)
                write(rows)
                scales.append(scale)
                matrix, factor = quantize(mod.weight)
                write(matrix)
                write(factor)
            write(torch.cat(scales))


if __name__ == "__main__":
    with torch.inference_mode():
        engine = Venus()
        engine.reset("live")
        directory = Path("/out")
        encoders(engine.model, engine.agent.duplex, directory)
        language(engine.model, engine.agent.duplex, directory)
