"""
Command-line interface for Intent-Based Cross-Chain MEV Settlement Engine.
"""

import argparse
import json
import sys
from .backtest import run_comparative_benchmark
from .simulator import IntentFlowSimulator


def main():
    parser = argparse.ArgumentParser(
        prog="cross-chain-intent",
        description="Intent-Based Cross-Chain MEV Settlement Engine (UniswapX, CoW Swap, Across Protocol)"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # Benchmark command
    bench_parser = subparsers.add_parser("benchmark", help="Run comparative benchmark vs naive AMM routing")
    bench_parser.add_argument("--json", action="store_true", help="Output raw JSON results")

    # Simulate command
    sim_parser = subparsers.add_parser("simulate", help="Generate synthetic cross-chain intent batch")
    sim_parser.add_argument("--count", type=int, default=10, help="Number of intents to generate")
    sim_parser.add_argument("--seed", type=int, default=42, help="Random seed")

    args = parser.parse_args()

    if args.command == "benchmark" or args.command is None:
        results = run_comparative_benchmark()
        if getattr(args, "json", False):
            print(json.dumps(results, indent=2))
        else:
            summary = results["benchmark_summary"]
            naive = results["naive_public_amm_and_bridge"]
            intent = results["intent_based_solver_network"]

            print("=" * 72)
            print(" INTENT-BASED CROSS-CHAIN MEV SETTLEMENT BENCHMARK")
            print("=" * 72)
            print(f"Total Intents Processed : {summary['total_intents_processed']}")
            print(f"Total Trading Volume    : ${summary['total_volume_usd']:,.2f}")
            print(f"CoW Peer Matches Found  : {summary['cow_peer_matches_count']}")
            print(f"Across Fast-Fills Exec  : {summary['across_fast_fills_count']}")
            print(f"Net Capital Saved       : ${summary['net_user_capital_saved_usd']:,.2f}")
            print("-" * 72)
            print(f"Naive AMM Delivered     : ${naive['delivered_to_users_usd']:,.2f} (Loss: -${naive['total_loss_usd']:,.2f})")
            print(f"Naive Sandwich MEV Lost : -${naive['sandwich_mev_lost_usd']:,.2f}")
            print(f"Naive AMM Fees Paid     : -${naive['amm_liquidity_fees_usd']:,.2f}")
            print(f"Naive Settlement Time   : {naive['average_settlement_time']}")
            print("-" * 72)
            print(f"Intent Network Delivered: ${intent['delivered_to_users_usd']:,.2f} (Surplus: +${abs(intent['total_loss_usd']):,.2f})")
            print(f"Sandwich MEV Extracted  : ${intent['sandwich_mev_extracted_usd']:,.2f} (100% Shielded)")
            print(f"Auction Surplus Returned: +${intent['user_auction_surplus_returned_usd']:,.2f}")
            print(f"Average Settlement Time : {intent['average_settlement_time']}")
            print("=" * 72)

    elif args.command == "simulate":
        sim = IntentFlowSimulator(random_seed=args.seed)
        intents = sim.generate_intent_batch(batch_size=args.count, cow_pairing_ratio=0.35)
        print(f"Generated {len(intents)} intents:")
        for it in intents:
            print(f" - [{it.intent_id}] {it.source_chain.value} -> {it.dest_chain.value} | "
                  f"{it.input_amount:.4f} {it.input_token} -> {it.output_token}")


if __name__ == "__main__":
    main()
