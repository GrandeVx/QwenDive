"""Generate fictional Mac media once for both engines. Run from the repo root."""
import json
import sys
import tempfile
from pathlib import Path

from lab.native_dialogue import page
from lab.realtime_check import utterance


def generate(directory):
    directory.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        for name, questions in {
            "search": ["What is written in the search bar?", "What is on my screen?",
                       "What is the first hotel called?"],
            "channel": ["How many subscribers are there?", "What is the name of the channel?",
                        "How many videos are there?"],
        }.items():
            (directory/f"{name}.png").write_bytes(page(0, hotels=name == "search"))
            pcm = bytearray(32000)
            spans = []
            for question in questions:
                start = len(pcm)//16000
                pcm.extend(utterance(question, Path(tmp)/"voice.wav", 3))
                spans.append(dict(question=question, start=start, stop=len(pcm)//16000))
            (directory/f"{name}.pcm").write_bytes(pcm)
            (directory/f"{name}.json").write_text(json.dumps(spans)+"\n")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
