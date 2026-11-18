"""
Domain models and data structures for Intent-Based Cross-Chain MEV Settlement.
Covers UniswapX Dutch decay auctions, CoW Swap multi-token batch matching,
and Across Protocol Fast-Fill inventory rebalancing.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Any


class Chain(str, Enum):
    ETHEREUM = "ETHEREUM"
    ARBITRUM = "ARBITRUM"
    OPTIMISM = "OPTIMISM"
    BASE = "BASE"
    POLYGON = "POLYGON"


class IntentStatus(str, Enum):
    PENDING = "PENDING"
    MATCHED_COW = "MATCHED_COW"
    SOLVER_FILLED = "SOLVER_FILLED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


@dataclass
class Token:
    symbol: str
    chain: Chain
    decimals: int = 18
    price_usd: float = 1.0


@dataclass
class DutchAuctionParams:
    start_time: float
    duration_seconds: float
    start_output_amount: float # Best possible for user
    end_output_amount: float   # Lowest acceptable (reservation price)
    decay_exponent: float = 1.0 # 1.0 = linear, 2.0 = convex decay (retains surplus longer)

    def get_expected_output(self, current_time: float) -> float:
        """Calculates Dutch auction clearing output amount at current_time."""
        elapsed = current_time - self.start_time
        if elapsed <= 0:
            return self.start_output_amount
        if elapsed >= self.duration_seconds:
            return self.end_output_amount

        progress = (elapsed / self.duration_seconds) ** self.decay_exponent
        return self.start_output_amount - (self.start_output_amount - self.end_output_amount) * progress


@dataclass
class UserIntent:
    intent_id: str
    user_address: str
    source_chain: Chain
    dest_chain: Chain
    input_token: str
    output_token: str
    input_amount: float
    dutch_params: Optional[DutchAuctionParams] = None
    min_output_amount: float = 0.0 # Absolute minimum boundary
    deadline: float = 0.0
    status: IntentStatus = IntentStatus.PENDING

    @property
    def is_cross_chain(self) -> bool:
        return self.source_chain != self.dest_chain


@dataclass
class SolverBid:
    solver_id: str
    intent_id: str
    offered_output_amount: float
    execution_price: float # output_amount / input_amount
    gas_cost_usd: float
    cross_chain_fee_usd: float
    hedging_cost_usd: float
    expected_profit_usd: float
    is_atomic: bool = True
    submission_time: float = 0.0


@dataclass
class CoWMatch:
    intent_a_id: str
    intent_b_id: str
    matched_token_a: str
    matched_token_b: str
    matched_amount_a: float
    matched_amount_b: float
    clearing_price_ratio: float
    surplus_generated_usd: float
    gas_saved_usd: float


@dataclass
class ChainInventory:
    chain: Chain
    token: str
    balance: float
    target_balance: float
    rebalance_threshold_pct: float = 0.30 # Trigger rebalance when imbalance > 30%
    borrow_rate_annual_pct: float = 0.05  # 5% annual cost of capital

    @property
    def imbalance_ratio(self) -> float:
        """Returns signed imbalance relative to target: (balance - target) / target."""
        if self.target_balance <= 0:
            return 0.0
        return (self.balance - self.target_balance) / self.target_balance

    @property
    def needs_rebalance(self) -> bool:
        return abs(self.imbalance_ratio) >= self.rebalance_threshold_pct


@dataclass
class SettlementReceipt:
    intent_id: str
    winning_solver: str
    final_output_amount: float
    user_surplus_usd: float
    solver_profit_usd: float
    mev_loss_mitigated_usd: float
    is_cow: bool
    execution_time_seconds: float
    source_chain: Chain
    dest_chain: Chain
