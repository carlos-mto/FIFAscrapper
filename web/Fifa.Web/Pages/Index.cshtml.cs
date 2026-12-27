using Fifa.Web.Api;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;

namespace Fifa.Web.Pages;

public sealed class IndexModel(FifaDb db) : PageModel
{
    public PlayerFilter Filter { get; private set; } = new();
    public IReadOnlyList<string> Seasons { get; private set; } = [];
    public string Season { get; private set; } = "";
    public IReadOnlyList<NamedDto> Nations { get; private set; } = [];
    public string? ClubName { get; private set; }
    public int Unrated { get; private set; }
    public PageOf<PlayerRow>? Result { get; private set; }

    public async Task OnGetAsync([FromQuery] PlayerFilter filter, CancellationToken ct)
    {
        Filter = filter;
        Seasons = await db.SeasonsAsync(ct);
        if (Seasons.Count == 0) return;

        Season = Seasons[0];
        if (!ModelState.IsValid)
        {
            Response.StatusCode = StatusCodes.Status400BadRequest;
            return;
        }

        Season = filter.Season ?? Season;
        Nations = await db.NationsAsync(Season, ct);
        if (filter.ClubId is { } club)
            ClubName = await db.Clubs.Where(c => c.Id == club).Select(c => c.Name).FirstOrDefaultAsync(ct);
        Result = await db.PlayersAsync(filter, Season, ct);
        if (filter.Unrated != true) Unrated = await db.UnratedAsync(filter, Season, ct);
    }
}
