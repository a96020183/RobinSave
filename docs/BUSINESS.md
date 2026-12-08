# Who would use it, what it costs, who could pay

Back to the [README](../README.md).

**Read this first.** No care point, bank or agency has been asked. There is no pilot, no partner and no interview. No drill session with older adults has run on the UGen300 station. This page shows what public documents say and what the station needs. It is not a sales record.

Every figure here has a source in the [table at the end](#sources), with the date we opened it. Three kinds of figure:

| Tag | Meaning |
|---|---|
| `PUBLISHED` | Someone else's figure: a government office, a regulator, a shop, ASUS. Not measured by us. ([MEASUREMENTS.md](MEASUREMENTS.md) calls this class `VENDOR`.) |
| `DERIVED` | Our arithmetic on published figures. The sum is written out. |
| `OURS` | From this repository: a measurement in [FACTS.md](FACTS.md), or a plan that we name as a plan. |

Where we found no source, the line says "not found" and gives no number.

## The problem, in published figures

`PUBLISHED · National Police Agency, 2025 data (S1)`

* 199,723 people were victims of fraud in Taiwan in 2025. 14,742 of them were 65 or older (7.38%).
* Older victims are not the largest group. They are hit in a different way. Among victims 65 and older, 12.07% were taken in by someone posing as an official body. Among all victims it was 2.62%. `DERIVED`: 12.07 ÷ 2.62 = 4.6 times.
* The most common method for victims 65 and older was investment fraud, 43.46%.
* Police and bank staff also stop fraud at the bank counter by asking the customer: 14,261 cases in 2025, worth NT$11.27 billion.

Two of the station's six scam calls are of these two kinds: fake police and prosecutor, and a fake investment club. The drill works one step before the bank counter: on the phone.

One more figure explains the Taiwanese ear. In the 2020 census, 65.9% of people 65 and older gave Taiwanese Hokkien as their main language (S9; we read a reprint, not the census office's own file).

## Who would use it

`PUBLISHED · Social and Family Affairs Administration (S2)`

Taiwan had 5,291 community care points in September 2026. A care point is a neighbourhood room for older adults. Its grant rules list home visits, phone check-ins, meals and health-promotion activities, and count a service slot as half a day of at least three hours (S3, p. 39).

The people in the room:

* **One volunteer** hosts. The page gives the volunteer the next line at every step (the HOST box), and the volunteer confirms every vote.
* **One older adult** holds the handset and answers the caller.
* **Everyone else** votes with a red, yellow or green card. Nobody needs a smartphone.

## What one site needs

| Item | Cost | Tag and source |
|---|---|---|
| A Windows notebook | not priced | `OURS`: we ran the station on two notebooks. The main one is an ASUS UX310UQ with a 2-core i7-7500U. It could be one the care point has or one a volunteer brings. Nobody has tried a care point's own computer. |
| ASUS UGen300, USB | NT$6,390 | `PUBLISHED`: shop price (S5) |
| Webcam, 1080p (Logitech Brio 100) | NT$1,290 | `PUBLISHED`: shop price (S5) |
| USB headset with microphone, used as the handset (Logitech H340) | NT$899 | `PUBLISHED`: shop price (S5). We found no Taiwan price for a USB phone handset. |
| Printed vote cards | not priced | `OURS`: they print from [`kit/vote_cards_A5.pdf`](../kit/vote_cards_A5.pdf). We did not get a print quote. |
| The room's TV | nothing to buy | The station shows on any screen the notebook can drive. |

`DERIVED`: 6,390 + 1,290 + 899 = **NT$8,579** on top of the notebook.

The station needs no network and no account, so there is no monthly fee. The code is Apache-2.0.

## One session

`OURS`: a plan, not a measurement.

* **Volunteers:** one, as above. Whether a care point's own volunteer can run it after a short briefing is not tested. Our test plan lists it as a thing to measure ([`validation_protocol.txt`](../validation_protocol.txt)).
* **Length:** we plan for a 40-minute slot ([`kit/README.md`](../kit/README.md), the kit plan, which was never built). The stage screen runs one call on a 3-minute clock. We have not timed a session with a room of older adults.
* **Fit:** a care point's slot is at least three hours (S3), so a session fits inside one.

## Who could pay

Three routes exist in public documents. We have asked nobody on any of them.

| Route | What the document says | What we do not know |
|---|---|---|
| **The care point's own operating grant** | `PUBLISHED` (S3, pp. 39–40): a tier-one care point may be granted up to NT$15,000 a month for operating costs, tier two NT$30,000, tier three NT$40,000. The list of allowed items names lecture fees (活動講座費) and the rental and upkeep of equipment. `PUBLISHED` (S4): the public ceiling for an outside speaker is NT$2,000 for a 50-minute session. | Whether a county accepts a drill as a lecture. `DERIVED`: one session at the ceiling is 2,000 ÷ 15,000 = 13% of a tier-one month. |
| **The care point's equipment grant** | `PUBLISHED` (S3, p. 41): after three years of operation a care point may be granted up to NT$50,000 a year for equipment. The list names computers. Each county sets its own item list. | Whether any county's list would take a USB accelerator. `DERIVED`: the NT$8,579 is 17% of one year's ceiling (8,579 ÷ 50,000). |
| **A bank's anti-fraud outreach** | `PUBLISHED` (S6): the Financial Supervisory Commission will count a firm's anti-fraud measures and their results as a bonus item in its fair-treatment review of calendar 2027. `PUBLISHED` (S7): one bank reports 150 anti-fraud classes for nearly 5,000 older adults at 63 care points since September 2025, taught by 47 of its staff. | Whether a bank would bring a drill station to its classes. |

For scale, `DERIVED`: the three items cost as much as 4.3 sessions at the speaker ceiling (8,579 ÷ 2,000).

## Against what is done today

| | A talk at the care point | A poster or a video | The bank counter | This drill |
|---|---|---|---|---|
| What the older adult does | listens | reads or watches | is stopped by a teller | answers a call and says the refusal aloud; the room votes |
| When it acts | before any call | before any call | when the person is already at the counter to pay | before any call, on a practice call |
| What stays afterwards | the bank report above gives classes and people (S7) | not found | 14,261 cases stopped in 2025 (S1) | an anonymous tally: sessions, held firm, hung up, checked on their own, and the head count the volunteer types in. It can be saved as a CSV. No names, no audio. |
| Evidence that it changes behaviour | not found | not found | the cases stopped | **none**: no session with older adults has run on this station |

The drill takes replies in Mandarin or Taiwanese. Its Taiwanese ear is weak (`OURS`: 11 of 36 recorded replies labelled right, [FACTS.md](FACTS.md)), so the cards are the main input.

A mobile anti-fraud "experience vehicle" is sometimes named as current practice. We found no official source that describes one (two web searches, 2026-12-08), so it has no column.

## What ASUS gets

* Each station uses one UGen300. `DERIVED`: 5,291 care points is the ceiling in Taiwan, not a forecast. A station that a volunteer carries can serve several.
* A worked example for old Windows notebooks: three HEFs we compiled, the build steps ([TW_EAR_BUILD.md](TW_EAR_BUILD.md), [MODELS.md](MODELS.md)), the measurements and the failures ([MEASUREMENTS.md](MEASUREMENTS.md)).
* `PUBLISHED` (S8): ASUS's launch release says the UGen300 "is ideal for developers, educators, and embedded-solutions providers". A volunteer running a drill is the educator case.

## What we have not done

* Asked a care point, a county office, a bank or ASUS.
* Run a session with older adults on this station, or timed one.
* Priced the notebook or the printing.
* Measured any effect on what people do when a real scam call comes.

<a id="sources"></a>
## Sources

"Opened" is the day we read the document ourselves. All were opened on 2026-12-08 unless the row says otherwise.

| | Source | What we took from it | Opened |
|---|---|---|---|
| S1 | National Police Agency, Police Statistics Bulletin, 2026 week 14: fraud in 2025. Open-data page: https://data.gov.tw/dataset/177436 . PDF: https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/1005A4EB-F48F-44AE-A357-4D9549CB32B4/resource/D8E8C95F-ED1D-415B-A529-AEF5A815E195/download | 199,723 victims (text, p. 1). 14,742 aged 65 or older, 7.38% (Table 2). Fake official body: 12.07% of victims 65 or older, 2.62% of all; investment fraud 43.46% of victims 65 or older (Table 4). 14,261 cases stopped at the counter, NT$11.27 billion (text, p. 2; Figure 1). | 2026-12-08 |
| S2 | Social and Family Affairs Administration, community care network, home page: https://ccare.sfaa.gov.tw/home/index | 5,291 community care points, September 2026 | 2026-12-08 |
| S3 | Ministry of Health and Welfare, Long-Term Care Service Development Fund, 2026 general grant programme, items and standards: https://www.mohw.gov.tw/dl-92881-b226ce9a-7a75-4a5b-b810-714f2ff37c0a.html | p. 39: a slot is at least three hours; operating grant ceilings by tier. pp. 39–40: allowed items. p. 41: equipment grant, NT$50,000 a year after three years, computers on the list. p. 42: each county sets its own equipment list. | 2026-12-08 |
| S4 | Executive Yuan, Lecturer Fee Schedule, letter 院授人給字第1070030976號 of 2018-01-23, in force since 2018-02-01. Copy published by Taipei City: https://w2.dbas.gov.taipei/RULE/C/C36.pdf | Outside experts: ceiling NT$2,000 a session. A session is 50 minutes. | 2026-12-08 |
| S5 | Coolpc (原價屋) price list: https://www.coolpc.com.tw/evaluate.php | ASUS UGen300 USB NT$6,390; Logitech Brio 100 NT$1,290; Logitech H340 NT$899 | 2026-12-08 |
| S6 | Financial Supervisory Commission, press release of 2026-11-26 on the fair-treatment review: https://www.fsc.gov.tw/ch/home.jsp?id=96&parentpath=0,2&mcustomize=news_view.jsp&dataserno=202611260002&dtable=News | Anti-fraud measures and their results become a bonus item. The review covers 1 January to 31 December 2027. | 2026-12-08 |
| S7 | Mega Bank, announcement of 2026-11-03: https://www.megabank.com.tw/about/announcement/info/announcement-news/announcement-news-detail?sno=78334f2ef408405e942039eb47eb9663 | 150 classes, nearly 5,000 older adults, 63 care points, 47 staff lecturers, since September 2025. The announcement gives no measure of what participants learned. | 2026-12-08 |
| S8 | ASUS Pressroom, "ASUS Announces UGen300 USB AI Accelerator", 2026-04-01: https://press.asus.com/news/press-releases/asus-ugen300-usb-ai-accelerator-generative-ai-edge/ | The sentence quoted above | 2026-12-08 |
| S9 | Directorate-General of Budget, Accounting and Statistics, 2020 Population and Housing Census, main language by age (Table 2), as reprinted in the Legislative Yuan Budget Center's evaluation of the 2024 central government budget (September 2023) | 65.9% of people 65 and older: Taiwanese Hokkien as main language | Reprint read by the team on 2026-12-07. The census office's own file (https://www.stat.gov.tw/public/Data/1101813419GEYJEAG4.pdf) refused our download on 2026-12-08, so we have not opened the original. |
