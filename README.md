# Volatility Surface

A Python script that pulls live implied volatilities from Interactive Brokers and plots them as a 3D volatility surface that updates every half second.

## How it works

1. Establishes a connection to TWS and gets the spot price of the underlying
2. Downloads the option chain (all expirations and strikes).
3. Picks the next 6 expirations and the strikes around the at-the-money strike. Options expiring today are skipped (their implied volatility explodes close to the expiry and would dominate the plot)
4. Requests market data for each option (OTM puts below spot, OTM calls above) and stores IB's model implied volatiltiy
5. Builds a strike * expiry grid, fills small gaps by interpolation and redraws the 3D surface in a live loop

## Requirements

- An IBKR account with TWS running
- API access enabled in TWS
- Market data subscriptions for US stocks and US options

## Configuration

- Underlying symbol: `SYMBOL` at the top of the file (`SPY`)
- Strikes on each side of ATM: `num_strikes_around_atm` in `start_app()` (`30`)
- Number of expirations: `[:6]` in `start_app()` (`6`)

## Results

![SPY Volatility Surface](spy_volatility_surface.png)
