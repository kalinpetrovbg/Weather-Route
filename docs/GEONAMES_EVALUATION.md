# P05 — Local GeoNames city search

## Design

The official GeoNames `cities500.zip` extract includes approximately 185,000
cities with more than 500 residents or administrative seats. It includes
coordinates, population, administrative codes, alternative spellings and IANA
timezones. The matching country/admin extracts add display labels.
Data is available under CC BY 4.0, including commercial use with attribution.
No GeoNames web-service account or API request quota is needed by this adapter.

- SQLite, standard-library Python; no database daemon, Docker, credentials or recurring subscription.
- Indexed, accent-insensitive and case-insensitive prefix/alias matching, exact names first and then population.
- Country-code filtering, duplicate-city elimination, valid coordinates/timezones, maximum 100 results.
- Source records retain canonical names; search accepts available aliases in multiple scripts. This does not guarantee English exonyms for every returned city, fuzzy spelling correction, addresses, or complete village coverage.
- Read-only request connections, bounded page cache; build is streaming, with a 512 MiB database cap and 768 MiB disk reserve. The previous database remains available until the new snapshot passes validation and is atomically installed.
- Database files are runtime data, not bundled in Web/Android or checked into Git. Keep the directory writable only by authorized deployment users; the service account needs read access.

## Import pilot (only after deployment preparation)

Use the existing EC2 instance and a directory on the root EBS volume, not
`/tmp` (which is a RAM-backed filesystem on this instance). Check free
space first. No additional AWS storage or services should be purchased.
The three downloads are the official sources. This step is operator-triggered;
there is no automatic scheduled fetch. Run with the service's deployment
user, and keep both the files and DB private to that account.

```bash
mkdir -p "$HOME/weatherroute-data"
chmod 700 "$HOME/weatherroute-data"
cd "$HOME/weatherroute-data"
df -h .
curl --fail --location --proto '=https' --max-time 180 --max-filesize 104857600 \
  -o cities500.zip https://download.geonames.org/export/dump/cities500.zip
curl --fail --location --proto '=https' --max-time 60 --max-filesize 5242880 \
  -o countryInfo.txt https://download.geonames.org/export/dump/countryInfo.txt
curl --fail --location --proto '=https' --max-time 60 --max-filesize 5242880 \
  -o admin1CodesASCII.txt https://download.geonames.org/export/dump/admin1CodesASCII.txt
```

From the Weather-Route repository checkout, with a current system Python and
IANA timezone database:

```bash
python3 -m server.providers.geonames_import \
  --cities "$HOME/weatherroute-data/cities500.zip" \
  --countries "$HOME/weatherroute-data/countryInfo.txt" \
  --admin1 "$HOME/weatherroute-data/admin1CodesASCII.txt" \
  --output "$HOME/weatherroute-data/cities.sqlite"
```

The default minimum of 100,000 accepted records guards against accidentally
importing an incomplete or wrong extract. Review skipped row counts. Record
download date, measured disk and memory use, country coverage and query quality.
Do not enable on Web/Android until the gateway and acceptance tests are ready.
The UI must retain visible GeoNames attribution/link and the CC BY 4.0 notice.
Exact device coordinates stay in the existing client-side consent flow.

## Benchmarks (synthetic, not from EC2 or the real extract)

Local fixture: 185,000 invented cities and 740,000 indexed aliases.
Observed 30,863,360 bytes (about 29.4 MiB) SQLite database, 2.85 s build,
0.98 ms median over 30 repeated selective prefix searches, 220 ms for a very
broad two-letter prefix, and peak process RSS 31,612 KiB. These are one run in a
development environment, not guarantees of production capacity or real-data
performance. Real alias counts and query distribution may differ materially.
The gateway must bound concurrent requests and enforce rate limits.

References:
- https://download.geonames.org/export/dump/readme.txt
- https://www.geonames.org/export/
- https://creativecommons.org/licenses/by/4.0/
