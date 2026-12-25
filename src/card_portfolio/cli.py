"""python -m card_portfolio.cli STAGE"""
import argparse
import importlib
import time

from .common import get_spark, load_config

STAGES = ["panel", "kpis", "model", "sizing", "figures"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--config", default="config/config.yaml")
    args = parser.parse_args()
    cfg = load_config(args.config)
    start = time.time()
    module = importlib.import_module(f".{args.stage}", __package__)
    if args.stage == "figures":
        module.run(cfg)
    else:
        spark = get_spark()
        module.run(spark, cfg)
        spark.stop()
    print(f"{args.stage}: done in {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
