import random
import uuid
from datetime import datetime, timedelta

from faker import Faker

# category: (weight, typical legit amount in $)
CATEGORIES = {
    "gas_transport": (10, 60),
    "grocery_pos": (10, 100),
    "home": (9, 55),
    "shopping_pos": (9, 70),
    "kids_pets": (9, 50),
    "shopping_net": (8, 60),
    "entertainment": (7, 50),
    "food_dining": (7, 50),
    "personal_care": (7, 30),
    "health_fitness": (7, 50),
    "misc_pos": (6, 40),
    "misc_net": (5, 60),
    "grocery_net": (4, 50),
    "travel": (3, 100),
}

# Fraud in the training data: small "card testing" charges, then large purchases.
SMALL_FRAUD = {"gas_transport": (8, 14), "misc_pos": (6, 12), "grocery_net": (9, 15)}
LARGE_FRAUD = {
    "shopping_net": (700, 1100),
    "shopping_pos": (700, 1050),
    "misc_net": (600, 1000),
    "grocery_pos": (250, 350),
}
NIGHT_HOURS = [22, 23, 0, 1, 2, 3]
# Card profiles (age, town size) come from a fixed seed, so a restarted app keeps them.
# Everything else, transaction ids included, stays random per process.
PROFILE_SEED = 9001


class Generator:
    def __init__(self, seed=None, customers=40, start=None):
        self.random = random.Random(seed)
        self.faker = Faker("en_US")
        self.faker.seed_instance(seed)

        today = datetime.now().replace(hour=21, minute=30, second=0, microsecond=0)
        self.clock = start or today
        self.burst = None

        self.merchants = {}
        for category in CATEGORIES:
            self.merchants[category] = [self.faker.company() for _ in range(5)]

        profiles = random.Random(PROFILE_SEED if seed is None else seed)
        self.customers = []
        for number in range(customers):
            self.customers.append(
                {
                    "card_id": f"card_{9001 + number}",
                    "age": profiles.randint(18, 85),
                    "city_pop": int(profiles.lognormvariate(8, 1.8)) + 20,
                }
            )

    def transaction(self, customer, time, category, amount, injected_fraud):
        return {
            "txn_id": uuid.UUID(int=self.random.getrandbits(128)).hex,
            "time": time.isoformat(),
            "card_id": customer["card_id"],
            "merchant": self.random.choice(self.merchants[category]),
            "category": category,
            "amount": round(amount, 2),
            "age": customer["age"],
            "city_pop": customer["city_pop"],
            "injected_fraud": injected_fraud,
        }

    def legit_amount(self, category):
        typical = CATEGORIES[category][1]
        return max(1.0, self.random.lognormvariate(0, 0.8) * typical)

    def pick_category(self):
        names = list(CATEGORIES)
        weights = [CATEGORIES[name][0] for name in names]
        return self.random.choices(names, weights=weights)[0]

    def history(self, per_customer=25):
        """Past legit transactions, so every card has a normal to compare against."""
        past = []
        for customer in self.customers:
            for _ in range(per_customer):
                time = self.clock - timedelta(minutes=self.random.randint(60, 30 * 24 * 60))
                category = self.pick_category()
                amount = self.legit_amount(category)
                past.append(self.transaction(customer, time, category, amount, False))
        past.sort(key=lambda txn: txn["time"])
        return past

    def burst_chance(self):
        if self.clock.hour in NIGHT_HOURS:
            return 0.06
        return 0.005

    def start_burst(self):
        self.burst = {
            "customer": self.random.choice(self.customers),
            "small_left": self.random.randint(0, 2),
            "large_left": self.random.randint(3, 8),
        }

    def fraud_transaction(self):
        if self.burst["small_left"] > 0:
            self.burst["small_left"] -= 1
            category = self.random.choice(list(SMALL_FRAUD))
            low, high = SMALL_FRAUD[category]
        else:
            self.burst["large_left"] -= 1
            category = self.random.choice(list(LARGE_FRAUD))
            low, high = LARGE_FRAUD[category]

        customer = self.burst["customer"]
        if self.burst["small_left"] == 0 and self.burst["large_left"] == 0:
            self.burst = None
        amount = self.random.uniform(low, high)
        return self.transaction(customer, self.clock, category, amount, True)

    def next_transaction(self):
        self.clock += timedelta(seconds=self.random.randint(30, 300))
        if self.burst is None and self.random.random() < self.burst_chance():
            self.start_burst()
        if self.burst is not None and self.random.random() < 0.6:
            return self.fraud_transaction()

        customer = self.random.choice(self.customers)
        category = self.pick_category()
        amount = self.legit_amount(category)
        return self.transaction(customer, self.clock, category, amount, False)
