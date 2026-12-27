# FIFA Scraper

Scraper de jugadores de FIFA Index usando Python y Scrapy.

## Docker

Muestra de 10 jugadores (los CSV y la base de datos quedan en `data/`):

```bash
docker compose up --build
```

El crawl completo tarda más de 27 horas:

```bash
LIMIT=0 docker compose up --build
```

`SEASON` cambia la temporada (por defecto `fifa21`). Los contenedores usan el usuario `1000:1000`;
si el tuyo es otro: `env UID=$(id -u) GID=$(id -g) docker compose up`.

Para reanudar después de una parada o un bloqueo, vuelve a ejecutar el mismo comando.

`docker compose up` también arranca el visor, así que el comando sigue en marcha al terminar el
crawl (`Ctrl+C` para salir).

Para repetir errores:

```bash
docker compose run --rm --no-deps details python /app/details.py --retry-errors
```

Para ejecutar los tests:

```bash
docker compose run --rm --no-deps -w /app urls pytest -p no:cacheprovider
```

## Ver los datos

```bash
docker compose up web
```

Abre http://localhost:8115: progreso del crawl, alturas y tabla de jugadores con buscador, en
solo lectura y accesible únicamente desde este equipo. `WEB_PORT` cambia el puerto.

## Instalación local

```bash
python -m venv .venv
```

Linux:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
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

El estado principal queda en `players.sqlite3`; vuelve a ejecutar un comando para reanudar.
`scrapper.py` recorre la lista desde el principio sin duplicar jugadores y `details.py` solo pide
los pendientes. `--jobdir` activa de forma opcional el directorio de estado de Scrapy.

Ambos terminan con código distinto de cero si el crawl no se completa.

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
