"""
Multi-Chain Intent Flow Simulator.
Generates synthetic cross-chain and intra-chain user intents,
Dutch auctions, reciprocal CoW opportunities, and market conditions.
"""

import random
from typing import List, Dict
from .models import Chain, UserIntent, DutchAuctionParams, Token


class IntentFlowSimulator:
    """
    Generates realistic batches of user intents across Ethereum, Arbitrum, Base, and Optimism.
    """

    def __init__(self, random_seed: int = 42):
        self.rng = random.Random(random_seed)
        self.tokens = {
            "ETH": 3000.0,
            "USDC": 1.0,
            "WBTC": 60000.0,
            "USDT": 1.0
        }
        self.chains = [Chain.ETHEREUM, Chain.ARBITRUM, Chain.OPTIMISM, Chain.BASE]

    def generate_intent_batch(
        self,
        batch_size: int = 50,
        cow_pairing_ratio: float = 0.35, # 35% of intents designed with reciprocal CoW matches
        start_time: float = 1000.0
    ) -> List[UserIntent]:
        """
        Creates a diverse batch of intents including cross-chain transfers,
        Dutch auctions, and reciprocal coincidence of wants.
        """
        intents: List[UserIntent] = []
        intent_counter = 0

        # 1. Generate deliberate reciprocal pairs for CoW testing
        num_pairs = int((batch_size * cow_pairing_ratio) // 2)
        for i in range(num_pairs):
            t_in, t_out = ("ETH", "USDC") if i % 2 == 0 else ("WBTC", "USDT")
            p_in = self.tokens[t_in]
            p_out = self.tokens[t_out]

            chain = self.rng.choice(self.chains)
            amount_in = self.rng.uniform(2.0, 10.0) if t_in == "ETH" else self.rng.uniform(0.1, 0.5)
            fair_out = (amount_in * p_in) / p_out

            # User A: t_in -> t_out
            intent_counter += 1
            it_a = UserIntent(
                intent_id=f"INTENT-COW-A-{intent_counter:03d}",
                user_address=f"0xUserA{intent_counter:04x}",
                source_chain=chain,
                dest_chain=chain,
                input_token=t_in,
                output_token=t_out,
                input_amount=amount_in,
                min_output_amount=fair_out * 0.995, # 0.5% max slippage limit
                deadline=start_time + 300.0
            )
            intents.append(it_a)

            # User B: t_out -> t_in (reciprocal)
            intent_counter += 1
            amount_b_in = fair_out * self.rng.uniform(0.9, 1.1)
            fair_b_out = (amount_b_in * p_out) / p_in
            it_b = UserIntent(
                intent_id=f"INTENT-COW-B-{intent_counter:03d}",
                user_address=f"0xUserB{intent_counter:04x}",
                source_chain=chain,
                dest_chain=chain,
                input_token=t_out,
                output_token=t_in,
                input_amount=amount_b_in,
                min_output_amount=fair_b_out * 0.995,
                deadline=start_time + 300.0
            )
            intents.append(it_b)

        # 2. Generate remaining cross-chain Dutch auction intents
        remaining = batch_size - len(intents)
        for _ in range(remaining):
            intent_counter += 1
            src_chain = self.rng.choice(self.chains)
            # 70% chance of cross-chain
            dest_chain = self.rng.choice([c for c in self.chains if c != src_chain]) if self.rng.random() < 0.70 else src_chain

            t_in, t_out = self.rng.sample(["ETH", "USDC", "WBTC", "USDT"], 2)
            p_in = self.tokens[t_in]
            p_out = self.tokens[t_out]

            val_usd = self.rng.uniform(5000.0, 50000.0)
            amount_in = val_usd / p_in
            fair_out = val_usd / p_out

            # Dutch auction setup: starts +0.4% above fair value, decays down to -0.8% below fair value
            dutch = DutchAuctionParams(
                start_time=start_time,
                duration_seconds=60.0,
                start_output_amount=fair_out * 1.004, # Super-favorable start
                end_output_amount=fair_out * 0.992,   # Minimum reservation limit
                decay_exponent=1.5 # Convex decay
            )

            it = UserIntent(
                intent_id=f"INTENT-CROSS-{intent_counter:03d}",
                user_address=f"0xUserC{intent_counter:04x}",
                source_chain=src_chain,
                dest_chain=dest_chain,
                input_token=t_in,
                output_token=t_out,
                input_amount=amount_in,
                dutch_params=dutch,
                min_output_amount=dutch.end_output_amount,
                deadline=start_time + 120.0
            )
            intents.append(it)

        return intents
