#!/usr/bin/env python3
"""StrukRapi — read an Indonesian receipt/label photo into tidy JSON, locally.

VisionPsy2-850M (GGUF, llama.cpp) does the seeing; this script does the
checking: it parses the model's JSON, then verifies the arithmetic
(items vs subtotal, total vs payment/change) and flags every mismatch
instead of silently trusting the model. No cloud, no API key: the photo
never leaves the machine.

Usage:
  python3 struk_rapi.py --image examples/01-struk-jelas.png \
      --model models/VisionPsy2-850M-q4_k_m-imat.gguf \
      --mmproj models/mmproj-VisionPsy2-850M-q8.gguf \
      --llama-bin ./llama.cpp/build/bin/llama-mtmd-cli
"""
import argparse, json, re, subprocess, sys, time

PROMPT = """You are reading a photo of an Indonesian receipt or product label.
Extract ONLY what is visible. Reply with a single JSON object, no markdown, no explanation:
{
  "merchant": string or null,
  "date": string or null,
  "items": [{"name": string, "qty": number, "unit_price": number, "line_total": number}],
  "subtotal": number or null,
  "discount": number or null,
  "total": number or null,
  "paid": number or null,
  "change": number or null,
  "currency": "IDR",
  "notes": [string]
}
Rules: numbers are plain integers in rupiah (68.000 means 68000, write 68000 not 68.000). paid is the cash tendered (lines like Tunai/Bayar), NEVER copy total into paid. subtotal and discount only if actually printed; otherwise null, do not compute them. If a field is
not visible or unreadable, use null and say so in notes. If two different
prices are shown (normal vs promo), put the promo price in total and explain
both prices in notes. Never invent items or prices."""


LABEL_PROMPT = """You are reading a photo of an Indonesian product price label.
Extract ONLY what is visible. Reply with a single JSON object, no markdown, no explanation:
{
  "product": string or null,
  "normal_price": number or null,
  "promo_price": number or null,
  "savings": number or null,
  "expiry": string or null,
  "currency": "IDR",
  "notes": [string]
}
Rules: prices are plain integers in rupiah: Rp 21.900 means 21900, write 21900
never 21.9 or 21.900. normal_price is the regular price, promo_price is the
discounted/promo price if shown, savings is the stated amount saved (Hemat).
expiry is the Exp date if printed, format as printed. A savings line is NOT a
product and NOT a quantity. If a field is not visible, use null and say so in
notes. Never invent prices."""

def check_label(data):
    findings = []
    n, p, s = data.get("normal_price"), data.get("promo_price"), data.get("savings")
    if None not in (n, p, s) and abs((n - p) - s) > 1:
        findings.append(f"normal - promo = {n-p:,.0f} but savings says {s:,.0f}")
    if p is not None and n is not None and p >= n:
        findings.append(f"promo price {p:,.0f} is not below normal price {n:,.0f}")
    if not data.get("product"):
        findings.append("product name not extracted")
    if n is None and p is None:
        findings.append("no price extracted")
    for k in ("normal_price", "promo_price", "savings"):
        v = data.get(k)
        if isinstance(v, float) and v < 1000:
            findings.append(f"{k}={v} looks 1000x too small (thousand-separator misread)")
    return findings

def run_model(args):
    prompt = LABEL_PROMPT if args.mode == "label" else PROMPT
    cmd = [args.llama_bin, "-m", args.model, "--mmproj", args.mmproj,
           "--image", args.image, "-p", prompt,
           "-n", str(args.max_tokens), "--temp", "0",
           "-c", str(args.ctx), "-t", str(args.threads)]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout)
    elapsed = time.time() - t0
    if p.returncode != 0:
        raise RuntimeError(f"llama-mtmd-cli failed ({p.returncode}): {p.stderr[-2000:]}")
    return p.stdout, elapsed

def normalize_idr_numbers(text):
    """Indonesian receipts print 68.000 for 68000. The model often copies that
    verbatim into JSON, where 68.000 parses as 68.0 (1000x too small, uniform
    scale so arithmetic checks cannot see it). Deterministically strip dot
    thousand separators (groups of exactly 3 digits) before parsing.
    Genuine decimals like 21.9 (1-2 digits after the dot) are untouched."""
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"(\d)\.(\d{3})(?![\d])", r"\1\2", text)
    return text

def extract_json(text):
    text = normalize_idr_numbers(text)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("model output contained no JSON object")
    return json.loads(m.group(0))

def check(data):
    """Arithmetic honesty checks. Returns list of human-readable findings."""
    findings = []
    items = data.get("items") or []
    line_sum = 0
    for it in items:
        if isinstance(it.get('name'), str):
            it['name'] = it['name'].strip()
        qty, unit, line = it.get("qty"), it.get("unit_price"), it.get("line_total")
        if None not in (qty, unit, line):
            if abs(qty * unit - line) > 1:
                findings.append(f"item '{it.get('name')}': qty x unit_price = {qty*unit:,.0f} but line_total = {line:,.0f}")
            line_sum += line
        elif line is not None:
            line_sum += line
    subtotal, discount, total = data.get("subtotal"), data.get("discount") or 0, data.get("total")
    if items and subtotal is not None and abs(line_sum - subtotal) > 1:
        findings.append(f"items sum to {line_sum:,.0f} but subtotal says {subtotal:,.0f}")
    if subtotal is not None and total is not None and abs(subtotal - abs(discount) - total) > 1:
        findings.append(f"subtotal - discount = {subtotal-abs(discount):,.0f} but total says {total:,.0f}")
    paid, change = data.get("paid"), data.get("change")
    if change is not None and paid is None:
        findings.append("change extracted but paid missing (cash tendered line missed?)")
    if paid is not None and change is None and total is not None and paid != total:
        findings.append("paid extracted but change missing")
    if None not in (paid, change, total) and abs(paid - total - change) > 1:
        findings.append(f"paid - total = {paid-total:,.0f} but change says {change:,.0f}")
    if not items:
        findings.append("no line items extracted")
    if total is None:
        findings.append("total not found / unreadable")
    elif isinstance(total, float) and total < 1000:
        findings.append(f"total={total} looks 1000x too small (thousand-separator misread)")
    return findings

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--image", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--mmproj", required=True)
    ap.add_argument("--llama-bin", default="llama-mtmd-cli")
    ap.add_argument("--max-tokens", type=int, default=768)
    ap.add_argument("--ctx", type=int, default=8192)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--mode", choices=["receipt", "label"], default="receipt")
    ap.add_argument("--raw", action="store_true", help="also print raw model output")
    args = ap.parse_args()

    raw, elapsed = run_model(args)
    if args.raw:
        print("----- raw model output -----\n" + raw + "\n----------------------------", file=sys.stderr)
    data = extract_json(raw)
    findings = check_label(data) if args.mode == 'label' else check(data)
    out = {"image": args.image, "elapsed_seconds": round(elapsed, 1),
           "extracted": data, "arithmetic_findings": findings,
           "verdict": "consistent" if not findings else "needs human check"}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if not findings else 2

if __name__ == "__main__":
    sys.exit(main())
