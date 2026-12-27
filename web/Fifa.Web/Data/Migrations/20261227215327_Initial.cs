using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace Fifa.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class Initial : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                CREATE EXTENSION IF NOT EXISTS unaccent;
                CREATE EXTENSION IF NOT EXISTS pg_trgm;
                CREATE FUNCTION f_unaccent(text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
                    RETURN public.unaccent('public.unaccent'::regdictionary, $1);
                """);

            migrationBuilder.CreateTable(
                name: "clubs",
                columns: table => new
                {
                    id = table.Column<int>(type: "integer", nullable: false),
                    slug = table.Column<string>(type: "text", nullable: false),
                    name = table.Column<string>(type: "text", nullable: false),
                    name_search = table.Column<string>(type: "text", nullable: true, computedColumnSql: "f_unaccent(lower(name))", stored: true),
                    updated_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false, defaultValueSql: "now()")
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_clubs", x => x.id);
                });

            migrationBuilder.CreateTable(
                name: "crawl_runs",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityAlwaysColumn),
                    season = table.Column<string>(type: "text", nullable: false),
                    kind = table.Column<string>(type: "text", nullable: false),
                    triggered_by = table.Column<string>(type: "text", nullable: false),
                    started_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false, defaultValueSql: "now()"),
                    heartbeat_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false, defaultValueSql: "now()"),
                    finished_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true),
                    reason = table.Column<string>(type: "text", nullable: true),
                    error = table.Column<string>(type: "text", nullable: true),
                    attempts = table.Column<short>(type: "smallint", nullable: false, defaultValue: (short)1),
                    next_url = table.Column<string>(type: "text", nullable: true),
                    pages_done = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    pages_total = table.Column<int>(type: "integer", nullable: true),
                    declared_total = table.Column<int>(type: "integer", nullable: true),
                    players_seen = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    players_new = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    players_changed = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    players_removed = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    details_ok = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    details_failed = table.Column<int>(type: "integer", nullable: false, defaultValue: 0)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_crawl_runs", x => x.id);
                    table.CheckConstraint("crawl_runs_closed", "(finished_at IS NULL) = (reason IS NULL)");
                    table.CheckConstraint("crawl_runs_kind", "kind IN ('list','details','sample')");
                    table.CheckConstraint("crawl_runs_season", "season ~ '^(fifa|fc)[0-9]{2}$'");
                    table.CheckConstraint("crawl_runs_triggered_by", "triggered_by IN ('schedule','manual')");
                });

            migrationBuilder.CreateTable(
                name: "nations",
                columns: table => new
                {
                    id = table.Column<int>(type: "integer", nullable: false),
                    slug = table.Column<string>(type: "text", nullable: false),
                    name = table.Column<string>(type: "text", nullable: false),
                    updated_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false, defaultValueSql: "now()")
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_nations", x => x.id);
                });

            migrationBuilder.CreateTable(
                name: "players",
                columns: table => new
                {
                    season = table.Column<string>(type: "text", nullable: false),
                    player_id = table.Column<int>(type: "integer", nullable: false),
                    slug = table.Column<string>(type: "text", nullable: false),
                    name = table.Column<string>(type: "text", nullable: false),
                    name_search = table.Column<string>(type: "text", nullable: true, computedColumnSql: "f_unaccent(lower(name))", stored: true),
                    position = table.Column<string>(type: "text", nullable: true),
                    ovr = table.Column<short>(type: "smallint", nullable: true),
                    pot = table.Column<short>(type: "smallint", nullable: true),
                    age = table.Column<short>(type: "smallint", nullable: true),
                    club_id = table.Column<int>(type: "integer", nullable: true),
                    nation_id = table.Column<int>(type: "integer", nullable: true),
                    first_seen_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false, defaultValueSql: "now()"),
                    last_seen_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true),
                    last_seen_run_id = table.Column<long>(type: "bigint", nullable: true),
                    removed_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_players", x => new { x.season, x.player_id });
                    table.CheckConstraint("players_age", "age BETWEEN 14 AND 70");
                    table.CheckConstraint("players_listed_complete", "last_seen_run_id IS NULL OR (position IS NOT NULL AND ovr IS NOT NULL AND pot IS NOT NULL AND age IS NOT NULL AND nation_id IS NOT NULL)");
                    table.CheckConstraint("players_ovr", "ovr BETWEEN 1 AND 99");
                    table.CheckConstraint("players_position", "position ~ '^[A-Z]{2,3}$'");
                    table.CheckConstraint("players_pot", "pot BETWEEN 1 AND 99");
                    table.CheckConstraint("players_season", "season ~ '^(fifa|fc)[0-9]{2}$'");
                    table.ForeignKey(
                        name: "fk_players_clubs_club_id",
                        column: x => x.club_id,
                        principalTable: "clubs",
                        principalColumn: "id");
                    table.ForeignKey(
                        name: "fk_players_crawl_runs_last_seen_run_id",
                        column: x => x.last_seen_run_id,
                        principalTable: "crawl_runs",
                        principalColumn: "id");
                    table.ForeignKey(
                        name: "fk_players_nations_nation_id",
                        column: x => x.nation_id,
                        principalTable: "nations",
                        principalColumn: "id");
                });

            migrationBuilder.CreateTable(
                name: "player_details",
                columns: table => new
                {
                    season = table.Column<string>(type: "text", nullable: false),
                    player_id = table.Column<int>(type: "integer", nullable: false),
                    status = table.Column<string>(type: "text", nullable: false, defaultValue: "pending"),
                    attempts = table.Column<int>(type: "integer", nullable: false, defaultValue: 0),
                    http_status = table.Column<int>(type: "integer", nullable: true),
                    last_error = table.Column<string>(type: "text", nullable: true),
                    next_retry_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true),
                    fetched_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true),
                    height_cm = table.Column<short>(type: "smallint", nullable: true),
                    weight_kg = table.Column<short>(type: "smallint", nullable: true),
                    value_eur = table.Column<long>(type: "bigint", nullable: true),
                    wage_eur_week = table.Column<int>(type: "integer", nullable: true),
                    contract_until = table.Column<short>(type: "smallint", nullable: true),
                    preferred_foot = table.Column<string>(type: "text", nullable: true),
                    skill_moves = table.Column<short>(type: "smallint", nullable: true),
                    weak_foot = table.Column<short>(type: "smallint", nullable: true),
                    intl_rep = table.Column<short>(type: "smallint", nullable: true),
                    face_stats = table.Column<string>(type: "jsonb", nullable: true),
                    attributes = table.Column<string>(type: "jsonb", nullable: true),
                    playstyles = table.Column<string>(type: "jsonb", nullable: true),
                    profile = table.Column<string>(type: "jsonb", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_player_details", x => new { x.season, x.player_id });
                    table.CheckConstraint("player_details_foot", "preferred_foot IN ('Left','Right')");
                    table.CheckConstraint("player_details_height", "height_cm BETWEEN 120 AND 230");
                    table.CheckConstraint("player_details_intl_rep", "intl_rep BETWEEN 1 AND 5");
                    table.CheckConstraint("player_details_ok_complete", "status <> 'ok' OR (height_cm IS NOT NULL AND weight_kg IS NOT NULL AND preferred_foot IS NOT NULL AND skill_moves IS NOT NULL AND weak_foot IS NOT NULL AND face_stats IS NOT NULL AND attributes IS NOT NULL)");
                    table.CheckConstraint("player_details_skill_moves", "skill_moves BETWEEN 1 AND 5");
                    table.CheckConstraint("player_details_status", "status IN ('pending','in_progress','ok','partial','error','rate_limited','parse_error')");
                    table.CheckConstraint("player_details_weak_foot", "weak_foot BETWEEN 1 AND 5");
                    table.ForeignKey(
                        name: "fk_player_details_players_season_player_id",
                        columns: x => new { x.season, x.player_id },
                        principalTable: "players",
                        principalColumns: new[] { "season", "player_id" },
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "player_rating_history",
                columns: table => new
                {
                    season = table.Column<string>(type: "text", nullable: false),
                    player_id = table.Column<int>(type: "integer", nullable: false),
                    run_id = table.Column<long>(type: "bigint", nullable: false),
                    observed_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false, defaultValueSql: "now()"),
                    ovr = table.Column<short>(type: "smallint", nullable: false),
                    pot = table.Column<short>(type: "smallint", nullable: false),
                    club_id = table.Column<int>(type: "integer", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_player_rating_history", x => new { x.season, x.player_id, x.run_id });
                    table.ForeignKey(
                        name: "fk_player_rating_history_clubs_club_id",
                        column: x => x.club_id,
                        principalTable: "clubs",
                        principalColumn: "id");
                    table.ForeignKey(
                        name: "fk_player_rating_history_crawl_runs_run_id",
                        column: x => x.run_id,
                        principalTable: "crawl_runs",
                        principalColumn: "id");
                    table.ForeignKey(
                        name: "fk_player_rating_history_players_season_player_id",
                        columns: x => new { x.season, x.player_id },
                        principalTable: "players",
                        principalColumns: new[] { "season", "player_id" },
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "crawl_runs_lookup",
                table: "crawl_runs",
                columns: new[] { "season", "kind", "started_at" },
                descending: new[] { false, false, true });

            migrationBuilder.CreateIndex(
                name: "player_details_work",
                table: "player_details",
                columns: new[] { "season", "status", "next_retry_at" });

            migrationBuilder.CreateIndex(
                name: "players_season_club",
                table: "players",
                columns: new[] { "season", "club_id" });

            migrationBuilder.CreateIndex(
                name: "players_season_nation",
                table: "players",
                columns: new[] { "season", "nation_id" });

            // Not expressible in the model.
            migrationBuilder.Sql("""
                CREATE UNIQUE INDEX crawl_runs_one_open ON crawl_runs ((true)) WHERE finished_at IS NULL;
                CREATE INDEX players_season_ovr ON players (season, ovr DESC NULLS LAST, player_id);
                CREATE INDEX players_name_trgm ON players USING gin (name_search gin_trgm_ops);
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "player_details");

            migrationBuilder.DropTable(
                name: "player_rating_history");

            migrationBuilder.DropTable(
                name: "players");

            migrationBuilder.DropTable(
                name: "clubs");

            migrationBuilder.DropTable(
                name: "crawl_runs");

            migrationBuilder.DropTable(
                name: "nations");

            migrationBuilder.Sql("DROP FUNCTION f_unaccent(text);");
        }
    }
}
