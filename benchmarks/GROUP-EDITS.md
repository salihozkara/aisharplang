# Task success and token use with group references

[Benchmark guide](README.md)

**AISharp went from 28/36 to 36/36 passes while using 56.2% fewer model tokens.** C# + Roslyn also reached 36/36 with the same tools. With group references, AISharp used 1.1% fewer tokens than C# + Roslyn. Tool design accounted for most of the improvement in this experiment.

| Metric | AISharp before → after | C# + Roslyn before → after |
|---|---:|---:|
| Passed the independent acceptance test | 28/36 → 36/36 | 27/36 → 36/36 |
| Chose the correct target on the first query | 15/36 → 33/36 | 18/36 → 36/36 |
| Passed and finished correctly | 22/36 → 36/36 | 23/36 → 36/36 |
| Total model tokens | 54,346 → 23,820 | 50,745 → 24,086 |
| Tokens per pass, including failed attempts | 1,941 → 662 | 1,879 → 669 |
| Mean peak input tokens | 438.0 → 270.8 | 427.2 → 273.7 |
| Model turns | 138 → 96 | 131 → 96 |

Each row below covers three tasks and three seeds per language.

| Suite | Model | AISharp passes | AISharp tokens | Roslyn passes | Roslyn tokens |
|---|---|---:|---:|---:|---:|
| Original | 3B | 6/9 → 9/9 | 12,900 → 5,739 | 6/9 → 9/9 | 12,936 → 5,775 |
| Original | 4B | 9/9 → 9/9 | 11,971 → 5,520 | 9/9 → 9/9 | 11,067 → 5,544 |
| Holdout | 3B | 6/9 → 9/9 | 16,050 → 6,369 | 6/9 → 9/9 | 13,347 → 6,392 |
| Holdout | 4B | 7/9 → 9/9 | 13,425 → 6,192 | 6/9 → 9/9 | 13,395 → 6,375 |

The clearest improvement came on the payment timeout task. The 3B model failed all three AISharp runs with individual references and passed all three with group references. Total token use for that task fell from 7,615 to 2,478. On the holdout queue task, the 3B model also went from 0/3 to 3/3.

On all three runs of the original AISharp permissions task, the 3B model inspected `Load`, a method called by `Lookup`, instead of inspecting `Lookup` itself. The resulting policy passed because the two methods have the same set of effects. On the holdout task, which required two distinct reads, the model started with `Quote` on all three runs.

**Limitations.** Six small tasks with repeated seeds provide too little evidence to estimate a general success rate. AISharp's mean peak input fell by 38.2% compared with its earlier interface. The gap relative to Roslyn using the same interface was about 1%. This experiment does not establish that AISharp source is 50% shorter than C#, that AISharp requires 70% less context or that its success rate is twice as high. We measured [source tokens](tokens.py) separately. The Roslyn adapter covers only the call patterns in these fixtures. Both implementations trust the effect labels declared by external methods.

## How bulk edits scale

The [scale experiment](group_scale.py) gave identical results for both engines. The earlier interface used a filter for the current value. For the new interface, we included the cost of showing the model the available current values. Each run compared the entire file byte for byte against the expected result, including the target calls, a call with a different value and a call to a different resource.

| Calls changed | Before | After | Change in tool tokens |
|---:|---:|---:|---:|
| 1 | 73 | 89 | 21.9% increase |
| 8 | 248 | 131 | 47.2% decrease |
| 32 | 848 | 131 | 84.6% decrease |
| 128 | 3,248 | 131 | 96.0% decrease |

This separate experiment ran without a model. We used `o200k_base` to count only two tool requests and two replies. Beyond eight calls, the preview stayed the same size for calls sharing a value. More distinct values or ambiguous calls could increase message size. The model totals above exclude these measurements.

## What changed

With the earlier `grounded` interface, the agent could omit the value filter and had to select individual call references. In the `grouped` interface, `find_argument` resolves argument bindings to parameters and groups calls that use the same argument expression. For `apply`, the agent selects a group, supplies the current value it saw in the source and specifies a new expression. A single operation updates multiple calls while preserving other values for the same effect.

