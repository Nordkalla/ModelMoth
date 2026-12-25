import argparse
import json
import loom

parser = argparse.ArgumentParser(
    description="Discover local Civitai models"
)
parser.add_argument(
    "--retry",
    action="store_true",
    help="Retry previously unidentified hashes"
)
args = parser.parse_args()

def progress(index, total, filename):
    print(f"[{index}/{total}] {filename}", flush=True)

result = loom.discover_local_models(
    progress=progress,
    retry=args.retry
)

print(json.dumps(result, indent=2, default=str))
