using System.Linq.Expressions;
using System.Text.Json;
using Fifa.Web.Data;
using Microsoft.EntityFrameworkCore;

namespace Fifa.Web.Api;

public sealed record PlayerRow(
    string Season, int PlayerId, string Slug, string Name, string? Position, short? Ovr, short? Pot, short? Age,
    int? ClubId, string? Club, int? NationId, string? Nation, bool Listed, DateTimeOffset? RemovedAt);

public sealed record PageOf<T>(IReadOnlyList<T> Items, int Total, int Page, int PageSize)
{
    public bool HasNext => (long)Page * PageSize < Total;
}

public sealed record DetailsDto(
    string Status, DateTimeOffset? FetchedAt, short? HeightCm, short? WeightKg, long? ValueEur, int? WageEurWeek,
    short? ContractUntil, string? PreferredFoot, short? SkillMoves, short? WeakFoot, short? IntlRep,
    JsonElement? FaceStats, JsonElement? Attributes, JsonElement? Playstyles);

public sealed record RatingDto(DateTimeOffset ObservedAt, short Ovr, short Pot, int? ClubId, string? Club);

public sealed record PlayerProfile(PlayerRow Player, string SourceUrl, DetailsDto? Details, IReadOnlyList<RatingDto> History);

public sealed record SeasonDto(string Season, int Players);

public sealed record NamedDto(int Id, string Name);

/// <summary><paramref name="BestPlayer"/> is only set to tell apart clubs that share a name.</summary>
public sealed record ClubRow(int Id, string Name, int Players, double? AverageOvr, short? BestOvr, string? BestPlayer = null);

public sealed record RunDto(
    long Id, string Season, string Kind, string TriggeredBy, DateTimeOffset StartedAt, DateTimeOffset HeartbeatAt,
    DateTimeOffset? FinishedAt, string? Reason, string? Error, short Attempts, int PagesDone, int? PagesTotal,
    int? DeclaredTotal, int PlayersSeen, int PlayersNew, int PlayersChanged, int PlayersRemoved);

/// <summary>What the crawler is configured to do. The web only reports it; it never starts a crawl.</summary>
public sealed record CrawlSettings(bool Enabled, string Seasons, int IntervalDays)
{
    public static CrawlSettings From(IConfiguration configuration) => new(
        configuration["CRAWL_ENABLED"] == "1",
        configuration["CRAWL_SEASONS"] is { Length: > 0 } seasons ? seasons : "fc26,fc27",
        Math.Max(7, int.TryParse(configuration["CRAWL_INTERVAL_DAYS"], out var days) ? days : 7));
}

/// <summary>Read queries shared by the API and the pages.</summary>
public static class Catalog
{
    private static readonly Expression<Func<Player, PlayerRow>> Row = p => new PlayerRow(
        p.Season, p.PlayerId, p.Slug, p.Name, p.Position, p.Ovr, p.Pot, p.Age,
        p.ClubId, p.Club!.Name, p.NationId, p.Nation!.Name, p.LastSeenRunId != null, p.RemovedAt);

    /// <summary>Seasons with players, newest edition first.</summary>
    public static async Task<List<string>> SeasonsAsync(this FifaDb db, CancellationToken ct)
    {
        // Loose index scan on the primary key: a DISTINCT would read every player.
        var seasons = await db.Database.SqlQueryRaw<string>("""
            WITH RECURSIVE s AS (
                (SELECT season FROM players ORDER BY season LIMIT 1)
                UNION ALL
                SELECT (SELECT p.season FROM players p WHERE p.season > s.season ORDER BY p.season LIMIT 1)
                FROM s WHERE s.season IS NOT NULL)
            SELECT season AS "Value" FROM s WHERE season IS NOT NULL
            """).ToListAsync(ct);
        return [.. seasons.OrderByDescending(s => s[^2..], StringComparer.Ordinal)];
    }

    public static async Task<PageOf<PlayerRow>> PlayersAsync(this FifaDb db, PlayerFilter f, string season, CancellationToken ct)
    {
        var query = db.Filtered(f, season, f.Unrated == true);
        var (page, size) = (f.Page ?? 1, f.PageSize ?? PlayerFilter.DefaultPageSize);
        var total = await query.CountAsync(ct);
        var items = await Sorted(query, SortOf(f), Descending(f)).ThenBy(p => p.PlayerId)
            .Skip((page - 1) * size).Take(size).Select(Row).ToListAsync(ct);
        return new(items, total, page, size);
    }

