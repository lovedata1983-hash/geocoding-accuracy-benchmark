"""Geocoder adapters. Each one takes a table with id, street, city, state and zip and returns one Match per row.

Read the terms of a service before you run it. The table in the README links them.
"""
from __future__ import annotations

import csv
import io
import os
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import pandas as pd
import requests

HEADERS = {'User-Agent': 'geocoding-accuracy-benchmark/0.1'}
COLUMNS = ['id', 'street', 'city', 'state', 'zip']


@dataclass
class Match:
  id: str
  matched: bool
  latitude: float | None = None
  longitude: float | None = None
  address: str | None = None
  quality: str | None = None


def one_line(row) -> str:
  tail = ' '.join(x for x in (row.state, row.zip) if x)
  return ', '.join(x for x in (row.street, row.city, tail) if x)


def get(url: str, headers: dict | None = None, params: dict | None = None, tries: int = 4) -> dict | list:
  """GET with a wait and retry on 429 and server errors."""
  for attempt in range(tries):
    r = requests.get(url, params=params, headers=HEADERS | (headers or {}), timeout=30)
    if r.status_code != 429 and r.status_code < 500:
      r.raise_for_status()
      return r.json()
    if attempt < tries - 1:
      time.sleep(2 ** attempt)
  r.raise_for_status()
  raise RuntimeError('not reached')


class Census:
  """US Census Bureau batch geocoder. No key. Up to 10,000 addresses per file."""
  name = 'census'
  url = 'https://geocoding.geo.census.gov/geocoder/locations/addressbatch'

  def __init__(self, benchmark: str = 'Public_AR_Current', chunk: int = 1000):
    self.benchmark, self.chunk = benchmark, min(chunk, 10_000)

  def geocode(self, addresses: pd.DataFrame) -> list[Match]:
    out = []
    for start in range(0, len(addresses), self.chunk):
      out += self._batch(addresses.iloc[start:start + self.chunk])
    return out

  def _batch(self, part: pd.DataFrame, tries: int = 4) -> list[Match]:
    body = part[COLUMNS].to_csv(index=False, header=False)
    for attempt in range(tries):
      try:
        r = requests.post(self.url, files={'addressFile': ('addresses.csv', body, 'text/csv')}, data={'benchmark': self.benchmark}, headers=HEADERS, timeout=900)
        r.raise_for_status()
        rows = self.parse(r.text)
        missing = set(part['id']) - {m.id for m in rows}
        if missing:
          raise requests.RequestException(f'{len(missing)} rows missing from the answer')
        return rows
      except requests.RequestException:
        if attempt == tries - 1:
          raise
        time.sleep(15 * (attempt + 1))
    raise RuntimeError('not reached')

  @staticmethod
  def parse(text: str) -> list[Match]:
    out = []
    for row in csv.reader(io.StringIO(text)):
      if len(row) < 3:
        continue
      if row[2] != 'Match':
        out.append(Match(row[0], False, quality=row[2]))  # No_Match or Tie
        continue
      lon, lat = row[5].split(',')
      out.append(Match(row[0], True, float(lat), float(lon), row[4], row[3]))
    return out


class TomTom:
  """TomTom Geocoding API v2. Needs TOMTOM_API_KEY.

  Written from https://docs.tomtom.com/geocoding-api/documentation/tomtom-orbis-maps/v2/geocode. Clause 11.6.10 of the
  TomTom terms asks for written approval before you benchmark the API against similar products.
  """
  name = 'tomtom'
  url = 'https://api.tomtom.com/maps/orbis/places/geocode'

  def __init__(self, key: str | None = None, pause: float = 0.25):
    self.key, self.pause = key or os.environ.get('TOMTOM_API_KEY'), pause
    if not self.key:
      raise ValueError('set TOMTOM_API_KEY')

  def geocode(self, addresses: pd.DataFrame) -> list[Match]:
    out = []
    for row in addresses.itertuples():
      body = get(self.url, {'TomTom-Api-Version': '2', 'TomTom-Api-Key': self.key, 'Attributes': 'results(type,title,position)'},
                 {'query': one_line(row), 'countryCodesIso2': 'US', 'maxResults': 1})
      out.append(self.parse(row.id, body))
      time.sleep(self.pause)
    return out

  @staticmethod
  def parse(row_id: str, body: dict) -> Match:
    if not body.get('results'):
      return Match(row_id, False)
    best = body['results'][0]
    lon, lat = best['position']['coordinates'][:2]
    return Match(row_id, True, lat, lon, best.get('title'), best['type'])


class Nominatim:
  """Your own Nominatim server. The public one at openstreetmap.org is refused: its usage policy does not fit a benchmark."""
  name = 'nominatim'

  def __init__(self, base_url: str | None = None):
    self.base_url = (base_url or os.environ.get('NOMINATIM_URL') or '').rstrip('/')
    host = urlparse(self.base_url).hostname
    if not host:
      raise ValueError('set NOMINATIM_URL to your own server, for example http://localhost:8080')
    if host == 'openstreetmap.org' or host.endswith('.openstreetmap.org'):
      raise ValueError('the public Nominatim server is not meant for bulk geocoding: run your own')

  def geocode(self, addresses: pd.DataFrame) -> list[Match]:
    return [self.parse(row.id, get(f'{self.base_url}/search', params={'q': one_line(row), 'format': 'jsonv2', 'limit': 1, 'countrycodes': 'us'}))
            for row in addresses.itertuples()]

  @staticmethod
  def parse(row_id: str, body: list) -> Match:
    if not body:
      return Match(row_id, False)
    best = body[0]
    return Match(row_id, True, float(best['lat']), float(best['lon']), best.get('display_name'), best.get('addresstype') or best.get('type'))


class FromCsv:
  """Answers you already have from any geocoder: a CSV file with id, latitude, longitude and, if you have them, address and quality."""
  name = 'csv'

  def __init__(self, path: str | None = None):
    path = path or os.environ.get('GEOCODES_CSV')
    if not path:
      raise ValueError('set GEOCODES_CSV to the file with your answers')
    self.rows = pd.read_csv(path, dtype={'id': str}).set_index('id')

  def geocode(self, addresses: pd.DataFrame) -> list[Match]:
    out = []
    for i in addresses['id']:
      row = self.rows.loc[i] if i in self.rows.index else None
      if row is None or pd.isna(row['latitude']):
        out.append(Match(i, False))
      else:
        out.append(Match(i, True, float(row['latitude']), float(row['longitude']), row.get('address'), row.get('quality')))
    return out


PROVIDERS = {p.name: p for p in (Census, TomTom, Nominatim, FromCsv)}
