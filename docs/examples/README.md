# Examples

More pixel-patrol results, besides the Yelnya example in the main README. All were made with
version 0.5.0 and the default settings (`classic` detector, each month compared with the
previous month, radar and optical images).

Each example has the full report as a PDF and the area as a GeoJSON file, so you can run it
yourself:

```bash
pixel-patrol docs/examples/tesla_giga_berlin.geojson --start 2020-03 --end 2021-02
```

## Public construction sites

These factories and data centres were built in plain sight, so the months of their construction
are known.

<table>
<tr><th>Site</th><th>Period</th><th>Verdict</th><th></th></tr>
<tr>
<td><b>Tesla Gigafactory Berlin-Brandenburg</b> (Grünheide, Germany)<br>
<sub>Halls built through 2020; production from March 2022</sub></td>
<td>Mar 2020 – Feb 2021</td>
<td><b>BUILD-UP DETECTED</b>: June – August 2020, peak 5.2 ha in July 2020</td>
<td><a href="reports/tesla_giga_berlin.pdf">report</a><br><a href="tesla_giga_berlin.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="images/tesla_giga_berlin.png" alt="Monthly chart of new and removed radar-bright area at the Tesla site, March 2020 to February 2021: build-up in June, July and August 2020 (4.9, 5.2 and 3.8 ha), possible build-up in October and December 2020."></td></tr>
<tr>
<td><b>Google data centre Fredericia</b> (Denmark)<br>
<sub>Built 2019–2020</sub></td>
<td>Apr 2019 – Mar 2020</td>
<td><b>BUILD-UP DETECTED</b>: September – October 2019, peak 3.2 ha in October 2019</td>
<td><a href="reports/google_dc_fredericia.pdf">report</a><br><a href="google_dc_fredericia.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="images/google_dc_fredericia.png" alt="Monthly chart of new and removed radar-bright area at the Google data centre, April 2019 to March 2020: build-up in September and October 2019 (2.7 and 3.2 ha)."></td></tr>
<tr>
<td><b>CATL battery plant Debrecen</b> (Hungary)<br>
<sub>Construction from 2023</sub></td>
<td>Mar 2023 – Feb 2024</td>
<td><b>BUILD-UP DETECTED</b>: August – October 2023, peak 5.3 ha in October 2023</td>
<td><a href="reports/catl_debrecen.pdf">report</a><br><a href="catl_debrecen.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="images/catl_debrecen.png" alt="Monthly chart of new and removed radar-bright area at the CATL plant, March 2023 to February 2024: build-up in August, September and October 2023 (3.9, 4.2 and 5.3 ha)."></td></tr>
<tr>
<td><b>BMW plant Debrecen</b> (Hungary)<br>
<sub>Halls built 2023. The area is a box around the plant's ring road.</sub></td>
<td>Jun 2022 – May 2023</td>
<td><b>BUILD-UP DETECTED</b>: March – April 2023, peak 5.6 ha in April 2023</td>
<td><a href="reports/bmw_debrecen.pdf">report</a><br><a href="bmw_debrecen.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="images/bmw_debrecen.png" alt="Monthly chart of new and removed radar-bright area at the BMW plant, June 2022 to May 2023: build-up in March and April 2023 (5.5 and 5.6 ha)."></td></tr>
</table>

The peak areas are a few hectares, much smaller than the sites: the charts count new
radar-bright area each month (steel frames, roofs, cranes, stored material), not floor area.

## A military training ground

<table>
<tr><th>Site</th><th>Period</th><th>Verdict</th><th></th></tr>
<tr>
<td><b>Opuk training ground</b> (Crimea)<br>
<sub>Large exercises reported in spring 2021</sub></td>
<td>Feb 2021 – Jul 2021</td>
<td><b>POSSIBLE BUILD-UP DETECTED</b>: 43 large objects per pass in April – July 2021, usually 10</td>
<td><a href="reports/opuk_training_ground.pdf">report</a><br><a href="opuk_training_ground.geojson">area</a></td>
</tr>
<tr><td colspan="4"><img src="images/opuk_training_ground.png" alt="Two charts from February 2020 to July 2021. Top: large objects on each radar pass of two orbits, about 10 for a year, then 40 to 60 from late March to June 2021, falling back to 10 by July. Bottom: objects that arrived or left since the previous pass, with about 20 arrivals on each of 1, 3 and 9 April 2021."></td></tr>
</table>

Counted pass by pass, the large objects on the training ground jump from about 10 to 40–60 at
the end of March 2021 and are mostly gone by July.

Areas: © OpenStreetMap contributors (ODbL). Images: contains modified Copernicus Sentinel data.
