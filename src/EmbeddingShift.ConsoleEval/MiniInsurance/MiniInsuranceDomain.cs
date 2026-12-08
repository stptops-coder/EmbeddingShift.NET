namespace EmbeddingShift.ConsoleEval.MiniInsurance;

using EmbeddingShift.Workflows.Domains;

/// <summary>
/// Resolves the sample dataset root for Mini-Insurance.
/// </summary>
internal static class MiniInsuranceDomain
{
    public static string GetSamplesRoot() => MiniInsuranceDataset.ResolveDatasetRoot();
}
