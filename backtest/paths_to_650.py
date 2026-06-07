"""The honest paths to €650/month (€7,800/yr). The lever is CAPITAL x RETURN, and
the FTMO 10% drawdown cap fixes the max sustainable return of a real edge. So the
question becomes: how much capital, via which route.
"""
TARGET_EUR_MO = 650
TARGET_EUR_YR = TARGET_EUR_MO * 12
EURUSD = 1.08

# The validated edge, FTMO-safe (<10% DD):
EDGE_CAGR = 0.019          # 1.9%/yr gross
SPLIT = 0.85               # avg prop profit split

print(f"TARGET: €{TARGET_EUR_MO}/mo = €{TARGET_EUR_YR:,}/yr\n")

print("=== PATH A — PROP FIRM, scaling the real edge by SIZE (not leverage) ===")
# net to trader per $ funded = EDGE_CAGR * SPLIT, converted to EUR
net_eur_per_usd = EDGE_CAGR * SPLIT / EURUSD
funded_usd_needed = TARGET_EUR_YR / net_eur_per_usd
print(f"  Edge nets you {net_eur_per_usd*100:.3f}% (EUR) per $1 funded, per year.")
print(f"  Funded capital needed: ${funded_usd_needed:,.0f}")
print(f"  = ~{funded_usd_needed/200_000:.1f} maxed $200k FTMO accounts (each passed & kept alive).")
print("  Reality: multiple challenge fees, multiple accounts, still VARIABLE month to month,")
print("  any one account can die on a single rule breach. Fragile, but mathematically possible.\n")

print("=== PATH B — YOUR OWN capital, invested sanely (reliable) ===")
for ret, label in [(0.04, "4% safe-withdrawal"), (0.07, "7% balanced long-term"),
                   (0.10, "10% equity-heavy (bigger swings)")]:
    cap = TARGET_EUR_YR / ret
    print(f"  At {label:32}: need €{cap:,.0f} of your own capital")
print("  No challenge fees, no rule-breach wipeouts, far more reliable for a FIXED bill.\n")

print("=== PATH C — own account, run the edge at high leverage (NOT recommended) ===")
# to make TARGET on own capital C at edge Calmar 0.20 -> required return r, DD = r/0.20
calmar = 0.20
for cap in (50_000, 100_000):
    req_ret = TARGET_EUR_YR / cap
    dd = req_ret / calmar
    print(f"  €{cap:,} own capital -> need {req_ret*100:.0f}%/yr -> implied drawdown ~{dd*100:.0f}%")
print("  A 50-100% drawdown is how most accounts blow up. This is the gambling route.\n")

print("=== BOTTOM LINE ===")
print(f"  €650/mo reliably = ~€{TARGET_EUR_YR/0.07:,.0f} of capital at a sane 7%/yr,")
print(f"  OR ~${funded_usd_needed:,.0f} of funded prop allocation running the real edge.")
print("  There is no version where leverage on $100k turns ~2%/yr into €650/mo within FTMO rules.")
