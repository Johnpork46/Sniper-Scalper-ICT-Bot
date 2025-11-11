import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import time
from datetime import datetime, timedelta 
import requests 

# --- CONFIGURATION & DESIGN ÉPURÉ ---
st.set_page_config(
    page_title="Scalper Sniper V37 - SCANNER STABLE", 
    layout="wide", 
    menu_items={'About': "Outil d'analyse ICT/SMC Algorithmique. V37 (Scanner)."}
)

# Palettes de couleurs
SUCCESS_COLOR = "#00a359"
ERROR_COLOR = "#c13b30"
WARNING_COLOR = "#ff9800"
BACKGROUND_COLOR = "#121212"

st.markdown(f"""
<style>
/* ... (Styles CSS inchangés) ... */
#MainMenu {{visibility: hidden;}}
footer {{visibility: hidden;}}
.stApp {{ background-color: {BACKGROUND_COLOR}; color: #f0f0f0; }}
.stMetric {{ background-color: #1e1e1e; border-radius: 8px; padding: 10px; border: 1px solid #333; }}
.order-box {{ background-color: #1e1e1e; padding: 15px; border-radius: 10px; border-left: 5px solid {SUCCESS_COLOR}; color: white; }}
.order-box.long {{ border-left: 5px solid {SUCCESS_COLOR}; }}
.order-box.short {{ border-left: 5px solid {ERROR_COLOR}; }}
</style>
""", unsafe_allow_html=True)

st.title("🎯 SNIPER SCALPER V37 (Mode Scanner Global)")

# --- Paramètres Globaux ---
MINIMUM_CONFIDENCE_SCORE = 3.5 
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1437602999303405740/-WPhixbAP6D5U-xUD55SwtB4qj4crfcgzsqHl0XMQmynj3r-MiiWAkRmVsPL7cWVicih"
ACTUALISATION_DELAI = 120 
RISK_REWARD_RATIO = 3.0 
AVAILABLE_TICKERS = {
    "Bitcoin (Crypto)": "BTC-USD",
    "Ethereum (Crypto)": "ETH-USD",
    "Or (Forex)": "GC=F", 
    "GBP/USD (Forex)": "GBPUSD=X",
    "Solana (Crypto)": "SOL-USD",
}
ENTRY_TIMEFRAME = "15m" 
HIGH_TIMEFRAMES = ["4h", "1d"]
PERIOD = "60d" 
LOOKBACK_SWING = 5 

st.caption(f"Le bot scanne {len(AVAILABLE_TICKERS)} actifs en boucle. Seuil de confiance > {MINIMUM_CONFIDENCE_SCORE}.")

# --- FONCTIONS D'ALERTE DISCORD ---

def send_discord_notification(signal_data):
    """Envoie une alerte formatée sur Discord."""
    
    color_code = 65280 if "LONG" in signal_data['Type'] else 16711680 
    
    embed = {
        "title": f"🔔 {signal_data['Type']} {signal_data['Ticker']} | Confiance: {signal_data['Confiance']}/6.5",
        "description": f"**Risque Niveau :** {signal_data['Risk_Level']}",
        "color": color_code, 
        "fields": [
            {"name": "🎯 Entrée (E)", "value": f"**{signal_data['Entry_Price']}**", "inline": False},
            {"name": "❌ Stop Loss (SL)", "value": f"{signal_data['SL_Price']}", "inline": True},
            {"name": "✅ Take Profit (TP)", "value": f"{signal_data['TP_Price']} (R:{signal_data['RR_Ratio']})", "inline": True},
        ],
        "footer": {"text": "Agir rapidement ! Filtré pour PF 2.11."}
    }
    
    payload = {
        "content": f"🚨 NOUVEL ORDRE SNIPER DISPONIBLE SUR {signal_data['Ticker']} 🚨",
        "embeds": [embed]
    }
    
    try:
        requests.post(DISCORD_WEBHOOK_URL, json=payload)
    except Exception as e:
        print(f"Erreur d'envoi Discord: {e}")

# --- FONCTIONS D'ANALYSE (Reste du bot) ---

