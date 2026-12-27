using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Conventions;

namespace Fifa.Web.Data;

/// <summary>This schema is shared with the Python scraper, which writes it. Migrations here own all DDL.</summary>
public sealed class FifaDb(DbContextOptions<FifaDb> options) : DbContext(options)
{
    private const string SeasonCheck = "season ~ '^(fifa|fc)[0-9]{2}$'";

    public DbSet<CrawlRun> CrawlRuns => Set<CrawlRun>();
    public DbSet<Club> Clubs => Set<Club>();
    public DbSet<Nation> Nations => Set<Nation>();
    public DbSet<Player> Players => Set<Player>();
    public DbSet<PlayerRatingHistory> PlayerRatingHistory => Set<PlayerRatingHistory>();
    public DbSet<PlayerDetails> PlayerDetails => Set<PlayerDetails>();

    /// <summary>The SQL function created by the first migration.</summary>
    [DbFunction("f_unaccent", IsBuiltIn = true)]
    public static string Unaccent(string value) => throw new NotSupportedException();

    // Only the indexes of the shared schema, not one per foreign key.
    protected override void ConfigureConventions(ModelConfigurationBuilder configurationBuilder) =>
        configurationBuilder.Conventions.Remove<ForeignKeyIndexConvention>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<CrawlRun>(e =>
        {
            e.ToTable("crawl_runs", t =>
            {
                t.HasCheckConstraint("crawl_runs_season", SeasonCheck);
                t.HasCheckConstraint("crawl_runs_kind", "kind IN ('list','details','sample')");
                t.HasCheckConstraint("crawl_runs_triggered_by", "triggered_by IN ('schedule','manual')");
                t.HasCheckConstraint("crawl_runs_closed", "(finished_at IS NULL) = (reason IS NULL)");
            });
            e.Property(x => x.Id).UseIdentityAlwaysColumn();
            e.Property(x => x.StartedAt).HasDefaultValueSql("now()");
            e.Property(x => x.HeartbeatAt).HasDefaultValueSql("now()");
            e.Property(x => x.Attempts).HasDefaultValue((short)1);
            e.Property(x => x.PagesDone).HasDefaultValue(0);
            e.Property(x => x.PlayersSeen).HasDefaultValue(0);
            e.Property(x => x.PlayersNew).HasDefaultValue(0);
            e.Property(x => x.PlayersChanged).HasDefaultValue(0);
            e.Property(x => x.PlayersRemoved).HasDefaultValue(0);
            e.Property(x => x.DetailsOk).HasDefaultValue(0);
            e.Property(x => x.DetailsFailed).HasDefaultValue(0);
            e.HasIndex(x => new { x.Season, x.Kind, x.StartedAt }).HasDatabaseName("crawl_runs_lookup").IsDescending(false, false, true);
        });

        modelBuilder.Entity<Club>(e =>
        {
            e.ToTable("clubs");
            e.Property(x => x.Id).ValueGeneratedNever();
            e.Property(x => x.NameSearch).HasComputedColumnSql("f_unaccent(lower(name))", stored: true);
            e.Property(x => x.UpdatedAt).HasDefaultValueSql("now()");
        });

        modelBuilder.Entity<Nation>(e =>
        {
            e.ToTable("nations");
            e.Property(x => x.Id).ValueGeneratedNever();
            e.Property(x => x.UpdatedAt).HasDefaultValueSql("now()");
        });

