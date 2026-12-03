import sqlite3
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
DB_PATH = DATA_DIR / "temp_university.db"


def create_database(database_path: str | Path = DB_PATH) -> Path:
    target_path = Path(database_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if target_path.exists():
        target_path.unlink()
    connection = sqlite3.connect(target_path)
    connection.executescript(
        """
        CREATE TABLE departments (
            department_id INTEGER PRIMARY KEY,
            department_name TEXT NOT NULL,
            building TEXT
        );
        CREATE TABLE students (
            student_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            department_id INTEGER NOT NULL,
            enrollment_year INTEGER,
            attendance_percent REAL,
            FOREIGN KEY (department_id) REFERENCES departments(department_id)
        );
        CREATE TABLE courses (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL,
            course_name TEXT NOT NULL,
            department_id INTEGER NOT NULL,
            credits INTEGER,
            FOREIGN KEY (department_id) REFERENCES departments(department_id)
        );
        CREATE TABLE enrollments (
            enrollment_id INTEGER PRIMARY KEY,
            student_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,
            academic_period TEXT NOT NULL,
            marks REAL,
            grade TEXT,
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (course_id) REFERENCES courses(course_id)
        );
        """
    )
    departments = [
        (1, "Computer Science", "Innovation Block"),
        (2, "Information Technology", "Technology Block"),
        (3, "Electronics", "Engineering Block"),
        (4, "Mechanical", "Manufacturing Block"),
    ]
    connection.executemany("INSERT INTO departments VALUES (?, ?, ?)", departments)
    students = [
        (1001, "Aarav Sharma", 1, 2023, 92.5),
        (1002, "Diya Patel", 1, 2024, 88.0),
        (1003, "Ishaan Verma", 2, 2023, 81.5),
        (1004, "Ananya Rao", 2, 2024, 76.0),
        (1005, "Kabir Nair", 3, 2022, 84.0),
        (1006, "Meera Singh", 3, 2024, 95.0),
        (1007, "Rohan Das", 4, 2023, 79.5),
        (1008, "Sara Khan", 4, 2022, 91.0),
    ]
    connection.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?)", students)
    courses = [
        (1, "CS101", "Data Structures", 1, 4),
        (2, "CS102", "Database Systems", 1, 4),
        (3, "IT101", "Web Technologies", 2, 3),
        (4, "EC101", "Digital Systems", 3, 4),
        (5, "ME101", "Thermodynamics", 4, 4),
    ]
    connection.executemany("INSERT INTO courses VALUES (?, ?, ?, ?, ?)", courses)
    enrollments = [
        (1, 1001, 1, "2025-S1", 91.0, "A"), (2, 1001, 2, "2025-S1", 88.0, "A"),
        (3, 1002, 1, "2025-S1", 82.0, "A"), (4, 1002, 2, "2025-S2", 86.0, "A"),
        (5, 1003, 3, "2025-S1", 74.0, "B"), (6, 1004, 3, "2025-S2", 68.0, "C"),
        (7, 1005, 4, "2025-S1", 79.0, "B"), (8, 1006, 4, "2025-S2", 94.0, "A"),
        (9, 1007, 5, "2025-S1", 71.0, "B"), (10, 1008, 5, "2025-S2", 89.0, "A"),
    ]
    connection.executemany("INSERT INTO enrollments VALUES (?, ?, ?, ?, ?, ?)", enrollments)
    connection.commit()
    connection.close()
    return target_path


if __name__ == "__main__":
    print(create_database())
