# Interactive Workbench – local spike (v0)

A small learning and experiment UI around the existing ConsoleEval and canonical
PowerShell sweep. No modifications to Core, ConsoleEval or the solution.

## Run on Windows

From this repository root, with the .NET 8 SDK and ASP.NET Core runtime installed:

```powershell
.\tools\EmbeddingShift.Workbench\Start-Workbench.ps1
```

Open http://127.0.0.1:5050. Stop the host with Ctrl+C in the terminal.
The PowerShell execution policy must permit the repository scripts.
Do not expose this v0 to a network, proxy or tunnel. It has no user authentication.

## Start small

1. CLI help: verify the existing console launches.
2. Smoke demo: verify ingest and evaluation on bundled inputs.
3. PosNeg train (micro), then evaluate at scale 0, 0.35 and 1 using the same training selection.
4. Acceptance sweep (40 policies, 80 queries, one stage).

The UI previews exact executable and argument list, uses fixed allowed commands
and constrained parameter ranges, and shows stdout/stderr and the process exit code.
ConsoleEval experiments share an isolated temporary root per Workbench host session.
The sweep uses its own temporary root; its path appears in its output.
Neither workflow enables promotion. No reset, arbitrary command execution, external
embedding calls or automatic Git changes are exposed. The session artifacts are
not automatically deleted.

## Known limitations / verification

This is a first source-level prototype; run build and smoke checks locally before
relying on it. It is not added to the main solution. Output is displayed after
process completion, not streamed. No parsing of metrics or per-query artifacts
yet. PosNeg uses simulated embeddings, not an actual remote embedding model.
Separate process isolation and localhost binding are not a security sandbox;
do not run untrusted repository code. A new session is created on each start.
The workbench does not implement Hybrid Search or Query Routing.
