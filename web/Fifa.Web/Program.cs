using System.Threading.RateLimiting;
using Fifa.Web.Api;
using Fifa.Web.Data;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.EntityFrameworkCore;
using Npgsql;

var builder = WebApplication.CreateBuilder(args);
var connection = builder.Configuration.GetConnectionString("Default");

// No SQL per request in the log, and the ephemeral key notices are expected.
builder.Logging.AddFilter("Microsoft.EntityFrameworkCore.Database.Command", LogLevel.Warning);
builder.Logging.AddFilter("Microsoft.AspNetCore.DataProtection", LogLevel.Error);

builder.Services.AddDbContext<FifaDb>(o => o
    .UseNpgsql(new NpgsqlConnectionStringBuilder(connection) { Options = "-c statement_timeout=5000" }.ConnectionString)
    .UseSnakeCaseNamingConvention());
builder.Services.AddRazorPages();
builder.Services.AddProblemDetails();
builder.Services.AddValidation();
builder.Services.AddOpenApi();
// Read-only site with GET forms: nothing needs keys that survive a restart, and the filesystem is read-only.
builder.Services.AddDataProtection().UseEphemeralDataProtectionProvider();
builder.Services.AddRateLimiter(o =>
{
    o.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    o.AddFixedWindowLimiter(Endpoints.RateLimit, w =>
    {
        w.PermitLimit = 300;
        w.Window = TimeSpan.FromMinutes(1);
    });
});

var app = builder.Build();

// The API answers errors with problem+json; everything else gets a page of the site.
static bool IsApi(HttpContext context) => context.Request.Path.StartsWithSegments("/api");
app.UseWhen(IsApi, api =>
{
    api.UseExceptionHandler();
    api.UseStatusCodePages();
});
app.UseWhen(context => !IsApi(context), site =>
{
    site.UseExceptionHandler("/error/500");
    site.UseStatusCodePagesWithReExecute("/error/{0}");
});
// After the error handlers, so that a re-executed request is routed and gets the headers again.
app.Use((context, next) =>
{
    var headers = context.Response.Headers;
    headers.ContentSecurityPolicy = "default-src 'none'; style-src 'self'; script-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'";
    headers.XContentTypeOptions = "nosniff";
    headers["Referrer-Policy"] = "no-referrer";
    return next(context);
});
app.UseRouting();
app.UseRateLimiter();

app.MapStaticAssets();
app.MapGet("/health", async (FifaDb db) =>
    await db.Database.CanConnectAsync() ? Results.Ok("ok") : Results.StatusCode(503));
app.MapOpenApi();
app.MapApi();
app.MapRazorPages();

// Before Run, so Kestrel only listens once the schema is ready.
await using (var scope = app.Services.CreateAsyncScope())
{
    var db = scope.ServiceProvider.GetRequiredService<FifaDb>();
    db.Database.SetConnectionString(connection); // no statement timeout for DDL
    await db.Database.MigrateAsync();
}

if (args.Contains("--migrate-only"))
    return;

await app.RunAsync();

public partial class Program;
