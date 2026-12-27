"""Run once from the repository root before serving hybrid searches."""
import hashlib
import sys
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.search import CACHE, get_settings, index

FILES = {
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
    "onnx/model_quantized.onnx": "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
}

if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True)
    for key, checksum in FILES.items():
        path = CACHE / Path(key).name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == checksum:
            continue
        with urlopen("https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/main/" + key, timeout=90) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f"Checksum mismatch for {key}")
        path.write_bytes(data)
    ids, matrix = index(get_settings().dataset_dir)
    print(f"Indexed {len(ids)} dishes with {len(matrix)} distinct embeddings.")

