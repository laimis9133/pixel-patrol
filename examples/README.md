# Examples

Example areas and full pixel-patrol reports. All reports were made with version 0.5.0 and the
default `classic` detector, radar and optical images. Each one shows the command that made it,
so you can run it yourself.

| Folder | Contents |
|---|---|
| [`geojson/`](geojson/) | The areas, as GeoJSON files. `aoi.geojson` is a small area for a first run; `construction_sites.geojson` has outlines for [training on real construction](../docs/machine-learning.md#real-construction-sites). |
| [`reports/`](reports/) | The full reports of the examples below, turned into Markdown with [`tools/report_to_markdown.py`](../tools/report_to_markdown.py). |

## Training grounds

<table>
<tr><th>Site</th><th>Period</th><th>Verdict</th><th></th></tr>
<tr>
<td><b>Yelnya</b> (Smolensk region, Russia)<br>
<sub>Troops and equipment massed from autumn 2021. The example of the main README; each month is compared with the same month a year earlier.</sub></td>
<td>Jan 2021 – Feb 2022</td>
<td><b>BUILD-UP DETECTED</b>: November 2021 – February 2022, peak 16.8 ha in January 2022</td>
<td><a href="reports/yelnya/">report</a><br><a href="geojson/yelnya.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="reports/yelnya/images/01_month_by_month.png" alt="Monthly chart of new and removed radar-bright area at Yelnya, January 2021 to February 2022: new area rises from October 2021 to 16.8 ha in January 2022; November to February are tagged build-up."></td></tr>
<tr>
<td><b>Opuk training ground</b> (Crimea)<br>
<sub>Large exercises reported in spring 2021</sub></td>
<td>Feb 2021 – Jul 2021</td>
<td><b>POSSIBLE BUILD-UP DETECTED</b>: 43 large objects per pass in April – July 2021, usually 10</td>
<td><a href="reports/opuk_training_ground/">report</a><br><a href="geojson/opuk_training_ground.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="reports/opuk_training_ground/images/02_pass_by_pass_large_objects.png" alt="Two charts from February 2020 to July 2021. Top: large objects on each radar pass of two orbits, about 10 for a year, then 40 to 60 from late March to June 2021, falling back to 10 by July. Bottom: objects that arrived or left since the previous pass, with about 20 arrivals on each of 1, 3 and 9 April 2021."></td></tr>
</table>

At Opuk, counted pass by pass, the large objects jump from about 10 to 40–60 at the end of
March 2021 and are mostly gone by July.

## Construction sites

These factories and data centres were built in plain sight, so the months of their
construction are known. Each month is compared with the previous month.

<table>
<tr><th>Site</th><th>Period</th><th>Verdict</th><th></th></tr>
<tr>
<td><b>Tesla Gigafactory Berlin-Brandenburg</b> (Grünheide, Germany)<br>
<sub>Halls built through 2020; production from March 2022</sub></td>
<td>Mar 2020 – Feb 2021</td>
<td><b>BUILD-UP DETECTED</b>: June – August 2020, peak 5.2 ha in July 2020</td>
<td><a href="reports/tesla_giga_berlin/">report</a><br><a href="geojson/tesla_giga_berlin.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="reports/tesla_giga_berlin/images/01_month_by_month.png" alt="Monthly chart of new and removed radar-bright area at the Tesla site, March 2020 to February 2021: build-up in June, July and August 2020 (4.9, 5.2 and 3.8 ha), possible build-up in October and December 2020."></td></tr>
<tr>
<td><b>Google data centre Fredericia</b> (Denmark)<br>
<sub>Built 2019–2020</sub></td>
<td>Apr 2019 – Mar 2020</td>
<td><b>BUILD-UP DETECTED</b>: September – October 2019, peak 3.2 ha in October 2019</td>
<td><a href="reports/google_dc_fredericia/">report</a><br><a href="geojson/google_dc_fredericia.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="reports/google_dc_fredericia/images/01_month_by_month.png" alt="Monthly chart of new and removed radar-bright area at the Google data centre, April 2019 to March 2020: build-up in September and October 2019 (2.7 and 3.2 ha)."></td></tr>
<tr>
<td><b>CATL battery plant Debrecen</b> (Hungary)<br>
<sub>Construction from 2023</sub></td>
<td>Mar 2023 – Feb 2024</td>
<td><b>BUILD-UP DETECTED</b>: August – October 2023, peak 5.3 ha in October 2023</td>
<td><a href="reports/catl_debrecen/">report</a><br><a href="geojson/catl_debrecen.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="reports/catl_debrecen/images/01_month_by_month.png" alt="Monthly chart of new and removed radar-bright area at the CATL plant, March 2023 to February 2024: build-up in August, September and October 2023 (3.9, 4.2 and 5.3 ha)."></td></tr>
<tr>
<td><b>BMW plant Debrecen</b> (Hungary)<br>
<sub>Halls built 2023. The area is a box around the plant's ring road.</sub></td>
<td>Jun 2022 – May 2023</td>
<td><b>BUILD-UP DETECTED</b>: March – April 2023, peak 5.6 ha in April 2023</td>
<td><a href="reports/bmw_debrecen/">report</a><br><a href="geojson/bmw_debrecen.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="reports/bmw_debrecen/images/01_month_by_month.png" alt="Monthly chart of new and removed radar-bright area at the BMW plant, June 2022 to May 2023: build-up in March and April 2023 (5.5 and 5.6 ha)."></td></tr>
</table>

The peak areas are a few hectares, much smaller than the sites: the charts count new
radar-bright area each month (steel frames, roofs, cranes, stored material), not floor area.

Areas: © OpenStreetMap contributors (ODbL), except `aoi.geojson`, `yelnya.geojson`, the
BMW box and `construction_sites.geojson`, which were drawn by hand. Images: contains modified
Copernicus Sentinel data.
