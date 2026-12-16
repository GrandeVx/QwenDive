"""Generate upstream audio features at the worker's 100 ms cadence."""
import numpy as np
import torch

from realtime.venus_stream import AudioSink
from reference import OUT, ROOT
import worker


@torch.inference_mode()
def main():
    torch.set_num_threads(4)
    model = worker.load("/venus/Realtime-Venus-Omni")
    for name in ("search", "channel"):
        model.reset_session(reset_token2wav_cache=True)
        d = model.as_duplex(generate_audio=False, chunk_ms=100, first_chunk_ms=135,
                            sliding_window_mode="basic")
        d.prepare(prefix_system_prompt=(ROOT/"native/actions.txt").read_text().strip())
        d.decoder = AudioSink()
        pcm = np.fromfile(ROOT/f"media/{name}.pcm", dtype="<i2").astype(np.float32)/32768
        with (OUT/f"{name}-100.bin").open("wb") as out:
            for block in pcm.reshape(-1, 1600):
                result = d.streaming_prefill(audio_waveform=block)
                if not result["success"]:
                    raise RuntimeError(result)
                x = d.pending_logits
                assert x.numel() == 4096
                x.cpu().float().numpy().tofile(out)
                d.pending_logits = None
                d.prefill_schema_tokens.clear()
        print(name, "audio ready", flush=True)


if __name__ == "__main__":
    main()
