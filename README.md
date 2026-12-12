# AISharp

[![Linux and Windows checks](https://github.com/salihozkara/aisharplang/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/salihozkara/aisharplang/actions/workflows/ci.yml) · [Türkçe](README.tr.md) · [CLI guide](docs/CLI.md) · [Benchmarks](benchmarks/README.md) · [Apache 2.0](LICENSE)

**AISharp is an experimental .NET language for effect-aware code editing.** It compiles a compact, typed module to C# and lets a coding agent query the call graph before it edits an argument.

Suppose a refund takes too long. You want to change a payment timeout from 30 to 45 seconds while leaving other clients alone. AISharp can trace the payment call, find its `timeout` argument and check the replacement against the module's types and effect policy.

## Try it in one command

From the repository root with the [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0) installed, run the in-memory demo. No model, API key or database is required.

```sh
dotnet run --project src/AISharp -- demo
```

```text
AISharp / Refunds
  Refund -> ReadOrder  [db.read:Orders]
  Refund -> Submit -> PostRefund  [http.send:Payments]
Preview  timeout 30 -> 45 at 1 call site
Rejected timeout 30 -> true  (line 7 (Submit): expected int, got bool)
In-memory demo complete. No files changed.
```

## What the language looks like

The [Refunds module](samples/Refunds/Refunds.ais) declares two external operations and three local functions.

```text
M Refunds
allow db.read:Orders http.send:Payments
R Order int Id bool Paid
X ReadOrder Order int id ! db.read:Orders
X PostRefund bool int id int timeout ! http.send:Payments
F Eligible bool Order order ! pure = (.Paid order)
F Submit bool int id = (PostRefund id 30)
F Refund bool int id = (if (Eligible (ReadOrder id)) (Submit id) false)
```

| Form | Meaning |
| --- | --- |
| `M` / `R` | Declare a module or a record. |
| `X` | Declare an external method implemented by the C# host. |
| `F` | Define a local function using a prefix expression. |
| `!` | Declare effects on an import or constrain effects on a function. |
| `allow` | Limit effects for every local function, including future additions. |

The compiler follows local calls, including recursion and branches. An unannotated import carries `unknown`. The label `pure` means the compiler found no tracked external effects. Arithmetic can still throw. External declarations are trusted, so a host that mislabels an operation can invalidate the analysis.

Run the [C# consumer](samples/Refunds/Program.cs) to see how the generated API calls its host. MSBuild generates C# under `obj/` through [AISharp.targets](build/AISharp.targets).

```sh
dotnet run --project samples/Refunds
```

## Preview a change

```sh
dotnet run --project src/AISharp -- preview samples/Refunds/Refunds.ais Refund http.send:Payments timeout 30 45
```

This read-only command reports the source revision, matching calls, shared helpers, uncertain calls and changes to the entry method's effects. For the sample it finds one site, `Refund → Submit → PostRefund`.

For an actual edit, start a session on a **copy** of the module. Send one JSON object per line and read each reply before continuing.

```sh
dotnet run --project src/AISharp -- session path/to/your-copy.ais
```

```jsonl
{"op":"slice_argument","method":"Refund","effect":"http.send:Payments","parameter":"timeout"}
{"op":"apply","group":"g1","current_value":"30","new_value":"45"}
{"op":"done"}
```

Use the group ID from the first reply. The edit covers all matching values reachable from the entry method. If another local path can reach a helper without going through the entry, that value is blocked for the whole group. Unknown calls are reported separately. Successful writes invalidate previous references. See the [CLI guide](docs/CLI.md) for revision checks, AST paths and session schemas.

## Build a local tool

The CLI can also run outside the checkout. These commands use the package you build from source in a local feed.

```sh
dotnet pack src/AISharp -c Release -o artifacts/packages
dotnet tool install AISharp.Cli --version 0.1.0-preview.1 --tool-path ./artifacts/tools --source ./artifacts/packages
./artifacts/tools/aisharp demo
```

On Windows the executable is `./artifacts/tools/aisharp.exe`. The tool includes the demo and C# emitter. The MSBuild target is currently used from the source checkout.

## What the experiments show

In the [10,000-method experiment](benchmarks/OLCEK.md), a scoped query returned 65 tokens while a whole-module query returned 18,072 when timeouts varied. With mostly identical timeouts the whole-module response was only 89 tokens. The two queries answer different questions.

Both AISharp and the C# + Roslyn adapter completed all 12 runs of the scale task. Nine paired runs had identical tool interactions. These small synthetic tasks show the value of selecting relevant calls. They do not establish a general language advantage. The [benchmark guide](benchmarks/README.md) explains the controls, token accounting and failed pilots.

## Status and participation

This is a research preview. Each consumer project takes one module. Host calls are synchronous. The compiler cannot see callers outside that module or enforce the host's runtime behavior. The Roslyn adapter covers the benchmark fixtures only.

- [Contribute a test or fix](CONTRIBUTING.md). The test suite uses Python 3.10+ and the .NET 10 SDK.
- **Building on AISharp?** [Share your project](https://github.com/salihozkara/aisharplang/issues/new?template=share-your-project.yml) with the maintainers. A short public update is welcome and entirely voluntary.
- Licensed under the [Apache License, Version 2.0](LICENSE).