def get_price_format_string(ticker):
    if ticker in ["GBPUSD=X"]: return ",.5f" 
    else: return ",.2f" 

def evaluate_risk(confidence):
    if confidence >= 5.5: return "Très Faible (Institutionnel)", "#00a359"
    elif confidence >= 4.5: return "Faible", "#38b000"
    elif confidence >= 3.0: return "Moyen", "#ffc300"
    elif confidence >= 2.0: return "Élevé", "#ff0000"
    else: return "Très Élevé (FORCÉ)", "#8b0000"

def calculate_vwap(df):
    if 'Volume' not in df.columns: return None
    try:
        if df['Volume'].isnull().all().item() or df['Volume'].sum() == 0: return None
    except Exception: return None 
    df['TP'] = (df['High'] + df['Low'] + df['Close']) / 3
    df['TP_Vol'] = df['TP'] * df['Volume']
    df['Cum_TP_Vol'] = df['TP_Vol'].cumsum()
    df['Cum_Volume'] = df['Volume'].cumsum()
    df['VWAP'] = df['Cum_TP_Vol'] / df['Cum_Volume']
    return df['VWAP'].iloc[-1].item()

@st.cache_data(ttl=60) 
def load_data(ticker, interval, period):
    data = yf.download(ticker, period=period, interval=interval)
    if data.empty: return None
    data.index = data.index.tz_localize(None) 
    return data

def get_high_timeframe_bias(df_high):
    if df_high is None or df_high.empty or len(df_high) < 10: return "Indéterminé", None
    window = 10 
    df_high['is_swing_high'] = df_high['High'] == df_high['High'].rolling(window=window, center=True).max()
    df_high['is_swing_low'] = df_high['Low'] == df_high['Low'].rolling(window=window, center=True).min()
    highs = df_high[df_high['is_swing_high']].tail(3)
    lows = df_high[df_high['is_swing_low']].tail(3)
    if len(highs) < 2 or len(lows) < 2: return "Consolidation", None
        
    last_high = highs['High'].iloc[-1].item()
    prev_high = highs['High'].iloc[-2].item()
    last_low = lows['Low'].iloc[-1].item()
    prev_low = lows['Low'].iloc[-2].item()
    is_bullish = (last_high > prev_high) and (last_low > prev_low)
    is_bearish = (last_high < prev_high) and (last_low < prev_low)
    
    if is_bullish: return "Haussier (BOS)", last_low
    elif is_bearish: return "Baissier (BOS)", last_high
    else: return "Consolidation", None

def calculate_fib_ote(df):
    if df is None or df.empty or len(df) < 5: return None
    window = 5
    df['is_swing_high'] = df['High'] == df['High'].rolling(window=window, center=True).max()
    df['is_swing_low'] = df['Low'] == df['Low'].rolling(window=window, center=True).min()
    highs = df[df['is_swing_high']]
    lows = df[df['is_swing_low']]

    if len(highs) < 2 or len(lows) < 2: return None

    long_swing_low = lows['Low'].iloc[-2].item()
    long_swing_high = highs['High'].iloc[-1].item()
    short_swing_high = highs['High'].iloc[-2].item()
    short_swing_low = lows['Low'].iloc[-1].item()
    
    if abs(long_swing_high - long_swing_low) > abs(short_swing_high - short_swing_low):
        swing_low = long_swing_low; swing_high = long_swing_high; direction = 'LONG'
    else:
        swing_low = short_swing_low; swing_high = short_swing_high; direction = 'SHORT'
        
    diff = swing_high - swing_low
    
    if direction == 'LONG':
        ote_high = swing_high - (diff * 0.62); ote_low = swing_high - (diff * 0.79)
        entry = (ote_high + ote_low) / 2; sl = swing_low
        return {'direction': 'LONG', 'entry': entry, 'sl': sl, 'ote_zone': (ote_low, ote_high)}
    
    else: # SHORT
        ote_high = swing_low + (diff * 0.79); ote_low = swing_low + (diff * 0.62)
        entry = (ote_high + ote_low) / 2; sl = swing_high
        return {'direction': 'SHORT', 'entry': entry, 'sl': sl, 'ote_zone': (ote_low, ote_high)}

