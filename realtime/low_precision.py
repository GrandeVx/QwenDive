"""Experimental, reversible precision changes for Venus. No checkpoint writes."""
from contextlib import contextmanager

import torch
from fp8_probe import quantize


def pack4(quantizer, x):
    # Transformer Engine 2.17 provides rowwise, GEMM-ready swizzled scales.
    t = quantizer(x)
    return (t._rowwise_data.view(torch.float4_e2m1fn_x2),
            t._rowwise_scale_inv.view(torch.float8_e4m3fn), t._amax_rowwise / 2688)


class Projection(torch.nn.Module):
    def __init__(self, layer, kind):
        super().__init__()
        if layer.bias is not None or layer.weight.dtype != torch.bfloat16:
            raise ValueError("Expected bias-free BF16 projection")
        self.kind = kind
        if kind == "fp8":
            self.packed, self.scale = quantize(layer.weight)
        elif kind == "fp4":
            from transformer_engine.pytorch.tensor.nvfp4_tensor import NVFP4Quantizer
            self.quantizer = NVFP4Quantizer(columnwise=False)
            self.quantizer.optimize_for_gemm = True
            self.packed, self.scale, self.factor = pack4(self.quantizer, layer.weight)
        else:
            raise ValueError(kind)

    def forward(self, x):
        matrix = x.reshape(-1, x.size(-1))
        if self.kind == "fp8":
            data, scale = quantize(matrix)
            out = torch._scaled_mm(data, self.packed.t(), scale_a=scale, scale_b=self.scale,
                                   out_dtype=torch.bfloat16)
        else:
            # NVFP4 conversion requires complete 16-row groups, even for one token.
            n = matrix.size(0)
            padded = torch.nn.functional.pad(matrix, (0, 0, 0, -n % 16))
            data, scale, factor = pack4(self.quantizer, padded)
            product = torch._scaled_mm(data, self.packed.t(), scale_a=scale, scale_b=self.scale,
                                       out_dtype=torch.float32)
            out = (product[:n] * (factor * self.factor)).bfloat16()
        return out.view(*x.shape[:-1], -1)


@contextmanager
def precision(llm, mode, *, native=False):
    """Only call between sessions. Retain the exact source modules for A/B replays."""
    if mode not in ("bf16", "fp8", "fp4", "mlp8", "mixed"):
        raise ValueError(mode)
    originals = []
    try:
        with torch.inference_mode():
            for i, block in enumerate(llm.model.layers):
                targets = []
                if mode in ("fp8", "fp4", "mixed"):
                    targets.append((block.self_attn, ("q_proj", "k_proj", "v_proj", "o_proj")))
                if mode != "bf16":
                    targets.append((block.mlp.base if native else block.mlp, ("gate_proj", "up_proj", "down_proj")))
                for owner, names in targets:
                    for name in names:
                        layer = getattr(owner, name)
                        use4 = mode == "fp4" or (mode == "mixed" and owner is block.mlp and 4 <= i < 32)
                        replacement = Projection(layer, "fp4" if use4 else "fp8")
                        originals.append((owner, name, layer))
                        setattr(owner, name, replacement)
        yield len(originals)
    finally:
        for owner, name, layer in originals:
            setattr(owner, name, layer)
