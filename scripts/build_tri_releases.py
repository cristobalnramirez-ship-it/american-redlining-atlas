"""
Rebuild every city's toxic-release layer (data/cities/<slug>/tri_sites.geojson) from the EPA
Toxics Release Inventory national Basic Data File, with release amounts.

Input:  TRI Basic Data File, all U.S. facilities, one reporting year (CSV), e.g. 2024:
        https://data.epa.gov/efservice/downloads/tri/mv_tri_basic_download/2024_US/csv
        (one row per facility x chemical; field notes at
        https://www.epa.gov/toxics-release-inventory-tri-program/tri-basic-data-files-calendar-years-1987-present)
Output: one point per facility that reported for that year and lies inside the city's map area
        (the "bbox" in data/cities.json), for each of the cities.

This replaces the earlier layer built from the TRI facility registry, which listed every facility
ever registered in the city's counties (including closed ones) with locations only.

Per facility (same fields and rules as the Houston and Brownsville maps):
  air_lb             on-site air releases (fugitive + stack), pounds
  carcinogen_air_lb  the part of air_lb from chemicals TRI flags as OSHA carcinogens
  total_lb           total releases (on-site plus transfers off-site for disposal), pounds
  n_chemicals        chemicals reported
  top_chemicals      up to three chemicals with the largest air releases
  dioxin_g           dioxin and dioxin-like compounds, which TRI reports in grams, kept separate

Usage:  python build_tri_releases.py path/to/tri_2024_us.csv
"""

import csv
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data')


def num(v):
    try:
        return float(v) if v not in ('', None) else 0.0
    except ValueError:
        return 0.0


def short(name):
    n = name.title() if name.isupper() else name
    if ' (' in n and len(n.split(' (', 1)[1]) > 25:
        n = n.split(' (', 1)[0]
    return n


def col(header, name):
    for i, h in enumerate(header):
        if h.split('. ', 1)[-1].strip().upper() == name:
            return i
    raise SystemExit(f'column not found: {name}')


def read_facilities(path):
    with open(path, encoding='utf-8-sig', errors='replace', newline='') as f:
        r = csv.reader(f)
        h = next(r)
        c = {k: col(h, k) for k in ['YEAR', 'TRIFD', 'FACILITY NAME', 'STREET ADDRESS', 'CITY', 'ST', 'ZIP',
                                     'LATITUDE', 'LONGITUDE', 'STANDARD PARENT CO NAME', 'INDUSTRY SECTOR',
                                     'CHEMICAL', 'CARCINOGEN', 'UNIT OF MEASURE', '5.1 - FUGITIVE AIR',
                                     '5.2 - STACK AIR', 'TOTAL RELEASES']}
        fac, chem_air, years = {}, defaultdict(lambda: defaultdict(float)), set()
        for row in r:
            years.add(row[c['YEAR']])
            fid = row[c['TRIFD']]
            d = fac.setdefault(fid, {
                'tri_facility_id': fid, 'facility_name': row[c['FACILITY NAME']].strip(),
                'address': f"{row[c['STREET ADDRESS']].strip()}, {row[c['CITY']].strip().title()}, {row[c['ST']].strip()} {row[c['ZIP']].strip()}",
                'parent': row[c['STANDARD PARENT CO NAME']].strip() or None,
                'industry': row[c['INDUSTRY SECTOR']].strip() or None,
                'lat': num(row[c['LATITUDE']]), 'lon': num(row[c['LONGITUDE']]),
                'air_lb': 0.0, 'carcinogen_air_lb': 0.0, 'total_lb': 0.0, 'dioxin_g': 0.0, 'chems': set()})
            air = num(row[c['5.1 - FUGITIVE AIR']]) + num(row[c['5.2 - STACK AIR']])
            chem = row[c['CHEMICAL']].strip()
            d['chems'].add(chem)
            if row[c['UNIT OF MEASURE']].strip().lower().startswith('gram'):
                d['dioxin_g'] += num(row[c['TOTAL RELEASES']])
                continue
            d['air_lb'] += air
            d['total_lb'] += num(row[c['TOTAL RELEASES']])
            if row[c['CARCINOGEN']].strip().upper() == 'YES':
                d['carcinogen_air_lb'] += air
            chem_air[fid][chem] += air

    feats = []
    for fid, d in fac.items():
        if not (d['lat'] and d['lon']):
            continue
        top = sorted(((k, v) for k, v in chem_air[fid].items() if v >= 0.5), key=lambda kv: -kv[1])[:3]
        p = {k: d[k] for k in ('tri_facility_id', 'facility_name', 'address', 'parent', 'industry')}
        p.update({'air_lb': round(d['air_lb']), 'carcinogen_air_lb': round(d['carcinogen_air_lb']),
                  'total_lb': round(d['total_lb']), 'n_chemicals': len(d['chems']),
                  'top_chemicals': [[short(k), round(v)] for k, v in top],
                  'dioxin_g': round(d['dioxin_g'], 2) if d['dioxin_g'] else None})
        feats.append({'type': 'Feature', 'properties': p,
                      'geometry': {'type': 'Point', 'coordinates': [round(d['lon'], 5), round(d['lat'], 5)]}})
    feats.sort(key=lambda f: -f['properties']['air_lb'])     # largest first, so small circles draw on top
    return feats, (sorted(years)[-1] if years else None)


def main():
    feats, year = read_facilities(sys.argv[1])
    with open(os.path.join(DATA, 'cities.json'), encoding='utf-8') as f:
        cities = json.load(f)['cities']
    summary = []
    for slug, cfg in cities.items():
        x0, y0, x1, y1 = cfg['bbox']
        inside = [ft for ft in feats if x0 <= ft['geometry']['coordinates'][0] <= x1 and y0 <= ft['geometry']['coordinates'][1] <= y1]
        meta = {'source': 'U.S. EPA Toxics Release Inventory, Basic Data File (all U.S. facilities)',
                'source_url': 'https://www.epa.gov/toxics-release-inventory-tri-program/tri-basic-data-files-calendar-years-1987-present',
                'year': year, 'area': 'facilities inside the map area (bbox in data/cities.json)', 'facilities': len(inside),
                'area_air_lb': sum(ft['properties']['air_lb'] for ft in inside),
                'area_carcinogen_air_lb': sum(ft['properties']['carcinogen_air_lb'] for ft in inside),
                'area_total_lb': sum(ft['properties']['total_lb'] for ft in inside)}
        out = os.path.join(DATA, 'cities', slug, 'tri_sites.geojson')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as f:
            json.dump({'type': 'FeatureCollection', 'metadata': meta, 'features': inside}, f, separators=(',', ':'))
        summary.append((slug, len(inside), meta['area_air_lb']))
    summary.sort(key=lambda s: -s[2])
    print(f"{len(feats):,} U.S. facilities reported for {year}; written for {len(summary)} cities, "
          f"{sum(1 for s in summary if s[1] == 0)} with none in their map area")
    for s in summary[:10]:
        print(f'  {s[0]:24s} {s[1]:4d} facilities  {s[2]:>12,} lb to air')


if __name__ == '__main__':
    main()