def detect_breaker_block(df, lookback=20):
    df['is_swing_high'] = df['High'] == df['High'].rolling(window=3, center=True).max()
    df['is_swing_low'] = df['Low'] == df['Low'].rolling(window=3, center=True).min()
    recent_swings = df.iloc[-lookback:].copy()
    bullish_bb = None; bearish_bb = None 

    for i in range(len(recent_swings) - 1, 3, -1):
        is_swing_low_prev = recent_swings['is_swing_low'].iloc[i-3].item()
        close_current = recent_swings['Close'].iloc[i].item()
        low_swing = recent_swings['Low'].iloc[i-3].item()
        if is_swing_low_prev and close_current < low_swing:
            bullish_bb = recent_swings['High'].iloc[i-2].item(); break
            
    for i in range(len(recent_swings) - 1, 3, -1):
        is_swing_high_prev = recent_swings['is_swing_high'].iloc[i-3].item()
        close_current = recent_swings['Close'].iloc[i].item()
        high_swing = recent_swings['High'].iloc[i-3].item()
        if is_swing_high_prev and close_current > high_swing:
            bearish_bb = recent_swings['Low'].iloc[i-2].item(); break
            
    return {'bullish': bullish_bb, 'bearish': bearish_bb}

def check_dpa(df, entry_price, direction):
    recent_high = df['High'].tail(50).max().item()
    recent_low = df['Low'].iloc[50:].min().item()
    median = (recent_high + recent_low) / 2
    if direction == 'LONG': return entry_price < median
    else: return entry_price > median

def check_killzone():
    now_utc = datetime.utcnow()
    hour = now_utc.hour
    if 7 <= hour < 10: return "Killzone Londres (Volatilité)"
    elif 12 <= hour < 15: return "Killzone New York (Volatilité)"
    else: return "Hors KZ (Faible volatilité)"

def detect_liquidity_sweep(df, lookback=10):
    if len(df) < lookback + 2: return None
    low_prev = df['Low'].iloc[-2].item()
    low_before = df['Low'].iloc[-3].item()
    if low_prev < low_before:
        if df['Close'].iloc[-1].item() > df['Open'].iloc[-1].item() and df['Close'].iloc[-1].item() > df['High'].iloc[-2].item():
            return "Bullish LS (Low Chassé)"

    high_prev = df['High'].iloc[-2].item()
    high_before = df['High'].iloc[-3].item()
    if high_prev > high_before:
        if df['Close'].iloc[-1].item() < df['Open'].iloc[-1].item() and df['Close'].iloc[-1].item() < df['Low'].iloc[-2].item():
            return "Bearish LS (High Chassé)"
    return None

# CORRECTION: Ajout du paramètre Ticker
def detect_judas_swing(df_entry, ticker, selected_asset_name):
    df_daily = load_data(ticker, "1d", "5d")
    if df_daily is None or len(df_daily) < 2: return None, None
    prev_day_high = df_daily['High'].iloc[-2].item()
    prev_day_low = df_daily['Low'].iloc[-2].item()
    current_time_utc = datetime.utcnow()
    
    if "Forex" in selected_asset_name or current_time_utc.hour in range(7, 15):
        if df_entry['High'].iloc[-1].item() > prev_day_high and df_entry['Close'].iloc[-1].item() < prev_day_high:
            return "Bearish (Liquidity grab High)", prev_day_high
        if df_entry['Low'].iloc[-1].item() < prev_day_low and df_entry['Close'].iloc[-1].item() > prev_day_low:
            return "Bullish (Liquidity grab Low)", prev_day_low
    return None, None

