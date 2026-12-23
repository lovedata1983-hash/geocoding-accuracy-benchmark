"""Draw the samples, run one geocoder on them and write the results.

  python scripts/run.py                       # US Census Bureau geocoder, no key
  python scripts/run.py --provider nominatim  # your own server, from NOMINATIM_URL
"""
import argparse
import datetime
import json
import pathlib

import pandas as pd

import geocoding_benchmark as gb

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW, RESULTS = ROOT / 'data' / 'raw', ROOT / 'results'
CHANGES = ['no ZIP code', 'no city', 'no street type', 'no street direction', 'typo in street name']


def sample(name: str, n: int, seed: int) -> tuple[pd.DataFrame, int]:
  """Keep the sample on disk so every geocoder gets the same addresses."""
  path, meta = RAW / f'{name}_{n}_{seed}.parquet', RAW / f'{name}_{n}_{seed}.json'
  if not path.exists():
    df, drawn = (gb.nad_sample if name == 'national' else gb.la_county_sample)(n, seed)
    RAW.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps({'drawn': drawn}))
    df.to_parquet(path)
  return pd.read_parquet(path), json.loads(meta.read_text())['drawn']


def table(groups) -> pd.DataFrame:
  return pd.DataFrame([{'group': name} | gb.summarize(df) for name, df in groups if len(df)]).round(4)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--provider', choices=sorted(gb.PROVIDERS), default='census')
  ap.add_argument('--national', type=int, default=10_000, help='address points to draw from the National Address Database')
  ap.add_argument('--los-angeles', type=int, default=5_000, help='address points to draw from Los Angeles County')
  ap.add_argument('--seed', type=int, default=1)
  args = ap.parse_args()
  geocoder = gb.PROVIDERS[args.provider]()
  full = args.national == 10_000 and args.los_angeles == 5_000
  out = (RESULTS if full else ROOT / 'data' / 'out') / args.provider  # a quick look does not overwrite the full results
  out.mkdir(parents=True, exist_ok=True)

  us, us_drawn = sample('national', args.national, args.seed)
  la, la_drawn = sample('los_angeles', args.los_angeles, args.seed)
  us_scored, la_scored = gb.score(us, geocoder.geocode(us)), gb.score(la, geocoder.geocode(la))
  table([('United States', us_scored), ('Los Angeles County', la_scored)]).to_csv(out / 'overall.csv', index=False)
  by_placement = us_scored.assign(placement=us_scored['placement'].replace('', 'not stated')).groupby('placement')
  table(sorted(by_placement, key=lambda g: -len(g[1]))).to_csv(out / 'national_by_reference_placement.csv', index=False)
  table(sorted(us_scored.groupby('state'), key=lambda g: -len(g[1]))).to_csv(out / 'national_by_state.csv', index=False)
  table(list(us_scored[us_scored['matched']].groupby('quality'))).to_csv(out / 'national_by_match_type.csv', index=False)
  us_scored[['id', 'uuid', 'state', 'placement', 'matched', 'quality', 'same_number', 'feet']].round(0).to_csv(out / 'national_rows.csv', index=False)

  rows = []
  for change in CHANGES:
    changed = gb.drop_parts(la, change, args.seed)
    touched = (changed[['street', 'city', 'zip']] != la[['street', 'city', 'zip']]).any(axis=1)
    part = changed[touched].reset_index(drop=True)
    before = la_scored[la_scored['id'].isin(part['id'])]
    rows.append({'change': change} | gb.summarize(gb.score(part, geocoder.geocode(part))) | {'near_share_before': gb.summarize(before)['near_share']})
  pd.DataFrame(rows).round(4).to_csv(out / 'los_angeles_broken_input.csv', index=False)
  (out / 'run.json').write_text(json.dumps({
    'provider': args.provider, 'date': datetime.date.today().isoformat(), 'seed': args.seed, 'national_drawn': us_drawn, 'national_used': len(us),
    'los_angeles_drawn': la_drawn, 'los_angeles_used': len(la), 'near_feet': 330}, indent=2) + '\n')
  print((out / 'overall.csv').read_text())


if __name__ == '__main__':
  main()
