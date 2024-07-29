# FIFA Scraper

Scraper de jugadores de FIFA Index usando Python y Scrapy.

## Instalación

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Pipeline

Primero genera un CSV estructurado con URLs únicas:

```bash
python scrapper.py --season fifa21 --output players_urls.csv --db players.sqlite3
```

Después obtiene los detalles:

```bash
python details.py --season fifa21 --input players_urls.csv --output players_info.csv --db players.sqlite3
```

El estado principal queda en `players.sqlite3`. Los directorios `crawls/<season>/list`
y `crawls/<season>/details` permiten pausar y reanudar cada etapa.

Para repetir únicamente errores después de un bloqueo temporal:

```bash
python details.py --season fifa21 --db players.sqlite3 --retry-errors
```

Para probar una muestra pequeña:

```bash
python scrapper.py --season fifa21 --limit 10 --output players_urls_sample.csv
python details.py --input players_urls_sample.csv --limit 10 --output players_info_sample.csv
```

## Validación

```bash
pytest
ruff check .
```

`players_urls.csv` contiene `player_id`, `season` y `url`.
`players_info.csv` contiene esos campos más `name`, `height_cm`, `status`, `http_status`,
`attempts`, `last_error`, `next_retry_at` y `fetched_at`.

El scraper usa AutoThrottle conservador, respeta `robots.txt`, reintenta errores temporales,
pausa ante `403/429`, detiene el crawl después de bloqueos consecutivos y evita duplicados por ID.
