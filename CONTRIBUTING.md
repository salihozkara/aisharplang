# Contributing to AISharp

The most useful contributions include a small module that shows why a change matters. Start with a bug report for incorrect behavior, or open an issue to discuss a change to the grammar, effect model or session protocol.

If you built a tool, fork or experiment with AISharp, you can [share your project](https://github.com/salihozkara/aisharplang/issues/new?template=share-your-project.yml) in the original repository. A short public description is enough. Sharing is entirely voluntary.

## Development

Use a stable .NET 10 SDK and Python 3.10 or newer. Run the following from the repository root. The checks run locally without model weights or credentials.

```sh
dotnet build AISharp.slnx -c Release
dotnet run --project src/AISharp -c Release --no-build -- demo
python -m unittest discover -s tests -p "test_*.py" -v
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --suite holdout --self-test
```

The package smoke test installs the newly built tool from a temporary feed into a temporary directory. It leaves global tools alone. See the [benchmark guide](benchmarks/README.md) for optional tokenizer and model experiments.

## Pull requests

- Explain the behavior you changed and include a focused regression test. If a write can fail, also check that the original file survives.
- For changes to effect discovery, cover both a permitted path and a blocked or unknown path. Keep the examples and [CLI guide](docs/CLI.md) in sync.
- Keep existing measurements intact. Write new benchmark results to fresh files, identify the inputs and report failures alongside successes.
- Use synthetic data. Leave build outputs, model weights, personal paths and credentials out of submissions.

Contributions are covered by the [Apache License 2.0](LICENSE).
