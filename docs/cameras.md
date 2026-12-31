# Public webcams worldwide

Choose **19 → 12** in setup. Enter a city, optionally followed by a two-letter country code. For example, `Tokyo, JP`. Pick a schedule and type `START` when prompted. Open **3** to see results or **2** for changes.

Blume sends the city to [Open-Meteo](https://open-meteo.com/en/docs/geocoding-api). It uses the first matching place from GeoNames and sends its rounded center to [Wikidata](https://www.wikidata.org/wiki/Property:P4238). Check the returned place. Up to eight community links appear within 25 km. These are unverified listings. Review the domain before opening. An empty search gives a map link. Coverage varies.

## Official traffic feeds

Type one of these instead of a city. Blume checks the public feed and filters results locally.

| Source | Example |
| --- | --- |
| London clips | `feed london Westminster Bridge` |
| California snapshots | `feed ca d7 Los Angeles` |
| British Columbia snapshots | `feed bc Vancouver` |
| Finland road weather | `feed fi Helsinki` |
| Singapore snapshots | `feed sg` |
| Hong Kong snapshots | `feed hk` |

California defaults to district 4. Choose d1 through d12 for another district. The original `jamcam` searches still work under Local.

Watch checks public metadata only. It shows timestamps when available and flags older images at the time of the check. A listing alone cannot verify a live feed. Links may rotate. Blume does not save footage, identify people or access private cameras.

<details>
<summary>Sources and credits</summary>

Powered by [TfL Open Data](https://api.tfl.gov.uk/Place/Type/JamCam). [Caltrans](https://cwwp2.dot.ca.gov/) and [DriveBC](https://www.drivebc.ca/) publish traffic images. DriveBC data is licensed under the [Open Government Licence for British Columbia](https://www2.gov.bc.ca/gov/content/data/policy-standards/data-policies/open-data/open-government-licence-bc).

Blume filters road weather data from [Fintraffic / Digitraffic](https://www.digitraffic.fi/en/road-traffic/) and calculates freshness under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Singapore](https://data.gov.sg/datasets/d_6cdb6b405b25aaaacbaf7689bcc6fae0/view) and [Hong Kong](https://data.gov.hk/en-data/dataset/hk-td-tis_2-traffic-snapshot-images) publish their own snapshot catalogs.

</details>

## Offline camera map

See how many cameras public records list by area and vendor. Blume does not scan devices or identify who is being watched.

1. In setup, choose **Blume Watch → 9 Camera map → 1 Fictional demo**.
2. Open the HTML file Blume prints. The [sample CSV](camera-example.csv) uses invented places, counts and vendors.
3. For your own map choose **2**. For changes choose **3** and enter the current file first, then the earlier one. Paste each full file path without quotes. The terminal hides it. Type **CHECK** to continue.

## Prepare a CSV

Use public totals from city reports or similar records. In a spreadsheet, copy the sample header exactly and save as UTF-8 CSV.

- **area, latitude, longitude**  Use a neighborhood or district name and its approximate center. Use one center per area. Leave out people, private addresses and individual camera locations.
- **vendor, count**  One row per area and vendor, such as Flock or Axon. Use whole numbers. Leave unknown counts blank. Use 0 only when confirmed. Avoid overlapping totals.
- **source, date**  Use a public HTTPS link and one snapshot date per file in YYYY-MM-DD format.

Each local file can contain up to 60 areas and 512 rows within 1 MiB. Use regular files without shortcuts or links.

## Read the map

Markers are spread out for readability. **+** marks a partial count and **?** means unknown. Missing records do not imply zero. Changes compare matching names only. Different reporting methods can change counts.

Maps stay in `~/.blume-watch/maps/` until you delete them. On Windows use a private profile folder. Blume makes no requests for this map. Following a source link opens an external site.
