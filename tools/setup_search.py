"""Install optional local search from the project root: python -m tools.setup_search"""

import hashlib
import shutil
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / ".private" / "minilm"
BASE = (
    "https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/"
    "resolve/e8f8c211226b894fcb81acc59f3b34ba3efd5f42/"
)
FILES = {
    "tokenizer.json": "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    "onnx/model_quint8_avx2.onnx": "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install():
    ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        for name, expected in FILES.items():
            path = ROOT / Path(name).name
            if path.exists() and digest(path) == expected:
                continue
            print("Downloading", name, flush=True)
            tmp = Path(folder) / path.name
            with (
                urllib.request.urlopen(BASE + name, timeout=90) as src,
                tmp.open("wb") as out,
            ):
                shutil.copyfileobj(src, out)
            if digest(tmp) != expected:
                raise ValueError(f"Checksum mismatch: {name}")
            tmp.replace(path)
    print("MiniLM ready")


if __name__ == "__main__":
    install()
