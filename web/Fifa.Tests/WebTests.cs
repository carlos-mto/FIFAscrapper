using System.Net;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Fifa.Tests;

public sealed class WebTests(ApiFixture app) : IClassFixture<ApiFixture>
{
    private async Task<int[]> Ids(string query) =>
        [.. (await app.Json($"/api/v1/players?{query}")).GetProperty("items").EnumerateArray().Select(p => p.GetProperty("playerId").GetInt32())];

    [Fact]
    public async Task Migration_creates_the_shared_schema()
    {
        var columns = await app.Scalar<string>("""
            SELECT string_agg(table_name || '.' || column_name || ':' || udt_name, ',' ORDER BY table_name, column_name COLLATE "C") AS "Value"
            FROM information_schema.columns WHERE table_schema = 'public' AND table_name IN ('clubs', 'players')
            """);
        Assert.Equal(
            "clubs.id:int4,clubs.name:text,clubs.name_search:text,clubs.slug:text,clubs.updated_at:timestamptz," +
            "players.age:int2,players.club_id:int4,players.first_seen_at:timestamptz,players.last_seen_at:timestamptz," +
            "players.last_seen_run_id:int8,players.name:text,players.name_search:text,players.nation_id:int4,players.ovr:int2," +
            "players.player_id:int4,players.position:text,players.pot:int2,players.removed_at:timestamptz,players.season:text,players.slug:text",
            columns);

        var indexes = await app.Scalar<string>("""
            SELECT string_agg(indexname, ',' ORDER BY indexname COLLATE "C") AS "Value"
            FROM pg_indexes WHERE schemaname = 'public' AND indexname NOT LIKE 'pk\_%' AND tablename <> '__EFMigrationsHistory'
            """);
        Assert.Equal(
            "crawl_runs_lookup,crawl_runs_one_open,player_details_work,players_name_trgm,players_season_club,players_season_nation,players_season_ovr",
            indexes);
    }

    [Theory]
    [InlineData("q=mbappe", new[] { 1 })]
    [InlineData("q=MBAPP%C3%89", new[] { 1 })]
    [InlineData("q=%25", new[] { 4 })]
    [InlineData("q=_", new[] { 4 })]
    [InlineData("position=CAM", new[] { 3 })]
    [InlineData("group=gk", new[] { 9 })]
    [InlineData("group=def", new[] { 7, 4 })]
    [InlineData("group=mid", new[] { 2, 3 })]
    [InlineData("group=att", new[] { 1, 8 })]
    [InlineData("group=def&position=CB", new[] { 4 })]
    [InlineData("maxAge=20", new[] { 8, 9, 3 })]
    [InlineData("minAge=21&maxAge=24", new[] { 7 })]
    [InlineData("minAge=30", new[] { 2, 4 })]
    [InlineData("unrated=true", new[] { 5 })]
    [InlineData("season=fifa21", new int[0])]
    [InlineData("season=fifa21&unrated=true", new[] { 6 })]
    public async Task Search_and_filters(string query, int[] expected) => Assert.Equal(expected, await Ids(query));

    // Equal ratings: higher potential first, then younger, then id.
    [Theory]
    [InlineData("", new[] { 1, 2, 7, 8, 9, 3, 4 })]
    [InlineData("sort=ovr&dir=asc", new[] { 4, 8, 9, 3, 7, 1, 2 })]
    [InlineData("sort=pot", new[] { 1, 2, 7, 3, 8, 9, 4 })]
    [InlineData("sort=age", new[] { 8, 9, 3, 7, 1, 2, 4 })]
    [InlineData("sort=name", new[] { 4, 2, 1, 7, 3, 8, 9 })]
    [InlineData("minOvr=75&maxAge=30", new[] { 1, 7, 8, 9, 3 })]
    [InlineData("pageSize=2&page=2", new[] { 7, 8 })]
    public async Task Sorting_and_paging(string query, int[] expected) => Assert.Equal(expected, await Ids(query));

    [Theory]
    [InlineData("/api/v1/players?sort=slug")]
    [InlineData("/api/v1/players?group=wing")]
    [InlineData("/api/v1/players?group=def&position=ST")]
    [InlineData("/api/v1/players?dir=up")]
    [InlineData("/api/v1/players?season=x")]
    [InlineData("/api/v1/players?pageSize=101")]
    [InlineData("/api/v1/players?pageSize=0")]
    [InlineData("/api/v1/players?page=102")]
    [InlineData("/api/v1/players?page=2147483647&pageSize=100")]
    [InlineData("/api/v1/players?page=abc")]
    [InlineData("/api/v1/clubs?page=0")]
    [InlineData("/api/v1/crawl/runs?limit=51")]
    public async Task Invalid_parameters_are_a_400_problem(string url)
    {
        var problem = await app.Json(url, HttpStatusCode.BadRequest);
        Assert.Equal(400, problem.GetProperty("status").GetInt32());
    }