def calculate_standard_deviation_target(ticker, entry, sl, direction, lookback_days=5):
    df_daily = load_data(ticker, "1d", "30d")
    if df_daily is None: return None
    
    df_daily = df_daily.copy() 
    df_daily['H-L'] = df_daily['High'] - df_daily['Low']
    df_daily['H-Cp'] = np.abs(df_daily['High'] - df_daily['Close'].shift(1))
    df_daily['L-Cp'] = np.abs(df_daily['Low'] - df_daily['Close'].shift(1))
    df_daily['TR'] = df_daily[['H-L', 'H-Cp', 'L-Cp']].max(axis=1)
    
    std_dev = df_daily['TR'].tail(lookback_days).std()
    
    if std_dev == 0 or np.isnan(std_dev): return None
    
    target_distance = std_dev * 2 
    
    if direction == 'LONG': tp = entry + target_distance
    else: tp = entry - target_distance
    return tp

# --- INTERFACE ET LOGIQUE D'ACTUALISATION ---

if 'last_update' not in st.session_state: st.session_state.last_update = datetime.now()

# Sidebar pour la sélection (contrôle l'affichage, pas le scan)
with st.sidebar:
    st.header("⚙️ Configuration d'Affichage")
    selected_asset_name = st.selectbox("Afficher l'Actif :", list(AVAILABLE_TICKERS.keys()))
    
    st.markdown("---")
    st.subheader("⏱️ Contrôle des Données")
    
    if st.button("Actualiser les Données", use_container_width=True):
        st.cache_data.clear()
        st.session_state.last_update = datetime.now()
        st.rerun() 
    
    st.caption(f"Dernière actualisation : {st.session_state.last_update.strftime('%H:%M:%S')}")
    st.caption(f"Scan global toutes les {ACTUALISATION_DELAI} secondes.")

# --- 1. SCANNER GLOBAL (BOUCLE D'ANALYSE) ---
# Le bot scanne tous les actifs en arrière-plan.

display_data = {}
order_info_display = None 

