"""Write models/voice/w2v2_aasist/w2v2-aasist-l4.onnx: the pinned W2V2-AASIST graph with one more output, `ssl4`, the
XLS-R encoder's layer-4 output (frames x 1 x 1024). The replay detector (amfa/factors/voice/replay.py) reads its mean over
frames, so one pass of the model gives both the synthetic-speech score and the replay check. Same weights, same logits.

    python scripts/voice_pad_layer4.py            # needs `pip install onnx` (build time only)

scripts/fetch_models.py runs this when the file is missing; the result is pinned in amfa/common/artifacts.py.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("AMFA_ENV", "development")

SOURCE = "voice/w2v2_aasist/w2v2-aasist.onnx"
TARGET = "voice/w2v2_aasist/w2v2-aasist-l4.onnx"
LAYER4 = "/net/model/encoder/layers.4/Add_2_output_0"     # output of XLS-R transformer layer 4 (0-based), T x B x 1024


def build(models_dir: Path) -> Path:
    import onnx
    from onnx import TensorProto, helper

    from amfa.common import artifacts
    src = artifacts.verified(SOURCE)
    m = onnx.load(str(src))
    if LAYER4 not in {o for n in m.graph.node for o in n.output}:
        raise SystemExit(f"{SOURCE} has no tensor {LAYER4}")
    m.graph.node.append(helper.make_node("Identity", [LAYER4], ["ssl4"], name="ssl4_out"))
    m.graph.output.append(helper.make_tensor_value_info("ssl4", TensorProto.FLOAT, None))
    dest = models_dir / TARGET
    tmp = dest.with_suffix(".onnx.part")
    onnx.save(m, str(tmp))
    tmp.replace(dest)
    return dest


if __name__ == "__main__":
    from amfa import config
    from amfa.common import artifacts
    out = build(config.get().models_dir)
    print(out, artifacts.sha256_file(out))