The first request includes a catalog of methods and effects in the instructions. Each turn draws the available operations from the session. After inspecting a method, the agent can select permissions or a single complete call path. Any observed path is a valid response under the schema. A separate acceptance test checks whether the path satisfies the task. When setting permissions, the tool rejects ambiguous effects and labels outside the inspected method's effect set. Both languages use the same protocol.

## Experimental design

- We used the three original maintenance tasks to develop the interface. We prepared three holdout variants independently and kept their prompts and source files unseen until the interface was fixed. They exercise the same three operations on different examples.
- For the original tasks, we retained the 36 runs from the [previous experiment](EFFECT-DISCOVERY.md) that used the named protocol and repeated those 36 runs with the new interface. We ran another 72 trials across both interfaces on the holdout tasks. Each trial started with a temporary copy of the fixture and an empty conversation.
- We kept the same [model files and server build](BASELINE.md#server-setup), an 8,192-token context window, temperature 0.2, seeds 17, 29 and 43, a six-turn limit, up to 160 output tokens per turn and alternating language order. Both sides used JSON Schema to constrain generation. The schema contained no task answers.
- Total model tokens sum the input and output that the server reported across all turns, including repeated history and the new initial catalog. The server uses the schema to constrain generation, so we do not count its JSON text separately as input. Peak input is the largest input token count in a trial. Averaging these peaks does not measure the minimum context window needed to maintain the same success rate.
- The primary measure uses the same independent acceptance test as the previous experiment. For edits, it checks both the file and its behavior. The stricter completion measure also requires the agent to return only `done` after an edit or to submit the requested witness path with `done` for a tracing task. The first-target measure checks whether the first tool call went directly to the correct effect and parameter or to the requested method.

| Task | Original | Holdout |
|---|---|---|
| Argument edit | Raise two payment timeouts from 30 to 45. Leave the fast call and the other resource unchanged. | Raise three `batchSize` arguments on the same queue from 8 to 24. One call has two parameters set to 8. Preserve the other queue and the different batch size. |
| Permissions | Grant `Lookup` a single read permission. | Grant `Quote` the two read permissions required by its two helper methods. |
| Call path | `Checkout → Evaluate → Probe` | `Export → Mix → Decode → Render` |

For argument edits, the harness runs the generated .NET module with a host that logs calls. The permissions check must accept the new read path and reject an indirect write introduced later, reporting the correct call path. Tracing tasks must leave the file unchanged. See the acceptance checks for the [original tasks](agent_bench.py) and the [holdout variants](holdout.py).

## Reproduce the experiment

Run from the repository root. The final command requires `tiktoken`. For each model, follow the [server setup](BASELINE.md#server-setup) and start the server on a separate unused loopback port. Set `serverUrl` to its base URL. Give `tasksFile`, `beforeFile` and `afterFile` distinct, unused output paths for each model.

```sh
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --suite holdout --self-test
python benchmarks/agent_bench.py --url "$serverUrl" --protocol named --interface grouped --result "$tasksFile"
python benchmarks/agent_bench.py --url "$serverUrl" --protocol named --suite holdout --interface grounded --result "$beforeFile"
python benchmarks/agent_bench.py --url "$serverUrl" --protocol named --suite holdout --interface grouped --result "$afterFile"
python -X utf8 benchmarks/compare_discovery.py --stage grouped
python benchmarks/group_scale.py
```

The comparison script reads the saved runs linked below from this directory. It checks model settings, run pairings, SHA-256 hashes of the source fixtures and per-turn token totals. The newer records also include a SHA-256 hash of the task prompt. The original `grounded` records predate that field.

| Suite | Model | Before | After |
|---|---|---|---|
| Original | 3B | [Runs](grounded-qwen25.json) | [Runs](grouped-qwen25.json) |
| Original | 4B | [Runs](grounded-qwen3.json) | [Runs](grouped-qwen3.json) |
| Holdout | 3B | [Runs](holdout-grounded-qwen25.json) | [Runs](holdout-grouped-qwen25.json) |
| Holdout | 4B | [Runs](holdout-grounded-qwen3.json) | [Runs](holdout-grouped-qwen3.json) |
