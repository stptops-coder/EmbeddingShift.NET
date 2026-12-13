using System.Diagnostics;
using System.Globalization;

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls("http://127.0.0.1:5050");
var app = builder.Build();
var repo = Path.GetFullPath(Path.Combine(app.Environment.ContentRootPath, "..", ".."));
var cli = Path.Combine(repo, "src", "EmbeddingShift.ConsoleEval", "EmbeddingShift.ConsoleEval.csproj");
var sweep = Path.Combine(repo, "scripts", "runbook", "21-AcceptanceSweep-Deterministic.ps1");
if (!File.Exists(cli) || !File.Exists(sweep))
    throw new InvalidOperationException("Start the workbench from its project folder using Start-Workbench.ps1.");
var session = Path.Combine(Path.GetTempPath(), "EmbeddingShift.Workbench", Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(session);
using var runLock = new SemaphoreSlim(1);

app.Use(async (context, next) =>
{
    // Local-only v0: reject other Host headers and cross-origin POSTs.
    if (!string.Equals(context.Request.Host.Value, "127.0.0.1:5050", StringComparison.OrdinalIgnoreCase))
    {
        context.Response.StatusCode = 403;
        return;
    }
    if (HttpMethods.IsPost(context.Request.Method) &&
        (context.Request.Headers["X-Workbench"].ToString() != "local" ||
         (context.Request.Headers.TryGetValue("Origin", out var origin) &&
          origin.ToString() != "http://127.0.0.1:5050")))
    {
        context.Response.StatusCode = 403;
        return;
    }
    await next();
});

app.MapGet("/", () => Results.File(Path.Combine(app.Environment.ContentRootPath, "index.html"), "text/html; charset=utf-8"));
app.MapGet("/api/session", () => Results.Ok(new { session }));

Plan CreatePlan(RunOptions o)
{
    if (o.Policies is < 1 or > 500 || o.Queries is < 1 or > 1000 ||
        o.Stages is < 1 or > 3 || o.HardNeg is < 1 or > 20 ||
        !double.IsFinite(o.Scale) || o.Scale is < 0 or > 2 ||
        o.Mode is not ("micro" or "production"))
        throw new ArgumentException("Parameter out of range.");
    if (o.Action == "sweep")
        return new("powershell.exe", new[] { "-NoProfile", "-NonInteractive", "-File", sweep,
            "-RootMode", "temp", "-Tenant", "workbench", "-Policies", o.Policies.ToString(),
            "-Queries", o.Queries.ToString(), "-Stages", o.Stages.ToString(), "-Seed", "1337",
            "-SimAlgo", "semantic-hash", "-SimSemanticCharNGrams", "1" },
            "Runs the existing deterministic acceptance script in its own temporary root. Promotion is not enabled.");
    string[] command = o.Action switch
    {
        "help" => new[] { "help" },
        "smoke" => new[] { "run-smoke-demo" },
        "pipeline" => o.Learned ? new[] { "domain", "mini-insurance", "pipeline" }
            : new[] { "domain", "mini-insurance", "pipeline", "--no-learned" },
        "train" => new[] { "domain", "mini-insurance", "posneg-train",
            "--mode=" + o.Mode, "--hardneg-topk=" + o.HardNeg.ToString(CultureInfo.InvariantCulture) },
        "evaluate" => new[] { "domain", "mini-insurance", "posneg-run",
            "--scale=" + o.Scale.ToString(CultureInfo.InvariantCulture) }
            .Concat(o.Latest ? new[] { "--latest" } : Array.Empty<string>()).ToArray(),
        _ => throw new ArgumentException("Unknown action.")
    };
    return new("dotnet", new[] { "run", "--project", cli, "--", "--tenant", "workbench",
        "--backend=sim", "--sim-mode=deterministic", "--sim-algo=semantic-hash",
        "--sim-char-ngrams=1" }.Concat(command).ToArray(),
        "Runs the existing ConsoleEval in the workbench session, using simulated embeddings.");
}

app.MapPost("/api/preview", IResult (RunOptions options) =>
{
    try { return Results.Ok(CreatePlan(options)); }
    catch (ArgumentException e) { return Results.BadRequest(new { error = e.Message }); }
});

app.MapPost("/api/run", async Task<IResult> (RunOptions options, HttpContext context) =>
{
    Plan plan;
    try { plan = CreatePlan(options); }
    catch (ArgumentException e) { return Results.BadRequest(new { error = e.Message }); }
    if (!await runLock.WaitAsync(0))
        return Results.Conflict(new { error = "Another experiment is running." });
    try
    {
        var info = new ProcessStartInfo(plan.Executable)
        {
            WorkingDirectory = repo,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true
        };
        foreach (var arg in plan.Arguments) info.ArgumentList.Add(arg);
        // Clear inherited project-specific configuration; preserve ordinary system variables.
        foreach (var key in info.Environment.Keys.ToArray())
            if (key.StartsWith("EMBEDDINGSHIFT_", StringComparison.OrdinalIgnoreCase) ||
                key.StartsWith("EMBEDDING_", StringComparison.OrdinalIgnoreCase))
                info.Environment.Remove(key);
        info.Environment["EMBEDDINGSHIFT_ROOT"] = session;
        info.Environment["EMBEDDINGSHIFT_REPO_ROOT"] = repo;
        using var process = new Process { StartInfo = info };
        process.Start();
        var output = process.StandardOutput.ReadToEndAsync();
        var errors = process.StandardError.ReadToEndAsync();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(context.RequestAborted);
        timeout.CancelAfter(TimeSpan.FromMinutes(10));
        try { await process.WaitForExitAsync(timeout.Token); }
        catch (OperationCanceledException)
        {
            try { if (!process.HasExited) process.Kill(entireProcessTree: true); }
            catch (InvalidOperationException) { }
            await process.WaitForExitAsync();
            return Results.Json(new { error = "Run cancelled or timed out.", stdout = await output, stderr = await errors }, statusCode: 408);
        }
        return Results.Ok(new { exitCode = process.ExitCode, stdout = await output, stderr = await errors, session });
    }
    catch (Exception e) { return Results.Problem(e.Message); }
    finally { runLock.Release(); }
});

app.Run();

record RunOptions(string Action, int Policies = 40, int Queries = 80, int Stages = 1,
    bool Learned = true, string Mode = "micro", int HardNeg = 1, double Scale = 1, bool Latest = false);
record Plan(string Executable, string[] Arguments, string Note);
