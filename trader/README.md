# D.R. Quant auto-trader (Kite Connect)

Runs on the droplet as a systemd service, dashboard at `http://168.144.122.216:8090` (basic auth).

## Daily flow (all automatic)
| Time | What happens |
|---|---|
| 09:00 | WhatsApp login link if not logged in (repeats 09:20 / 09:40 / 09:55) - one tap, Zerodha 2FA, done |
| 09:15+ | Carried positions: SL re-armed (day orders expire) - exits immediately if gapped past SL |
| 10:05:10 | Each enabled strategy: index with nearest expiry, CE above / PE below spot, SELL-SL armed at 09:20-10:05 low, SL = high |
| every 2s | Fill tracking, SL placement, unfilled-limit chasing, max-loss guard |
| 15:00 | Positions expiring today closed |
| 15:20 | Untriggered entries cancelled |
| 15:35 | WhatsApp EOD summary |

## Setup (once)
1. developers.kite.trade -> your app: Redirect URL `http://168.144.122.216:8090/callback`; IP whitelist `168.144.122.216`.
2. On droplet: copy this folder, `bash deploy/install.sh`, fill `/opt/trader/.env`, `systemctl restart trader`.
3. Runs in `mode: paper` first (live data, simulated fills). After 1-2 weeks: set `mode: live` in config.yaml, restart.

## Adding strategies
Variants: copy a block in `config.yaml`. New logic: add a class in `app/strategies/` returning `EntrySpec`s and register it in `strategies/__init__.py`. Toggle ON/OFF from the dashboard.

Logs: `journalctl -u trader -f` or `/opt/trader/trader.log`.