with st.spinner(f"Scan en cours des {len(AVAILABLE_TICKERS)} actifs... (Actualisation toutes les {ACTUALISATION_DELAI}s)"):
    for asset_name, ticker in AVAILABLE_TICKERS.items():
        
        # 1. Charger les données pour cet actif
        df_15m = load_data(ticker, "15m", "60d")
        df_4h = load_data(ticker, "4h", "60d")
        df_1d = load_data(ticker, "1d", "60d")
        
        if df_15m is None or df_4h is None or df_1d is None:
            continue 

        # 2. Analyse MTFA et Outils
        bias, level = get_high_timeframe_bias(df_4h)
        ote_setup = calculate_fib_ote(df_15m)
        liquidity_sweep = detect_liquidity_sweep(df_15m)
        breaker_blocks = detect_breaker_block(df_15m)
        killzone_status = check_killzone()
        
        # --- CORRECTION V37 (Ligne 298) ---
        judas_swing_status, judas_level = detect_judas_swing(df_15m, ticker, asset_name)
        # --- FIN CORRECTION ---
        
        main_bias = bias
        vwap_price = calculate_vwap(df_15m.copy())
        
        # 3. Logique d'Exécution (Alerte)
        if ote_setup:
            direction = ote_setup['direction']
            entry = ote_setup['entry']
            sl = ote_setup['sl']
            
            tp_sd = calculate_standard_deviation_target(ticker, entry, sl, direction)
            tp = tp_sd if tp_sd else entry + (entry - sl) * RISK_REWARD_RATIO
            
            is_aligned = (direction == 'LONG' and "Haussier" in main_bias) or (direction == 'SHORT' and "Baissier" in main_bias)
            if "Consolidation" in main_bias: is_aligned = True
                
            dpa_check = check_dpa(df_15m, entry, direction)
            
            confidence = 0.0
            if dpa_check: confidence += 1 
            if "Killzone" in killzone_status: confidence += 1 
            if is_aligned and "Consolidation" not in main_bias: confidence += 1 
            if liquidity_sweep: confidence += 1 
            if breaker_blocks['bullish'] and direction == 'LONG': confidence += 0.5
            if breaker_blocks['bearish'] and direction == 'SHORT': confidence += 0.5
            
            vwap_check = False
            if vwap_price:
                if direction == 'LONG' and entry < vwap_price: vwap_check = True
                elif direction == 'SHORT' and entry > vwap_price: vwap_check = True
            if vwap_check: confidence += 1
            
            if judas_swing_status and (("Bullish" in judas_swing_status and direction == 'LONG') or ("Bearish" in judas_swing_status and direction == 'SHORT')): confidence += 1
            
            # --- FILTRE D'OPTIMISATION APPLIQUÉ (3.5) ---
            if dpa_check and confidence >= MINIMUM_CONFIDENCE_SCORE:
                risk_level, risk_color = evaluate_risk(confidence)
                
                price_format_alert = get_price_format_string(ticker)
                entry_f = f"{entry:{price_format_alert}}"
                sl_f = f"{sl:{price_format_alert}}"
                tp_f = f"{tp:{price_format_alert}}"

                order_info = {
                    'direction': direction,
                    'confidence': confidence,
                    'risk_level': risk_level,
                    'risk_color': risk_color,
                    'vwap_check': ("OK" if vwap_check else "FAIBLE"),
                    'judas_check': ("OK" if judas_swing_status else "N/A"),
                    'entry_f': entry_f, 'sl_f': sl_f, 'tp_f': tp_f
                }
                
                # --- ENVOI DE LA NOTIFICATION DISCORD ---
                signal_data_discord = {
                    "Type": "ACHAT (LONG)" if direction == 'LONG' else "VENTE (SHORT)",
                    "Ticker": ticker,
                    "Confiance": f"{confidence:.1f}",
                    "Risk_Level": risk_level,
                    "Entry_Price": entry_f,
                    "SL_Price": sl_f,
                    "TP_Price": tp_f,
                    "RR_Ratio": f"{RISK_REWARD_RATIO:.2f}:1",
                }
                send_discord_notification(signal_data_discord)
            else:
                order_info = None
        else:
            order_info = None

        # 4. Stocker les résultats pour l'actif SÉLECTIONNÉ (Affichage)
        if asset_name == selected_asset_name:
            PRICE_FORMAT = get_price_format_string(ticker)
            last_close_np = df_15m['Close'].values[-1]
            if pd.isna(last_close_np):
                st.error("Prix de clôture non disponible pour l'actif sélectionné.")
                st.stop()
            
            display_data = {
                'asset_name': asset_name,
                'last_close': float(last_close_np),
                'bias': bias,
                'killzone_status': killzone_status,
                'judas_swing_status': judas_swing_status,
                'liquidity_sweep': liquidity_sweep,
                'vwap_price': vwap_price,
                'breaker_blocks': breaker_blocks,
                'ote_setup': ote_setup,
                'df_entry_chart': df_15m['Close'].tail(100)
            }
            order_info_display = order_info 


# --- 2. AFFICHAGE DE L'ACTIF SÉLECTIONNÉ ---

if not display_data:
    st.error(f"Impossible de charger les données pour l'affichage de {selected_asset_name}.")
    st.stop()

st.header(f"Analyse {display_data['asset_name']} | Prix: **${display_data['last_close']:{PRICE_FORMAT}}$**")
st.markdown("---")

col_bias, col_confluence = st.columns([1, 2])

# --- Col 1: Biais Principal ---
with col_bias:
    st.subheader("🧭 Biais Principal (4H/1D)")
    color = SUCCESS_COLOR if "Haussier" in display_data['bias'] else (ERROR_COLOR if "Baissier" in display_data['bias'] else WARNING_COLOR)
    st.markdown(f"**UT 4H :** <span style='color: {color};'>{display_data['bias']}</span>", unsafe_allow_html=True)
    
    st.markdown("---")
    st.subheader("⏱️ Saisonnalité")
    color_kz = ERROR_COLOR if "Killzone" in display_data['killzone_status'] else SUCCESS_COLOR
    st.markdown(f"**KZ :** <span style='color: {color_kz};'>{display_data['killzone_status']}</span>", unsafe_allow_html=True)
    
    if display_data['judas_swing_status'] is not None:
        judas_color = ERROR_COLOR if "Bearish" in display_data['judas_swing_status'] else SUCCESS_COLOR
        judas_text = display_data['judas_swing_status']
    else:
        judas_color = WARNING_COLOR; judas_text = 'Aucun swing de liquidité récent'
        
    st.markdown(f"**Judas Swing :** <span style='color: {judas_color};'>{judas_text}</span>", unsafe_allow_html=True)


