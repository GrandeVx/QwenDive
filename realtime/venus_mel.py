"""Incremental log mel for the pinned Venus streaming processor."""
from copy import copy
from weakref import proxy

import torch


class RollingMel:
    """Retain pre-normalization features. Revisit only frames touching an edge."""
    def __init__(self, mel):
        self.mel = proxy(mel)
        self.extractor = copy(mel.feature_extractor)
        fe = self.extractor
        if (fe.n_fft, fe.hop_length, fe.sampling_rate, fe.dither) != (400, 160, 16000, 0):
            raise ValueError("Unexpected Venus audio frontend")
        # At the 1e-10 magnitude floor the affine output is -1.5. Defer the
        # dynamic threshold until we know the peak across the entire window.
        fe.set_spac_log_norm(log_floor_db=-10)
        self.cache = None
        self.base = 0

    def features(self, samples):
        return torch.from_numpy(self.extractor._torch_extract_fbank_features(samples[None, :]))

    def __call__(self):
        m = self.mel
        hop = m.hop_length
        x = m.buffer
        if len(x) % hop:
            raise ValueError("Unaligned streaming window")
        dropped = m.base_T - self.base
        if self.cache is None or m.chunk_count <= 1 or dropped < 0:
            cache = self.features(x)
        else:
            cache = self.cache[..., dropped:]
            # Centered 400-sample windows. The last center (L-160) saw
            # reflected samples. Retain two hops of context to recompute it.
            start = cache.size(-1) - 1
            if start < 3 or start >= len(x)//hop:
                cache = self.features(x)
            else:
                tail = self.features(x[(start-2)*hop:])[..., 2:]
                cache = torch.cat((cache[..., :start], tail), dim=-1)
                if dropped:
                    # Sliding moves the reflected left boundary to samples
                    # that used to have real left context.
                    cache[..., :2] = self.features(x[:4*hop])[..., :2]
        self.cache, self.base = cache, m.base_T
        if len(x) < 5*m.sample_rate:
            return cache
        # Upstream applies (log10(power) + 4) / 4 after a max-8 floor.
        return torch.maximum(cache, cache.amax()-2)
