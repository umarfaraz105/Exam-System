"""
Seed official Indian Government and Karnataka State holidays into the database.
Run this once to populate holidays for 2026-2027 for all institutions.

Usage (from exam-system/backend/):
    python -m scripts.seed_holidays
"""

from datetime import date
from sqlalchemy import select
from app.core.db import SessionLocal
from app.models import Holiday, Institution, User

# Each entry: (date, reason_string)
# National Holidays (India – Gazetted)
NATIONAL_2026 = [
    (date(2026, 1, 26), "Republic Day (National Holiday)"),
    (date(2026, 8, 15), "Independence Day (National Holiday)"),
    (date(2026, 10,  2), "Gandhi Jayanti (National Holiday)"),
]
NATIONAL_2027 = [
    (date(2027, 1, 26), "Republic Day (National Holiday)"),
    (date(2027, 8, 15), "Independence Day (National Holiday)"),
    (date(2027, 10,  2), "Gandhi Jayanti (National Holiday)"),
]

# Karnataka State General Holidays (Official Government Notification)
KARNATAKA_2026 = [
    (date(2026,  1, 14), "Makara Sankranti (Karnataka State Holiday)"),
    (date(2026,  2, 15), "Maha Shivaratri (Karnataka State Holiday)"),
    (date(2026,  3, 20), "Ugadi – Kannada New Year (Karnataka State Holiday)"),
    (date(2026,  3, 21), "Idul Fitr (Karnataka State Holiday)"),
    (date(2026,  3, 31), "Mahavir Jayanti (Karnataka State Holiday)"),
    (date(2026,  4,  3), "Good Friday (Karnataka State Holiday)"),
    (date(2026,  4, 14), "Dr. B.R. Ambedkar Jayanti (Karnataka State Holiday)"),
    (date(2026,  4, 20), "Basava Jayanti (Karnataka State Holiday)"),
    (date(2026,  5,  1), "May Day / Labour Day (Karnataka State Holiday)"),
    (date(2026,  5, 27), "Bakrid / Eid al-Adha (Karnataka State Holiday)"),
    (date(2026,  6, 26), "Muharram (Karnataka State Holiday)"),
    (date(2026,  8, 26), "Eid-e-Milad (Karnataka State Holiday)"),
    (date(2026,  9, 14), "Ganesh Chaturthi (Karnataka State Holiday)"),
    (date(2026, 10, 10), "Mahalaya Amavasye (Karnataka State Holiday)"),
    (date(2026, 10, 19), "Maha Navami / Dasara (Karnataka State Holiday)"),
    (date(2026, 10, 20), "Vijaya Dashami / Dasara (Karnataka State Holiday)"),
    (date(2026, 10, 26), "Maharishi Valmiki Jayanti (Karnataka State Holiday)"),
    (date(2026, 11,  1), "Kannada Rajyotsava – Karnataka Formation Day (State Holiday)"),
    (date(2026, 11,  8), "Deepavali (Karnataka State Holiday)"),
    (date(2026, 11,  9), "Deepavali Holiday (Karnataka State Holiday)"),
    (date(2026, 11, 27), "Kanakadasa Jayanti (Karnataka State Holiday)"),
    (date(2026, 12, 25), "Christmas Day (Karnataka State Holiday)"),
]
KARNATAKA_2027 = [
    (date(2027,  1, 14), "Makara Sankranti (Karnataka State Holiday)"),
    (date(2027,  3,  6), "Maha Shivaratri (Karnataka State Holiday)"),
    (date(2027,  3,  9), "Khutba-e-Ramzan (Karnataka State Holiday)"),
    (date(2027,  3, 26), "Good Friday (Karnataka State Holiday)"),
    (date(2027,  4,  8), "Ugadi – Kannada New Year (Karnataka State Holiday)"),
    (date(2027,  4, 14), "Dr. B.R. Ambedkar Jayanti (Karnataka State Holiday)"),
    (date(2027,  4, 19), "Mahavir Jayanti (Karnataka State Holiday)"),
    (date(2027,  5,  1), "May Day / Labour Day (Karnataka State Holiday)"),
    (date(2027,  5,  9), "Basava Jayanti (Karnataka State Holiday)"),
    (date(2027,  5, 17), "Bakrid / Eid al-Adha (Karnataka State Holiday)"),
    (date(2027,  6,  6), "Muharram (Karnataka State Holiday)"),
    (date(2027,  8, 15), "Eid-e-Milad (Karnataka State Holiday)"),
    (date(2027,  9,  4), "Ganesh Chaturthi (Karnataka State Holiday)"),
    (date(2027,  9, 29), "Mahalaya Amavasye (Karnataka State Holiday)"),
    (date(2027, 10,  9), "Maha Navami / Dasara (Karnataka State Holiday)"),
    (date(2027, 10, 10), "Vijaya Dashami / Dasara (Karnataka State Holiday)"),
    (date(2027, 10, 15), "Maharishi Valmiki Jayanti (Karnataka State Holiday)"),
    (date(2027, 10, 28), "Naraka Chaturdashi (Karnataka State Holiday)"),
    (date(2027, 10, 29), "Deepavali (Karnataka State Holiday)"),
    (date(2027, 11,  1), "Kannada Rajyotsava – Karnataka Formation Day (State Holiday)"),
    (date(2027, 11, 16), "Kanakadasa Jayanti (Karnataka State Holiday)"),
    (date(2027, 12, 25), "Christmas Day (Karnataka State Holiday)"),
]

ALL_HOLIDAYS = NATIONAL_2026 + KARNATAKA_2026 + NATIONAL_2027 + KARNATAKA_2027


def seed_holidays() -> None:
    with SessionLocal() as session:
        institutions = list(session.scalars(select(Institution)))
        if not institutions:
            print("⚠  No institutions found. Run the main seed first.")
            return

        # We need a system user to satisfy the declared_by FK.
        # Use the first admin user of each institution.
        total_added = 0
        for inst in institutions:
            admin = session.scalar(
                select(User)
                .where(User.institution_id == inst.id, User.role == "ADMIN")
                .limit(1)
            )
            if admin is None:
                print(f"  ⚠  No ADMIN user for institution {inst.id} – skipping")
                continue

            existing: set[date] = set(
                session.scalars(
                    select(Holiday.date).where(Holiday.institution_id == inst.id)
                )
            )
            added = 0
            seen_in_batch: set[date] = set()
            for hdate, reason in ALL_HOLIDAYS:
                if hdate in existing or hdate in seen_in_batch:
                    continue
                seen_in_batch.add(hdate)
                session.add(
                    Holiday(
                        institution_id=inst.id,
                        date=hdate,
                        reason=reason,
                        declared_by=admin.id,
                    )
                )
                print(f"  ✅ {hdate}  {reason}")
                added += 1

            session.commit()
            print(f"\n  Institution '{inst.id}': {added} holidays added ({len(existing)} already present)\n")
            total_added += added

        print(f"Done – {total_added} total holidays seeded.")


if __name__ == "__main__":
    seed_holidays()
