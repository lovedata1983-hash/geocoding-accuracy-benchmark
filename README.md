# Geocoding accuracy benchmark: how far is a geocoder from the official address point?

Geocoding accuracy has two parts: how many addresses a geocoder finds and how far its points are from the real place. This repository measures both against official address points in the United States. It comes with a full run on the free US Census Bureau geocoder and you can run the same test on your own.

Results for the Census geocoder on December 16, 2026, on random address points:

| | United States | Los Angeles County |
|:--|--:|--:|
| Addresses tested | 9,869 | 4,990 |
| Found | 91.0% | 98.5% |
| Found within 330 feet (about one city block) | 70.5% | 92.6% |
| Median error when found | 157 feet | 117 feet |
| 90% of the errors are under | 605 feet | 265 feet |
| Found, but more than half a mile off | 1.4% | 0.3% |

The third row, found within 330 feet, counts every address we sent. A geocoder cannot improve it by leaving hard addresses out. Its 95% intervals are 69.6% to 71.4% and 91.9% to 93.4%.

## Who is this for?

Data engineers and data scientists who have to choose a geocoder or check the one they use. Use it to:

- Measure match rate and error in feet on official address points
- See what a geocoder does with a misspelled or incomplete address
- Score a geocoder you already use from a CSV file

## Is the Census geocoder accurate enough?

- **For counting customers per census tract or ZIP code, usually yes.** Half of the points are within 157 feet.
- **For choosing a building, a parcel or a side of the street, no.** The geocoder estimates the point along the street from the house number. Only 7% of its points were within 50 feet of the address point.
- **It depends on the place.** In Alabama 54% of the addresses were found within 330 feet, in Illinois 81%. Test your own area first.

Use the match type as a first filter. Matches marked `Exact` were more than half a mile off in 0.8% of the cases, `Non_Exact` ones in 5.4%.

## What happens when the address has a mistake?

We changed one thing in the Los Angeles addresses and sent them again. Each row compares the same addresses before and after.

| Change | Addresses | Within 330 feet before | After |
|:--|--:|--:|--:|
| No city | 4,990 | 92.6% | 92.6% |
| No ZIP code | 4,990 | 92.6% | 92.4% |
| No street type (Main instead of Main St) | 4,801 | 93.4% | 90.5% |
| Two letters swapped in the street name | 4,977 | 92.6% | 83.1% |
| No street direction (Spring St instead of N Spring St) | 1,668 | 92.1% | 78.7% |

A missing city or ZIP code hardly matters as long as the other one is there. A missing direction costs the most, so keep N, S, E and W when you clean your data.

## Run it

```bash
git clone https://github.com/lovedata1983-hash/geocoding-accuracy-benchmark.git && cd geocoding-accuracy-benchmark
pip install -e .
python scripts/run.py
```

This draws new samples, geocodes about 36,000 addresses with the Census Bureau and writes `results/census/`. It took about 15 minutes. For a quick look use `--national 500 --los-angeles 300`, which writes to `data/out/`.

Test your own addresses or another geocoder:

```python
import geocoding_benchmark as gb

reference, _ = gb.nad_sample(1000, seed=7)          # or your own table: id, number, street, city, state, zip, lat, lon
scored = gb.score(reference, gb.Census().geocode(reference))
gb.summarize(scored)
```

## Which geocoders can I test?