    /// <summary>How many players without a rating match the same filters.</summary>
    public static Task<int> UnratedAsync(this FifaDb db, PlayerFilter f, string season, CancellationToken ct) =>
        db.Filtered(f, season, unrated: true).CountAsync(ct);

    private static IQueryable<Player> Filtered(this FifaDb db, PlayerFilter f, string season, bool unrated)
    {
        var query = db.Players.AsNoTracking().Where(p => p.Season == season);
        query = unrated ? query.Where(p => p.Ovr == null) : query.Where(p => p.Ovr != null);
        if (f.IncludeRemoved != true) query = query.Where(p => p.RemovedAt == null);
        if (f.Q?.Trim() is { Length: > 0 } text)
        {
            var pattern = "%" + Escape(text) + "%";
            query = query.Where(p => EF.Functions.Like(p.NameSearch!, FifaDb.Unaccent(pattern.ToLowerInvariant()), "\\"));
        }
        if (f.Group is { } group)
        {
            var positions = PlayerFilter.Groups[group];
            query = query.Where(p => positions.Contains(p.Position));
        }
        if (f.Position is { } position) query = query.Where(p => p.Position == position);
        if (f.ClubId is { } club) query = query.Where(p => p.ClubId == club);
        if (f.NationId is { } nation) query = query.Where(p => p.NationId == nation);
        if (f.MinOvr is { } minOvr) query = query.Where(p => p.Ovr >= minOvr);
        if (f.MaxOvr is { } maxOvr) query = query.Where(p => p.Ovr <= maxOvr);
        if (f.MinAge is { } minAge) query = query.Where(p => p.Age >= minAge);
        if (f.MaxAge is { } maxAge) query = query.Where(p => p.Age <= maxAge);
        return query;
    }

    // Players without a rating have no other figure either: by name is the only useful order.
    public static string SortOf(PlayerFilter f) => f.Sort ?? (f.Unrated == true ? "name" : "ovr");

    public static bool Descending(PlayerFilter f) => f.Dir is { } dir ? dir == "desc" : SortOf(f) is "ovr" or "pot";

    // A list is either all rated or all unrated, so there are no nulls to place.
    private static IOrderedQueryable<Player> Sorted(IQueryable<Player> q, string sort, bool desc) => sort switch
    {
        "name" => desc ? q.OrderByDescending(p => p.NameSearch) : q.OrderBy(p => p.NameSearch),
        "age" => desc ? q.OrderByDescending(p => p.Age) : q.OrderBy(p => p.Age),
        "pot" => desc ? q.OrderByDescending(p => p.Pot) : q.OrderBy(p => p.Pot),
        // Best first among equals: higher potential, then younger.
        _ => (desc ? q.OrderByDescending(p => p.Ovr) : q.OrderBy(p => p.Ovr)).ThenByDescending(p => p.Pot).ThenBy(p => p.Age),
    };

    private static string Escape(string text) =>
        text.Replace("\\", "\\\\", StringComparison.Ordinal)
            .Replace("%", "\\%", StringComparison.Ordinal)
            .Replace("_", "\\_", StringComparison.Ordinal);

    public static async Task<PlayerProfile?> PlayerAsync(this FifaDb db, string season, int id, CancellationToken ct)
    {
        var player = await db.Players.AsNoTracking().Where(p => p.Season == season && p.PlayerId == id)
            .Select(Row).FirstOrDefaultAsync(ct);
        if (player is null) return null;

        var d = await db.PlayerDetails.AsNoTracking().FirstOrDefaultAsync(x => x.Season == season && x.PlayerId == id, ct);
        var history = await db.PlayerRatingHistory.AsNoTracking()
            .Where(h => h.Season == season && h.PlayerId == id)
            .OrderByDescending(h => h.RunId)
            .Select(h => new RatingDto(h.ObservedAt, h.Ovr, h.Pot, h.ClubId, h.Club!.Name))
            .ToListAsync(ct);

        return new(
            player,
            $"https://fifaindex.com/players/{id}-{Uri.EscapeDataString(player.Slug)}/{season}",
            d is null ? null : new DetailsDto(d.Status, d.FetchedAt, d.HeightCm, d.WeightKg, d.ValueEur, d.WageEurWeek,
                d.ContractUntil, d.PreferredFoot, d.SkillMoves, d.WeakFoot, d.IntlRep,
                Json(d.FaceStats), Json(d.Attributes), Json(d.Playstyles)),
            history);
    }

