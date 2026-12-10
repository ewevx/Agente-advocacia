"""Download the pinned model files and check their SHA-256.

Run from the repository root:  .venv\\Scripts\\python -m agent.rag.download_model
"""

import hashlib

import httpx

from agent.rag import model


def _sha256(path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    model.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected) in model.FILES.items():
        target = model.MODEL_DIR / name
        if target.is_file() and _sha256(target) == expected:
            print(f"{name}: already there")
            continue
        url = f"https://huggingface.co/{model.REPO}/resolve/{model.REVISION}/{remote}"
        partial = target.with_name(name + ".part")
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
            response.raise_for_status()
            with partial.open("wb") as handle:
                for block in response.iter_bytes(1 << 20):
                    handle.write(block)
        if _sha256(partial) != expected:
            partial.unlink()
            raise SystemExit(f"{name}: checksum mismatch, file discarded")
        partial.replace(target)
        print(f"{name}: downloaded ({target.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
