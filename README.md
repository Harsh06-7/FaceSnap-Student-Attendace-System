# FaceSnap Attendance

FaceSnap is a browser-based student directory and face-recognition attendance app. It has a responsive dashboard, student registration, camera-based attendance, duplicate-attendance checks, searchable records, and CSV export.

## Run locally with Docker

Docker is recommended because `face-recognition` depends on `dlib`.

1. Copy `.env.example` to `.env`.
2. Change the username and password. Replace the secret key with a long random value. Do not commit or share `.env`.
3. Build and start the app:

   ```powershell
   docker compose up --build
   ```

4. Open `http://localhost:5000` and sign in with the credentials you set in `.env`.

The Compose setup stores student photos and CSV data in the persistent `facesnap_data` volume. Use `docker compose down` to stop the app without removing its data.

## Run directly with Python

Use Python 3.12 and install the dependencies in `Requirements.txt`. Installing `dlib` may require CMake and a C++ build toolchain.

```powershell
py -3.12 -m pip install -r Requirements.txt
$env:FACESNAP_USERNAME = "your-admin-name"
$env:FACESNAP_PASSWORD = "use-a-long-unique-password"
$env:FACESNAP_SECRET_KEY = "use-a-long-random-secret"
py -3.12 main.py
```

The local server listens on `http://127.0.0.1:5000`. You can also run `login.py`; it launches the same web app.

## Public hosting

The Docker image is provider-agnostic. Deploy it behind a TLS/HTTPS endpoint, configure `FACESNAP_USERNAME`, `FACESNAP_PASSWORD`, and `FACESNAP_SECRET_KEY` as the provider's secrets, and set `FACESNAP_COOKIE_SECURE=true`. Attach durable storage at `/data`; without it, student images and attendance CSVs may be lost when an instance is replaced. Use a single app instance because the current CSV storage is not shared or coordinated across multiple replicas.

The browser camera requires HTTPS on a public host. Face photos and attendance records are sensitive personal information: restrict access to trusted staff, obtain any required consent, protect backups, define a retention policy, and review applicable privacy rules before collecting real student data. This sample provides a single admin login but is not a substitute for a security or privacy review; face matching is not liveness detection and can be fooled by a photo.

## Data and configuration

- `FACESNAP_DATA_DIR` sets the directory for `registered_students.csv`, `attendance.csv`, and `student_images/`. It defaults to the project folder for local runs; Docker sets it to `/data`.
- `FACESNAP_USERNAME` and `FACESNAP_PASSWORD` configure the single administrator account. There are no built-in credentials.
- `FACESNAP_SECRET_KEY` should be a stable, private random value; changing it signs out active sessions.
- `FACESNAP_COOKIE_SECURE` should be `true` when served over HTTPS.
- Student face images must contain exactly one detectable face. Attendance scans can include multiple faces.

`Requirements.txt` is for the web app. The original desktop screenshots and image assets are retained as project history and are not used by the web interface.

## The Website link will be provided

