"""Random samples of official address points: the National Address Database and Los Angeles County."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import requests

from .providers import HEADERS

NAD = 'https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/Address_Points_from_National_Address_Database_view/FeatureServer/0'
LA_COUNTY = 'https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/eGIS_Addressing_ADDRESS_POINTSv2/FeatureServer/0'
EMPTY = {'', 'not stated', 'unknown', 'none', 'nan', 'null', '<null>'}


def _query(url: str, **params) -> dict:
  for attempt in range(5):
    try:
      r = requests.post(f'{url}/query', data={'f': 'json', **params}, headers=HEADERS, timeout=60)
      r.raise_for_status()
      body = r.json()
      if 'error' not in body:
        return body
    except (requests.RequestException, ValueError):
      if attempt == 4:
        raise
    time.sleep(5 * (attempt + 1))
  raise RuntimeError(f'no answer from {url}')


def _random_rows(url: str, fields: list[str], n: int, seed: int) -> pd.DataFrame:
  """Draw random object ids over the whole table, so every address point has the same chance."""
  stats = '[{"statisticType":"max","onStatisticField":"OBJECTID","outStatisticFieldName":"top"}]'
  top = int(_query(url, where='1=1', outStatistics=stats)['features'][0]['attributes']['top'])
  ids = np.unique(np.random.default_rng(seed).integers(1, top + 1, size=n))
  rows = []
  for start in range(0, len(ids), 100):
    body = _query(url, objectIds=','.join(map(str, ids[start:start + 100])), outFields=','.join(fields), outSR=4326, returnGeometry='true')
    rows += [f['attributes'] | {'lon': f['geometry']['x'], 'lat': f['geometry']['y']} for f in body['features'] if f.get('geometry')]
    time.sleep(0.2)
    if (start + 100) % 1000 == 0:
      print(f'{start + 100:,} of {len(ids):,} address points read', flush=True)
  return pd.DataFrame(rows)


def clean(values: pd.Series) -> pd.Series:
  text = values.fillna('').astype(str).str.strip().str.replace(r'\s+', ' ', regex=True)
  return text.where(~text.str.lower().isin(EMPTY), '')


def usable(df: pd.DataFrame) -> pd.DataFrame:
  """Keep rows that a person could type as an address: house number, street and a city or ZIP code."""
  has_number = df['number'].str.contains(r'\d', regex=True) & (df['number'] != '0')
  return df[has_number & (df['street_name'] != '') & ((df['city'] != '') | (df['zip'] != ''))].reset_index(drop=True)


def nad_sample(n: int = 10_000, seed: int = 1) -> tuple[pd.DataFrame, int]:
  """Random address points from the National Address Database. Also returns how many rows were drawn."""
  fields = ['OBJECTID', 'UUID', 'AddNo_Full', 'StNam_Full', 'Post_City', 'Inc_Muni', 'Census_Plc', 'Uninc_Comm', 'State', 'Zip_Code', 'Placement']
  raw = _random_rows(NAD, fields, n, seed)
  city = clean(raw['Post_City'])
  for other in ('Inc_Muni', 'Census_Plc', 'Uninc_Comm'):
    name = clean(raw[other])
    city = city.where(city != '', name.where(~name.str.contains('unincorporated', case=False), ''))
  out = pd.DataFrame({'id': raw['OBJECTID'].astype(str), 'uuid': raw['UUID'], 'number': clean(raw['AddNo_Full']), 'street_name': clean(raw['StNam_Full']), 'city': city,
                      'state': clean(raw['State']), 'zip': clean(raw['Zip_Code']).str[:5], 'placement': clean(raw['Placement']), 'lat': raw['lat'], 'lon': raw['lon']})
  out['street'] = out['number'] + ' ' + out['street_name']
  return usable(out), len(raw)


def la_county_sample(n: int = 5_000, seed: int = 1) -> tuple[pd.DataFrame, int]:
  """Random address points from Los Angeles County's address system (CAMS)."""
  fields = ['OBJECTID', 'Number', 'NumPrefix', 'NumSuffix', 'PreDirAbbr', 'PostTypeAbbr', 'FullName', 'ZipCode', 'PostComm1', 'Source']
  raw = _random_rows(LA_COUNTY, fields, n, seed)
  number = (clean(raw['NumPrefix']) + clean(raw['Number']) + ' ' + clean(raw['NumSuffix'])).str.strip()
  out = pd.DataFrame({'id': raw['OBJECTID'].astype(str), 'number': number, 'street_name': clean(raw['FullName']), 'city': clean(raw['PostComm1']), 'state': 'CA',
                      'zip': clean(raw['ZipCode']).str[:5], 'direction': clean(raw['PreDirAbbr']), 'street_type': clean(raw['PostTypeAbbr']), 'source': clean(raw['Source']),
                      'lat': raw['lat'], 'lon': raw['lon']})
  out['street'] = out['number'] + ' ' + out['street_name']
  return usable(out), len(raw)


def drop_parts(df: pd.DataFrame, change: str, seed: int = 1) -> pd.DataFrame:
  """The same addresses with one thing wrong, as they arrive in real files."""
  out = df.copy()
  if change == 'no ZIP code':
    out['zip'] = ''
  elif change == 'no city':
    out['city'] = ''
  elif change == 'no street type':
    out['street'] = [s[:-len(t) - 1] if t and s.endswith(' ' + t) else s for s, t in zip(out['street'], out['street_type'], strict=True)]
  elif change == 'no street direction':
    out['street'] = [s.replace(f' {d} ', ' ', 1) if d else s for s, d in zip(out['street'], out['direction'], strict=True)]
  elif change == 'typo in street name':
    rng = np.random.default_rng(seed)
    out['street'] = [swap_letters(s, rng) for s in out['street']]
  else:
    raise ValueError(f'unknown change: {change}')
  return out


def swap_letters(street: str, rng: np.random.Generator) -> str:
  """Swap two different neighboring letters inside the longest word of the street name."""
  words = street.split(' ')
  i = max(range(1, len(words)), key=lambda k: len(words[k]), default=0)
  word = words[i]
  spots = [k for k in range(1, len(word) - 1) if word[k].isalpha() and word[k + 1].isalpha() and word[k].lower() != word[k + 1].lower()]
  if i == 0 or not spots:
    return street
  k = int(rng.choice(spots))
  words[i] = word[:k] + word[k + 1] + word[k] + word[k + 2:]
  return ' '.join(words)
