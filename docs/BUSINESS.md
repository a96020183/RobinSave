# Who pays, what it costs, what ASUS gets

Back to the [README](../README.md).

## In short

* **Taiwan already spends on anti-fraud publicity.** 73 public contracts on the government e-procurement system, January 2025 to October 2026, NT$331.2 million. About NT$259 million of it was in contracts whose titles name TV, media, video, broadcast or advertising (S13). One NT$9.4 million contract, awarded in April 2026, is to build an immersive VR anti-fraud hall for the police (S14): buyers already pay for more than ads.
* **One site costs NT$9,079 on top of a notebook it has or a volunteer brings.** One UGen300, a webcam and a headset. No network, no account, no licence fee: the code is Apache-2.0.
* **We built it for old notebooks.** The headline chip numbers and every station run come from a 2017, 2-core ASUS notebook. Donated and refurbished PCs are old PCs; the ASUS Foundation itself refurbishes donated PCs for digital education (S12). On that notebook the stick cuts one card count from 2.74 s to 1.29 s ([README](../README.md#what-runs-where-and-why)). On a faster notebook it frees the CPU.
* **Budget lines exist.** A care point's operating grant lists lecture fees, its equipment grant lists computers, and from 2027 banks earn credit in a regulator's review for anti-fraud work (S3, S6).
* **The content can keep up with the scammers.** Plan: each month the police's 165 dashboard publishes the month's cases and losses by method (S10); each month we ship one new drill call, paid by a bank or a county, free for the care point (see [Monthly updates](#monthly-updates)).

Every figure has a source in the [table at the end](#sources), with the date we opened it. Three kinds of figure:

| Tag | Meaning |
|---|---|
| `PUBLISHED` | Someone else's figure: a government office, a regulator, a shop, ASUS. Not measured by us. ([MEASUREMENTS.md](MEASUREMENTS.md) calls this class `VENDOR`.) |
| `DERIVED` | Our arithmetic on published figures. The sum is written out. |
| `OURS` | From this repository: a measurement in [FACTS.md](FACTS.md), or a plan that we name as a plan. |

Where we found no source, the line says "not found" and gives no number.

## What is already spent on anti-fraud education

`PUBLISHED · government e-procurement awards (S13, S14)` · `DERIVED` sums from [`pcc_antifraud_tenders_2025_2026.csv`](../evaluation/results/pcc_antifraud_tenders_2025_2026.csv)

* 73 anti-fraud publicity contracts awarded from January 2025 to October 2026 add up to NT$331,233,889. The file lists 74 notices; one is a NT$75.9 million add-on (增購) to a police media contract already counted, so we count it once. Small purchases may not appear in award notices, so the true total may be higher.
* 31 of the 73 have TV, media, video, broadcast or advertising in the title (電視、媒體、影片、廣播、廣告、短片、影音): NT$259,035,205, 78% of the money.
* The largest single contract, NT$75.9 million, buys TV and online media for the Criminal Investigation Bureau.
* `PUBLISHED` (S14): on 2026-04-30 the Criminal Investigation Bureau awarded NT$9.4 million to build an immersive VR anti-fraud education hall.

An ad reaches people. A drill lets them try a refusal out loud. The station costs NT$9,079; 9.4 million would buy the stick, webcam and headset for about 1,035 sites (`DERIVED`: 9,400,000 ÷ 9,079).

## The problem, in published figures

`PUBLISHED · National Police Agency, 2025 data (S1)`

* 199,723 people were victims of fraud in Taiwan in 2025. 14,742 of them were 65 or older (7.38%).
* Older victims are not the largest group. They are hit in a different way. Among victims 65 and older, 12.07% were taken in by someone posing as an official body. Among all victims it was 2.62%. `DERIVED`: 12.07 ÷ 2.62 = 4.6 times.
* The most common method for victims 65 and older was investment fraud, 43.46%.
* `DERIVED` (S10): phone and online fraud losses in Taiwan, all ages, November 2025 to October 2026, add up to NT$53.93 billion (NT$539.33億). Divided by the 525,600 minutes of a year, that is about NT$102,612 a minute.
* `PUBLISHED` (S10): in November 2026, posing as an official body was 429 of 10,955 cases (3.9%) and NT$1.00 billion of the NT$5.49 billion lost (18.2%). Few cases, large losses.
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
| A Windows notebook | already there, or brought by a volunteer | `OURS`: we ran the station on two notebooks. The main one is an ASUS UX310UQ from 2017 with a 2-core i7-7500U. |
| ASUS UGen300, USB | NT$6,890 | `PUBLISHED`: ASUS Store Taiwan price (S11). A computer shop listed it at NT$6,390 (S5). |
| Webcam, 1080p (Logitech Brio 100) | NT$1,290 | `PUBLISHED`: shop price (S5) |
| USB headset with microphone, used as the handset (Logitech H340) | NT$899 | `PUBLISHED`: shop price (S5). We found no Taiwan price for a USB phone handset. |
| Printed vote cards | a few sheets of A5 | `OURS`: they print from [`kit/vote_cards_A5.pdf`](../kit/vote_cards_A5.pdf). |
| The room's TV | nothing to buy | The station shows on any screen the notebook can drive. |

`DERIVED`: 6,890 + 1,290 + 899 = **NT$9,079** on top of the notebook.

The station needs no network and no account. The code is Apache-2.0.

## One session

`OURS`: a plan.

* **Volunteers:** one, as above. Our test plan measures how many sessions a care point's own volunteer runs after a one-hour briefing ([`validation_protocol.txt`](../validation_protocol.txt)).
* **Length:** one 50-minute slot, the length of one paid lecture (S4). The stage screen runs one call on a 3-minute clock.
* **Fit:** a care point's slot is at least three hours (S3), so a session fits inside one.

## Who could pay

Three routes exist in public documents.

| Route | What the document says | Next step |
|---|---|---|
| **A bank's anti-fraud outreach** | `PUBLISHED` (S6): the Financial Supervisory Commission will count a firm's anti-fraud measures and their results as a bonus item in its fair-treatment review of calendar 2027. `PUBLISHED` (S7): one bank reports 150 anti-fraud classes for nearly 5,000 older adults at 63 care points since September 2025, taught by 47 of its staff. | Offer a bank a station for its existing classes; the anonymous tally gives it a result to report. |
| **The care point's own operating grant** | `PUBLISHED` (S3, pp. 39–40): a tier-one care point may be granted up to NT$15,000 a month for operating costs, tier two NT$30,000, tier three NT$40,000. The list of allowed items names lecture fees (活動講座費) and the rental and upkeep of equipment. `PUBLISHED` (S4): the public ceiling for an outside speaker is NT$2,000 for a 50-minute session. | Ask a county to accept a drill session as a lecture. `DERIVED`: one session at the ceiling is 2,000 ÷ 15,000 = 13% of a tier-one month. |
| **The care point's equipment grant** | `PUBLISHED` (S3, p. 41): after three years of operation a care point may be granted up to NT$50,000 a year for equipment. The list names computers. Each county sets its own item list. | Ask a county to list a USB accelerator. `DERIVED`: the NT$9,079 is 18% of one year's ceiling (9,079 ÷ 50,000). |

For scale, `DERIVED`: the three items cost as much as 4.5 sessions at the speaker ceiling (9,079 ÷ 2,000).

<a id="monthly-updates"></a>
## Monthly updates

`OURS`: a plan, not built.

Scams change every month; a drill with last year's calls goes stale. So the product is a station plus a monthly call:

1. Each month the 165 dashboard ranks the newest methods (S10).
2. We write one new drill call for the method that is rising, in the same format as the seven calls today: reviewed caller lines, tactic tags, a rewind point ([DRILL.md](DRILL.md)).
3. A bank or a county pays per care point per month; the care point pays nothing.
4. The new call downloads when the notebook is next online. The drill itself stays offline.

Next on the list are voice-clone calls ("this is your son"). They will use made-up voices of people who do not exist, generated on the notebook, never a real person's voice.

## Against what is done today

| | A talk at the care point | A poster or a video | The bank counter | This drill |
|---|---|---|---|---|
| What the older adult does | listens | reads or watches | is stopped by a teller | answers a call and says the refusal aloud; the room votes |
| When it acts | before any call | before any call | when the person is already at the counter to pay | before any call, on a practice call |
| What stays afterwards | the bank report above gives classes and people (S7) | not found | 14,261 cases stopped in 2025 (S1) | an anonymous tally: sessions, held firm, hung up, checked on their own, and the head count the volunteer types in. It can be saved as a CSV. No names, no audio. |
| How a change in behaviour shows | not found | not found | the cases stopped | held firm, hung up and checked, counted session after session |

The cards are the main input; speech is a bonus. The drill also takes spoken replies in Mandarin or Taiwanese. On older adults' recorded replies it caught 7 of 7 "I will pay" replies and labelled 11 of 36 Taiwanese replies right (`OURS`, [FACTS.md](FACTS.md)), so a person confirms at the money moment.

A mobile anti-fraud "experience vehicle" is sometimes named as current practice. We found no official source that describes one (two web searches, 2026-12-08), so it has no column.

## What ASUS gets

* `PUBLISHED` (S12): the ASUS Foundation refurbishes donated used PCs and gives them for digital education (再生電腦數位培育計畫). Its 2027 call for student volunteer teams is for international teams that teach at digital opportunity centres overseas; it also has a domestic volunteer stream. Our ask: RobinSave as one 2027 domestic volunteer topic, and one UGen300 beside the refurbished PCs.
* A worked example for old Windows notebooks: three HEFs we compiled, the build steps ([TW_EAR_BUILD.md](TW_EAR_BUILD.md), [MODELS.md](MODELS.md)), the measurements and the failures ([MEASUREMENTS.md](MEASUREMENTS.md)).
* `PUBLISHED` (S8): ASUS's launch release says the UGen300 "is ideal for developers, educators, and embedded-solutions providers". A volunteer running a drill is the educator case.
* `PUBLISHED` (S11): at Computex 2026 ASUS Co-CEO S.Y. Hsu said "ASUS is focused on making AI practical, secure, and accessible". The drill is a working example of each: practical (a TV and paper cards), secure (it runs with the network unplugged), accessible (no smartphone needed).
* Each station uses one UGen300. `DERIVED`: 5,291 care points is the ceiling in Taiwan, not a forecast. A station that a volunteer carries can serve several. If one station serves 25 to 50 care points (our assumption), Taiwan needs 5,291 ÷ 50 ≈ 106 to 5,291 ÷ 25 ≈ 212 kits, so about 100 to 200.

## Next steps

1. Bring the station to one care point session and time it with the volunteer.
2. Offer a bank a station for its anti-fraud classes, with the tally as its result.
3. Ask one county whether a drill counts as a lecture and a USB accelerator as equipment.
4. Ship the first monthly call.
5. Measure what people do on a later practice call.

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
| S10 | National Police Agency, 165 anti-fraud dashboard: https://165dashboard.tw/ (monthly losses; ranking of methods for November 2026, read from the dashboard's own data on 2026-12-08) | Twelve monthly phone and online fraud losses, November 2025 to October 2026; November 2026 cases and losses by method | 2026-12-06 and 2026-12-08 |
| S11 | ASUS Store Taiwan, UGen300 product page: https://shop.asus.com/tw/90yt00a0-m0ta00-asus-ugen300-usb-ai.html | ASUS UGen300 USB NT$6,890 | 2026-12-10 |
| S11 | ASUS Pressroom, Computex 2026 release, 2026-06-02: https://press.asus.com/news/press-releases/asus-computex-2026-enterprise-to-edge-ai/ | The sentence quoted above | 2026-12-10 |
| S12 | ASUS Foundation: https://www.asusfoundation.org/ (再生電腦數位培育計畫; domestic and international volunteers) and the 2027 international student volunteer team call, 2026-11-27: https://www.asusfoundation.org/article_news.aspx?id=186 | Refurbished PCs; volunteer teams serve overseas digital opportunity centres | 2026-12-10 |
| S13 | Government e-procurement award notices (web.pcc.gov.tw), searched through the g0v mirror https://pcc-api.openfun.app/ ; every notice with its link in [`pcc_antifraud_tenders_2025_2026.csv`](../evaluation/results/pcc_antifraud_tenders_2025_2026.csv) | 74 award notices for anti-fraud publicity, 2025-01-24 to 2026-10-05; titles and awarded amounts | 2026-10-21 |
| S14 | Criminal Investigation Bureau, 115年度「建置沉浸式虛擬實境反詐騙教育館」, award notice of 2026-04-30: https://web.pcc.gov.tw/prkms/tender/common/noticeDate/redirectPublic?ds=20260430&fn=BDM-1-71166690.xml | Awarded NT$9,400,000 | 2026-10-22 |
