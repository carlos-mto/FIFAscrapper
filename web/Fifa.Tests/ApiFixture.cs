using System.Net;
using System.Text.Json;
using System.Text.RegularExpressions;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Npgsql;

namespace Fifa.Tests;

/// <summary>Drops the test database and boots the app, so the real migration runs on an empty one.</summary>
public class EmptyFixture : IAsyncLifetime
{
    public WebApplicationFactory<Program> Factory { get; private set; } = null!;
    public HttpClient Client { get; private set; } = null!;

    protected virtual string Suffix => "_empty_test";

    public virtual async Task InitializeAsync()
    {
        var builder = new NpgsqlConnectionStringBuilder(Environment.GetEnvironmentVariable("ConnectionStrings__Default")
            ?? throw new InvalidOperationException("ConnectionStrings__Default is required"));
        if (builder.Database?.EndsWith("_test", StringComparison.Ordinal) != true)
            throw new InvalidOperationException("Refusing to drop a database whose name does not end in _test");
        builder.Database = builder.Database[..^"_test".Length] + Suffix;

        var options = new DbContextOptionsBuilder<FifaDb>().UseNpgsql(builder.ConnectionString).Options;
        await using (var db = new FifaDb(options))
            await db.Database.EnsureDeletedAsync();

        Factory = new WebApplicationFactory<Program>().WithWebHostBuilder(b => b
            .UseEnvironment("Production")
            .UseSetting("ConnectionStrings:Default", builder.ConnectionString)
            .UseSetting("CRAWL_ENABLED", "0"));
        Client = Factory.CreateClient();
    }

    public async Task DisposeAsync()
    {
        Client.Dispose();
        await Factory.DisposeAsync();
    }

    public async Task<JsonElement> Json(string url, HttpStatusCode status = HttpStatusCode.OK)
    {
        using var response = await Client.GetAsync(new Uri(url, UriKind.Relative));
        var body = await response.Content.ReadAsStringAsync();
        Assert.True(status == response.StatusCode, $"{url}: {response.StatusCode} {body}");
        return JsonSerializer.Deserialize<JsonElement>(body);
    }

    public async Task<string> Html(string url, HttpStatusCode status = HttpStatusCode.OK)
    {
        using var response = await Client.GetAsync(new Uri(url, UriKind.Relative));
        var body = await response.Content.ReadAsStringAsync();
        Assert.True(status == response.StatusCode, $"{url}: {response.StatusCode} {body}");
        Assert.Contains("default-src 'none'", response.Headers.GetValues("Content-Security-Policy").Single(), StringComparison.Ordinal);
        Assert.Contains("<html lang=\"es\">", body, StringComparison.Ordinal);
        Assert.Contains("script-src 'self';", response.Headers.GetValues("Content-Security-Policy").Single(), StringComparison.Ordinal);
        // Only the site's own script file: no inline code and no handlers.
        Assert.All(Regex.Matches(body, "<script[^>]*>"), m => Assert.Contains("src=\"/app", m.Value, StringComparison.Ordinal));
        Assert.DoesNotMatch("<[^>]+\\son[a-z]+=", body);
        return WebUtility.HtmlDecode(body);
    }

    public async Task<T> Scalar<T>(string sql)
    {
        await using var scope = Factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<FifaDb>();
        return (await db.Database.SqlQueryRaw<T>(sql).ToListAsync()).Single();
    }
}

/// <summary>A database whose schema no longer matches, to see how failures are answered.</summary>
public sealed class BrokenFixture : EmptyFixture
{
    protected override string Suffix => "_broken_test";

    public override async Task InitializeAsync()
    {
        await base.InitializeAsync();
        await using var scope = Factory.Services.CreateAsyncScope();
        await scope.ServiceProvider.GetRequiredService<FifaDb>().Database.ExecuteSqlRawAsync("DROP TABLE crawl_runs CASCADE");
    }
}

/// <summary>Rows written the way the scraper writes them: plain SQL, leaving defaults to the database.</summary>
public sealed class ApiFixture : EmptyFixture
{
    protected override string Suffix => "_test";

    public override async Task InitializeAsync()
    {
        await base.InitializeAsync();
        await using var scope = Factory.Services.CreateAsyncScope();
        await scope.ServiceProvider.GetRequiredService<FifaDb>().Database.ExecuteSqlRawAsync("""
            INSERT INTO crawl_runs (season, kind, triggered_by, finished_at, reason, pages_done, pages_total)
            VALUES ('fc26', 'list', 'manual', now(), 'rate_limited', 3, 492);
            INSERT INTO clubs (id, slug, name) VALUES (243, 'real-madrid', 'Real Madrid'), (241, 'fc-barcelona', 'FC Barcelona'),
              (999, 'real-madrid-femenino', 'Real Madrid');
            INSERT INTO nations (id, slug, name) VALUES (18, 'france', 'France'), (45, 'spain', 'Spain');
            INSERT INTO players (season, player_id, slug, name, position, ovr, pot, age, club_id, nation_id, last_seen_at, last_seen_run_id)
            VALUES
              ('fc26', 1, 'kylian-mbappe', 'Kylian Mbappé', 'ST', 91, 92, 27, 243, 18, now(), 1),
              ('fc26', 2, 'alexia-putellas', 'Alexia Putellas', 'CM', 91, 91, 31, 241, 45, now(), 1),
              ('fc26', 3, 'riquelme', 'Riquelme', 'CAM', 75, 85, 19, NULL, 45, now(), 1),
              ('fc26', 4, 'porcentaje', '100% Real_Name', 'CB', 60, 62, 40, 243, 45, now(), 1),
              ('fc26', 7, 'olga-carmona', 'Olga Carmona', 'LB', 84, 88, 22, 999, 45, now(), 1),
              ('fc26', 8, 'tomas-joven', 'Tomás Joven', 'ST', 75, 85, 18, NULL, 18, now(), 1),
              ('fc26', 9, 'ursula-portera', 'Úrsula Portera', 'GK', 75, 85, 18, NULL, 18, now(), 1);
            INSERT INTO players (season, player_id, slug, name) VALUES ('fc26', 5, 'importado', 'Aaron Importado');
            INSERT INTO players (season, player_id, slug, name) VALUES ('fifa21', 6, 'antiguo', 'Jugador Antiguo');
            INSERT INTO player_rating_history (season, player_id, run_id, ovr, pot, club_id) VALUES ('fc26', 1, 1, 91, 92, 243);
            INSERT INTO player_details (season, player_id, status, height_cm) VALUES ('fifa21', 6, 'partial', 181);
            """);
    }
}
