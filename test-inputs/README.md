# ShaadiSync test weddings

Open the planner, select **Upload input**, and choose `guests.csv`, `venue.json` and `relationships.json` from the same folder. Select **Preview input**, **Create separate event**, then **Optimize**. All records are synthetic. Counts below include only confirmed guests.

| Folder | What to try | Expected outcome |
| --- | --- | --- |
| 01-garden-reception | Approve the 24-guest plan. Add two confirmed guests with family ID F081 and no extra requirements. Choose Repair. | 26 guests at four tables. The verified run moved zero existing guests. |
| 02-heater-repair | Approve the 60-guest plan. Switch off H01 in Venue, confirm, then choose Repair. | All 60 guests can still be seated. Review shows which guests moved. The verified run moved eight. |
| 03-accessibility-shortage | Optimize with four guests requiring both warmth and wheelchair access. | Two combined positions are missing. Raise wheelchair slots at T02 from 1 to 3, save and optimize again. |
| 04-capacity-shortage | Optimize with 402 guests and T40, T41 and T42 inactive. | 390 usable seats, shortage of 12. Reactivate all three tables, saving each, then optimize again. |

Exact assignments and movement counts can vary. The two shortage cases are valid uploads that deliberately make seating impossible. Use Optimize after correcting the venue if there is no earlier plan to repair.
