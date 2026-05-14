#!/usr/bin/env python3
"""Issue #1 restitution — verify on-chain.

Fetches all data from the chain via REST. No SSH, no external services.
Caller must point ARCHIVE_REST at an archive node with full epoch-247 state.
"""
import os, sys, requests
from pathlib import Path

env_file = Path(__file__).parent / ".env"
if env_file.exists():
    for line in env_file.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

REST = os.environ.get("ARCHIVE_REST", "").rstrip("/")
if not REST:
    sys.exit("ERROR: ARCHIVE_REST is required (Gonka archive node REST URL, port 1317).\n"
             "  Set via env var:  docker run --rm -e ARCHIVE_REST=http://<host>:1317 <image>\n"
             "  Or via .env file: echo 'ARCHIVE_REST=http://<host>:1317' > .env")

EPOCH = 247
END_BLOCK = 3828722        # last block of epoch 247
SETTLE_BLOCK = 3835723     # post-settlement query height
FULL_RATE = 0.325973       # GNK per weight at epoch 247
                           # verify: take any healthy host's rewarded_coins/weight = 0.325973

VICTIMS = [
    "gonka1hytku6t3cfd7wppyrjvu357jjqpsgsw6wcprcy",
    "gonka1elw9xd79mpsrt7jqwkweg6yv02nvda49xhcej2",
    "gonka188qynuf5zs5966vzlrf2q2tj7h7laa995vrxr3",
    "gonka1sa32xmpxvv7nepfc22004rgdl4ddjvne42guce",
    "gonka1vz2jg42w39l63dmvmjqdsnxx0ywnzt9nzypdy7",
    "gonka1yt2s5u5k06rm2au8dsqm4kzwmw7klqsrd6xd95",
    "gonka168yvlgt9jg86frg2z90cc8w4pz9hnd7f8lshux",
    "gonka1xwkesaxvdadh9wt9yyladu0r260s7whklcktds",
    "gonka1w29nvdy6caqtrw30whz9h6ghl0xszwh3egndah",
]


def get(path, height=None):
    headers = {"x-cosmos-block-height": str(height)} if height else {}
    r = requests.get(f"{REST}{path}", headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def fetch_root_weights(epoch, height):
    j = get(f"/productscience/inference/inference/epoch_group_data/{epoch}", height)
    return {vw["member_address"]: vw for vw in j["epoch_group_data"].get("validation_weights", [])}


def fetch_subgroup_index(epoch, height):
    out = {}
    next_key = None
    while True:
        params = "pagination.limit=200"
        if next_key:
            params += f"&pagination.key={next_key}"
        j = get(f"/productscience/inference/inference/epoch_group_data?{params}", height)
        for sg in j.get("epoch_group_data", []):
            if str(sg.get("epoch_index")) != str(epoch) or not sg.get("model_id"):
                continue
            for vw in sg.get("validation_weights", []):
                addr = vw.get("member_address")
                if addr:
                    out.setdefault(addr, []).extend(vw.get("ml_nodes", []))
        next_key = (j.get("pagination") or {}).get("next_key")
        if not next_key:
            return out


def fetch_eps(epoch, addr, height):
    j = get(f"/productscience/inference/inference/epoch_performance_summary/{epoch}/{addr}", height)
    return j.get("epochPerformanceSummary") or {}


def main():
    print(f"Issue #1 restitution — epoch {EPOCH}")
    print(f"REST: {REST}")
    print(f"FULL_RATE: {FULL_RATE} GNK/weight")
    print()

    root = fetch_root_weights(EPOCH, END_BLOCK)
    subgroups = fetch_subgroup_index(EPOCH, END_BLOCK)

    cols = ("#", "address", "weight", "poc_weight", "cw",
            "inferences", "missed", "invalid", "rewarded", "expected", "compensate")
    print("{:<3}{:<48}{:>8}{:>12}{:>6}{:>12}{:>8}{:>9}{:>11}{:>13}{:>14}".format(*cols))
    print("-" * 144)

    tot_w = tot_pw = tot_inf = tot_miss = tot_inv = 0
    tot_rew = tot_exp = tot_comp = 0.0

    for i, addr in enumerate(VICTIMS, 1):
        vw = root.get(addr, {})
        weight = int(vw.get("weight", 0))
        cw = int(vw.get("confirmation_weight", 0))
        ml_nodes = subgroups.get(addr, [])
        poc_weight = sum(int(n.get("poc_weight", 0)) for n in ml_nodes)

        eps = fetch_eps(EPOCH, addr, SETTLE_BLOCK)
        inferences = int(eps.get("inference_count", 0) or 0)
        missed = int(eps.get("missed_requests", 0) or 0)
        invalidated = int(eps.get("invalidated_inferences", 0) or 0)
        rewarded = int(eps.get("rewarded_coins", 0) or 0) / 1e9

        expected = poc_weight * FULL_RATE
        compensate = max(0.0, expected - rewarded)

        tot_w += weight; tot_pw += poc_weight; tot_inf += inferences
        tot_miss += missed; tot_inv += invalidated
        tot_rew += rewarded; tot_exp += expected; tot_comp += compensate

        print(f"{i:<3}{addr:<48}{weight:>8}{poc_weight:>12}{cw:>6}"
              f"{inferences:>12}{missed:>8}{invalidated:>9}"
              f"{rewarded:>11.2f}{expected:>13.2f}{compensate:>14.2f}")

    print("-" * 144)
    print(f"{'TOTAL':<51}{tot_w:>8}{tot_pw:>12}{'':>6}"
          f"{tot_inf:>12}{tot_miss:>8}{tot_inv:>9}"
          f"{tot_rew:>11.2f}{tot_exp:>13.2f}{tot_comp:>14.2f}")


if __name__ == "__main__":
    main()
