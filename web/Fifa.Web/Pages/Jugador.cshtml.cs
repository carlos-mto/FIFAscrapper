using Fifa.Web.Api;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Mvc.RazorPages;

namespace Fifa.Web.Pages;

public sealed class JugadorModel(FifaDb db) : PageModel
{
    public PlayerProfile? Profile { get; private set; }

    public async Task OnGetAsync(string season, int id, CancellationToken ct)
    {
        Profile = await db.PlayerAsync(season, id, ct);
        if (Profile is null) Response.StatusCode = StatusCodes.Status404NotFound;
    }
}
