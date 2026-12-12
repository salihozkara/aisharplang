"""Time complete CLI checks on a linear call graph using fresh processes."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

from agent_bench import AI


def check(dll, path, size):
    start = time.perf_counter()
    result = subprocess.run(["dotnet", dll, "check", path], capture_output=True, check=True, timeout=120)
    elapsed = (time.perf_counter() - start) * 1000
    if json.loads(result.stdout)["functions"] != size:
        raise ValueError("incomplete check")
    return round(elapsed, 2)


def measure(previous):
    versions = {"after": AI}
    if previous:
        versions["before"] = previous
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "chain.ais"
        for size in (1000, 10000):
            path.write_text("M Chain\nallow db.read:Orders\n"
                            + "".join(f"F F{i} bool = (F{i+1})\n" for i in range(size - 1))
                            + f"X F{size-1} bool ! db.read:Orders\n", encoding="utf-8")
            times = {key: [] for key in versions}
            for repetition in range(3):
                for key in (reversed(versions) if repetition % 2 else versions):
                    times[key].append(check(versions[key], path, size))
            rows.append({"methods_including_import": size, "milliseconds": times,
                         "median_ms": {key: statistics.median(values) for key, values in times.items()}})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", type=Path, help="path to a pre-index Release CLI assembly")
    print(json.dumps(measure(parser.parse_args().before), indent=2))
