"""Optional local embedders behind the `Embedder` interface (memory-agent plan step 2).

Reviewer guide:
- This is the engine's only module allowed to name third-party packages, and it imports them
  lazily, inside the constructors. `import anamnesis` never imports them
  (tests/test_engine_core.py checks both rules).
- Install with the optional extras: `pip install anamnesis[semantic]` (WordLlama + NumPy) or
  `anamnesis[semantic-onnx]` (fastembed + NumPy). Without them, `load_embedder` raises
  `EmbedderUnavailable` with the install line; lexical search keeps working.
- WordLlama is the default because its weights ship inside its wheel: it works offline and where
  Hugging Face is blocked. fastembed downloads its ONNX model on first use, so it needs a machine
  that can reach Hugging Face.
- `model_id` names the model and the package version, so vectors from another version are a
  different index, never mixed (R-MEM-6).
"""
from __future__ import annotations

import importlib
from pathlib import Path
from typing import Callable, Dict, List, Sequence

DEFAULT_LOCAL = "wordllama"


class EmbedderUnavailable(RuntimeError):
    """The optional package for this embedder isn't installed (or its model can't be loaded)."""


def _require(module: str, extra: str):
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise EmbedderUnavailable(
            f"{module} is not installed; install the optional extra: pip install 'anamnesis[{extra}]'"
        ) from exc


class WordLlamaEmbedder:
    """WordLlama `l2_supercat` (256 dimensions), loaded from the weights bundled in its wheel."""

    def __init__(self) -> None:
        wordllama = _require("wordllama", "semantic")
        pkg = Path(wordllama.__file__).parent
        # WordLlama 0.4 looks for its tokenizer under tokenizer/ but the wheel ships tokenizers/;
        # cache_dir=<package dir> with disable_download=True makes it load fully offline.
        self._wl = wordllama.WordLlama.load(cache_dir=pkg, disable_download=True)
        version = getattr(wordllama, "__version__", "unknown")
        self.model_id = f"wordllama:l2_supercat-256@{version}"
        self.dim = 256

    def embed(self, texts: Sequence[str]) -> List[List[float]]:
        if not texts:
            return []
        return self._wl.embed(list(texts), norm=True).tolist()


class FastEmbedEmbedder:
    """An ONNX sentence model through fastembed (default bge-small-en-v1.5, 384 dimensions)."""

    def __init__(self, model: str = "BAAI/bge-small-en-v1.5") -> None:
        fastembed = _require("fastembed", "semantic-onnx")
        try:
            self._model = fastembed.TextEmbedding(model_name=model)
        except Exception as exc:  # the model download is refused or fails: say so, don't crash
            raise EmbedderUnavailable(f"fastembed could not load {model}: {exc}") from exc
        version = getattr(fastembed, "__version__", "unknown")
        self.model_id = f"fastembed:{model}@{version}"
        probe = list(self._model.embed(["dimension probe"]))[0]
        self.dim = len(probe)

    def embed(self, texts: Sequence[str]) -> List[List[float]]:
        out = []
        for vec in self._model.embed(list(texts)):
            vals = [float(v) for v in vec]
            norm = sum(v * v for v in vals) ** 0.5 or 1.0
            out.append([v / norm for v in vals])
        return out


LOCAL_EMBEDDERS: Dict[str, Callable[[], object]] = {
    "wordllama": WordLlamaEmbedder,
    "fastembed": FastEmbedEmbedder,
}


def load_embedder(name: str = DEFAULT_LOCAL):
    """Return a local embedder by name, or raise `EmbedderUnavailable` (unknown name or not installed)."""
    try:
        factory = LOCAL_EMBEDDERS[name]
    except KeyError:
        raise EmbedderUnavailable(
            f"unknown embedder {name!r}; choose one of {', '.join(sorted(LOCAL_EMBEDDERS))}"
        ) from None
    return factory()
