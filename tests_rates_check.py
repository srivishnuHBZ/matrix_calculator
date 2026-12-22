# Self-check: rows as they are in the Google Sheet must give the same rates as the built-in code.
import itertools
import shared.rates as R

def m(rows_with, rows_without, hdr):
    return ([["With Principal (> 0)"], hdr] + rows_with + [[], ["Without Principal (≤ 0)"], hdr] + rows_without)

cc_h = ["Settlement Type","Ageing","Repayment Period","Bank Fee Waiver (%)","Interest Waiver (%)"]
pl_h = ["Settlement Type","Ageing","Repayment Period","Principal Waiver (%)","Bank Fee Waiver (%)","Interest Waiver (%)","Late Charges Waiver (%)"]
cc_w = [r.split("|") for r in """Lump Sum|<5 years|1 month|0|65
Lump Sum|<5 years|3 months|0|45
Lump Sum|5-10 years|1 month|0|75
Lump Sum|5-10 years|3 months|0|65
Lump Sum|>10 years|1 month|80|100
Lump Sum|>10 years|3 months|70|100
ATP|<5 years|< 2 years|0|40
ATP|<5 years|2-5 years|0|25
ATP|<5 years|> 5-7 years|0|10
ATP|5-10 years|< 2 years|0|60
ATP|5-10 years|2-5 years|0|30
ATP|5-10 years|> 5-7 years|0|20
ATP|>10 years|< 2 years|75|100
ATP|>10 years|2-5 years|50|100
ATP|>10 years|> 5-7 years|25|100""".splitlines()]
cc_wo = [r.split("|") for r in """Lump Sum|<5 years|1 month|0|75
Lump Sum|<5 years|3 months|0|50
Lump Sum|5-10 years|1 month|0|80
Lump Sum|5-10 years|3 months|0|70
Lump Sum|>10 years|1 month|80|100
Lump Sum|>10 years|3 months|80|100
ATP|<5 years|< 2 years|0|50
ATP|<5 years|2-5 years|0|0
ATP|<5 years|> 5-7 years|0|0
ATP|5-10 years|< 2 years|0|75
ATP|5-10 years|2-5 years|0|0
ATP|5-10 years|> 5-7 years|0|0
ATP|>10 years|< 2 years|50|90
ATP|>10 years|2-5 years|0|0
ATP|>10 years|> 5-7 years|0|0""".splitlines()]
def six(s): return [r.split("|") for r in s.strip().splitlines()]
pl_w = six("""Lump Sum|3 years or less|Any|0|0|100|100
Lump Sum|> 3 years|Any|10|0|100|100
ATP|3 years or less|<2 years|0|0|100|100
ATP|3 years or less|2-5 years|0|0|100|100
ATP|> 3 years|<2 years|10|0|100|100
ATP|> 3 years|2-5 years|10|0|100|100""")
hp_w = six("""Lump Sum|3 years or less|Any|0|0|100|100
Lump Sum|> 3 years|Any|0|25|100|100
ATP|3 years or less|<2 years|0|0|100|100
ATP|3 years or less|2-5 years|0|0|100|100
ATP|> 3 years|<2 years|0|25|100|100
ATP|> 3 years|2-5 years|0|25|100|100""")
wo = six("""Lump Sum|3 years or less|Any|0|0|100|100
Lump Sum|> 3 years|Any|0|25|100|100
ATP|3 years or less|<2 years|0|0|100|100
ATP|3 years or less|2-5 years|0|0|0|0
ATP|> 3 years|<2 years|0|25|100|100
ATP|> 3 years|2-5 years|0|0|0|0""")
tabs = {
    "CC": m(cc_w, cc_wo, cc_h), "PL": m(pl_w, wo, pl_h), "HP": m(hp_w, wo, pl_h),
    "CC Campaigns": [["CC New Matrix"], ["h"]*5, ["20","> 20 yrs","40","100","100"], ["15",">15-20 yrs","30","100","100"], ["10",">10-15 yrs","20","100","100"], ["7",">7-10 yrs","10","100","100"]],
    "HP Campaigns": [["HP"], ["h"]*5, ["Aggressive Waiver","15","25","45","100"], ["Super Aggressive","25","45","65","100"]],
}
parsed = R.parse_tabs(tabs)

import calculators.credit_card as cc, calculators.personal_financing as pl, calculators.hire_purchase as hp
cases = {
    "CC": (cc._builtin_waiver_cc, cc.get_waiver_percentage, ["<5 years","5-10 years",">10 years"], {"Lump Sum": ["1 month","3 months"], "ATP": ["< 2 years","2-5 years","> 5-7 years"]}),
    "PL": (pl._builtin_waiver_pl, pl.get_waiver_percentage_pl, ["3 years or less","> 3 years"], {"Lump Sum": ["1 month","2 months","3 months"], "ATP": ["<2 years","2-5 years"]}),
    "HP": (hp._builtin_waiver_hp, hp.get_waiver_percentage_hp, ["3 years or less","> 3 years"], {"Lump Sum": ["1 month","2 months","3 months"], "ATP": ["<2 years","2-5 years"]}),
}
n = 0
for prod, (builtin, public, ageings, periods) in cases.items():
    for st_type, ps in periods.items():
        for ageing, period, principal in itertools.product(ageings, ps, [1000, 0]):
            R._fetch_rates = lambda: parsed
            via_sheet = public(st_type, period, ageing, principal)
            assert via_sheet == builtin(st_type, period, ageing, principal), (prod, st_type, ageing, period, principal, via_sheet)
            n += 1
# sheet unreachable -> built-in rates
def boom(): raise RuntimeError("no secrets")
R._fetch_rates = boom
assert hp.get_waiver_percentage_hp("Lump Sum", "1 month", "> 3 years", 5) == hp._builtin_waiver_hp("Lump Sum", "1 month", "> 3 years", 5)
assert hp.campaign_rates_hp() == hp.CAMPAIGN_RATES_HP
# campaigns
R._fetch_rates = lambda: parsed
assert hp.campaign_rates_hp() == hp.CAMPAIGN_RATES_HP
for y in [5, 8, 12]: assert hp.get_campaign_waiver_hp("Super Aggressive", y)["principalWaiverPercent"] == {5:25, 8:45, 12:65}[y]
assert parsed["cc_campaign"] == sorted(cc.NEW_MATRIX_TIERS_CC, reverse=True)
assert cc.get_new_matrix_waiver_cc(16, 1)["principalWaiverPercent"] == 30 and cc.get_new_matrix_waiver_cc(5, 1) is None
# an edited sheet value wins
parsed["HP"][(True, "Lump Sum", "> 3 years", "Any")]["bankFeeWaiverPercent"] = 40
assert hp.get_waiver_percentage_hp("Lump Sum", "2 months", "> 3 years", 5)["bankFeeWaiverPercent"] == 40
print(f"OK: {n} combinations match")