    [Fact]
    public async Task Api_exposes_details_clubs_nations_and_crawls()
    {
        var player = await app.Json("/api/v1/players/fc26/1");
        Assert.Equal("https://fifaindex.com/players/1-kylian-mbappe/fc26", player.GetProperty("sourceUrl").GetString());
        Assert.Equal(1, player.GetProperty("history").GetArrayLength());
        Assert.Equal(181, (await app.Json("/api/v1/players/fifa21/6")).GetProperty("details").GetProperty("heightCm").GetInt32());

        var seasons = (await app.Json("/api/v1/seasons")).EnumerateArray().Select(s => s.GetProperty("season").GetString());
        Assert.Equal(["fc26", "fifa21"], seasons);
        var clubs = (await app.Json("/api/v1/clubs")).GetProperty("items").EnumerateArray()
            .ToDictionary(c => c.GetProperty("id").GetInt32(), c => c.GetProperty("bestPlayer").GetString());
        Assert.Equal(3, clubs.Count);
        Assert.Equal("Kylian Mbappé", clubs[243]);
        Assert.Equal("Olga Carmona", clubs[999]);
        Assert.Null(clubs[241]);
        Assert.Equal(2, (await app.Json("/api/v1/nations")).GetArrayLength());

        var status = await app.Json("/api/v1/crawl/status");
        Assert.False(status.GetProperty("schedule").GetProperty("enabled").GetBoolean());
        Assert.Equal(JsonValueKind.Null, status.GetProperty("current").ValueKind);
        Assert.Equal("rate_limited", (await app.Json("/api/v1/crawl/runs"))[0].GetProperty("reason").GetString());

        Assert.True((await app.Json("/openapi/v1.json")).GetProperty("paths").TryGetProperty("/api/v1/players", out _));
        await app.Json("/health");
        Assert.Equal("5s", await app.Scalar<string>("SELECT current_setting('statement_timeout') AS \"Value\""));
    }

