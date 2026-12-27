"""Genera páginas de lista con el mismo marcado que el sitio."""

HEADERS = ["#", "Player", "Pos", "OVR ↓", "POT", "Age", "Club", "Nation"]


def row_html(player_id: int, season: str = "fc26", ovr: int = 80, club: bool = True) -> str:
    team = (
        f'<a href="/teams/7-club-siete/{season}"><span class="cell-label">Club Siete</span></a>'
        if club
        else '<span class="muted">Free Agent</span>'
    )
    return (
        f'<tr><td>{player_id}</td><td><a class="entity-link" '
        f'href="/players/{player_id}-jugador-{player_id}/{season}">'
        f'<span class="cell-label">Jugador {player_id}</span></a></td>'
        f'<td><span class="pos-tag">ST</span></td><td><strong>{ovr}</strong></td><td>90</td>'
        f"<td>25</td><td>{team}</td>"
        f'<td><a href="/nations/9-peru/{season}"><span class="cell-label">Peru</span></a></td></tr>'
    )


def page_html(ids, page=1, pages=1, total=None, season="fc26", ovr=None) -> str:
    """Página `page` de `pages` con los jugadores `ids`; `ovr` cambia notas sueltas."""
    head = "".join(f"<th>{name}</th>" for name in HEADERS)
    rows = "".join(row_html(i, season, (ovr or {}).get(i, 80)) for i in ids)
    following = f'<a href="/players/{season}?page={page + 1}">Next →</a>' if page < pages else ""
    return (
        f'<html><body><p class="page-subtitle">{total or len(ids)} · Search.</p>'
        f'<table class="players-table"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>'
        f'<nav class="pager"><span class="pager-info">{page} / {pages}</span>{following}</nav>'
        "</body></html>"
    )
