using System.Globalization;
using Microsoft.AspNetCore.WebUtilities;

namespace Fifa.Web.Pages;

/// <summary>Display helpers.</summary>
public static class Ui
{
    public const string None = "—";

    public static readonly (string? Key, string Label)[] Groups =
        [(null, "Todos"), ("gk", "Porteros"), ("def", "Defensas"), ("mid", "Medios"), ("att", "Delanteros")];

    public static readonly (int? Min, int? Max, string Label)[] Ages =
        [(null, null, "Todas"), (null, 20, "Hasta 20"), (21, 24, "21-24"), (25, 29, "25-29"), (30, null, "30 o más")];

    public static string Count(int count, string one, string many) => $"{Number(count)} {(count == 1 ? one : many)}";

    public static string Season(string season) =>
        season.StartsWith("fifa", StringComparison.Ordinal) ? $"FIFA {season[4..]}" : $"FC {season[2..]}";

    public static string Time(DateTimeOffset? time) =>
        time?.UtcDateTime.ToString("yyyy-MM-dd HH:mm 'UTC'", CultureInfo.InvariantCulture) ?? None;

    public static string Number(long value) => value.ToString("#,0", CultureInfo.GetCultureInfo("es-ES"));

    /// <summary>Rating band, drawn as a different shape so that it does not depend on colour.</summary>
    public static string Tier(short? rating) => rating switch { >= 80 => "high", >= 70 => "mid", _ => "low" };

    public static string Reason(string? reason) => reason switch
    {
        null => "En curso",
        "finished" => "Completado",
        "rate_limited" => "Frenado por el sitio (límite de peticiones)",
        "page_failed" => "Falló la descarga de una página",
        "parse_error" => "No se pudo leer una página (¿cambió el sitio?)",
        "incomplete_list" => "Lista incompleta: no se marcaron bajas",
        "shutdown" => "Detenido al apagar el contenedor",
        "interrupted" => "Interrumpido",
        _ => reason,
    };

    public static string Kind(string kind) => kind switch { "list" => "Lista", "details" => "Detalles", "sample" => "Muestra", _ => kind };

    public static string Trigger(string trigger) => trigger == "schedule" ? "Programado" : "Manual";

    /// <summary>The current URL with some parameters replaced; empty ones are dropped.</summary>
    public static string Link(HttpRequest request, params (string Key, string? Value)[] changes)
    {
        var query = request.Query
            .Where(q => !changes.Any(c => c.Key.Equals(q.Key, StringComparison.OrdinalIgnoreCase)))
            .Select(q => (q.Key, Value: (string?)q.Value.ToString()))
            .Concat(changes)
            .Where(q => !string.IsNullOrEmpty(q.Value));
        return QueryHelpers.AddQueryString(request.Path, query.Select(q => KeyValuePair.Create(q.Key, q.Value)));
    }
}
