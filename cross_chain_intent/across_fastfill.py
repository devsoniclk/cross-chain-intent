"""
Across Protocol-Style Fast-Fill Engine & Inventory Risk Modeler.
Models instant destination-chain capital fronting, relayer inventory decay,
dynamic bridge fees, and cross-chain inventory rebalancing carry.
"""

import math
from typing import Dict, List, Optional, Tuple
from .models import Chain, ChainInventory, UserIntent


class AcrossFastFillEngine:
    """
    Simulates relayer pools providing instant liquidity on destination chains
    backed by canonical optimistic verification or UMA optimistic oracle slow settlement.
    """

    def __init__(
        self,
        base_relay_fee_bps: float = 3.0,     # 3 bps baseline relayer fee
        slow_bridge_time_hours: float = 2.0, # Average slow settlement batch duration
        capital_cost_annual_pct: float = 0.08 # 8% annual cost of capital
    ):
        self.base_fee_bps = base_relay_fee_bps
        self.slow_time_hours = slow_bridge_time_hours
        self.cap_cost_rate = capital_cost_annual_pct

        # Multi-chain relayer inventories: {chain: {token: ChainInventory}}
        self.inventories: Dict[Chain, Dict[str, ChainInventory]] = {}

    def register_inventory(self, inventory: ChainInventory) -> None:
        if inventory.chain not in self.inventories:
            self.inventories[inventory.chain] = {}
        self.inventories[inventory.chain][inventory.token] = inventory

    def get_inventory(self, chain: Chain, token: str) -> Optional[ChainInventory]:
        return self.inventories.get(chain, {}).get(token)

    def calculate_capital_opportunity_cost(self, amount: float) -> float:
        """Cost of capital fronted during slow-bridge repayment window."""
        time_fraction = self.slow_time_hours / (365.0 * 24.0)
        return amount * self.cap_cost_rate * time_fraction

    def calculate_dynamic_relayer_fee(
        self,
        dest_chain: Chain,
        token: str,
        fill_amount: float,
        gas_cost_usd: float
    ) -> Tuple[float, float, bool]:
        """
        Calculates dynamic relayer fee based on destination inventory depletion.
        Returns:
            total_fee_usd: Total fee charged to user
            fee_bps: Effective fee in basis points
            can_fill: Whether relayer has sufficient liquid inventory to fill
        """
        inv = self.get_inventory(dest_chain, token)
        if not inv or inv.balance < fill_amount:
            # Cannot fast-fill due to liquidity exhaustion
            return float("inf"), float("inf"), False

        # Base fee
        base_fee_amount = fill_amount * (self.base_fee_bps / 10000.0)

        # Inventory depletion penalty: quadratic penalty as balance drops below target
        post_balance = inv.balance - fill_amount
        depletion_ratio = max(0.0, (inv.target_balance - post_balance) / inv.target_balance)
        inventory_penalty_multiplier = 1.0 + (3.0 * (depletion_ratio ** 2))

        # Capital cost
        cap_cost = self.calculate_capital_opportunity_cost(fill_amount)

        # Total relayer fee
        total_fee = (base_fee_amount * inventory_penalty_multiplier) + cap_cost + gas_cost_usd
        fee_bps = (total_fee / fill_amount) * 10000.0 if fill_amount > 0 else 0.0

        return total_fee, fee_bps, True

    def execute_fast_fill(
        self,
        source_chain: Chain,
        dest_chain: Chain,
        token: str,
        amount: float,
        gas_cost_usd: float = 2.0
    ) -> Tuple[bool, float, str]:
        """
        Fronts liquidity on dest_chain and credits pending repayment on source_chain.
        """
        inv_dest = self.get_inventory(dest_chain, token)
        inv_src = self.get_inventory(source_chain, token)

        if not inv_dest or inv_dest.balance < amount:
            return False, 0.0, "INSUFFICIENT_DESTINATION_LIQUIDITY"

        fee_usd, fee_bps, can_fill = self.calculate_dynamic_relayer_fee(dest_chain, token, amount, gas_cost_usd)
        if not can_fill:
            return False, 0.0, "LIQUIDITY_CHECK_FAILED"

        # Deduct from destination
        inv_dest.balance -= amount

        # Repayment credited on source (to be settled via slow bridge)
        if inv_src:
            inv_src.balance += amount

        return True, fee_usd, "FAST_FILL_EXECUTED"

    def check_rebalance_needs(self) -> List[Dict]:
        """Identifies chains requiring rebalancing transfers."""
        actions = []
        for chain, tokens in self.inventories.items():
            for token, inv in tokens.items():
                if inv.needs_rebalance:
                    deficit = inv.target_balance - inv.balance
                    actions.append({
                        "chain": chain,
                        "token": token,
                        "current_balance": inv.balance,
                        "target_balance": inv.target_balance,
                        "deficit": deficit,
                        "is_surplus": deficit < 0
                    })
        return actions
