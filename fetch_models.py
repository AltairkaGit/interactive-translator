"""Fetch the exact weight and tokenizer files used for the local demonstration."""
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent / ".runtime/models"
MARIAN = "Sams200/opus-mt-ru-en/resolve/f636008a89a03d0805345ced4d2ae7bf319eb2f9"
QWEN = "Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main"
MARIAN_FILES = {
    "config.json": "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af",
    "shared_vocabulary.json": "bf1812383ed402163a2ed1b553e175e7db96a54ed68b6c15566018fdf945ed99",
    "source.spm": "745998e51ba5b058e38b7ac7765c25c43ed5c1c39cc92b27163b9b2e323c9d7c",
    "target.spm": "16bebef1389a0b8ab452772c4e35b9e605e5713f8ac7baa71ca701394eaa086d",
    "model.bin": "e5e19805236fa088a3635246b62c8fef00c44131078970d457793c2d2b035f67",
}
QWEN_HASH = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def fetch(repo, name, destination, expected):
    if destination.is_file() and digest(destination) == expected:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    print("Загрузка", name, flush=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        with urlopen(f"https://huggingface.co/{repo}/{name}", timeout=120) as response, temp.open("wb") as out:
            copyfileobj(response, out, length=1024 * 1024)
        if digest(temp) != expected:
            raise IOError(f"Содержимое {name} отличается от проверенной версии.")
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    for name, expected in MARIAN_FILES.items():
        fetch(MARIAN, name, ROOT / "marian" / name, expected)
    fetch(QWEN, "qwen2.5-1.5b-instruct-q4_k_m.gguf", ROOT / "qwen-q4.gguf", QWEN_HASH)
