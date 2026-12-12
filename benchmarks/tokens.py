"""Count whole authored modules on both sides, including policies on the AISharp side."""
from pathlib import Path
import tiktoken

root = Path(__file__).resolve().parents[1]
pairs = {
    "Refunds": (root / "samples/Refunds/Refunds.ais", root / "benchmarks/Refunds.cs"),
    "Pricing": (root / "benchmarks/Pricing.ais", root / "benchmarks/Pricing.cs"),
}
for encoding in ("cl100k_base", "o200k_base"):
    codec = tiktoken.get_encoding(encoding)
    for name, files in pairs.items():
        ai, cs = [len(codec.encode(path.read_text(encoding="utf-8"))) for path in files]
        print(f"{encoding:12} {name:7} AISharp={ai:3} C#={cs:3} savings={1 - ai / cs:.1%}")
