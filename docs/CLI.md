# AISharp CLI

AISharp checks compact `.ais` modules, follows declared effects through calls, validates edits and emits C# for .NET 10. This preview handles one module at a time. Run `aisharp demo` to try the embedded example in memory.

## A complete module

Save the following as `Mail.ais`. An external function (`X`) declares a host operation. A local function (`F`) calls it using prefix notation. The module permits only the listed effect.

```text
M Mail
allow http.send:Mail
X Send bool int id int timeout ! http.send:Mail
F Deliver bool int id = (Send id 30)
F Welcome bool int id = (Deliver id)
```

```sh
aisharp check Mail.ais
aisharp context Mail.ais Welcome
aisharp preview Mail.ais Welcome http.send:Mail timeout 30 45
aisharp emit Mail.ais Mail.g.cs
```

The preview finds one site on the path `Welcome → Deliver → Send`. It validates the replacement against the entire module in memory. `added_effects` and `removed_effects` describe the chosen entry method. A zero `would_update` means there is no eligible site. Inspect `shared` for blocked values and `uncertain` for calls without an effect contract. A replacement gets type-checked only when it has a target.

The generated namespace is `AISharp.Generated.Mail`. Implement `IHost.Send(int id, int timeout)` in C# and construct `new Api(host)`. AISharp trusts external effect declarations. It does not monitor what the host actually does.

## Commands

| Command | Behavior |
| --- | --- |
| `demo` | Inspect a built-in module and try a valid edit and a type error. |
| `check FILE` | Validate the module and return declaration counts. |
| `effects FILE [EFFECT]` | Return effects and one shortest path per label. An undeclared import has effect `unknown`. |
| `context FILE METHOD` | Show parameters, result, direct calls and reachable effects. |
| `preview FILE METHOD EFFECT PARAMETER CURRENT NEW` | Validate an argument change without writing. Both expressions must be passed as single arguments. |
| `ast FILE FUNCTION [PATH]` | Read a typed subtree and the SHA-256 revision of the source bytes. |
| `edit FILE FUNCTION PATH REVISION EXPRESSION` | Replace a subtree only if the revision still matches. |
| `emit FILE [OUTPUT.cs]` | Write C# to standard output or replace the specified C# file. |
| `session FILE` | Read one JSON request per line from standard input. Writes modify the named file directly. |

The root AST path is `.` and child paths use JSON Pointer segments such as `/args/1`. Indices are zero-based. Quote expressions containing spaces. Ordinary commands report errors on stderr and exit nonzero.

## Session example

Work on a copy of `Mail.ais`. Run `aisharp session Mail.ais` and send these lines in order. Use the group ID returned by your own session.

```jsonl
{"op":"schema","scope":"method"}
{"op":"slice_argument","method":"Welcome","effect":"http.send:Mail","parameter":"timeout"}
{"op":"apply","group":"g1","current_value":"30","new_value":"45"}
{"op":"done"}
```

Read a reply before sending the next request. A session error is a JSON object with an `error` field. Close stdin to exit. An integration can query `schema` each turn with the same scope for a guide and an action schema. Scope guides action selection and does not restrict file access.

- `slice_argument` examines every reachable local branch. A helper reachable from outside that branch without passing through the selected root blocks all matches with that same old value. Callers of the root observe the change. External callers of local helpers are invisible to this analysis.
- `find_argument` with `effect` and `parameter` searches the entire module. A group applies to **all** matches with the selected expression, even when the preview shows only the first eight sites. `back` cancels the selection.
- `method_effects` takes a `method`. It returns effect labels and witnesses. To answer a path query, send `done` with one complete `witness` array. To replace the whole module policy, inspect first and use `allow_effects` with an `effects` array. Unknown effects block this named policy operation.
- After a successful write, query again for fresh references. A stale revision, overlapping edits, a type mismatch or a policy violation prevents the write. Only cooperating CLI writers using the same path participate in the edit lock.

## License

Apache License 2.0. If you build on the project, the maintainers welcome a short public update through the [Share your project](https://github.com/salihozkara/aisharplang/issues/new?template=share-your-project.yml) form. This is voluntary.