# --- Col 2: Confluences & Outils ---
with col_confluence:
    st.subheader("🔬 Outils de Confluence (15m)")
    
    st.metric("Liquidity Sweep (LS)", display_data['liquidity_sweep'] if display_data['liquidity_sweep'] else "Aucune détection récente")
    
    if display_data['vwap_price']:
        vwap_f = f"{display_data['vwap_price']:{PRICE_FORMAT}}"
        vwap_color = SUCCESS_COLOR if display_data['last_close'] > display_data['vwap_price'] else ERROR_COLOR
        st.markdown(f"**<span style='color: {vwap_color};'>VWAP : ${vwap_f}$</span>**", unsafe_allow_html=True)
    else:
        st.markdown(f"**<span style='color: {WARNING_COLOR};'>VWAP : N/A</span>**", unsafe_allow_html=True)
    
    bb = display_data['breaker_blocks']
    bb_bullish_str = f"Bullish BB: ${bb['bullish']:{PRICE_FORMAT}}$" if bb['bullish'] else "Bullish BB: N/A"
    bb_bearish_str = f"Bearish BB: ${bb['bearish']:{PRICE_FORMAT}}$" if bb['bearish'] else "Bearish BB: N/A"
    st.markdown(f"<span style='color: {SUCCESS_COLOR};'>{bb_bullish_str}</span>", unsafe_allow_html=True)
    st.markdown(f"<span style='color: {ERROR_COLOR};'>{bb_bearish_str}</span>", unsafe_allow_html=True)

    st.markdown("---")
    st.subheader("4. 💥 ORDRE D'EXÉCUTION 💥")

# Affichage de l'ordre (seulement si confiance > 3.5)
if order_info_display:
    
    type_str = "ACHAT (LONG)" if order_info_display['direction'] == 'LONG' else "VENTE (SHORT)"
    icon = "✅" if order_info_display['direction'] == 'LONG' else "❌"
    css_class = "long" if order_info_display['direction'] == 'LONG' else "short"
    order_box_style = f"border-left: 5px solid {order_info_display['risk_color']};"
    
    st.markdown(f"""
    <div class="order-box {css_class}" style="{order_box_style}">
        <h3 style="margin-top: 0px; color: white;">{icon} ORDRE DE {type_str} | Risque : {order_info_display['risk_level']}</h3>
        <p style="font-size: 1.1em; margin-bottom: 5px;">
            **🎯 ENTRÉE (Zone OTE & DPA) :** <span style="font-size: 1.5em; font-weight: bold;">${order_info_display['entry_f']}$</span>
        </p>
        <p>
            **❌ STOP LOSS (SL) :** <span style="font-weight: bold;">${order_info_display['sl_f']}$</span> | 
            **✅ TAKE PROFIT (TP) :** <span style="font-weight: bold;">${order_info_display['tp_f']}$</span>
        </p>
        <p style="font-size: 0.8em; margin-top: 10px;">
            Filtres: **Judas Swing ({order_info_display['judas_check']}), VWAP ({order_info_display['vwap_check']}).** Score: {order_info_display['confidence']:.1f}/6.5.
        </p>
    </div>
    """, unsafe_allow_html=True)
    
else:
    st.warning("⚠️ **PAS D'ORDRE ACTUEL (FILTRE ACTIF)**")
    st.write(f"Le bot attend un setup avec une confiance supérieure à {MINIMUM_CONFIDENCE_SCORE} pour {selected_asset_name}.")

st.markdown("---")
st.subheader(f"Graphique {selected_asset_name} ({ENTRY_TIMEFRAME})")
st.line_chart(display_data['df_entry_chart'])

# --- GESTION DE L'ACTUALISATION AUTOMATIQUE ---
time.sleep(ACTUALISATION_DELAI)
st.rerun()