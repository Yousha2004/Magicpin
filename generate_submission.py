import json
import os
import argparse
from datetime import datetime, timezone
import logging

import config
import composer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("generate_submission")

def main():
    parser = argparse.ArgumentParser(description="Generate submission.jsonl from test pairs.")
    parser.add_argument("--test-pairs", default=os.path.join(config.EXPANDED_DIR, "test_pairs.json"))
    parser.add_argument("--out", default="submission.jsonl")
    args = parser.parse_args()

    # Load data
    try:
        with open(args.test_pairs, "r", encoding="utf-8") as f:
            pairs = json.load(f)["pairs"]
            
        categories_dict = {}
        categories_dir = os.path.join(config.EXPANDED_DIR, "categories")
        for fn in os.listdir(categories_dir):
            if fn.endswith(".json"):
                with open(os.path.join(categories_dir, fn), "r", encoding="utf-8") as f:
                    cat = json.load(f)
                    categories_dict[cat["slug"]] = cat

        merchants = {}
        merchants_json = os.path.join(config.EXPANDED_DIR, "merchants_expanded.json")
        if os.path.exists(merchants_json):
            with open(merchants_json, "r", encoding="utf-8") as f:
                merchants = {m["merchant_id"]: m for m in json.load(f)["merchants"]}
        else:
            merchants_dir = os.path.join(config.EXPANDED_DIR, "merchants")
            for fn in os.listdir(merchants_dir):
                if fn.endswith(".json"):
                    with open(os.path.join(merchants_dir, fn), "r", encoding="utf-8") as f:
                        m = json.load(f)
                        merchants[m["merchant_id"]] = m

        customers = {}
        customers_json = os.path.join(config.EXPANDED_DIR, "customers_expanded.json")
        if os.path.exists(customers_json):
            with open(customers_json, "r", encoding="utf-8") as f:
                customers = {c["customer_id"]: c for c in json.load(f)["customers"]}
        else:
            customers_dir = os.path.join(config.EXPANDED_DIR, "customers")
            for fn in os.listdir(customers_dir):
                if fn.endswith(".json"):
                    with open(os.path.join(customers_dir, fn), "r", encoding="utf-8") as f:
                        c = json.load(f)
                        customers[c["customer_id"]] = c

        triggers = {}
        triggers_json = os.path.join(config.EXPANDED_DIR, "triggers_expanded.json")
        if os.path.exists(triggers_json):
            with open(triggers_json, "r", encoding="utf-8") as f:
                triggers = {t["id"]: t for t in json.load(f)["triggers"]}
        else:
            triggers_dir = os.path.join(config.EXPANDED_DIR, "triggers")
            for fn in os.listdir(triggers_dir):
                if fn.endswith(".json"):
                    with open(os.path.join(triggers_dir, fn), "r", encoding="utf-8") as f:
                        t = json.load(f)
                        triggers[t["id"]] = t

    except Exception as e:
        logger.error(f"Failed to load dataset: {e}. Did you run generate_dataset.py?")
        return

    logger.info(f"Loaded {len(pairs)} test pairs. Generating compositions...")

    results = []
    
    for pair in pairs:
        pair_id = pair.get("pair_id") or pair.get("test_id") or pair.get("id")
        merchant_id = pair["merchant_id"]
        trigger_id = pair["trigger_id"]
        customer_id = pair.get("customer_id")

        trigger = triggers.get(trigger_id)
        if not trigger:
            logger.warning(f"Trigger not found for pair {pair_id}: {trigger_id}")
            continue

        if not customer_id:
            customer_id = trigger.get("customer_id")

        merchant = merchants.get(merchant_id)
        if not merchant:
            logger.warning(f"Merchant not found for pair {pair_id}: {merchant_id}")
            continue

        category = categories_dict.get(merchant["category_slug"])
        if not category:
            logger.warning(f"Category not found for merchant {merchant_id} in pair {pair_id}")
            continue

        customer = customers.get(customer_id) if customer_id else None

        logger.info(f"Composing for pair {pair_id} (kind: {trigger.get('kind', 'unknown')})")
        
        try:
            result = composer.compose_message(category, merchant, trigger, customer)
            
            # Format according to challenge rubric
            submission_row = {
                "pair_id": pair_id,
                "merchant_id": merchant_id,
                "trigger_id": trigger_id,
                "customer_id": customer_id,
                "generated_body": result.get("body", ""),
                "generated_cta": result.get("cta", "open_ended"),
                "generated_send_as": result.get("send_as", "vera"),
                "rationale": result.get("rationale", "")
            }
            results.append(submission_row)
            
        except Exception as e:
            logger.error(f"Error composing pair {pair['pair_id']}: {e}")

    # Write output
    with open(args.out, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
            
    logger.info(f"Done. Wrote {len(results)} lines to {args.out}")

if __name__ == "__main__":
    main()
