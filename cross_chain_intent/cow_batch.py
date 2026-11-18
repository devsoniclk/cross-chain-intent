"""
CoW Swap Multi-Token Batch Auction & Coincidence of Wants (CoW) Engine.
Discovers peer-to-peer matches across intent batches to eliminate AMM fees,
slippage, and sandwich MEV.
"""

from typing import List, Dict, Tuple, Optional
from collections import defaultdict
from .models import UserIntent, CoWMatch, IntentStatus


class CoWBatchEngine:
    """
    Solves multi-token batch auctions by matching offsetting user intents
    before routing residual imbalance to external liquidity venues.
    """

    def __init__(self, amm_fee_pct: float = 0.003): # Standard 30 bps Uniswap pool fee
        self.amm_fee_pct = amm_fee_pct

    def match_pair(
        self,
        intent_a: UserIntent,
        intent_b: UserIntent,
        fair_price_ratio: float # Price of token_a in terms of token_b
    ) -> Optional[CoWMatch]:
        """
        Attempts direct Coincidence of Wants between intent_a (X -> Y) and intent_b (Y -> X).
        fair_price_ratio = Price(X) / Price(Y).
        """
        # Verify reciprocal pair
        if not (intent_a.input_token == intent_b.output_token and intent_a.output_token == intent_b.input_token):
            return None

        # Verify limit price compatibility
        # Intent A wants at least min_output_amount of Y for input_amount of X:
        # Implies acceptable price >= min_output_a / input_a
        min_rate_a = intent_a.min_output_amount / intent_a.input_amount if intent_a.input_amount > 0 else 0.0
        # Intent B wants at least min_output_amount of X for input_amount of Y:
        # Implies acceptable rate for Y -> X >= min_output_b / input_b, or rate for X -> Y <= input_b / min_output_b
        max_rate_b = intent_b.input_amount / intent_b.min_output_amount if intent_b.min_output_amount > 0 else float("inf")

        if fair_price_ratio < min_rate_a or fair_price_ratio > max_rate_b:
            return None # Mutually incompatible limit prices

        # Volume matching:
        # Intent A provides X_a. At rate P, equivalent Y is X_a * P.
        # Intent B provides Y_b.
        y_from_a = intent_a.input_amount * fair_price_ratio
        y_from_b = intent_b.input_amount

        matched_y = min(y_from_a, y_from_b)
        matched_x = matched_y / fair_price_ratio

        # Value saved: AMM fees avoided on both sides
        # Token X volume saved = matched_x, Token Y volume saved = matched_y
        fee_saved_usd = (matched_x * 1.0 + matched_y / fair_price_ratio) * self.amm_fee_pct * 0.5
        gas_saved_usd = 15.0 # Typical savings by bundling into single batch contract

        return CoWMatch(
            intent_a_id=intent_a.intent_id,
            intent_b_id=intent_b.intent_id,
            matched_token_a=intent_a.input_token,
            matched_token_b=intent_b.input_token,
            matched_amount_a=matched_x,
            matched_amount_b=matched_y,
            clearing_price_ratio=fair_price_ratio,
            surplus_generated_usd=fee_saved_usd,
            gas_saved_usd=gas_saved_usd
        )

    def solve_batch(
        self,
        intents: List[UserIntent],
        market_prices: Dict[str, float]
    ) -> Tuple[List[CoWMatch], List[UserIntent]]:
        """
        Identifies all coincidence of wants across an intent batch.
        Returns:
            matches: List of peer-to-peer CoW matches
            unmatched_residuals: Remaining unfulfilled intent volume requiring external routing
        """
        matches: List[CoWMatch] = []
        unmatched: List[UserIntent] = []

        # Group intents by token pair (sorted alphabetically for canonical pairing)
        pair_groups: Dict[Tuple[str, str], List[UserIntent]] = defaultdict(list)
        for it in intents:
            pair = tuple(sorted([it.input_token, it.output_token]))
            pair_groups[pair].append(it)

        matched_ids = set()

        for pair, group in pair_groups.items():
            token_1, token_2 = pair
            # Separate buyers of token_1 vs sellers of token_1
            side_1 = [it for it in group if it.input_token == token_1 and it.output_token == token_2]
            side_2 = [it for it in group if it.input_token == token_2 and it.output_token == token_1]

            p1 = market_prices.get(token_1, 1.0)
            p2 = market_prices.get(token_2, 1.0)
            fair_ratio = p1 / p2 if p2 > 0 else 1.0

            # Greedy matching across sides
            for it_a in side_1:
                if it_a.intent_id in matched_ids:
                    continue
                for it_b in side_2:
                    if it_b.intent_id in matched_ids:
                        continue
                    cow = self.match_pair(it_a, it_b, fair_ratio)
                    if cow:
                        matches.append(cow)
                        matched_ids.add(it_a.intent_id)
                        matched_ids.add(it_b.intent_id)
                        it_a.status = IntentStatus.MATCHED_COW
                        it_b.status = IntentStatus.MATCHED_COW
                        break

        # Collect residual unmatched intents
        for it in intents:
            if it.intent_id not in matched_ids:
                unmatched.append(it)

        return matches, unmatched
