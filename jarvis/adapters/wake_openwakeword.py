import logging

from openwakeword.model import Model

log = logging.getLogger("wake")


class Wake:
    def __init__(self, cfg):
        def load():
            return Model(wakeword_models=[cfg["model"]], inference_framework="onnx")
        try:
            self.model = load()
        except Exception as e:          # a fresh install has the package but not its model files
            log.warning("wake model missing (%s); downloading it once", e)
            from openwakeword.utils import download_models
            download_models([f"{cfg['model']}_v0.1"])
            self.model = load()

    def score(self, pcm):
        return max(self.model.predict(pcm).values())

    def reset(self):
        self.model.reset()


def create(cfg):
    return Wake(cfg)
