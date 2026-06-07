"""Translate the user's real goal — €650/month to cover a mortgage — into the
monthly % an FTMO 100k account must actually earn, and compare it to what the
validated RSI(2) edge realistically delivers at FTMO-safe drawdown.

Accounts for the two things people forget: the profit SPLIT (you keep ~80-90%, not
100%) and the EUR/USD conversion (the account is in USD, the mortgage in EUR).
"""

ACCOUNT_USD = 100_000
EURUSD = 1.08          # ~current
TARGET_EUR = 650       # monthly mortgage payment

print("GOAL: €650/month from a $100k FTMO account\n")
for split in (0.80, 0.90):
    gross_eur = TARGET_EUR / split
    gross_usd = gross_eur * EURUSD
    pct_month = gross_usd / ACCOUNT_USD * 100
    pct_year = ((1 + pct_month / 100) ** 12 - 1) * 100
    calmar_needed = pct_year / 10.0  # at the FTMO 10% DD cap
    print(f"profit split {split*100:.0f}%  -> gross ${gross_usd:,.0f}/mo = "
          f"{pct_month:.2f}%/mo ({pct_year:.1f}%/yr)  -> needs Calmar ~{calmar_needed:.2f}")

print("\nWHAT THE VALIDATED EDGE ACTUALLY DELIVERS (diversified RSI2, FTMO-safe <10% DD):")
edge_cagr = 1.9        # %/yr at risk 0.5%, Calmar ~0.20 (from portfolio backtest)
gross_usd_yr = ACCOUNT_USD * edge_cagr / 100
for split in (0.80, 0.90):
    net_eur_mo = gross_usd_yr * split / EURUSD / 12
    print(f"  {edge_cagr:.1f}%/yr gross, split {split*100:.0f}% -> ≈ €{net_eur_mo:,.0f}/month to you")

print("\nGAP: target €650/mo vs realistic ~€110-130/mo  =>  ~5x short.")
print("Closing 5x means 5x the drawdown (~50%) — instant FTMO breach.")
