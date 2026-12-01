"""Quick test to verify unique constraints include scope."""

from sqlalchemy import create_engine, inspect

# Use the test database
engine = create_engine("sqlite:///exam_system_test.db")
inspector = inspect(engine)

print("=== workflow_step constraints ===")
for constraint in inspector.get_unique_constraints("workflow_step"):
    print(f"  {constraint['name']}: {constraint['column_names']}")

print("\n=== order_assignment constraints ===")
for constraint in inspector.get_unique_constraints("order_assignment"):
    print(f"  {constraint['name']}: {constraint['column_names']}")

# Check if scope column exists
print("\n=== Checking scope columns ===")
for table in [
    "exam",
    "timetable_draft",
    "seating_plan",
    "duty_plan",
    "exam_order",
    "workflow_step",
    "order_assignment",
]:
    columns = [c["name"] for c in inspector.get_columns(table)]
    has_scope = "scope" in columns
    print(f"  {table}: {'✓' if has_scope else '✗'} scope column")
