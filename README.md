# MTO FIFA

Web y API de jugadores de FIFA y EA Sports FC, en .NET 10 y PostgreSQL. Un scraper en Python
(Scrapy) lee la lista de jugadores de [FIFA Index](https://fifaindex.com).

> **Uso personal.** Los términos de FIFA Index no permiten scrapers ni uso comercial sin su
> permiso. Por eso el rastreo automático viene apagado, todo escucha solo en `127.0.0.1` y no se
> copian imágenes ni se ofrece una exportación masiva. Pide permiso antes de publicar los datos.

## Arrancar

```bash
docker compose up -d --build
```

- Web: <http://localhost:8115>
- API: <http://localhost:8115/api/v1/players> (`/seasons`, `/clubs`, `/nations`, `/crawl/status`…)
- OpenAPI: <http://localhost:8115/openapi/v1.json>

Esto no descarga nada del sitio. La configuración está en `.env.example`; cópialo a `.env` para
cambiarla.

## Rastrear

A mano, una temporada (unas 490 páginas, 40 minutos o más):

```bash
docker compose run --rm scraper python crawl.py --season fc26
```

Con `--limit 100` se baja solo una muestra. Desde la edición 24 las temporadas se llaman `fc24`,
`fc25`…; las anteriores, `fifa21`, `fifa22`…

Para que se actualice solo, pon `CRAWL_ENABLED=1` en `.env` y repite `docker compose up -d`. Rastrea
`CRAWL_SEASONS` de una en una, cada 7 días como mínimo.

El scraper hace una petición cada 5 segundos, respeta `robots.txt` y se detiene si el sitio lo
bloquea. Si se corta, continúa donde iba durante las 24 horas siguientes. Si la página cambia de
formato, para sin guardar datos dudosos. El resultado de cada rastreo se ve en `/rastreo`.

## Datos

```bash
docker compose run --rm migrate    # importa una vez data/players.sqlite3 (versión anterior)
docker compose run --rm backup     # copia de seguridad en backups/
```

Los datos viven en el volumen `pgdata`; `docker compose down -v` los borra.

## Tests

```bash
docker compose --profile test run --rm --build web-tests
docker compose --profile test run --rm --build scraper-tests
```

## Estructura

- `web/`: web y API. Sus migraciones de EF Core son las dueñas del esquema.
- `scraper/`: `crawl.py` (rastreo), `scheduler.py` (programación), `parsing.py` (lectura de la
  página) y `store.py` (PostgreSQL).
- `data/`: datos de la versión anterior, en SQLite y CSV.
