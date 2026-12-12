# Effect editing benchmarks

How much information does an agent need to change two calls without touching their neighbors? These experiments vary the tools available to the agent and the amount of unrelated code around the target.

AISharp and C# get the same tools within each comparison. Both trust the effect contracts declared by external methods. The [Roslyn adapter](roslyn/) uses compiler bindings and custom effect analysis for the narrow set of C# constructs in these fixtures. The results say little about general C# development.

## What changed

The [original tasks](tasks/) and [holdout variants](holdout/) cover argument edits, module permissions and tracing a call to an external method with no contract. The [baseline](BASELINE.md) and [discovery experiments](EFFECT-DISCOVERY.md) document how the instructions, available operations and response schemas evolved together.

With [group references](GROUP-EDITS.md), an agent can select matching calls by value and edit them together. Each row covers six tasks, two models (3B and 4B) and three seeds per model. Token totals include failed attempts.

| Interface | AISharp passes | AISharp model tokens | C# + Roslyn passes | C# + Roslyn model tokens |
| --- | --- | --- | --- | --- |
| Individual references | 28/36 | 54,346 | 27/36 | 50,745 |
| Group references | 36/36 | 23,820 | 36/36 | 24,086 |

## Where the scale results come from

The [scale experiment](SCALE.md) repeats one edit at 1,000 and 10,000 local methods. Starting at `Checkout`, change only reachable payment timeouts from 30 to 45. The relevant branch stays the same size. Each run must produce the exact expected file and finish with `done`.

* **Source tokens** measure the entire file. With varied timeouts at 10,000 methods, the [recorded counts](scale-tools.json) are 139,130 for AISharp and 169,151 for C#.
* **Tool response tokens** measure one compact JSON reply. In that same example, a module search returns 18,072 tokens and a search from `Checkout` returns 65 in either language. The queries select different sets of calls. Both source and reply counts use `o200k_base`.
* **Model tokens** sum server-reported input and output across turns, including repeated history. Both sides passed 12/12 runs. AISharp used 13,446 tokens and C# used 14,922. Adding tool traffic to these totals would count replies again when they appear in later prompts.

Pair the final runs by model, method count and seed. **Nine of 12 pairs have identical model responses and tool replies.** In the three 3B pairs at 1,000 methods, the C# runs include an extra `method_effects` call. Those pairs account for 1,449 of the 1,476 tokens separating the totals (98.2%).

The earlier 3B pilot passed 0/12 runs. A server error stopped the 4B pilot after four records. The final runs exclude both pilots and use revised instructions, a revised catalog and a revised schema. The task was visible during development. Repeated seeds give little evidence about performance on new tasks.

## Reproduce the measurements

Run from the repository root with Python 3.10 or newer. These checks read the saved runs without starting a model.

```sh
python -X utf8 benchmarks/compare_discovery.py
python -X utf8 benchmarks/compare_discovery.py --stage grouped
python benchmarks/slice_scale.py --agents
```

To regenerate the scale fixtures, use the .NET 10 SDK and install `tiktoken` in your Python environment. The group benchmark counts both requests and replies across a search and an edit. The slice benchmark reports each search reply separately.

```sh
dotnet build AISharp.slnx -c Release
dotnet build benchmarks/roslyn/RoslynBench.csproj -c Release
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --suite holdout --self-test
python benchmarks/group_scale.py
python benchmarks/slice_scale.py
```

For fresh inference, follow the [server setup](BASELINE.md#server-setup). Set `serverUrl` to the server base URL and `newFile` to a fresh output path for each model.

```sh
python benchmarks/agent_bench.py --suite scale --interface scoped --protocol named --url "$serverUrl" --result "$newFile"
```
