using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using EmbeddingShift.Abstractions;
using EmbeddingShift.ConsoleEval;
using EmbeddingShift.Core.Evaluators;
using EmbeddingShift.Core.Shifts;
using EmbeddingShift.Core.Training.PosNeg;
using EmbeddingShift.Preprocessing;
using EmbeddingShift.Preprocessing.Chunking;
using EmbeddingShift.Preprocessing.Loading;
using EmbeddingShift.Preprocessing.Transform;
using EmbeddingShift.Simulation;
using Xunit;
using Xunit.Abstractions;

namespace EmbeddingShift.Tests;

public sealed class ChunkTrainingSearchDebugTests
{
    private readonly ITestOutputHelper _output;

    public ChunkTrainingSearchDebugTests(ITestOutputHelper output) => _output = output;

    [Fact]
    public async Task Chunk_train_search_and_evaluate_a_new_measurement()
    {
        var folder = Directory.CreateTempSubdirectory("EmbeddingShift-Debug-");
        try
        {
            // The device log and its separator occupy the first 62 characters of the normalized text.
            var preprocessing = new PreprocessPipeline(
                new[] { new TxtLoader() }, new Normalizer(), new FixedChunker(size: 62, overlap: 0));
            var encoder = new SimEmbeddingProvider(new EmbeddingSimulationOptions
            {
                Mode = EmbeddingSimulationMode.Deterministic,
                Algorithm = EmbeddingSimulationAlgorithm.SemanticHash,
                SemanticIncludeCharacterNGrams = true
            });
            var identity = new NoShiftIngestBased();

            // Run the training query first to see which chunk the baseline ranks highest.
            var training = await ReadChunksAsync(folder, "M101", "26.1", preprocessing, encoder);
            var example = new PosNegTrainingQuery(
                "train", "What value was reported after the device flag on the rerun?", "M101#1");
            var trainingQuery = await encoder.GetEmbeddingAsync(example.Text);
            var initial = Evaluate(training, trainingQuery, example.RelevantDocId, identity);
            _output.WriteLine($"M101, training without shift: {initial.Rr.Notes}, nDCG@3={initial.Ndcg.Score:F6}");

            // Train on the M101 chunks and the labeled training query.
            var learning = await PosNegDeltaVectorLearner.LearnAsync(
                encoder, new[] { example }, training.ToDictionary(c => c.Id, c => c.Vector),
                new PosNegLearningOptions(MaxL2Norm: 1.5f, DisableNormClip: false, Debug: true),
                line => _output.WriteLine(line));
            var shift = new AdditiveShift(learning.DeltaVector);
            _output.WriteLine($"Training pairs={learning.Stats.Cases}, Norm={learning.Stats.PostClipDeltaNorm:F6}");

            // Load M207 after training and evaluate both held-out queries.
            var unseen = await ReadChunksAsync(folder, "M207", "31.4", preprocessing, encoder);
            var resultQuery = await encoder.GetEmbeddingAsync("What was the measured value after the device flag?");
            var before = Evaluate(unseen, resultQuery, "M207#1", identity);
            var after = Evaluate(unseen, resultQuery, "M207#1", shift);
            _output.WriteLine($"M207, measured value: {before.Rr.Notes} -> {after.Rr.Notes}, " +
                              $"nDCG@3={before.Ndcg.Score:F6} -> {after.Ndcg.Score:F6}");

            // The second query asks for the device log from the same measurement.
            var journalQuery = await encoder.GetEmbeddingAsync("Where was the device flag on the rerun documented?");
            var journalBefore = Evaluate(unseen, journalQuery, "M207#0", identity);
            var journalAfter = Evaluate(unseen, journalQuery, "M207#0", shift);
            _output.WriteLine($"M207, device log: {journalBefore.Rr.Notes} -> {journalAfter.Rr.Notes}, " +
                              $"nDCG@3={journalBefore.Ndcg.Score:F6} -> {journalAfter.Ndcg.Score:F6}");

            var meanNdcgBefore = (before.Ndcg.Score + journalBefore.Ndcg.Score) / 2;
            var meanNdcgAfter = (after.Ndcg.Score + journalAfter.Ndcg.Score) / 2;
            _output.WriteLine($"M207, mean across both held-out queries: nDCG@3={meanNdcgBefore:F6} -> {meanNdcgAfter:F6}");

            Assert.Equal(0.5, initial.Rr.Score, 6);
            Assert.Equal(1, learning.Stats.Cases);
            Assert.True(learning.Stats.PostClipDeltaNorm > 0);
            Assert.Equal(0.5, before.Rr.Score, 6);
            Assert.Equal(1.0, after.Rr.Score, 6);
            Assert.Equal(1 / Math.Log2(3), before.Ndcg.Score, 6);
            Assert.Equal(1.0, after.Ndcg.Score, 6);
            Assert.Equal(1.0, journalBefore.Rr.Score, 6);
            Assert.Equal(0.5, journalAfter.Rr.Score, 6);
            Assert.Equal(1.0, journalBefore.Ndcg.Score, 6);
            Assert.Equal(1 / Math.Log2(3), journalAfter.Ndcg.Score, 6);
            Assert.Equal(meanNdcgBefore, meanNdcgAfter, 6);
        }
        finally
        {
            folder.Delete(recursive: true);
        }
    }

    private sealed record Chunk(string Id, string Text, float[] Vector);

    private static async Task<Chunk[]> ReadChunksAsync(
        DirectoryInfo folder, string measurement, string value, PreprocessPipeline preprocessing, IEmbeddingProvider encoder)
    {
        var path = Path.Combine(folder.FullName, measurement + ".txt");
        var text = $"Measurement {measurement}. Device log: Device flag noted on the rerun.\n" +
                   $"Measurement {measurement}. Released result: {value} units.";
        await File.WriteAllTextAsync(path, text);
        var chunks = new List<Chunk>();
        foreach (var (chunkText, _) in preprocessing.Run(path))
        {
            var vector = await encoder.GetEmbeddingAsync(chunkText);
            chunks.Add(new Chunk($"{measurement}#{chunks.Count}", chunkText, vector));
        }

        Assert.Equal(2, chunks.Count);
        Assert.Contains("Device log", chunks[0].Text);
        Assert.Contains("Released result", chunks[1].Text);
        return chunks.ToArray();
    }

    private static (EvaluationResult Rr, EvaluationResult Ndcg) Evaluate(
        Chunk[] chunks, float[] query, string expectedId, IShift shift)
    {
        var references = chunks.Select(c => new ReadOnlyMemory<float>(c.Vector)).ToArray();
        var expected = Array.FindIndex(chunks, c => c.Id == expectedId);
        Assert.InRange(expected, 0, chunks.Length - 1);
        var rr = new MrrEvaluator(expected).Evaluate(shift, query, references);
        var ndcg = new NdcgEvaluator(new[] { expected }, k: 3).Evaluate(shift, query, references);
        return (rr, ndcg);
    }
}