    [Fact]
    public async Task Pages_render_in_spanish()
    {
        var list = await app.Html("/?q=&position=&nationId=&minOvr=&maxOvr=&minAge=&maxAge=&season=fc26");
        Assert.Contains("Kylian Mbappé", list, StringComparison.Ordinal);
        Assert.Contains("Agente libre", list, StringComparison.Ordinal);
        Assert.Contains("aria-sort=\"descending\"", list, StringComparison.Ordinal);
        Assert.Contains("FIFA 21", list, StringComparison.Ordinal);
        var second = await app.Html("/?pageSize=2&page=2");
        Assert.Contains("Página 2 de 4", second, StringComparison.Ordinal);
        Assert.Contains("<td class=\"num rank\">3</td>", second, StringComparison.Ordinal);
        Assert.Contains("<td class=\"num rank\">4</td>", second, StringComparison.Ordinal);
        Assert.Contains("Olga", second, StringComparison.Ordinal);
        Assert.DoesNotContain("Kylian", second, StringComparison.Ordinal);
        Assert.Contains("Sin resultados", await app.Html("/?q=nadie"), StringComparison.Ordinal);
        Assert.Contains("Revisa los filtros", await app.Html("/?minOvr=500", HttpStatusCode.BadRequest), StringComparison.Ordinal);
        Assert.Contains("Mejor: Olga Carmona", await app.Html("/clubes"), StringComparison.Ordinal);
        Assert.Contains("Kylian Mbappé", await app.Html("/clubes/243"), StringComparison.Ordinal);
        Assert.Contains("Ver en la fuente", await app.Html("/jugadores/fc26/1"), StringComparison.Ordinal);
        Assert.Contains("181 cm", await app.Html("/jugadores/fifa21/6"), StringComparison.Ordinal);
        Assert.Contains("Jugador no encontrado", await app.Html("/jugadores/fc26/999", HttpStatusCode.NotFound), StringComparison.Ordinal);
        await app.Html("/clubes/998", HttpStatusCode.NotFound);

        var crawl = await app.Html("/rastreo");
        Assert.Contains("desactivado", crawl, StringComparison.Ordinal);
        Assert.Contains("Frenado por el sitio", crawl, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Quick_filters_are_links_that_keep_the_others()
    {
        var page = await app.Html("/?season=fc26&group=def&maxAge=45&nationId=45&pageSize=1&sort=pot");
        Assert.Contains("aria-current=\"true\">Defensas</a>", page, StringComparison.Ordinal);
        var links = Regex.Matches(page, "href=\"(/\\?[^\"]*)\"").Select(m => m.Groups[1].Value).ToList();
        string[] kept = ["season=fc26", "group=def", "maxAge=45", "nationId=45", "sort=pot"];
        foreach (var added in new[] { "position=LB", "page=2", "dir=asc" })
        {
            var link = links.First(l => l.Contains(added, StringComparison.Ordinal));
            Assert.All(kept, k => Assert.Contains(k, link, StringComparison.Ordinal));
        }
        foreach (var chip in new[] { "Defensas", "Edad hasta 45", "Spain" })
            Assert.Contains($"aria-label=\"Quitar filtro {chip}\"", page, StringComparison.Ordinal);

        // Changing the type of position drops the exact position.
        var exact = await app.Html("/?group=def&position=LB");
        Assert.Matches("href=\"/\\?group=mid\"", exact);
    }

    [Theory]
    [InlineData("/", "Todas")]
    [InlineData("/?maxAge=20", "Hasta 20")]
    [InlineData("/?minAge=21&maxAge=24", "21-24")]
    [InlineData("/?minAge=30", "30 o más")]
    [InlineData("/?minAge=22&maxAge=27", "Personalizada")]
    public async Task Age_presets_show_which_one_applies(string url, string active)
    {
        var ages = Regex.Match(await app.Html(url), "<nav class=\"seg\" aria-label=\"Edad\">.*?</nav>", RegexOptions.Singleline).Value;
        Assert.Equal(active, Regex.Match(ages, "aria-current=\"true\">([^<]+)<").Groups[1].Value);
        Assert.Single(Regex.Matches(ages, "aria-current"));
    }

    [Fact]
    public async Task Players_without_rating_are_apart_and_counts_agree_in_number()
    {
        var list = await app.Html("/");
        Assert.DoesNotContain("Aaron Importado", list, StringComparison.Ordinal);
        Assert.Contains("7 jugadores", list, StringComparison.Ordinal);
        Assert.Contains("1 jugador sin valoración", list, StringComparison.Ordinal);
        Assert.Contains("Aaron Importado", await app.Html("/?unrated=true"), StringComparison.Ordinal);
        Assert.Contains("1 jugador ·", await app.Html("/?q=mbappe"), StringComparison.Ordinal);
        Assert.Contains("La posición no es del tipo elegido.", await app.Html("/?group=def&position=ST", HttpStatusCode.BadRequest), StringComparison.Ordinal);
    }

    [Fact]
    public async Task Unknown_urls_are_a_page_on_the_site_and_a_problem_on_the_api()
    {
        Assert.Contains("Página no encontrada", await app.Html("/no/existe", HttpStatusCode.NotFound), StringComparison.Ordinal);

        using var response = await app.Client.GetAsync(new Uri("/api/v1/nada", UriKind.Relative));
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal("application/problem+json", response.Content.Headers.ContentType?.MediaType);

        using var script = await app.Client.GetAsync(new Uri("/app.js", UriKind.Relative));
        Assert.Equal(HttpStatusCode.OK, script.StatusCode);
    }
}

public sealed class FailureTests(BrokenFixture app) : IClassFixture<BrokenFixture>
{
    [Fact]
    public async Task Failures_are_a_page_on_the_site_and_a_problem_on_the_api()
    {
        Assert.Contains("Algo falló", await app.Html("/rastreo", HttpStatusCode.InternalServerError), StringComparison.Ordinal);
        var problem = await app.Json("/api/v1/crawl/runs", HttpStatusCode.InternalServerError);
        Assert.Equal(500, problem.GetProperty("status").GetInt32());
    }
}

public sealed class EmptyDatabaseTests(EmptyFixture app) : IClassFixture<EmptyFixture>
{
    [Fact]
    public async Task Pages_and_api_explain_that_there_is_no_data()
    {
        Assert.Contains("Todavía no hay datos", await app.Html("/"), StringComparison.Ordinal);
        Assert.Contains("Todavía no hay datos", await app.Html("/clubes"), StringComparison.Ordinal);
        Assert.Contains("Todavía no se ha ejecutado", await app.Html("/rastreo"), StringComparison.Ordinal);
        Assert.Equal(0, (await app.Json("/api/v1/players")).GetProperty("total").GetInt32());
    }
}
