import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
import numpy as np
from PIL import Image


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.TemporaryDirectory()
        self.original_paths = (
            main.DATA_DIR,
            main.IMAGE_DIR,
            main.STUDENTS_FILE,
            main.ATTENDANCE_FILE,
        )
        main.DATA_DIR = Path(self.data_dir.name)
        main.IMAGE_DIR = main.DATA_DIR / "student_images"
        main.STUDENTS_FILE = main.DATA_DIR / "registered_students.csv"
        main.ATTENDANCE_FILE = main.DATA_DIR / "attendance.csv"
        main.IMAGE_DIR.mkdir()
        main.ensure_data_files()
        self.environment = patch.dict(
            os.environ,
            {
                "FACESNAP_USERNAME": "test-admin",
                "FACESNAP_PASSWORD": "test-password",
            },
        )
        self.environment.start()
        main.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = main.app.test_client()

    def tearDown(self):
        self.environment.stop()
        (
            main.DATA_DIR,
            main.IMAGE_DIR,
            main.STUDENTS_FILE,
            main.ATTENDANCE_FILE,
        ) = self.original_paths
        self.data_dir.cleanup()

    def csrf_token(self, response):
        match = re.search(
            r'name="_csrf_token" value="([^"]+)"',
            response.get_data(as_text=True),
        )
        self.assertIsNotNone(match)
        return match.group(1)

    def sign_in(self):
        page = self.client.get("/login")
        return self.client.post(
            "/login",
            data={
                "username": "test-admin",
                "password": "test-password",
                "_csrf_token": self.csrf_token(page),
            },
            follow_redirects=True,
        )

    def test_workspace_pages_and_exports_require_sign_in(self):
        self.assertEqual(self.client.get("/students").status_code, 302)
        self.assertEqual(self.client.get("/attendance").status_code, 302)

        response = self.sign_in()
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Good to see you.", response.data)

        for path in ("/students", "/attendance", "/students/export.csv", "/attendance/export.csv"):
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200, path)
            self.assertEqual(page.headers["Cache-Control"], "no-store")

    def test_mutations_require_a_csrf_token(self):
        self.sign_in()
        response = self.client.post("/logout")
        self.assertEqual(response.status_code, 400)

    def test_registration_scan_and_duplicate_attendance(self):
        response = self.sign_in()
        token = self.csrf_token(response)

        with patch.object(main.face_recognition, "face_encodings", return_value=[np.zeros(128)]):
            registration = self.client.post(
                "/students",
                data={
                    "name": "Alex Morgan",
                    "roll_no": "CS-1024",
                    "photo": (self.make_photo(), "student.jpg"),
                    "_csrf_token": token,
                },
            )
        self.assertEqual(registration.status_code, 302)
        self.assertEqual(len(main.read_students()), 1)

        with (
            patch.object(main.face_recognition, "face_locations", return_value=[(0, 1, 1, 0)]),
            patch.object(main.face_recognition, "face_encodings", return_value=[np.zeros(128)]),
            patch.object(main.face_recognition, "face_distance", return_value=np.array([0.1])),
        ):
            first_scan = self.client.post(
                "/api/attendance/scan",
                data={"image": (self.make_photo(), "scan.jpg")},
                headers={"X-CSRF-Token": token},
            )
            duplicate_scan = self.client.post(
                "/api/attendance/scan",
                data={"image": (self.make_photo(), "scan.jpg")},
                headers={"X-CSRF-Token": token},
            )

        self.assertEqual(first_scan.status_code, 200)
        self.assertEqual(first_scan.json["marked"][0]["roll_no"], "CS-1024")
        self.assertEqual(duplicate_scan.status_code, 200)
        self.assertEqual(duplicate_scan.json["duplicates"][0]["roll_no"], "CS-1024")
        self.assertEqual(len(main.read_attendance()), 1)

    def make_photo(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (64, 64), color="white").save(image_buffer, format="JPEG")
        image_buffer.seek(0)
        return image_buffer


if __name__ == "__main__":
    unittest.main()
