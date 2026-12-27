using Fifa.Web.Api;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;

namespace Fifa.Web.Pages.Clubes;

public sealed class ClubModel(FifaDb db) : PageModel
{
    public string? Name { get; private set; }
    public string Season { get; private set; } = "";
    public PageOf<PlayerRow>? Squad { get; private set; }

    public async Task OnGetAsync(int id, [FromQuery] string? season, CancellationToken ct)
    {
        Name = await db.Clubs.Where(c => c.Id == id).Select(c => c.Name).FirstOrDefaultAsync(ct);
        if (Name is null)
        {
            Response.StatusCode = StatusCodes.Status404NotFound;
            return;
        }

        var seasons = await db.SeasonsAsync(ct);
        Season = season is not null && seasons.Contains(season) ? season : seasons.FirstOrDefault() ?? "";
        // A squad fits in one page.
        Squad = await db.PlayersAsync(new PlayerFilter { ClubId = id, PageSize = 100 }, Season, ct);
    }
}
