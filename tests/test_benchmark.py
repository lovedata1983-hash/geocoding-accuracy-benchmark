"""The scoring and the adapters, without internet. The TomTom and Nominatim answers are written from their documentation, they are not recorded calls."""
import numpy as np
import pandas as pd
import pytest

import geocoding_benchmark as gb
from geocoding_benchmark import providers
from geocoding_benchmark.reference import clean, swap_letters, usable

ADDRESSES = pd.DataFrame({'id': ['1', '2', '3'], 'number': ['100', '200', '300'], 'street': ['100 W 1st St', '200 N Spring St', '300 Main St'], 'city': 'Los Angeles', 'state': 'CA', 'zip': '90012',
                          'street_type': 'St', 'direction': ['W', 'N', ''], 'lat': [34.0, 34.0, 34.0], 'lon': [-118.0, -118.0, -118.0]})


def test_distance():
  assert gb.distance_feet(34, -118, 34 + 1 / 69.0934, -118) == pytest.approx(5280, rel=0.001)


def test_score_counts_misses_and_errors():
  matches = [gb.Match('1', True, 34.0001, -118.0, '100 W 1ST ST'), gb.Match('3', True, 34.1, -118.0, '301 MAIN ST'), gb.Match('2', False)]
  s = gb.score(ADDRESSES, matches)
  assert s['id'].tolist() == ['1', '2', '3'] and s['matched'].tolist() == [True, False, True] and s['same_number'].tolist() == [True, False, False]
  assert not {'g_lat', 'g_lon', 'returned'} & set(s.columns)  # nothing of the geocoder's answer is kept
  out = gb.summarize(s)
  assert out['match_rate'] == pytest.approx(2 / 3) and out['near_share'] == pytest.approx(1 / 3) and out['far_share_of_matches'] == 0.5


def test_no_match_at_all():
  assert gb.summarize(gb.score(ADDRESSES, [gb.Match(i, False) for i in '123']))['near_share'] == 0


def test_census_answer():
  text = ('"1","100 W 1st St, Los Angeles, CA, 90012","Match","Exact","100 W 1ST ST, LOS ANGELES, CA, 90012","-118.243,34.052","141","L"\n'
          '"2","200 N Spring St, Los Angeles, CA, 90012","Tie"\n"3","300 Main St, Los Angeles, CA, 90012","No_Match"\n')
  a, b, c = gb.Census.parse(text)
  assert (a.latitude, a.longitude, a.quality) == (34.052, -118.243, 'Exact') and (b.matched, b.quality) == (False, 'Tie') and not c.matched


def test_tomtom_request_and_answer(monkeypatch):
  sent = {}

  def fake(url, headers=None, params=None):
    sent.update(url=url, headers=headers, params=params)
    return {'results': [{'type': 'address', 'title': '100 West 1st Street, Los Angeles, CA 90012', 'position': {'type': 'Point', 'coordinates': [-118.2435, 34.0522]}}]}
  monkeypatch.setattr(providers, 'get', fake)
  first = gb.TomTom(key='k', pause=0).geocode(ADDRESSES)[0]
  assert (first.latitude, first.longitude, first.quality) == (34.0522, -118.2435, 'address')
  assert sent['url'] == 'https://api.tomtom.com/maps/orbis/places/geocode' and sent['headers']['TomTom-Api-Version'] == '2'
  assert sent['params'] == {'query': '300 Main St, Los Angeles, CA 90012', 'countryCodesIso2': 'US', 'maxResults': 1}
  assert not gb.TomTom.parse('1', {'results': []}).matched


def test_public_nominatim_is_refused():
  for url in ('https://nominatim.openstreetmap.org', 'http://nominatim.openstreetmap.org/'):
    with pytest.raises(ValueError, match='run your own'):
      gb.Nominatim(url)
  assert gb.Nominatim('http://localhost:8080/').base_url == 'http://localhost:8080'
  assert gb.Nominatim.parse('1', [{'lat': '34.05', 'lon': '-118.24', 'display_name': 'x', 'addresstype': 'building'}]).latitude == 34.05


def test_answers_from_a_file(tmp_path):
  path = tmp_path / 'answers.csv'
  path.write_text('id,latitude,longitude\n1,34.0,-118.0\n2,,\n')
  assert [m.matched for m in gb.FromCsv(str(path)).geocode(ADDRESSES)] == [True, False, False]


def test_broken_input():
  assert gb.drop_parts(ADDRESSES, 'no street type')['street'].tolist() == ['100 W 1st', '200 N Spring', '300 Main']
  assert gb.drop_parts(ADDRESSES, 'no street direction')['street'].tolist() == ['100 1st St', '200 Spring St', '300 Main St']
  typo = swap_letters('200 N Spring St', np.random.default_rng(1))
  assert typo != '200 N Spring St' and sorted(typo) == sorted('200 N Spring St') and typo.split()[0] == '200'
  assert swap_letters('200 5th', np.random.default_rng(1)) in ('200 5th', '200 5ht')


def test_cleaning():
  assert clean(pd.Series(['Not stated', None, ' A  B ', '<Null>'])).tolist() == ['', '', 'A B', '']
  df = pd.DataFrame({'number': ['1', '', '0', '5'], 'street_name': ['A', 'A', 'A', ''], 'city': 'X', 'zip': ''})
  assert len(usable(df)) == 1
