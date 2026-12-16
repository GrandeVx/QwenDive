"""Export only the variable-length speech graph and reference audio for comparison."""
import torch
import worker
from export import export_speech
from reference import OUT, trace


@torch.inference_mode()
def main():
    torch.set_num_threads(4)
    model = worker.load("/venus/Realtime-Venus-Omni")
    print("Validated speech graph", export_speech(model, OUT), flush=True)
    for name in ("search", "channel"):
        trace(model, name, 500)


if __name__ == "__main__":
    main()
