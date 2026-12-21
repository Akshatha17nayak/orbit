import csv


def estimate(pincode):
    with open("/data/rates.csv", newline="", encoding="utf-8") as rates_file:
        for row in csv.DictReader(rates_file):
            if row["pincode"] == pincode:
                return int(row["price"])
    raise ValueError(f"No shipping rate found for pincode {pincode}")