"""Regenerate 04_students_srn_test.csv: synthetic names, consistent admission years, real-format SRNs.

Admission year follows the semester in the Nov 2025 odd-semester exam: VII -> 2022 batch, V -> 2023 batch.
The SRNs the user supplied as examples are kept exactly as given (their year is as supplied).
Names are invented for testing; any match to a real person is coincidental.
"""
import csv
import random
import sys

OUT = sys.argv[1]
rng = random.Random(2025)

FIRST = ["Aarav", "Vivek", "Sneha", "Pooja", "Rahul", "Ananya", "Karthik", "Meghana", "Pranav", "Divya",
         "Manoj", "Ritika", "Harish", "Shruthi", "Yashas", "Nikhil", "Chaitra", "Deepak", "Sahana", "Rafeeq",
         "Fathima", "Akash", "Lavanya", "Girish", "Tejaswini", "Suresh", "Priyanka", "Ravi", "Kavya", "Sanjay",
         "Bhavana", "Mahesh", "Nandini", "Yogesh", "Spandana", "Ajay", "Pallavi", "Umesh", "Rukmini", "Shashank"]
LAST = ["Patil", "Hegde", "Kulkarni", "Naik", "Shetty", "Gowda", "Desai", "Joshi", "Bhat", "Rao",
        "Menon", "Iyer", "Shetkar", "Kamath", "Poojari", "Halagatti", "Mulimani", "Hiremath", "Banakar", "Koppad"]

# (department, branch, semester, SRN prefix, serials for generated students)
GROUPS = [
    ("Computer Science and Engineering", "General", "VII", "01FE22BCS", range(101, 108)),
    ("Computer Science and Engineering", "General", "V", "01FE23BCS", range(101, 106)),
    ("Computer Science and Engineering (Artificial Intelligence)", "Artificial Intelligence", "VII", "01FE22BCI", range(101, 105)),
    ("Civil Engineering", "General", "VII", "01FE22BCV", range(101, 105)),
    ("Mechanical Engineering", "General", "VII", "01FE22BME", range(101, 105)),
    ("Electronics and Communication Engineering", "General", "VII", "01FE22BEC", range(101, 104)),
    ("Electronics and Communication Engineering (Industry Integrated)", "Industry Integrated", "VII", "01FE22BEC", range(201, 203)),
    ("Automation and Robotics", "General", "VII", "01FE22BAR", range(405, 407)),
    ("Biotechnology", "General", "VII", "01FE22BBT", range(18, 20)),
    ("Electrical and Electronics Engineering", "General", "VII", "01FE22BEE", range(3, 5)),
    ("Electronics and Communication Engineering (VLSI Design and Technology)", "VLSI Design and Technology", "VII", "01FE22BEV", range(11, 14)),
]

# SRNs the user supplied, kept as given: (srn, department, branch, semester)
SUPPLIED = [
    ("02FE25BCS414", "Computer Science and Engineering", "General", "VII"),
    ("01FE25BCS001", "Computer Science and Engineering", "General", "VII"),
    ("01FE25BCS002", "Computer Science and Engineering", "General", "VII"),
    ("01FE25BCI001", "Computer Science and Engineering (Artificial Intelligence)", "Artificial Intelligence", "VII"),
    ("01FE25BCI002", "Computer Science and Engineering (Artificial Intelligence)", "Artificial Intelligence", "VII"),
    ("01FE25BCV001", "Civil Engineering", "General", "VII"),
    ("01FE25BCV002", "Civil Engineering", "General", "VII"),
    ("01FE25BME001", "Mechanical Engineering", "General", "VII"),
    ("01FE25BME002", "Mechanical Engineering", "General", "VII"),
    ("01FE25BEC001", "Electronics and Communication Engineering", "General", "VII"),
    ("01FE25BEC002", "Electronics and Communication Engineering (Industry Integrated)", "Industry Integrated", "VII"),
    ("01FE25BAR401", "Automation and Robotics", "General", "VII"),
    ("01FE25BAR402", "Automation and Robotics", "General", "VII"),
    ("01FE25BBT016", "Biotechnology", "General", "VII"),
    ("01FE25BBT017", "Biotechnology", "General", "VII"),
    ("01FE24BEE001", "Electrical and Electronics Engineering", "General", "VII"),
    ("01FE24BEE002", "Electrical and Electronics Engineering", "General", "VII"),
    ("01FE23BEV009", "Electronics and Communication Engineering (VLSI Design and Technology)", "VLSI Design and Technology", "VII"),
    ("01FE23BEV010", "Electronics and Communication Engineering (VLSI Design and Technology)", "VLSI Design and Technology", "VII"),
    ("01FE22BCS050", "Computer Science and Engineering", "General", "V"),
]

names = set()


def new_name() -> str:
    while True:
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if name not in names:
            names.add(name)
            return name


rows = []
for srn, dept, branch, sem in SUPPLIED:
    rows.append((srn, new_name(), dept, branch, sem))
for dept, branch, sem, prefix, serials in GROUPS:
    for n in serials:
        srn = f"{prefix}{n:03d}"
        rows.append((srn, new_name(), dept, branch, sem))

seen = set()
for r in rows:
    assert r[0] not in seen, f"duplicate SRN {r[0]}"
    seen.add(r[0])

with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["srn", "name", "department", "branch", "semester", "email"])
    for srn, name, dept, branch, sem in rows:
        w.writerow([srn, name, dept, branch, sem, f"{srn.lower()}@example.test"])
print(len(rows), "students written to", OUT)
