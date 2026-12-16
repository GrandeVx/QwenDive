#!/bin/bash
# Run on the Spark with bash, in an isolated user directory. No source builds.
set -euo pipefail
mkdir -p "$HOME/qwendive-omni"/{model,deps,work}
cd "$HOME/qwendive-omni"
image=nvcr.io/nvidia/pytorch:26.07-py3
docker run --rm --entrypoint python --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/deps:/deps" "$image" -m pip install --only-binary=:all: --no-deps --target /deps \
  transformers==4.51.0 huggingface_hub==0.36.2 tokenizers==0.21.4 accelerate==1.10.1 \
  sentencepiece==0.2.3 soundfile==0.14.0 regex==2026.12.10 safetensors==0.8.0 \
  librosa==0.11.0 soxr==1.2.0 audioread==3.1.0 lazy_loader==0.6 pooch==1.9.0
revision=fb09628e98b1f55d8d5b863e0eccfcdd11bff499
route=()
if [[ -n "${OMNI_INTERFACE:-}" ]]; then
  route=(-4 --interface "if!$OMNI_INTERFACE")
fi
cd model
for name in added_tokens.json config.json configuration_minicpmo.py generation_config.json merges.txt \
  model.safetensors.index.json modeling_minicpmo.py modeling_navit_siglip.py preprocessor_config.json \
  processing_minicpmo.py special_tokens_map.json tokenization_minicpmo_fast.py tokenizer.json \
  tokenizer_config.json utils.py vocab.json model-0000{1..4}-of-00004.safetensors; do
  if [[ ! -f "$name" ]]; then
    curl "${route[@]}" -fsSL --retry 5 -C - -o "$name.part" "https://huggingface.co/openbmb/MiniCPM-o-4_5/resolve/$revision/$name"
    mv "$name.part" "$name"
  fi
done
sha256sum --check <<'HASHES'
30c40b9a10386c1bc404568d8829e5aada2e3501d9de6fb46ff80451aff7e077  model-00001-of-00004.safetensors
fe0faef420aca8f771bec1f9fcfaae01206c56b8e64e4429a1ff500c962fbf96  model-00002-of-00004.safetensors
5d0b20153f9bfa88ebcd1cb6bbd5b7cac4c217b3cafb137a291a1b380d8b7821  model-00003-of-00004.safetensors
f61addf4747c94fedcaee059e5d9918ed15543beec494404139a99f2f86c9b31  model-00004-of-00004.safetensors
HASHES
