"""10 strategii BTC/USD na wirtualnych pieniądzach, od jednej daty startu."""
import ccxt
import pandas as pd
import streamlit as st

START = pd.Timestamp("2026-12-28", tz="UTC")  # nie zmieniaj w trakcie testu
KAPITAL = 10_000.0
KOSZT = 0.0015  # prowizja 0,1% + poślizg 0,05%
GODZINA = 3_600_000


@st.cache_data(ttl=300)
def pobierz(start):
    gielda = ccxt.coinbase({"enableRateLimit": True})
    od = int(start.timestamp() * 1000) - 300 * GODZINA  # zapas na wskaźniki
    teraz = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    wiersze = {}
    while od < teraz:
        for w in gielda.fetch_ohlcv("BTC/USD", "1h", since=od, limit=300):
            wiersze[w[0]] = w
        od += 300 * GODZINA
    wiersze = [wiersze[t] for t in sorted(wiersze)]
    df = pd.DataFrame(wiersze, columns=["ts", "open", "high", "low", "close", "volume"])
    # tylko zamknięte świece
    return df[df.ts + GODZINA <= pd.Timestamp.now(tz="UTC").timestamp() * 1000].reset_index(drop=True)


def stan(kup, sprzedaj):
    """1 = trzymamy BTC, 0 = trzymamy USD."""
    s = pd.Series(float("nan"), index=kup.index)
    s[kup] = 1
    s[sprzedaj] = 0
    return s.ffill().fillna(0)


def strategie(df):
    c = df.close
    ema = lambda n: c.ewm(span=n, adjust=False).mean()
    sma = lambda n: c.rolling(n).mean()
    d = c.diff()
    zysk = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    strata = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rsi = 100 * zysk / (zysk + strata)
    macd = ema(12) - ema(26)
    linia = macd.ewm(span=9, adjust=False).mean()
    dolna = sma(20) - 2 * c.rolling(20).std()
    return {
        "Kup i trzymaj": pd.Series(1.0, index=c.index),
        "EMA 9/21": (ema(9) > ema(21)).astype(float),
        "EMA 20/50": (ema(20) > ema(50)).astype(float),
        "SMA 50/200": (sma(50) > sma(200)).astype(float),
        "RSI odbicie": stan(rsi < 30, rsi > 55),
        "MACD": (macd > linia).astype(float),
        "Bollinger": stan(c < dolna, c > sma(20)),
        "Wybicie 24h": stan(c > df.high.rolling(24).max().shift(), c < df.low.rolling(12).min().shift()),
        "Momentum 24h": (c > c.shift(24)).astype(float),
        "Trend i cofnięcie": stan((c > ema(200)) & (rsi < 40), (rsi > 60) | (c < ema(200))),
    }


def symuluj(df, pozycja, start):
    # sygnał z zamkniętej świecy, transakcja po cenie otwarcia następnej
    p = pozycja.shift().fillna(0)
    maska = df.ts >= start.timestamp() * 1000
    d, p = df[maska], p[maska]
    usdt, btc, ile, krzywa = KAPITAL, 0.0, 0, []
    for chce, otw, zam in zip(p, d.open, d.close):
        if chce and not btc:
            btc, usdt, ile = usdt * (1 - KOSZT) / otw, 0.0, ile + 1
        elif not chce and btc:
            usdt, btc, ile = btc * otw * (1 - KOSZT), 0.0, ile + 1
        krzywa.append(usdt + btc * zam)
    czas = pd.to_datetime(d.ts, unit="ms", utc=True).dt.tz_convert("Europe/Warsaw")
    return pd.Series(krzywa, index=czas), ile


st.title("Wyścig 10 strategii BTC/USD")
st.caption("Prawdziwe ceny, wirtualne pieniądze. Świece godzinowe.")
if st.button("Odśwież dane"):
    pobierz.clear()
OPCJE = ["Wyścig od 28.12.2026", "Ostatnie 6 miesięcy (historia)"]
okres = st.radio("Okres", OPCJE)
poczatek = START if okres == OPCJE[0] else pd.Timestamp.now(tz="UTC").floor("D") - pd.DateOffset(months=6)
if okres == OPCJE[1]:
    st.warning("To test na przeszłości. Nie pokazuje, co strategie zarobią w przyszłości.")


@st.fragment(run_every=300)  # odświeżanie co 5 minut
def panel():
    try:
        df = pobierz(poczatek)
    except Exception as blad:
        st.error(f"Nie udało się pobrać danych: {blad}")
        return
    if not (df.ts >= poczatek.timestamp() * 1000).any():
        st.info("Czekamy na pierwszą zamkniętą świecę od startu.")
        return

    krzywe, tabela = {}, []
    for nazwa, pozycja in strategie(df).items():
        k, ile = symuluj(df, pozycja, poczatek)
        krzywe[nazwa] = k
        tabela.append({
            "Strategia": nazwa,
            "Wynik %": round((k.iloc[-1] / KAPITAL - 1) * 100, 2),
            "Największy spadek %": round((k / k.cummax().clip(lower=KAPITAL) - 1).min() * 100, 2),
            "Transakcje": ile,
        })
    ranking = pd.DataFrame(tabela).sort_values("Wynik %", ascending=False)
    aktywne = ranking[ranking["Transakcje"] > 0]
    if not aktywne.empty:
        zysk = aktywne.iloc[0]
        spokoj = aktywne.loc[aktywne["Największy spadek %"].idxmax()]
        st.metric("Najwyższy wynik", zysk["Strategia"], f"{zysk['Wynik %']}%")
        st.metric("Najmniejszy spadek", spokoj["Strategia"], f"spadek {spokoj['Największy spadek %']}%", delta_color="off")
        st.caption("To opis dotychczasowego okresu, nie prognoza ani gwarancja bezpieczeństwa.")
    st.dataframe(ranking, hide_index=True)
    st.line_chart(pd.DataFrame(krzywe))
    st.download_button("Pobierz ranking (CSV)", ranking.to_csv(index=False), "ranking.csv")


panel()
