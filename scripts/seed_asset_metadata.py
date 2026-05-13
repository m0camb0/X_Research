from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import connect_db, initialize_database, utc_now


ASSET_METADATA: dict[str, tuple[str, str]] = {
    "AAPL": ("Technology", "Consumer Electronics"),
    "AAOI": ("Technology", "Optical Components"),
    "ABCL": ("Healthcare", "Biotechnology"),
    "ALAB": ("Technology", "Semiconductors"),
    "AMZN": ("Consumer Discretionary", "Internet Retail"),
    "ARM": ("Technology", "Semiconductors"),
    "ASTS": ("Communication Services", "Satellite Communications"),
    "AVGO": ("Technology", "Semiconductors"),
    "AXTI": ("Technology", "Semiconductor Materials"),
    "BRK.A": ("Financials", "Conglomerate"),
    "COIN": ("Financials", "Crypto Exchange"),
    "CORZ": ("Technology", "Digital Infrastructure"),
    "CRDO": ("Technology", "Semiconductors"),
    "CRWD": ("Technology", "Cybersecurity"),
    "CRWV": ("Technology", "Cloud Infrastructure"),
    "DASH": ("Consumer Discretionary", "Delivery Platforms"),
    "DOCN": ("Technology", "Cloud Infrastructure"),
    "ENPH": ("Energy", "Solar Technology"),
    "FSLR": ("Energy", "Solar Technology"),
    "GOOG": ("Communication Services", "Internet Content"),
    "GOOGL": ("Communication Services", "Internet Content"),
    "HACK": ("Technology", "Cybersecurity ETF"),
    "HIMS": ("Healthcare", "Digital Health"),
    "HOOD": ("Financials", "Brokerage"),
    "IBKR": ("Financials", "Brokerage"),
    "IGV": ("Technology", "Software ETF"),
    "IONQ": ("Technology", "Quantum Computing"),
    "JKS": ("Energy", "Solar Technology"),
    "LLY": ("Healthcare", "Pharmaceuticals"),
    "LITE": ("Technology", "Optical Components"),
    "LUNR": ("Industrials", "Space"),
    "META": ("Communication Services", "Social Platforms"),
    "MU": ("Technology", "Memory Semiconductors"),
    "NBIS": ("Technology", "AI Infrastructure"),
    "NET": ("Technology", "Cloud Networking"),
    "NVDA": ("Technology", "Semiconductors"),
    "NVO": ("Healthcare", "Pharmaceuticals"),
    "NOW": ("Technology", "Enterprise Software"),
    "PINS": ("Communication Services", "Social Platforms"),
    "PLTR": ("Technology", "Analytics Software"),
    "POET": ("Technology", "Optical Semiconductors"),
    "QBTS": ("Technology", "Quantum Computing"),
    "QRVO": ("Technology", "Semiconductors"),
    "RDDT": ("Communication Services", "Social Platforms"),
    "RGTI": ("Technology", "Quantum Computing"),
    "RKLB": ("Industrials", "Space"),
    "SE": ("Communication Services", "Internet Platforms"),
    "SIVE": ("Technology", "Semiconductors"),
    "SIVEF": ("Technology", "Semiconductors"),
    "SMTOY": ("Industrials", "Electronic Components"),
    "SNDK": ("Technology", "Storage Semiconductors"),
    "SOI": ("Energy", "Oilfield Services"),
    "SPY": ("ETF", "Broad Market ETF"),
    "TAN": ("Energy", "Solar ETF"),
    "TSM": ("Technology", "Semiconductors"),
    "TYGO": ("Energy", "Solar Technology"),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed local asset sector and industry metadata.")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    updated = 0
    with connect_db() as connection:
        initialize_database(connection)
        for symbol, (sector, industry) in ASSET_METADATA.items():
            if args.overwrite:
                cursor = connection.execute(
                    """
                    UPDATE assets
                    SET sector = ?, industry = ?, updated_at = ?
                    WHERE symbol = ?
                    """,
                    (sector, industry, utc_now(), symbol),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE assets
                    SET
                        sector = COALESCE(NULLIF(sector, ''), ?),
                        industry = COALESCE(NULLIF(industry, ''), ?),
                        updated_at = ?
                    WHERE symbol = ?
                    """,
                    (sector, industry, utc_now(), symbol),
                )
            updated += cursor.rowcount
        connection.commit()
    print(f"Seeded metadata for {updated} asset rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
