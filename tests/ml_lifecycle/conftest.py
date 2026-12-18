from pathlib import Path
from shutil import copytree

import pytest

FIXTURES = Path(__file__).parent / "training/fixtures"


@pytest.fixture
def bundle_dir(tmp_path):
    version = "bundle-2025-10-20-a"
    return copytree(FIXTURES / version, tmp_path / version)


@pytest.fixture
def tiny_text(bundle_dir):
    import torch
    from transformers import (
        DistilBertConfig,
        DistilBertForSequenceClassification,
        DistilBertTokenizerFast,
    )

    folder = bundle_dir / "text"
    folder.mkdir()
    vocab = folder / "vocab.txt"
    vocab.write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\na\npark\n")
    tokenizer = DistilBertTokenizerFast(vocab_file=str(vocab))
    tokenizer.save_pretrained(folder / "tokenizer")
    config = DistilBertConfig(
        vocab_size=7, n_layers=1, n_heads=2, dim=16, hidden_dim=32, num_labels=4
    )
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(42)
        DistilBertForSequenceClassification(config).save_pretrained(folder)
    return bundle_dir
