import math


def describe_gap(seconds):
    if seconds < 3600:
        return f"{seconds / 60:.0f} minutes"
    if seconds < 86400:
        return f"{seconds / 3600:.1f} hours"
    return f"{seconds / 86400:.1f} days"


def transaction_text(row):
    time = row["time"]
    lines = [
        f"Amount: ${row['amount']:.2f} at {row['merchant']}, category {row['category']}.",
        f"When: {time.day_name()} at {time.hour:02d}:{time.minute:02d}.",
        f"Fraud rate for this category: {row['category_fraud_rate']:.2%}.",
    ]

    if math.isnan(row["amount_mean_30d"]):
        lines.append("No transactions on this card in the last 30 days.")
    else:
        lines.append(
            f"Card's mean amount over the last 30 days: ${row['amount_mean_30d']:.2f}, "
            f"so this is {row['amount_ratio_30d']:.1f}x the usual."
        )

    lines.append(
        f"Transactions on this card in the last hour: {row['txn_count_1h']}; "
        f"in the last 24 hours: {row['txn_count_24h']}."
    )

    if math.isnan(row["seconds_since_last"]):
        lines.append("This is the first transaction seen on this card.")
    else:
        gap = describe_gap(row["seconds_since_last"])
        lines.append(f"Time since the card's previous transaction: {gap}.")

    lines.append(f"Customer age: {row['age']}.")
    return "\n".join(lines)
