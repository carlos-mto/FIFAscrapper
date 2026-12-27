using System.ComponentModel.DataAnnotations;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.EntityFrameworkCore;

namespace Fifa.Web.Api;

public static class Endpoints
{
    public const string RateLimit = "api";

    public static void MapApi(this IEndpointRouteBuilder app)
    {
        var api = app.MapGroup("/api/v1").RequireRateLimiting(RateLimit);

        api.MapGet("/seasons", async (FifaDb db, CancellationToken ct) =>
        {
            var counts = await db.Players.AsNoTracking().GroupBy(p => p.Season)
                .Select(g => new SeasonDto(g.Key, g.Count())).ToListAsync(ct);
            return counts.OrderByDescending(s => s.Season[^2..], StringComparer.Ordinal);
        });

        api.MapGet("/players", async ([AsParameters] PlayerFilter filter, FifaDb db, CancellationToken ct) =>
        {
            var season = filter.Season ?? (await db.SeasonsAsync(ct)).FirstOrDefault();
            return season is null
                ? new PageOf<PlayerRow>([], 0, filter.Page ?? 1, filter.PageSize ?? PlayerFilter.DefaultPageSize)
                : await db.PlayersAsync(filter, season, ct);
        }).ProducesValidationProblem();

        api.MapGet("/players/{season}/{id:int}",
            async Task<Results<Ok<PlayerProfile>, NotFound>> (string season, int id, FifaDb db, CancellationToken ct) =>
                await db.PlayerAsync(season, id, ct) is { } profile ? TypedResults.Ok(profile) : TypedResults.NotFound());

        api.MapGet("/clubs", async (
            [RegularExpression(PlayerFilter.SeasonPattern)] string? season,
            [StringLength(64)] string? q,
            [Range(1, PlayerFilter.MaxOffset / PlayerFilter.DefaultPageSize + 1)] int? page,
            FifaDb db, CancellationToken ct) =>
        {
            season ??= (await db.SeasonsAsync(ct)).FirstOrDefault() ?? "";
            return await db.ClubsAsync(season, q, page ?? 1, ct);
        });

        api.MapGet("/nations", async (
            [RegularExpression(PlayerFilter.SeasonPattern)] string? season, FifaDb db, CancellationToken ct) =>
        {
            season ??= (await db.SeasonsAsync(ct)).FirstOrDefault() ?? "";
            return await db.NationsAsync(season, ct);
        });

        api.MapGet("/crawl/status", async (IConfiguration configuration, FifaDb db, CancellationToken ct) =>
            new { Schedule = CrawlSettings.From(configuration), Current = await db.OpenRunAsync(ct) });

        api.MapGet("/crawl/runs", async ([Range(1, 50)] int? limit, FifaDb db, CancellationToken ct) =>
            await db.RunsAsync(limit ?? 20, ct));
    }
}