        modelBuilder.Entity<Player>(e =>
        {
            e.ToTable("players", t =>
            {
                t.HasCheckConstraint("players_season", SeasonCheck);
                t.HasCheckConstraint("players_position", "position ~ '^[A-Z]{2,3}$'");
                t.HasCheckConstraint("players_ovr", "ovr BETWEEN 1 AND 99");
                t.HasCheckConstraint("players_pot", "pot BETWEEN 1 AND 99");
                t.HasCheckConstraint("players_age", "age BETWEEN 14 AND 70");
                t.HasCheckConstraint("players_listed_complete",
                    "last_seen_run_id IS NULL OR (position IS NOT NULL AND ovr IS NOT NULL AND pot IS NOT NULL " +
                    "AND age IS NOT NULL AND nation_id IS NOT NULL)");
            });
            e.HasKey(x => new { x.Season, x.PlayerId });
            e.Property(x => x.PlayerId).ValueGeneratedNever();
            e.Property(x => x.NameSearch).HasComputedColumnSql("f_unaccent(lower(name))", stored: true);
            e.Property(x => x.FirstSeenAt).HasDefaultValueSql("now()");
            e.HasOne(x => x.Club).WithMany().HasForeignKey(x => x.ClubId);
            e.HasOne(x => x.Nation).WithMany().HasForeignKey(x => x.NationId);
            e.HasOne<CrawlRun>().WithMany().HasForeignKey(x => x.LastSeenRunId);
            e.HasIndex(x => new { x.Season, x.ClubId }).HasDatabaseName("players_season_club");
            e.HasIndex(x => new { x.Season, x.NationId }).HasDatabaseName("players_season_nation");
        });

        modelBuilder.Entity<PlayerRatingHistory>(e =>
        {
            e.ToTable("player_rating_history");
            e.HasKey(x => new { x.Season, x.PlayerId, x.RunId });
            e.Property(x => x.ObservedAt).HasDefaultValueSql("now()");
            e.HasOne<Player>().WithMany().HasForeignKey(x => new { x.Season, x.PlayerId }).OnDelete(DeleteBehavior.Cascade);
            e.HasOne(x => x.Club).WithMany().HasForeignKey(x => x.ClubId);
            e.HasOne<CrawlRun>().WithMany().HasForeignKey(x => x.RunId).OnDelete(DeleteBehavior.NoAction);
        });

        modelBuilder.Entity<PlayerDetails>(e =>
        {
            e.ToTable("player_details", t =>
            {
                t.HasCheckConstraint("player_details_status",
                    "status IN ('pending','in_progress','ok','partial','error','rate_limited','parse_error')");
                t.HasCheckConstraint("player_details_height", "height_cm BETWEEN 120 AND 230");
                t.HasCheckConstraint("player_details_foot", "preferred_foot IN ('Left','Right')");
                t.HasCheckConstraint("player_details_skill_moves", "skill_moves BETWEEN 1 AND 5");
                t.HasCheckConstraint("player_details_weak_foot", "weak_foot BETWEEN 1 AND 5");
                t.HasCheckConstraint("player_details_intl_rep", "intl_rep BETWEEN 1 AND 5");
                t.HasCheckConstraint("player_details_ok_complete",
                    "status <> 'ok' OR (height_cm IS NOT NULL AND weight_kg IS NOT NULL " +
                    "AND preferred_foot IS NOT NULL AND skill_moves IS NOT NULL AND weak_foot IS NOT NULL " +
                    "AND face_stats IS NOT NULL AND attributes IS NOT NULL)");
            });
            e.HasKey(x => new { x.Season, x.PlayerId });
            e.Property(x => x.PlayerId).ValueGeneratedNever();
            e.Property(x => x.Status).HasDefaultValue("pending");
            e.Property(x => x.Attempts).HasDefaultValue(0);
            e.Property(x => x.FaceStats).HasColumnType("jsonb");
            e.Property(x => x.Attributes).HasColumnType("jsonb");
            e.Property(x => x.Playstyles).HasColumnType("jsonb");
            e.Property(x => x.Profile).HasColumnType("jsonb");
            e.HasOne<Player>().WithOne().HasForeignKey<PlayerDetails>(x => new { x.Season, x.PlayerId })
                .OnDelete(DeleteBehavior.Cascade);
            e.HasIndex(x => new { x.Season, x.Status, x.NextRetryAt }).HasDatabaseName("player_details_work");
        });
    }
}
