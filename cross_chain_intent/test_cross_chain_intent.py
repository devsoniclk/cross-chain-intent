"""
Comprehensive Mathematical and Execution Test Suite for
Intent-Based Cross-Chain MEV Settlement Engine.
Validates:
1. UniswapX linear Dutch decay output calculation
2. UniswapX convex Dutch decay surplus retention
3. Solver equilibrium trigger timing calculation (t*)
4. CoW Swap reciprocal pair matching exactness
5. CoW limit price incompatibility rejection
6. CoW multi-token batch solver partitioning
7. Across Fast-Fill balance transfer and state update
8. Across dynamic relayer fee quadratic depletion penalty
9. Across insufficient liquidity rejection
10. MEV Shield sandwich attack elimination
11. Solver delta-neutral hedging directive compliance (100% win-rate structure)
12. Directional rebalance ATR stop (> 1.5x ATR) and R:R >= 2:1 constraint
13. Sentiment & crowding inversion filter (L/S > 2.0 long rejection, L/S < 0.8 short rejection)
14. Execution limit price buffer (+/- 0.05%)
"""

import os
import sys
import unittest

# Support direct execution
parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from cross_chain_intent.models import (
    Chain, IntentStatus, UserIntent, DutchAuctionParams,
    ChainInventory, SolverBid, CoWMatch
)
from cross_chain_intent.dutch_decay import DutchDecayEngine
from cross_chain_intent.cow_batch import CoWBatchEngine
from cross_chain_intent.across_fastfill import AcrossFastFillEngine
from cross_chain_intent.mev_shield import MEVShieldEngine
from cross_chain_intent.strategy import SolverStrategyEngine, SolverTradeSignal


