"""Clause model v6. encode/encode_char are copied from the training notebook; do not edit (parity test)."""
import hashlib
import json
import re

import numpy as np
import onnxruntime as ort

from .. import config

VOCAB, MAXLEN = 16384, 24
CHARVOCAB = 8192


def encode(text):
    toks = re.findall(r"[a-z0-9]+", text.lower())[:MAXLEN]
    ids = [(int(hashlib.md5(t.encode()).hexdigest()[:8], 16) % (VOCAB - 1)) + 1 for t in toks]
    return ids + [0] * (MAXLEN - len(ids))


def encode_char(text):
    s = " " + text.lower() + " "
    ids = [(int(hashlib.md5(s[i:i+3].encode()).hexdigest()[:8], 16) % (CHARVOCAB - 1)) + 1
           for i in range(len(s) - 2)][:48]
    return ids + [0] * (48 - len(ids))


class Intent:
    def __init__(self, cfg):
        meta = json.loads((config.ROOT / cfg["labels"]).read_text())
        self.labels = meta["labels"]
        assert (meta["vocab"], meta["maxlen"]) == (VOCAB, MAXLEN), "labels file does not match preprocessing"
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(str(config.ROOT / cfg["model"]), opts, providers=["CPUExecutionProvider"])

    def classify(self, text):
        logits = self.session.run(None, {"tokens": np.array([encode(text)], np.int64),
                                         "chars": np.array([encode_char(text)], np.int64)})[0][0]
        p = np.exp(logits - logits.max())
        p /= p.sum()
        return [(self.labels[i], float(p[i])) for i in p.argsort()[::-1][:3]]


def create(cfg):
    return Intent(cfg)
