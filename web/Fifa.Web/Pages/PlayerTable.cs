using Fifa.Web.Api;

namespace Fifa.Web.Pages;

/// <summary>Model of the player table. Without a filter the columns are not sortable.</summary>
public sealed record PlayerTable(string Caption, IReadOnlyList<PlayerRow> Players, PlayerFilter? Filter = null, int FirstRank = 1);
