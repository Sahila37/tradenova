"""Ready-made stock lists, so nobody has to type 50 symbols. Names are NSE trading symbols (yfinance adds '.NS').
NIFTY 50 constituents follow the NSE index file dated 19 Aug 2026; the index is reviewed twice a year, so this list
drifts. A symbol that the data source does not know simply shows an error row; it never breaks a scan."""
NIFTY50 = (
    "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK", "BAJAJ-AUTO", "BAJAJFINSV", "BAJFINANCE", "BEL", "BHARTIARTL",
    "CIPLA", "COALINDIA", "DRREDDY", "EICHERMOT", "ETERNAL", "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HINDALCO",
    "HINDUNILVR", "ICICIBANK", "INDIGO", "INFY", "ITC", "JIOFIN", "JSWSTEEL", "KOTAKBANK", "LT", "M&M",
    "MARUTI", "MAXHEALTH", "NESTLEIND", "NTPC", "ONGC", "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN",
    "SUNPHARMA", "TATACONSUM", "TATASTEEL", "TCS", "TECHM", "TITAN", "TMPV", "TRENT", "ULTRACEMCO", "WIPRO",
)
# Approximate NIFTY NEXT 50 list (from memory of the index as it stood in 2025-26; it drifts and some names may have
# changed). Symbols the data source does not know are skipped and counted, never invented.
NIFTY_NEXT50 = (
    "ABB", "ADANIENSOL", "ADANIGREEN", "ADANIPOWER", "AMBUJACEM", "BAJAJHLDNG", "BANKBARODA", "BERGEPAINT", "BOSCHLTD", "BRITANNIA",
    "CANBK", "CGPOWER", "CHOLAFIN", "DABUR", "DIVISLAB", "DLF", "DMART", "GAIL", "GODREJCP", "HAVELLS",
    "HAL", "HYUNDAI", "ICICIGI", "ICICIPRULI", "INDHOTEL", "IOC", "IRCTC", "IRFC", "JINDALSTEL", "JSWENERGY",
    "LICI", "LODHA", "LTIM", "MARICO", "MOTHERSON", "NAUKRI", "PFC", "PIDILITIND", "PNB", "RECLTD",
    "SHREECEM", "SIEMENS", "SWIGGY", "TATAPOWER", "TORNTPHARM", "TVSMOTOR", "UNITDSPR", "VBL", "VEDL", "ZYDUSLIFE",
)
PRESETS = {"nifty50": NIFTY50, "niftynext50": NIFTY_NEXT50}
