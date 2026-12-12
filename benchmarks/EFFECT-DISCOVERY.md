# Effect discovery and task success

[Benchmark guide](README.md)

## Results

With named commands, both models improved from 0/3 to 3/3 in both languages on two tasks they had previously failed, **module policy** and **unknown call**. Qwen3 passed all three tasks in both languages. Qwen2.5 still scored 0/3 on the payment edit. With the array protocol, Qwen2.5 passed the module policy task but failed to complete the unknown call task.

Arrows show the change from the baseline to the final interface. Model token counts include input and output across all three seeds.

| Model and protocol | Task | AISharp passes | Roslyn passes | AISharp model tokens | Roslyn model tokens |
|---|---|---:|---:|---:|---:|
| Qwen3, named | Payment timeout | 3/3 → 3/3 | 3/3 → 3/3 | 2,712 → 5,970 | 2,721 → 5,199 |
| | Module policy | 0/3 → 3/3 | 0/3 → 3/3 | 2,979 → 4,152 | 2,991 → 4,035 |
| | Unknown call | 0/3 → 3/3 | 0/3 → 3/3 | 3,672 → 1,849 | 4,914 → 1,833 |
| Qwen2.5, named | Payment timeout | 0/3 → 0/3 | 0/3 → 0/3 | 3,634 → 7,615 | 5,338 → 7,573 |
| | Module policy | 0/3 → 3/3 | 0/3 → 3/3 | 5,043 → 3,377 | 5,124 → 3,449 |
| | Unknown call | 0/3 → 3/3 | 0/3 → 3/3 | 4,164 → 1,908 | 4,601 → 1,914 |
| Qwen2.5, array | Payment timeout | 0/3 → 0/3 | 0/3 → 0/3 | 5,764 → 7,365 | 6,771 → 7,383 |
| | Module policy | 0/3 → 3/3 | 0/3 → 3/3 | 5,179 → 4,242 | 5,388 → 4,254 |
| | Unknown call | 0/3 → 0/3 | 0/3 → 0/3 | 649 → 2,392 | 656 → 2,805 |

| Totals across nine runs | Language | Passes | Model tokens | Tool traffic |
|---|---|---:|---:|---:|
| Qwen3, named | AISharp | 3/9 → 9/9 | 9,363 → 11,971 | 962 → 1,002 |
| | C# + Roslyn | 3/9 → 9/9 | 10,626 → 11,067 | 1,077 → 927 |
| Qwen2.5, named | AISharp | 0/9 → 6/9 | 12,841 → 12,900 | 1,169 → 1,143 |
| | C# + Roslyn | 0/9 → 6/9 | 15,063 → 12,936 | 1,463 → 1,139 |
| Qwen2.5, array | AISharp | 0/9 → 3/9 | 11,592 → 13,999 | 854 → 926 |
| | C# + Roslyn | 0/9 → 3/9 | 12,815 → 14,442 | 1,104 → 984 |

For Qwen3 on AISharp, dividing model tokens across all attempts by the number of successful runs gives a cost per success that fell from **3,121 to 1,330 tokens** (57.4%). Total model tokens across the nine runs rose by 27.9%. Qwen3 already passed the payment task at baseline. In some runs with the new interface, it read the catalog and method details before using the effect name supplied in the prompt. Token use on that task rose by 120%. On the unknown call task, Qwen3 could read the call path directly, cutting token use by 49.6%. With the final interface, Qwen3 achieved the same 9/9 score on C# + Roslyn with 904 fewer model tokens overall.

In one failed payment edit with the named protocol, Qwen2.5 omitted the current-value filter and also changed a 15-second timeout to 45 seconds. The acceptance test caught the error. Both languages showed gains in effect and path discovery.

## Method

Each new run was paired with a baseline run for the same language, task and seed. All runs used the same model files and llama.cpp version, an 8,192-token context window, a temperature of 0.2 and a limit of six turns with up to 160 output tokens per turn. The task prompts, sample modules and acceptance criteria stayed the same. Each attempt started with a fresh copy of the module and an empty conversation. The model received no catalog or task answer in advance.

The experiment varied the tools, the agent instructions and the tool schema shown to the model. AISharp and Roslyn exposed the same operations. The tools generated catalog entries and paths from the actual call graph of the module under test. To apply a policy, the model selected a list of effects. Separate acceptance tests checked that the policy still allowed the required order reads and blocked an indirect write attempt introduced later.

After the baseline, we evaluated three successive interfaces, each over 54 runs. Intermediate results on the same tasks informed subsequent design decisions. These measurements therefore describe development performance on these three maintenance tasks.

| Interface | Change | Qwen2.5 array | Qwen2.5 named | Qwen3 named |
|---|---|---|---|---|
| Baseline | Original tools and instructions | [Results](effects-pilot.json) | [Results](effects-qwen25.json) | [Results](effects-qwen3.json) |
| Effect discovery | Method effects and witness paths, plus a module policy defined by a list of effect labels | [Results](discovery-pilot.json) | [Results](discovery-qwen25.json) | [Results](discovery-qwen3.json) |
| Value filter | Argument search by current expression and revised tool instructions | [Results](filtered-pilot.json) | [Results](filtered-qwen25.json) | [Results](filtered-qwen3.json) |
| Final | Edit tool availability based on valid references in the current session and revised instructions | [Results](grounded-pilot.json) | [Results](grounded-qwen25.json) | [Results](grounded-qwen3.json) |

In the final interface, the named protocol adds `set` to the tool schema once a search returns its first match. The schema lists valid references as selectable values. The array protocol checks the same prerequisite when processing the command. Both protocols draw these references exclusively from earlier tool responses in the session. A write clears the references. Because the experiment measured the changes together, it cannot isolate the contribution of each change.

## Reproduce the experiment

Run from the repository root. See the [baseline server setup](BASELINE.md#server-setup) for the server settings and model versions. Set `serverUrl` to the server's base URL and `resultFile` to a new output path for each model and protocol. For the array protocol, replace `--protocol named` with `--protocol array`.

```sh
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --url "$serverUrl" --protocol named --interface grounded --result "$resultFile"
python -X utf8 benchmarks/compare_discovery.py
```

The comparison command reads the archived result files and reports input tokens, output tokens, total model tokens and tool traffic for each task. The model total sums reported input and output tokens across all turns. Tool traffic measures the volume of tool requests and responses in tokens using the tokenizer. The two metrics are reported separately and should never be added together. The comparison script checks model settings, complete run pairs, source fingerprints and input/output totals. Use `--stage discovery` or `--stage filtered` to compare an intermediate interface with the baseline.
