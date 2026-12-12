# Editing two calls in a 10,000-method module

[Benchmark guide](README.md)

Both AISharp and C# + Roslyn changed exactly the two intended calls in all 12 runs per language. When the module grew from 1,000 to 10,000 local methods, **the branch under edit stayed the same size**. Across six AISharp runs at each size, model token use rose from 6,579 to 6,867, an increase of 4.4%.

## Which calls should change?

Starting at `Checkout`, find calls with the effect `http.send:Payments` and change their `timeout` argument from `30` to `45`. Leave every other value, resource and unrelated method alone. The second target in C# uses named arguments in reverse order.

| Call path from the entry method | Current timeout | Expected timeout |
| --- | ---: | ---: |
| `Checkout → Charge → Pay → Send` | 30 | 45 |
| `Checkout → Retry → Resend → Send` | 30 | 45 |
| `Checkout → Fast → Send` | 15 | 15 |
| `Checkout → Audit → Notify` | 30 | 30 |

`method_effects` returns one short path per effect. For payments it returns the path through `Fast`. Following only that path would miss both targets.

`slice_argument` follows all local branches from the entry method, resolves which argument binds to the requested parameter and counts each source location once. It also checks incoming calls. If another caller can reach a shared helper without going through the entry method, the edit is blocked for that value across the group.

## How much does the tool return?

| Local methods | Unrelated timeouts | AISharp source | C# source | Whole module (`find_argument`) | From `Checkout` (`slice_argument`) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Uniform | 13,036 | 16,057 | 88 | 65 |
| 1,000 | Varied | 13,036 | 16,057 | 1,771 | 65 |
| 10,000 | Uniform | 139,030 | 169,051 | 89 | 65 |
| 10,000 | Varied | 139,130 | 169,151 | 18,072 | 65 |

All counts use `o200k_base`. The last two columns measure a single JSON reply and are identical for both languages. In the uniform case, all unrelated calls use `30`. In the varied case, every tenth unrelated call gets a distinct timeout.

At 10,000 methods with varied timeouts, the whole module has 1,001 distinct values. The module query groups 8,996 calls with a timeout of `30`. The query from `Checkout` selects only two of them. **The two queries answer different questions.** Applying the change to the whole group would also edit unrelated methods.

At that size, restricting the search to `Checkout` reduced the reply by about 27% for uniform timeouts and 99.6% for varied timeouts. Each preview includes at most eight paths per value and eight elements per path. The number of distinct values, uncertain calls and shared values can still grow. A larger reachable branch could change the result.

The [fixture generator](slice_scale.py) checked the edited file byte for byte against the expected file in [all eight cases](scale-tools.json).

## Model runs

The models saw only the varied-timeout fixtures. The prompt specified the entry method, full effect label, parameter and old and new values. The agent chose the tools. Each run started with a fresh file and an empty conversation. A pass required both the exact expected file and a final `done`.

| Model | Methods | AISharp passes | AISharp tokens | C# + Roslyn passes | C# + Roslyn tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3B | 1,000 | 3/3 | 3,399 | 3/3 | 4,848 |
| 3B | 10,000 | 3/3 | 3,543 | 3/3 | 3,552 |
| 4B | 1,000 | 3/3 | 3,180 | 3/3 | 3,189 |
| 4B | 10,000 | 3/3 | 3,324 | 3/3 | 3,333 |
| **Total** | | **12/12** | **13,446** | **12/12** | **14,922** |

Model tokens include the input and output reported by the server for every turn, including repeated history and the initial catalog. The total excludes the size of the JSON schema sent to constrain generation. The largest single input was 435 tokens for AISharp and 487 for Roslyn. These peaks do not establish the smallest context window that would preserve success.

AISharp used 9.9% fewer model tokens overall. In nine of the 12 paired runs, the model responses and tool replies were identical. In the other three pairs, the 3B model made an extra `method_effects` call on the 1,000-method C# fixture. Those three pairs explain 1,449 of the 1,476 tokens separating the totals. Both languages had the same tools and trusted external effect declarations. Repeating one task at two sizes gives little evidence of a general language advantage.

### Pilots and controls

The first schema omitted the transition from inspecting a method to selecting its calls. The [3B pilot](scale-scoped-qwen25.json) passed 0/12 runs. A server error stopped the [4B pilot](scale-scoped-qwen3.json) after four records. The revised schema lets the agent select the same method and an observed effect after inspection. The initial catalog and instructions also changed. The final 24 runs exclude both pilots. The task was visible during development.

The [3B runs](scale-method-qwen25.json) and [4B runs](scale-method-qwen3.json) used the same [model files and server version](BASELINE.md#server-setup), an 8,192-token context window, temperature 0.2, seeds 17, 29 and 43, and a limit of six turns with 160 output tokens per turn.

## Compiler time on a long call chain

This separate experiment measures `check`. Each method calls the next. The last method is an import with the module's only allowed effect, `db.read:Orders`. The method count includes that import.

| Methods | Previous median | New median | Speedup |
| ---: | ---: | ---: | ---: |
| 1,000 | 228.36 ms | 98.18 ms | 2.33× |
| 10,000 | 11,398.70 ms | 201.78 ms | 56.49× |

Each measurement covers one fresh `dotnet AISharp.dll check` process from launch to exit. The two Release builds ran in alternating order with three measurements per build and size.

The earlier implementation started a search at each method and stored full paths. The new implementation runs a reverse breadth-first search from external methods. It stores a distance and next hop for each method and reachable effect, then reconstructs a full path on demand. Ties use ordinal method-name order.

The timing applies to this single-effect chain. Asking `effects` for every full path can still produce quadratic output on the same input.

[Timing script](chain_scale.py) · [Raw timings](scale-chain.json) · [Tests against an independent forward search](../tests/test_effect_index.py)

## Reproduce the measurements

Run these commands from the repository root. The fixture token counts require `tiktoken`. By default the timing script measures the current build. Pass `--before` with the path to the earlier Release DLL to compare builds.

```sh
dotnet build AISharp.slnx -c Release
dotnet build benchmarks/roslyn/RoslynBench.csproj -c Release
python -m unittest discover -s tests -p "test_*.py"
python benchmarks/slice_scale.py
python benchmarks/chain_scale.py
python benchmarks/slice_scale.py --agents
```

The final command verifies the run matrix, source and task hashes, token totals and acceptance checks in the two saved model files. To run fresh inference, use the [server setup](BASELINE.md#server-setup). Set `serverUrl` to the server base URL and choose a fresh output path in `newFile` for each model.

```sh
python benchmarks/agent_bench.py --suite scale --interface scoped --protocol named --url "$serverUrl" --result "$newFile"
```
