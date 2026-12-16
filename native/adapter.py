"""Experimental single-token backend. No import or build on the desktop path."""
import ctypes
from contextlib import contextmanager

import torch


def library(path):
    lib = ctypes.CDLL(str(path))
    lib.qd_mlp.argtypes = [ctypes.c_void_p] * 8
    lib.qd_mlp.restype = ctypes.c_int
    return lib


def pack(weight):
    scale = weight.abs().amax(dim=1).float().clamp_min(1e-8) / 448
    return (weight.float() / scale[:, None]).clamp(-448, 448).to(torch.float8_e4m3fn), scale


class NativeMLP(torch.nn.Module):
    """Fixed weights on the current GPU. Larger prefills keep the original MLP."""
    def __init__(self, base, lib, fp8):
        super().__init__()
        self.base = base
        self.launch = lib.qd_mlp
        self.hits = self.fallbacks = 0
        self.device = torch.device("cuda", torch.cuda.current_device())
        weights = []
        scales = []
        if base.config.hidden_act != "silu":
            raise ValueError("Expected SiLU")
        for linear, shape in ((base.gate_proj, (12288, 4096)), (base.up_proj, (12288, 4096)),
                              (base.down_proj, (4096, 12288))):
            w = linear.weight
            if (linear.bias is not None or w.shape != shape or w.dtype != torch.bfloat16 or
                    w.device != self.device or not w.is_contiguous() or w.data_ptr() % 16):
                raise ValueError("Expected aligned, contiguous Venus BF16 weights")
            if fp8:
                w, scale = pack(w)
                scales.append(scale)
            weights.append(w)
        self.weights = weights
        self.scales = torch.cat(scales) if fp8 else None

    def forward(self, x):
        if (x.shape[-1:] != (4096,) or x.numel() != 4096 or x.dtype != torch.bfloat16
                or x.device != self.device or not x.is_contiguous() or x.data_ptr() % 16
                or torch.is_grad_enabled()):
            self.fallbacks += 1
            return self.base(x)
        self.hits += 1
        with torch.cuda.device(self.device):
            tmp = x.new_empty((12288,))
            y = torch.empty_like(x)
            code = self.launch(x.data_ptr(), *(w.data_ptr() for w in self.weights),
                               self.scales.data_ptr() if self.scales is not None else None,
                               tmp.data_ptr(), y.data_ptr(), torch.cuda.current_stream().cuda_stream)
        if code:
            raise RuntimeError(f"CUDA launch failed with status {code}")
        return y


@contextmanager
def install(llm, lib, fp8):
    replaced = []
    try:
        for layer in llm.model.layers:
            module = NativeMLP(layer.mlp, lib, fp8)
            replaced.append((layer, module))
            layer.mlp = module
        yield [module for _, module in replaced]
    finally:
        for layer, module in replaced:
            layer.mlp = module.base
