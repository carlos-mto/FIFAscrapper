using System.ComponentModel.DataAnnotations;

namespace Fifa.Web.Api;

/// <summary>Query string of the player list, shared by the API and the page.</summary>
public sealed class PlayerFilter : IValidatableObject
{
    public const int MaxOffset = 5000;
    public const int DefaultPageSize = 50;
    public const string SeasonPattern = "^(fifa|fc)[0-9]{2}$";

    /// <summary>Exact positions of each position type.</summary>
    public static readonly IReadOnlyDictionary<string, string[]> Groups = new Dictionary<string, string[]>
    {
        ["gk"] = ["GK"],
        ["def"] = ["SW", "RB", "RWB", "CB", "LB", "LWB"],
        ["mid"] = ["CDM", "CM", "CAM", "RM", "LM"],
        ["att"] = ["RW", "LW", "RF", "LF", "CF", "ST"],
    };

    [RegularExpression(SeasonPattern, ErrorMessage = "Temporada no válida.")]
    public string? Season { get; set; }

    [StringLength(64, ErrorMessage = "La búsqueda admite 64 caracteres como máximo.")]
    public string? Q { get; set; }

    [AllowedValues(null, "gk", "def", "mid", "att", ErrorMessage = "Tipo de posición no válido: gk, def, mid o att.")]
    public string? Group { get; set; }

    [RegularExpression("^[A-Z]{2,3}$", ErrorMessage = "Posición no válida.")]
    public string? Position { get; set; }

    [Range(1, int.MaxValue, ErrorMessage = "Club no válido.")]
    public int? ClubId { get; set; }

    [Range(1, int.MaxValue, ErrorMessage = "Nación no válida.")]
    public int? NationId { get; set; }

    [Range(1, 99, ErrorMessage = "La media mínima va de 1 a 99.")]
    public int? MinOvr { get; set; }

    [Range(1, 99, ErrorMessage = "La media máxima va de 1 a 99.")]
    public int? MaxOvr { get; set; }

    [Range(14, 70, ErrorMessage = "La edad mínima va de 14 a 70.")]
    public int? MinAge { get; set; }

    [Range(14, 70, ErrorMessage = "La edad máxima va de 14 a 70.")]
    public int? MaxAge { get; set; }

    public bool? IncludeRemoved { get; set; }

    /// <summary>Lists only the players without a rating; by default they are left out.</summary>
    public bool? Unrated { get; set; }

    [AllowedValues(null, "ovr", "pot", "age", "name", ErrorMessage = "Orden no válido: ovr, pot, age o name.")]
    public string? Sort { get; set; }

    [AllowedValues(null, "asc", "desc", ErrorMessage = "Dirección no válida: asc o desc.")]
    public string? Dir { get; set; }

    [Range(1, MaxOffset + 1, ErrorMessage = "Página fuera de rango. Afina los filtros.")]
    public int? Page { get; set; }

    [Range(1, 100, ErrorMessage = "El tamaño de página va de 1 a 100.")]
    public int? PageSize { get; set; }

    public IEnumerable<ValidationResult> Validate(ValidationContext validationContext)
    {
        if (Group is not null && Position is not null && Groups.TryGetValue(Group, out var positions) && !positions.Contains(Position))
            yield return new ValidationResult("La posición no es del tipo elegido.", [nameof(Position)]);
        if (((Page ?? 1) - 1L) * (PageSize ?? DefaultPageSize) > MaxOffset)
            yield return new ValidationResult($"Solo se puede paginar hasta {MaxOffset} resultados. Afina los filtros.", [nameof(Page)]);
    }
}
