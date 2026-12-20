import subprocess
from types import SimpleNamespace

from era_agent.retrieval import embeddings


def smi(monkeypatch, out=None, error=None):
    def run(*_, **__):
        if error:
            raise error
        return SimpleNamespace(stdout=out)

    monkeypatch.setattr(embeddings.subprocess, "run", run)


def test_explicit_device_wins(monkeypatch):
    smi(monkeypatch, error=AssertionError("not called"))
    assert embeddings.pick_device("cpu") == "cpu"
    assert embeddings.pick_device("cuda") == "cuda"


def test_gpu_only_when_free(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    smi(monkeypatch, "0, 45000\n")
    assert embeddings.pick_device(None) == "cuda:0"
    smi(monkeypatch, "0, 660\n")
    assert embeddings.pick_device(None) == "cpu"


def test_the_gpu_with_room_is_picked_when_the_model_server_fills_the_others(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    smi(monkeypatch, "0, 11\n1, 11\n2, 16000\n")
    assert embeddings.pick_device(None) == "cuda:2"


def test_visible_devices_renumber_the_gpus(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "1,2")
    smi(monkeypatch, "0, 16000\n1, 11\n2, 9000\n")
    assert embeddings.pick_device(None) == "cuda:1"


def test_no_gpu_tool_means_cpu(monkeypatch):
    smi(monkeypatch, error=FileNotFoundError())
    assert embeddings.pick_device(None) == "cpu"
    smi(monkeypatch, error=subprocess.TimeoutExpired("nvidia-smi", 10))
    assert embeddings.pick_device(None) == "cpu"


def test_threshold_from_config(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    smi(monkeypatch, "0, 8000\n")
    assert embeddings.pick_device(None, 6144) == "cuda:0"
    assert embeddings.pick_device(None, 10000) == "cpu"
