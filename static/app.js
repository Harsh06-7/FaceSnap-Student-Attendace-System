(() => {
  const csrfToken = document.body.dataset.csrf || "";

  document.querySelectorAll(".flash-close").forEach((button) => {
    button.addEventListener("click", () => button.closest(".flash")?.remove());
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  const photoInput = document.querySelector("#student-photo");
  const photoPreview = document.querySelector("#student-photo-preview");
  const photoLabel = document.querySelector("#photo-label");
  if (photoInput && photoPreview && photoLabel) {
    photoInput.addEventListener("change", () => {
      const file = photoInput.files?.[0];
      if (!file) return;
      photoLabel.textContent = file.name;
      const objectUrl = URL.createObjectURL(file);
      photoPreview.replaceChildren();
      const image = document.createElement("img");
      image.src = objectUrl;
      image.alt = "Selected student photo preview";
      photoPreview.append(image);
    });
  }

  let registrationStream;
  document.querySelectorAll("[data-camera-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const camera = document.getElementById(button.dataset.cameraToggle);
      if (camera) {
        camera.hidden = !camera.hidden;
        if (camera.hidden) {
          registrationStream?.getTracks().forEach((track) => track.stop());
          registrationStream = undefined;
          const video = camera.querySelector("video");
          if (video) video.srcObject = null;
          const captureButton = camera.querySelector("[data-camera-capture]");
          if (captureButton) captureButton.disabled = true;
        }
      }
    });
  });

  const registrationCamera = document.querySelector("#registration-camera");
  if (registrationCamera) {
    const video = registrationCamera.querySelector("[data-camera-video]");
    const startButton = registrationCamera.querySelector("[data-camera-start]");
    const captureButton = registrationCamera.querySelector("[data-camera-capture]");
    const stopButton = registrationCamera.querySelector("[data-camera-stop]");

    const stopRegistrationCamera = () => {
      registrationStream?.getTracks().forEach((track) => track.stop());
      registrationStream = undefined;
      if (video) video.srcObject = null;
      if (captureButton) captureButton.disabled = true;
    };

    startButton?.addEventListener("click", async () => {
      try {
        registrationStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "user" },
          audio: false,
        });
        video.srcObject = registrationStream;
        captureButton.disabled = false;
      } catch {
        window.alert("Camera access was unavailable. Check your browser permissions or choose a photo file.");
      }
    });

    captureButton?.addEventListener("click", () => {
      if (!video?.videoWidth || !photoInput) return;
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext("2d")?.drawImage(video, 0, 0);
      canvas.toBlob((blob) => {
        if (!blob) return;
        const file = new File([blob], "student-photo.jpg", { type: "image/jpeg" });
        const transfer = new DataTransfer();
        transfer.items.add(file);
        photoInput.files = transfer.files;
        photoInput.dispatchEvent(new Event("change", { bubbles: true }));
        stopRegistrationCamera();
        registrationCamera.hidden = true;
      }, "image/jpeg", 0.9);
    });

    stopButton?.addEventListener("click", () => {
      stopRegistrationCamera();
      registrationCamera.hidden = true;
    });
    window.addEventListener("pagehide", stopRegistrationCamera);
  }

  const attendanceVideo = document.querySelector("#attendance-video");
  const attendancePlaceholder = document.querySelector("#attendance-placeholder");
  const attendanceStart = document.querySelector("#attendance-start");
  const attendanceScan = document.querySelector("#attendance-scan");
  const scanResult = document.querySelector("#scan-result");
  let attendanceStream;

  const stopAttendanceCamera = () => {
    attendanceStream?.getTracks().forEach((track) => track.stop());
    attendanceStream = undefined;
    if (attendanceVideo) attendanceVideo.srcObject = null;
    if (attendancePlaceholder) attendancePlaceholder.hidden = false;
    if (attendanceStart) attendanceStart.textContent = "Start camera";
    if (attendanceScan) attendanceScan.disabled = true;
  };

  attendanceStart?.addEventListener("click", async () => {
    if (attendanceStream) {
      stopAttendanceCamera();
      return;
    }
    try {
      attendanceStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user" },
        audio: false,
      });
      attendanceVideo.srcObject = attendanceStream;
      attendancePlaceholder.hidden = true;
      attendanceStart.textContent = "Stop camera";
      attendanceScan.disabled = false;
    } catch {
      showScanMessage("Camera access was unavailable. Check your browser permissions and HTTPS connection.", "error");
    }
  });

  const showScanMessage = (message, kind) => {
    if (!scanResult) return;
    scanResult.hidden = false;
    scanResult.className = `scan-result scan-result-${kind}`;
    scanResult.textContent = message;
  };

  attendanceScan?.addEventListener("click", async () => {
    if (!attendanceVideo?.videoWidth) return;
    attendanceScan.disabled = true;
    attendanceScan.textContent = "Checking...";
    try {
      const canvas = document.createElement("canvas");
      canvas.width = attendanceVideo.videoWidth;
      canvas.height = attendanceVideo.videoHeight;
      canvas.getContext("2d")?.drawImage(attendanceVideo, 0, 0);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
      if (!blob) throw new Error("Could not capture a camera frame.");
      const formData = new FormData();
      formData.append("image", blob, "attendance-scan.jpg");
      const response = await fetch("/api/attendance/scan", {
        method: "POST",
        headers: { "X-CSRF-Token": csrfToken },
        body: formData,
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "The scan could not be completed.");

      const markedNames = result.marked.map((student) => `${student.name} (${student.roll_no})`);
      const duplicateNames = result.duplicates.map((student) => `${student.name} (${student.roll_no})`);
      const messages = [];
      if (markedNames.length) messages.push(`Marked present: ${markedNames.join(", ")}.`);
      if (duplicateNames.length) messages.push(`Already marked today: ${duplicateNames.join(", ")}.`);
      if (result.unknown_count) messages.push(`${result.unknown_count} unregistered face${result.unknown_count === 1 ? "" : "s"} not recognized.`);
      if (!messages.length) messages.push("No registered students were recognized in this frame.");
      showScanMessage(messages.join(" "), markedNames.length ? "success" : "neutral");
    } catch (error) {
      showScanMessage(error.message || "The scan could not be completed.", "error");
    } finally {
      attendanceScan.disabled = !attendanceStream;
      attendanceScan.innerHTML = 'Capture &amp; verify <span aria-hidden="true">→</span>';
    }
  });

  window.addEventListener("pagehide", stopAttendanceCamera);

  const filterTable = (table) => {
    const searchInput = document.querySelector(`[data-table-search="${table.id}"]`);
    const dateInput = table.id === "attendance-table" ? document.querySelector("#attendance-date") : null;
    const rows = [...table.querySelectorAll("tbody tr")];
    const noResults = table.parentElement.querySelector(".no-results");

    const updateRows = () => {
      const search = (searchInput?.value || "").trim().toLowerCase();
      const date = dateInput?.value || "";
      let visibleCount = 0;
      rows.forEach((row) => {
        const matchesSearch = (row.dataset.search || "").includes(search);
        const matchesDate = !date || row.dataset.date === date;
        row.hidden = !(matchesSearch && matchesDate);
        if (!row.hidden) visibleCount += 1;
      });
      if (noResults) noResults.hidden = visibleCount > 0;
    };

    searchInput?.addEventListener("input", updateRows);
    dateInput?.addEventListener("change", updateRows);
    updateRows();
  };

  document.querySelectorAll(".data-table").forEach(filterTable);
})();