| `--provider` | What you need | State |
|:--|:--|:--|
| `census` | Nothing | Full run in `results/census` |
| `nominatim` | Your own server in `NOMINATIM_URL` | Adapter only, no results |
| `tomtom` | `TOMTOM_API_KEY` | Adapter written from the [documentation](https://docs.tomtom.com/geocoding-api/documentation/tomtom-orbis-maps/v2/geocode?utm_source=github&utm_medium=referral&utm_content=geocoding-accuracy-benchmark), no results |
| `csv` | A file with answers you already have, in `GEOCODES_CSV` | Works with any geocoder |

### Read the terms first

A benchmark sends many addresses and publishes a judgment. Not every service allows that. What we read on December 16, 2026:

| Service | What the terms say |
|:--|:--|
| [US Census Bureau](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html) | Has a batch service for up to 10,000 addresses per file |
| [Public Nominatim server](https://operations.osmfoundation.org/policies/nominatim/) | At most 1 request per second and bulk geocoding is discouraged. The adapter refuses this server |
| [TomTom](https://docs.tomtom.com/legal/terms-and-conditions?utm_source=github&utm_medium=referral&utm_content=geocoding-accuracy-benchmark) | Comparing or benchmarking with similar products needs TomTom's written approval (clause 11.6.10). Storing answers is limited (clause 11.4) |
| [Google Maps Platform](https://cloud.google.com/maps-platform/terms) | A published test must include everything needed to repeat it. Storing answers is limited |

This is a summary, not legal advice. For every provider the harness saves distances and flags only, not the coordinates or address texts it received.

## Method

1. **Draw.** Random object numbers over the whole [National Address Database](https://www.transportation.gov/gis/national-address-database) of the US Department of Transportation (99 million points), so every point has the same chance. The second sample does the same with the [address points of Los Angeles County](https://www.arcgis.com/home/item.html?id=ed1937ab15214b5d937ef4fe4cb55f44). The county is not among the partners of the national database.
2. **Keep** the rows with a house number, a street and a city or ZIP code: 9,869 of 9,998 and 4,990 of 4,991.
3. **Geocode** street, city, state and ZIP code as they are in the source, without cleaning.
4. **Measure** the straight distance between the two points and give 95% bootstrap intervals.

## Limits

- **The reference is not perfect.** Some address points are in the middle of a parcel or at the driveway, and 71% of the national sample does not say which. Some of the largest errors may be wrong reference points: the worst one is 17 miles off with an `Exact` match.
- **The national sample covers only places that share their data.** Large areas are missing, most of Los Angeles County among them. Do not read it as all US addresses.
- **These are clean addresses from official files.** Addresses typed by customers will do worse. The table with mistakes gives an idea.
- **One geocoder, one day.** The Census Bureau updates its address ranges. These numbers say nothing about other geocoders.
- **Street addresses only.** Places, businesses and intersections were not tested.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The code is under the Apache License 2.0. For the data see [DATA_LICENSE.md](DATA_LICENSE.md).

## Function reference

| Name | What it does |
|:--|:--|
| `Census` | The US Census Bureau batch geocoder. No key. |
| `TomTom` | The TomTom Geocoding API v2. Needs a key. |
| `Nominatim` | Your own Nominatim server. The public server is refused, because its policy does not allow a benchmark. |
| `FromCsv` | Answers you already have from any geocoder: a CSV file with id, latitude, longitude and, if you have them, address and quality. |
| `nad_sample` | Random address points from the National Address Database. |
| `la_county_sample` | Random address points from Los Angeles County's address system (CAMS). |
| `drop_parts` | The same addresses with one thing wrong, as they arrive in real files. |
| `score` | One row per address, with the distance in feet and what went wrong. |
| `summarize` | Match rate, share within 330 feet and median error for a run. |

## Documentation and related resources

- [US Census geocoder API](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)
- [National Address Database](https://www.transportation.gov/gis/national-address-database)
- [TomTom Geocoding API](https://docs.tomtom.com/geocoding-api/documentation/tomtom-orbis-maps/v2/geocode?utm_source=github&utm_medium=referral&utm_content=geocoding-accuracy-benchmark)
- [awesome-traffic-data: where to get traffic, crash and flow data](https://github.com/lovedata1983-hash/awesome-traffic-data)
- [drive-time-trade-areas: trade areas in minutes, with the residents and jobs inside](https://github.com/lovedata1983-hash/drive-time-trade-areas)
- [TomTom example notebooks for traffic and map data](https://github.com/tomtom-international/tomtom-data-examples)
