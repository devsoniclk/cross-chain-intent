"""
Cross-Domain MEV Shield & Surplus Internalization Engine.
Quantifies sandwich attack exposure on public mempools and computes
MEV mitigation savings achieved through private solver auctions and CoW matching.
"""

from typing import Dict, Tuple
from .models import UserIntent, DutchAuctionParams


class MEVShieldEngine:
    """
    Quantifies and prevents Maximal Extractable Value (MEV) losses:
    - Sandwich attacks (front-run / back-run)
    - Toxic L2 sequencer reordering
    - Cross-domain atomic arbitrage leakage
    """

    def __init__(self, baseline_sandwich_vulnerability_pct: float = 0.008):
        # By default, public mempool swaps leak ~0.8% to sandwich searchers on average slippage
        self.sandwich_leak_pct = baseline_sandwich_vulnerability_pct

    def estimate_naive_amm_execution(
        self,
        input_amount_usd: float,
        slippage_tolerance_pct: float = 0.01, # 1.0% typical retail tolerance
        pool_depth_usd: float = 1000000.0,
        amm_fee_pct: float = 0.003
    ) -> Dict[str, float]:
        """
        Simulates execution of an order on a public AMM pool exposed to mempool MEV bots.
        """
        # 1. Base AMM Fee
        amm_fee_usd = input_amount_usd * amm_fee_pct

        # 2. Price impact from depth
        price_impact_pct = (input_amount_usd / (pool_depth_usd + input_amount_usd)) * 0.5
        price_impact_usd = input_amount_usd * price_impact_pct

        # 3. Sandwich MEV extraction: Searchers push price to user's max slippage boundary
        mev_extracted_usd = input_amount_usd * min(slippage_tolerance_pct, self.sandwich_leak_pct)

        # Net delivered value to user
        net_delivered_usd = input_amount_usd - amm_fee_usd - price_impact_usd - mev_extracted_usd

        return {
            "gross_input_usd": input_amount_usd,
            "amm_fee_usd": amm_fee_usd,
            "price_impact_usd": price_impact_usd,
            "mev_extracted_usd": mev_extracted_usd,
            "net_delivered_usd": net_delivered_usd,
            "total_friction_pct": ((input_amount_usd - net_delivered_usd) / input_amount_usd) * 100.0
        }

    def evaluate_intent_protection(
        self,
        input_amount_usd: float,
        solver_delivered_usd: float,
        naive_amm_result: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Compares protected solver intent settlement against naive public AMM execution.
        """
        naive_delivered = naive_amm_result["net_delivered_usd"]
        net_user_gain_usd = solver_delivered_usd - naive_delivered
        mev_shielded_usd = naive_amm_result["mev_extracted_usd"]
        fee_saved_usd = naive_amm_result["amm_fee_usd"]

        return {
            "solver_delivered_usd": solver_delivered_usd,
            "naive_delivered_usd": naive_delivered,
            "net_user_gain_usd": max(0.0, net_user_gain_usd),
            "mev_shielded_usd": mev_shielded_usd,
            "fee_saved_usd": fee_saved_usd,
            "efficiency_gain_pct": (net_user_gain_usd / input_amount_usd) * 100.0 if input_amount_usd > 0 else 0.0
        }
