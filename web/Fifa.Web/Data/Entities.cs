namespace Fifa.Web.Data;

public sealed class CrawlRun
{
    public long Id { get; set; }
    public required string Season { get; set; }
    public required string Kind { get; set; }
    public required string TriggeredBy { get; set; }
    public DateTimeOffset StartedAt { get; set; }
    public DateTimeOffset HeartbeatAt { get; set; }
    public DateTimeOffset? FinishedAt { get; set; }
    public string? Reason { get; set; }
    public string? Error { get; set; }
    public short Attempts { get; set; }
    public string? NextUrl { get; set; }
    public int PagesDone { get; set; }
    public int? PagesTotal { get; set; }
    public int? DeclaredTotal { get; set; }
    public int PlayersSeen { get; set; }
    public int PlayersNew { get; set; }
    public int PlayersChanged { get; set; }
    public int PlayersRemoved { get; set; }
    public int DetailsOk { get; set; }
    public int DetailsFailed { get; set; }
}

public sealed class Club
{
    public int Id { get; set; }
    public required string Slug { get; set; }
    public required string Name { get; set; }
    public string? NameSearch { get; private set; }
    public DateTimeOffset UpdatedAt { get; set; }
}

public sealed class Nation
{
    public int Id { get; set; }
    public required string Slug { get; set; }
    public required string Name { get; set; }
    public DateTimeOffset UpdatedAt { get; set; }
}

public sealed class Player
{
    public required string Season { get; set; }
    public int PlayerId { get; set; }
    public required string Slug { get; set; }
    public required string Name { get; set; }
    public string? NameSearch { get; private set; }
    public string? Position { get; set; }
    public short? Ovr { get; set; }
    public short? Pot { get; set; }
    public short? Age { get; set; }
    public int? ClubId { get; set; }
    public int? NationId { get; set; }
    public DateTimeOffset FirstSeenAt { get; set; }
    public DateTimeOffset? LastSeenAt { get; set; }
    public long? LastSeenRunId { get; set; }
    public DateTimeOffset? RemovedAt { get; set; }
    public Club? Club { get; set; }
    public Nation? Nation { get; set; }
}

public sealed class PlayerRatingHistory
{
    public required string Season { get; set; }
    public int PlayerId { get; set; }
    public long RunId { get; set; }
    public DateTimeOffset ObservedAt { get; set; }
    public short Ovr { get; set; }
    public short Pot { get; set; }
    public int? ClubId { get; set; }
    public Club? Club { get; set; }
}

public sealed class PlayerDetails
{
    public required string Season { get; set; }
    public int PlayerId { get; set; }
    public string Status { get; set; } = "pending";
    public int Attempts { get; set; }
    public int? HttpStatus { get; set; }
    public string? LastError { get; set; }
    public DateTimeOffset? NextRetryAt { get; set; }
    public DateTimeOffset? FetchedAt { get; set; }
    public short? HeightCm { get; set; }
    public short? WeightKg { get; set; }
    public long? ValueEur { get; set; }
    public int? WageEurWeek { get; set; }
    public short? ContractUntil { get; set; }
    public string? PreferredFoot { get; set; }
    public short? SkillMoves { get; set; }
    public short? WeakFoot { get; set; }
    public short? IntlRep { get; set; }
    public string? FaceStats { get; set; }
    public string? Attributes { get; set; }
    public string? Playstyles { get; set; }
    public string? Profile { get; set; }
}
