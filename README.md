<p align="center">
  <img src="frontend/public/brand/logo-240.webp" alt="Birja logo" width="180" />
</p>

<h1 align="center">Birja</h1>

<p align="center"><strong>Practice investing with $10,000 in virtual cash per portfolio.</strong></p>

<p align="center">
  <a href="https://birja.nist.one">Open Birja</a> ·
  <a href="docs/releases/1.0.0.md">Release 1.0.0</a> ·
  <a href="#run-locally">Run locally</a>
</p>

Birja is a self-hosted paper trading simulator. Start a portfolio, explore an
asset, preview a buy or sell, and follow how the decision affects your cash,
holdings and returns. Every fill and cash event belongs to the portfolio that
produced it. All trades use virtual USD and settle inside the simulator.

![Birja Markets showing a Bitcoin price chart, a searchable list of assets, and a Trade BTC action](docs/screenshots/markets.png)

*Screenshots show the application with illustrative data.*

## What you can do

| Workspace | What it offers |
| --- | --- |
| **Markets** | Browse four asset classes, search stocks by ticker or company name and crypto by symbol or name, and open an asset to see its price, availability and chart where supported. |
| **Trade** | Choose a portfolio and preview a simulated market order. The ticket shows the applicable execution price, quantity, fees and cash impact before you confirm. |
| **Portfolios** | Run up to ten active strategies with independent $10,000 starting balances. Name and describe each one, compare returns and daily value charts, inspect holdings and allocations, and delete a strategy when finished. |
| **History** | Filter trades and cash activity by portfolio and asset class. Open individual records to see fills, stock dividends, bond coupons and principal repayments. |

| Trade preview | Strategy comparison |
| --- | --- |
| ![Bitcoin trade ticket with a dollar amount, estimated execution and a confirmation button](docs/screenshots/trade.png) | ![Independent portfolios with cash, total value, return and daily value charts](docs/screenshots/portfolios.png) |

<details>
<summary>See History</summary>

![Portfolio History showing a Bitcoin purchase, a stock dividend and a bond coupon](docs/screenshots/history.png)

</details>

## Supported assets

| Asset class | How trading works |
| --- | --- |
| **Crypto** | Search supported USD pairs and trade fractional amounts by dollars or by quantity. The preview includes simulated spread and fees. |
| **US stocks** | Search supported NYSE and Nasdaq common stocks. Trade whole shares during regular US market sessions. Eligible dividends and splits are reflected in the owning portfolio. |
| **Bonds** | Trade supported US Treasuries and corporate bonds by face amount. The ticket identifies model-based prices and shows accrued interest. The simulator records eligible coupon payments and redemption. |
| **Precious metals** | Trade fractional troy ounces of gold (XAU), silver (XAG) and platinum (XPT) using eligible USD reference prices. The interface displays the price basis and observation time. |

Trading and valuation depend on the configured data sources, current price
availability, and the rules of the selected market. A closed market can show
its last valid price while confirmation is disabled. Anyone can register with
a one-time email code. On the hosted instance, US stock trading and stock
quotes are available to emails on the operator’s stock access list.

## Run locally

Install Docker with Compose v2. From the repository root, copy the example
environment and start the development stack.

```bash
cp .env.example .env
docker compose up --build -d --wait
```

Open <http://localhost:5173>. To sign in with the default development email
backend, request a code and read it from the backend logs.

```bash
docker compose logs -f backend
```

Set `PRICE_SOURCE=fake` in the local `.env` before starting Compose to try the
crypto workflow with deterministic prices. Other asset classes require their
respective data and local configuration. The development API docs are served
at <http://127.0.0.1:8000/docs>.

## How it is built

- **Frontend** — React, TypeScript, Vite, Tailwind CSS and TanStack Query.
- **API and accounting** — FastAPI, SQLAlchemy and Alembic. Prices, quantities and cash use decimal arithmetic. Confirmed fills update cash, holdings and records together in PostgreSQL.
- **Background work** — A dedicated scheduler refreshes configured market data and processes eligible corporate actions, payments and portfolio value snapshots. Redis supports caching and short-lived authentication state.
- **Operations** — Docker Compose, Nginx, GitHub Actions and encrypted off-server PostgreSQL backups with restore verification.

| Reference | Contents |
| --- | --- |
| [Release notes](docs/releases/1.0.0.md) | The first stable release and upgrade considerations |
| [Production runbook](deploy/RUNBOOK.md) | Deployment, configuration, backup, restore and rollback |
| [Development guide](CLAUDE.md#common-commands) | Test, lint, type-check and migration commands |
| [Codex guide](docs/CODEX.md) | Repository skills and the GSD workflow |

Birja is licensed under the [GNU General Public License v3.0](LICENSE).
