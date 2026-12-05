import threading
import time
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract

plt.style.use('dark_background')
SYMBOL = 'SPY'

class LiveSurfaceApp(EClient, EWrapper):

    def __init__(self):
        EClient.__init__(self, self)
        self.iv_dict = {}
        self.id_map = {}
        self.expirations = []
        self.strikes = []
        self.spot_price = 0
        self.underlying_conId = 0
        self.resolved = threading.Event()
        self.chain_resolved = threading.Event()

    def connectAck(self):
        print("TWS Acknowledged Connection")

    def error(self, reqId, errorCode, errorString):
        if errorCode not in[2104, 2106, 2108, 2158, 2176]:
            print(reqId, errorCode, errorString)

    def contractDetails(self, reqId, contractsDetails):
        self.underlying_conId = contractsDetails.contract.conId
        self.resolved.set()

    def tickPrice(self, reqId, tickType, price, attrib):
        if reqId == 999 and tickType in [4, 9] and price > 0:
            self.spot_price = price
    
    def securityDefinitionOptionParameter(self, reqId, exchange, underlyingConId, tradingClass, multiplier, expirations, strikes):
        if exchange == 'SMART':
            self.expirations = sorted(list(set(self.expirations + list(expirations))))
            self.strikes = sorted(list(set(self.strikes + [float(s) for s in strikes])))

    def securityDefinitionOptionParameterEnd(self, reqId):
        self.chain_resolved.set()

    def tickOptionComputation(self, reqId, ticktype, tickAttrib, impliedVol, delta, optPrice, pvDividend, gamma, vega, theta, undPrice):
        if ticktype == 13 and impliedVol is not None and 0.0 < impliedVol < 10.0: #only ticktype=13 which is the model iV
            self.iv_dict[reqId] = impliedVol

def run_loop(app):
    app.run()

def start_app(symbol=SYMBOL, num_strikes_around_atm=30):
    app = LiveSurfaceApp()
    app.connect('127.0.0.1', 7497, clientId=35)

    api_thread = threading.Thread(target=run_loop, args=(app,), daemon=True)
    api_thread.start()
    time.sleep(1)

    underlying = Contract()
    underlying.symbol = symbol
    underlying.secType = 'STK'
    underlying.exchange = 'SMART'
    underlying.currency = 'USD'

    app.reqContractDetails(1, underlying)
    app.resolved.wait(timeout=5)

    app.reqMktData(999, underlying, "", False, False, [])
    
    start = time.time()
    while app.spot_price == 0:
        if time.time() - start > 10:
            app.disconnect()
            raise RuntimeError("No spot price received - check your market data subscription")
        time.sleep(.1)
    spot = app.spot_price
    
    app.reqSecDefOptParams(2, symbol, "", "STK", app.underlying_conId)
    app.chain_resolved.wait(timeout=5)

    today = time.strftime("%Y%m%d")
    target_exps = [e for e in app.expirations if e > today][:6]
    
    if app.strikes:
        
        atm_strike = min(app.strikes, key=lambda s: abs(s - spot))
        atm_idx = app.strikes.index(atm_strike)

        
        start_idx = max(0, atm_idx - num_strikes_around_atm)
        end_idx = min(len(app.strikes), atm_idx + num_strikes_around_atm + 1)

        target_strikes = app.strikes[start_idx:end_idx]
    else:
        target_strikes = []
    

    print(f"DEBUG: Spot price is {spot}")
    print(f"DEBUG: Total expirations available: {len(app.expirations)}, Total strikes available: {len(app.strikes)}")
    if app.strikes:
        print(f"DEBUG: Min strike: {min(app.strikes)}, Max strike: {max(app.strikes)}")
    print(f"DEBUG: Found {len(target_exps)} target expirations and {len(target_strikes)} target strikes.")

    req_id = 1000
    for exp in target_exps:
        for strike in target_strikes:
            opt = Contract()
            opt.symbol = symbol
            opt.secType = 'OPT'
            opt.exchange = 'SMART'
            opt.currency = 'USD'
            opt.lastTradeDateOrContractMonth = exp
            opt.strike = strike
            opt.right = 'C' if strike >= spot else 'P' #OTM puts and calls
            app.id_map[req_id] = (exp, strike)

            app.reqMktData(req_id, opt, "106", False, False, [])
            req_id += 1
            time.sleep(.1)
    return app

def live_desktop_plot(app):
    plt.ion()
    fig = plt.figure(figsize=(16, 9))
    fig.canvas.manager.set_window_title("Volatility Surface")
    fig.patch.set_facecolor("#0b0d0f")

    ax_3d = fig.add_subplot(projection='3d')

    print("Implied Volatility Surface Start")

    try:
        while True:
            if not plt.fignum_exists(fig.number):
                break

            current_data = []
            req_ids = list(app.iv_dict.keys())
            for rid in req_ids:
                iv = app.iv_dict[rid]
                exp, strike = app.id_map[rid]
                current_data.append({'Expiry': exp, 'Strike': strike, 'IV': iv})


            # Threshold for visualization
            if len(current_data) > 10:
                df = pd.DataFrame(current_data)
                pivot = df.pivot_table(index='Expiry', columns='Strike', values='IV').sort_index().sort_index(axis=1)
                
                pivot = pivot.interpolate(method='linear', axis=0).bfill(axis=0).ffill(axis=0) #fill nan vertically and horizontal
                pivot = pivot.interpolate(method='linear', axis=1).bfill(axis=1).ffill(axis=1)

                ax_3d.clear()
                ax_3d.set_facecolor('#0b0d0f')
                curr_elev, curr_azim = ax_3d.elev, ax_3d.azim

                if pivot.shape[0] >= 2 and pivot.shape[1] >= 2: 
                    X, Y_idx = np.meshgrid(pivot.columns, np.arange(len(pivot.index)))
                    Z = pivot.values

                    ax_3d.plot_surface(X, Y_idx, Z, cmap='viridis', edgecolor='#1a1a1a', lw=.1, alpha=1)

                    ax_3d.set_yticks(np.arange(len(pivot.index)))
                    ax_3d.set_yticklabels(pivot.index)
                else:
                    ax_3d.text2D(0.5, 0.5, "Sammle mehr Daten...\n(Brauche mind. 2 Expirations und 2 Strikes)", 
                                    transform=ax_3d.transAxes, color='white', ha='center')

                ax_3d.set_title(f"Live Volatility Surface | Symbol: {SYMBOL} | {time.strftime('%H:%M:%S')}", color='white')
                ax_3d.set_xlabel('Strike', color='white', labelpad=10)
                ax_3d.set_ylabel('Expiry', color='white', labelpad=25)
                ax_3d.set_zlabel('Implied Volatility', color='white', labelpad=10)
                ax_3d.view_init(elev=curr_elev, azim=curr_azim)

            plt.pause(.5)

    except KeyboardInterrupt:
        pass

    finally:
        app.disconnect()
        plt.close()

if __name__== '__main__':
    app_instance = start_app()
    print("App Started")
    time.sleep(10)
    print(f"{len(app_instance.iv_dict)} out of {len(app_instance.id_map)} options have an iV")
    live_desktop_plot(app_instance)
