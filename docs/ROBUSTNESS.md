# Weekly promotion robustness

Offline weekly_promo rehearsals use 15,000 generated shoppers per seed and 14 simulated days. Each model uses the same population calibration and seeds. jev_choices is Jev-Style 2B. The none model uses hand-set promotion response constants.

| Behaviour model | Seed | Revenue lift | Margin lift | Verdict |
| --- | ---: | ---: | ---: | --- |
| cloudflare__clef-flash | 7 | -7.01% | -28.73% | Don't bother |
| cloudflare__clef-flash | 11 | -5.65% | -28.21% | Don't bother |
| cloudflare__clef-flash | 23 | -12.42% | -32.85% | Don't bother |
| cloudflare__clef-flash | 42 | -8.24% | -29.03% | Don't bother |
| cloudflare__clef-flash | 99 | -10.07% | -31.02% | Don't bother |
| cloudflare__clef | 7 | -9.66% | -30.61% | Don't bother |
| cloudflare__clef | 11 | -6.02% | -28.02% | Don't bother |
| cloudflare__clef | 23 | -12.29% | -32.43% | Don't bother |
| cloudflare__clef | 42 | -9.06% | -29.88% | Don't bother |
| cloudflare__clef | 99 | -10.75% | -30.98% | Don't bother |
| jev_choices | 7 | -9.51% | -30.83% | Don't bother |
| jev_choices | 11 | -5.21% | -27.85% | Don't bother |
| jev_choices | 23 | -11.28% | -32.29% | Don't bother |
| jev_choices | 42 | -8.07% | -29.31% | Don't bother |
| jev_choices | 99 | -11.24% | -31.90% | Don't bother |
| none | 7 | -7.21% | -29.58% | Don't bother |
| none | 11 | -1.17% | -25.48% | Redesign |
| none | 23 | -4.31% | -27.84% | Don't bother |
| none | 42 | -5.98% | -28.59% | Don't bother |
| none | 99 | -7.69% | -30.27% | Don't bother |

20 of 20 runs returned Redesign or Don't bother, and 20 of 20 margin point estimates fell below the −1% tolerance. The decision to hold this offer held across all tested model and seed combinations. These are sensitivity checks within one calibrated simulator, with matched seeds across models. They do not establish how real shoppers would respond.