    private static JsonElement? Json(string? value) => value is null ? null : JsonSerializer.Deserialize<JsonElement>(value);

    public static async Task<PageOf<ClubRow>> ClubsAsync(this FifaDb db, string season, string? q, int page, CancellationToken ct)
    {
        const int size = PlayerFilter.DefaultPageSize;
        var stats = db.Players.AsNoTracking()
            .Where(p => p.Season == season && p.RemovedAt == null && p.ClubId != null)
            .GroupBy(p => p.ClubId!.Value)
            .Select(g => new { Id = g.Key, Players = g.Count(), Average = g.Average(p => (double?)p.Ovr), Best = g.Max(p => p.Ovr) });

        var clubs = db.Clubs.AsNoTracking();
        if (q?.Trim() is { Length: > 0 } text)
        {
            var pattern = "%" + Escape(text) + "%";
            clubs = clubs.Where(c => EF.Functions.Like(c.NameSearch!, FifaDb.Unaccent(pattern.ToLowerInvariant()), "\\"));
        }

        var joined = clubs.Join(stats, c => c.Id, s => s.Id, (c, s) => new { Club = c, Stats = s });
        var total = await joined.CountAsync(ct);
        var items = await joined.OrderBy(x => x.Club.NameSearch).ThenBy(x => x.Club.Id)
            .Skip((page - 1) * size).Take(size)
            .Select(x => new ClubRow(x.Club.Id, x.Club.Name, x.Stats.Players, x.Stats.Average, x.Stats.Best))
            .ToListAsync(ct);
        return new(await db.WithHintsAsync(season, items, ct), total, page, size);
    }

    /// <summary>Names the best player of the clubs whose name another club of the season also has (men's and women's teams).</summary>
    private static async Task<List<ClubRow>> WithHintsAsync(this FifaDb db, string season, List<ClubRow> items, CancellationToken ct)
    {
        var names = items.Select(c => c.Name).ToList();
        var namesakes = await db.Clubs.AsNoTracking()
            .Where(c => names.Contains(c.Name) && db.Players.Any(p => p.Season == season && p.ClubId == c.Id && p.RemovedAt == null))
            .Select(c => new { c.Id, c.Name })
            .ToListAsync(ct);
        var repeated = namesakes.GroupBy(c => c.Name).Where(g => g.Count() > 1).Select(g => g.Key).ToHashSet();
        if (repeated.Count == 0) return items;

        var ids = items.Where(c => repeated.Contains(c.Name)).Select(c => (int?)c.Id).ToList();
        var best = await db.Players.AsNoTracking()
            .Where(p => p.Season == season && p.RemovedAt == null && ids.Contains(p.ClubId))
            .GroupBy(p => p.ClubId!.Value)
            .Select(g => new
            {
                Id = g.Key,
                Name = g.OrderByDescending(p => p.Ovr ?? 0).ThenBy(p => p.PlayerId).Select(p => p.Name).First(),
            })
            .ToDictionaryAsync(x => x.Id, x => x.Name, ct);
        return [.. items.Select(c => c with { BestPlayer = best.GetValueOrDefault(c.Id) })];
    }

    public static Task<List<NamedDto>> NationsAsync(this FifaDb db, string season, CancellationToken ct) =>
        db.Nations.AsNoTracking()
            .Where(n => db.Players.Any(p => p.Season == season && p.NationId == n.Id))
            .OrderBy(n => n.Name)
            .Select(n => new NamedDto(n.Id, n.Name))
            .ToListAsync(ct);

    public static Task<List<RunDto>> RunsAsync(this FifaDb db, int limit, CancellationToken ct) =>
        db.CrawlRuns.AsNoTracking().OrderByDescending(r => r.StartedAt).ThenByDescending(r => r.Id).Take(limit)
            .Select(RunRow).ToListAsync(ct);

    public static Task<RunDto?> OpenRunAsync(this FifaDb db, CancellationToken ct) =>
        db.CrawlRuns.AsNoTracking().Where(r => r.FinishedAt == null).Select(RunRow).FirstOrDefaultAsync(ct);

    private static readonly Expression<Func<CrawlRun, RunDto>> RunRow = r => new RunDto(
        r.Id, r.Season, r.Kind, r.TriggeredBy, r.StartedAt, r.HeartbeatAt, r.FinishedAt, r.Reason, r.Error, r.Attempts,
        r.PagesDone, r.PagesTotal, r.DeclaredTotal, r.PlayersSeen, r.PlayersNew, r.PlayersChanged, r.PlayersRemoved);
}
