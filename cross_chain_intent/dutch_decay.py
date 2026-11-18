"""
UniswapX-Style Dutch Auction Decay Engine.
Models continuous and piecewise decay curves, user surplus preservation,
and solver equilibrium execution timing.
"""

import math
from typing import Optional, Tuple, Dict
from .models import DutchAuctionParams, UserIntent, SolverBid


class DutchDecayEngine:
    """
    Evaluates Dutch auction decay curves for cross-chain and intra-chain intents.
    Determines clearing prices, consumer surplus, and competitive solver trigger points.
    """

    def __init__(self, default_duration: float = 60.0, default_gamma: float = 1.0):
        self.default_duration = default_duration
        self.default_gamma = default_gamma

    def calculate_decay_output(
        self,
        params: DutchAuctionParams,
        current_time: float
    ) -> float:
        """
        Calculates the required output amount that a solver must deliver to fill the intent at current_time.
        Output decays from start_output_amount (high/favorable to user) down to end_output_amount.
        """
        return params.get_expected_output(current_time)

    def calculate_solver_profit(
        self,
        output_offered: float,
        market_output_value_usd: float,
        gas_cost_usd: float,
        cross_chain_fee_usd: float,
        target_margin_usd: float = 5.0
    ) -> float:
        """
        Computes solver net profit:
        Net Profit = Market Value of Inflow - Outflow Given to User - Gas - Bridge Fee
        """
        gross_profit = market_output_value_usd - output_offered
        net_profit = gross_profit - gas_cost_usd - cross_chain_fee_usd
        return net_profit

    def find_solver_equilibrium_time(
        self,
        params: DutchAuctionParams,
        market_output_value_usd: float,
        gas_cost_usd: float,
        cross_chain_fee_usd: float,
        min_solver_margin_usd: float = 2.0
    ) -> Optional[float]:
        """
        Solves for the earliest time t* where a solver can fill the intent with at least min_solver_margin_usd.
        Returns:
            t_star: timestamp of equilibrium fill (None if unfillable within auction duration)
        """
        # Maximum output a solver can deliver and still hit margin:
        max_deliverable_output = market_output_value_usd - gas_cost_usd - cross_chain_fee_usd - min_solver_margin_usd

        # If even at the very start the required output is <= max_deliverable, solver can fill immediately at t=0
        if params.start_output_amount <= max_deliverable_output:
            return params.start_time

        # If at the end of the auction the minimum required output is still > max_deliverable, it will expire unfilled
        if params.end_output_amount > max_deliverable_output:
            return None

        # Solve for t*:
        # output(t*) = start - (start - end) * (elapsed / duration)^gamma = max_deliverable
        # (elapsed / duration)^gamma = (start - max_deliverable) / (start - end)
        ratio = (params.start_output_amount - max_deliverable_output) / (params.start_output_amount - params.end_output_amount)
        ratio = max(0.0, min(1.0, ratio))

        elapsed = params.duration_seconds * (ratio ** (1.0 / params.decay_exponent))
        t_star = params.start_time + elapsed
        return t_star

    def evaluate_auction_surplus(
        self,
        params: DutchAuctionParams,
        clearing_time: float,
        reference_market_output: float
    ) -> Dict[str, float]:
        """
        Decomposes execution into User Surplus vs Reservation Price.
        """
        cleared_output = self.calculate_decay_output(params, clearing_time)
        user_surplus = cleared_output - params.end_output_amount # Above reservation price
        slippage_vs_market = reference_market_output - cleared_output

        return {
            "cleared_output": cleared_output,
            "user_surplus_amount": max(0.0, user_surplus),
            "slippage_vs_market": slippage_vs_market,
            "elapsed_seconds": clearing_time - params.start_time,
            "pct_decay_consumed": (params.start_output_amount - cleared_output) / (params.start_output_amount - params.end_output_amount)
            if params.start_output_amount > params.end_output_amount else 0.0
        }
