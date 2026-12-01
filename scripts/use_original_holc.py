"""
Replace each city's redlining polygons with Mapping Inequality's original HOLC area boundaries.

The earlier polygons were rebuilt from Mapping Inequality's census-tract crosswalk, so their edges
followed 2010 tract lines. This script takes the original georeferenced HOLC areas instead.

Input:  mappinginequality.json, Mapping Inequality's national GeoJSON
        https://dsl.richmond.edu/panorama/redlining/static/mappinginequality.json
        (Robert K. Nelson, LaDale Winling, et al., University of Richmond; CC BY-NC)
Output: data/cities/<slug>/redlining.geojson for every city in data/cities.json whose
        holcCities appear in the file.

Areas are matched by Mapping Inequality's area_id. Properties keep the names the map uses
(cat, res, com, ind, holc_grade ...).

Usage:  python scripts/use_original_holc.py --mi path/to/mappinginequality.json
"""

import argparse
import json
import os
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')


def props(p):
    grade = (p.get('grade') or '').strip() or None
    label = (p.get('label') or '').strip() or None
    return {'area_id': p.get('area_id'), 'city': p.get('city'), 'state': p.get('state'),
            'city_survey': p.get('city_survey'), 'cat': p.get('category'), 'grade': grade, 'label': label,
            'res': p.get('residential'), 'com': p.get('commercial'), 'ind': p.get('industrial'), 'holc_grade': grade}


def round_coords(c, nd=6):
    if isinstance(c[0], (int, float)):
        return [round(c[0], nd), round(c[1], nd)]
    return [round_coords(x, nd) for x in c]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mi', required=True)
    args = ap.parse_args()
    with open(args.mi, encoding='utf-8') as f:
        mi = json.load(f)['features']
    by_city = defaultdict(list)
    for ft in mi:
        p = ft['properties']
        if ft.get('geometry'):
            by_city[(p.get('city'), p.get('state'))].append(ft)

    with open(os.path.join(ROOT, 'data', 'cities.json'), encoding='utf-8') as f:
        cities = json.load(f)['cities']
    report = []
    for slug, cfg in cities.items():
        path = os.path.join(ROOT, 'data', 'cities', slug, 'redlining.geojson')
        if not os.path.exists(path):
            continue
        feats = [ft for name in cfg.get('holcCities') or [] for ft in by_city.get((name, cfg['state']), [])]
        if not feats:
            report.append((slug, 'no match in Mapping Inequality file; left unchanged'))
            continue
        with open(path, encoding='utf-8') as f:
            old = json.load(f)
        old_ids = {ft['properties'].get('area_id') for ft in old['features']}
        out = [{'type': 'Feature', 'properties': props(ft['properties']),
                'geometry': {'type': ft['geometry']['type'], 'coordinates': round_coords(ft['geometry']['coordinates'])}}
               for ft in feats]
        new_ids = {ft['properties']['area_id'] for ft in out}
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'type': 'FeatureCollection', 'features': out}, f)
        report.append((slug, f'{len(out)} areas (was {len(old_ids)}; added {len(new_ids - old_ids)}, dropped {len(old_ids - new_ids)})'))
    for slug, msg in report:
        print(f'{slug:28s} {msg}')


if __name__ == '__main__':
    main()
