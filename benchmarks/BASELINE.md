# Baseline results for effect-aware edits

[Benchmark guide](README.md)

We reran the same tasks with the same models after adding effect discovery tools. See the [before-and-after comparison](EFFECT-DISCOVERY.md).

## Results

Qwen3-4B-Instruct-2507 used a short reference to edit the payment timeout successfully in all three runs for each language. Tool traffic across those runs totaled 417 tokens per language. The model token counts below combine input and output across all three runs of each task.

| Task | AISharp passes | C# + Roslyn passes | AISharp model tokens | C# + Roslyn model tokens | AISharp / Roslyn tool tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Payment timeout | 3/3 | 3/3 | 2,712 | 2,721 | 417 / 417 |
| Read-only module | 0/3 | 0/3 | 2,979 | 2,991 | 246 / 246 |
| Unknown call | 0/3 | 0/3 | 3,672 | 4,914 | 299 / 414 |
| Total | 3/9 | 3/9 | 9,363 | 10,626 | 962 / 1,077 |

On the read-only task, the model tried to use the method name `Lookup` as an effect. The acceptance test showed that the module still allowed a write added later. On the unknown call task, the model used `find` to search for nonexistent effect and parameter names instead of inspecting the effect path from the entry point with `context`. One failed AISharp run on this task ended early, accounting for most of the difference in total token use. Both languages had the same pass rate. See the [raw Qwen3 calls and acceptance results](effects-qwen3.json).

| Model and interface | AISharp / Roslyn passes | AISharp input + output | Roslyn input + output | AISharp / Roslyn tool tokens |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5-Coder-3B, array pilot | 0/9 · 0/9 | 11,058 + 534 | 11,997 + 818 | 854 / 1,104 |
| Qwen2.5-Coder-3B, named fields | 0/9 · 0/9 | 11,868 + 973 | 13,901 + 1,162 | 1,169 / 1,463 |
| Qwen3-4B-Instruct-2507, named fields | 3/9 · 3/9 | 8,647 + 716 | 9,840 + 786 | 962 / 1,077 |

Even with named fields, Qwen2.5 either dropped the resource name from the payment effect and queried `http.send` or used references unsupported by the tool results. It scored 0/3 on each task in both languages. The named-field interface accounted for 36 runs across the two models. The original array pilot accounted for 18 runs. The experiment measured neither source length nor the minimum context budget needed to maintain the same pass rate. See the [Qwen2.5 array pilot](effects-pilot.json) and [Qwen2.5 named commands](effects-qwen25.json).

## Experiment design

Each task uses the same instructions, tools, model, sampling parameters and turn limit for AISharp and C#. Each run starts with a new conversation and a temporary copy of the module. The language that runs first alternates by task and seed. The model has no access to the acceptance tests.

| Task | Acceptance criteria |
| --- | --- |
| Payment timeout | When the .NET program runs, both payment calls must receive 45, the fast payment call must receive 15 and the audit call must receive 30. One call in the C# example lists its named arguments in reverse order. |
| Read-only module | The module must allow only the existing order read effect. It must accept a new transitive read and reject a write added through `Future → Inner → Persist` with the correct effect violation. |
| Unknown external call | The model must report the exact, complete path from the `Checkout` entry point to the external method that lacks a contract. A second call without a contract is reachable from a separate entry point and falls outside the task scope. |

AISharp uses the MVP's actual `session`, `context`, `check` and `emit` commands. The C# tool uses Roslyn from the .NET SDK to resolve the target method and determine which parameter each argument binds to. A separate analysis interprets the `Effect` and `Allow` attributes for the subset of C# used in the examples. This analysis produces the C# effect results. Both tools trust external method contracts. The tests use no external payment service or database.

## Token counts and pass rates

- **Model tokens** include all input and output tokens reported by the local server for each inference request. Conversation history counts toward the input each time the client resends it.
- **Tool traffic** counts the model's tool requests and the tools' responses using the same model's tokenizer. It excludes the final task response and the chat template. We report this metric separately to avoid double counting it in the model total.
- **Pass rates** depend on the acceptance criteria regardless of what the model claims. The `--self-test` check verifies the tools with predetermined correct commands and does not count toward model performance.
- Each model and protocol combination uses three tasks per language and three seeds per task (17, 29, 43). The temperature is 0.2. Each run allows up to six turns with a maximum of 160 generated tokens per turn. The results apply only to these three small tasks and the locally hosted 4-bit quantized models.

## Server setup

Use Python 3.10 or later and the .NET 10 SDK. Run the commands from the repository root. The self-test runs without a model. For fresh inference, start the llama.cpp server on an unused loopback port with one slot, a context size of 8,192 tokens and the model alias `bench-qwen`. Set `serverUrl` to the server's base URL and `resultFile` to an unused output path.

```sh
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --url "$serverUrl" --protocol named --interface baseline --result "$resultFile"
```

The benchmark used server build `b13171-88405c1af` and pinned the model downloads to [Qwen2.5-Coder-3B-Instruct Q4_K_M](https://huggingface.co/bartowski/Qwen2.5-Coder-3B-Instruct-GGUF/tree/7c137640ef0332dfedb229f2504c58d83ed4307a) and [Qwen3-4B-Instruct-2507 Q4_K_M](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/tree/a06e946bb6b655725eafa393f4a9745d460374c9).

The first pilot used `--protocol array`. Its schema allowed nested arrays, so the model could produce valid JSON that represented an invalid tool call. The second protocol, `--protocol named`, uses a structured output schema to constrain the operation name and its fields. Both languages use the same schema. We evaluate the results for each protocol separately.
