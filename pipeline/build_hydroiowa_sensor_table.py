"""
Builds the IFC river sensor lookup table the pipeline reads
(data/sensors/huc08/hydroiowa_river_sensors_huc08.csv) from the HydroIowa
sensor list, replacing the older IFIS export (ifis_stream_sensors*.csv).

Input
  data/sensors/locations/hydroiowa_river_sensors.csv
      HydroIowa network list (hydroiowa.org/api/network/riversensor),
      deduplicated by oid, filtered to Iowa (plus CEDARRV07 on the MN line),
      all statuses kept, with NWS flood categories joined by nwsli from
      the NWPS gauge list (api.water.noaa.gov/nwps/v1/gauges).
  A WBD HUC8 polygon layer (USGS Watershed Boundary Dataset), passed with
      --huc8 (any CRS; e.g. WBD_HU_08_IA.shp).

Output columns
  id, foreign_id, lat, lng, description, river, town, active, HUC8
      Same names the pipeline already uses. id = HydroIowa oid,
      foreign_id = HydroIowa siteName (the sensor code used for the
      HydroIowa data API and archive filenames). active = 't'/'f'.
  status, road, intersection, cooperator, nwsli,
  sensor_elevation_m, to_bottom_cm
      Carried over from HydroIowa (sensorElevation is meters, toBottom cm).
  nws_action_ft, nws_minor_ft, nws_moderate_ft, nws_major_ft
      NWS flood categories (blank = not defined). For these IFC sites NWS
      states the categories as water-surface elevation in feet, the same
      units as the IFC 'elevation' readings. Only NWS-set categories are
      included; IFIS alert levels are deliberately left out.

Run enrich_sensors_with_county.py afterwards to add county_fips/county_name.

Usage
  python build_hydroiowa_sensor_table.py --huc8 "C:/path/to/WBD_HU_08_IA.shp"
"""
import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR.parent / 'data'
SRC = DATA_DIR / 'sensors' / 'locations' / 'hydroiowa_river_sensors.csv'
OUT = DATA_DIR / 'sensors' / 'huc08' / 'hydroiowa_river_sensors_huc08.csv'

NWS_COLS = ['nws_action_ft', 'nws_minor_ft', 'nws_moderate_ft', 'nws_major_ft']


def describe(r):
    parts = [str(r['river']).strip()]
    if pd.notna(r['road']) and str(r['road']).strip():
        parts.append(str(r['road']).strip())
    if pd.notna(r['town']) and str(r['town']).strip():
        parts.append(str(r['town']).strip())
    return ' at '.join(parts) + f" ({r['siteName']})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--huc8', required=True, help='WBD HUC8 polygon layer (shapefile/geopackage)')
    args = ap.parse_args()

    s = pd.read_csv(SRC)
    if s['oid'].duplicated().any():
        raise SystemExit('duplicate oid in source list')
    for c in NWS_COLS:
        s[c] = s[c].where(s[c] > -9000)  # NWPS uses -9999 for "not defined"

    out = pd.DataFrame({
        'id': s['oid'],
        'foreign_id': s['siteName'],
        'lat': s['loc.lat'],
        'lng': s['loc.lng'],
        'river': s['river'],
        'town': s['town'],
        'active': (s['status'] == 'active').map({True: 't', False: 'f'}),
        'status': s['status'],
        'road': s['road'],
        'intersection': s['intersection'],
        'cooperator': s['cooperator'],
        'nwsli': s['nwsli'],
        'sensor_elevation_m': s['sensorElevation'],
        'to_bottom_cm': s['toBottom'],
    })
    out.insert(4, 'description', s.apply(describe, axis=1))
    for c in NWS_COLS:
        out[c] = s[c]

    huc = gpd.read_file(args.huc8).to_crs(4326)
    huc_col = 'HUC_8' if 'HUC_8' in huc.columns else 'huc8'
    pts = gpd.GeoDataFrame(out, geometry=gpd.points_from_xy(out['lng'], out['lat']), crs=4326)
    joined = gpd.sjoin(pts, huc[[huc_col, 'geometry']], how='left', predicate='within')
    joined = joined[~joined.index.duplicated()]  # a point on a shared edge
    out['HUC8'] = joined[huc_col].astype(str).str.zfill(8).where(joined[huc_col].notna())

    missing = out['HUC8'].isna().sum()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False)
    n_nws = out[NWS_COLS].notna().any(axis=1).sum()
    print(f'{OUT.name}: {len(out)} sensors ({(out.active == "t").sum()} active), '
          f'{n_nws} with NWS flood categories, {missing} without a HUC8')


if __name__ == '__main__':
    main()