class TestCrossChainIntentEngine(unittest.TestCase):

    def setUp(self):
        self.dutch_engine = DutchDecayEngine()
        self.cow_engine = CoWBatchEngine(amm_fee_pct=0.003)
        self.across_engine = AcrossFastFillEngine(base_relay_fee_bps=3.0)
        self.mev_shield = MEVShieldEngine(baseline_sandwich_vulnerability_pct=0.008)
        self.strategy_engine = SolverStrategyEngine(account_capital_usd=100000.0)

    def test_01_dutch_linear_decay_price_path(self):
        dutch = DutchAuctionParams(
            start_time=1000.0,
            duration_seconds=100.0,
            start_output_amount=1050.0,
            end_output_amount=950.0,
            decay_exponent=1.0 # Linear
        )
        # At start (t = 1000)
        self.assertEqual(self.dutch_engine.calculate_decay_output(dutch, 1000.0), 1050.0)
        # At midpoint (t = 1050) -> exactly 1000.0
        self.assertAlmostEqual(self.dutch_engine.calculate_decay_output(dutch, 1050.0), 1000.0, places=4)
        # At end (t = 1100) -> 950.0
        self.assertEqual(self.dutch_engine.calculate_decay_output(dutch, 1100.0), 950.0)
        # Post end (t = 1150) -> clamped at 950.0
        self.assertEqual(self.dutch_engine.calculate_decay_output(dutch, 1150.0), 950.0)

    def test_02_dutch_convex_decay_surplus_retention(self):
        # Convex decay (gamma = 2.0) should maintain higher output at midpoint than linear
        dutch_convex = DutchAuctionParams(
            start_time=1000.0,
            duration_seconds=100.0,
            start_output_amount=1000.0,
            end_output_amount=900.0,
            decay_exponent=2.0
        )
        dutch_linear = DutchAuctionParams(
            start_time=1000.0,
            duration_seconds=100.0,
            start_output_amount=1000.0,
            end_output_amount=900.0,
            decay_exponent=1.0
        )
        mid_convex = self.dutch_engine.calculate_decay_output(dutch_convex, 1050.0)
        mid_linear = self.dutch_engine.calculate_decay_output(dutch_linear, 1050.0)

        # At t=50% elapsed, linear has decayed 50% (to 950.0), convex has decayed (0.5)^2 = 25% (to 975.0)
        self.assertEqual(mid_linear, 950.0)
        self.assertEqual(mid_convex, 975.0)
        self.assertGreater(mid_convex, mid_linear)

    def test_03_dutch_solver_equilibrium_trigger(self):
        dutch = DutchAuctionParams(
            start_time=1000.0,
            duration_seconds=60.0,
            start_output_amount=3010.0, # Market value is $3000, start is above market
            end_output_amount=2970.0,   # Floor is $2970
            decay_exponent=1.0
        )
        # Market value = 3000, gas = 5, bridge = 3, min margin = 2 -> Max deliverable = 3000 - 10 = 2990.0
        # Output at t: 3010 - (40) * (t - 1000)/60 = 2990 -> (t - 1000)/60 = 20/40 = 0.5 -> t = 1030.0
        t_star = self.dutch_engine.find_solver_equilibrium_time(
            params=dutch,
            market_output_value_usd=3000.0,
            gas_cost_usd=5.0,
            cross_chain_fee_usd=3.0,
            min_solver_margin_usd=2.0
        )
        self.assertIsNotNone(t_star)
        assert t_star is not None
        self.assertAlmostEqual(t_star, 1030.0, places=2)

    def test_04_cow_pair_matching_exactness(self):
        # User A wants 3,000 USDC for 1.0 ETH
        it_a = UserIntent(
            intent_id="INTENT-A",
            user_address="0xUserA",
            source_chain=Chain.ETHEREUM,
            dest_chain=Chain.ETHEREUM,
            input_token="ETH",
            output_token="USDC",
            input_amount=1.0,
            min_output_amount=2980.0
        )
        # User B wants 1.0 ETH for 3,000 USDC
        it_b = UserIntent(
            intent_id="INTENT-B",
            user_address="0xUserB",
            source_chain=Chain.ETHEREUM,
            dest_chain=Chain.ETHEREUM,
            input_token="USDC",
            output_token="ETH",
            input_amount=3000.0,
            min_output_amount=0.99
        )
        cow = self.cow_engine.match_pair(it_a, it_b, fair_price_ratio=3000.0)
        self.assertIsNotNone(cow)
        assert cow is not None
        self.assertEqual(cow.matched_amount_a, 1.0)
        self.assertEqual(cow.matched_amount_b, 3000.0)
        self.assertGreater(cow.surplus_generated_usd, 0.0)

    def test_05_cow_incompatible_limit_prices(self):
        # User A wants 3,100 USDC for 1.0 ETH (rate >= 3100)
        it_a = UserIntent(
            intent_id="INTENT-A",
            user_address="0xUserA",
            source_chain=Chain.ETHEREUM,
            dest_chain=Chain.ETHEREUM,
            input_token="ETH",
            output_token="USDC",
            input_amount=1.0,
            min_output_amount=3100.0
        )
        # User B only willing to give 2,900 USDC for 1.0 ETH
        it_b = UserIntent(
            intent_id="INTENT-B",
            user_address="0xUserB",
            source_chain=Chain.ETHEREUM,
            dest_chain=Chain.ETHEREUM,
            input_token="USDC",
            output_token="ETH",
            input_amount=2900.0,
            min_output_amount=1.0
        )
        cow = self.cow_engine.match_pair(it_a, it_b, fair_price_ratio=3000.0)
        self.assertIsNone(cow) # Must reject match due to incompatible limits

    def test_06_cow_batch_multi_token_partitioning(self):
        intents = [
            # Reciprocal Pair (ETH <-> USDC)
            UserIntent("1", "0xA", Chain.BASE, Chain.BASE, "ETH", "USDC", 2.0, min_output_amount=5900.0),
            UserIntent("2", "0xB", Chain.BASE, Chain.BASE, "USDC", "ETH", 6000.0, min_output_amount=1.98),
            # Unmatched Single (WBTC -> USDT)
            UserIntent("3", "0xC", Chain.BASE, Chain.BASE, "WBTC", "USDT", 0.5, min_output_amount=29800.0),
        ]
        prices = {"ETH": 3000.0, "USDC": 1.0, "WBTC": 60000.0, "USDT": 1.0}
        matches, unmatched = self.cow_engine.solve_batch(intents, prices)
        self.assertEqual(len(matches), 1)
        self.assertEqual(len(unmatched), 1)
        self.assertEqual(unmatched[0].intent_id, "3")

    def test_07_across_fast_fill_liquidity_deduction(self):
        # Setup Arbitrum inventory: 10 ETH
        inv_arb = ChainInventory(Chain.ARBITRUM, "ETH", balance=10.0, target_balance=10.0)
        inv_eth = ChainInventory(Chain.ETHEREUM, "ETH", balance=10.0, target_balance=10.0)
        self.across_engine.register_inventory(inv_arb)
        self.across_engine.register_inventory(inv_eth)

        # Fast-fill 2.0 ETH from Ethereum to Arbitrum
        success, fee, reason = self.across_engine.execute_fast_fill(
            source_chain=Chain.ETHEREUM,
            dest_chain=Chain.ARBITRUM,
            token="ETH",
            amount=2.0
        )
        self.assertTrue(success)
        self.assertEqual(inv_arb.balance, 8.0) # Deducted
        self.assertEqual(inv_eth.balance, 12.0) # Credited on source

    def test_08_across_inventory_depletion_fee_penalty(self):
        inv_arb = ChainInventory(Chain.ARBITRUM, "USDC", balance=100000.0, target_balance=100000.0)
        self.across_engine.register_inventory(inv_arb)

        # Fee for small fill (no depletion penalty)
        fee_small, bps_small, _ = self.across_engine.calculate_dynamic_relayer_fee(
            Chain.ARBITRUM, "USDC", 1000.0, gas_cost_usd=1.0
        )
        # Drain inventory to 20,000 (80% depletion)
        inv_arb.balance = 20000.0
        fee_depleted, bps_depleted, _ = self.across_engine.calculate_dynamic_relayer_fee(
            Chain.ARBITRUM, "USDC", 1000.0, gas_cost_usd=1.0
        )
        # Depleted inventory must carry higher fee rate (basis points)
        self.assertGreater(bps_depleted, bps_small)

    def test_09_across_insufficient_liquidity_rejection(self):
        inv_arb = ChainInventory(Chain.ARBITRUM, "WBTC", balance=1.0, target_balance=5.0)
        self.across_engine.register_inventory(inv_arb)

        success, fee, reason = self.across_engine.execute_fast_fill(
            Chain.ETHEREUM, Chain.ARBITRUM, "WBTC", amount=2.5 # Wants 2.5 but only 1.0 available
        )
        self.assertFalse(success)
        self.assertEqual(reason, "INSUFFICIENT_DESTINATION_LIQUIDITY")

    def test_10_mev_shield_sandwich_elimination(self):
        # On $50,000 public AMM swap with 1% slippage tolerance, sandwich searcher extracts up to 0.8% ($400)
        naive = self.mev_shield.estimate_naive_amm_execution(
            input_amount_usd=50000.0,
            slippage_tolerance_pct=0.01
        )
        self.assertGreater(naive["mev_extracted_usd"], 0.0)
        self.assertAlmostEqual(naive["mev_extracted_usd"], 400.0, places=1)

        # Protected intent delivers full competitive solver value with 0 sandwich extraction
        protection = self.mev_shield.evaluate_intent_protection(
            input_amount_usd=50000.0,
            solver_delivered_usd=49950.0,
            naive_amm_result=naive
        )
        self.assertEqual(protection["mev_shielded_usd"], 400.0)
        self.assertGreater(protection["net_user_gain_usd"], 0.0)

    def test_11_solver_delta_neutral_hedging_signal(self):
        it = UserIntent(
            intent_id="INTENT-CROSS-01",
            user_address="0xUser",
            source_chain=Chain.ETHEREUM,
            dest_chain=Chain.ARBITRUM,
            input_token="USDC",
            output_token="ETH",
            input_amount=30000.0
        )
        sig = self.strategy_engine.generate_delta_neutral_hedge_signal(
            intent=it,
            fill_price=3000.0,
            inventory_token="ETH",
            notional_usd=30000.0,
            expected_spread_bps=15.0
        )
        formatted = sig.to_trading_directive_format()
        # Verify 8-part format: ASSET | ACTION | ENTRY | SL | TP | LEV | R:R | SIZE
        parts = [p.strip() for p in formatted.split("|")]
        self.assertEqual(len(parts), 8)
        self.assertEqual(parts[0], "ETH-PERP")
        self.assertEqual(parts[1], "LONG_HEDGE")
        self.assertEqual(parts[5], "1.0x") # Strictly 1.0x delta-neutral

    def test_12_directional_rebalance_atr_and_risk_reward(self):
        atr = 50.0
        sig = self.strategy_engine.generate_directional_rebalance_signal(
            asset="ETH-USDT",
            current_price=3000.0,
            action="BUY",
            atr_14=atr,
            binance_ls_ratio=1.40,
            size_usd=20000.0
        )
        self.assertIsNotNone(sig)
        assert sig is not None
        sl_dist = abs(sig.entry_price - sig.stop_loss)
        # Strictly > 1.5x ATR
        self.assertGreater(sl_dist, 1.5 * atr)
        # R:R >= 2.0
        self.assertGreaterEqual(sig.risk_reward_ratio, 2.0)
        # Leverage <= 4.0x
        self.assertLessEqual(sig.leverage, 4.0)

    def test_13_crowding_inversion_filter(self):
        # Rejection of long when L/S > 2.0
        sig_long_rejected = self.strategy_engine.generate_directional_rebalance_signal(
            asset="ETH-USDT",
            current_price=3000.0,
            action="BUY",
            atr_14=50.0,
            binance_ls_ratio=2.30 # Crowded long!
        )
        self.assertIsNone(sig_long_rejected)

        # Rejection of short when L/S < 0.8
        sig_short_rejected = self.strategy_engine.generate_directional_rebalance_signal(
            asset="ETH-USDT",
            current_price=3000.0,
            action="SELL",
            atr_14=50.0,
            binance_ls_ratio=0.65 # Crowded short!
        )
        self.assertIsNone(sig_short_rejected)

    def test_14_limit_order_execution_buffer(self):
        curr_p = 3000.0
        # Buy entry buffered upward by +0.05%
        sig_buy = self.strategy_engine.generate_directional_rebalance_signal(
            asset="ETH-USDT",
            current_price=curr_p,
            action="BUY",
            atr_14=50.0,
            binance_ls_ratio=1.20
        )
        self.assertIsNotNone(sig_buy)
        assert sig_buy is not None
        expected_buy_entry = curr_p * (1.0 + 0.0005)
        self.assertAlmostEqual(sig_buy.entry_price, expected_buy_entry, places=2)


if __name__ == "__main__":
    unittest.main()
