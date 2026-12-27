using Fifa.Web.Api;
using Fifa.Web.Data;
using Microsoft.AspNetCore.Mvc.RazorPages;

namespace Fifa.Web.Pages;

public sealed class RastreoModel(FifaDb db, IConfiguration configuration) : PageModel
{
    public CrawlSettings Schedule { get; } = CrawlSettings.From(configuration);
    public RunDto? Current { get; private set; }
    public IReadOnlyList<RunDto> Runs { get; private set; } = [];

    public async Task OnGetAsync(CancellationToken ct)
    {
        Current = await db.OpenRunAsync(ct);
        Runs = await db.RunsAsync(20, ct);
    }
}
