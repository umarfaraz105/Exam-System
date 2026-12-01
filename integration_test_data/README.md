# Integration test data (import in this order)

Real Hubballi ESA course codes and names come from the November 2025 timetable (demo file 01). Student names are
invented, SRNs follow the confirmed structure, and emails are @example.test. Course credits are a test value (3)
because the timetable does not carry credits.

## Good files: must load with no errors

| Step | File | Screen | Expected |
|---|---|---|---|
| 1 | 01_course_catalog.csv | Setup > Step 1 Course catalog | 105 courses created |
| 2 | 02_student_list.csv | Setup > Step 2 Student list | 58 students; 58 logins; passwords shown once (save the CSV) |
| 3 | 03_registrations_2026-27.csv | Registration (select cycle 2026-27 first; rows for any other year are errors) | 466 rows, 0 errors, 0 warnings. 2 BACKLOG rows accepted silently |
| 4 | Timetable upload (demo file 01 from the demo_data folder) | Timetable | Every code is in the catalog, so no "not in catalog" warnings |

Note on backlogs: the Hubballi timetable has no semester V papers for Computer Science (the known CSE V gap). The two
BACKLOG rows use a real timetable paper from another department, registered at semester 3. They test the BACKLOG path only.

## Bad files: each must be rejected, and the message names the row and the column

Catalog (Step 1):
- c01_catalog_duplicate_code.csv: row 3, course_code, "duplicate of row 2"
- c02_catalog_missing_department.csv: row 2, department, "required value is missing"
- c03_catalog_credits_not_number.csv: row 2, credits, "must be a whole number"
- c04_catalog_bad_yes_no.csv: row 2, is_elective, "use yes or no"
- c05_catalog_wrong_header.csv: header, missing name/credits/department

Registrations (Step 3):
- r01_unknown_course_code.csv: course_code ZZZ999 not found
- r02_unknown_usn.csv: usn not found (the student is not in the student list yet)
- r03_course_name_instead_of_code.csv: course_code, "looks like a course name; use course code 24EARC401"
- r04_semester_out_of_range.csv: semester '9' must be 1-8
- r05_missing_academic_year_column.csv: missing column academic_year

Student list (Step 2): the earlier se01–se05 files in demo_data reject with the row and column.

## Why the student list failed on the Registration page

04_students_srn_test.csv is the student list (srn, name, department, branch, semester, email). The Registration page
expects course registrations (usn, course_code, semester, academic_year). Upload the student list at Setup > Step 2,
then the registrations at Registration.

## Tests

backend/tests/test_integration_data.py runs every file above through the real parsers (no database):
`python -m pytest --noconftest tests/test_integration_data.py`
