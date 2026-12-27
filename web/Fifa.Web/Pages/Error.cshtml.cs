using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;

namespace Fifa.Web.Pages;

/// <summary>Re-executed for errors of the site, whatever the method of the failed request.</summary>
[IgnoreAntiforgeryToken]
public sealed class ErrorModel : PageModel
{
    public string Title { get; private set; } = "";
    public string Detail { get; private set; } = "";

    public void OnGet(int code) => Show(code);

    public void OnPost(int code) => Show(code);

    private void Show(int code)
    {
        Response.StatusCode = code is >= 400 and < 600 ? code : StatusCodes.Status404NotFound;
        (Title, Detail) = Response.StatusCode switch
        {
            StatusCodes.Status404NotFound => ("Página no encontrada", "La dirección no existe."),
            >= 500 => ("Algo falló", "No se pudo atender la petición. Inténtalo de nuevo en un momento."),
            _ => ("Petición no válida", "La petición no se puede atender."),
        };
    }
}
