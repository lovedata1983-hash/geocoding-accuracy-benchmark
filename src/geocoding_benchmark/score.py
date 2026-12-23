"""Distances to the reference point and the numbers that describe a geocoder."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .providers import Match

EARTH_FEET = 3958.7613 * 5280
NEAR_FEET, FAR_FEET = 330, 5280 / 2  # about one city block, and half a mile


def distance_feet(lat1, lon1, lat2, lon2):
  a1, o1, a2, o2 = (np.radians(np.asarray(x, dtype=float)) for x in (lat1, lon1, lat2, lon2))
  s = np.sin((a2 - a1) / 2) ** 2 + np.cos(a1) * np.cos(a2) * np.sin((o2 - o1) / 2) ** 2
  return 2 * EARTH_FEET * np.arcsin(np.sqrt(s))


def house_number(text: str | None) -> str:
  found = re.match(r'\s*(\d+)', text or '')
  return found.group(1) if found else ''


def score(reference: pd.DataFrame, matches: list[Match]) -> pd.DataFrame:
  """One row per address. It holds the distance and flags, not the coordinates or the address text of the geocoder."""
  m = pd.DataFrame([vars(x) for x in matches], columns=list(Match.__annotations__)).rename(columns={'address': 'returned', 'latitude': 'g_lat', 'longitude': 'g_lon'})
  df = reference.merge(m, on='id', how='left', validate='one_to_one')
  df['matched'] = df['matched'].eq(True)
  df['feet'] = np.where(df['matched'], distance_feet(df['lat'], df['lon'], df['g_lat'].astype(float), df['g_lon'].astype(float)), np.nan)
  df['same_number'] = [bool(g) and house_number(a) == house_number(b) for a, b, g in zip(df['number'], df['returned'].fillna(''), df['matched'], strict=True)]
  return df.drop(columns=['g_lat', 'g_lon', 'returned'])


def interval(values: np.ndarray, statistic, seed: int = 1, rounds: int = 1000) -> tuple[float, float]:
  """95% bootstrap interval."""
  rng = np.random.default_rng(seed)
  draws = [statistic(values[rng.integers(0, len(values), len(values))]) for _ in range(rounds)]
  return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def summarize(scored: pd.DataFrame) -> dict:
  """near_share counts every address you sent, so a geocoder cannot look better by answering less."""
  feet = scored.loc[scored['matched'], 'feet'].to_numpy()
  near = (scored['feet'] <= NEAR_FEET).to_numpy()
  low, high = interval(near, np.mean)
  out = {'addresses': len(scored), 'match_rate': scored['matched'].mean(), 'near_share': near.mean(), 'near_low': low, 'near_high': high}
  if len(feet):
    out |= {'median_feet': np.median(feet), 'p90_feet': np.percentile(feet, 90), 'p95_feet': np.percentile(feet, 95), 'far_share_of_matches': (feet > FAR_FEET).mean()}
  return out
