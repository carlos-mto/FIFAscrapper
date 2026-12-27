using Fifa.Web.Api;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;

namespace Fifa.Web.Pages.Clubes;

public sealed class IndexModel(FifaDb db) : PageModel
{
    public IReadOnlyList<string> Seasons { get; private set; } = [];
    public string Season { get; private set; } = "";
    public string? Search { get; private set; }
    public PageOf<ClubRow>? Result { get; private set; }

    public async Task OnGetAsync([FromQuery] string? season, [FromQuery] string? q, [FromQuery(Name = "page")] int? number, CancellationToken ct)
    {
        Seasons = await db.SeasonsAsync(ct);
        if (Seasons.Count == 0) return;

        // Out-of-range values fall back to sensible ones: there is nothing to report here.
        Season = season is not null && Seasons.Contains(season) ? season : Seasons[0];
        Search = q is { Length: > 64 } ? q[..64] : q;
        var page = Math.Clamp(number ?? 1, 1, PlayerFilter.MaxOffset / PlayerFilter.DefaultPageSize + 1);
        Result = await db.ClubsAsync(Season, Search, page, ct);
    }
}
